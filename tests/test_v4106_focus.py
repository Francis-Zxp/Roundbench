"""仅用模拟的底盘、进程树和 StartupEnv 验证冷启动还焦点。"""
import ctypes
import threading
import unittest
from unittest.mock import Mock, patch

import council as C
from test_v4105_backend import HUB, MODELS, StartupEnv


@unittest.skipUnless(C.IS_WIN, 'Windows process list')
def test_process_list_matches_executable_name_and_closes_snapshot():
    kernel = Mock()
    kernel.CreateToolhelp32Snapshot.return_value = 42
    rows = iter([(20, 1, 'ANTIGRAVITY.EXE'), (21, 20, 'Antigravity.exe'), (22, 20, 'Antigravity.exe.old'),
                 (23, 20, 'language_server.exe')])
    def read(handle, out):
        entry = next(rows, None)
        if entry:
            item = out._obj
            item.pid, item.parent, item.exe = entry
        return bool(entry)
    kernel.Process32FirstW.side_effect = kernel.Process32NextW.side_effect = read
    with patch.object(ctypes, 'WinDLL', return_value=kernel):
        assert C._ag_process_parents() == {20: 1, 21: 20}
    kernel.CloseHandle.assert_called_once()


@unittest.skipUnless(C.IS_WIN, 'Windows desktop')
class FocusTests(StartupEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.user = Mock()
        self.user.GetForegroundWindow.return_value = 100
        self.user.IsWindow.return_value = True
        self.user.IsIconic.return_value = False
        self.user.IsWindowVisible.return_value = True
        self.user.SetForegroundWindow.return_value = True
        self.user.EnumWindows.side_effect = self.windows
        self.user.GetWindowThreadProcessId.side_effect = self.owner
        self.owners = {300: 30, 100: 10, 200: 20}
        self.parents = Mock(return_value={20: 1, 30: 1})
        self.desktop = Mock(return_value=self.user)
        self.enterContext(patch.multiple(C, create=True, _ag_user32=self.desktop, _ag_process_parents=self.parents,
                                         PANEL_ON=False, _refresh_taskbar=Mock()))
        self.popen.return_value.pid = 20
        self.popen.side_effect = self.launch

    def windows(self, callback, data):
        for handle in self.owners:
            if not callback(handle, data):
                break
        return 1

    def owner(self, handle, out):
        out._obj.value = self.owners[handle]
        return 1

    def launch(self, *args, **kwargs):
        self.user.GetForegroundWindow.return_value = 200
        return self.opened()

    def during_probe(self, operation, error=None):
        observed = threading.Event()
        def act(*args):
            observed.set()
            if error:
                raise error
            return True
        operation.side_effect = act
        def probe(*args, **kwargs):
            self.assertTrue(observed.wait(2), '等待模型期间没有调用窗口接口')
            return MODELS
        self.rpc.side_effect = probe

    def test_cold_question_restores_original_during_probe(self):
        self.during_probe(self.user.SetForegroundWindow)
        self.assertIn('answer', C.run_job(C.create_ask_job('antigravity', 'question')))
        self.user.ShowWindowAsync.assert_called_once_with(200, 7)
        self.user.SetForegroundWindow.assert_called_once_with(100)
        self.popen.assert_called_once()

    def test_handoff_keeps_window_visible(self):
        self.assertEqual(C.handoff_to('antigravity', 'brief')['how'], 'sent')
        self.assertIsNone(self.popen.call_args.kwargs['startupinfo'])
        self.desktop.assert_not_called()
        self.user.ShowWindowAsync.assert_not_called()

    def test_existing_or_unknown_app_is_never_minimized(self):
        for running in (True, None):
            self.process.return_value = running
            self.hub.side_effect = [C.CouncilError('offline'), HUB]
            self.assertEqual(C.call_antigravity('q', 'pro')['text'], 'answer')
        self.popen.assert_called_once()  # 枚举失败仍沿用原有启动策略，但不接管底盘。
        self.desktop.assert_not_called()
        self.user.ShowWindowAsync.assert_not_called()

    def test_follow_up_api_errors_do_not_block_delivery(self):
        for api in ('GetForegroundWindow', 'EnumWindows', 'ShowWindowAsync', 'SetForegroundWindow'):
            with self.subTest(api=api), patch.object(self.user, api) as failed:
                self.during_probe(failed, OSError(api))
                self.hub.side_effect = C.CouncilError('offline')
                self.user.GetForegroundWindow.return_value = 100
                self.cli.side_effect = [(0, {}, HUB), (0, {'response': {'sendMessage': True}}, HUB)]
                self.assertEqual(C.call_antigravity('next', 'pro', 'old')['text'], 'answer')
                self.assertTrue(failed.called, api)

    def test_debater_moderator_and_substitute_each_watch_their_own_launch(self):
        for a, moderator in [('antigravity', 'none'), ('mock', 'antigravity'), ('mock', 'claude')]:
            self.hub.side_effect = C.CouncilError('offline')
            self.user.GetForegroundWindow.return_value = 100
            self.user.ShowWindowAsync.reset_mock()
            self.during_probe(self.user.ShowWindowAsync)
            d = C.create_debate_job('question', a=a, b='mock', moderator=moderator, rounds=0, verify=False)
            with self.subTest(a=a, moderator=moderator), \
                    patch.object(C, 'call_claude', side_effect=C.CouncilError('offline')), \
                    patch.object(C, 'call_codex', side_effect=C.CouncilError('offline')):
                C.run_job(d)
                self.user.ShowWindowAsync.assert_called_once_with(200, 7)

    def test_ready_stops_watch_before_delivery(self):
        started = threading.Event()
        def watch(user, previous, pid, stop, deadline):
            self.stop = stop
            started.set()
        def probe(*args, **kwargs):
            self.assertTrue(started.wait(2))
            self.assertFalse(self.stop.is_set())
            return MODELS
        def deliver(*args, **kwargs):
            self.assertTrue(self.stop.is_set())
            return self.cli.return_value
        self.rpc.side_effect = probe
        self.cli.side_effect = deliver
        with patch.object(C, '_watch_ag_focus', create=True, side_effect=watch):
            self.assertEqual(C.call_antigravity('q', 'pro')['text'], 'answer')

    def watch(self, seconds=60, on_wait=None):
        clock, stop = Mock(), Mock()
        clock.monotonic.return_value = 0
        stop.is_set.return_value = False
        def tick(delay):
            clock.monotonic.return_value += delay
            if on_wait:
                on_wait()
            return stop.is_set()
        stop.wait.side_effect = tick
        with patch.object(C, 'time', clock):
            C._watch_ag_focus(self.user, 100, 20, stop, seconds)
        return clock.monotonic.return_value

    def test_only_new_host_once_even_after_manual_return(self):
        # 同名但无关的 30 先显示，20 是启动器，接手的 21 先最小化再自行抢前台。
        self.owners[200] = 21
        self.parents.return_value = {20: 1, 21: 20, 30: 1}
        self.user.IsIconic.side_effect = lambda hwnd: hwnd == 200
        def activate():
            self.user.IsIconic.side_effect = None
            self.user.GetForegroundWindow.return_value = 200
        self.user.SetForegroundWindow.side_effect = lambda hwnd: activate()
        self.watch(on_wait=activate)
        self.user.ShowWindowAsync.assert_called_once_with(200, 7)
        self.user.SetForegroundWindow.assert_called_once_with(100)
        self.assertEqual(self.parents.call_count, 2)

    def test_visible_background_window_does_not_steal_a_new_focus(self):
        self.user.GetForegroundWindow.return_value = 300
        self.watch()
        self.user.ShowWindowAsync.assert_called_once_with(200, 7)
        self.user.SetForegroundWindow.assert_not_called()

    def test_foreground_without_visibility_and_closed_previous(self):
        self.user.IsWindowVisible.return_value = False
        self.user.GetForegroundWindow.return_value = 200
        self.user.IsWindow.return_value = False
        self.watch()
        self.user.ShowWindowAsync.assert_called_once_with(200, 7)
        self.user.SetForegroundWindow.assert_not_called()

    def test_hidden_window_stops_at_start_budget_or_thirty_seconds(self):
        self.user.IsWindowVisible.return_value = False
        for seconds in (2, 120):
            self.assertAlmostEqual(self.watch(seconds), min(30, seconds))
        self.parents.assert_called()
        self.user.ShowWindowAsync.assert_not_called()
        self.user.SetForegroundWindow.assert_not_called()
