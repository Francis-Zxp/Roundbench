import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council


class ProviderQuotaTest(unittest.TestCase):
    def test_unknown_claude_snapshot_does_not_hide_recent_desktop_reading(self):
        now = 1_800_000_000
        with tempfile.TemporaryDirectory() as tmp:
            desktop = Path(tmp) / 'Claude' / 'plan-usage-history.json'
            desktop.parent.mkdir()
            council.wjson(str(desktop), {'samples': [
                {'t': (now - 60) * 1000, 'u': {'fh': 30, 'sd': 20}},
                {'t': (now + 1000) * 1000, 'u': {'fh': 91, 'sd': 99}},
            ]})
            snap = {'tool': 'claude', 'ts': now - 10, 'used_5h': -1, 'used_7d': 105}
            snap_path = str(Path(tmp) / 'tidepool_quota.json')
            with patch.dict(os.environ, {'LOCALAPPDATA': tmp, 'APPDATA': tmp}), \
                    patch.object(council.tempfile, 'gettempdir', return_value=tmp):
                council.wjson(snap_path, snap)
                reading = council.claude_plan_usage(now)
                self.assertEqual((reading['used_5h'], reading['used_7d']), (30, 20))
                council.wjson(snap_path, dict(snap, used_5h=0))
                reading = council.claude_plan_usage(now)
                self.assertEqual(reading['source'], 'Claude Code 状态栏')
                self.assertEqual(reading['used_5h'], 0)
                self.assertIsNone(reading['used_7d'])

    def test_changing_default_gemini_uses_its_own_quota(self):
        cfg = {'antigravity': {'model': 'gemini-4-argon', 'effort': 'medium'}}
        models = {'clientModelConfigs': [
            {'label': 'Gemini 4 Argon (Medium)', 'quotaInfo': {'remainingFraction': .35}},
            {'label': 'Gemini 4 Neon (High)', 'quotaInfo': {'remainingFraction': .80}},
        ]}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(council, 'PANEL_STATE', str(Path(tmp) / 'state.json')), \
                patch.object(council, 'load_cfg', return_value=cfg), \
                patch.object(council, 'ag_hub', return_value={}) as hub, \
                patch.object(council, 'ag_rpc', side_effect=[{}, models, {}, models]):
            self.assertEqual(council.ag_panel_info(True)['model_left'], .35)
            cfg['antigravity'].update(model='gemini-4-neon', effort='high')
            # 默认读法只看缓存：换了默认模型，旧模型的额度读数不能冒充
            with patch.object(council, 'quota_refresh_request') as kick:
                swapped = council.ag_panel_info()
            self.assertNotIn('model_left', swapped)
            kick.assert_called_once_with(('ag',))
            self.assertEqual(council.ag_panel_info(True)['model_left'], .80)
            with patch.object(council, 'quota_refresh_request') as kick:
                self.assertEqual(council.ag_panel_info()['model_left'], .80)   # 新鲜的缓存：不再请求刷新、不查 hub
            kick.assert_not_called()
            self.assertEqual(hub.call_count, 2)


    def test_failed_gemini_poll_retains_a_sample_published_during_the_rpc(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(council, 'PANEL_STATE', str(Path(tmp) / 'state.json')), \
                patch.object(council, 'load_cfg', return_value={}), patch.object(council, 'ag_hub', return_value={}):
            def rpc(*args, **kwargs):
                council.wjson(council.PANEL_STATE, {'ag_checked': '11:20', 'antigravity': {'weekly': .35}, 'other': 42})
                raise council.CouncilError('offline')
            with patch.object(council, 'ag_rpc', side_effect=rpc):
                info = council.ag_panel_info(True)
            self.assertEqual(info['weekly'], .35)
            self.assertEqual(info['samples']['weekly'], {'at': '11:20', 'stale': True, 'error': 'rpc_failed'})
            self.assertEqual(council.rjson(council.PANEL_STATE)['other'], 42)

    def test_gemini_keeps_each_last_success_and_explains_missing_samples(self):
        buckets = {'response': {'groups': [{'buckets': [
            {'bucketId': 'gemini-weekly', 'remainingFraction': .2, 'resetTime': 'W'},
            {'bucketId': 'gemini-5h', 'remainingFraction': .4, 'resetTime': 'H'}]}]}}
        models = {'clientModelConfigs': [{'label': 'Gemini 4 Argon (Medium)', 'quotaInfo': {'remainingFraction': 0}}]}
        partial = {'response': {'groups': [{'buckets': [{'bucketId': 'gemini-5h', 'remainingFraction': .7}]}]}}
        cfg = {'antigravity': {'model': 'gemini-4-argon', 'effort': 'medium'}}
        error = council.CouncilError('fixture failure')
        with tempfile.TemporaryDirectory() as tmp, patch.object(council, 'PANEL_STATE', str(Path(tmp) / 'state.json')), \
                patch.object(council, 'load_cfg', return_value=cfg), patch.object(council, 'ag_hub', return_value={}) as hub, \
                patch.object(council, 'ag_rpc', side_effect=[buckets, models, partial, error, error, models]):
            original = council.ag_panel_info(True)
            updated = council.ag_panel_info(True)
            self.assertEqual((updated['weekly'], updated['weekly_reset'], updated['five_hour'], updated['model_left']), (.2, 'W', .7, 0))
            for key, cause in [('model', 'rpc_failed'), ('weekly', 'sample_missing')]:
                self.assertEqual(updated['samples'][key], dict(original['samples'][key], stale=True, error=cause))
            self.assertFalse(updated['samples']['five_hour']['stale'])
            retry = council.ag_panel_info(True)
            self.assertEqual(retry['five_hour'], .7)
            self.assertEqual(retry['samples']['five_hour']['error'], 'rpc_failed')
            self.assertFalse(retry['samples']['model']['stale'])
            hub.side_effect = error
            cfg['antigravity']['model'] = 'gemini-4-neon'
            offline = council.ag_panel_info(True)
            self.assertFalse(offline['running'])
            self.assertNotIn('model_left', offline)
            self.assertEqual(offline['samples']['model'], {'at': None, 'stale': True, 'error': 'hub_unavailable'})
            self.assertEqual((offline['weekly'], offline['five_hour']), (.2, .7))


if __name__ == '__main__':
    unittest.main()
