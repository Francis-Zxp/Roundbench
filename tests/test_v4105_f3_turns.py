"""F3 只在临时目录中模拟投递、等待中断、迟到的回答和面板再问。"""
from pathlib import Path
import unittest
from unittest.mock import patch

import council as C
from test_v4105_backend import HUB, StartupEnv


class RetryTests(StartupEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.multiple(C, PANEL_ON=False, AG_SETTLE=0, handoff_to=None, launch_antigravity=None))
        self.opened()
        self.cli.side_effect = self.reply
        self.jp, self.md, _ = C.thread_paths(C.ensure_topic('topic'))

    def reply(self, args, *a, **kw):
        if args[0] == 'new-conversation':
            return self.cli.return_value
        return 0, {'response': {'sendMessage': True}} if args[0] == 'send-message' else {}, HUB

    def start(self, thread='topic', question='A', **kwargs):
        d = C.create_ask_job('antigravity', question, thread=thread, **kwargs)
        with patch.object(C, 'ag_wait', side_effect=C.CouncilError('timeout')), self.assertRaisesRegex(C.CouncilError, 'timeout'):
            C.run_job(d)
        saved = (C.require_topic(self.jp)['sessions']['antigravity'] if thread
                 else C.rjson(Path(d, 'ag-target-0.json')))
        self.cli.reset_mock()
        return Path(d), saved['pending']

    def complete(self, ticket):
        C.ag_rows.return_value = [
            dict(type='USER_INPUT', step_index=0, content='[council-turn ' + ticket['turn'] + ']'),
            dict(type='PLANNER_RESPONSE', step_index=1, status='DONE', content='answer A')]

    def again(self, d, question='A', again=True):
        with patch.object(C, 'spawn_runner'), patch.object(C, 'write_index'):
            result = C._panel_action('/api/ask', dict(ref=d.name, prompt=question, again=again, target='antigravity'),
                                     lambda k: again and k == 'again')
        return self.records / result['id']

    def test_rejected_followup_preserves_completed_answer_for_retry(self):
        original, ticket = self.start()
        self.complete(ticket)
        def reject(args, *a, **kw):
            if args[0] == 'send-message':
                return 1, {'error': 'quota exceeded'}, HUB
            return self.reply(args)
        self.cli.side_effect = reject
        with self.assertRaises(C.CouncilError):
            C.run_job(C.create_ask_job('antigravity', 'B', thread='topic'))
        self.assertEqual([c.args[0][0] for c in self.cli.call_args_list], ['get-conversation-metadata', 'send-message'])
        self.cli.reset_mock()
        self.cli.side_effect = self.reply
        C.ag_rows.return_value = []
        self.assertIn('answer A', C.run_job(C.create_ask_job('antigravity', 'A', thread='topic')))
        self.cli.assert_not_called()
        turn, = C.require_topic(self.jp)['turns']
        self.assertEqual((turn['id'], turn['question'], turn['answer']), (original.name, 'A', 'answer A'))
        self.assertEqual(Path(self.md).read_text(encoding='utf-8').count('answer A'), 1)

    def test_successful_followup_archives_old_turn_before_new_delivery(self):
        original, ticket = self.start()
        self.complete(ticket)
        at_send = []
        def capture(args, *a, **kw):
            if args[0] == 'send-message':
                at_send.extend(C.require_topic(self.jp)['turns'])
            return self.reply(args)
        self.cli.side_effect = capture
        C.run_job(C.create_ask_job('antigravity', 'B', thread='topic'))
        self.assertEqual([t['answer'] for t in at_send], ['answer A'])
        self.assertEqual([t['question'] for t in C.require_topic(self.jp)['turns']], ['A', 'B'])
        self.assertEqual(C.topic_turns(Path(self.md).read_text(encoding='utf-8')), 2)
        self.cli.reset_mock()
        self.assertIn('answer A', C.run_job(self.again(original)))
        self.cli.assert_not_called()
        self.assertEqual(len(C.require_topic(self.jp)['turns']), 2)

    def test_archived_answer_survives_model_switch_and_preserves_new_session(self):
        original, ticket = self.start()
        self.complete(ticket)
        self.rpc.return_value = {'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (Medium)'}]}
        self.cli.return_value = (0, {'response': {'newConversation': {'conversationId': 'second'}}}, HUB)
        C.run_job(C.create_ask_job('antigravity', 'B', thread='topic'))
        self.assertEqual(self.cli.call_args.args[0][0], 'new-conversation')
        self.assertEqual([t['question'] for t in C.require_topic(self.jp)['turns']], ['A', 'B'])
        self.cli.reset_mock()
        retry = self.again(original)
        self.assertIn('answer A', C.run_job(retry))
        self.assertEqual(C.rjson(retry / 'job.json')['target']['effort'], 'high')
        self.assertEqual(C.require_topic(self.jp)['sessions']['antigravity']['id'], 'second')
        self.cli.assert_not_called()

    def test_panel_line_endings_match_pending_topic_request(self):
        original, ticket = self.start(question='A\r\nline')
        self.complete(ticket)
        self.assertIn('answer A', C.run_job(self.again(original, 'A\nline')))
        self.cli.assert_not_called()
        self.assertEqual(len(C.require_topic(self.jp)['turns']), 1)

    def test_repeated_source_ref_replays_archive_without_blocking_new_questions(self):
        original, ticket = self.start(question='A\r\nline')
        self.complete(ticket)
        C.run_job(C.create_ask_job('antigravity', 'B', thread='topic'))
        self.cli.reset_mock()
        for _ in range(2):
            self.assertIn('answer A', C.run_job(self.again(original, 'A\nline')))
        self.cli.assert_not_called()
        self.assertEqual(len(C.require_topic(self.jp)['turns']), 2)
        C.run_job(C.create_ask_job('antigravity', 'A\r\nline', thread='topic'))
        self.assertEqual(self.cli.call_args.args[0][0], 'send-message')

    def test_rejection_cannot_clear_another_request_key(self):
        def reject(args, *a, **kw):
            info = C.require_topic(self.jp)
            info['sessions']['antigravity']['pending']['request_key'] = 'other'
            C.save_topic(self.jp, info)
            return 1, {'error': 'quota exceeded'}, HUB
        self.cli.side_effect = reject
        with self.assertRaises(C.CouncilError):
            C.run_job(C.create_ask_job('antigravity', 'B', thread='topic'))
        saved = C.require_topic(self.jp)['sessions'].get('antigravity') or {}
        self.assertEqual((saved.get('pending') or {}).get('request_key'), 'other')

    def test_success_cannot_clear_another_request_key(self):
        def answer(*args):
            info = C.require_topic(self.jp)
            info['sessions']['antigravity']['pending']['request_key'] = 'other'
            C.save_topic(self.jp, info)
            return 'done', {}, []
        C.ag_wait.side_effect = answer
        C.run_job(C.create_ask_job('antigravity', 'A', thread='topic'))
        info = C.require_topic(self.jp)
        self.assertEqual((info['sessions']['antigravity'].get('pending') or {}).get('request_key'), 'other')
        self.assertEqual(info['turns'][0]['answer'], 'done')

    def test_failed_standalone_retry_uses_source_ticket_but_success_and_edits_send(self):
        original, ticket = self.start(None, 'A\r\nline')
        self.complete(ticket)
        retry = self.again(original, 'A\nline')
        self.assertIn('answer A', C.run_job(retry))
        self.cli.assert_not_called()
        for d in (self.again(retry, 'A\nline'), self.again(original, 'changed'), self.again(original, 'A\nline', False)):
            C.run_job(d)
        self.assertEqual([c.args[0][0] for c in self.cli.call_args_list], ['new-conversation'] * 3)

    def test_mismatched_standalone_ticket_does_not_resend_or_recover(self):
        original, ticket = self.start(None)
        self.complete(ticket)
        path = original / 'ag-target-0.json'
        saved = C.rjson(path)
        saved['pending']['request_key'] = 'other'
        C.save_json(path, saved)
        with self.assertRaises(C.CouncilError):
            C.run_job(self.again(original))
        self.cli.assert_not_called()

    def test_interrupted_standalone_retry_keeps_ticket_until_answer_arrives(self):
        original, ticket = self.start(None)
        C.set_status(str(original), state='interrupted', publish=False)
        retry = self.again(original)
        with self.assertRaisesRegex(C.CouncilError, '没有重复投递'):
            C.run_job(retry)
        self.complete(ticket)
        self.assertIn('answer A', C.run_job(self.again(retry)))
        self.cli.assert_not_called()

    def test_raw_recovery_does_not_mark_unsent_notes_as_read(self):
        C.add_topic_note('topic', 'kept for next time', 'user')
        original, ticket = self.start(raw=True)
        self.complete(ticket)
        retry = C.create_ask_job('antigravity', 'A', thread='topic')
        C.run_job(retry)
        self.assertEqual(Path(retry, 'prompt.md').read_bytes(), (original / 'prompt.md').read_bytes())
        C.run_job(C.create_ask_job('antigravity', 'B', thread='topic'))
        self.assertIn('kept for next time', self.cli.call_args.args[0][-1])

    def test_recovered_prompt_and_cursors_exclude_later_updates_until_next_send(self):
        C.add_topic_note('topic', 'already sent', 'user')
        original, ticket = self.start()
        self.complete(ticket)
        C.add_topic_note('topic', 'late note', 'user')
        info = C.require_topic(self.jp)
        info.setdefault('turns', []).append(dict(engine='claude', question='more', answer='late answer'))
        C.save_topic(self.jp, info)
        retry = C.create_ask_job('antigravity', 'A', thread='topic')
        self.assertIn('answer A', C.run_job(retry))
        self.cli.assert_not_called()
        saved = C.require_topic(self.jp)['sessions']['antigravity']
        self.assertEqual((saved['notes_seen'], saved['turns_seen']), (1, 0))
        self.assertEqual(Path(retry, 'prompt.md').read_bytes(), (original / 'prompt.md').read_bytes())
        C.run_job(C.create_ask_job('antigravity', 'B', thread='topic'))
        sent = self.cli.call_args.args[0][-1]
        self.assertIn('late note', sent)
        self.assertIn('late answer', sent)
        self.assertNotIn('already sent', sent)
        C.run_job(C.create_ask_job('antigravity', 'C', thread='topic'))
        self.assertNotIn('late note', self.cli.call_args.args[0][-1])
        self.assertNotIn('late answer', self.cli.call_args.args[0][-1])
