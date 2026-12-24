"""按需启动。真实适配器只走到模拟的应用、RPC、agentapi 和回答边界。"""
from concurrent.futures import ThreadPoolExecutor
import ctypes
import io
import json
import os
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import Mock, patch

from test_seen import CouncilEnv
import council as C
import mcp_server as MCP

panel_info = C.ag_panel_info
real_rpc, real_cli = C.ag_rpc, C.ag_cli
HUB = {'pid': 101, 'httpPort': 1, 'csrfToken': 'fixture-token'}
MODELS = {'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (High)'}]}


class StartupEnv(CouncilEnv):
    def setUp(self):
        self.setUpEnv()
        self.enterContext(patch.dict(os.environ, USERPROFILE=str(self.root), CODEX_HOME=str(self.root / 'codex')))
        self.app = self.root / 'Antigravity.exe'
        self.component = self.root / 'resources/bin/language_server.exe'
        self.component.parent.mkdir(parents=True)
        self.component.touch()
        self.app.touch()
        self.config = self.root / 'config.json'
        self.configure()
        self.hub = Mock(side_effect=C.CouncilError(C.AG_NOT_RUNNING))
        self.rpc = Mock(return_value=MODELS)
        self.cli = Mock(return_value=(0, {'response': {'newConversation': {'conversationId': 'new'}}}, HUB))
        self.process = Mock(return_value=False)
        self.popen = self.enterContext(patch.object(C.subprocess, 'Popen'))
        self.popen.return_value.poll.return_value = None
        self.enterContext(patch.object(os, 'startfile', side_effect=AssertionError, create=True))
        if C.IS_WIN:
            self.enterContext(patch.object(ctypes.windll.shell32, 'ShellExecuteW', side_effect=AssertionError))
        self.enterContext(patch.multiple(C, HOME=str(self.root), CFG_PATH=str(self.config), DEPTH=0,
                          AG_DIR=str(self.root / 'ag'), WIN_DIR=str(self.work), HANDOFF_DIR=str(self.root / 'handoffs'),
                          PANEL_STATE=str(self.root / 'state.json'), ag_panel_info=panel_info,
                          quota_refresh_request=Mock(), ag_hub=self.hub, ag_rpc=self.rpc, ag_cli=self.cli,
                          ag_rows=Mock(return_value=[]), ag_wait=Mock(return_value=('answer', {}, [])),
                          ag_project_id=Mock(return_value='shared'), ag_has_council=Mock(return_value=False),
                          find_codex=Mock(side_effect=C.CouncilError('missing')), call_mock=Mock(return_value={'text': 'ok'}),
                          **{k: Mock(side_effect=AssertionError(k)) for k in (
                              'call_claude', 'call_codex', 'launch_codex', 'focus_antigravity', 'spawn_window',
                              'copy_file_to_clipboard', 'open_url', 'run_proc', 'tailscale_status')}))
        self.enterContext(patch.object(C, 'ag_app_running', self.process, create=True))
        self.hub.return_value = HUB

    def configure(self, lang='zh', **options):
        ag = dict({'exe': str(self.component)}, **options)
        C.save_json(self.config, {'_model_defaults': 'auto', 'panel': {'lang': lang}, 'antigravity': ag})

    def opened(self, *args, **kw):
        self.hub.side_effect = None
        return self.popen.return_value


class StartupTests(StartupEnv, unittest.TestCase):
    def test_cold_ask_waits_for_fresh_catalog_and_publishes_then_clears(self):
        d = C.create_ask_job('antigravity', 'first')
        self.popen.side_effect = self.opened
        attempts = iter(({}, MODELS))
        def probe(method, *a, **kw):
            self.assertEqual(method, 'GetCascadeModelConfigData')
            self.assertLessEqual(kw['timeout'], 5)
            self.cli.assert_not_called()
            data = json.loads(Path(C.PANEL_DATA).read_text(encoding='utf-8').split(' = ')[1].strip(';\n'))
            self.assertTrue(data['antigravity']['starting'])
            self.assertTrue(data['jobs'][0]['ag_starting'])
            self.assertEqual(data['jobs'][0]['progress'], '正在启动 Antigravity')
            self.assertNotIn(HUB['csrfToken'], json.dumps(data))
            return next(attempts)
        self.rpc.side_effect = probe
        with patch.object(C, 'model_capabilities', return_value=C.ag_catalog(False, probe=False)):
            C.run_job(d)
        self.popen.assert_called_once()
        self.assertEqual(self.popen.call_args.args[0], [str(self.app)])
        if C.IS_WIN:
            info = self.popen.call_args.kwargs['startupinfo']
            self.assertTrue(info.dwFlags & C.subprocess.STARTF_USESHOWWINDOW)
            self.assertEqual(info.wShowWindow, 7)
        self.cli.assert_called_once()
        self.assertFalse(panel_info().get('starting'))
        self.assertTrue(panel_info()['running'])
        self.assertFalse(C.read_job_status(d).get('ag_starting'))
        self.assertIn('answer', (Path(d) / 'answer.md').read_text(encoding='utf-8'))

    def test_warm_ask_never_spawns_or_probes_catalog(self):
        self.opened()
        C.call_antigravity('q', 'pro')
        self.popen.assert_not_called()
        self.rpc.assert_not_called()
        self.process.assert_not_called()

    def test_existing_app_or_stuck_hub_waits_without_launch(self):
        for stuck in (False, True):
            self.process.return_value = not stuck
            error = C.AgStuck('busy') if stuck else C.CouncilError(C.AG_NOT_RUNNING)
            self.hub.side_effect = [error, error, HUB]
            C.call_antigravity('q', 'pro')
        self.popen.assert_not_called()
        self.assertEqual(self.cli.call_count, 2)
        self.assertEqual(self.rpc.call_count, 2)

    def test_two_tasks_share_start_even_when_port_opens_before_models(self):
        probing, joined = threading.Event(), threading.Event()
        self.popen.side_effect = self.opened
        def models(*a, **kw):
            probing.set()
            self.assertTrue(joined.wait(4))
            self.assertLess(self.cli.call_count, self.rpc.call_count)
            return MODELS
        self.rpc.side_effect = models
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(C.call_antigravity, 'first', 'pro')
            self.assertTrue(probing.wait(3))
            second = pool.submit(C.call_antigravity, 'second', 'pro', on_starting=lambda active: joined.set())
            self.assertEqual([t.result(6)['text'] for t in (first, second)], ['answer', 'answer'])
        self.popen.assert_called_once()
        self.assertEqual((self.rpc.call_count, self.cli.call_count), (2, 2))

    def test_waiters_share_one_failed_launch(self):
        launching, joined = threading.Event(), threading.Event()
        def denied(*a, **kw):
            launching.set()
            self.assertTrue(joined.wait(4))
            raise PermissionError()
        self.popen.side_effect = denied
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(C.call_antigravity, 'one', 'pro')
            self.assertTrue(launching.wait(3))
            second = pool.submit(C.call_antigravity, 'two', 'pro', on_starting=lambda active: joined.set())
            for task in (first, second):
                with self.assertRaisesRegex(C.CouncilError, '无法启动'):
                    task.result(6)
        self.popen.assert_called_once()
        self.cli.assert_not_called()

    def test_timeout_is_bounded_localized_and_never_sends(self):
        for lang, expected in [('zh', '超时'), ('en', 'timed out'), ('ko', '초과')]:
            self.configure(lang, startup_timeout_seconds=1)
            started = time.monotonic()
            with self.assertRaisesRegex(C.CouncilError, expected):
                C.call_antigravity('q', 'pro')
            self.assertLess(time.monotonic() - started, 2.5)
            self.assertIn(expected, panel_info()['start_error'])
            self.assertFalse(panel_info().get('starting'))
        self.cli.assert_not_called()
        self.assertEqual(self.popen.call_count, 3)

    def test_early_process_failure_reports_exit_code_without_sending(self):
        self.configure(startup_timeout_seconds=2)
        self.popen.return_value.poll.return_value = 17
        with self.assertRaisesRegex(C.CouncilError, '17'):
            C.call_antigravity('q', 'pro')
        self.assertIn('17', panel_info()['start_error'])
        self.cli.assert_not_called()
        self.popen.assert_called_once()

    def test_offline_quota_refresh_retains_start_and_expiry(self):
        until = time.time() + 10
        C.save_json(C.PANEL_STATE, {'ag_start': {'until': until}})
        self.assertTrue(panel_info(True)['starting'])
        self.assertEqual(panel_info()['start_until'], until)
        with patch.object(C.time, 'time', return_value=until + 1):
            self.assertFalse(panel_info().get('starting'))
        self.popen.assert_not_called()

    def test_missing_executable_and_launch_denied_are_immediate(self):
        self.app.unlink()
        for lang, why in [('en', 'not found'), ('zh', '找不到'), ('ko', '찾을 수 없')]:
            self.configure(lang)
            with self.assertRaisesRegex(C.CouncilError, why):
                C.call_antigravity('q', 'pro')
            self.assertIn(why, panel_info()['start_error'])
        self.popen.assert_not_called()
        self.app.touch()
        self.configure()
        self.popen.side_effect = PermissionError('private path')
        with self.assertRaisesRegex(C.CouncilError, '无法启动'):
            C.call_antigravity('q', 'pro')
        self.popen.assert_called_once()
        self.assertNotIn('private path', panel_info()['start_error'])
        self.component.unlink()
        with self.assertRaisesRegex(C.CouncilError, 'language_server.exe'):
            C.call_antigravity('q', 'pro')
        self.popen.assert_called_once()

    def test_config_accepts_desktop_path_and_install_directory(self):
        self.configure(exe=str(self.app))
        self.assertEqual(Path(C.ag_exe()), self.component)
        self.assertEqual(Path(C.ag_app_exe()), self.app)
        self.configure(exe='')
        self.assertEqual(C.DEFAULTS['antigravity']['startup_timeout_seconds'], 90)
        install = self.root / 'Programs/Antigravity'
        component = install / 'resources/bin/language_server.exe'
        component.parent.mkdir(parents=True)
        component.touch()
        (install / 'Antigravity.exe').touch()
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root)):
            self.assertEqual(Path(C.ag_exe()), component)
            self.assertEqual(Path(C.ag_app_exe()), install / 'Antigravity.exe')

    @unittest.skipUnless(os.name == 'nt', 'Windows')
    def test_registry_and_start_menu_discovery(self):
        self.configure(exe='')
        with patch.dict(os.environ, LOCALAPPDATA=str(self.work), ProgramFiles=str(self.work),
                        APPDATA=str(self.work), ProgramData=str(self.work)), \
                patch.object(C, 'windows_app_paths', return_value=[str(self.app)]):
            self.assertEqual(Path(C.ag_exe()), self.component)
        menu = self.work / 'Programs'
        menu.mkdir()
        link = menu / 'Antigravity.lnk'
        link.touch()
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root), ProgramFiles=str(self.work)), \
                patch.object(C, 'windows_app_paths', return_value=[]), \
                patch.object(C, 'shortcut_dirs', return_value=['', str(menu)]), \
                patch.object(C, '_shortcut_target', return_value=(str(self.app), ''), create=True) as read:
            self.assertEqual(Path(C.ag_exe()), self.component)
            self.assertEqual(Path(read.call_args.args[0]), link)
        self.popen.assert_not_called()

    def test_settings_boolean_and_disabled_legacy_behavior(self):
        self.assertIs(C.model_options()['current']['antigravity']['auto_start'], True)
        with self.assertRaises(C.CouncilError):
            C.save_settings({'antigravity': {'auto_start': 1}})
        self.assertIs(C.save_settings({'antigravity': {'auto_start': False}})['antigravity']['auto_start'], False)
        self.assertEqual(C.load_cfg()['antigravity']['exe'], str(self.component))
        with self.assertRaisesRegex(C.CouncilError, '没有打开'):
            C.call_antigravity('q', 'pro')
        self.assertEqual(next(t for t in C.handoff_targets_info()['targets'] if t['id'] == 'antigravity')['why'], 'closed')
        self.popen.assert_not_called()

    def test_background_probes_and_handoff_availability_never_start(self):
        self.rpc.side_effect = C.CouncilError('offline')
        C.ag_catalog(True)
        C.ag_status()
        panel_info(True)
        C.write_panel()
        C.model_options()
        info = next(t for t in C.handoff_targets_info()['targets'] if t['id'] == 'antigravity')
        self.assertTrue(info['ok'] and info['needs_start'])
        self.assertEqual(info['startup_timeout_seconds'], 90)
        self.popen.assert_not_called()
        self.process.assert_not_called()

    def test_cold_handoff_sends_once_without_second_focus_launch(self):
        self.popen.side_effect = self.opened
        r = C.handoff_to('antigravity', 'brief', project_dir=str(self.work))
        self.assertEqual((r['how'], r['conv']), ('sent', 'new'))
        self.assertEqual(self.cli.call_args.kwargs['extra_env'], {'ANTIGRAVITY_PROJECT_ID': 'shared'})
        self.popen.assert_called_once()
        self.cli.assert_called_once()

    def test_cold_follow_up_reads_metadata_only_after_ready(self):
        self.popen.side_effect = self.opened
        self.cli.side_effect = [(0, {}, HUB), (0, {'response': {'sendMessage': True}}, HUB)]
        C.call_antigravity('next', 'pro', 'old')
        self.assertEqual([c.args[0][0] for c in self.cli.call_args_list], ['get-conversation-metadata', 'send-message'])
        self.popen.assert_called_once()

    def test_debater_and_alternate_moderator_start_only_at_their_turn(self):
        for seat in ('debater', 'alternate'):
            self.hub.side_effect = C.CouncilError(C.AG_NOT_RUNNING)
            self.popen.side_effect = self.opened
            d = C.create_debate_job('question', a='mock' if seat == 'alternate' else 'antigravity',
                                    b='mock', moderator='claude' if seat == 'alternate' else 'none', rounds=0, verify=False)
            self.popen.assert_not_called()
            with patch.object(C, 'call_claude', side_effect=C.CouncilError('offline')), \
                    patch.object(C, 'call_codex', side_effect=C.CouncilError('offline')):
                C.run_job(d)
            if seat == 'alternate':
                self.assertEqual(C.read_job_status(d)['moderator_used']['engine'], 'antigravity')
            self.popen.assert_called_once()
            self.popen.reset_mock()

    def test_moderator_timeout_falls_back(self):
        self.configure(startup_timeout_seconds=1)
        d = C.create_debate_job('question', a='mock', b='mock', moderator='antigravity', rounds=0, verify=False)
        with patch.object(C, 'call_claude', return_value={'text': 'alternate'}):
            C.run_job(d)
        self.assertEqual(C.read_job_status(d)['moderator_used']['engine'], 'claude')
        self.assertIn('超时', (Path(d) / 'transcript.md').read_text(encoding='utf-8'))
        self.popen.assert_called_once()
        self.cli.assert_not_called()

    def test_interrupted_start_is_cleared_on_resume(self):
        d = str(self.records / self.record('interrupted', state='running'))
        C.set_status(d, ag_starting=True, publish=False)
        C.set_status(d, new_attempt=True, state='running', progress='ready', publish=False)
        summary = C.merge_job_status({'ag_starting': True}, C.read_job_status(d))
        self.assertFalse(summary.get('ag_starting'))
        self.assertEqual(summary['progress'], 'ready')

    def test_invalid_or_interrupted_model_list_is_not_ready(self):
        from http.client import IncompleteRead
        self.popen.side_effect = self.opened
        self.rpc.side_effect = [IncompleteRead(b''), {'clientModelConfigs': [{}]}, MODELS]
        C.save_json(C.PANEL_STATE, {'ag_models_retry_ts': time.time() + 120})
        C.call_antigravity('q', 'pro')
        self.assertEqual(self.rpc.call_count, 3)
        self.assertEqual(len(C.ag_catalog(False)), 1)
        self.assertNotIn('ag_models_retry_ts', C.rjson(C.PANEL_STATE))
        self.cli.assert_called_once()

    def test_failed_handoff_keeps_a_retryable_draft(self):
        self.popen.side_effect = PermissionError()
        payload = dict(request_id='ag-start', brief='brief', target='antigravity')
        code, result = C._panel_submit('/api/handoff', payload, lambda k: False)
        self.assertEqual(code, 400)
        self.assertIn('无法启动', result['error'])
        self.assertIn('草稿', result['error'])
        self.assertEqual(len(list(Path(C.HANDOFF_DIR).glob('*.md'))), 1)
        self.cli.assert_not_called()

    def test_unsent_handoff_is_retryable_after_hub_loss_or_cli_denial(self):
        self.opened()
        for reason in ('offline', 'cli'):
            def lost(*args, **kwargs):
                if reason == 'offline':
                    self.hub.side_effect = C.CouncilError(C.AG_NOT_RUNNING)
            with self.subTest(reason=reason), patch.object(C, 'ag_cli', real_cli), \
                    patch.object(C, 'ag_project_id', side_effect=lost), patch.object(C, 'child_env', return_value={}), \
                    patch.object(C, 'run_proc', side_effect=C._ProcessNotCreated()) as run:
                self.opened()
                payload = dict(request_id='unsent-' + reason, brief='brief', target='antigravity')
                code, result = C._panel_submit('/api/handoff', payload, lambda k: False)
                self.assertEqual(code, 400)
                self.assertEqual(result['start_error_code'], reason)
                self.assertIn('brief', Path(result['draft_path']).read_text(encoding='utf-8'))
                self.assertEqual(run.call_count, int(reason == 'cli'))
                self.assertEqual(C._panel_submit('/api/handoff', payload, lambda k: False), (code, result))
        self.opened()
        self.cli.side_effect = C.CouncilError('unknown delivery')
        code, result = C._panel_submit('/api/handoff', dict(payload, request_id='unknown'), lambda k: False)
        self.assertEqual((code, result['code']), (503, 'unconfirmed'))

    def test_mcp_cancel_during_start_or_before_send_keeps_draft(self):
        for phase in ('probe', 'project'):
            with self.subTest(phase=phase), patch.object(MCP, 'send') as send:
                event = threading.Event()
                self.hub.side_effect = C.CouncilError(C.AG_NOT_RUNNING)
                self.popen.side_effect = self.opened
                def cancel(*args, **kw):
                    event.set()
                    return MODELS
                self.rpc.side_effect = cancel if phase == 'probe' else None
                C.ag_project_id.side_effect = cancel if phase == 'project' else None
                MCP.handle_call(7, {'name': 'council_handoff', 'arguments': {
                    'brief': 'draft-' + phase, 'target': 'antigravity'}}, event)
                self.assertTrue(event.is_set())
                self.cli.assert_not_called()
                send.assert_not_called()
                self.assertFalse(panel_info().get('starting') or panel_info().get('start_error'))
                self.assertTrue(any('draft-' + phase in p.read_text(encoding='utf-8')
                                    for p in Path(C.HANDOFF_DIR).glob('*.md')))

    def test_cancel_during_final_hub_check_stops_before_cli_process(self):
        event = threading.Event()
        def hub(deadline=None):
            if deadline is None:
                event.set()
            return HUB
        self.hub.side_effect = hub
        with patch.object(C, 'ag_cli', real_cli), patch.object(C, 'child_env', return_value={}), \
                patch.object(C, 'run_proc', side_effect=C._ProcessNotCreated()) as run, patch.object(MCP, 'send'):
            MCP.handle_call(8, {'name': 'council_handoff', 'arguments': {
                'brief': 'draft', 'target': 'antigravity'}}, event)
            self.assertTrue(event.is_set())
            run.assert_not_called()

    def test_cancel_while_waiting_for_start_lock_never_launches(self):
        event = threading.Event()
        with C.file_lock(C.PANEL_STATE + '.ag.lock'), patch.object(C, 'write_panel', side_effect=event.set):
            self.configure(startup_timeout_seconds=1)
            with self.assertRaisesRegex(C.CouncilError, 'cancelled'):
                C.ensure_ag_ready(C.load_cfg(), cancelled=event)
        self.popen.assert_not_called()

    def test_cold_handoff_wakes_widget_before_launch_even_on_failure(self):
        order = []
        def denied(*args, **kwargs):
            order.append('launch')
            raise PermissionError()
        self.popen.side_effect = denied
        with patch.object(C, 'ensure_taskbar', side_effect=lambda: order.append('wake') or True), \
                patch.object(C, '_refresh_taskbar', create=True, side_effect=lambda: order.append('notify')):
            with self.assertRaises(C.AgStartupError):
                C.handoff_to('antigravity', 'brief')
        self.assertEqual(order, ['wake', 'notify', 'launch', 'notify'])

    def test_widget_refresh_only_posts_to_saved_process(self):
        with patch.object(C, '_aux_object', return_value={'pid': 5, 'hwnd': 99}), \
                patch.object(ctypes.windll.user32, 'GetWindowThreadProcessId') as owner, \
                patch.object(ctypes.windll.user32, 'PostMessageW') as post:
            for pid in (7, 5):
                owner.side_effect = lambda hwnd, out: setattr(out._obj, 'value', pid)
                C._refresh_taskbar()
            post.assert_called_once()
            self.assertEqual(post.call_args.args[1], 0x8004)

    def test_refresh_clears_only_the_observed_failure_and_preserves_waiter_result(self):
        self.popen.side_effect = PermissionError()
        with self.assertRaises(C.AgStartupError):
            C.ensure_ag_ready(C.load_cfg())
        self.opened()
        self.assertNotIn('start_error', panel_info(True))
        self.assertNotIn('start_error', panel_info())
        self.assertEqual(C.rjson(C.PANEL_STATE)['ag_start_failure']['start_error_code'], 'denied')
        def newer(*args, **kw):
            C._ag_start_state(until=time.time() + 30)
            return MODELS
        self.rpc.side_effect = newer
        self.assertTrue(panel_info(True)['starting'])

    def test_zero_exit_is_rechecked_and_replacement_host_can_take_over(self):
        self.configure(startup_timeout_seconds=3)
        self.popen.return_value.poll.return_value = 0
        with self.assertRaisesRegex(C.AgStartupError, '退出码 0'):
            C.ensure_ag_ready(C.load_cfg())
        self.assertEqual(panel_info()['start_error_value'], 0)
        self.hub.side_effect = [C.CouncilError('closed'), C.CouncilError('starting'), HUB]
        ready, started = C.ensure_ag_ready(C.load_cfg())
        self.assertEqual(({k: ready[k] for k in HUB}, started), (HUB, True))
        self.assertEqual(ready['_ag_models'], C.ag_capabilities(['Gemini 4 Hydrogen (High)']))
        self.cli.assert_not_called()

    def test_start_errors_are_localized_at_display_time(self):
        self.popen.side_effect = PermissionError('private path')
        with self.assertRaises(C.AgStartupError):
            C.ensure_ag_ready(C.load_cfg())
        for lang, label, cli in [('en', 'Could not start', 'command-line'), ('ko', '시작할 수 없', '명령줄'),
                                 ('zh', '无法启动', '命令行')]:
            self.configure(lang)
            self.assertEqual(panel_info()['start_error_code'], 'denied')
            self.assertIn(label, panel_info()['start_error'])
            with patch.object(C, 'ag_hub', return_value=HUB), patch.object(C, 'child_env', return_value={}), \
                    patch.object(C, 'run_proc', side_effect=C._ProcessNotCreated()):
                with self.assertRaisesRegex(C.AgNotStarted, cli):
                    real_cli(['new-conversation'])

    def test_long_start_outlives_normal_stale_threshold_only_until_deadline(self):
        self.configure(startup_timeout_seconds=3600)
        d = str(self.records / self.record('slow', state='running'))
        run = C.JobRun(d, C.rjson(Path(d) / 'job.json'))
        start = int(time.time())
        with patch.object(C.time, 'time', return_value=start), patch.object(C, 'write_panel'):
            run.ag_starting(start + 3600)
        for age in (2401, 3599, 3601):
            with patch.object(C.time, 'time', return_value=start + age):
                st = C.job_status_readonly(d)
                self.assertEqual(st.get('stale_reason'), 'timeout' if age > 3600 else None)
                if age < 3600:
                    self.assertEqual(C._pending_tickets(['slow'], run.cfg, {}), ['slow'])
        run.ag_starting(False)
        with patch.object(C.time, 'time', return_value=start + 2402):
            self.assertEqual(C.job_status_readonly(d).get('stale_reason'), 'timeout')

    def test_shortcut_without_pywin32_expands_env_and_skips_incomplete_install(self):
        self.configure(exe='')
        orphan = self.root / 'Programs/Antigravity/resources/bin/language_server.exe'
        orphan.parent.mkdir(parents=True)
        orphan.touch()
        link = self.work / 'Antigravity.lnk'
        link.touch()
        output = json.dumps([r'%AG_TEST%\Antigravity.exe', '']).encode()
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root), ProgramFiles=str(self.work), AG_TEST=str(self.root)), \
                patch.object(C, 'windows_app_paths', return_value=[]), \
                patch.object(C, 'shortcut_dirs', return_value=['', str(self.work)]), \
                patch.dict('sys.modules', pythoncom=None), \
                patch.object(C.subprocess, 'run', return_value=Mock(stdout=output)) as ps:
            self.assertEqual(Path(C.ag_exe()), self.component)
            kw = ps.call_args.kwargs
            self.assertEqual(Path(kw['env']['COUNCIL_LINK']), link)
            self.assertTrue(0 < kw['timeout'] <= 10 and kw['creationflags'] & C.NO_WINDOW)
            self.app.unlink()
            with self.assertRaises(C.CouncilError):
                C.ag_exe()
        self.popen.assert_not_called()

    def test_dripping_start_probe_releases_lock_at_deadline_and_allows_retry(self):
        self.configure(startup_timeout_seconds=2)
        self.popen.side_effect = self.opened
        clock = [10.]
        def chunk(*args):
            clock[0] += .5
            return b' ' if clock[0] < 18 else b''
        with patch.object(C.time, 'monotonic', side_effect=lambda: clock[0]), \
                patch('http.client.HTTPConnection') as connection, patch.object(C, 'ag_rpc', real_rpc), \
                patch.object(C, 'write_panel'):
            response = connection.return_value.getresponse.return_value
            response.status = response.code = 200
            response.__enter__.return_value = response
            response.read1.side_effect = chunk
            response.read.side_effect = lambda *a: b''.join(iter(chunk, b''))
            with self.assertRaises(C.AgStartupError):
                C.ensure_ag_ready(C.load_cfg())
            self.assertEqual(clock[0], 12.)
            connection.return_value.close.assert_called()
        with C.file_lock(C.PANEL_STATE + '.ag.lock', wait=False):
            pass
        ready, started = C.ensure_ag_ready(C.load_cfg())
        self.assertEqual(({k: ready[k] for k in HUB}, started), (HUB, True))
        self.assertEqual(ready['_ag_models'], C.ag_capabilities(['Gemini 4 Hydrogen (High)']))
        self.rpc.assert_called_once()

    def test_cli_and_mcp_guidance(self):
        for lang, word in [('zh', '自动打开'), ('en', 'automatically'), ('ko', '자동')]:
            self.configure(lang)
            for args in ([], ['ask'], ['debate']):
                with patch('sys.stdout', new_callable=io.StringIO) as output, self.assertRaises(SystemExit):
                    C.main([*args, '--help'])
                self.assertIn(word, output.getvalue())
            self.assertIn(word, MCP.INSTRUCTIONS)
