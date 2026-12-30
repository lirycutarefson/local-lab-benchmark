"""Tests déterministes : faux serveur HTTP local, aucun modèle réel requis."""
import base64
from functools import lru_cache
import io
import json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bench
import suite
from protocol import Client, ProtocolError, ConnectionFailure
from system_info import check_model, identify_model, redact, validate_engines
from validators import validate_pagination

PAGINATION='def pages(n, size):\n    if n < 0 or size <= 0:\n        raise ValueError\n    return (n + size - 1) // size\n'

def tool_sequence(t):
    sequence=[]
    for name,key in t['required']:
        if name=='read_file': args=dict(path=key)
        elif name=='search_docs': args=dict(query='politique et procédure de référence')
        elif name=='run_tests': args=dict(target=key)
        elif t['validator']=='pagination': args=dict(path=key,content=PAGINATION)
        elif t['validator']=='retry':args=dict(path=key,content='def delay(attempt, retry_after):\n    if attempt < 0 or retry_after < -1:\n        raise ValueError\n    if attempt >= 4:\n        return -1\n    if retry_after >= 0:\n        return 30 if retry_after > 30 else retry_after\n    return (attempt + 1) * (attempt + 1)\n')
        elif t['validator']=='migration':args=dict(path=key,content='ALTER TABLE drafts ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0,1)); PRAGMA user_version=2;')
        elif t['validator']=='android_project':args=dict(path=key,content=t['files'][key].replace('android:exported="true" android:grantUriPermissions="false"','android:exported="false" android:grantUriPermissions="true"') if key.endswith('AndroidManifest.xml') else '<paths><cache-path name="reports" path="reports/"/></paths>')
        elif t['validator']=='agent_config':
            data=json.loads(t['files'][key]);data.update(model=t['expected']['model'],context=65536);args=dict(path=key,content=json.dumps(data))
        elif t['validator']=='engines':
            data=json.loads(t['files'][key]); data[t.get('registry_add','prism')]='http://127.0.0.3:8080'; args=dict(path=key,content=json.dumps(data))
        elif t['validator']=='pair':
            data=json.loads(t['files'][key]); data.update(port=9077) if 'server' in key else data.update(base_url='http://127.0.0.1:9077/v1'); args=dict(path=key,content=json.dumps(data))
        elif t['validator']=='android_resources':
            e=t['expected'];hint=t.get('resource_values',{}).get('hint','Choisir un fichier')
            args=dict(path=key,content=f'<resources><string name="app_name">{e["app_name"]}</string><string name="hint">{hint}</string><plurals name="files_count"><item quantity="one">{e["one"]}</item><item quantity="other">{e["other"]}</item></plurals></resources>')
        elif t['validator']=='theme_css':args=dict(path=key,content=t['files'][key].replace('background:#101820','background:var(--bg)'))
        else:
            data=json.loads(t['files'][key]); data.update(port=9077,context=65536,telemetry=False); args=dict(path=key,content=json.dumps(data))
        sequence.append((name,args))
    if t['validator']=='engines': sequence.append(('run_tests',dict(target='engines')))
    return sequence

@lru_cache(maxsize=1)
def fixture_catalogue():
    # Rebuilding both long bilingual corpora on every HTTP turn can exhaust
    # the worker test's time budget before the simulated agent even replies.
    return {t['prompt']:t for lang in ('fr','en') for t in suite.suite(lang)}

class FakeEngine(BaseHTTPRequestHandler):
    mode='normal'; captured=[]
    def log_message(self,*args): pass
    def emit(self,obj,stream=False):
        raw=json.dumps(obj).encode()
        self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        if self.path in ['/v1/models','/models']:
            return self.emit(dict(data=[dict(id='futur-modele-inconnu',status=dict(value='loaded',args=['--ctx-size','196608']))]))
        if self.path.startswith('/props'): return self.emit(dict(default_generation_settings=dict(n_ctx=196608),total_slots=1))
        self.send_error(404)
    def do_POST(self):
        p=json.loads(self.rfile.read(int(self.headers['Content-Length']))); type(self).captured.append((self.path,p))
        if self.path=='/tokenize': return self.emit(dict(tokens=[0]*len(p['content'].split())))
        if self.path.startswith('/api/chat'):
            objects=[dict(message=dict(role='assistant',thinking='réflexion ',content='')),dict(message=dict(role='assistant',content='OK'),done=True,done_reason='stop',prompt_eval_count=8,eval_count=3,prompt_eval_duration=1000000,eval_duration=2000000)]
            self.send_response(200);self.send_header('Content-Type','application/x-ndjson');self.end_headers()
            for o in objects:self.wfile.write(json.dumps(o).encode()+b'\n')
            return
        user=next((m['content'] for m in p['messages'] if m['role']=='user'),'')
        test=fixture_catalogue().get(user)
        if test:
            tools=tool_sequence(test); step=sum(m['role']=='tool' for m in p['messages'])
            if step<len(tools):
                n,a=tools[step]
                if test.get('agent_contract')=='journal_v2' and step==2:
                    index=json.loads(p['messages'][-1]['content'])
                    a=dict(path=json.loads(index['content'])['current_log'])
                delta=dict(tool_calls=[dict(index=0,id=f'call_{step}',function=dict(name=n,arguments=json.dumps(a)))])
                finish='tool_calls'
            else:
                evidence=[a['path'] for n,a in tools if n=='read_file']
                if any(n=='search_docs' for n,a in tools): evidence+=list(test['docs'])
                if test['id']=='D3': evidence+=['prompt:journal']
                answer='Grounded explanation.' if test['language']=='en' else 'Explication fondée sur les références fournies.'
                result=dict(test['expected'])
                if test['id']=='G10':
                    result['missing_component']='main.db-wal'
                delta=dict(content=json.dumps(dict(result=result,answer=answer,evidence=evidence)));finish='stop'
        elif user.startswith('Retrouve les trois dossiers'):
            delta=dict(content=json.dumps(dict(result=dict(alpha_code='K7Q4',beta_code='M2R9',gamma_code='T8V3',sum_limits=187),answer='Trois dossiers retrouvés.',evidence=['prompt:registre'])));finish='stop'
        else:delta=dict(content='OK');finish='stop'
        if type(self).mode=='truncate': finish='length'
        obj=dict(choices=[dict(delta=delta,finish_reason=finish)],usage=dict(prompt_tokens=len(user.split())+100,completion_tokens=30),timings=dict(prompt_n=100,prompt_ms=50,predicted_n=30,predicted_ms=100))
        if type(self).mode=='nonstream':
            obj['choices'][0]['message']=obj['choices'][0].pop('delta');return self.emit(obj)
        self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers()
        self.wfile.write(b': heartbeat\n\n')
        self.wfile.write(('data: '+json.dumps(obj)+'\n\n').encode());self.wfile.flush()
        if type(self).mode!='disconnect': self.wfile.write(b'data: [DONE]\n\n')

class FakeSampler:
    def __init__(self,*args): pass
    def start(self): return self
    def finish(self): return dict(peaks=dict(gpu_used_mib=100),samples=[],interval_s=1)

class BenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),FakeEngine)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.engine=dict(id='test',label='Serveur de test',base_url=f'http://127.0.0.1:{cls.server.server_port}/v1',adapter='openai',service='',llama_router=True,cache_prompt=True,tokenize_path='/tokenize')
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close()
    def setUp(self):FakeEngine.mode='normal';FakeEngine.captured=[]
    def client(self):return Client(self.engine,10)
    def test_suite_hidden_answers(self):
        tests=suite.suite();self.assertEqual(len(tests),30)
        self.assertEqual({p:sum(t['profile']==p for t in tests) for p in suite.PROFILES},{'glassnux-helper':10,'developpement':10,'text':10})
        self.assertNotIn('zircon',json.dumps(tests))
        for t in tests:
            system=suite.messages(t)[0]['content'];self.assertNotIn('"const"',system);self.assertNotIn('"enum"',system)
            self.assertEqual(t['test_hash'],suite.suite()[tests.index(t)]['test_hash'])
    def test_safe_pagination(self):
        self.assertTrue(validate_pagination(PAGINATION)[0])
        self.assertFalse(validate_pagination('def pages(n, size):\n    return n // size\n')[0])
        with self.assertRaises(ValueError):validate_pagination('import os\ndef pages(n,size):\n    return 1\n')
        with self.assertRaises(ValueError):validate_pagination('def pages(n,size):\n    return "a" * 1000000\n')
    def test_sandbox_recovery_and_scope(self):
        t=next(t for t in suite.suite() if t['id']=='G3');box=suite.Sandbox(t)
        self.assertIn('error',box.invoke('write_file',dict(path='/repo/engines.json',content='{}')))
        for n,a in tool_sequence(t):box.invoke(n,a)
        self.assertTrue(box.passed);self.assertEqual(box.runs,2)
        self.assertIn('error',box.invoke('write_file',dict(path='/etc/passwd',content='x')))
    def test_exact_types_and_failed_status(self):
        t=suite.legacy_suite()[0];obj=dict(result=t['expected'],answer='Calcul correct.',evidence=[]);box=suite.Sandbox(t)
        self.assertTrue(suite.score(t,json.dumps(obj),box,'complete')['success'])
        self.assertEqual(suite.score(t,json.dumps(obj),box,'error')['objective_score_10'],0)
        obj['result']=dict(obj['result'],cost_a=True)
        self.assertFalse(suite.score(t,json.dumps(obj),box,'complete')['format_ok'])
    def test_unknown_alias_and_loaded_states(self):
        entries=self.client().models();self.assertEqual(check_model(entries,'futur-modele-inconnu')['id'],'futur-modele-inconnu')
        with self.assertRaises(ValueError):check_model([dict(id='x',status=dict(value='unloaded'))],'x')
        with self.assertRaises(ValueError):check_model(entries+[dict(id='second',status='loaded')],'futur-modele-inconnu')
    def test_openai_stream_tool_and_metrics(self):
        t=suite.suite()[1];r=bench.execute(t,self.client(),'futur-modele-inconnu',bench.settings_from({}))
        self.assertEqual(r['status'],'complete');self.assertTrue(r['score']['success']);self.assertEqual(r['metrics']['decode_server_tps'],300)
        self.assertTrue(all(path.endswith('autoload=false') for path,p in FakeEngine.captured))
    def test_all_twelve_over_http(self):
        for t in [t for t in suite.suite() if t['profile']!='text']:
            with self.subTest(test=t['id']):
                r=bench.execute(t,self.client(),'futur-modele-inconnu',bench.settings_from({}))
                self.assertEqual(r['status'],'complete');self.assertTrue(r['score']['success'],r)
    def test_disconnected_and_truncated(self):
        for mode in ['disconnect','truncate']:
            FakeEngine.mode=mode;r=bench.execute(suite.suite()[0],self.client(),'futur-modele-inconnu',bench.settings_from({}))
            self.assertEqual(r['status'],'error');self.assertEqual(r['score']['objective_score_10'],0);self.assertTrue(r['turns'])
    def test_nonstream_no_invented_ttft(self):
        FakeEngine.mode='nonstream';r=bench.execute(suite.suite()[0],self.client(),'futur-modele-inconnu',bench.settings_from({}))
        self.assertTrue(r['score']['success']);self.assertIsNone(r['metrics']['ttft_any_s'])
    def test_ollama_adapter(self):
        c=Client(dict(self.engine,adapter='ollama',llama_router=False));body=c.body('x',[dict(role='user',content='test')],bench.settings_from({}))
        self.assertEqual(body['options']['num_predict'],8192);r=c.chat(body)
        self.assertEqual(r['content'],'OK');self.assertEqual(r['reasoning'],'réflexion ');self.assertTrue(r['stream_complete']);self.assertEqual(r['usage']['completion_tokens'],3)
    def test_calibration_exact(self):
        r=bench.calibrate(self.client(),'futur-modele-inconnu',1024)
        self.assertLessEqual(abs(r['tokenized_user_tokens']-1024),64);self.assertIn('DOSSIER-GAMMA',r['prompt'])
    def test_secrets_and_registry(self):
        text=redact({'api_key':'abcd','api_key_env':'MY_API_KEY','lines':'Environment=OPENROUTER_API_KEY=sk-private\nExecStart=x --api-key my-secret','argv':['--api-key','secret-value','--ctx-size','196608']})
        self.assertNotIn('sk-private',str(text));self.assertNotIn('my-secret',str(text));self.assertNotIn('secret-value',str(text));self.assertEqual(text['api_key_env'],'MY_API_KEY')
        with self.assertRaises(ValueError):validate_engines([dict(self.engine,base_url='http://u:pass@127.0.0.1')])
        with self.assertRaises(ValueError):validate_engines([dict(self.engine,service='--bad.service')])
    def fake_snapshot(self,engine,entry,client):
        return dict(model_entry=entry,memory=dict(ram_total_bytes=32*1024**3),gpu='test GPU',git_commit='abc123',config_snapshots={},server_props=dict(default_generation_settings=dict(n_ctx=196608)))
    def test_worker_persistence_resume_comparison_and_export(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine]);body=dict(engine_id='test',model='futur-modele-inconnu',settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper','developpement']),metadata=dict(family='Future'))
            first=app.start(body)['run_id'];app.thread.join(15);self.assertFalse(app.thread.is_alive())
            r=app.store.get_run(first);self.assertEqual(r['status'],'completed');self.assertEqual(r['summary']['success'],20)
            second=app.start(body)['run_id'];app.thread.join(15)
            self.assertEqual(app.store.get_run(second)['config_id'],r['config_id'])
            c=app.compare([first,second]);self.assertTrue(c['same_protocol']);self.assertEqual(c['common_tests'],20)
            count=len(app.store.trials(first,True));app.start({},first);app.thread.join(15);self.assertEqual(len(app.store.trials(first,True)),count)
            path=bench.export_session(app.store,first)
            with zipfile.ZipFile(path) as z:self.assertEqual(set(z.namelist()),{'local-lab-benchmark.json','tableau.csv','rapport.md'})
            imported=bench.import_history(app.store,path.read_bytes(),'test.zip');self.assertEqual(len(imported['run_ids']),1)
            self.assertTrue(bench.import_history(app.store,path.read_bytes(),'test.zip')['duplicate'])
            trial=app.store.get_run(imported['run_ids'][0])['trials'][0];app.store.review(trial['trial_id'],4,'Utile')
            self.assertEqual(app.store.get_run(imported['run_ids'][0])['trials'][0]['review']['rating'],4)
    def test_agent_181_counts_only_scored_trials_and_roundtrips_the_control(self):
        for language in ['fr','en']:
            with self.subTest(language=language),tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
                app=bench.Application(temp);app.write_engines([self.engine])
                rid=app.start(dict(engine_id='test',model='futur-modele-inconnu',
                    settings=dict(language=language,warmup=False,profiles=['glassnux-helper'])))['run_id']
                app.thread.join(20)
                self.assertFalse(app.thread.is_alive())
                current=app.store.get_run(rid);totals=current['summary'];trials=current['trials']
                self.assertEqual((totals['quality']['success'],totals['planned'],totals['attempted']),(30,30,30))
                self.assertEqual(len(current['tests']),10)
                self.assertEqual(current['settings']['repeats'],3)
                self.assertAlmostEqual(totals['quality']['total_elapsed_s'],sum(t['metrics']['elapsed_s'] for t in trials))
                witnesses=[t['atlas_control'] for t in trials if 'atlas_control' in t]
                self.assertEqual(len(witnesses),3)
                self.assertTrue(all(not w['scored'] and w['assessment']['full_success'] for w in witnesses))
                self.assertTrue(all(len(w['turns'][0]['request']['messages'])==2 for w in witnesses))
                path=bench.export_session(app.store,rid)
                with zipfile.ZipFile(path) as z:
                    report=z.read('rapport.md').decode()
                    self.assertIn('Clean Atlas control — unscored' if language=='en' else 'Témoin Atlas sain — hors score',report)
                    csv=z.read('tableau.csv').decode()
                    self.assertIn('atlas_control_outcome',csv.splitlines()[0])
                    self.assertEqual(len(csv.splitlines()),31)
                imported=bench.import_history(app.store,path.read_bytes(),path.name)['run_ids'][0]
                restored=app.store.get_run(imported)
                self.assertEqual(restored['summary']['quality']['success'],30)
                self.assertEqual([t['atlas_control'] for t in restored['trials'] if 'atlas_control' in t],witnesses)

    def test_revision_fingerprints_preserve_only_unchanged_comparisons(self):
        for language in ['fr','en']:
            with self.subTest(language=language),tempfile.TemporaryDirectory() as temp:
                app=bench.Application(temp)
                old_tests,new_tests=suite.suite_180(language),suite.suite_190(language)
                self.assertEqual({a['id'] for a,b in zip(old_tests,new_tests) if a!=b},{'G5','G6','G7','T6'})
                old,new=[self.store_comparison_run(app,tests,model,language=language) for tests,model in [(old_tests,'old'),(new_tests,'new')]]
                old_atlas=next(t for t in old_tests if t['id']=='G5')
                app.store.add_trial(old,self.stored_sample(old_atlas))
                self.assertTrue(app.store.get_run(old)['trials'][0]['assessment']['full_success'])
                compared=app.compare([old,new])
                self.assertFalse(compared['same_protocol'])
                profiles={p['id']:p for p in compared['profiles']}
                self.assertFalse(profiles['glassnux-helper']['same_protocol'])
                self.assertEqual(profiles['glassnux-helper']['common_tests'],7)
                self.assertEqual({row['id'] for row in profiles['glassnux-helper']['rows']}, {'G1','G2','G3','G4','G8','G9','G10'})
                self.assertTrue(profiles['developpement']['same_protocol'])
                self.assertEqual(profiles['developpement']['common_tests'],10)
                self.assertFalse(profiles['text']['same_protocol'])
                self.assertEqual(profiles['text']['common_tests'],9)
                self.assertNotIn('T6',{row['id'] for row in profiles['text']['rows']})

    def test_unit_selection_rejects_bad_ids_before_contacting_the_engine(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive') as exclusive:
            app=bench.Application(temp);app.write_engines([self.engine])
            body=dict(engine_id='test',model='futur-modele-inconnu',settings=dict(profiles=['glassnux-helper']))
            for ids in [[],None,'G7',['G7','G7'],[7],[{}],['unknown'],['D1'],['T1']]:
                with self.subTest(ids=ids),self.assertRaises(ValueError):
                    app.start(dict(body,test_ids=ids))
                self.assertFalse(app.lock.locked())
            for kind in ['performance','context']:
                with self.subTest(kind=kind),self.assertRaises(ValueError):
                    app.start(dict(body,kind=kind,test_ids=['G7']))
            exclusive.assert_not_called()
            self.assertEqual(app.store.runs(),[])

    def test_unit_selection_runs_only_requested_scenarios_in_both_languages(self):
        for language in ['fr','en']:
            with self.subTest(language=language),tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
                app=bench.Application(temp);app.write_engines([self.engine])
                body=dict(engine_id='test',model='futur-modele-inconnu',test_ids=['G7'],settings=dict(language=language,repeats=1,warmup=False,profiles=['glassnux-helper']))
                rid=app.start(body)['run_id'];app.thread.join(15)
                self.assertFalse(app.thread.is_alive())
                single=app.store.get_run(rid)
                self.assertEqual(single['status'],'completed')
                self.assertEqual([t['id'] for t in single['tests']],['G7'])
                self.assertEqual([t['id'] for t in single['trials']],['G7'])
                self.assertEqual((single['summary']['success'],single['summary']['planned']),(1,1))
                self.assertEqual(single['tests'][0],next(t for t in suite.suite(language) if t['id']=='G7'))
                one_id=rid
                full_tests=[t for t in suite.suite(language) if t['profile']=='glassnux-helper']
                full_id=self.store_comparison_run(app,full_tests,'full',language=language)
                comparison=app.compare([one_id,full_id])
                self.assertFalse(comparison['same_protocol'])
                self.assertEqual(comparison['common_tests'],1)
                group=next(p for p in comparison['profiles'] if p['id']=='glassnux-helper')
                self.assertEqual(group['scenario_counts'],[1,10])
                self.assertEqual([s['scope_planned'] for s in group['sessions']],[1,10])
                body['test_ids']=['D1','G5']
                body['settings'].update(repeats=2,profiles=['glassnux-helper','developpement'])
                rid=app.start(body)['run_id'];app.thread.join(15)
                self.assertFalse(app.thread.is_alive())
                mixed=app.store.get_run(rid)
                self.assertEqual([t['id'] for t in mixed['tests']],['G5','D1'])
                self.assertEqual(mixed['status'],'completed')
                self.assertEqual((mixed['summary']['success'],mixed['summary']['planned']),(4,4))
                self.assertEqual([(t['id'],t['repeat']) for t in mixed['trials']],[('G5',1),('D1',1),('G5',2),('D1',2)])
                self.assertEqual(sum('atlas_control' in t for t in mixed['trials']),2)
                app.start({},rid);app.thread.join(15)
                self.assertEqual(len(app.store.trials(rid,True)),4)
                compared=app.compare([one_id,rid])
                self.assertFalse(compared['same_protocol']);self.assertEqual(compared['common_tests'],0)
                archive=bench.export_session(app.store,rid)
                restored_id=bench.import_history(app.store,archive.read_bytes(),archive.name)['run_ids'][0]
                restored=app.store.get_run(restored_id)
                self.assertEqual(restored['tests'],mixed['tests'])
                self.assertEqual(restored['summary']['planned'],4)
                self.assertEqual(restored['comparison_key'],mixed['comparison_key'])
                self.assertTrue(app.compare([rid,restored_id])['same_protocol'])

    def test_unit_selection_survives_pause_and_retry_without_running_the_category(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine])
            ids=['G6','G7'];real_execute=bench.execute
            def pause_after_first(*args):
                result=real_execute(*args);app.cancel.set();return result
            body=dict(engine_id='test',model='futur-modele-inconnu',test_ids=ids,settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper']))
            with patch.object(bench,'execute',side_effect=pause_after_first):
                rid=app.start(body)['run_id'];app.thread.join(15)
            partial=app.store.get_run(rid)
            self.assertEqual(partial['status'],'paused')
            self.assertEqual([t['id'] for t in partial['summary']['missing']],['G7'])
            self.assertEqual(partial['summary']['planned'],2)
            app.start({},rid);app.thread.join(15)
            completed=app.store.get_run(rid)
            self.assertEqual(completed['summary']['success'],2)
            self.assertEqual([t['id'] for t in completed['trials']],ids)
            FakeEngine.mode='truncate'
            rid=app.start(dict(body,test_ids=['G7']))['run_id'];app.thread.join(15)
            self.assertEqual(app.store.get_run(rid)['summary']['failures'],1)
            FakeEngine.mode='normal'
            app.start(dict(retry_errors=True),rid);app.thread.join(15)
            self.assertEqual([t['id'] for t in app.store.get_run(rid)['tests']],['G7'])
            self.assertEqual(app.store.get_run(rid)['summary']['success'],1)
            self.assertEqual(len(app.store.trials(rid,True)),2)

    def test_scenario_catalogue_exposes_only_localized_ids_titles_and_categories(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);server=bench.Server(('127.0.0.1',0),app)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
            for language in ['fr','en']:
                req=urllib.request.Request(f'http://127.0.0.1:{server.server_port}/api/scenarios',headers={'X-Bench-Language':language})
                catalogue=json.load(urllib.request.urlopen(req))
                self.assertEqual(len(catalogue),30)
                self.assertEqual(catalogue,[{k:t[k] for k in ['id','profile','title']} for t in suite.suite(language)])
                self.assertTrue(all(set(t)=={'id','profile','title'} for t in catalogue))

    def test_failed_attempt_retry_preserved(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine]);FakeEngine.mode='disconnect'
            id_=app.start(dict(engine_id='test',model='futur-modele-inconnu',settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper'])))['run_id'];app.thread.join(15)
            self.assertEqual(app.store.get_run(id_)['summary']['failures'],1)
            self.assertEqual(len(app.store.get_run(id_)['summary']['missing']),9);FakeEngine.mode='normal'
            app.start(dict(retry_errors=True),id_);app.thread.join(15)
            self.assertEqual(app.store.get_run(id_)['summary']['success'],10);self.assertEqual(len(app.store.trials(id_,True)),11)
    def test_context_worker_and_unsupported(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine]);body=dict(engine_id='test',model='futur-modele-inconnu',kind='context',metadata=dict(context_length=32768),settings=dict(repeats=1,warmup=False,context_targets=[1024],context_near_limit=False))
            id_=app.start(body)['run_id'];app.thread.join(15);r=app.store.get_run(id_);self.assertEqual(r['summary']['success'],1)
            self.assertEqual(r['trials'][0]['turns'][0]['request']['max_tokens'],2048)
            e=dict(self.engine);e.pop('tokenize_path');app.write_engines([e]);id_=app.start(body)['run_id'];app.thread.join(15)
            self.assertEqual(app.store.get_run(id_)['summary']['unsupported'],1)
    def test_adaptive_contexts_compare_only_the_common_sizes(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine]);ids=[]
            for limit in [16384,32768]:
                body=dict(engine_id='test',model='futur-modele-inconnu',kind='context',metadata=dict(context_length=limit),settings=dict(repeats=1,warmup=False,context_targets=[1024,8192,32768]))
                rid=app.start(body)['run_id'];app.thread.join(15);ids.append(rid)
                r=app.store.get_run(rid);self.assertEqual(r['summary']['success'],3);self.assertEqual(r['status'],'completed')
                self.assertTrue(all(t['context']['tokenized_user_tokens']+2048+r['context_plan']['chat_margin']<=limit for t in r['trials']))
            comparison=app.compare(ids)
            self.assertEqual(comparison['common_tests'],2);self.assertFalse(comparison['same_protocol'])
            self.assertTrue(all(s['aggregate']['planned']==2 for s in comparison['sessions']))
            self.assertTrue(all(s['aggregate']['throughput']['prefill']['tps']>0 for s in comparison['sessions']))
    def test_comparison_rejects_global_protocol_mixing(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine]);ids=[]
            for limit in [1024,2048]:
                ids.append(app.start(dict(engine_id='test',model='futur-modele-inconnu',settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper'],max_tokens=limit)))['run_id']);app.thread.join(15)
            c=app.compare(ids);self.assertFalse(c['same_protocol']);self.assertEqual(c['common_tests'],10);self.assertTrue(c['warnings'])
    def test_configuration_change_prevents_resume(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine])
            id_=app.start(dict(engine_id='test',model='futur-modele-inconnu',settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper'])))['run_id'];app.thread.join(15)
            changed=dict(self.engine,output_field='max_completion_tokens');app.write_engines([changed])
            with self.assertRaises(bench.ConfigurationChanged) as err:app.start({},id_)
            self.assertIn('engine.output_field',[d['field'] for d in err.exception.differences])
            self.assertFalse(app.lock.locked())
    def test_resume_ignores_label_port_and_overridden_generation_defaults(self):
        before=dict(engine=dict(label='Ancien',base_url='http://localhost'),model_args=['server','--port','10001','--ctx-size','196608'],server_props=dict(default_generation_settings=dict(n_ctx=196608,n_predict=1,temperature=0.9,prompt='ancien',params=dict(top_p=0.8))))
        after=dict(engine=dict(label='Nouveau',base_url='http://localhost'),model_args=['server','--port=10002','--ctx-size','196608'],server_props=dict(default_generation_settings=dict(n_ctx=196608,n_predict=8192,temperature=0.2,prompt='nouveau',params=dict(top_p=1))))
        settings=bench.settings_from(dict(temperature=0.2,top_p=1))
        self.assertEqual(bench.resume_identity(before,settings),bench.resume_identity(after,settings))
        after['server_props']['default_generation_settings']['n_ctx']=65536
        self.assertTrue(bench.configuration_differences(bench.resume_identity(before,settings),bench.resume_identity(after,settings)))
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'Sampler',FakeSampler):
            n=[0]
            def snap(engine,entry,client):
                obj=self.fake_snapshot(engine,entry,client);n[0]+=1
                obj['server_props']['default_generation_settings'].update(n_predict=n[0],temperature=n[0]/10)
                return obj
            with patch.object(bench,'snapshot',side_effect=snap):
                app=bench.Application(temp);app.write_engines([self.engine])
                rid=app.start(dict(engine_id='test',model='futur-modele-inconnu',settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper'],temperature=0.2,top_p=1)))['run_id'];app.thread.join(15)
                original=app.store.get_run(rid)['config_id'];app.write_engines([dict(self.engine,label='Nom modifié')])
                app.start({},rid);app.thread.join(15)
                self.assertEqual(app.store.get_run(rid)['config_id'],original)
                self.assertEqual(app.store.get_run(rid)['summary']['attempted'],10)
    def test_pause_before_last_trial_reports_missing_and_resumes(self):
        count=[0]
        def guard(*args):
            count[0]+=1
            if count[0]==11:raise ValueError('Arrêt avant le dernier essai')
            return {}
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',side_effect=guard),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine])
            rid=app.start(dict(engine_id='test',model='futur-modele-inconnu',settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper'])))['run_id'];app.thread.join(15)
            r=app.store.get_run(rid);self.assertEqual(r['status'],'paused');self.assertEqual(r['summary']['attempted'],9)
            self.assertEqual([(t['id'],t['repeat']) for t in r['summary']['missing']],[('G10',1)])
            app.start({},rid);app.thread.join(15)
            r=app.store.get_run(rid);self.assertEqual(r['status'],'completed');self.assertEqual(len(app.store.trials(rid,True)),10)
    def test_cancel_after_last_trial_is_complete_and_failed_checks_are_retryable(self):
        real_execute=bench.execute;calls=[0]
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=self.fake_snapshot),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine])
            def execute(*args):
                result=real_execute(*args)
                if args[0].get('agent_contract')=='atlas_v2' and 'control_docs' not in args[0]:return result
                calls[0]+=1
                if calls[0]==1:
                    obj=json.loads(result['final']);obj['result']['models_implicated']=True;result['final']=json.dumps(obj);result['score'].update(success=False,objective_score_10=5)
                if calls[0]==10:app.cancel.set()
                return result
            with patch.object(bench,'execute',side_effect=execute):
                rid=app.start(dict(engine_id='test',model='futur-modele-inconnu',settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper'])))['run_id'];app.thread.join(15)
            r=app.store.get_run(rid);self.assertEqual(r['status'],'completed_with_errors');self.assertEqual(r['summary']['missing'],[])
            self.assertEqual(r['summary']['failed_checks'],1);self.assertEqual(r['summary']['failures'],0)
            app.store.update_run(rid,'paused')
            self.assertEqual(app.store.get_run(rid)['status'],'completed_with_errors')
            app.start(dict(retry_errors=True),rid);app.thread.join(15)
            self.assertEqual(app.store.get_run(rid)['status'],'completed');self.assertEqual(len(app.store.trials(rid,True)),11)
    def test_comparison_measures_partial_coverage_and_paired_deltas(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);ids=[];tests=suite.suite()[:2]
            for i in range(2):
                cfg=dict(identity=dict(model=str(i)),model=str(i),label=str(i),engine_id='test',engine_label='Test',family='Test',declared={})
                cid=app.store.save_config(cfg)
                data=dict(engine=dict(label='Test'),model=str(i),tests=tests,kind='quality',settings=bench.settings_from(dict(repeats=1,cache_policy='native' if i else 'disabled')),comparison_key=str(i))
                rid=app.store.create_run(cid,data);ids.append(rid)
                for j,t in enumerate(tests if i else tests[:1]):
                    trial=dict(id=t['id'],test_hash=t['test_hash'],profile=t['profile'],title=t['title'],repeat=1,status='complete',score=dict(success=True,objective_score_10=10),metrics=dict(prefill_server_tps=100*(i+1),decode_server_tps=None if i else 30,elapsed_s=10*(i+1) if not j else 999))
                    app.store.add_trial(rid,trial)
            c=app.compare(ids)
            self.assertFalse(c['same_protocol']);self.assertEqual(c['common_tests'],2)
            self.assertEqual(c['rows'][1]['values'][0]['n'],0)
            self.assertEqual(c['rows'][0]['values'][1]['prefill']['median'],200)
            self.assertEqual(c['paired']['duration']['tests'],1)
            self.assertEqual(c['paired']['duration']['means'],[10,20])
            self.assertEqual(c['paired']['duration']['deltas_percent'],[0,100])
            self.assertEqual(c['paired']['decode']['tests'],0)
            self.assertEqual(c['sessions'][0]['aggregate']['metrics']['prefill']['n'],1)
            self.assertEqual(c['protocol_differences'],[dict(field='cache_policy',values=['disabled','native'])])
    def stored_sample(self,test,seconds=1):
        box=suite.Sandbox(test)
        for name,args in tool_sequence(test):box.invoke(name,args)
        evidence=[c['arguments']['path'] for c in box.calls if c['valid'] and c['name']=='read_file']
        if any(c['name']=='search_docs' for c in box.calls):evidence+=list(test['docs'])
        final=json.dumps(dict(result=test['expected'],answer='Justification fondée sur les sources.',evidence=evidence))
        rate={'standard':100,'glassnux-helper':200,'developpement':300}[test['profile']]
        return dict(id=test['id'],test_hash=test['test_hash'],profile=test['profile'],title=test['title'],repeat=1,status='complete',final=final,tool_trace=box.calls,score=suite.score(test,final,box,'complete'),metrics=dict(elapsed_s=seconds,prefill_server_tokens=rate*seconds,prefill_server_s=seconds,prefill_server_calls=1,decode_server_tokens=rate*seconds,decode_server_s=seconds,decode_server_calls=1,turns=1),telemetry=dict(peaks=dict(gpu_used_mib=rate)))
    def store_comparison_run(self,app,tests,model,language='fr'):
        cid=app.store.save_config(dict(identity=dict(model=model),model=model,label=model,family=model,engine_id='test',engine_label='Test',declared={}))
        return app.store.create_run(cid,dict(engine=dict(label='Test'),model=model,tests=tests,kind='quality',settings=bench.settings_from(dict(repeats=1,language=language)),suite_version=suite.VERSION))
    def test_delete_session_removes_attempts_reviews_analysis_exports_and_preserves_neighbours(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);tests=suite.suite()[:1]
            first=self.store_comparison_run(app,tests,'same');other=self.store_comparison_run(app,tests,'same')
            for rid in [first,other]:
                for _ in range(2):
                    tid=app.store.add_trial(rid,self.stored_sample(tests[0]));app.store.review(tid,5,'Note')
                app.store.get_run(rid)
            exports=Path(temp)/'exports';exports.mkdir()
            for name in [first+'.zip','Modele_date_'+first+'.zip',other+'.zip','unrelated.zip']:(exports/name).write_bytes(b'zip')
            with app.store.connect() as db:
                db.execute('INSERT INTO imports VALUES(?,?)',('single',json.dumps([first])))
                db.execute('INSERT INTO imports VALUES(?,?)',('batch',json.dumps([first,other])))
                trial_ids=[r[0] for r in db.execute('SELECT id FROM trials WHERE run_id=?',(first,))]
            result=app.delete_run(first);self.assertEqual(result['exports_removed'],2)
            self.assertEqual(len(app.store.trials(other,True)),2);self.assertEqual(len(app.store.runs()),1)
            self.assertTrue((exports/(other+'.zip')).exists());self.assertTrue((exports/'unrelated.zip').exists())
            with app.store.connect() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0],2)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM analyses').fetchone()[0],2)
                self.assertIsNone(db.execute('SELECT 1 FROM imports WHERE sha=?',('single',)).fetchone())
                self.assertEqual(json.loads(db.execute('SELECT run_id FROM imports WHERE sha=?',('batch',)).fetchone()[0]),[other])
                self.assertEqual(db.execute('SELECT COUNT(*) FROM configurations').fetchone()[0],1)
            app.delete_run(other)
            with app.store.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM configurations').fetchone()[0],0)
            with self.assertRaises(ValueError):app.delete_run(first)
    def test_delete_is_blocked_while_running_and_export_failures_are_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);rid=self.store_comparison_run(app,suite.suite()[:1],'test')
            app.lock.acquire()
            try:
                with self.assertRaises(ValueError):app.delete_run(rid)
            finally:app.lock.release()
            app.store.update_run(rid,'running')
            with self.assertRaises(ValueError):app.delete_run(rid)
            self.assertFalse(app.lock.locked());app.store.update_run(rid,'paused')
            exports=Path(temp)/'exports';exports.mkdir();(exports/(rid+'.zip')).write_bytes(b'zip')
            with patch.object(Path,'unlink',side_effect=PermissionError('refus simulé')):result=app.delete_run(rid)
            self.assertTrue(result['ok']);self.assertTrue(result['warnings']);self.assertEqual(app.store.runs(),[])
            with self.assertRaises(ValueError):app.delete_run('../history.sqlite3')
    def test_http_delete_requires_csrf_and_removes_only_the_requested_session(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);rid=self.store_comparison_run(app,suite.suite()[:1],'test')
            other=self.store_comparison_run(app,suite.suite()[:1],'other')
            server=bench.Server(('127.0.0.1',0),app);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                url=f'http://127.0.0.1:{server.server_port}/api/delete';body=json.dumps(dict(run_id=rid)).encode()
                with self.assertRaises(urllib.error.HTTPError) as exc:urllib.request.urlopen(urllib.request.Request(url,data=body,headers={'Content-Type':'application/json'}))
                self.assertEqual(exc.exception.code,403);self.assertEqual(len(app.store.runs()),2)
                req=urllib.request.Request(url,data=body,headers={'Content-Type':'application/json','X-Bench-Token':server.token})
                with urllib.request.urlopen(req) as response:self.assertTrue(json.load(response)['ok'])
                self.assertEqual([r['id'] for r in app.store.runs()],[other])
            finally:server.shutdown();server.server_close()
    def test_deleted_native_import_can_be_imported_again(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);test=suite.suite()[0];rid=self.store_comparison_run(app,[test],'test')
            app.store.add_trial(rid,self.stored_sample(test));raw=bench.export_session(app.store,rid).read_bytes()
            imported=bench.import_history(app.store,raw,'result.zip')['run_ids'][0]
            app.delete_run(imported)
            result=bench.import_history(app.store,raw,'result.zip')
            self.assertFalse(result['duplicate']);self.assertEqual(len(result['run_ids']),1)
    def test_comparison_profiles_isolate_failures_rates_and_retry_cost(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);tests=suite.legacy_suite();ids=[]
            for i in range(2):
                rid=self.store_comparison_run(app,tests,str(i));ids.append(rid)
                for test in tests:
                    seconds={'standard':1,'glassnux-helper':2,'developpement':3}[test['profile']]
                    trial=self.stored_sample(test,seconds)
                    if test['id']=='G1' and i==0:
                        old=self.stored_sample(test,500);old.update(status='error',final='',error='Ancien échec');app.store.add_trial(rid,old)
                    if test['id']=='G1' and i==1:
                        trial=self.stored_sample(test,100);trial.update(status='error',final='',error='Limite de tours atteinte')
                        trial['tool_trace']*=4
                    app.store.add_trial(rid,trial)
            c=app.compare(ids);groups={g['id']:g for g in c['profiles']}
            self.assertEqual([g['label'] for g in c['profiles']],['Agent','Développement','Texte','Usage général (historique)'])
            self.assertTrue(all(g['common_tests']==4 for g in c['profiles'] if g['id']!='text'))
            helper=groups['glassnux-helper']['sessions']
            self.assertEqual(helper[0]['aggregate']['quality']['all_attempt_elapsed_s'],508)
            self.assertEqual(helper[1]['aggregate']['quality']['failed_elapsed_s'],100)
            self.assertEqual(helper[1]['aggregate']['quality']['loop_trials'],1)
            for profile,rate,seconds in [('standard',100,4),('developpement',300,12)]:
                for session in groups[profile]['sessions']:
                    a=session['aggregate'];self.assertEqual(a['quality']['success'],4)
                    self.assertEqual(a['quality']['failed_elapsed_s'],0);self.assertEqual(a['quality']['loop_trials'],0)
                    self.assertEqual(a['throughput']['prefill']['tps'],rate);self.assertEqual(a['gpu_peak_mib'],rate)
                    self.assertEqual(a['quality']['all_attempt_elapsed_s'],seconds)
            self.assertTrue(any('répétitions' in warning for warning in c['warnings']))
    def test_an_untested_profile_is_not_reported_as_zero_quality(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);ids=[]
            for i,tests in enumerate([suite.legacy_suite(),suite.legacy_suite()[:4]]):
                rid=self.store_comparison_run(app,tests,str(i));ids.append(rid)
                for test in tests:app.store.add_trial(rid,self.stored_sample(test))
            c=app.compare(ids);groups={g['id']:g for g in c['profiles']}
            self.assertTrue(groups['standard']['same_protocol']);self.assertEqual(groups['standard']['common_tests'],4)
            helper=groups['glassnux-helper'];self.assertEqual(helper['scenario_counts'],[4,0]);self.assertEqual(helper['common_tests'],0)
            self.assertTrue(all(s['aggregate']['quality']['success_rate'] is None for s in helper['sessions']))
            self.assertEqual(helper['sessions'][0]['scope_planned'],4);self.assertEqual(helper['sessions'][1]['scope_planned'],0)
    def test_different_scenario_fingerprints_keep_partial_profile_coverage_visible(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);ids=[]
            for i in range(2):
                tests=suite.legacy_suite()[:4]
                if i:tests[2]['test_hash']='other-protocol'
                rid=self.store_comparison_run(app,tests,str(i));ids.append(rid)
                for test in tests:app.store.add_trial(rid,self.stored_sample(test))
            general=next(g for g in app.compare(ids)['profiles'] if g['id']=='standard')
            self.assertEqual(general['common_tests'],3);self.assertEqual(general['scenario_counts'],[4,4]);self.assertFalse(general['same_protocol'])
            self.assertTrue(all(s['aggregate']['quality']['planned']==3 and s['scope_planned']==4 for s in general['sessions']))
    def test_export_filename_readable_safe_and_distinct(self):
        obj=dict(model='../../Bonsaï/2\r\n"',engine=dict(label='llama.cpp-PrismML'),created='2026-10-22T12:37:19+02:00',kind='quality',id='abc123')
        name=bench.export_filename(obj)
        self.assertTrue(name.startswith('Bonsai-2_llama.cpp-PrismML_20261022-123719_quality_'))
        self.assertNotRegex(name,r'[/\\\r\n"]')
        self.assertNotEqual(name,bench.export_filename(dict(obj,id='def456')))
    def test_identification_ini_wildcard_exact_alias_and_runtime_priority(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'models.ini'
            p.write_text('version = 1\n[*]\ncache-type-k = q8_0\ncache-type-v = q4_0\nn-gpu-layers = 99\n[Qwen]\nmodel = /models/Qwen-I-Quality.gguf\nctx-size = 196608\nspec-type = draft-mtp\n[Bonsai]\nmodel = /models/Ternary-Bonsai-PTQ1_0.gguf\nctx-size = 147456\ncache-type-k = q4_0\n')
            engine=dict(preset=str(p))
            qwen=identify_model(engine,dict(id='Qwen'));bonsai=identify_model(engine,dict(id='Bonsai',status=dict(value='loaded',args=['server','--ctx-size','65536'])))
            self.assertEqual(qwen['metadata']['context_length'],196608)
            self.assertEqual(qwen['metadata']['quantization'],'I-Quality')
            self.assertEqual(bonsai['metadata']['context_length'],65536)
            self.assertEqual(bonsai['metadata']['kv_cache'],'K q4_0 / V q4_0')
            self.assertEqual(bonsai['metadata']['quantization'],'PTQ1_0')
            self.assertEqual(bonsai['metadata']['offload'],'gpu-layers=99')
            self.assertIn('Aucune spéculation',bonsai['metadata']['mtp'])
            self.assertNotEqual(qwen['signature'],bonsai['signature'])
            unknown=identify_model(engine,dict(id='Autre'))
            self.assertFalse(unknown['metadata']);self.assertTrue(unknown['warnings'])
    def test_identification_freetoken_name_check_runtime_priority_and_no_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'model-active.conf';sentinel=Path(temp)/'should-not-exist'
            p.write_text('FT_NAME=KAT-Coder\nFT_MODEL="/models/KAT-Coder-NVFP4"\nFT_CONTEXT=180224\nFT_MEMORY_RATIO=0.8\nFT_MOE_CACHE="--moe-cache-mib 4992"\nIGNORED="$(touch '+str(sentinel)+')"\nMY_API_KEY=secret-key\n')
            engine=dict(environment_file=str(p))
            found=identify_model(engine,dict(id='KAT-Coder',status=dict(value='loaded',args=['ft','serve','--served-model-name','KAT-Coder','--max-seq-len-override','65536','--model-path','/models/New-NVFP4'])))
            self.assertEqual(found['metadata']['context_length'],65536)
            self.assertEqual(found['metadata']['weights'],'/models/New-NVFP4')
            self.assertEqual(found['metadata']['quantization'],'NVFP4')
            self.assertEqual(found['metadata']['moe_cache'],'4992 MiB')
            self.assertFalse(sentinel.exists());self.assertNotIn('secret-key',json.dumps(found))
            mismatch=identify_model(engine,dict(id='Qwen'))
            self.assertFalse(mismatch['metadata']);self.assertTrue(mismatch['warnings'])
    def test_identification_bad_file_does_not_block_runtime_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'bad.ini';p.write_text('not an ini')
            found=identify_model(dict(preset=str(p)),dict(id='Future',status=dict(value='loaded',args=['server','--model','/models/Future-Q4_K_M.gguf','--ctx-size','32768'])))
            self.assertEqual(found['metadata']['context_length'],32768)
            self.assertEqual(found['metadata']['quantization'],'Q4_K_M');self.assertTrue(found['warnings'])
    def test_engine_connection_failure_is_a_handled_protocol_error(self):
        client=self.client()
        with patch.object(client.opener,'open',side_effect=urllib.error.URLError(ConnectionRefusedError(111,'Connection refused'))):
            with self.assertRaises(ConnectionFailure) as error:client.models()
            self.assertIn('Connexion impossible au moteur',str(error.exception))
    def test_effective_ini_and_props_override_an_obsolete_registry_path(self):
        with tempfile.TemporaryDirectory() as temp:
            old=Path(temp)/'old.ini';new=Path(temp)/'current.ini'
            old.write_text('[Alias]\nmodel=/old-Q4_K_M.gguf\nctx-size=196608\n')
            new.write_text('version=1\n[*]\ncache-type-k=q8_0\n[Real-name]\nalias=Alias\nmodel=/new-PTQ1_0.gguf\nctx-size=131072\nparallel=2\n')
            found=identify_model(dict(preset=str(old)),dict(id='Alias',status=dict(value='loaded',args=['server','--model-draft','/mtp-Q8_0.gguf','--spec-type','draft-mtp'])),runtime=dict(preset=str(new)),props=dict(model_alias='Alias',model_path='/new-PTQ1_0.gguf',default_generation_settings=dict(n_ctx=65536)))
            self.assertEqual(found['metadata']['context_length'],65536)
            self.assertEqual(found['metadata']['weights'],'/new-PTQ1_0.gguf')
            self.assertIn('spec-draft-model=/mtp-Q8_0.gguf',found['metadata']['mtp'])
            self.assertNotIn(str(old),' '.join(found['sources']))
    def test_freetoken_runtime_environment_and_unit_variables(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'model-active.conf';p.write_text('FT_NAME=KAT\nFT_MODEL=/new-KAT-NVFP4\nFT_CONTEXT=180224\nFT_QUANT_ARGS="--quant-backend moe.nvfp4=triton"\n')
            runtime=dict(environment_files=[str(p)],environment=dict(FT_CONTEXT='65536'),argv=['ft','serve','--served-model-name','${FT_NAME}','--model-path','${FT_MODEL}','--max-seq-len-override','${FT_CONTEXT}'])
            found=identify_model(dict(environment_file='/obsolete.conf'),dict(id='KAT'),runtime=runtime)
            self.assertEqual(found['metadata']['context_length'],65536)
            self.assertEqual(found['metadata']['weights'],'/new-KAT-NVFP4')
            self.assertEqual(found['field_status']['quantization'],'observed')
    def test_gguf_header_fills_family_without_loading_tensors(self):
        import struct
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'Future-Q4_K_M.gguf'
            string=lambda s:struct.pack('<Q',len(s.encode()))+s.encode()
            fields=[('general.architecture','qwen3next'),('general.basename','Qwen-Future')]
            with path.open('wb') as f:
                f.write(b'GGUF'+struct.pack('<IQQ',3,0,len(fields)))
                for key,value in fields:f.write(string(key)+struct.pack('<I',8)+string(value))
                f.seek(64*1024*1024);f.write(b'\0')
            found=identify_model({},dict(id='Future',status=dict(value='loaded',args=['server','--model',str(path)])))
            self.assertEqual(found['metadata']['family'],'Qwen-Future')
            self.assertEqual(found['field_status']['family'],'observed')
            self.assertEqual(found['field_status']['context_length'],'unavailable')
    def test_start_rejects_stale_identification_and_keeps_runtime_values(self):
        def snap(engine,entry,client):
            obj=self.fake_snapshot(engine,entry,client)
            obj['identification']=dict(metadata=dict(context_length=65536),field_status=dict(context_length='observed'),selection=dict(engine_id='test',base_url=engine['base_url'],model=entry['id']),signature='fresh')
            return obj
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'snapshot',side_effect=snap),patch.object(bench,'Sampler',FakeSampler):
            app=bench.Application(temp);app.write_engines([self.engine])
            body=dict(engine_id='test',model='futur-modele-inconnu',metadata=dict(context_length=196608),detection_signature='old',settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper']))
            with self.assertRaisesRegex(ValueError,'paramètres du modèle ont changé'):app.start(body)
            self.assertFalse(app.lock.locked())
            body['detection_signature']='fresh';rid=app.start(body)['run_id'];app.thread.join(15)
            self.assertEqual(app.store.get_run(rid)['declared']['context_length'],65536)
    def test_performance_has_no_quality_score(self):
        r=bench.execute(bench.performance_suite()[0],self.client(),'futur-modele-inconnu',bench.settings_from({}))
        self.assertEqual(r['status'],'complete');self.assertNotIn('objective_score_10',r['score']);self.assertTrue(r['score']['success'])
    def test_configuration_drift_pauses_before_measurement(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(bench,'exclusive',return_value={}),patch.object(bench,'Sampler',FakeSampler):
            path=Path(temp)/'active.conf';path.write_text('FT_CONTEXT=196608\n')
            def snap(engine,entry,client):
                obj=self.fake_snapshot(engine,entry,client);obj['config_snapshots']={str(path):path.read_text()};path.write_text('FT_CONTEXT=65536\n');return obj
            with patch.object(bench,'snapshot',side_effect=snap):
                app=bench.Application(temp);app.write_engines([self.engine]);id_=app.start(dict(engine_id='test',model='futur-modele-inconnu',settings=dict(repeats=1,warmup=False,profiles=['glassnux-helper'])))['run_id'];app.thread.join(15)
                r=app.store.get_run(id_);self.assertEqual(r['status'],'paused');self.assertEqual(r['summary']['attempted'],0);self.assertIn('configuration du moteur a changé',r['last_error'])
    def test_legacy_imports_and_empty_statistics(self):
        with tempfile.TemporaryDirectory() as temp:
            store=bench.Store(temp)
            old=dict(metadata=dict(model='Ancien',engine='standard',suite_sha256='v1',settings=dict(repeats=1)),results=[dict(id='Z1',profile='zircon',title='Ancien test',repeat=1,prompt='test',turns=[],final='réponse',elapsed_s=3,score=dict(status='complete',objective_score_10=8))])
            a=bench.import_history(store,json.dumps(old).encode(),'ancien.json');self.assertTrue(store.get_run(a['run_ids'][0])['legacy'])
            nina=dict(settings=dict(url='http://localhost:1234/v1',apiKey='must-hide'),results=[dict(model='Nina modèle',taskName='Test',prompt='p',run=1,output='texte',score=4,scoreSource='manual',totalMs=200,genTps=10)])
            b=bench.import_history(store,json.dumps(nina).encode(),'nina.json');r=store.get_run(b['run_ids'][0]);self.assertIsNone(r['summary']['objective_score']);self.assertEqual(r['trials'][0]['legacy_rating']['score'],4)
            self.assertNotIn('must-hide',json.dumps(r))
    def test_http_origin_csrf_and_export(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);server=bench.Server(('127.0.0.1',0),app);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();url=f'http://127.0.0.1:{server.server_port}'
            try:
                with urllib.request.urlopen(url+'/api/state') as r:token=json.load(r)['csrf']
                def post(headers):
                    return urllib.request.urlopen(urllib.request.Request(url+'/api/stop',data=b'{}',headers={'Content-Type':'application/json',**headers}))
                for headers in [{},{'X-Bench-Token':token,'Origin':'https://malicious.example'},{'X-Bench-Token':token,'Host':'malicious.example'}]:
                    with self.assertRaises(urllib.error.HTTPError) as err:post(headers)
                    self.assertEqual(err.exception.code,403)
                with post({'X-Bench-Token':token}) as r:self.assertEqual(r.status,200)
                with urllib.request.urlopen(url+'/') as r:self.assertIn(b'Local Lab Benchmark',r.read());self.assertIn("frame-ancestors 'none'",r.headers['Content-Security-Policy'])
                cfg=dict(identity={},label='Bonsai',family='Bonsai',model='Bonsai',engine_id='test',engine_label='PrismML',declared={})
                cid=app.store.save_config(cfg)
                rid=app.store.create_run(cid,dict(model='Bonsai',engine=dict(label='PrismML'),kind='quality',settings=dict(repeats=1),tests=suite.suite()[:1]))
                with urllib.request.urlopen(url+'/api/export?id='+rid) as r:
                    self.assertIn('Bonsai_PrismML_',r.headers['Content-Disposition'])
                    self.assertEqual(r.headers['Content-Type'],'application/zip')
                    self.assertIsNone(zipfile.ZipFile(io.BytesIO(r.read())).testzip())
                differences=[dict(field='server_props.n_ctx',before=196608,after=65536)]
                with patch.object(app,'start',side_effect=bench.ConfigurationChanged(differences)):
                    request=urllib.request.Request(url+'/api/resume',data=json.dumps(dict(run_id=rid)).encode(),headers={'Content-Type':'application/json','X-Bench-Token':token})
                    with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(request)
                    self.assertEqual(error.exception.code,409)
                    detail=json.loads(error.exception.read());self.assertEqual(detail['differences'],differences)
                with patch.object(app,'discover',side_effect=ConnectionFailure('Connexion impossible au moteur')):
                    request=urllib.request.Request(url+'/api/discover',data=b'{"engine_id":"test"}',headers={'Content-Type':'application/json','X-Bench-Token':token})
                    with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(request)
                    self.assertEqual(error.exception.code,503)
                    self.assertEqual(json.loads(error.exception.read())['code'],'engine_unreachable')
            finally:server.shutdown();server.server_close()

if __name__=='__main__':unittest.main(verbosity=2)
