"""离线清单与启动后的账号清单不同，所有应用和引擎边界均由 StartupEnv 模拟。"""
import hashlib
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from test_v4105_backend import HUB, StartupEnv
import council as C


HYDROGEN = 'gemini-4-hydrogen'
HIGH = '--model=gemini-4-hydrogen-high'


class ColdModelTests(StartupEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.multiple(C, PANEL_ON=False, launch_antigravity=None, handoff_to=None))
        self.popen.side_effect = self.opened
        def reply(args, *a, **kw):
            if args[0] == 'new-conversation':
                return self.cli.return_value
            return 0, {'response': {'sendMessage': True}} if args[0] == 'send-message' else {}, HUB
        self.cli.side_effect = reply
        C.save_json(C.PANEL_STATE, dict(ag_models=C.ag_capabilities(['Gemini 4 Hydrogen (Medium)']),
                                        ag_models_ts=time.time()))

    def completed_turn(self):
        C.ag_rows.return_value = [
            dict(type='USER_INPUT', step_index=0, content='[council-turn ticket]'),
            dict(type='PLANNER_RESPONSE', step_index=1, status='DONE', content='saved answer', output_tokens=12)]
        return dict(turn='ticket', before=-1, sent_at=time.time(), host_pid=HUB['pid'] - 1,
                    prompt_sha=hashlib.sha256(b'question').hexdigest())

    def old_topic(self, **extra):
        path = C.thread_paths(C.ensure_topic('topic'))[0]
        info = C.require_topic(path)
        info['sessions']['antigravity'] = dict(id='old', model=HYDROGEN, effort='medium', **extra)
        C.save_topic(path, info)
        return path

    def test_restarted_host_recovers_matching_completed_turn(self):
        result = C.call_antigravity('question', HYDROGEN, 'old', pending=self.completed_turn())
        self.assertEqual([c.args[0][0] for c in self.cli.call_args_list], ['get-conversation-metadata'])
        self.assertEqual((result['text'], result['usage']['output_tokens']), ('saved answer', 12))
        C.ag_wait.assert_not_called()
        C.call_antigravity('different prompt', HYDROGEN, 'old', pending=self.completed_turn())
        self.assertEqual(self.cli.call_args.args[0][0], 'send-message')

    def test_cold_adapter_builds_arguments_after_startup(self):
        C.call_antigravity('question', HYDROGEN, effort='medium')
        self.assertEqual(self.cli.call_args.args[0][:2], ['new-conversation', HIGH])

    def test_restarted_host_recovers_before_model_rebinding(self):
        path = self.old_topic(pending=self.completed_turn())
        d = C.create_ask_job('antigravity', 'question', thread='topic', raw=True)
        C.run_job(d)
        self.assertIn('saved answer', Path(d, 'answer.md').read_text(encoding='utf-8'))
        self.assertEqual(C.rjson(Path(d, 'job.json'))['target']['effort'], 'medium')
        session = C.require_topic(path)['sessions']['antigravity']
        self.assertEqual((session['id'], session['effort']), ('old', 'medium'))
        self.assertNotIn('pending', session)
        self.cli.assert_not_called()
        C.ag_wait.assert_not_called()

    def test_cold_ask_rebinds_topic_before_first_send(self):
        path = self.old_topic()
        d = C.create_ask_job('antigravity', 'question', thread='topic')
        self.popen.assert_not_called()
        self.assertEqual(C.rjson(Path(d, 'job.json'))['target']['effort'], 'medium')
        C.run_job(d)
        self.cli.assert_called_once()
        self.assertEqual(self.cli.call_args.args[0][:2], ['new-conversation', HIGH])
        self.assertEqual(C.rjson(Path(d, 'job.json'))['target']['auto']['effort'], 'high')
        session = C.require_topic(path)['sessions']['antigravity']
        self.assertEqual((session['id'], session['effort'], session['previous']), ('new', 'high', ['old']))
        self.assertIn(' · high', Path(d, 'answer.md').read_text(encoding='utf-8'))

    def test_cold_ask_restores_explicit_request_and_clears_retirement_note(self):
        d = C.create_ask_job('antigravity', 'question', model='new-family', effort='high')
        self.assertEqual(C.rjson(Path(d, 'job.json'))['target']['model'], HYDROGEN)
        self.rpc.return_value = {'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (High)'}, {'label': 'New Family (High)'}]}
        C.run_job(d)
        self.assertEqual(self.cli.call_args.args[0][1], '--model=new-family-high')
        target = C.rjson(Path(d, 'job.json'))['target']
        self.assertEqual((target['model'], target['effort']), ('new-family', 'high'))
        self.assertNotIn('choice_note', target)
        self.assertFalse(C.read_job_status(d).get('choice_lines'))
        self.assertNotIn('已下架', Path(d, 'answer.md').read_text(encoding='utf-8'))

    def test_cold_debaters_share_fresh_catalog_and_record_actual_seats(self):
        d = C.create_debate_job('question', a='antigravity', b='antigravity', moderator='none', rounds=0, verify=False)
        C.run_job(d)
        self.popen.assert_called_once()
        self.assertEqual([c.args[0][1] for c in self.cli.call_args_list], [HIGH, HIGH])
        self.assertEqual([v['effort'] for v in C.rjson(Path(d, 'round-0.json')).values()], ['high', 'high'])
        self.assertEqual({k: v['effort'] for k, v in C.read_job_status(d)['actual_seats'].items()}, {'a': 'high', 'b': 'high'})
        self.assertNotIn(' · medium', Path(d, 'summary.md').read_text(encoding='utf-8'))

    def test_cold_restart_during_cross_examination_rebuilds_prompt(self):
        self.opened()
        self.rpc.side_effect = [{'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (Medium)'}]}, self.rpc.return_value]
        def first_round(*args):
            self.hub.side_effect = C.CouncilError(C.AG_NOT_RUNNING)
            return 'first speech', {}, []
        C.ag_wait.side_effect = first_round
        d = C.create_debate_job('original question', a='antigravity', b='mock', moderator='none', rounds=1, verify=False)
        C.run_job(d)
        self.assertEqual([c.args[0][1] for c in self.cli.call_args_list], ['--model=gemini-4-hydrogen-medium', HIGH])
        self.assertIn('first speech', self.cli.call_args.args[0][-1])
        self.assertIn('original question', self.cli.call_args.args[0][-1])

    def test_cold_moderator_uses_new_catalog_at_summary_only(self):
        d = C.create_debate_job('question', a='mock', b='mock', moderator='antigravity', rounds=0, verify=False)
        def start(*args, **kw):
            self.assertEqual(C.call_mock.call_count, 2)
            return self.opened()
        self.popen.side_effect = start
        C.run_job(d)
        self.assertEqual(self.cli.call_args.args[0][1], HIGH)
        self.assertEqual(C.read_job_status(d)['moderator_used']['effort'], 'high')
        self.assertIn(' · high', Path(d, 'summary.md').read_text(encoding='utf-8'))

    def test_cold_alternate_moderator_records_effective_model(self):
        d = C.create_debate_job('question', a='mock', b='mock', moderator='claude', rounds=0, verify=False)
        C.call_claude.side_effect = C.call_codex.side_effect = C.CouncilError('offline')
        C.run_job(d)
        self.assertEqual(self.cli.call_args.args[0][1], HIGH)
        used = C.read_job_status(d)['moderator_used']
        self.assertEqual((used['engine'], used['effort']), ('antigravity', 'high'))
