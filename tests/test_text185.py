"""Conformité Texte et réussite objective évaluées sur des dénominateurs distincts."""
import tempfile
import unittest

import bench
import quality
import suite


class TextResultTests(unittest.TestCase):
    def test_t6_requires_three_explicit_names_without_padding_and_versions_only_t6(self):
        before=suite.suite_180('fr')
        revised={t['id']:t for t in suite.suite_190('fr')}
        changed={t['id'] for t in before if t['test_hash']!=revised[t['id']]['test_hash']}
        self.assertEqual(changed,{'G5','G6','G7','T6'})
        for lang in ('fr','en'):
            with self.subTest(language=lang):
                old=next(t for t in suite.suite_180(lang) if t['id']=='T6')
                new=next(t for t in suite.suite(lang) if t['id']=='T6')
                answer=('Nora a confirmé. Eli est invité, sans réponse. Sam est indisponible mardi et son statut jeudi est inconnu. Aucune date confirmée ; envoyer le créneau pour validation.' if lang=='fr' else
                        'Nora confirmed. Eli is invited, with no reply. Sam is unavailable Tuesday and unconfirmed Thursday. No date is confirmed; send the proposed time for approval.')
                self.assertTrue(all(name in new['prompt'].split('\n\n',1)[0] for name in ('Nora','Eli','Sam')))
                self.assertFalse(suite.score(old,answer,suite.Sandbox(old),'complete')['constraints_passed'])
                self.assertTrue(suite.score(new,answer,suite.Sandbox(new),'complete')['constraints_passed'])
                self.assertFalse(suite.score(new,answer.replace('Sam','Samantha'),suite.Sandbox(new),'complete')['constraints_passed'])
                self.assertFalse(suite.score(new,answer,suite.Sandbox(new),'error')['constraints_passed'])

    def test_comparison_of_archived_text_has_no_zero_writing_score_and_keeps_length_issue(self):
        old=next(t for t in suite.suite_180('fr') if t['id']=='T1')
        # T1 historically checks length only; the example is not graded for prose.
        with tempfile.TemporaryDirectory() as directory:
            app=bench.Application(directory)
            name='Same model'
            cfg=app.store.save_config(dict(identity={},label=name,model=name,family=name,engine_id='test',engine_label='Test',declared={}))
            ids=[]
            for temp,word_count in [(0.2,90),(0.8,121)]:
                settings=bench.settings_from(dict(repeats=2,temperature=temp))
                session=dict(model=name,engine={'label':'Test'},kind='quality',settings=settings,metadata={},tests=[old])
                rid=app.store.create_run(cfg,session);ids.append(rid)
                trial=dict(id=old['id'],test_hash=old['test_hash'],title=old['title'],profile='text',repeat=1,status='complete',
                           final=' '.join(['mot']*word_count),score={},metrics={})
                app.store.add_trial(rid,trial)
            c=app.compare(ids)
            qa,qb=[s['aggregate']['quality'] for s in c['sessions']]
            self.assertEqual([qa['success_rate'],qb['success_rate']],[None,None])
            self.assertEqual([qa['text_constraints_rate'],qb['text_constraints_rate']],[50,0])
            self.assertEqual([qa['text_completed'],qb['text_completed']],[1,1])
            self.assertEqual(qb['text_length_only'],1)
            self.assertEqual(c['rows'][0]['values'][1]['text_issues'][0]['checks'][0]['actual'],121)
            self.assertEqual(c['rows'][0]['values'][1]['errors'],[])
            self.assertIn({'field':'generation.temperature','values':[0.2,0.8]},c['protocol_differences'])

    def test_mixed_unfinished_run_counts_planned_text_separately(self):
        t=next(t for t in suite.suite('fr') if t['id']=='T1')
        trial=dict(status='error',final='',metrics={})
        trial['assessment']=quality.assess(t,trial)
        q=quality.summary([trial],6,text_planned=3)
        self.assertEqual(q['objective_planned'],3)
        self.assertIsNone(q['success_rate'])
        self.assertEqual(q['text_execution_failures'],1)
        self.assertEqual(q['text_constraint_failures'],0)
