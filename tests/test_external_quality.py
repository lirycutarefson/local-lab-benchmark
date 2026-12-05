"""Échange qualitatif complet, sans juge ni moteur réel."""
import base64
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bench
import external_quality as eq
import suite


class ExternalQualityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = bench.Application(self.temp.name)

    def run_sample(self, tests=None, model='MODELE_SECRET', repeats=1):
        tests = tests or suite.legacy_suite()[:2]
        cid = self.app.store.save_config(dict(identity=dict(model=model), label=model, family=model,
                                               model=model, engine_id='test', engine_label='MOTEUR_SECRET', declared={}))
        rid = self.app.store.create_run(cid, dict(model=model, engine=dict(label='MOTEUR_SECRET'), tests=tests,
                                                kind='quality', settings=bench.settings_from(dict(repeats=repeats)), suite_version=suite.VERSION))
        for test in tests:
            for repeat in range(1, repeats+1):
                final = json.dumps(dict(result=test['expected'], answer='Conclusion expliquée avec prudence.', evidence=[]), ensure_ascii=False)
                trial = dict(id=test['id'], profile=test['profile'], title=test['title'], test_hash=test['test_hash'], repeat=repeat,
                             final=final, status='complete', tool_trace=[], turns=[], metrics=dict(elapsed_s=2, decode_server_tps=123456.789), score={})
                self.app.store.add_trial(rid, trial)
        return rid

    def packet(self, ids, profile='all'):
        result = eq.prepare(self.app.store, ids, profile)
        z = zipfile.ZipFile(io.BytesIO(base64.b64decode(result['base64'])))
        self.assertIsNone(z.testzip())
        return json.loads(z.read('dossier.json')), json.loads(z.read('appreciations-a-remplir.json')), z

    def rate(self, result, score=4):
        result['judge'] = dict(kind='external_model', name='Évaluateur de test', model='Juge FR', revision='révision-a', parameters='température 0')
        for item in result['evaluations']:
            item['criteria'] = {k:dict(score=score, reason='L’explication reste mesurée.', evidence=[dict(document='reponse', quote='Conclusion expliquée avec prudence.')]) for k in eq.LABELS}
        return result

    def send(self, value):
        return eq.import_results(self.app.store, json.dumps(value, ensure_ascii=False).encode())

    def test_export_is_blind_grounded_filtered_and_not_a_benchmark(self):
        rid = self.run_sample([suite.legacy_suite()[0], suite.legacy_suite()[4]])
        before = self.app.store.get_run(rid)
        dossier, template, z = self.packet([rid], 'glassnux-helper')
        self.assertEqual(set(z.namelist()), {'dossier.json', 'appreciations-a-remplir.json', 'schema-appreciations.json', 'LIRE-MOI.md'})
        self.assertEqual(len(dossier['items']), 1)
        item = dossier['items'][0]
        self.assertEqual(item['content']['profile'], 'glassnux-helper')
        self.assertIn('expected', item['content']['documents']['corrige'])
        self.assertIn('/diag/build.log', item['content']['documents']['consignes'])
        self.assertEqual(item['input_sha256'], suite.digest(item['content']))
        self.assertEqual(set(dossier['rubric']), set(eq.LABELS))
        raw = json.dumps(dossier)
        for hidden in ['MODELE_SECRET', 'MOTEUR_SECRET', rid, '123456.789', 'elapsed_s', 'trial_id', 'reasoning_content']:
            self.assertNotIn(hidden, raw)
        self.assertEqual(before, self.app.store.get_run(rid))
        self.assertIn('Aucun envoi', z.read('LIRE-MOI.md').decode())
        with self.assertRaises(ValueError): self.send(template)

    def test_actual_prompt_and_observed_outputs_without_private_reasoning(self):
        test = suite.legacy_suite()[0]
        trial = dict(id='S1', final='Texte', status='error', error='limite', tool_trace=[dict(name='read_file', output=dict(content='Observation précise'))],
                     turns=[dict(request=dict(model='SECRET', messages=[dict(role='user', content='Consigne réellement envoyée')]),
                                 response=dict(content='Je consulte le fichier.', reasoning='RAISONNEMENT_SECRET', timings=dict(tps=444)))],
                     sandbox_final={'/resultat': 'contenu'})
        content = eq.input_for(test, trial)
        raw = json.dumps(content)
        self.assertIn('réellement', content['documents']['consignes'])
        self.assertIn('Observation précise', content['documents']['outil:1'])
        self.assertIn('Je consulte', content['documents']['texte_intermediaire:1'])
        self.assertNotIn('RAISONNEMENT_SECRET', raw); self.assertNotIn('444', raw)
        old = copy.deepcopy(suite.legacy_suite()[2]); old['expected']['contradiction'] = True
        self.assertIn('ambigu', eq.input_for(old, trial)['documents']['corrige'])

    def test_round_trip_deduplicates_keeps_revisions_and_manual_notes_and_metrics(self):
        rid = self.run_sample(); dossier, result, _ = self.packet([rid]); self.rate(result)
        trial = self.app.store.get_run(rid)['trials'][0]
        self.app.store.review(trial['trial_id'], 2, 'Note personnelle', dict(correctness=2))
        before = self.app.store.get_run(rid)
        outcome = self.send(result); self.assertEqual(outcome['imported'], 2)
        self.assertEqual(self.send(result)['duplicates'], 2)
        after = self.app.store.get_run(rid)
        for a, b in zip(before['trials'], after['trials']):
            for field in ['metrics', 'score', 'assessment', 'review', 'final']:
                self.assertEqual(a[field], b[field])
        self.assertEqual(after['summary']['quality']['qualitative']['groups'][0]['criteria']['correctness']['mean'], 4)
        self.rate(result, 3); self.assertEqual(self.send(result)['imported'], 2)
        after = self.app.store.get_run(rid)
        self.assertEqual(len(after['trials'][0]['external_reviews']), 2)
        self.assertEqual(after['summary']['quality']['qualitative']['groups'][0]['criteria']['correctness']['mean'], 3)
        result['judge']['revision'] = 'révision-b'; self.send(result)
        self.assertEqual(len(self.app.store.get_run(rid)['summary']['quality']['qualitative']['groups']), 2)

    def test_import_is_atomic_and_rejects_wrong_identity_and_evidence(self):
        rid = self.run_sample(); _, result, _ = self.packet([rid]); self.rate(result)
        for mutate in [
            lambda x: x.update(packet_id='inconnu'),
            lambda x: x.update(rubric_version='incompatible'),
            lambda x: x['evaluations'][-1].update(item_id='inconnu'),
            lambda x: x['evaluations'][-1].update(input_sha256='0'*64),
            lambda x: x['evaluations'][-1]['criteria']['correctness'].update(score=True),
            lambda x: x['evaluations'][-1]['criteria']['correctness'].update(score=6),
            lambda x: x['evaluations'][-1]['criteria']['correctness'].update(reason=''),
            lambda x: x['evaluations'][-1]['criteria']['correctness'].update(evidence=[]),
            lambda x: x['evaluations'][-1]['criteria']['correctness']['evidence'][0].update(quote='Citation inventée'),
            lambda x: x['evaluations'][-1]['criteria']['correctness']['evidence'][0].update(document='document inexistant'),
            lambda x: x['evaluations'].append(copy.deepcopy(x['evaluations'][0])),
            lambda x: x['judge'].update(secret='non attendu'),
        ]:
            invalid = copy.deepcopy(result); mutate(invalid)
            with self.subTest(value=invalid):
                with self.assertRaises(ValueError): self.send(invalid)
                self.assertFalse(self.app.store.get_run(rid)['trials'][0]['external_reviews'])
        with self.assertRaises(ValueError): eq.load_results(b'{"format":1,"format":2}')
        with self.assertRaises(ValueError): eq.load_results(b'{"value":NaN}')

    def test_empty_response_unassessable_and_partial_import(self):
        rid = self.run_sample(); session = self.app.store.get_run(rid)
        old = session['trials'][0]
        trial = {k:v for k,v in old.items() if k not in ['trial_id', 'created', 'review', 'external_reviews', 'assessment']}
        trial.update(final='', status='error', error='Interruption')
        self.app.store.add_trial(rid, trial)
        dossier, result, _ = self.packet([rid]); self.rate(result)
        empty = next(i for i in dossier['items'] if not i['content']['documents']['reponse'])
        item = next(i for i in result['evaluations'] if i['item_id']==empty['item_id'])
        item['criteria'] = {k:dict(score=None, reason='Pas de réponse finale disponible.', evidence=[]) for k in eq.LABELS}
        result['evaluations'] = [item]
        self.assertEqual(self.send(result)['imported'], 1)
        q = self.app.store.get_run(rid)['summary']['quality']
        self.assertGreater(q['failures'], 0)
        self.assertIsNone(q['qualitative']['groups'][0]['criteria']['correctness']['mean'])
        item['criteria']['correctness']['score'] = 5
        with self.assertRaisesRegex(ValueError, 'Explication absente'): self.send(result)

    def test_retry_import_targets_original_attempt_and_modified_trace_rejected(self):
        rid = self.run_sample(); _, result, _ = self.packet([rid]); self.rate(result)
        old = self.app.store.get_run(rid)['trials'][0]
        new = {k:v for k,v in old.items() if k not in ['trial_id', 'created', 'review', 'external_reviews', 'assessment']}
        self.app.store.add_trial(rid, new)
        self.assertEqual(self.send(result)['previous_attempts'], 1)
        current = self.app.store.get_run(rid)['trials']
        self.assertFalse(next(t for t in current if t['id']==old['id'])['external_reviews'])
        self.assertTrue(next(t for t in self.app.store.trials(rid,True) if t['trial_id']==old['trial_id'])['external_reviews'])
        with self.app.store.connect() as db:
            raw = json.loads(db.execute('SELECT data FROM trials WHERE id=?',(old['trial_id'],)).fetchone()[0])
            raw['final'] += ' altéré'; db.execute('UPDATE trials SET data=? WHERE id=?',(json.dumps(raw),old['trial_id']))
        with self.assertRaisesRegex(ValueError, 'empreinte'): self.send(result)

    def test_native_archive_preserves_appreciations_and_deletion_cleans_packets(self):
        rid = self.run_sample(); _, result, _ = self.packet([rid]); self.rate(result); self.send(result)
        raw = bench.export_session(self.app.store,rid).read_bytes()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.assertIn('appreciations.csv',z.namelist())
            self.assertIn('Évaluateur de test',z.read('appreciations.csv').decode())
            self.assertIn('Évaluation qualitative externe',z.read('rapport.md').decode())
        restored = bench.import_history(self.app.store,raw,'archive.zip')['run_ids'][0]
        self.assertEqual(len(self.app.store.get_run(restored)['trials'][0]['external_reviews']),1)
        self.assertEqual(self.app.store.get_run(restored)['trials'][0]['external_reviews'][0]['recorded_at'],
                         self.app.store.get_run(rid)['trials'][0]['external_reviews'][0]['recorded_at'])
        self.app.delete_run(rid)
        self.assertTrue(self.app.store.get_run(restored)['trials'][0]['external_reviews'])
        with self.assertRaisesRegex(ValueError,'Dossier inconnu'): self.send(result)
        self.app.delete_run(restored)
        with self.app.store.connect() as db:
            for table in ['qualitative_packets','qualitative_items','qualitative_reviews']:
                self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],0)

    def test_shared_packet_survives_neighbour_deletion_and_rejects_deleted_item(self):
        first = self.run_sample(suite.legacy_suite()[:1]); second = self.run_sample(suite.legacy_suite()[:1],'autre')
        _, result, _ = self.packet([first,second]); self.rate(result)
        with self.app.store.connect() as db:
            deleted = db.execute('SELECT i.item_id FROM qualitative_items i JOIN trials t ON t.id=i.trial_id WHERE t.run_id=?',(first,)).fetchone()[0]
        self.app.delete_run(first)
        with self.assertRaises(ValueError): self.send(result)
        result['evaluations'] = [i for i in result['evaluations'] if i['item_id']!=deleted]
        self.assertEqual(self.send(result)['imported'],1)

    def test_comparison_is_paired_by_judge_criterion_repeat_and_usage(self):
        tests = [suite.legacy_suite()[0],suite.legacy_suite()[4],suite.legacy_suite()[8]]
        first = self.run_sample(tests,repeats=2); second = self.run_sample(tests,'autre',repeats=1)
        dossier,result,_ = self.packet([first,second]); self.rate(result); self.send(result)
        c = self.app.compare([first,second])
        self.assertEqual(c['qualitative_paired'][0]['criteria']['correctness']['n'],3)
        for profile in [p for p in c['profiles'] if p['id']!='text']:
            self.assertEqual(profile['qualitative_paired'][0]['criteria']['correctness']['n'],1)
        # Une réserve sur un critère ne supprime pas les autres notes appariées.
        with self.app.store.connect() as db:
            target=db.execute('SELECT i.item_id FROM qualitative_items i JOIN trials t ON t.id=i.trial_id '
                              'WHERE t.run_id=? AND t.test_id=?',(second,'S1')).fetchone()[0]
        result['evaluations'] = [v for v in result['evaluations'] if v['item_id']==target]
        result['evaluations'][0]['criteria']['correctness'] = dict(score=None,reason='Référence insuffisante.',evidence=[])
        self.send(result)
        c = self.app.compare([first,second])
        self.assertEqual(c['qualitative_paired'][0]['criteria']['usefulness']['n'],3)
        self.assertEqual(c['qualitative_paired'][0]['criteria']['correctness']['n'],2)

    def test_result_zip_and_malformed_native_appreciations_are_checked_before_writes(self):
        rid=self.run_sample();_,result,_=self.packet([rid]);self.rate(result)
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('appreciations.json',json.dumps(result))
        self.assertEqual(eq.import_results(self.app.store,stream.getvalue())['imported'],2)
        native=bench.unpack_import(bench.export_session(self.app.store,rid).read_bytes())
        native['session']['all_attempts'][-1]['external_reviews'][0]['recorded_at']='date invalide'
        before=len(self.app.store.runs())
        with self.assertRaisesRegex(ValueError,'Date'):bench.import_history(self.app.store,json.dumps(native).encode(),'modifie.json')
        self.assertEqual(len(self.app.store.runs()),before)
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w') as z:z.writestr('../appreciations.json','{}')
        with self.assertRaisesRegex(ValueError,'ZIP attendu'):eq.load_results(stream.getvalue())

    def test_http_exchange_requires_csrf_and_blocks_active_execution(self):
        rid = self.run_sample()
        server = bench.Server(('127.0.0.1',0),self.app)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        url = f'http://127.0.0.1:{server.server_port}'
        def post(path, value, token=True):
            headers = {'Content-Type':'application/json'}
            if token:headers['X-Bench-Token']=server.token
            return urllib.request.urlopen(urllib.request.Request(url+path,data=json.dumps(value).encode(),headers=headers))
        for path,body in [('/api/qualitative/export',dict(run_ids=[rid])),('/api/qualitative/import',dict(base64='e30='))]:
            with self.assertRaises(urllib.error.HTTPError) as error:post(path,body,False)
            self.assertEqual(error.exception.code,403)
        self.app.lock.acquire()
        try:
            with self.assertRaises(urllib.error.HTTPError) as error:post('/api/qualitative/export',dict(run_ids=[rid]))
            self.assertEqual(error.exception.code,400)
        finally:self.app.lock.release()
        with post('/api/qualitative/export',dict(run_ids=[rid])) as response:packet=json.load(response)
        z = zipfile.ZipFile(io.BytesIO(base64.b64decode(packet['base64'])))
        result = self.rate(json.loads(z.read('appreciations-a-remplir.json')))
        with post('/api/qualitative/import',dict(base64=base64.b64encode(json.dumps(result).encode()).decode())) as response:
            self.assertEqual(json.load(response)['imported'],2)


if __name__ == '__main__':
    unittest.main()
