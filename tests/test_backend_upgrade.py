import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from _integration import integration
from unittest.mock import Mock, patch

import council as C
from test_seen import CouncilEnv, stamp
from test_stats import dir_link


class UpgradeTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        setting = patch.multiple(C, HOME=str(self.root), CFG_PATH=str(self.root / 'config.json'),
                                 PANEL_STATE=str(self.root / 'state.json'), TASKBAR_STATE=str(self.root / 'widget.json'))
        setting.start()
        self.addCleanup(setting.stop)

    def test_hot_summaries_recheck_directory_and_leaf_reparse_points(self):
        self.write_seen(1)
        self.record('first')
        row = self.records / 'first'
        self.assertEqual(C.unread_count(), 1)
        outside = self.root / 'other'
        row.rename(outside)
        dir_link(outside, row)
        self.assertEqual(C.all_summaries(), [])
        self.assertFalse(C.live_snapshot()['jobs'])
        if os.name == 'nt':
            row.rmdir()
        else:
            row.unlink()
        outside.rename(row)
        for leaf in ('job.json', 'status.json'):
            with self.subTest(leaf=leaf):
                self.assertEqual(C.unread_count(), 1)
                path = row / leaf
                data = path.read_bytes()
                path.unlink()
                dir_link(self.root / 'workspace', path)
                self.assertEqual(C.unread_count(), 0)
                if os.name == 'nt':
                    path.rmdir()
                else:
                    path.unlink()
                path.write_bytes(data)
        alias = self.root / 'alias-root'
        dir_link(self.records, alias)
        with patch.object(C, 'REC_DIR', str(alias)):
            self.assertEqual(C.all_summaries(), [])
            self.assertFalse(C.write_view(str(alias / 'first')))

    def test_receipt_versions_and_panel_asker_are_shared_with_the_index(self):
        self.write_seen(1)
        when = C.now()
        self.record('one', when, source='面板', origin={'app': 'Codex', 'id': 'original'})
        summary = C.job_summary(str(self.records / 'one'), C.DEFAULTS)
        index = C.build_index()['records'][0]
        for row in (summary, index):
            self.assertEqual((row['asker'], row['origin']['id']), ('user', 'original'))
            self.assertTrue(C.receipt_matches(row, {'t': time.time()}))
            new = dict(row, result_version='attempt-2')
            self.assertFalse(C.receipt_matches(new, {'t': time.time()}))
            self.assertTrue(C.receipt_matches(new, {'version': 'attempt-2'}))
            self.assertTrue(C.is_unread(new, {'since': 1, 'ids': {'one': {'t': time.time()}}}))

    def test_legacy_short_key_preserves_sessions_keep_and_deep_link(self):
        name, key = 'old topic', 'old_topic'
        path = self.topics / (key + '.json')
        C.wjson(path, {'name': name, 'sessions': {'claude': {'id': 'old'}}})
        C.set_keep('topic', key, True)
        self.assertEqual(C.add_topic_note(key, 'more', 'Codex'), name)
        self.assertEqual(C.require_topic(path)['sessions']['claude']['id'], 'old')
        self.assertEqual(C.require_topic(path)['notes'][0]['text'], 'more')
        self.assertTrue(C.valid_panel_goto('#thread=' + key))
        self.assertIn(key, C.keep_state()['topics'])
        self.assertEqual([p.name for p in self.topics.glob('*.json')], [key + '.json'])

    def test_fileless_upgrade_preserves_preference_and_same_second_result(self):
        self.record('legacy', '2000-01-01 00:00:00')
        self.assertTrue(C.load_cfg()['panel']['auto_open'])
        now = int(time.time())
        self.record('already-finished', stamp(now))
        os.utime(self.records / 'already-finished' / 'status.json', (now + .1, now + .1))
        with patch.object(C.time, 'time', return_value=now + .9):
            self.assertTrue(C.ensure_seen())
            self.assertEqual(C.read_seen()['since'], now)
        self.assertEqual(C.rjson(C.CFG_PATH), {'panel': {'auto_open': True}})
        self.assertTrue(C.load_cfg()['project_context'])
        self.record('same-second', stamp(now))
        self.assertEqual(C.unread_count(), 1)

    def test_fresh_install_stays_manual_after_its_first_record(self):
        self.assertTrue(C.ensure_seen())
        self.record('current')
        self.assertFalse(C.load_cfg()['panel']['auto_open'])
        self.assertEqual(C.rjson(C.CFG_PATH)['_model_defaults'], 'auto')

    def test_unverifiable_ledger_does_not_prevent_creation(self):
        with patch.object(C, '_seen_write', return_value=True):
            self.assertFalse(C.ensure_seen())
        with patch.object(C, '_seen_write', return_value=False):
            self.assertTrue(Path(C.create_ask_job('mock', 'q')).is_dir())
        self.seen_file.write_bytes(b'broken')
        self.assertTrue(Path(C.create_debate_job('q', a='mock', b='mock', moderator='mock')).is_dir())
        self.assertEqual(next(self.root.glob('已读.json.坏-*')).read_bytes(), b'broken')
        self.assertEqual(len(list(self.records.iterdir())), 2)

    def test_actual_v25_pid_lock_is_read_only_for_both_live_and_dead_owners(self):
        path = str(self.topics / 'legacy.lock')
        Path(path).write_text(str(os.getpid()), encoding='ascii')
        with self.assertRaises(C.TopicBusy), C.ThreadLock(path):
            self.fail('concurrent owners')
        self.assertEqual(Path(path).read_text(), str(os.getpid()))
        with patch.object(C, 'pid_alive', return_value=False), C.ThreadLock(path):
            self.assertTrue(Path(path).is_file())

    def test_started_clients_use_process_identity_and_only_report_known_versions(self):
        entry = self.root / 'mcp_server.py'
        entry.touch()
        (self.root / 'council.py').touch()
        (self.root / '任务栏小窗.py').touch()
        birth = str(int((time.time() - 100) * 1e7) + 116444736000000000)
        rows = [dict(kind='mcp', pid=10, birth=birth, app='Claude'),
                dict(kind='mcp', pid=11, birth=birth, app='Codex'),
                dict(kind='widget', pid=12, birth=birth, app='')]
        C.wjson(C.PANEL_STATE, {'mcp_clients': {'10': dict(birth=birth, version='2.5.0', app='Claude Desktop', code='old', entry='old'),
                                               '11': dict(birth=birth, code=C.LOADED_CODE, entry=C.file_stamp(entry))}})
        with patch.object(C, '_client_processes', return_value=rows), patch.object(C, 'pid_birth', return_value=birth):
            stale = C.detect_stale_clients()
            self.assertEqual(C.stale_client_list({'stale_clients': stale}),
                             [{'kind': 'mcp', 'app': 'Claude Desktop', 'version': '2.5.0'}, {'kind': 'widget'}])
            with patch.object(C, 'panel_state', return_value={'stale_clients': stale}):
                self.assertTrue(C.write_panel())
                data = json.loads(Path(C.PANEL_DATA).read_text(encoding='utf-8').split(' = ', 1)[1].strip().rstrip(';'))
                self.assertEqual(len(data['stale_clients']), 2)
                self.assertNotIn('pid', data['stale_clients'][0])
        with patch.object(C, 'pid_birth', return_value='123'):
            self.assertEqual(C.stale_client_list({'stale_clients': stale}), [])

    def test_old_sessions_of_one_program_merge_into_one_row_with_a_count(self):
        rows = [dict(kind='mcp', pid=pid, birth='b', app='Claude Code', version='4.10.1') for pid in (1, 2, 3, 4)]
        rows += [dict(kind='mcp', pid=5, birth='b', app='Codex', version='4.10.1'), dict(kind='mcp', pid=6, birth='gone', app='Codex', version='4.10.1')]
        with patch.object(C, 'pid_birth', side_effect=lambda pid: 'b'):
            self.assertEqual(C.stale_client_list({'stale_clients': rows}),
                             [{'kind': 'mcp', 'app': 'Claude Code', 'version': '4.10.1', 'n': 4},
                              {'kind': 'mcp', 'app': 'Codex', 'version': '4.10.1'}])

    def test_cache_reuses_topic_turns_in_panel_and_index_and_invalidates_on_change(self):
        name = C.ensure_topic('example')
        _, md, _ = C.thread_paths(name)
        Path(md).write_text('## 2026-01-01 00:00:00\n', encoding='utf-8')
        C._topic_turn_count.cache_clear()
        with patch.object(C, 'topic_turns', wraps=C.topic_turns) as turns:
            self.assertTrue(C.write_panel())
            self.assertEqual(C.build_index()['topics'][0]['turns'], 1)
            turns.assert_called_once()
            with open(md, 'a', encoding='utf-8') as f:
                f.write('## 2026-01-02 00:00:00\n')
            self.assertEqual(C.build_index()['topics'][0]['turns'], 2)
            self.assertEqual(turns.call_count, 2)

    def test_shared_activity_boundaries(self):
        path = self.root / 'live.json'
        times = (-6, -5, 0, 60, 61)
        acts = {str(age): dict(e='claude', k='think', t=100-age, since=100-age, n=0) for age in times}
        C.wjson(path, dict(v=1, t=100, id='job', act=acts, seats={s: 'claude' for s in acts}, flow=[]))
        with patch.object(C.time, 'time', return_value=100):
            self.assertEqual(set(C.checked_live_snapshot(path, 'job', {}, False)['act']), {'-5', '0', '60'})

    def test_readonly_kind_handles_fallback_and_reused_pid_without_job_body(self):
        d = self.records / 'status-only'
        d.mkdir()
        st = dict(state='running', pid=1, pid_birth='old', updated=C.now(), attempt_id='second')
        C.wjson(d / 'status.json', st)
        C.wjson(d / 'terminal.json', dict(state='done', result_version='done2', result_at=40))
        (d / 'answer.md').touch()
        reader = C.rjson
        def read(path, *args):
            self.assertNotEqual(Path(path).name, 'job.json')
            return reader(path, *args)
        old = dict(state='queued', queue={'ahead': 3}, result_version='old', result_at=30)
        with patch.object(C, 'rjson', side_effect=read):
            done = C.merge_job_status(old, C.job_status_readonly(str(d), kind='ask'))
            self.assertEqual((done['state'], done['result_version'], done['result_at']), ('done', 'done2', 40))
            self.assertNotIn('queue', done)
            (d / 'terminal.json').unlink()
            with patch.object(C, 'pid_alive', return_value=True), patch.object(C, 'pid_birth', return_value='new'):
                exited = C.merge_job_status(old, C.job_status_readonly(str(d), kind='ask'))
                self.assertEqual((exited['stale_reason'], exited['result_version']), ('exited', 'interrupted:second'))
                self.assertNotIn('result_at', exited)
        self.assertEqual(old['result_version'], 'old')

    def test_file_mode_reports_paths_and_rate_limits_background_failures(self):
        self.record('one')
        self.write_seen(1)
        with patch.multiple(C, claude_logged_in=lambda: None, write_atomic=lambda *args: False):
            self.assertFalse(C.write_view(str(self.records / 'one')))
            self.assertFalse(C.write_view(str(self.records / 'one')))
            report = C.open_panel(False, serve=False)
        for path in (str(self.records / 'one' / 'view.js'), C.PANEL_DATA, C.PANEL_INDEX):
            self.assertIn(path, report)
        self.assertEqual((self.work / '面板发布.log').read_text(encoding='utf-8').count('view.js'), 1)
        self.assertEqual(C.rjson(self.records / 'one' / 'status.json')['state'], 'done')

    def test_file_mode_repairs_older_than_100_without_rewriting_current_details(self):
        for n in range(102):
            self.record(f'r{n:03}')
        old = self.records / 'r000' / 'view.js'
        old.write_text('window.old = {};', encoding='utf-8')
        with patch.multiple(C, claude_logged_in=lambda: None, write_index=lambda **kw: False):
            C.open_panel(False, serve=False)
            first = old.stat().st_mtime_ns
            self.assertIn('result_version', old.read_text(encoding='utf-8'))
            with patch.object(C, 'write_view', wraps=C.write_view) as publish:
                C.open_panel(False, serve=False)
                publish.assert_not_called()
            self.assertEqual(old.stat().st_mtime_ns, first)

    def test_topic_publication_failure_is_reported_with_its_path(self):
        name = C.ensure_topic('topic')
        jp, _, _ = C.thread_paths(name)
        target = Path(jp).with_suffix('.view.js')
        target.unlink(missing_ok=True)
        with patch.object(C, 'write_atomic', return_value=False), patch.object(C, 'claude_logged_in', return_value=None):
            self.assertFalse(C.write_thread_view(name))
            report = C.open_panel(False, serve=False)
        self.assertIn(str(target), report)
        self.assertEqual(C.require_topic(jp)['name'], name)

    def fake_links(self):
        def save(path, exe, args, *unused):
            Path(path).write_text(json.dumps([exe, args]), encoding='utf-8')
        self.enterContext(patch.multiple(C, _save_lnk=save, _set_lnk_app_id=Mock(),
                          _shortcut_target=lambda path: json.loads(Path(path).read_text(encoding='utf-8'))))

    @unittest.skipUnless(os.name == 'nt', 'Windows shortcut')
    @integration
    def test_powershell_shortcut_failure_keeps_the_old_entry_and_startup_uses_current_home(self):
        folder = self.root / 'links'
        folder.mkdir()
        old = folder / (C.APP_OLD_NAMES[0] + '.lnk')
        C.write_lnk(str(old), *C.launcher_command(), 'old', C.APP_ID)
        previous = old.read_bytes()
        C.wjson(C.CFG_PATH, {'panel': {'taskbar': 'always'}})
        with patch.object(C, 'shortcut_dirs', return_value=[str(folder)]), patch.dict(sys.modules, {'pythoncom': None}), \
                patch.object(C, 'taskbar_startup') as startup:
            with patch.object(C.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'powershell')) as runner:
                with self.assertRaises(C.CouncilError):
                    C.make_shortcuts()
                self.assertTrue(runner.call_args.kwargs['check'])
                self.assertEqual(old.read_bytes(), previous)
                startup.assert_not_called()
            run = subprocess.run
            def shortcut_only(args, **kwargs):
                if args == [C.windows_program('System32', 'ie4uinit.exe'), '-show']:
                    return subprocess.CompletedProcess(args, 0)
                return run(args, **kwargs)
            with patch.object(C.subprocess, 'run', side_effect=shortcut_only):
                self.assertEqual(C.make_shortcuts(), [str(folder / C.APP_LNK)])
            try:
                from win32com.propsys import propsys, pscon
            except ImportError:
                pass  # WScript still has to create and verify the shortcut when pywin32 is absent.
            else:
                props = propsys.SHGetPropertyStoreFromParsingName(str(folder / C.APP_LNK))
                self.assertEqual(props.GetValue(pscon.PKEY_AppUserModel_ID).GetValue(), C.APP_ID)
            startup.assert_called_once_with(True)
            self.assertFalse(old.exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows shortcut')
    def test_shortcut_readback_and_failed_replacement_preserve_existing_links(self):
        self.fake_links()
        folder = self.root / 'links'
        folder.mkdir()
        target = folder / C.APP_LNK
        old = folder / (C.APP_OLD_NAMES[0] + '.lnk')
        old.write_bytes(b'previous shortcut')
        C.write_lnk(str(target), *C.launcher_command(), 'fixture', C.APP_ID)
        previous = target.read_bytes()
        with patch.object(C, 'shortcut_dirs', return_value=[str(folder)]), \
                patch.object(C, '_save_lnk', side_effect=C.CouncilError('failed')), self.assertRaises(C.CouncilError):
            C.make_shortcuts()
        self.assertEqual(old.read_bytes(), b'previous shortcut')
        self.assertEqual(target.read_bytes(), previous)

    @unittest.skipUnless(os.name == 'nt', 'Windows shortcut')
    def test_owned_legacy_shortcuts_and_existing_pin_migrate_without_touching_other_installations(self):
        self.fake_links()
        desktop, programs = self.root / 'Desktop', self.root / 'Programs'
        pinned = self.root / 'Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar'
        exe, args = C.launcher_command()
        foreign = args.replace('council.py', 'another/council.py')
        for directory in (desktop, programs, pinned):
            directory.mkdir(parents=True)
            C.write_lnk(str(directory / '白宫.lnk'), exe, args, 'old', C.APP_ID)
            C.write_lnk(str(directory / 'AI 会商台.lnk'), exe, foreign, 'other', C.APP_ID)
        pin = (pinned / '白宫.lnk').read_bytes()
        widget_args = f'-X utf8 "{C.TASKBAR_PY}"'
        C.write_lnk(str(pinned / '白宫小窗.lnk'), exe, widget_args, 'old widget')
        with patch.object(C, 'shortcut_dirs', return_value=[desktop, programs]), patch.dict(os.environ, APPDATA=str(self.root)), \
                patch.object(C.subprocess, 'run'), patch('ctypes.windll.shell32.SHChangeNotify') as notify:
            self.assertEqual(len(C.make_shortcuts(existing_only=True)), 2)
            self.assertEqual(C.make_shortcuts(existing_only=True), [])
            for directory in (desktop, programs, pinned):
                self.assertFalse((directory / '白宫.lnk').exists())
                self.assertTrue(C.owns_shortcut(directory / 'Roundbench.lnk', args))
                self.assertTrue(C.owns_shortcut(directory / 'AI 会商台.lnk', foreign))
            self.assertEqual((pinned / 'Roundbench.lnk').read_bytes(), pin)
            self.assertEqual(notify.call_count, 2)
            self.assertTrue(C.owns_shortcut(pinned / 'Roundbench 小窗.lnk', widget_args))
            self.assertFalse((pinned / '白宫小窗.lnk').exists())
            C.make_shortcuts(remove=True)
            self.assertTrue((pinned / 'Roundbench.lnk').exists())
            self.assertTrue((desktop / 'AI 会商台.lnk').exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows shortcut')
    def test_foreign_current_link_and_unreadable_legacy_link_are_preserved(self):
        self.fake_links()
        exe, args = C.launcher_command()
        folder = self.root / 'links'
        folder.mkdir()
        target = folder / C.APP_LNK
        C.write_lnk(str(target), exe, '-V', 'unrelated')
        C.write_lnk(str(folder / '白宫.lnk'), exe, args, 'ours', C.APP_ID)
        (folder / 'AI 会商台.lnk').write_bytes(b'unknown')
        snapshot = {p.name:p.read_bytes() for p in folder.iterdir()}
        with patch.object(C, 'shortcut_dirs', return_value=[folder]), patch.dict(os.environ, APPDATA=str(self.root)), patch.object(C.subprocess, 'run'):
            self.assertEqual(C.make_shortcuts(), [])
            self.assertEqual({p.name:p.read_bytes() for p in folder.iterdir()}, snapshot)
            C.make_shortcuts(remove=True)
            self.assertEqual(target.read_bytes(), snapshot[target.name])
            self.assertEqual((folder / 'AI 会商台.lnk').read_bytes(), b'unknown')

    @unittest.skipUnless(os.name == 'nt', 'Windows widget shortcut')
    def test_widget_startup_migrates_only_its_own_shortcuts(self):
        self.fake_links()
        folder = self.root / 'Microsoft/Windows/Start Menu/Programs/Startup'
        folder.mkdir(parents=True)
        exe, _ = C.launcher_command()
        args = f'-X utf8 "{C.TASKBAR_PY}"'
        C.write_lnk(str(folder / '白宫小窗.lnk'), exe, args, 'old')
        foreign = folder / 'Roundbench Widget.lnk'
        C.write_lnk(str(foreign), exe, '-V', 'other')
        with patch.dict(sys.modules, {'win32com.shell': None}), patch.dict(os.environ, APPDATA=str(self.root)):
            C.taskbar_startup(True)
            self.assertFalse((folder / '白宫小窗.lnk').exists())
            self.assertTrue(C.owns_shortcut(folder / 'Roundbench 小窗.lnk', args))
            C.taskbar_startup(False)
            self.assertFalse((folder / 'Roundbench 小窗.lnk').exists())
            self.assertTrue(foreign.exists())
