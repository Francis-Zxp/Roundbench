"""F4 回执写入连续失败后的原编号核对。只用隔离的本机面板和模拟交接。"""
from pathlib import Path
import unittest
from unittest.mock import patch

import council as C
import test_panel_ask


class UnsentReceiptTests(unittest.TestCase):
    def setUp(self):
        self.api = test_panel_ask.PanelApiTests()
        self.addCleanup(self.api.doCleanups)
        self.api.setUp()
        self.rid = 'unsent'
        self.body = dict(request_id=self.rid, target='antigravity', brief='one')
        self.file = Path(C._panel_request_file(self.rid))

        def reject(*args, **kwargs):
            kwargs['before_effect']()
            exc = C.CouncilError('simulated rejection')
            exc.details = {'draft_path': 'saved-draft.md'}
            raise exc

        self.dispatch = self.enterContext(patch.object(C, 'handoff_to', side_effect=reject))
        save = C.save_json
        self.failures = 0
        self.busy = True

        def fail(file, value):
            if self.busy and file == str(self.file) and value.get('state') == 'error':
                self.failures += 1
                raise PermissionError('receipt busy')
            return save(file, value)

        self.enterContext(patch.object(C, 'save_json', fail))
        self.first = self.api.post('/api/handoff', self.body)
        status, result = self.first
        self.assertEqual((status, result['state'], self.failures), (400, 'unsent', 2))
        self.expected = dict(request_id=self.rid, state='error', status=status, result=result)
        pending = C.rjson(self.file)
        self.assertEqual((pending['state'], pending['phase']), ('pending', 'executing'))
        self.saved = dict(pending, **self.expected)

    def test_lookup_returns_unsent_and_repairs_after_storage_recovers(self):
        self.assertEqual(self.api.lookup(self.rid), self.expected)
        self.assertEqual(self.failures, 3)
        self.busy = False
        self.assertEqual(self.api.lookup(self.rid), self.expected)
        self.assertEqual(C.rjson(self.file), self.saved)
        self.dispatch.assert_called_once()

    def test_replay_returns_unsent_and_repairs_without_redispatch(self):
        self.assertEqual(self.api.post('/api/handoff', self.body), self.first)
        self.assertEqual(self.failures, 3)
        self.busy = False
        self.assertEqual(self.api.post('/api/handoff', self.body), self.first)
        self.assertEqual(C.rjson(self.file), self.saved)
        self.dispatch.assert_called_once()

    def test_replay_during_lock_file_failure_still_returns_unsent(self):
        with patch.object(C, 'file_lock', side_effect=PermissionError('lock busy')):
            self.assertEqual(self.api.lookup(self.rid), self.expected)
            self.assertEqual(self.api.post('/api/handoff', self.body), self.first)
            self.assertEqual(self.api.post('/api/handoff', dict(self.body, brief='other'))[0], 409)
        self.busy = False
        self.assertEqual(self.api.post('/api/handoff', self.body), self.first)
        self.assertEqual(C.rjson(self.file), self.saved)
        self.dispatch.assert_called_once()

    def test_missing_registration_still_rejects_conflicting_fingerprint(self):
        self.file.unlink()
        self.busy = False
        status, result = self.api.post('/api/handoff', dict(self.body, brief='other'))
        self.assertEqual(status, 409)
        self.assertEqual(result['code'], 'request_conflict')
        self.assertEqual(self.api.post('/api/handoff', self.body), self.first)
        self.assertEqual(C.rjson(self.file), self.saved)
        self.dispatch.assert_called_once()
