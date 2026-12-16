"""v3：始终只用一个面板窗口；设计预览只读。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from _integration import integration
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import council
import 设计预览 as preview


class SingleWindowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / '面板状态.json'
        for target, value in ((council, {'PANEL_STATE': str(self.state)}),):
            for k, v in value.items():
                p = patch.object(target, k, v)
                p.start()
                self.addCleanup(p.stop)
        for name, value in (('load_cfg', {'panel': {'auto_open': True, 'open_with': 'app'}}), ('panel_viewer_age', None),
                            ('panel_url', 'http://127.0.0.1:8765/面板.html')):
            p = patch.object(council, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows window enumeration')
    def test_panel_windows_recognizes_old_app_and_browser_titles(self):
        titles = {1:'白宫', 2:'白宫 - Microsoft Edge', 3:'AI 会商台', 4:'Roundbench', 5:'라운드벤치',
                  6:'白宫新闻', 7:'白宫'}
        with patch('ctypes.windll.user32') as win:
            win.EnumWindows.side_effect = lambda callback, param: [callback(h, param) for h in titles]
            win.GetWindowTextLengthW.side_effect = lambda h: len(titles[h])
            win.GetWindowTextW.side_effect = lambda h, buf, n: setattr(buf, 'value', titles[h])
            win.GetClassNameW.side_effect = lambda h, buf, n: setattr(buf, 'value', 'Other' if h == 7 else 'Chrome_WidgetWin_1')
            self.assertEqual(council.panel_windows(), [(1, True), (3, True), (4, True), (5, True), (2, False)])

    def test_new_council_reuses_the_open_window_even_when_it_is_minimised(self):
        with patch.object(council, 'panel_windows', return_value=[(123, True)]), patch.object(council, 'tag_panel_window'), \
                patch.object(council, 'show_panel_window') as show, patch.object(council, 'request_nav') as nav, \
                patch.object(council, 'open_url') as opened:
            self.assertEqual(council.ensure_panel('20261126-x'), 'reused')
        opened.assert_not_called()
        nav.assert_called_once_with('#studio=1')
        show.assert_called_once_with(123, False)          # 不抢正在写文档的人的键盘焦点

    def test_a_window_opens_only_when_none_exists(self):
        with patch.object(council, 'panel_windows', return_value=[]), patch.object(council, 'open_url', return_value='app') as opened:
            self.assertEqual(council.ensure_panel('20261126-x'), 'app')
            self.assertEqual(council.ensure_panel('20261126-y'), 'cooldown')   # 连续提问不会连开窗口
        opened.assert_called_once()

    def test_open_url_switches_to_the_existing_app_window(self):
        with patch.object(council, 'edge_exe', return_value='msedge.exe'), patch.object(council, 'panel_windows', return_value=[(5, True)]), \
                patch.object(council, 'reuse_panel_window') as reuse, patch.object(council.subprocess, 'Popen') as spawn, \
                patch.object(council, 'IS_WIN', True):
            self.assertEqual(council.open_url('http://127.0.0.1:8765/面板.html#job=abc'), 'app')
        spawn.assert_not_called()
        reuse.assert_called_once_with('#job=abc', activate=True)

    def test_navigation_request_travels_with_the_panel_data(self):
        self.state.write_text(json.dumps({'codex_checked_ts': 1}), encoding='utf-8')
        with patch.object(council, 'write_panel') as written:
            council.request_nav('#studio=1')
        saved = json.loads(self.state.read_text(encoding='utf-8'))
        self.assertEqual(saved['nav']['hash'], '#studio=1')
        self.assertEqual(saved['codex_checked_ts'], 1)      # 其他缓存原样保留
        written.assert_called_once()


class PreviewIsReadOnlyTests(unittest.TestCase):
    def test_only_council_data_files_come_from_the_live_folder(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(preview, 'LIVE', Path(tmp)):
            live = Path(tmp).resolve()
            self.assertEqual(preview.data_file('/面板数据.js'), live / '面板数据.js')
            self.assertEqual(preview.data_file('/会商记录/20261126-x/view.js'), live / '会商记录' / '20261126-x' / 'view.js')
            self.assertEqual(preview.data_file('/话题/JEP.view.js'), live / '话题' / 'JEP.view.js')
            for bad in ('/config.json', '/会商记录/../config.json/view.js', '/话题/../../x.view.js', '/会商记录/a/answer.md', '/保留.json'):
                self.assertIsNone(preview.data_file(bad), bad)

    def test_code_comes_from_the_new_design_and_stays_inside_its_assets(self):
        self.assertEqual(preview.code_file('/面板.html'), preview.HERE / '面板.html')
        self.assertEqual(preview.code_file('/面板素材/场景/工作室.js'), (preview.HERE / '面板素材' / '场景' / '工作室.js').resolve())
        self.assertEqual(preview.code_file('/面板素材/vendor/three/three.module.min.js'), (preview.HERE / '面板素材' / 'vendor' / 'three' / 'three.module.min.js').resolve())
        for bad in ('/面板素材/../council.py', '/council.py', '/面板素材/生成图标.py'):
            self.assertIsNone(preview.code_file(bad), bad)


class PreviewLauncherTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'win32', 'Windows widget')
    @integration
    def test_launcher_reuses_only_the_verified_native_widget(self):
        import os
        from unittest.mock import Mock
        import threading
        from contextlib import ExitStack
        from importlib.util import module_from_spec, spec_from_file_location
        import 任务栏小窗 as widget

        # 用两个临时 HTTP 服务核对预览身份，HWND、PID 和小窗派生均由测试提供。
        windows = {}
        def owner(hwnd, output):
            output._obj.value = 10000 + hwnd
            return 1
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            (Path(tmp) / 'workspace').mkdir()
            services = []
            for name in ('A', 'B'):
                root = Path(tmp, name)
                root.mkdir()
                with patch.dict(os.environ, COUNCIL_LIVE_HOME=str(root)), patch.multiple(council, HOME=str(ROOT), SEEN_MEMORY=[None]):
                    spec = spec_from_file_location('preview_' + name, preview.__file__)
                    module = module_from_spec(spec)
                    spec.loader.exec_module(module)
                    server = stack.enter_context(module.create_server(0))
                    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
                    thread.start()
                    stack.callback(thread.join)
                    stack.callback(server.shutdown)
                    services.append((root, server.server_port))

            root, port = services[0]
            other_root, other_port = services[1]

            def mock_widget(args, **kwargs):
                self.assertEqual(args[-2:], [str(Path(tmp) / '任务栏小窗.py'), '--preview'])
                service = (Path(kwargs['env']['COUNCIL_LIVE_HOME']), int(kwargs['env']['COUNCIL_PREVIEW_PORT']))
                self.assertIn(service, services)
                self.assertNotIn('COUNCIL_WIDGET_LOG', kwargs['env'])
                identity, suffix = widget.preview_widget_identity(service[1], preview.preview_identity())
                hwnd = len(windows) + 1
                windows['AICouncilWidgetPreview-' + suffix] = hwnd
                state = Path(tmp, 'workspace', f'小窗预览-{suffix}.json')
                state.write_text(json.dumps({'pid': 10000 + hwnd, 'identity': identity}), encoding='utf-8')
                return Mock()

            with (patch.dict(os.environ, COUNCIL_WIDGET_LOG=str(root / 'private.log')),
                  patch.object(preview, 'HERE', Path(tmp)), patch.object(preview, 'LIVE', root),
                  patch.object(widget.u32, 'FindWindowW', side_effect=windows.get),
                  patch.object(widget.u32, 'GetWindowThreadProcessId', side_effect=owner),
                  patch('subprocess.Popen', side_effect=mock_widget) as spawn):
                with self.assertRaises(OSError):
                    preview.launch_preview(other_port, widget=True)
                spawn.assert_not_called()
                self.assertEqual(preview.launch_preview(port, widget=True), f'http://127.0.0.1:{port}/')
                self.assertEqual(preview.launch_preview(port, widget=True), f'http://127.0.0.1:{port}/')
                spawn.assert_called_once()
                identity, suffix = widget.preview_widget_identity(port, preview.preview_identity())
                state = Path(tmp, 'workspace', f'小窗预览-{suffix}.json')
                receipt = json.loads(state.read_text(encoding='utf-8'))
                self.assertEqual(receipt['identity'], identity)
                for changed in (dict(receipt, pid=receipt['pid'] + 1), dict(receipt, identity=dict(identity, port=other_port))):
                    state.write_text(json.dumps(changed), encoding='utf-8')
                    self.assertFalse(preview._preview_widget_ready(identity, suffix))
                with patch.object(preview, 'LIVE', other_root), patch.dict(os.environ, COUNCIL_WIDGET_LOG=str(other_root / 'private.log')):
                    self.assertEqual(preview.launch_preview(other_port, widget=True), f'http://127.0.0.1:{other_port}/')
                    self.assertEqual(preview.launch_preview(other_port, widget=True), f'http://127.0.0.1:{other_port}/')
                self.assertEqual(spawn.call_count, 2)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows widget')
    def test_widget_start_refuses_overlapping_or_linked_output(self):
        import os
        import 任务栏小窗 as widget
        with tempfile.TemporaryDirectory() as tmp, patch('subprocess.Popen') as spawn:
            here = Path(tmp)
            (here / 'workspace').mkdir()
            live = here / 'live'
            live.mkdir()
            sentinel = live / 'fixture.txt'
            sentinel.write_bytes(b'private')
            with patch.object(preview, 'HERE', here), patch.object(preview, 'LIVE', here):
                with self.assertRaisesRegex(OSError, 'Unsafe widget output'):
                    preview.ensure_preview_widget(10001)
            with patch.object(preview, 'HERE', here), patch.object(preview, 'LIVE', live):
                for name in ('小窗预览位置.json', '小窗预览位置.json.12.34.tmp'):
                    linked = here / 'workspace' / name
                    os.link(sentinel, linked)
                    with self.assertRaisesRegex(OSError, 'Unsafe widget output'):
                        preview.ensure_preview_widget(10001)
                    linked.unlink()
                with patch.object(widget, 'preview_widget_identity', None, create=True):
                    with self.assertRaisesRegex(RuntimeError, 'Incompatible preview widget'):
                        preview.ensure_preview_widget(10001)
            spawn.assert_not_called()
            self.assertEqual(sentinel.read_bytes(), b'private')

    @integration
    def test_launch_on_selected_port_reuses_only_current_preview(self):
        self.check_preview_port()

    def check_preview_port(self):
        import os
        import queue
        import re
        import subprocess
        import threading

        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as errors:
            env = dict(os.environ, COUNCIL_LIVE_HOME=tmp, COUNCIL_PREVIEW_PORT='0')
            child = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', preview.__file__], env=env,
                                     stdout=subprocess.PIPE, stderr=errors, encoding='utf-8')
            ready = queue.Queue()
            reader = threading.Thread(target=lambda: ready.put(child.stdout.readline()))
            reader.start()
            try:
                try:
                    line = ready.get(timeout=8)
                except queue.Empty:
                    errors.seek(0)
                    detail = errors.read().decode('utf-8', 'replace').strip()
                    self.fail(f'Preview did not report its listening port (pid={child.pid}, exit={child.poll()}), stderr={detail!r}')
                if not line:
                    errors.seek(0)
                    self.fail(f'Preview exited ({child.poll()}): {errors.read().decode("utf-8", "replace")}')
                match = re.search(r'http://127\.0\.0\.1:(\d+)/', line)
                self.assertIsNotNone(match, line)
                port = int(match.group(1))
                self.assertGreater(port, 0)
                with patch.object(preview, 'LIVE', Path(tmp)):
                    self.assertTrue(preview.preview_ready(port))
                    self.assertIsNone(preview.ensure_preview(port))
                    result = subprocess.run([sys.executable, '-B', '-X', 'utf8', preview.__file__, '--ensure'],
                                            env=dict(env, COUNCIL_PREVIEW_PORT=str(port)),
                                            capture_output=True, encoding='utf-8', timeout=15)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), f'http://127.0.0.1:{port}/')
                    with patch.object(preview, 'PREVIEW_VERSION', 'older'):
                        self.assertFalse(preview.preview_ready(port))
                    with patch.object(preview, 'LIVE', Path(tmp) / 'another'):
                        self.assertFalse(preview.preview_ready(port))
            finally:
                if child.poll() is None:
                    child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                reader.join(5)
                child.stdout.close()

    def test_port_fixture_preserves_the_startup_diagnostic_when_cleanup_times_out(self):
        import io
        import queue
        import subprocess
        from unittest.mock import Mock, call
        child = Mock(pid=1234, stdout=io.StringIO(), **{'poll.return_value': None})
        child.wait.side_effect = [subprocess.TimeoutExpired('fixture', 5), 0]

        def slow_process(*args, stderr, **kwargs):
            stderr.write(b'fixture boot stalled')
            return child

        with (patch.object(subprocess, 'Popen', side_effect=slow_process),
              patch.object(queue.Queue, 'get', side_effect=queue.Empty),
              self.assertRaisesRegex(AssertionError, 'pid=1234.*fixture boot stalled')):
            self.check_preview_port()
        child.terminate.assert_called_once_with()
        child.kill.assert_called_once_with()
        self.assertEqual(child.wait.call_args_list, [call(timeout=5), call()])
        self.assertTrue(child.stdout.closed)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows cmd')
    @integration
    def test_trial_batch_resolves_the_script_from_its_own_directory(self):
        import os
        import subprocess
        source = (ROOT / '试用新版.cmd').read_text(encoding='utf-8')
        command = next(line for line in source.splitlines() if ' --ensure --widget' in line)
        self.assertIn('"%~dp0设计预览.py"', command)
        self.assertNotIn('cd /d', source.lower())
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp, '中文 预览 미리 보기')
            scripts.mkdir()
            (scripts / '设计预览.py').write_text('import sys\nprint("own-script", *sys.argv[1:])', encoding='utf-8')
            (Path(tmp) / '设计预览.py').write_text('print("wrong-script")', encoding='utf-8')
            # Run only the Python selection line. No browser or widget command enters this fixture.
            batch = scripts / 'probe.cmd'
            batch.write_bytes(('@echo off\r\nchcp 65001 >nul\r\n' + command + '\r\necho %PREVIEW_URL%\r\n').encode())
            result = subprocess.run([os.environ['COMSPEC'], '/d', '/c', str(batch)],
                                    cwd=tmp, capture_output=True, encoding='utf-8', timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'own-script --ensure --widget')

    def test_occupied_port_reports_failure_without_a_launch_url(self):
        import io
        import os
        import runpy
        from contextlib import redirect_stdout
        port = '54321'
        with (tempfile.TemporaryDirectory() as tmp, patch.object(council, 'HOME', str(ROOT)),
              patch.dict(os.environ, COUNCIL_LIVE_HOME=tmp, COUNCIL_PREVIEW_PORT=port),
              patch.object(sys, 'argv', [preview.__file__, '--ensure']),
              patch('http.client.HTTPConnection') as conn, patch('subprocess.Popen') as spawn,
              redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as failure):
            conn.return_value.getresponse.return_value.status = 409
            runpy.run_path(preview.__file__, run_name='__main__')
        spawn.assert_not_called()
        self.assertEqual(output.getvalue(), '')
        self.assertIn(port, str(failure.exception))
        self.assertIn('Port in use', str(failure.exception))

    def test_initialization_error_reaches_launcher(self):
        import subprocess
        from unittest.mock import Mock

        def failed_child(args, **kwargs):
            kwargs['stderr'].write(b'fixture startup failure')
            return Mock(**{'poll.return_value': 1})

        with patch.object(preview, '_probe_preview', return_value=None), patch.object(subprocess, 'Popen', failed_child):
            with self.assertRaisesRegex(RuntimeError, 'fixture startup failure'):
                preview.ensure_preview(54321)


if __name__ == '__main__':
    unittest.main()
