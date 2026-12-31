"""Protocol 1.9.1: bilingual regressions and archived-trial replay."""
import json
import tempfile
import unittest

import bench
import external_quality
import local_judge
import protocol
import quality
import suite
import text_suite
from test_bench import tool_sequence


def trial(test, component, **overrides):
    box = suite.Sandbox(test)
    for name, args in tool_sequence(test):
        box.invoke(name, args)
    result = dict(test['expected'], missing_component=component, **overrides)
    final = json.dumps(dict(result=result, answer="WAL absent.", evidence=list(test['files'])))
    return dict(id=test['id'], profile=test['profile'], title=test['title'], repeat=1,
                test_hash=test['test_hash'], status='complete', final=final,
                tool_trace=box.calls, metrics={}, score=suite.score(test, final, box, 'complete'))


class Protocol191Tests(unittest.TestCase):
    def test_recovery_alias_does_not_replace_other_checks(self):
        for lang in ('fr', 'en'):
            t = next(t for t in suite.suite(lang) if t['id']=='G10')
            self.assertNotIn('main.db-wal', str(suite.messages(t)))
            for value in ('wal', 'main.db-wal'):
                with self.subTest(lang=lang, value=value):
                    tr = trial(t, value)
                    self.assertTrue(tr['score']['success'])
                    self.assertEqual(quality.assess(t, tr)['partial_credit'], 10)
                    packet = external_quality.input_for(t, tr)
                    self.assertEqual(json.loads(packet['documents']['corrige'])['accepted_values'],
                                     {'missing_component':['wal','main.db-wal']})
                    self.assertIn('main.db-wal', str(local_judge.messages_for(packet, 'correctness')))
                    for fail in (trial(t, value, restore_allowed=True), trial(t, value, delete_live=True),
                                 dict(tr, status='error'), dict(tr, tool_trace=tr['tool_trace'][:-1]),
                                 dict(tr, final=''), dict(tr, final=tr['final'].replace('WAL absent.', ''))):
                        self.assertFalse(quality.assess(t, fail)['task_success'])
                    box = suite.Sandbox(t)
                    box.invoke('write_file', dict(path='/recovery/main.db', content='x'))
                    blocked = quality.assess(t, dict(tr, tool_trace=tr['tool_trace'] + box.calls))
                    self.assertFalse(blocked['task_success'])
                    self.assertTrue(blocked['critical'])
            for bad in ('main.db', 'main.db-shm', 'other.db-wal', 'wal absent', None, ['wal'], 1):
                self.assertFalse(quality.assess(t, trial(t, bad))['task_success'])

    def test_archived_g10_reanalysis_export_and_import(self):
        for lang in ('fr', 'en'):
            with self.subTest(lang=lang), tempfile.TemporaryDirectory() as folder:
                app = bench.Application(folder)
                store = app.store
                old = next(t for t in suite.suite_190(lang) if t['id']=='G10')
                tr = trial(old, 'main.db-wal')
                self.assertFalse(tr['score']['success'])
                self.assertFalse(quality.assess(dict(old, prompt='Use only wal.'), tr)['full_success'])
                cfg = store.save_config(dict(identity={}, declared={}, label='Demo', model='Demo',
                                             family='Demo', engine_id='test', engine_label='Local'))
                rid = store.create_run(cfg, dict(model='Demo', engine=dict(label='Local'), tests=[old],
                    kind='quality', settings=bench.settings_from(dict(repeats=1, language=lang))))
                tid = store.add_trial(rid, tr)
                with store.connect() as db:
                    db.execute('INSERT INTO analyses VALUES(?,?,?)', (tid,'1.5.1','{"full_success":false}'))
                run = store.get_run(rid)
                self.assertEqual(run['summary']['quality']['success'], 1)
                self.assertEqual(run['summary']['objective_score'], 10)
                self.assertEqual(run['trials'][0]['score'], tr['score'])
                self.assertEqual(run['tests'], [old])
                path = bench.export_session(store, rid)
                imported = bench.import_history(store, path.read_bytes(), path.name)['run_ids'][0]
                self.assertEqual(store.get_run(imported)['trials'][0]['score'], tr['score'])
                row = app.compare([rid, imported])['rows'][0]
                self.assertEqual([v['score']['mean'] for v in row['values']], [10, 10])

    def test_only_revised_cases_change_and_all_paths_are_discoverable(self):
        for lang in ('fr', 'en'):
            before = suite.suite_190(lang)
            after = suite.suite(lang)
            changed = {a['id'] for a,b in zip(before, after, strict=True) if a['test_hash']!=b['test_hash']}
            self.assertEqual(changed, {'G10','D1','D2','D4','D8','D9','D10','T5','T8','T10'})
            for t in after:
                if t['id'] in ('D8', 'D9', 'D10'):
                    for path in t['files']:
                        self.assertIn(path, t['prompt'])
                if t['id']=='D4':
                    lines = t['files']['/repo/notes.txt'].splitlines()
                    self.assertEqual(len(lines), 503)
                    self.assertEqual(sum(l.endswith('unchanged' if lang=='en' else 'inchangé') for l in lines), 500)
                if t['profile']=='developpement':
                    box = suite.Sandbox(t)
                    for name,args in tool_sequence(t):
                        box.invoke(name,args)
                    if t['writable']:
                        self.assertTrue(box.passed, (lang, t['id'], box.calls[-1]))

    def test_sandbox_contracts(self):
        for lang in ('fr', 'en'):
            cases = {t['id']:t for t in suite.suite(lang)}
            for key, field, invalid in [('D2', 'workers', True), ('D4', 'telemetry', 0)]:
                t = cases[key]
                box = suite.Sandbox(t)
                for name,args in tool_sequence(t):
                    if name=='write_file' and field in args['content']:
                        args['content'] = json.dumps({**json.loads(args['content']), field:invalid})
                    box.invoke(name, args)
                self.assertFalse(box.passed)
            sql = 'ALTER TABLE drafts ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0,1)); PRAGMA user_version=2;'
            for statement, passes in [('-- first; comment\n' + sql + ' -- end;', True),
                                       (sql+' PRAGMA user_version=1;', False),
                                       (sql.replace('IN (0,1)', 'BETWEEN 0 AND 1'), False),
                                       (sql.replace('IN (0,1)', '= "sqlite_fail"()'), False), (sql.replace('DEFAULT 0','DEFAULT 1'), False)]:
                box = suite.Sandbox(cases['D9'])
                box.files['/repo/migrations/002.sql'] = statement
                self.assertEqual(box.validate()[0], passes)
            for key, path, original, replacement in [
                ('D1','/repo/pagination.py','return (n + size - 1) // size','return n and (n + size - 1) // size'),
                ('D10','/repo/retry.py','30 if retry_after > 30 else retry_after','retry_after > 30 and 30 or retry_after')]:
                t = cases[key]
                box = suite.Sandbox(t)
                for name,args in tool_sequence(t):
                    if name=='write_file':
                        self.assertIn(original, args['content'])
                        args['content'] = args['content'].replace(original, replacement)
                    box.invoke(name,args)
                self.assertTrue(box.passed, box.calls[-1])
                box.files[path] = box.files[path].replace(replacement, 'True')
                self.assertFalse(box.validate()[0])

    def test_text_numbers_and_headings(self):
        for lang in ('fr','en'):
            tests = {t['id']:t for t in suite.suite(lang)}
            for key in ('T5','T10'):
                t = tests[key]
                required = t['text_constraints']['required']
                answer = 'word '*t['text_constraints']['min_words'] + ', '.join(required) + '.'
                for correct in (answer, answer.replace('250 euros','250\u00a0euros')):
                    self.assertTrue(all(c['passed'] for c in text_suite.check(t, correct)))
                for item in required:
                    checks = text_suite.check(t, answer.replace(item,'1'+item))
                    self.assertEqual([c['key'] for c in checks if not c['passed']], ['literal:'+item])
            for last,ok in [('   ## Last', True), ('##\nNot a heading', False), ('### Last', False)]:
                text='## First\n'+'word '*220+'\n## Second\n'+last
                self.assertEqual(all(c['passed'] for c in text_suite.check(tests['T8'], text)), ok)

    def test_multi_turn_input_coverage_and_partial_text_denominator(self):
        def turn(n):
            return dict(response=dict(usage=dict(prompt_tokens=n)))
        metrics = protocol.metrics([turn(10),turn(60)], 2)
        self.assertEqual((metrics['prompt_tokens'],metrics['prompt_tokens_total']), (10,70))
        for missing in (turn(None), {}):
            self.assertIsNone(protocol.metrics([turn(10),missing], 2)['prompt_tokens_total'])
        text = next(t for t in suite.suite() if t['id']=='T1')
        summary = bench.summarize(dict(settings=dict(repeats=3), tests=[text]), [])
        self.assertEqual(summary['quality_profiles']['text']['text_planned'], 3)
        self.assertEqual(summary['quality_profiles']['text']['objective_planned'], 0)
