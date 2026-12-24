"""按需启动的接管、取消、探测预算及过时刷新均在模拟宿主上验证。"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import threading
import time
import unittest
from unittest.mock import Mock, patch

from test_v4105_backend import HUB, MODELS, StartupEnv, real_cli, real_rpc
import council as C


MEDIUM = {'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (Medium)'}]}
HIGH_ROWS = C.ag_capabilities(['Gemini 4 Hydrogen (High)'])
MEDIUM_ROWS = C.ag_capabilities(['Gemini 4 Hydrogen (Medium)'])
project_id = C.ag_project_id


class StartupRecoveryTests(StartupEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.configure(startup_timeout_seconds=3)
        self.enterContext(patch.multiple(C, PANEL_ON=False, _AG_CATALOG={}, _AG_CATALOG_FAILED={},
                                         _AG_PROJECT={}, _refresh_taskbar=Mock()))
        self.popen.side_effect = self.opened

    def old_models(self):
        C.save_json(C.PANEL_STATE, dict(ag_models=MEDIUM_ROWS, ag_models_ts=time.time()))

    def test_waiter_probes_models_after_cancel_failure_or_success(self):
        for outcome in ('cancel', 'failure', 'success'):
            with self.subTest(outcome=outcome), ThreadPoolExecutor(2) as pool:
                self.old_models()
                self.hub.side_effect = C.CouncilError('offline')
                self.rpc.reset_mock()
                self.popen.reset_mock()
                self.cli.reset_mock()
                probing, joined, cancel = threading.Event(), threading.Event(), threading.Event()
                def models(*args, **kw):
                    if not probing.is_set():
                        probing.set()
                        self.assertTrue(joined.wait(3))
                        if outcome == 'cancel':
                            cancel.set()
                        if outcome == 'failure':
                            raise PermissionError()
                        return MEDIUM
                    return MODELS
                self.rpc.side_effect = models
                if outcome == 'failure':
                    def failed_launch(*args, **kw):
                        self.opened()
                        probing.set()
                        self.assertTrue(joined.wait(3))
                        raise PermissionError()
                    self.popen.side_effect = failed_launch
                else:
                    self.popen.side_effect = self.opened
                first = pool.submit(C.ensure_ag_ready, C.load_cfg(), cancelled=cancel)
                self.assertTrue(probing.wait(3))
                second = pool.submit(C.call_antigravity, 'q', 'auto', on_starting=lambda active: joined.set())
                if outcome == 'success':
                    first.result(4)
                else:
                    with self.assertRaises(C.CouncilError):
                        first.result(4)
                self.assertEqual(second.result(4)['text'], 'answer')
                self.assertEqual(self.rpc.call_count, 1 if outcome == 'failure' else 2)
                self.popen.assert_called_once()
                self.assertEqual(self.cli.call_args.args[0][1], '--model=gemini-4-hydrogen-high')

    def test_replaced_hub_cannot_receive_arguments_selected_for_original_host(self):
        self.opened()
        self.hub.return_value = dict(HUB, pid=HUB['pid'] + 1)
        with patch.object(C, 'ag_cli', real_cli), patch.object(C, 'child_env', return_value={}), \
                patch.object(C, 'run_proc', return_value=(1, 'error', '')) as run:
            for conv_id in (None, 'existing'):
                with self.subTest(conv_id=conv_id), self.assertRaises(C.AgNotStarted):
                    C.call_antigravity('question', 'gemini-4-hydrogen', conv_id, ready_hub=HUB)
            self.assertEqual(run.call_count, 0)

    def test_warm_round_rechecks_catalog_even_on_the_same_pid(self):
        self.old_models()
        self.opened()
        self.rpc.side_effect = [MEDIUM, MODELS]
        def reply(args, *a, **kw):
            if args[0] == 'send-message':
                return 0, {'response': {'sendMessage': True}}, HUB
            return self.cli.return_value
        self.cli.side_effect = reply
        d = C.create_debate_job('question', a='antigravity', b='mock', moderator='none', rounds=1, verify=False)
        C.run_job(d)
        self.assertEqual([c.args[0][1] for c in self.cli.call_args_list],
                         ['--model=gemini-4-hydrogen-medium', '--model=gemini-4-hydrogen-high'])
        self.popen.assert_not_called()

    def test_refresh_recovers_models_after_failure_before_next_question(self):
        self.old_models()
        C._ag_start_state(error=C.AgStartupError(code='missing'))
        self.opened()
        C.ag_panel_info(True)
        self.assertEqual(C.ag_catalog(False, probe=False), HIGH_ROWS)
        d = C.create_ask_job('antigravity', 'question')
        C.run_job(d)
        self.assertEqual(self.cli.call_args.args[0][1], '--model=gemini-4-hydrogen-high')

    def test_late_catalog_result_cannot_replace_newer_success_or_backoff(self):
        def late(*args, **kwargs):
            C._ag_start_state(models=HIGH_ROWS)
            return MEDIUM
        self.rpc.side_effect = late
        for persist in (True, False):
            with self.subTest(persist=persist):
                C.save_json(C.PANEL_STATE, {})
                C._AG_CATALOG.clear()
                self.assertEqual(C.ag_catalog(persist), HIGH_ROWS)
                self.assertEqual(C.rjson(C.PANEL_STATE)['ag_models'], HIGH_ROWS)
                self.assertEqual(C.ag_catalog(False, probe=False), HIGH_ROWS)
        C.save_json(C.PANEL_STATE, {})
        C._AG_CATALOG.clear()
        def late_failure(*args, **kwargs):
            C._ag_start_state(models=HIGH_ROWS)
            raise C.CouncilError('old')
        self.rpc.side_effect = late_failure
        self.assertEqual(C.ag_catalog(True), HIGH_ROWS)
        self.assertNotIn('ag_models_retry_ts', C.rjson(C.PANEL_STATE))
        self.assertNotIn(C.PANEL_STATE, C._AG_CATALOG_FAILED)

    def test_late_quota_poll_never_restores_offline_or_old_catalog_after_start(self):
        for offline in (True, False):
            with self.subTest(offline=offline):
                def poll():
                    C._ag_start_state(models=HIGH_ROWS)
                    if offline:
                        raise C.CouncilError('outdated')
                    return HUB
                self.hub.side_effect = poll
                self.rpc.return_value = MEDIUM
                self.assertTrue(C.ag_panel_info(True)['running'])
                state = C.rjson(C.PANEL_STATE)
                self.assertTrue(state['antigravity']['running'])
                self.assertEqual(state['ag_next_ts'], 0)
                self.assertEqual(state['ag_models'], HIGH_ROWS)

    def test_cancel_while_reading_projects_prevents_create_and_send(self):
        self.opened()
        for phase in ('ListProjects', 'ReadProjects'):
            cancel = threading.Event()
            calls = []
            def rpc(method, *a, **kw):
                calls.append(method)
                if method == phase:
                    cancel.set()
                return dict(MODELS, projectIds=['other'])
            self.rpc.side_effect = rpc
            with self.subTest(phase=phase), patch.object(C, 'ag_project_id', project_id):
                with self.assertRaises(C._AgCancelled):
                    C.launch_antigravity('draft.md', str(self.work), 'topic', cancelled=cancel)
                self.assertEqual(calls[-1], phase)
                self.assertNotIn('CreateProject', calls)
                self.cli.assert_not_called()

    def test_missing_component_wakes_enabled_widget_and_publishes_failure(self):
        self.component.unlink()
        for enabled in (True, False):
            with self.subTest(enabled=enabled), patch.object(C, 'ensure_taskbar', return_value=enabled) as wake:
                C._refresh_taskbar.reset_mock()
                with self.assertRaises(C.AgStartupError):
                    C.handoff_to('antigravity', 'test')
                wake.assert_called_once()
                self.assertEqual(C._refresh_taskbar.called, enabled)
                self.assertEqual(C.ag_panel_info()['start_error_code'], 'missing')
                self.popen.assert_not_called()

    def test_existing_app_exit_ends_wait_but_unknown_enumeration_does_not(self):
        for missing in (False, None):
            with self.subTest(missing=missing):
                self.process.side_effect = [True, missing, missing]
                self.hub.side_effect = [C.CouncilError('offline')] * 3 + [HUB]
                with patch.object(C.time, 'sleep'):
                    if missing is False:
                        with self.assertRaises(C.AgStartupError) as failure:
                            C.ensure_ag_ready(C.load_cfg())
                        self.assertEqual(failure.exception.details['start_error_code'], 'offline')
                    else:
                        self.assertEqual(C.ensure_ag_ready(C.load_cfg())[0]['_ag_models'], HIGH_ROWS)
                self.popen.assert_not_called()

    def test_job_creation_and_reask_preview_only_consult_cached_models(self):
        d = C.create_ask_job('antigravity', 'question', effort='high')
        C.create_debate_job('question', a='antigravity', b='mock', moderator='antigravity', rounds=0)
        C.ask_preview(Path(d).name)
        self.rpc.assert_not_called()
        self.hub.assert_not_called()
        self.popen.assert_not_called()

    def test_shortcuts_share_budget_and_resolved_path(self):
        self.configure(exe='', startup_timeout_seconds=2)
        link = self.work / 'Antigravity.lnk'
        link.touch()
        clock = [100.]
        def resolve(*args, **kwargs):
            clock[0] += .5
            return Mock(stdout=json.dumps([str(self.app), '']).encode())
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root), ProgramFiles=str(self.root),
                        **{'ProgramFiles(x86)': str(self.root)}), patch.dict('sys.modules', pythoncom=None), \
                patch.object(C, 'windows_app_paths', return_value=[]), \
                patch.object(C, 'shortcut_dirs', return_value=['', str(self.work)]), \
                patch.object(C.time, 'monotonic', side_effect=lambda: clock[0]), \
                patch.object(C.subprocess, 'run', side_effect=resolve) as ps:
            def fake_cli(*args, **kw):
                return 0, json.dumps(self.cli.return_value[1]), ''
            with patch.object(C, 'ag_cli', real_cli), patch.object(C, 'child_env', return_value={}), \
                    patch.object(C, 'run_proc', side_effect=fake_cli):
                C.call_antigravity('question', 'auto')
            self.assertEqual(ps.call_count, 1)
            self.assertLessEqual(ps.call_args.kwargs['timeout'], 2)
            self.assertEqual(self.popen.call_args.args[0], [str(self.app)])

    def test_prelaunch_cancel_or_deadline_stops_even_after_environment_preparation(self):
        for reason in ('cancel', 'deadline'):
            clock, cancel = [100.], threading.Event()
            def last_step():
                if reason == 'cancel':
                    cancel.set()
                else:
                    clock[0] += 4
                return {}
            self.hub.side_effect = C.CouncilError('offline')
            self.popen.reset_mock()
            with self.subTest(reason=reason), patch.object(C.time, 'monotonic', side_effect=lambda: clock[0]), \
                    patch.object(C, 'handoff_env', side_effect=last_step):
                with self.assertRaises(C._AgCancelled if reason == 'cancel' else C.AgStartupError):
                    C.ensure_ag_ready(C.load_cfg(), cancelled=cancel)
                self.popen.assert_not_called()
                with C.file_lock(C.PANEL_STATE + '.ag.lock', wait=False):
                    pass

    def test_starting_status_uses_original_deadline_after_discovery(self):
        d = str(self.records / self.record('waiting', state='running'))
        job = C.JobRun(d, C.rjson(Path(d) / 'job.json'))
        start = time.time()
        at = [start]
        def observe(*args):
            at[0] += 1
            return False
        def check_deadline(*args, **kwargs):
            self.assertEqual(C.read_job_status(d)['ag_start_until'], start + 3)
            return self.opened()
        self.process.side_effect = observe
        self.popen.side_effect = check_deadline
        with patch.object(C.time, 'time', side_effect=lambda: at[0]):
            C.ensure_ag_ready(C.load_cfg(), job.ag_starting)

    def test_timer_interrupts_blocked_headers_and_partial_chunk_and_releases_lock(self):
        self.configure(startup_timeout_seconds=1)
        for headers in (True, False):
            with self.subTest(headers=headers), patch('http.client.HTTPConnection') as connection, \
                    patch.object(C, 'ag_rpc', real_rpc):
                self.hub.side_effect = C.CouncilError('closed')
                conn = connection.return_value
                interrupted = threading.Event()
                conn.sock.shutdown.side_effect = lambda *_: interrupted.set()
                def block(*args):
                    self.assertTrue(interrupted.wait(2.5))
                    raise TimeoutError()
                if headers:
                    conn.getresponse.side_effect = block
                else:
                    response = conn.getresponse.return_value.__enter__.return_value
                    response.status = 200
                    response.read1.side_effect = block
                start = time.monotonic()
                with self.assertRaises(C.AgStartupError):
                    C.ensure_ag_ready(C.load_cfg())
                self.assertLess(time.monotonic() - start, 2.3)
                self.assertTrue(interrupted.is_set())
                conn.close.assert_called_once()
                with C.file_lock(C.PANEL_STATE + '.ag.lock', wait=False):
                    pass

    def test_configured_standalone_cli_runs_hot_but_never_cold_starts(self):
        self.app.unlink()
        for auto in (True, False):
            with self.subTest(auto=auto):
                self.opened()
                self.configure(auto_start=auto)
                self.assertTrue(next(t for t in C.handoff_targets_info()['targets'] if t['id'] == 'antigravity')['ok'])
                self.assertEqual(C.ensure_ag_ready(C.load_cfg())[0]['_ag_models'], HIGH_ROWS)
                self.hub.side_effect = C.CouncilError('closed')
                if auto:
                    with self.assertRaises(C.AgStartupError):
                        C.ensure_ag_ready(C.load_cfg())
                self.popen.assert_not_called()
