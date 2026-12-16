"""独立单问的面板重试只读最初投递的快照。所有投递和回答均为临时样本。"""
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import council as C
from test_v4105_backend import StartupEnv


class RetrySnapshotTests(StartupEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.opened()
        self.enterContext(patch.multiple(C, PANEL_ON=False, AG_SETTLE=0, handoff_to=None, launch_antigravity=None,
                                         spawn_runner=Mock(), write_index=Mock()))
        self.file = self.root / 'input.md'
        self.file.write_bytes(b'V1\r\nline')
        self.original = Path(C.create_ask_job('antigravity', 'A', files=[self.file]))
        with patch.object(C, 'ag_wait', side_effect=C.CouncilError('timeout')), self.assertRaisesRegex(C.CouncilError, 'timeout'):
            C.run_job(self.original)
        turn = C.rjson(self.original / 'ag-target-0.json')['pending']['turn']
        C.ag_rows.return_value = [
            dict(type='USER_INPUT', step_index=0, content=f'[council-turn {turn}]'),
            dict(type='PLANNER_RESPONSE', step_index=1, status='DONE', content='based on V1')]
        self.cli.reset_mock()

    def retry(self, source):
        result = C._panel_action('/api/ask', dict(ref=source.name, prompt='A', again=True), lambda k: k == 'again')
        return self.records / result['id']

    def test_changed_attachment_keeps_first_materials_and_prompt(self):
        self.file.write_bytes(b'V2')
        with patch.object(C, 'read_text_file', wraps=C.read_text_file) as read:
            retry = self.retry(self.original)
            self.assertIn('based on V1', C.run_job(retry))
        self.cli.assert_not_called()
        for name in ('materials.md', 'prompt.md'):
            self.assertEqual((retry / name).read_bytes(), (self.original / name).read_bytes())
        read.assert_not_called()

    def test_missing_attachment_and_new_template_keep_original_prompt(self):
        self.file.unlink()
        with patch.object(C, 'tpl', return_value='NEW {问题}'):
            retry = self.retry(self.original)
            self.assertIn('based on V1', C.run_job(retry))
        self.cli.assert_not_called()
        self.assertEqual((retry / 'prompt.md').read_bytes(), (self.original / 'prompt.md').read_bytes())
        self.assertTrue(C.rjson(retry / 'job.json')['has_materials'])
        self.assertEqual((retry / 'materials.md').read_bytes(), (self.original / 'materials.md').read_bytes())

    def test_pending_retries_keep_first_job_id_and_snapshots(self):
        self.file.write_bytes(b'V2')
        first = self.retry(self.original)
        with patch.object(C, 'ag_rows', return_value=[]), self.assertRaisesRegex(C.CouncilError, '没有重复投递'):
            C.run_job(first)
        self.file.write_bytes(b'V3')
        second = self.retry(first)
        self.assertIn('based on V1', C.run_job(second))
        self.cli.assert_not_called()
        for retry in (first, second):
            self.assertEqual(C.rjson(retry / 'ag-target-0.json')['pending'].get('job_id'), self.original.name)
        for name in ('materials.md', 'prompt.md'):
            self.assertEqual((second / name).read_bytes(), (self.original / name).read_bytes())

    def test_missing_snapshot_does_not_substitute_live_attachment(self):
        (self.original / 'materials.md').unlink()
        self.file.write_bytes(b'V2')
        with self.assertRaises(C.CouncilError):
            C.run_job(self.retry(self.original))
        self.cli.assert_not_called()

    def test_cancelled_turn_reads_fresh_materials_only_after_reconciliation(self):
        self.file.write_bytes(b'V2')
        with patch.object(C, 'read_text_file', wraps=C.read_text_file) as read:
            retry = self.retry(self.original)
            read.assert_not_called()
        C.ag_rows.return_value[-1]['status'] = 'CANCELED'
        C.run_job(retry)
        self.cli.assert_called_once()
        self.assertIn('V2', self.cli.call_args.args[0][-1])
        self.assertIn(b'V2', (retry / 'materials.md').read_bytes())
        self.assertIn(b'V2', (retry / 'prompt.md').read_bytes())
        self.assertNotIn('job_id', C.rjson(retry / 'ag-target-0.json')['pending'])
