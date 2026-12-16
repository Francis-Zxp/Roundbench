"""F3 交接结果及按话题隔离。所有外部派发均由 StartupEnv 的模拟适配器接管。"""
import os
from pathlib import Path
import stat
import unittest
from unittest.mock import Mock, patch

import council as C
from test_seen import CouncilEnv
from test_v4105_backend import HUB, StartupEnv


class DeliveryTests(StartupEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.opened()
        self.enterContext(patch.multiple(C, PANEL_ON=False, focus_antigravity=Mock(), is_preview=Mock(return_value=False)))

    def submit(self, rid):
        return C._panel_submit('/api/handoff', dict(request_id=rid, target='antigravity', brief='brief'), lambda k: False)

    def test_model_fetch_failure_before_creation_is_unsent(self):
        error = 'AgentApi: Failed to fetch available models'
        self.cli.return_value = (1, {'error': error}, HUB)
        status, result = self.submit('models')
        self.assertEqual((status, result['state']), (400, 'unsent'))
        self.assertIn('brief', Path(result['draft_path']).read_text(encoding='utf-8'))
        self.assertEqual(self.submit('models'), (status, result))
        self.cli.assert_called_once()
        self.cli.return_value = (1, {'error': error, 'response': {'newConversation': {'conversationId': 'new'}}}, HUB)
        status, result = self.submit('created')
        self.assertEqual((status, result['state'], result['conv']), (200, 'delivered', 'new'))

    def test_unsent_receipt_write_failure_keeps_draft_retryable(self):
        save = C.save_json
        self.cli.return_value = (1, {'error': 'InvalidArgument'}, HUB)
        for rid in ('transient', 'persistent'):
            failed = False
            def fail(file, value):
                nonlocal failed
                if value.get('state') == 'error' and value.get('request_id') == rid and (not failed or rid == 'persistent'):
                    failed = True
                    raise PermissionError('final receipt')
                return save(file, value)
            with self.subTest(rid=rid), patch.object(C, 'save_json', fail):
                status, result = self.submit(rid)
                self.assertTrue(failed)
                self.assertEqual((status, result['state']), (400, 'unsent'))
                self.assertTrue(Path(result['draft_path']).is_file())
                if rid == 'transient':
                    self.assertEqual(self.submit(rid), (status, result))
        self.assertEqual(self.cli.call_count, 2)


class TopicTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.enterContext(patch.object(C, 'HOME', str(self.root)))
        for key in ('good', 'bad'):
            C.save_json(self.topics / (key + '.json'), dict(name=key, sessions={}))

    def turns(self):
        return {row['key']: row['turns'] for row in C.build_index()['topics']}

    def test_temporarily_blocked_markdown_is_skipped_and_retried_without_edits(self):
        path = self.topics / 'bad.md'
        path.write_text('## 2026-01-01 00:00:00\n', encoding='utf-8')
        read = open
        def busy(file, *args, **kwargs):
            if str(file) == str(path):
                raise PermissionError('busy markdown')
            return read(file, *args, **kwargs)
        with patch('builtins.open', busy), patch('io.open', busy):
            during = self.turns()
        self.assertEqual((during, self.turns()), ({'good': 0}, {'good': 0, 'bad': 1}))
        self.assertIn('busy markdown', (self.work / '面板发布.log').read_text(encoding='utf-8'))
        path.write_text('', encoding='utf-8')
        self.assertEqual(self.turns(), {'good': 0, 'bad': 0})

    def test_redirected_topic_locks_are_never_opened(self):
        lock = self.topics / 'bad.lock'
        lstat = os.lstat
        for target in (lock, self.topics / 'bad.lock.lck'):
            target.touch()
            def redirect(file, *args, **kwargs):
                if str(file) == str(target):
                    return os.stat_result((stat.S_IFLNK,) + (0,) * 9)
                return lstat(file, *args, **kwargs)
            with self.subTest(target=target.name), patch.object(os, 'lstat', redirect), patch('builtins.open', wraps=open) as opened:
                self.assertEqual(self.turns(), {'good': 0})
                with self.assertRaises(C.CouncilError), C.ThreadLock(str(lock)):
                    self.fail('redirected lock was acquired')
                self.assertNotIn(str(target), [str(call.args[0]) for call in opened.call_args_list])
