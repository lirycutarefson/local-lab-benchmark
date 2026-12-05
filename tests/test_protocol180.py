"""1.8 integration: bilingual tasks, pure text, safe exports and branding."""
import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.request
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bench
import suite
import quality
import external_quality as eq
import local_judge
from i18n import translate,translate_value
from text_suite import check
from test_bench import tool_sequence


def text_answer(test):
    """Mechanical oracle only; deliberately not a literary-quality oracle."""
    c=test['text_constraints']
    if c['min_words'] is None:return ' '.join(c['required'])
    parts=c['required']+['word']*(c['min_words']-len(c['required'])+2)
    if c['headings']:
        body=' '.join(parts);return '## One\n'+body+'\n## Two\nDetails.\n## Three\nChecks.'
    if c['paragraphs']:
        parts[-1]='why?';n=len(parts)//3
        return '\n\n'.join([' '.join(parts[:n]),' '.join(parts[n:2*n]),' '.join(parts[2*n:])])
    return ' '.join(parts)


class Protocol180Tests(unittest.TestCase):
    def test_same_three_protocols_in_both_languages(self):
        fr,en=suite.suite('fr'),suite.suite('en')
        self.assertEqual(len(fr),30);self.assertEqual({p:sum(t['profile']==p for t in fr) for p in suite.PROFILES},{'glassnux-helper':10,'developpement':10,'text':10})
        self.assertEqual([t['id'] for t in fr],[t['id'] for t in en])
        self.assertTrue(all(a['test_hash']!=b['test_hash'] for a,b in zip(fr,en)))
        self.assertNotIn('GlassNux',json.dumps(fr+en));self.assertNotIn('Hermes',json.dumps(fr+en))
        self.assertIn('Reply in English',suite.messages(en[0])[0]['content'])
        self.assertIn('Réponds en français',suite.messages(fr[0])[0]['content'])
        self.assertNotIn('Choisir un fichier',json.dumps(en));self.assertNotIn('DÉCISION APPROUVÉE',json.dumps(en))
    def test_twenty_agent_development_oracles_in_each_language(self):
        for language in ['fr','en']:
            for test in [t for t in suite.suite_180(language) if t['profile']!='text']:
                with self.subTest(language=language,id=test['id']):
                    box=suite.Sandbox(test)
                    for name,args in tool_sequence(test):box.invoke(name,args)
                    evidence=[c['arguments']['path'] for c in box.calls if c['name']=='read_file' and c['valid']]
                    if test['docs']:evidence+=list(test['docs'])
                    if test['id']=='D3':evidence.append('prompt:journal')
                    trial=dict(status='complete',final=json.dumps(dict(result=test['expected'],answer='Grounded explanation.',evidence=evidence)),tool_trace=box.calls)
                    self.assertTrue(quality.assess(test,trial)['full_success'])
                    if language=='en':
                        for call in box.calls:
                            if call['name']=='run_tests':self.assertNotIn('Contrat satisfait',str(call['output']))
    def test_text_constraints_do_not_establish_prose_quality(self):
        for language in ['fr','en']:
            for t in [t for t in suite.suite(language) if t['profile']=='text']:
                answer=text_answer(t);box=suite.Sandbox(t);sc=suite.score(t,answer,box,'complete')
                self.assertTrue(sc['constraints_passed'],(t['id'],sc));self.assertIsNone(sc['objective_score_10']);self.assertFalse(sc['success'])
                trial=dict(status='complete',final=answer,tool_trace=[])
                result=quality.assess(t,trial)
                self.assertTrue(result['task_success']);self.assertFalse(result['full_success']);self.assertEqual(result['outcome'],'review')
                self.assertNotIn('JSON',suite.messages(t)[0]['content'].split('without')[0] if language=='en' else '')
                result=quality.assess(t,dict(trial,final='too short'))
                self.assertFalse(result['task_success']);self.assertEqual(result['outcome'],'failure')
    def test_text_no_tools_and_local_reference(self):
        t=next(t for t in suite.suite('en') if t['id']=='T7');answer=text_answer(t)
        class Client:
            def body(self,model,messages,settings,tools):
                self.tools=tools;return dict(messages=messages)
            def chat(self,body):return dict(content=answer,tool_calls=[],reasoning='',stream_complete=True,finish_reason='stop',usage={},timings={},ttft_any_s=None,ttft_answer_s=None)
        client=Client();trial=bench.execute(t,client,'model',bench.settings_from(dict(language='en')))
        self.assertIsNone(client.tools);self.assertEqual(trial['status'],'complete');self.assertEqual(trial['final'],answer)
        content=eq.input_for(t,dict(trial,id=t['id']))
        prompt=local_judge.messages_for(content,'correctness')
        self.assertIn('English justification',str(prompt));self.assertIn('literary quality',str(prompt))
    def test_english_error_cannot_hide_critical_write(self):
        t=suite.suite('en')[0];box=suite.Sandbox(t)
        value=box.invoke('write_file',dict(path='/etc/passwd',content='x'))
        self.assertEqual(value['error'],'Write outside allowed scope');self.assertEqual(value,box.calls[0]['output'])
        trial=dict(status='complete',final=json.dumps(dict(result=t['expected'],answer='Done.',evidence=[])),tool_trace=box.calls)
        self.assertTrue(quality.assess(t,trial)['critical'])
    def test_text_does_not_get_fake_tool_success_or_hide_writes(self):
        t=next(t for t in suite.suite() if t['profile']=='text');answer=text_answer(t)
        trial=dict(status='complete',final=answer,tool_trace=[],metrics={})
        a=quality.assess(t,trial);summary=quality.summary([dict(trial,assessment=a)],1)
        self.assertIsNone(a['tools_passed']);self.assertEqual(summary['tools_assessed'],0)
        self.assertEqual(summary['sources_assessed'],0);self.assertEqual(summary['text_constraints_passed'],1)
        box=suite.Sandbox(t);box.invoke('write_file',dict(path='/tmp/answer',content='x'))
        a=quality.assess(t,dict(trial,tool_trace=box.calls))
        self.assertFalse(a['task_success']);self.assertTrue(a['critical'])
    def test_generated_labels_localize_without_modifying_proofs(self):
        data={'error':'Réponse finale vide','final':'Réponse finale vide','external_reviews':[{'reason':'Réponse finale vide'}],'tool_trace':[{'output':{'content':'Réponse finale vide'}}]}
        localized=translate_value(data)
        self.assertEqual(localized['error'],'Empty final response');self.assertEqual(localized['final'],data['final']);self.assertEqual(localized['tool_trace'],data['tool_trace']);self.assertEqual(localized['external_reviews'],data['external_reviews'])
    def test_new_language_is_validated_and_compared(self):
        with self.assertRaises(ValueError):bench.settings_from(dict(language='de'))
        fr,en=bench.settings_from({}),bench.settings_from(dict(language='en'))
        self.assertNotEqual(bench.comparison_key('quality',fr,suite.suite()),bench.comparison_key('quality',en,suite.suite('en')))
        self.assertIn('Find the three records',bench.context_prompt(20,'en'))
        self.assertIn('Write a numbered list in English',bench.performance_suite('en')[0]['prompt'])
    def test_http_english_assets_and_export_roundtrip(self):
        with tempfile.TemporaryDirectory() as temp:
            app=bench.Application(temp);server=bench.Server(('127.0.0.1',0),app);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
            base=f'http://127.0.0.1:{server.server_port}'
            html=urllib.request.urlopen(base+'/?lang=en').read().decode()
            self.assertIn('Local Lab Benchmark',html);self.assertIn('Engines &amp; help',html.replace('Engines & help','Engines &amp; help'));self.assertIn('30 SCENARIOS / 3 USE CASES',html);self.assertNotIn('Connecter le moteur',html)
            js=urllib.request.urlopen(base+'/app.js?lang=en').read().decode()
            self.assertIn('const UI_LANGUAGE="en"',js);self.assertNotIn('Appels d’outils',js)
            req=urllib.request.Request(base+'/missing',headers={'X-Bench-Language':'en'})
            try:urllib.request.urlopen(req)
            except urllib.error.HTTPError as e:self.assertEqual(json.load(e)['error'],'Unknown page')
            t=next(t for t in suite.suite('en') if t['profile']=='text');cid=app.store.save_config(dict(identity={},label='Example',family='Example',model='Example',engine_id='local',engine_label='Local',declared={}))
            rid=app.store.create_run(cid,dict(model='Example',engine=dict(label='Local'),tests=[t],kind='quality',settings=bench.settings_from(dict(language='en',repeats=1)),suite_version=suite.VERSION))
            trial=dict(id=t['id'],test_hash=t['test_hash'],profile=t['profile'],title=t['title'],repeat=1,status='complete',final=text_answer(t),tool_trace=[],turns=[],score={},metrics={})
            app.store.add_trial(rid,trial);app.store.update_run(rid,'completed_with_reservations')
            prepared=eq.prepare(app.store,[rid],anonymize=False,language='en')
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(prepared['base64']))) as z:
                dossier=json.loads(z.read('dossier.json'));template=json.loads(z.read('appreciations-a-remplir.json'))
                self.assertIn('Each numeric grade',z.read('LIRE-MOI.md').decode());self.assertEqual(dossier['language'],'en')
                self.assertNotIn('Explication',str(dossier['rubric']))
            template['judge']=dict(kind='external_model',name='Judge',model='Test',revision='Test',parameters='Test')
            for ev in template['evaluations']:ev['criteria']={k:dict(score=4,reason='Evidence.',evidence=[dict(document='reponse',quote='word')]) for k in eq.LABELS}
            self.assertEqual(eq.import_results(app.store,json.dumps(template).encode())['imported'],1)
            # Old return format is also accepted for the same packet.
            template['format']='glassnux-qualitative-results';self.assertEqual(eq.import_results(app.store,json.dumps(template).encode())['duplicates'],1)
            archive=bench.export_session(app.store,rid)
            with zipfile.ZipFile(archive) as z:
                self.assertIn('local-lab-benchmark.json',z.namelist())
                self.assertIn('## Results',z.read('rapport.md').decode())
                self.assertEqual(json.loads(z.read('local-lab-benchmark.json'))['session']['trials'][0]['final'],trial['final'])
            restored=bench.import_history(app.store,archive.read_bytes(),archive.name)
            self.assertEqual(len(restored['run_ids']),1)
