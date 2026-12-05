"""Serveur llama.cpp simulé : aucun poids ni GPU requis pour ces régressions."""
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bench
import external_quality as eq
import local_judge as lj
import suite


class FakeJudge(BaseHTTPRequestHandler):
    prompts=[]; calls=[]; mode='normal'; on_call=None
    def log_message(self,*args):pass
    def emit(self,value):
        raw=json.dumps(value).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        if type(self).mode=='redirect':
            self.send_response(302);self.send_header('Location','https://example.com/forbidden');self.end_headers();return
        self.emit(dict(data=[dict(id='Prometheus-2-7B',status=dict(value='loaded',args=['--ctx-size','16384']))]))
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path.startswith('/tokenize'):
            type(self).prompts.append(body)
            return self.emit(dict(tokens=list(range(20000 if type(self).mode=='overflow' else 100))))
        if self.path.startswith('/completion'):
            type(self).calls.append(body)
            if type(self).on_call:type(self).on_call()
            evidence=[dict(document='reponse',quote='Citation inexistante' if type(self).mode=='badquote' else 'Conclusion expliquée avec prudence.')]
            feedback='Feedback: '+json.dumps(dict(reason='Les preuves appuient cette explication.',evidence=evidence),ensure_ascii=False)+' [RESULT] 4'
            if type(self).mode=='malformed':feedback='Feedback: correct [RESULT] 99'
            if type(self).mode=='unassessable':feedback='Feedback: '+json.dumps(dict(reason='Justification insuffisante pour trancher.',evidence=[]))+' [RESULT] null'
            return self.emit(dict(content=feedback,tokens_evaluated=100,tokens_predicted=30,stop_type='limit' if type(self).mode=='truncated' else 'eos'))
        self.send_error(404)


class LocalJudgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),FakeJudge)
        threading.Thread(target=cls.server.serve_forever,daemon=True).start()
        cls.engine=dict(id='judge',label='llama.cpp local',base_url=f'http://127.0.0.1:{cls.server.server_port}/v1',adapter='openai',service='',llama_router=True,cache_prompt=True,tokenize_path='/tokenize')
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.app=bench.Application(self.temp.name);self.app.write_engines([self.engine])
        FakeJudge.prompts=[];FakeJudge.calls=[];FakeJudge.mode='normal';FakeJudge.on_call=None
        self.detected=dict(signature='fixed-revision',metadata=dict(context_length=16384,weights='/models/prometheus.Q8_0.gguf'),selection=dict(model='Prometheus-2-7B'))
        self.app.identification=lambda *args:copy.deepcopy(self.detected)
    def run_sample(self,tests=None):
        tests=tests or suite.legacy_suite()[:1]
        cid=self.app.store.save_config(dict(identity={},model='Candidat',label='Candidat',family='Candidat',engine_id='test',engine_label='Test',declared={}))
        rid=self.app.store.create_run(cid,dict(engine=dict(label='Test'),model='Candidat',kind='quality',settings=bench.settings_from(dict(repeats=1)),suite_version=suite.VERSION,tests=tests))
        for t in tests:
            self.app.store.add_trial(rid,dict(id=t['id'],profile=t['profile'],test_hash=t['test_hash'],title=t['title'],repeat=1,status='complete',final=json.dumps(dict(result=t['expected'],answer='Conclusion expliquée avec prudence.',evidence=[]),ensure_ascii=False),turns=[],tool_trace=[],metrics=dict(elapsed_s=12),score={}))
        return rid
    def start(self,rid,**kw):
        return self.app.judge.start(dict(run_ids=[rid],engine_id='judge',model='Prometheus-2-7B',**kw))
    def finish(self):
        self.app.judge.thread.join(5);self.assertFalse(self.app.judge.thread.is_alive());self.assertFalse(self.app.lock.locked())
        return self.app.judge.state()

    def test_four_native_calls_same_rubric_proofs_cost_and_native_archive(self):
        rid=self.run_sample();before=self.app.store.get_run(rid)['trials'][0]
        self.start(rid);job=self.finish()
        self.assertEqual(job['status'],'completed');self.assertEqual(job['calls'],4)
        self.assertEqual(job['prompt_tokens'],400);self.assertEqual(job['completion_tokens'],120)
        self.assertEqual(len(FakeJudge.calls),4)
        for call,prompt in zip(FakeJudge.calls,FakeJudge.prompts):
            self.assertFalse(call['stream']);self.assertFalse(call['cache_prompt']);self.assertEqual(call['temperature'],0)
            self.assertEqual(call['prompt'],list(range(100)));self.assertEqual(call['grammar'],lj.GRAMMAR)
            self.assertNotIn('tools',call);self.assertNotIn('messages',call)
            self.assertTrue(prompt['parse_special']);self.assertFalse(prompt['add_special'])
            self.assertTrue(prompt['content'].startswith('<s>[INST]'))
            self.assertNotIn('Candidat',prompt['content'])
        after=self.app.store.get_run(rid)['trials'][0]
        for key in ['metrics','assessment','final','score']:self.assertEqual(before[key],after[key])
        review=after['external_reviews'][0];self.assertEqual(review['judge']['kind'],'local_model')
        self.assertEqual(set(review['criteria']),set(eq.LABELS));self.assertEqual(len(review['local_trace']['requests']),4)
        raw=bench.export_session(self.app.store,rid).read_bytes()
        restored=bench.import_history(self.app.store,raw,'local.zip')['run_ids'][0]
        self.assertEqual(self.app.store.get_run(restored)['trials'][0]['external_reviews'][0]['local_trace'],review['local_trace'])

    def test_overflow_never_generates_or_truncates_the_source(self):
        rid=self.run_sample();FakeJudge.mode='overflow';self.start(rid);job=self.finish()
        self.assertEqual(job['status'],'completed_with_errors');self.assertEqual(len(FakeJudge.calls),0)
        review=self.app.store.get_run(rid)['trials'][0]['external_reviews'][0]
        self.assertTrue(all(v['score'] is None for v in review['criteria'].values()))
        self.assertTrue(all('Dossier trop long' in v['reason'] for v in review['criteria'].values()))

    def test_invalid_quotes_malformed_scores_and_truncation_are_not_bad_candidate_grades(self):
        for mode in ['badquote','malformed','truncated']:
            with self.subTest(mode=mode):
                rid=self.run_sample();FakeJudge.mode=mode;self.start(rid);job=self.finish()
                self.assertEqual(job['status'],'completed_with_errors')
                review=self.app.store.get_run(rid)['trials'][0]['external_reviews'][0]
                self.assertTrue(all(v['score'] is None for v in review['criteria'].values()))
                self.assertTrue(all(r['error'] for r in review['local_trace']['requests']))

    def test_explicit_abstention_is_not_a_technical_failure(self):
        rid=self.run_sample();FakeJudge.mode='unassessable';self.start(rid);job=self.finish()
        self.assertEqual(job['status'],'completed')
        group=self.app.store.get_run(rid)['summary']['quality']['qualitative']['groups'][0]
        self.assertEqual(group['criteria']['correctness']['unavailable'],1)
        self.assertIsNone(group['criteria']['correctness']['mean'])

    def test_pause_and_resume_skip_finished_responses_and_preserve_call_cost(self):
        rid=self.run_sample(suite.legacy_suite()[:2])
        FakeJudge.on_call=lambda:self.app.judge.stop.set() if len(FakeJudge.calls)==4 else None
        self.start(rid);job=self.finish();self.assertEqual(job['status'],'paused');self.assertEqual(job['done'],1)
        FakeJudge.on_call=None
        self.app.judge.start(dict(job_id=job['id']));job=self.finish()
        self.assertEqual(job['status'],'completed');self.assertEqual(len(FakeJudge.calls),8);self.assertEqual(job['calls'],8)
        self.assertEqual(len(self.app.store.get_run(rid)['trials'][0]['external_reviews']),1)

    def test_retry_errors_keeps_previous_judgements_and_stops_wrong_judge_revision(self):
        rid=self.run_sample();FakeJudge.mode='badquote';self.start(rid);job=self.finish()
        self.detected['signature']='changed'
        self.app.judge.start(dict(job_id=job['id']));state=self.finish()
        self.assertEqual(state['status'],'error');self.assertEqual(len(FakeJudge.calls),4)
        self.detected['signature']='fixed-revision';FakeJudge.mode='normal'
        self.app.judge.start(dict(job_id=job['id']));state=self.finish()
        self.assertEqual(state['status'],'completed');self.assertEqual(state['calls'],8)
        reviews=self.app.store.get_run(rid)['trials'][0]['external_reviews']
        self.assertEqual(len(reviews),2);self.assertIsNone(reviews[0]['criteria']['correctness']['score']);self.assertEqual(reviews[1]['criteria']['correctness']['score'],4)

    def test_change_during_generation_refuses_grade_and_releases_execution_lock(self):
        rid=self.run_sample();FakeJudge.on_call=lambda:self.detected.update(signature='changed')
        self.start(rid);job=self.finish();self.assertEqual(job['status'],'error');self.assertEqual(job['calls'],1)
        review=self.app.store.get_run(rid)['trials'][0]['external_reviews'][0]
        self.assertIsNone(review['criteria']['correctness']['score']);self.assertIn('changé',job['error'])

    def test_remote_engines_redirects_and_concurrent_benchmark_are_rejected(self):
        for url in ['http://example.com/v1','http://192.168.1.3:8080/v1','https://127.0.0.1.example.com/v1']:
            with self.assertRaises(ValueError):lj.local_engine(dict(self.engine,base_url=url))
        FakeJudge.mode='redirect'
        with self.assertRaises(lj.ProtocolError):self.app.judge.discover('judge')
        rid=self.run_sample();self.app.lock.acquire()
        try:
            with self.assertRaises(ValueError):self.start(rid)
        finally:self.app.lock.release()
        self.assertFalse(self.app.lock.locked())

    def test_restart_marks_interrupted_job_and_deletion_removes_its_correspondences(self):
        rid=self.run_sample();self.start(rid);job=self.finish()
        job['status']='running'
        with self.app.store.connect() as db:db.execute('UPDATE local_judge_jobs SET data=? WHERE id=?',(json.dumps(job),job['id']))
        restarted=bench.Application(self.temp.name)
        self.assertEqual(restarted.judge.state()['status'],'interrupted')
        restarted.delete_run(rid);self.assertIsNone(restarted.judge.state())
        with restarted.store.connect() as db:
            for table in ['qualitative_reviews','qualitative_items','local_judge_jobs']:
                self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],0)

    def test_unsupported_or_changed_reference_does_not_invent_a_judgement(self):
        test=copy.deepcopy(suite.legacy_suite()[0]);test['expected']['cost_a']=123
        rid=self.run_sample([test]);self.start(rid);job=self.finish()
        self.assertEqual(job['status'],'completed_with_errors');self.assertEqual(len(FakeJudge.calls),0)
        self.assertIn('Corrigé incompatible',next(iter(job['failed_items'].values()))[0])

    def test_http_judge_controls_use_csrf_and_remain_asynchronous(self):
        rid=self.run_sample();server=bench.Server(('127.0.0.1',0),self.app)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        url=f'http://127.0.0.1:{server.server_port}'
        def post(path,body,token=True):
            headers={'Content-Type':'application/json'}
            if token:headers['X-Bench-Token']=server.token
            return urllib.request.urlopen(urllib.request.Request(url+path,data=json.dumps(body).encode(),headers=headers))
        for path in ['/api/judge/start','/api/judge/discover','/api/judge/stop']:
            with self.assertRaises(urllib.error.HTTPError) as error:post(path,{},False)
            self.assertEqual(error.exception.code,403)
        with post('/api/judge/discover',dict(engine_id='judge')) as response:
            self.assertEqual(json.load(response)['models'][0]['id'],'Prometheus-2-7B')
        with post('/api/judge/start',dict(run_ids=[rid],engine_id='judge',model='Prometheus-2-7B')) as response:
            self.assertIn('job_id',json.load(response))
        self.assertEqual(self.finish()['status'],'completed')
        with urllib.request.urlopen(url+'/api/state') as response:
            self.assertEqual(json.load(response)['judge']['calls'],4)


if __name__=='__main__':unittest.main()
