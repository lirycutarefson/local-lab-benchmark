"""Incidents, traces HTTP et paramètres FreeToken, sans moteur réel."""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bench
import suite
import system_info
from protocol import Client,EngineIncident,ConnectionFailure
import test_bench as fixtures

class IncidentTests(unittest.TestCase):
    setUpClass=classmethod(fixtures.BenchTests.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.BenchTests.tearDownClass.__func__)
    setUp=fixtures.BenchTests.setUp
    fake_snapshot=fixtures.BenchTests.fake_snapshot

    def start_app(self,temp,ids,**settings):
        app=bench.Application(temp);app.write_engines([self.engine])
        profiles=[p for p in suite.PROFILES if any(t['profile']==p and t['id'] in ids for t in suite.suite())]
        rid=app.start(dict(engine_id='test',model='futur-modele-inconnu',test_ids=ids,
                           settings=dict(repeats=1,warmup=False,profiles=profiles,**settings)))['run_id']
        app.thread.join(15);self.assertFalse(app.thread.is_alive())
        return app,rid,app.store.get_run(rid)

    def patches(self):
        from contextlib import ExitStack
        stack=ExitStack();stack.enter_context(patch.object(bench,'exclusive',return_value={}))
        stack.enter_context(patch.object(bench,'snapshot',side_effect=self.fake_snapshot));stack.enter_context(patch.object(bench,'Sampler',fixtures.FakeSampler))
        return stack

    def test_all_multiturn_archives_match_wire_in_both_languages(self):
        for language in ['fr','en']:
            for id_ in ['G3','G6','G7','D1','D3','D4']:
                with self.subTest(language=language,id=id_):
                    fixtures.FakeEngine.captured=[];test=next(t for t in suite.suite(language) if t['id']==id_)
                    trial=bench.execute(test,Client(self.engine),'futur-modele-inconnu',bench.settings_from(dict(language=language)))
                    self.assertTrue(trial['score']['success'],trial['error'])
                    self.assertEqual([t['request'] for t in trial['turns']],[p for path,p in fixtures.FakeEngine.captured])
                    first=copy.deepcopy(trial['turns'][0]['request'])
                    if len(trial['turns'])>1:trial['turns'][-1]['request']['messages'].append(dict(role='user',content='mutation'))
                    self.assertEqual(trial['turns'][0]['request'],first)
                    self.assertTrue(all(t['started_at']<=t['finished_at'] for t in trial['turns']))

    def test_g5_disconnect_stops_before_control_and_next_test_and_exports(self):
        with tempfile.TemporaryDirectory() as temp,self.patches():
            fixtures.FakeEngine.mode='disconnect';app,rid,run=self.start_app(temp,['G5','G6'])
            self.assertEqual(run['status'],'paused');self.assertEqual(run['summary']['attempted'],1)
            self.assertEqual(run['summary']['missing'][0]['id'],'G6');self.assertEqual(len(fixtures.FakeEngine.captured),1)
            trial=run['trials'][0];self.assertTrue(trial['technical_error']);self.assertNotIn('atlas_control',trial)
            self.assertEqual(trial['turns'][0]['request'],fixtures.FakeEngine.captured[0][1])
            self.assertFalse(trial['turns'][0]['response']['stream_complete'])
            import zipfile
            with zipfile.ZipFile(bench.export_session(app.store,rid)) as z:
                saved=json.loads(z.read('local-lab-benchmark.json'))['session']
                self.assertEqual(saved['technical_stop'],run['technical_stop']);self.assertEqual(saved['trials'][0]['turns'],trial['turns'])
            fixtures.FakeEngine.mode='normal';app.start(dict(retry_errors=True),rid);app.thread.join(15)
            restored=app.store.get_run(rid);self.assertEqual(restored['status'],'completed');self.assertNotIn('technical_stop',restored)
            self.assertEqual(restored['summary']['success'],2);self.assertEqual(len(app.store.trials(rid,True)),3)

    def test_last_trial_incident_remains_paused_and_retryable(self):
        with tempfile.TemporaryDirectory() as temp,self.patches():
            fixtures.FakeEngine.mode='disconnect';app,rid,run=self.start_app(temp,['G7'])
            self.assertEqual(run['status'],'paused');self.assertEqual(run['summary']['missing'],[])
            fixtures.FakeEngine.mode='normal';app.start(dict(retry_errors=True),rid);app.thread.join(15)
            self.assertEqual(app.store.get_run(rid)['status'],'completed')

    def test_model_truncation_is_not_a_transport_incident(self):
        with tempfile.TemporaryDirectory() as temp,self.patches():
            fixtures.FakeEngine.mode='truncate';app,rid,run=self.start_app(temp,['G5','G7'])
            self.assertEqual(run['status'],'completed_with_errors');self.assertEqual(run['summary']['attempted'],2)
            self.assertNotIn('technical_stop',run);self.assertIn('atlas_control',run['trials'][0])
            self.assertTrue(all(not t['technical_error'] for t in run['trials']))

    def test_prefix_incident_trace_and_no_measured_generation(self):
        with tempfile.TemporaryDirectory() as temp,self.patches():
            fixtures.FakeEngine.mode='disconnect';app,rid,run=self.start_app(temp,['G5','G6'],cache_policy='reuse')
            self.assertEqual(len(fixtures.FakeEngine.captured),1);trial=run['trials'][0]
            self.assertEqual(trial['turns'],[]);self.assertEqual(run['technical_stop']['phase'],'cache_prefix')
            self.assertEqual(trial['auxiliary_turns'][0]['request'],fixtures.FakeEngine.captured[0][1]);self.assertEqual(trial['auxiliary_turns'][0]['request']['max_tokens'],32)

    def test_warmup_incident_is_preserved_without_attempting_a_test(self):
        with tempfile.TemporaryDirectory() as temp,self.patches():
            app=bench.Application(temp);app.write_engines([self.engine]);fixtures.FakeEngine.mode='disconnect'
            rid=app.start(dict(engine_id='test',model='futur-modele-inconnu',test_ids=['G7'],settings=dict(repeats=1,warmup=True,profiles=['glassnux-helper'])))['run_id'];app.thread.join(15)
            run=app.store.get_run(rid);self.assertEqual(run['summary']['attempted'],0);self.assertEqual(run['status'],'paused')
            event=next(e for e in run['events'] if e['event']=='warmup');self.assertEqual(event['turns'][0]['request'],fixtures.FakeEngine.captured[0][1])
            self.assertTrue(event['turns'][0]['technical_error']);self.assertFalse(app.lock.locked())

    def test_successful_auxiliary_calls_are_archived_and_excluded_from_metrics(self):
        with tempfile.TemporaryDirectory() as temp,self.patches():
            app,rid,run=self.start_app(temp,['G5'],cache_policy='reuse')
            trial=run['trials'][0];witness=trial['atlas_control']
            all_turns=trial['auxiliary_turns']+trial['turns']+witness['auxiliary_turns']+witness['turns']
            self.assertEqual([t['request'] for t in all_turns],[p for path,p in fixtures.FakeEngine.captured])
            self.assertEqual(trial['metrics']['turns'],len(trial['turns']));self.assertFalse(witness['scored'])

    def test_control_incident_stops_and_can_be_retried_even_when_main_passed(self):
        original=Client.chat
        def fail_control(client,payload):
            if len(fixtures.FakeEngine.captured)==2:raise ConnectionFailure('control disconnected')
            return original(client,payload)
        with tempfile.TemporaryDirectory() as temp,self.patches():
            with patch.object(Client,'chat',fail_control):app,rid,run=self.start_app(temp,['G5','G6'])
            self.assertEqual(len(fixtures.FakeEngine.captured),2);self.assertEqual(run['summary']['success'],1)
            self.assertTrue(run['trials'][0]['atlas_control']['technical_error']);self.assertEqual(run['technical_stop']['phase'],'atlas_control')
            self.assertEqual(len(run['trials'][0]['atlas_control']['turns']),1)
            self.assertNotIn('response',run['trials'][0]['atlas_control']['turns'][0])
            app.start(dict(retry_errors=True),rid);app.thread.join(15)
            self.assertEqual(app.store.get_run(rid)['summary']['success'],2)

    def test_http_error_is_technical_and_records_status_without_headers(self):
        client=Client(self.engine);request=client.body('x',[dict(role='user',content='test')],bench.settings_from({}));turns=[]
        error=urllib.error.HTTPError(client.base,503,'down',{},io.BytesIO(b'engine unavailable'))
        with patch.object(client.opener,'open',side_effect=error),self.assertRaises(EngineIncident):bench.chat_turn(client,request,turns)
        self.assertEqual(turns[0]['http_status'],503);self.assertTrue(turns[0]['technical_error'])
        self.assertEqual(turns[0]['request'],request);self.assertNotIn('headers',turns[0])

    def test_malformed_stream_preserves_raw_event_and_partial_tool_fragments(self):
        class Response(io.BytesIO):
            status=200;headers={'Content-Type':'text/event-stream'}
        chunk=dict(choices=[dict(delta=dict(tool_calls=[dict(index=0,id='call_x',function=dict(name='read_file',arguments='{"path":'))]))])
        raw=('data: '+json.dumps(chunk)+'\n\ndata: {invalid\n\n').encode()
        client=Client(self.engine);turns=[]
        with patch.object(client,'request',return_value=Response(raw)),self.assertRaises(EngineIncident):bench.chat_turn(client,{},turns)
        response=turns[0]['response'];self.assertEqual(response['unparsed_events'],['{invalid'])
        self.assertEqual(response['tool_calls'][0]['function']['arguments'],'{"path":');self.assertGreaterEqual(response['elapsed_s'],0)

class FreeTokenSamplingTests(unittest.TestCase):
    def test_recent_ini_and_active_arguments_precede_model_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);model=folder/'model';model.mkdir()
            generation=model/'generation_config.json';generation.write_text(json.dumps(dict(temperature=0.4,top_p=0.8,top_k=40,min_p=0.05,repetition_penalty=1.1)))
            ini=folder/'models.ini';ini.write_text(f'[DEFAULT]\ncontext=163840\nsampling_defaults=model\n[KAT]\nmodel_path={model}\nserved_model_name=kat-active\ntemperature=0.9\ntop_p=0.95\ntop_k=20\n[Ornith]\nmodel_path=/foreign\ntemperature=0.6\n')
            engine=dict(id='ft',preset=str(ini));runtime=dict(argv=['ft','serve','--served-model-name','kat-active','--temperature','0.7'])
            identified=system_info.identify_model(engine,dict(id='kat-active'),runtime)
            info=bench.sampling_info(dict(identification=identified),{})
            self.assertEqual(identified['metadata']['context_length'],163840);self.assertEqual(identified['metadata']['weights'],str(model))
            self.assertEqual(info['native']['temperature'],0.7);self.assertEqual(info['native']['top_p'],0.95);self.assertEqual(info['native']['top_k'],20)
            self.assertEqual(info['native']['min_p'],0.05);self.assertEqual(info['native']['repeat_penalty'],1.1)
            self.assertIn('Arguments',info['sources']['temperature']);self.assertIn(str(ini),info['sources']['top_k']);self.assertIn('generation_config.json',info['sources']['min_p'])
            self.assertEqual(identified['config_files'],[str(ini),str(generation)])
            overridden=bench.sampling_info(dict(identification=identified),dict(temperature=0.2));self.assertEqual(overridden['effective']['temperature'],0.2)
            request=Client(dict(base_url='http://localhost:1',adapter='openai')).body('kat-active',[],bench.settings_from({}))
            self.assertNotIn('temperature',request);self.assertNotIn('top_p',request)
            foreign=system_info.identify_model(engine,dict(id='unknown'),runtime)
            self.assertNotIn('temperature',foreign['observed']);self.assertNotIn('weights',foreign['metadata'])

    def test_legacy_conf_sampling_and_no_shell_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);conf=folder/'model.conf';sentinel=folder/'sentinel'
            conf.write_text(f'FT_NAME=kat\nFT_TEMPERATURE=0.9\nFT_TOP_P=0.95\nFT_TOP_K=20\nFT_MIN_P=0.03\nIGNORED="$(touch {sentinel})"\n')
            identified=system_info.identify_model(dict(environment_file=str(conf)),dict(id='kat'),dict(argv=[]))
            native=bench.sampling_info(dict(identification=identified),{})['native'];self.assertEqual(native['temperature'],0.9);self.assertEqual(native['min_p'],0.03)
            self.assertFalse(sentinel.exists())
            foreign=system_info.identify_model(dict(environment_file=str(conf)),dict(id='other'),dict(argv=[]))
            self.assertEqual(foreign['observed'],{})

    def test_static_launcher_config_discovery_and_snapshots_without_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);ini=folder/'models.ini';ini.write_text('[kat]\ntemperature=0.9\ntop_k=20\n')
            launcher=folder/'freetoken-launcher';sentinel=folder/'sentinel';launcher.write_text(f'from pathlib import Path\nCONFIG=Path({str(ini)!r})\nraise RuntimeError("must not run")\nPath({str(sentinel)!r}).touch()\n')
            runtime=dict(argv=['ft','serve','--served-model-name','kat'],configured_argv=[str(launcher),'kat'])
            self.assertEqual(system_info.model_preset({},runtime),str(ini));self.assertFalse(sentinel.exists())
            client=Client(dict(base_url='http://localhost:1'))
            with patch.object(system_info,'runtime_info',return_value=runtime),patch.object(system_info,'run',return_value=None):snap=system_info.snapshot({},dict(id='kat'),client)
            self.assertIn(str(ini),snap['config_snapshots']);self.assertEqual(bench.sampling_info(snap,{})['native']['temperature'],0.9)

    def test_unknown_model_sampling_mode_does_not_claim_hf_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);(folder/'generation_config.json').write_text('{"temperature":0.9}')
            identified=system_info.identify_model({},dict(id='kat'),dict(argv=['ft','serve','--model-path',temp,'--served-model-name','kat']))
            self.assertIsNone(bench.sampling_info(dict(identification=identified),{})['native']['temperature'])
