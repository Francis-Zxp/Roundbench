import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council as C


class ToolDiscoveryTest(unittest.TestCase):
    def test_antigravity_probe_uses_supplied_config_without_loading_another(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'custom-server.exe'
            exe.touch()
            cfg = {'antigravity': {'exe': str(exe)}}
            with patch.object(C, 'load_cfg', side_effect=AssertionError('unrelated config')), \
                    patch.object(C, 'codex_candidates', return_value=[]), patch.object(C.shutil, 'which', return_value=None):
                self.assertEqual(C.ag_exe(cfg), str(exe))
                ag = next(t for t in C.local_tools(cfg)['tools'] if t['id'] == 'antigravity')
                self.assertTrue(ag['installed'])

    def test_found_command_is_not_automatically_a_council_adapter(self):
        def which(cmd):
            return f'/private/user/{cmd}' if cmd in ('codex', 'claude', 'opencode', 'gh') else None

        with patch.object(C.shutil, 'which', side_effect=which), patch.object(C, 'IS_WIN', False), \
                patch.object(C, 'ag_exe', return_value='/private/user/ag'), \
                patch.object(C.subprocess, 'run', side_effect=AssertionError('不应启动任何工具')):
            result = C.local_tools()
        tools = {row['id']: row for row in result['tools']}
        self.assertTrue(tools['codex']['can_ask'])
        self.assertTrue(tools['antigravity']['can_ask'])
        self.assertEqual(tools['opencode']['source'], 'path')
        self.assertFalse(tools['opencode']['can_ask'])
        self.assertFalse(tools['copilot']['installed'])  # gh 不代表 Copilot CLI 已安装
        self.assertEqual(tools['copilot']['source'], 'not_found')
        self.assertNotIn('/private/user', json.dumps(result))

    def test_unavailable_integrations_remain_distinct_from_external_tools(self):
        with patch.object(C.shutil, 'which', return_value=None), patch.object(C, 'IS_WIN', False), \
                patch.object(C, 'ag_exe', side_effect=C.CouncilError('private path')):
            rows = {row['id']: row for row in C.local_tools()['tools']}
        self.assertTrue(rows['claude']['supported'])
        self.assertFalse(rows['claude']['can_ask'])
        self.assertFalse(rows['gemini']['supported'])
        self.assertNotIn('private path', str(rows))

    @unittest.skipUnless(os.name == 'nt', 'Windows 安装目录')
    def test_desktop_program_outside_path_can_be_discovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            cursor = Path(tmp, 'Programs', 'cursor', 'Cursor.exe')
            cursor.parent.mkdir(parents=True)
            cursor.touch()
            gemini = Path(tmp, 'npm', 'gemini.cmd')
            gemini.parent.mkdir()
            gemini.touch()
            with patch.dict(os.environ, {'LOCALAPPDATA': tmp, 'APPDATA': tmp}), patch.object(C.shutil, 'which', return_value=None), \
                    patch.object(C, 'ag_exe', side_effect=C.CouncilError('missing')):
                tools = {row['id']: row for row in C.local_tools()['tools']}
            self.assertEqual(tools['cursor']['source'], 'installation')
            self.assertTrue(tools['cursor']['installed'])
            self.assertFalse(tools['cursor']['can_ask'])
            self.assertEqual(tools['gemini']['source'], 'installation')

    @unittest.skipUnless(os.name == 'nt', 'Windows 本机应用')
    def test_antigravity_fallback_uses_the_same_entry_as_council(self):
        with tempfile.TemporaryDirectory() as tmp:
            component = Path(tmp, 'AppData/Local/Programs/antigravity/resources/bin/language_server.exe')
            component.parent.mkdir(parents=True)
            component.touch()
            (component.parents[2] / 'Antigravity.exe').touch()
            cfg = {'antigravity': {}}
            with patch.dict(os.environ, {'LOCALAPPDATA': str(Path(tmp, 'redirected'))}), \
                    patch.object(C.os.path, 'expanduser', return_value=tmp), patch.object(C, 'load_cfg', return_value=cfg):
                self.assertEqual(Path(C.ag_exe()), component)
                cfg['antigravity']['exe'] = str(Path(tmp, 'explicit', 'missing.exe'))
                with self.assertRaises(C.CouncilError):
                    C.ag_exe()


if __name__ == '__main__':
    unittest.main()
