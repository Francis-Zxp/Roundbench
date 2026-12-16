import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council as C
from test_stats import dir_link   # 先导入：设计预览在导入时读文件，不能在 HOME 被换掉之后才第一次导入


class PanelEntrypointTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / 'config.json'
        self.state = self.root / 'panel-state.json'
        self.url = 'http://127.0.0.1:12345/panel'
        overrides = patch.multiple(C, HOME=tmp.name, CFG_PATH=str(self.config),
                                   REC_DIR=str(self.root / 'records'), TOPIC_DIR=str(self.root / 'topics'),
                                   WORK_DIR=str(self.root / 'workspace'), KEEP_FILE=str(self.root / 'keep.json'),
                                   PANEL_HTML=str(self.root / '面板.html'), PANEL_STATE=str(self.state),
                                   panel_url=Mock(return_value=self.url), panel_windows=Mock(return_value=[]),
                                   ensure_taskbar=Mock(), open_url=Mock(), show_panel_window=Mock(), tag_panel_window=Mock(),
                                   claude_logged_in=Mock(return_value=None), panel_state=Mock(), ag_panel_info=Mock(),
                                   write_panel=Mock(), write_index=Mock())
        overrides.start()
        self.addCleanup(overrides.stop)

    def test_fresh_install_uses_widget_and_remembers_default_after_first_save(self):
        self.assertFalse(C.load_cfg()['panel']['auto_open'])
        with patch.object(C, 'panel_viewer_age') as viewer:
            self.assertIsNone(C.ensure_panel('example'))
            viewer.assert_not_called()
        C.write_cfg({'panel': {'lang': 'ko'}})
        self.assertFalse(C.load_cfg()['panel']['auto_open'])
        for mode in ('auto', 'always', 'off'):
            self.config.unlink()
            C.write_cfg({'panel': {'taskbar': mode}})
            self.assertEqual(C.load_cfg()['panel']['auto_open'], mode == 'off')

    def test_existing_configs_keep_explicit_and_implicit_auto_open(self):
        for panel, expected in (({}, True), ({'taskbar': 'always'}, True),
                                ({'taskbar': 'auto', 'auto_open': True}, True),
                                ({'taskbar': 'off', 'auto_open': False}, False)):
            with self.subTest(panel=panel):
                self.config.write_text(json.dumps({'panel': panel}), encoding='utf-8')
                C.write_cfg({'panel': {'lang': 'en'}})
                self.assertEqual(C.load_cfg()['panel']['auto_open'], expected)
                self.assertEqual(json.loads(self.config.read_text(encoding='utf-8'))['panel'], dict(panel, lang='en'))

    def test_cli_preserves_navigation_on_launch_and_reuse(self):
        for base in ('#studio=1', '#view=flow', '#job=%ED%9A%8C%26A', '#thread=old-key'):
            for suffix in ('', '&src=click'):
                where = base + suffix
                with self.subTest(where=where), redirect_stdout(io.StringIO()):
                    C.panel_windows.return_value = []
                    self.assertEqual(C.main(['panel', '--app', '--goto', where]), 0)
                    C.open_url.assert_called_with(self.url + where, app=True, wait_tag=True)
                    C.open_url.reset_mock()
                    C.panel_windows.return_value = [(7, True)]
                    self.assertEqual(C.main(['panel', '--app', '--goto', where]), 0)
                    C.open_url.assert_not_called()
                    self.assertEqual(json.loads(self.state.read_text(encoding='utf-8'))['nav']['hash'], where)

    def test_goto_works_with_browser_file_and_no_open(self):
        where = '#view=flow&src=click'
        C.open_panel(goto=where)
        C.open_url.assert_called_once_with(self.url + where, app=False)
        C.open_url.reset_mock()
        self.assertEqual(C.open_panel(False, goto=where), self.url + where)
        C.open_url.assert_not_called()
        C.open_panel(serve=False, goto=where)
        C.open_url.assert_called_once_with(Path(C.PANEL_HTML).as_uri() + where, app=False)

    def test_invalid_goto_is_ignored_on_both_paths(self):
        for where in ('#job=', '#view=other', '#studio=1&src=other', '#job=x&src=click&src=click'):
            with self.subTest(where=where):
                self.assertEqual(C.open_panel(False, goto=where), self.url)
                C.request_nav(where)
                self.assertFalse(self.state.exists())

    def test_navigation_reports_snapshot_publication_failure(self):
        C.panel_windows.return_value = [(7, True)]
        for error in (None, OSError('offline')):
            with self.subTest(error=error), patch.object(C, 'write_panel', return_value=False, side_effect=error):
                self.assertFalse(C.request_nav('#job=one'))
                self.assertFalse(C.reuse_panel_window('#job=one'))

    def test_view_and_panel_index_only_use_contained_records(self):
        root = Path(C.REC_DIR)
        outside = self.root / 'outside'
        alias = root / 'alias'
        good = root / 'good'
        for d in (outside, good):
            d.mkdir(parents=True)
            C.wjson(d / 'job.json', {'id': d.name, 'kind': 'ask', 'prompt': 'q'})
            C.wjson(d / 'status.json', {'state': 'done'})
        sentinel = outside / 'view.js'
        sentinel.write_bytes(b'unchanged')
        dir_link(outside, alias)
        resolve_path = os.path.realpath
        C.write_view(str(outside))
        C.write_view(str(alias))
        C.open_panel(False, serve=False)
        self.assertEqual([n for n, _ in C.all_summaries()], ['good'])
        self.assertTrue((good / 'view.js').is_file())
        self.assertEqual(sentinel.read_bytes(), b'unchanged')
        (good / 'view.js').unlink()
        for name in ('job.json', 'answer.md'):
            def redirected_file(path):
                result = Path(resolve_path(path))
                return str(outside / name if result == good / name else result)
            with self.subTest(name=name), patch.object(C.os.path, 'realpath', side_effect=redirected_file):
                C.write_view(str(good))
                self.assertFalse((good / 'view.js').exists())

    def test_atomic_writer_only_uses_its_new_temporary_file(self):
        import threading
        target = self.root / 'cache'
        occupied = Path(f'{target}.{os.getpid()}.{threading.get_ident()}.tmp')
        occupied.write_bytes(b'keep')
        self.assertTrue(C.write_atomic(target, 'first'))
        with patch.object(os, 'replace', side_effect=PermissionError), patch.object(C.time, 'sleep'):
            self.assertFalse(C.write_atomic(target, 'second'))
        self.assertEqual(target.read_bytes(), b'first')
        self.assertEqual(occupied.read_bytes(), b'keep')
        self.assertEqual(list(self.root.glob('*.tmp')), [occupied])

    def test_detail_exports_explicit_project_and_known_web_setting_only(self):
        folder = Path(C.REC_DIR) / 'ask'
        folder.mkdir(parents=True)
        job = {'id': 'ask', 'kind': 'ask', 'origin': {'cwd': str(self.root)}}
        for web in (True, False, None):
            given = dict(job, target={'web': web}, cwd=str(self.root)) if web is not None else job
            C.wjson(folder / 'job.json', given)
            C.write_view(str(folder), {'state': 'done', 'project': {'root': str(self.root)}})
            view = json.loads((folder / 'view.js').read_text(encoding='utf-8').split('] = ', 1)[1].rstrip(';\n'))
            if web is None:
                self.assertNotIn('project_dir', view)
                self.assertNotIn('target', view)
            else:
                self.assertEqual(view['project_dir'], str(self.root))
                self.assertIs(view['target']['web'], web)

    def test_topic_view_links_saved_turns_and_keeps_cold_start_handoff_history(self):
        name = 'example'
        C.ensure_topic(name)
        jp, mp, _ = C.thread_paths(name)
        key = Path(jp).stem
        turn = {'id': 'r1', 'at': C.now(), 'from': 'user', 'to': 'codex'}
        C.save_topic(jp, dict(C.require_topic(jp), turns=[dict(turn, question='q', answer='a')]))
        Path(mp).write_text('body', encoding='utf-8')
        for kind, sender, target in [('handoff', 'user', 'codex'), ('return', 'codex', 'user'),
                                     ('handoff', 'user', 'claude'), ('handoff', 'user', 'claude'), ('return', 'claude', 'user')]:
            C.topic_flow(name, kind, sender, target)
        view = json.loads(Path(jp).with_suffix('.view.js').read_text(encoding='utf-8').split('] = ', 1)[1].rstrip(';\n'))
        self.assertEqual(view['turns'], [turn])
        self.assertEqual(view['flow'], C.build_index()['topics'][0]['flow'])
        self.assertEqual(view['flow'][1]['handoff_id'], 'topic-' + key + ':1')
        self.assertNotIn('handoff_id', view['flow'][-1])

    def test_normal_selftest_reports_only_local_success_in_ui_language(self):
        for lang, summary in (('zh', '本机检查通过'), ('en', 'Local checks passed'), ('ko', '로컬 점검 통과')):
            with self.subTest(lang=lang), patch.multiple(C, VERBOSE=False, PANEL_ON=False, DEPTH=0,
                    find_codex=Mock(return_value=['codex']), relay_ready=Mock(return_value=False),
                    claude_config_dir=Mock(return_value=str(self.root)), ag_status=Mock(return_value=(False, 'offline'))):
                self.config.write_text(json.dumps({'panel': {'lang': lang}}), encoding='utf-8')
                output = io.StringIO()
                with redirect_stdout(output):
                    code = C.selftest()
                self.assertEqual(code, 0, output.getvalue())
                self.assertEqual(output.getvalue().splitlines()[-1], summary)


if __name__ == '__main__':
    unittest.main()
