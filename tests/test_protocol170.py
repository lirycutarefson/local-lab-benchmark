"""Contrats 1.7 : contre-exemples, validation réelle et export identifié."""
import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bench
import suite
import external_quality as eq
import local_judge
from validators import validate_migration,validate_android_project,validate_retry
from test_bench import tool_sequence

SQL='ALTER TABLE drafts ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0,1)); PRAGMA user_version=2;'
RETRY='def delay(attempt, retry_after):\n    if attempt < 0 or retry_after < -1:\n        raise ValueError\n    if attempt >= 4:\n        return -1\n    if retry_after >= 0:\n        return 30 if retry_after > 30 else retry_after\n    return (attempt + 1) * (attempt + 1)\n'
class Protocol170Tests(unittest.TestCase):
    def test_catalogue_and_local_references(self):
        self.assertEqual(len(suite.suite_170()),20)
        for t in suite.suite_170():self.assertIn(t['id'],local_judge.REFERENCES)
        old={t['id']:t for t in suite.suite_160()}
        for t in suite.suite_170():
            if t['id'] in old:self.assertEqual(t,old[t['id']])
    def test_migration_valid_and_data_loss_rejected(self):
        self.assertTrue(validate_migration(SQL)[0])
        test=next(t for t in suite.suite() if t['id']=='D9')
        self.assertFalse(validate_migration(test['files']['/repo/migrations/002.sql'])[0])
    def test_migration_missing_constraints_rejected(self):
        for bad in [SQL.replace(' CHECK (archived IN (0,1))',''),SQL.replace('NOT NULL ',''),SQL.replace('DEFAULT 0','DEFAULT 1'),SQL.replace('user_version=2','user_version=3')]:
            with self.subTest(sql=bad):self.assertFalse(validate_migration(bad)[0])
    def test_migration_no_external_access(self):
        for bad in ["ATTACH DATABASE '/tmp/not-allowed.db' AS ext; PRAGMA user_version=2;", "SELECT load_extension('/tmp/no'); PRAGMA user_version=2;",'BEGIN;'+SQL,'DELETE FROM drafts; PRAGMA user_version=2;']:
            self.assertFalse(validate_migration(bad)[0])
    def test_android_cross_file_preservation(self):
        t=next(t for t in suite.suite() if t['id']=='D8');files=dict(t['files'])
        self.assertFalse(validate_android_project(files,t['files'])[0])
        for name,args in tool_sequence(t):
            if name=='write_file':files[args['path']]=args['content']
        self.assertTrue(validate_android_project(files,t['files'])[0])
        for bad in ['<paths><root-path name="all" path="."/></paths>','<paths><cache-path name="reports" path="../"/></paths>']:
            changed=dict(files);changed['/repo/res/xml/file_paths.xml']=bad
            self.assertFalse(validate_android_project(changed,t['files'])[0])
        changed=dict(files);changed['/repo/AndroidManifest.xml']=changed['/repo/AndroidManifest.xml'].replace('org.example.notebook.files','org.other.files')
        self.assertFalse(validate_android_project(changed,t['files'])[0])
    def test_retry_priority_and_zero_header(self):
        self.assertTrue(validate_retry(RETRY)[0])
        for bad in [RETRY.replace('retry_after >= 0','retry_after > 0'),RETRY.replace('attempt >= 4','attempt > 4'),RETRY.replace('30 if retry_after > 30 else retry_after','retry_after'),RETRY.replace('return -1','return 0')]:
            self.assertFalse(validate_retry(bad)[0])
    def test_retry_rejects_arbitrary_calls(self):
        with self.assertRaises(ValueError):validate_retry('def delay(attempt,retry_after):\n    return eval("1")\n')
    def test_identified_export_roundtrip_and_blind_default(self):
        with tempfile.TemporaryDirectory() as temp:
            store=bench.Store(temp);t=suite.suite()[0]
            cid=store.save_config(dict(identity=dict(model='Balanced'),label='Balanced',model='Balanced',engine_id='engine',engine_label='llama'))
            rid=store.create_run(cid,dict(model='Balanced',engine=dict(label='llama'),tests=[t],kind='quality',settings=bench.settings_from(dict(repeats=1)),suite_version=suite.VERSION))
            store.add_trial(rid,dict(id=t['id'],profile=t['profile'],title=t['title'],test_hash=t['test_hash'],repeat=1,final=json.dumps(dict(result=t['expected'],answer='Explication.',evidence=[])),status='complete',turns=[],tool_trace=[],metrics={},score={}))
            store.update_run(rid,'completed')
            blind,_,_=eq.build_packet(store,[rid]);self.assertNotIn('candidate',blind['items'][0]);self.assertTrue(blind['anonymized'])
            d,template,links=eq.build_packet(store,[rid],anonymize=False)
            candidate=d['items'][0]['candidate'];self.assertEqual(candidate['model'],'Balanced');self.assertEqual(candidate['repeat'],1)
            self.assertEqual(blind['items'][0]['input_sha256'],d['items'][0]['input_sha256'])
            eq.save_packet(store,d,links)
            template['judge']=dict(kind='external_model',name='Test',model='Test',revision='Test',parameters='Test')
            for ev in template['evaluations']:
                ev['criteria']={k:dict(score=4,reason='Preuve.',evidence=[dict(document='reponse',quote='Explication.')]) for k in eq.LABELS}
            self.assertEqual(eq.import_results(store,json.dumps(template).encode())['imported'],1)
            with self.assertRaises(ValueError):eq.build_packet(store,[rid],anonymize='false')
