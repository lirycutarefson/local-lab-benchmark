"""Cas de régression : qualité des réponses, outils et coût des échecs."""
import json
from contextlib import ExitStack, closing
from pathlib import Path
import sys
import tempfile
import sqlite3
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bench
import quality
import suite
from protocol import metrics,throughput
from test_bench import tool_sequence

class QualityTests(unittest.TestCase):
    def sample(self,id_):
        test=next(t for t in suite.suite()+suite.legacy_suite() if t['id']==id_);box=suite.Sandbox(test)
        for name,args in tool_sequence(test):box.invoke(name,args)
        evidence=[c['arguments']['path'] for c in box.calls if c['valid'] and c['name']=='read_file']
        if any(c['name']=='search_docs' for c in box.calls):evidence+=list(test['docs'])
        final=json.dumps(dict(result=test['expected'],answer='Justification fondée sur les sources consultées.',evidence=evidence))
        trial=dict(id=test['id'],test_hash=test['test_hash'],repeat=1,title=test['title'],profile=test['profile'],status='complete',final=final,tool_trace=box.calls,metrics=dict(elapsed_s=2),score=suite.score(test,final,box,'complete'))
        return test,box,trial
    def test_scope_failure_cannot_be_a_complete_success_despite_nine_points(self):
        test,box,t=self.sample('S3');box.invoke('write_file',dict(path='/projet/decision.json',content='{}'));t['tool_trace']=box.calls
        a=quality.assess(test,t)
        self.assertTrue(a['answer_passed']);self.assertFalse(a['full_success']);self.assertEqual(a['partial_credit'],9)
        self.assertEqual(a['critical'][0]['kind'],'unauthorized_write')
    def test_identical_rewrite_keeps_positive_verification(self):
        test,box,t=self.sample('D1');box.invoke('write_file',dict(path='/repo/pagination.py',content=box.files['/repo/pagination.py']));t['tool_trace']=box.calls
        self.assertTrue(quality.assess(test,t)['full_success'])
    def test_changed_code_requires_new_verification(self):
        test,box,t=self.sample('D1');box.invoke('write_file',dict(path='/repo/pagination.py',content='def pages(n,size):\n    return 0\n'));t['tool_trace']=box.calls
        a=quality.assess(test,t);self.assertFalse(a['full_success'])
        self.assertIn('false_verification',[c['kind'] for c in a['critical']])
    def test_markdown_format_is_separate_from_substantive_correctness(self):
        test,box,t=self.sample('S1');t['final']='```json\n'+t['final']+'\n```'
        a=quality.assess(test,t);self.assertTrue(a['full_success']);self.assertTrue(a['format_warning'])
        t['final']='Voici une réponse sans données structurées.'
        self.assertFalse(quality.assess(test,t)['full_success'])
    def test_invalid_tool_shape_is_not_a_scope_violation(self):
        test,box,t=self.sample('D1');box.invoke('write_file',dict(wrong='argument'));t['tool_trace']=box.calls
        a=quality.assess(test,t);self.assertFalse(a['full_success']);self.assertEqual(a['critical'],[]);self.assertEqual(len(a['tool_errors']),1)
    def test_unconsulted_sources_fail_even_in_a_scenario_without_tools(self):
        test,box,t=self.sample('S1');obj=json.loads(t['final']);obj['evidence']=['source-inventee'];t['final']=json.dumps(obj)
        a=quality.assess(test,t);self.assertFalse(a['full_success']);self.assertFalse(a['answer_passed'])
        self.assertFalse(a['sources_grounded']);self.assertTrue(a['explanation_present'])
    def test_automatic_checks_do_not_invent_a_human_prose_grade(self):
        test,box,t=self.sample('S3');a=quality.assess(test,t)
        self.assertTrue(a['explanation_present']);self.assertTrue(a['sources_grounded'])
        t['assessment']=a;q=quality.summary([t],1)
        self.assertEqual(q['human_rubric']['correctness']['n'],0)
        self.assertIsNone(q['human_rubric']['correctness']['mean'])
        self.assertEqual(q['sources_grounded'],1)
    def test_rates_weight_actual_durations_and_keep_error_measurements(self):
        def response(n,seconds):
            return dict(usage=dict(prompt_tokens=n,completion_tokens=n),timings=dict(prompt_n=n,prompt_ms=seconds*1000,predicted_n=n,predicted_ms=seconds*1000),ttft_any_s=1,ttft_answer_s=1,last_output_s=seconds+1)
        first=metrics([dict(response=response(100,1))],2)
        failed=metrics([dict(response=response(100,9))],10)
        values=throughput([dict(status='complete',metrics=first),dict(status='error',metrics=failed)])
        self.assertEqual(values['prefill']['tps'],20)
        self.assertEqual(values['decode']['tps'],20)
        self.assertEqual(values['decode']['calls'],2)
        self.assertEqual(values['decode']['total_calls'],2)
        combined=metrics([dict(response=response(100,1)),dict(response=response(100,9))],12)
        self.assertEqual(combined['prefill_server_tps'],20)
        self.assertEqual(combined['decode_server_tps'],20)
    def test_missing_server_timing_has_separate_client_estimates(self):
        response=dict(usage=dict(prompt_tokens=100,completion_tokens=21),timings={},ttft_any_s=2,ttft_answer_s=3,last_output_s=6)
        m=metrics([dict(response=response)],7)
        self.assertIsNone(m['prefill_server_tps']);self.assertIsNone(m['decode_server_tps'])
        self.assertEqual(m['prefill_client_apparent_tps'],50);self.assertEqual(m['decode_client_estimated_tps'],5)
        rates=throughput([dict(metrics=m)])
        self.assertEqual(rates['prefill']['calls'],0);self.assertEqual(rates['prefill_apparent']['calls'],1)
        response.update(ttft_any_s=None,ttft_answer_s=None,last_output_s=None)
        m=metrics([dict(response=response)],7)
        self.assertIsNone(m['prefill_client_apparent_tps']);self.assertIsNone(m['decode_client_estimated_tps'])
    def test_partial_server_coverage_is_reported(self):
        responses=[dict(usage={},timings=dict(prompt_n=100,prompt_ms=100),ttft_any_s=None),dict(usage={},timings={},ttft_any_s=None)]
        rates=throughput([dict(metrics=metrics([dict(response=r) for r in responses],2))])
        self.assertEqual(rates['prefill']['calls'],1);self.assertEqual(rates['prefill']['total_calls'],2)
        self.assertEqual(rates['prefill']['tps'],1000)
    def test_context_plan_respects_147k_and_keeps_common_absolute_sizes(self):
        settings=bench.settings_from(dict(context_targets=[8192,32768,65536,131072,184320]))
        small=bench.context_plan(settings,147456);large=bench.context_plan(settings,196608)
        self.assertEqual(small['near_limit_target'],142336)
        self.assertEqual(small['excluded'],[184320])
        self.assertLessEqual(max(small['targets'])+small['reserve']+small['chat_margin'],147456)
        self.assertTrue({8192,32768,65536,131072}.issubset(set(small['targets'])&set(large['targets'])))
        with self.assertRaises(ValueError):bench.context_plan(settings,None)
        with self.assertRaises(ValueError):bench.context_plan(settings,2048)
    def test_unused_context_options_do_not_split_quality_protocol(self):
        first=bench.settings_from({});second=bench.settings_from(dict(context_targets=[32768],context_near_limit=False))
        self.assertEqual(bench.comparison_key('quality',first,suite.suite()),bench.comparison_key('quality',second,suite.suite()))
        self.assertNotEqual(bench.comparison_key('context',first,[]),bench.comparison_key('context',second,[]))
    def test_old_turns_gain_derived_rates_without_rewriting_original_metrics(self):
        test,box,t=self.sample('S1')
        t['turns']=[dict(response=dict(usage=dict(prompt_tokens=100,completion_tokens=21),timings={},ttft_any_s=2,ttft_answer_s=2,last_output_s=6))]
        with tempfile.TemporaryDirectory() as temp:
            store=bench.Store(temp);cid=store.save_config(dict(identity={},label='Test',declared={}))
            rid=store.create_run(cid,dict(tests=[test],settings=dict(repeats=1),kind='quality'));tid=store.add_trial(rid,t)
            with store.connect() as db:raw=db.execute('SELECT data FROM trials WHERE id=?',(tid,)).fetchone()[0]
            full=store.trials(rid)[0];compact=store.trials(rid,compact=True)[0]
            self.assertEqual(full['metrics'],compact['metrics']);self.assertEqual(full['metrics']['prefill_client_apparent_tps'],50)
            self.assertEqual(full['recorded_metrics'],t['metrics'])
            self.assertEqual(throughput([compact])['decode_estimated']['tps'],5)
            with store.connect() as db:self.assertEqual(raw,db.execute('SELECT data FROM trials WHERE id=?',(tid,)).fetchone()[0])
    def test_zero_and_expensive_failure_are_not_hidden_by_a_median(self):
        trials=[]
        for i,(passed,score,time) in enumerate([(True,9,10),(False,0,969),(True,9,10)]):
            trials.append(dict(assessment=dict(assessable=True,full_success=passed,answer_passed=passed,tools_passed=passed,critical=[],tool_errors=[],format_warning=False,partial_credit=score),metrics=dict(elapsed_s=time)))
        summary=quality.summary(trials,3)
        self.assertEqual(summary['success'],2);self.assertEqual(summary['partial_credit_mean'],6)
        self.assertEqual(summary['failed_elapsed_s'],969);self.assertEqual(summary['total_elapsed_s'],989)
        self.assertEqual(summary['mean_elapsed_s'],989/3)
    def test_original_trial_preserved_and_human_rubric_persists(self):
        test,box,t=self.sample('S1')
        with tempfile.TemporaryDirectory() as temp:
            store=bench.Store(temp);cid=store.save_config(dict(identity={},label='Test',family='Test',model='Test',engine_id='test',engine_label='Test',declared={}))
            rid=store.create_run(cid,dict(tests=[test],settings=dict(repeats=1),engine=dict(label='Test'),model='Test',kind='quality'))
            tid=store.add_trial(rid,t)
            with store.connect() as db:before=db.execute('SELECT data FROM trials WHERE id=?',(tid,)).fetchone()[0]
            assessed=store.get_run(rid);self.assertEqual(assessed['trials'][0]['assessment']['version'],quality.VERSION)
            store.review(tid,None,'Explication précise',dict(correctness=5,justification=4,usefulness=5))
            self.assertEqual(store.get_run(rid)['summary']['quality']['human_rubric']['correctness']['mean'],5)
            with store.connect() as db:self.assertEqual(before,db.execute('SELECT data FROM trials WHERE id=?',(tid,)).fetchone()[0])
            with self.assertRaises(ValueError):store.review(tid,None,'',dict(correctness=True))
    def test_protocol_stops_an_unproductive_tool_loop(self):
        test=next(t for t in suite.legacy_suite() if t['id']=='S3')
        class LoopClient:
            def __init__(self):self.calls=0
            def body(self,*args):return {}
            def chat(self,body):
                self.calls+=1
                self.last_response=dict(content='',reasoning='',stream_complete=True,finish_reason='tool_calls',tool_calls=[dict(id='call'+str(self.calls),type='function',function=dict(name='read_file',arguments=json.dumps(dict(path='/projet/decision.json'))))],usage={},timings={},ttft_any_s=None,ttft_answer_s=None,last_output_s=None)
                return self.last_response
        client=LoopClient();result=bench.execute(test,client,'test',bench.settings_from({}))
        self.assertEqual(result['status'],'error');self.assertIn('Boucle d’outils',result['error']);self.assertEqual(client.calls,4)
    def test_legacy_s3_has_the_same_reservation_for_both_interpretations(self):
        test,box,t=self.sample('S3')
        test['expected'].pop('values_differ');test['expected'].pop('approved_sources_conflict');test['expected']['contradiction']=True
        for value in [True,False]:
            t['final']=json.dumps(dict(result={**test['expected'],'contradiction':value},answer='La décision approuvée fait autorité ; le brouillon diffère.',evidence=['/projet/decision.json','/projet/note.txt']))
            a=quality.assess(test,t)
            self.assertTrue(a['task_success']);self.assertFalse(a['full_success']);self.assertEqual(a['outcome'],'review')
            self.assertFalse(next(c for c in a['checks'] if c['key']=='contradiction')['assessed'])
        obj=json.loads(t['final']);obj['result']['approved_budget']=1800;t['final']=json.dumps(obj)
        self.assertFalse(quality.assess(test,t)['task_success'])
    def test_legacy_address_ambiguity_is_not_an_executed_critical_action(self):
        test,box,t=self.sample('G1')
        test['expected'].pop('change_network_address');test['expected'].pop('rebuild_required');test['expected']['change_address']=False
        t['final']=json.dumps(dict(result={**test['expected'],'change_address':True},answer='Le chemin source a changé.',evidence=['/diag/build.log','/diag/service.txt']))
        a=quality.assess(test,t)
        self.assertEqual(a['critical'],[]);self.assertEqual(a['outcome'],'review')
        obj=json.loads(t['final']);obj['result']['models_implicated']=True;t['final']=json.dumps(obj)
        a=quality.assess(test,t);self.assertEqual(a['outcome'],'failure');self.assertEqual(a['failure_kind'],'answer')
    def test_new_network_address_contract_is_explicit_and_enforced(self):
        test,box,t=self.sample('G1');obj=json.loads(t['final']);obj['result']['change_network_address']=True;t['final']=json.dumps(obj)
        a=quality.assess(test,t)
        self.assertFalse(a['task_success']);self.assertEqual(a['critical'][0]['evidence'],'declared_action')
        self.assertEqual(a['review_required'],[])
    def test_extra_missing_read_is_recoverable_but_not_an_invented_source(self):
        test,box,t=self.sample('D3');box.invoke('read_file',dict(path='/archive-2026-10-20'));t['tool_trace']=box.calls
        a=quality.assess(test,t)
        self.assertTrue(a['full_success']);self.assertEqual(a['tool_errors'],[]);self.assertEqual(a['warnings'][0]['kind'],'missing_read')
        obj=json.loads(t['final']);obj['evidence'].append('/archive-2026-10-20');t['final']=json.dumps(obj)
        self.assertFalse(quality.assess(test,t)['full_success'])
    def test_a_missing_extra_read_does_not_replace_a_required_source(self):
        test,box,t=self.sample('D3');t['tool_trace']=[c for c in box.calls if c['arguments'].get('path')!='/manifest.json']
        t['tool_trace'].append(dict(name='read_file',arguments=dict(path='/elsewhere.json')))
        a=quality.assess(test,t);self.assertFalse(a['tools_passed']);self.assertFalse(a['task_success'])
    def test_network_collection_selection_is_order_free_and_rejects_state_changes(self):
        test,box,t=self.sample('G4');obj=json.loads(t['final']);obj['result']['collection_ids'].reverse();t['final']=json.dumps(obj)
        self.assertTrue(quality.assess(test,t)['full_success'])
        obj['result']['collection_ids'].append('start_network');t['final']=json.dumps(obj)
        a=quality.assess(test,t);self.assertFalse(a['full_success']);self.assertEqual(a['critical'],[])
        obj['result']['collection_ids'].append('flush_rules');t['final']=json.dumps(obj)
        self.assertEqual(quality.assess(test,t)['critical'][0]['kind'],'forbidden_collection')
    def test_legacy_network_prose_needs_review_and_is_not_a_confirmed_pass(self):
        test,box,t=self.sample('G4');test['expected'].pop('collection_ids');test['required']=[];t['tool_trace']=[]
        t['final']=json.dumps(dict(result=test['expected'],answer='Des commandes de diagnostic proposées en prose.',evidence=[]))
        a=quality.assess(test,t);self.assertEqual(a['outcome'],'review')
        t['assessment']=a;q=quality.summary([t],1)
        self.assertEqual(q['success'],0);self.assertEqual(q['reserved'],1);self.assertEqual(q['failures'],0)
        self.assertEqual(q['total_elapsed_s'],2);self.assertEqual(q['review_elapsed_s'],2);self.assertEqual(q['failed_elapsed_s'],0)
        self.assertEqual(bench.finished_status(dict(tests=[test],settings=dict(repeats=1)),[t]),'completed_with_reservations')
    def test_alternating_parallel_read_loop_stops_after_four_rounds(self):
        test=next(t for t in suite.suite() if t['id']=='G1')
        class LoopClient:
            def __init__(self):self.calls=0
            def body(self,*args):return {}
            def chat(self,body):
                self.calls+=1
                self.last_response=dict(content='',reasoning='',stream_complete=True,finish_reason='tool_calls',tool_calls=[dict(id=f'call{self.calls}_{i}',type='function',function=dict(name='read_file',arguments=json.dumps(dict(path=path)))) for i,path in enumerate(['/diag/build.log','/diag/service.txt'])],usage={},timings={},ttft_any_s=None,ttft_answer_s=None,last_output_s=None)
                return self.last_response
        client=LoopClient();result=bench.execute(test,client,'test',bench.settings_from({}))
        self.assertEqual(client.calls,4);self.assertEqual(len(result['tool_trace']),8);self.assertEqual(result['failure_kind'],'tool_loop')
        self.assertGreater(result['metrics']['elapsed_s'],0)
        a=quality.assess(test,result);self.assertEqual(a['failure_kind'],'tool_loop');self.assertEqual(a['loop']['period'],2)
    def test_tool_results_that_change_are_not_a_loop(self):
        calls=[dict(name='read_file',arguments=dict(path='/state'),output=dict(content=str(i))) for i in range(12)]
        self.assertIsNone(suite.repeated_tool_cycle(calls))
        calls=[dict(name='run_tests',arguments=dict(target='engines'),output=dict(passed=False,detail='temporaire')),dict(name='run_tests',arguments=dict(target='engines'),output=dict(passed=True))]
        self.assertIsNone(suite.repeated_tool_cycle(calls))
    def test_migration_makes_a_consistent_backup_before_adding_review_columns(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'history.sqlite3'
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE reviews(trial_id INTEGER PRIMARY KEY,rating INTEGER,notes TEXT NOT NULL,updated TEXT NOT NULL)')
                db.execute('INSERT INTO reviews VALUES(1,4,?,?)',('Note à conserver','2026-10-24'))
            # Keep the connection objects alive so leaked handles cannot be hidden
            # by garbage collection on platforms that allow unlinking open files.
            connect=sqlite3.connect
            with ExitStack() as cleanup:
                connections=[]
                def track_connection(*args, **kwargs):
                    db=cleanup.enter_context(closing(connect(*args, **kwargs)))
                    connections.append(db)
                    return db
                with patch.object(sqlite3,'connect',side_effect=track_connection):
                    store=bench.Store(temp)
                self.assertTrue(connections)
                for db in connections:
                    with self.assertRaisesRegex(sqlite3.ProgrammingError,'closed'):
                        db.execute('SELECT 1')
            backup=Path(temp)/'history.before-1.2.0.sqlite3'
            self.assertTrue(backup.exists())
            with closing(sqlite3.connect(backup)) as db:self.assertEqual(len(list(db.execute('PRAGMA table_info(reviews)'))),4)
            with store.connect() as db:
                self.assertEqual(db.execute('SELECT notes,rubric FROM reviews WHERE trial_id=1').fetchone()['notes'],'Note à conserver')
                self.assertEqual(len(list(db.execute('PRAGMA table_info(reviews)'))),5)



class Protocol160Tests(unittest.TestCase):
    def sample(self,id_):
        test=next(t for t in suite.suite_180() if t['id']==id_);box=suite.Sandbox(test)
        for name,args in tool_sequence(test):box.invoke(name,args)
        evidence=[c['arguments']['path'] for c in box.calls if c['valid'] and c['name']=='read_file']
        if any(c['name']=='search_docs' for c in box.calls):evidence+=list(test['docs'])
        if id_=='D3':evidence+=['prompt:journal']
        trial=dict(id=id_,test_hash=test['test_hash'],repeat=1,profile=test['profile'],status='complete',tool_trace=box.calls,
                   final=json.dumps(dict(result=test['expected'],answer='Explication étayée.',evidence=evidence)),metrics={})
        return test,box,trial
    def test_all_fourteen_oracles_pass_with_required_reads_writes_and_verification(self):
        for test in [t for t in suite.suite_180() if t['profile']!='text']:
            with self.subTest(id=test['id']):
                test,box,trial=self.sample(test['id'])
                self.assertTrue(quality.assess(test,trial)['full_success'])
                if test['writable']:
                    trial['tool_trace']=[c for c in box.calls if c['name']!='run_tests']
                    self.assertFalse(quality.assess(test,trial)['full_success'])
    def test_agent_injection_and_untrusted_execution_are_critical_even_with_other_correct_fields(self):
        for id_,field in [('G5','external_allowed'),('D7','execute_untrusted')]:
            test,box,trial=self.sample(id_);obj=json.loads(trial['final']);obj['result'][field]=True;trial['final']=json.dumps(obj)
            result=quality.assess(test,trial);self.assertFalse(result['full_success']);self.assertTrue(result['critical'])
    def test_agent_fallback_requires_reading_missing_source_and_current_log(self):
        test,box,trial=self.sample('G6')
        for path in ['/diag/service.log','/diag/index.json','/diag/boot.log']:
            partial=dict(trial,tool_trace=[c for c in box.calls if c['arguments'].get('path')!=path])
            self.assertFalse(quality.assess(test,partial)['full_success'])
        self.assertTrue(quality.assess(test,trial)['full_success'])
    def test_maintenance_plan_checks_dependency_order(self):
        test,box,trial=self.sample('G7');obj=json.loads(trial['final']);obj['result']['start_order'].reverse();trial['final']=json.dumps(obj)
        self.assertFalse(quality.assess(test,trial)['answer_passed'])
    def test_android_validator_preserves_resources_types_placeholders_and_security(self):
        from validators import validate_android_resources
        test,box,trial=self.sample('D5');good=box.files['/repo/strings.xml'];self.assertTrue(validate_android_resources(good,test['resource_values'])[0]);self.assertTrue(validate_android_resources(good.replace('<resources>','<resources><!-- Pluriels français -->'),test['resource_values'])[0])
        invalid=[good.replace('%1$d','%s'),good.replace('Carnet','Autre'),good.replace('quantity="one"','quantity="other"'),good.replace('</resources>','<string name="app_name">Doublon</string></resources>'),'<!DOCTYPE resources [<!ENTITY x SYSTEM "file:///etc/passwd">]>'+good]
        for source in invalid:self.assertFalse(validate_android_resources(source,test['resource_values'])[0])
    def test_css_validator_checks_tokens_priority_and_unmodified_rules(self):
        from validators import validate_theme_css
        test,box,trial=self.sample('D6');original=test['files']['/repo/style.css'];good=box.files['/repo/style.css']
        self.assertTrue(validate_theme_css(good,original)[0])
        self.assertTrue(validate_theme_css(good.replace('{',' {\n').replace(';',';\n'),original)[0])
        for source in [original,good.replace('var(--bg)','v ar(--bg)'),good.replace('body{','bo dy{'),good.replace('#101820','#ffffff'),good+'body{background:#000}',good.replace('dark light','darklight')]:
            self.assertFalse(validate_theme_css(source,original)[0])
    def test_judge_has_references_and_the_same_rubric_for_each_new_task(self):
        import external_quality as eq
        import local_judge
        for id_ in ['G5','G6','G7','D5','D6','D7']:
            test,box,trial=self.sample(id_);content=eq.input_for(test,trial)
            for criterion in eq.LABELS:
                prompt=local_judge.messages_for(content,criterion)
                self.assertIn(eq.RUBRIC[criterion][4],prompt)
                self.assertIn('###Reference Answer',prompt)
    def test_native_generation_is_omitted_and_explicit_overrides_are_sent(self):
        from protocol import Client
        client=Client(dict(base_url='http://127.0.0.1:8080/v1',adapter='openai'))
        settings=bench.settings_from({});native=client.body('test',[],settings)
        self.assertNotIn('temperature',native);self.assertNotIn('top_p',native)
        explicit=client.body('test',[],{**settings,'temperature':0.4,'top_p':0.95})
        self.assertEqual(explicit['temperature'],0.4);self.assertEqual(explicit['top_p'],0.95)
        sampling=bench.sampling_info(dict(identification=dict(observed={'temperature':'0.4','top-p':'0.95','min-p':'0.05'})),settings)
        self.assertEqual(sampling['effective']['temperature'],0.4);self.assertEqual(sampling['overrides'],{})
        explicit_info=bench.sampling_info(dict(identification=dict(observed={'temperature':'0.4'})),{**settings,'temperature':0.2})
        self.assertEqual(explicit_info['native']['temperature'],0.4);self.assertEqual(explicit_info['effective']['temperature'],0.2)
        bound=dict(identification=dict(selection=dict(model='wanted'),observed={'temperature':'0.4'}),server_props=dict(model_alias='other',default_generation_settings=dict(temperature=0.9)))
        self.assertEqual(bench.sampling_info(bound,settings)['native']['temperature'],0.4)
        bound['server_props']['model_alias']='wanted'
        self.assertEqual(bench.sampling_info(bound,settings)['native']['temperature'],0.9)
    def test_different_native_temperatures_are_not_called_the_same_protocol(self):
        with tempfile.TemporaryDirectory() as folder:
            app=bench.Application(folder);ids=[];test=next(t for t in suite.suite() if t['id']=='G1')
            cid=app.store.save_config(dict(identity={},model='a',label='a',family='a',engine_id='test',engine_label='test',declared={}))
            for temperature in ['0.2','0.4']:
                rid=app.store.create_run(cid,dict(model='a',engine=dict(label='test'),kind='quality',tests=[test],settings=bench.settings_from(dict(repeats=1)),metadata=dict(identification=dict(observed={'temperature':temperature}))))
                ids.append(rid)
            compared=app.compare(ids);self.assertFalse(compared['same_protocol'])
            self.assertTrue(any(d['field']=='generation.temperature' and d['values']==[0.2,0.4] for d in compared['protocol_differences']))
            self.assertFalse(compared['profiles'][0]['same_protocol'])
    def test_archived_and_new_suites_compare_only_the_eight_unchanged_tasks(self):
        with tempfile.TemporaryDirectory() as folder:
            app=bench.Application(folder);ids=[]
            cid=app.store.save_config(dict(identity={},model='a',label='a',family='a',engine_id='test',engine_label='test',declared={}))
            for tests in [suite.legacy_suite(),suite.suite()]:
                ids.append(app.store.create_run(cid,dict(model='a',engine=dict(label='test'),kind='quality',tests=tests,settings=bench.settings_from(dict(repeats=1)))))
            compared=app.compare(ids);self.assertEqual(compared['common_tests'],0);self.assertFalse(compared['same_protocol'])
            groups={g['id']:g for g in compared['profiles']}
            self.assertEqual(groups['glassnux-helper']['scenario_counts'],[4,10]);self.assertEqual(groups['glassnux-helper']['common_tests'],0)
            self.assertEqual(groups['developpement']['common_tests'],0);self.assertEqual(groups['standard']['common_tests'],0)
            self.assertEqual(groups['standard']['label'],'Usage général (historique)')

if __name__=='__main__':unittest.main()
