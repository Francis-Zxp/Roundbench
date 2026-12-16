import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council


class CodexQuotaTest(unittest.TestCase):
    NOW = 1_800_000_000

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for ctx in (patch.dict(os.environ, {'CODEX_HOME': str(self.home / '.codex')}),
                    patch.object(council.os.path, 'expanduser', return_value=str(self.home)),
                    patch.object(council.time, 'time', return_value=self.NOW),
                    patch.object(council, 'PANEL_STATE', str(self.home / 'panel.json'))):
            ctx.start()
            self.addCleanup(ctx.stop)

    def window(self, minutes, used, reset=None):
        return {'window_minutes': minutes, 'used_percent': used,
                'resets_at': self.NOW + 600 if reset is None else reset}

    def sample(self, offset, **limits):
        stamp = dt.datetime.fromtimestamp(self.NOW + offset, dt.timezone.utc).isoformat()
        return {'type': 'event_msg', 'timestamp': stamp,
                'payload': {'type': 'token_count', 'rate_limits': limits}}

    def rollout(self, name, *events, mtime=None):
        p = Path(os.environ['CODEX_HOME']) / 'sessions/2026/11/24' / f'rollout-{name}.jsonl'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(''.join(json.dumps(ev) + '\n' for ev in events), encoding='utf-8')
        if mtime is not None:
            os.utime(p, (mtime, mtime))

    def test_skips_missing_malformed_and_model_specific_limits(self):
        self.rollout('one', self.sample(-3, primary=self.window(10080, 21)),
                     self.sample(-2, limit_id='separate-model', primary=self.window(10080, 95)),
                     self.sample(-1, limit_id='codex', secondary=self.window(10080, 'unknown')),
                     {'timestamp': self.sample(-1)['timestamp'], 'payload': {'rate_limits': None}})
        self.assertEqual(council.codex_quota()['used'], 21)

    def test_fresh_tail_sample_avoids_reading_older_megabytes(self):
        import io
        self.rollout('large', self.sample(-1, primary=self.window(10080, 27)))
        path = next(self.home.rglob('rollout-*.jsonl'))
        data = b'{}\n' * 500000 + path.read_bytes()
        reads = []
        class Measured(io.BytesIO):
            def read(self, *args):
                block = super().read(*args)
                reads.append(len(block))
                return block
        with patch('builtins.open', return_value=Measured(data)):
            self.assertEqual(council.codex_quota()['used'], 27)
        self.assertLessEqual(sum(reads), 65536)

    def test_quota_finds_split_lines_but_stays_inside_four_mib(self):
        self.rollout('boundary', self.sample(-5, primary=self.window(10080, 42)))
        path = next(self.home.rglob('rollout-*.jsonl'))
        sample = path.read_bytes().strip()
        for sep in (b'\r\n', b'\n', b'\r'):
            with self.subTest(separator=sep):
                path.write_bytes(b'x' * 1000 + sep + sample + sep + b'x' * (65536 - len(sample) // 2))
                self.assertEqual(council.codex_quota()['used'], 42)
        path.write_bytes(sample + b'\n' + b'x' * (4 * 1024 * 1024))
        self.assertIsNone(council.codex_quota())

    def test_uses_sample_time_across_active_sessions(self):
        self.rollout('one', self.sample(-90, primary=self.window(10080, 10)), mtime=self.NOW)
        self.rollout('two', self.sample(-20, limit_id='codex', secondary=self.window(10080, 32),
                                        primary=self.window(300, 97)), mtime=self.NOW - 10)
        q = council.codex_quota()
        self.assertEqual((q['used'], q['five_hour']['used']), (32, 97))

    def test_does_not_report_expired_window_as_full(self):
        self.rollout('one', self.sample(-20, primary=self.window(300, 0),
                                        secondary=self.window(10080, 100, self.NOW)))
        q = council.codex_quota()
        self.assertIsNone(q['used'])
        self.assertTrue(q['reset_passed'])
        self.assertEqual(q['five_hour']['used'], 0)
        self.assertIsNone(council.codex_weekly_used())

    def test_reads_configured_codex_profile_and_does_not_mix_windows(self):
        os.environ['CODEX_HOME'] = str(self.home / 'custom')
        self.rollout('one', self.sample(-30, secondary=self.window(10080, 45)),
                     self.sample(-25, primary=self.window(300, 87)))
        q = council.codex_quota()
        self.assertEqual(q['five_hour']['used'], 87)
        self.assertIsNone(q['used'])

    def test_clears_old_panel_value_when_source_disappears(self):
        council.wjson(council.PANEL_STATE, {'codex_quota': {'used': 40}, 'codex_weekly_used': 40,
                                            'claude_logged_in': True})
        ps = council.panel_state(refresh_codex=True)
        self.assertIsNone(ps.get('codex_quota'))
        self.assertIsNone(ps.get('codex_weekly_used'))
        self.assertTrue(ps['claude_logged_in'])


if __name__ == '__main__':
    unittest.main()
