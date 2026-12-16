"""Antigravity 按需启动。只用离屏小窗和内存快照。"""
import ctypes
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget

AG = 'antigravity'
ASK = dict(id='A', state='running', kind='ask', asker='user', engines=[AG])


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class AntigravityWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        token = ctypes.c_size_t()
        widget.gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(widget.GdiplusStartupInput(1, None, False, False)), None)

    def setUp(self):
        for obj, names in ((widget.subprocess, ['Popen']), (widget.os, ['startfile']),
                           (ctypes.windll.shell32, ['ShellExecuteW']), (widget.shell32, ['ShellExecuteW']),
                           (widget, ['record_json', 'preview_request', 'read_panel_source']),
                           (widget.council._real(), ['launch_codex', 'launch_antigravity', 'handoff_to',
                                                     'call_codex', 'call_claude', 'call_antigravity', 'ag_rpc'])):
            for name in names:
                self.enterContext(patch.object(obj, name, side_effect=AssertionError(name)))
        self.enterContext(patch.object(widget, 'current_job', side_effect=lambda j: j))
        self.enterContext(patch.object(widget, 'NAMES', dict(widget.NAMES)))
        b = self.bar = widget.Bar(offscreen=True)
        b.seen_store = Mock(return_value={'since': 1, 'ids': {}})
        b.mode, b.slot, b.press, b.hide_for_fullscreen = 'auto', {'scale': 1}, None, False
        b.idle_since, b.preview_until, b.seen_info = 0, 0, None
        b.results, b.tracked, b.done_set, b.done_until = [], {}, {}, 0

    def feed(self, ag, *jobs):
        b = self.bar
        b.info = b.read_data(dict(antigravity=ag, jobs=list(jobs), quota_view={}), 1000)
        widget.merge_live_roles(b.info, 1000)
        return b.info['S']

    def test_starting_overrides_closed_quota_and_active_roles(self):
        b = self.bar
        for lang, short, label in [('zh', '启动中', '正在启动'), ('en', 'Starting', 'Starting'), ('ko', '시작 중', '시작 중')]:
            with self.subTest(lang=lang), patch.object(widget, 'LANG', lang):
                states = self.feed(dict(starting=True, running=False, stuck=True), ASK)
                self.assertNotIn(AG, b.info['avail'])
                self.assertEqual(states[AG], 'wait')
                self.assertEqual(b.strip_label(AG)[0], short)
                self.assertEqual(b.peek_runs(AG, states)[-1][1], label)
                self.assertEqual(b.state_label(AG, states)[0], label)
                self.assertEqual(b.engine_rows(AG), [{'note': label}])
                for across in (True, False):
                    _, _, m, _, widths = b.strip_size(1.5, across)
                    self.assertGreaterEqual(widths[0], b.measure(short, m['font'], b.strip_face(short, across)))
                self.assertEqual(self.feed(dict(running=True), ASK)[AG], 'run')
                self.assertEqual(b.strip_label(AG)[0], widget.tr('strip.run'))

    def test_moderator_progress_survives_live_merge(self):
        progress = 'Starting Antigravity'
        job = dict(ASK, kind='debate', engines=['codex', 'claude'], moderator_engine=AG,
                   ag_starting=True, progress=progress, progress_detail={'stage': 'summary'})
        states = self.feed(dict(running=False), job)
        self.assertEqual(widget.job_line(job, 1000), progress)
        self.assertEqual((states[AG], states['codex']), ('wait', 'wait'))
        self.assertNotIn(AG, self.bar.info['avail'])

    def test_handoff_visible_without_job_and_respects_off(self):
        b = self.bar
        self.feed(dict(starting=True, running=False))
        self.assertTrue(b.wanted(1000)[0])
        self.assertEqual(widget.poll_interval(b.info), 1)
        self.assertFalse(b.mail_state(1000, ['unread'])[1])
        b.mode = 'off'
        self.assertFalse(b.wanted(1000)[0])
        b.mode = 'auto'
        self.feed(dict(running=True))
        self.assertFalse(b.wanted(1001)[0])

    def test_handoff_card_replaces_idle_header_and_stale_activity(self):
        b = self.bar
        b.slot = dict(scale=1, edge='right', work=(0, 0, 1366, 720), y=.5)
        b.activities[AG] = 'search'
        states = self.feed(dict(starting=True, running=False))
        b.ensure_surface(640, 600)
        layout = b.layout(b.slot, 1000, states)
        layout['hits'] = []
        with patch.object(b, 'text') as draw:
            b.card_content(layout, states, widget.THEMES['light'], 1000, 0, 0, 540, 1, 1, (0, 0))
        words = [call.args[0] for call in draw.call_args_list]
        self.assertIn(widget.tr('say.starting'), words)
        self.assertNotIn(widget.tr('live.search'), words)
        self.assertNotIn(widget.tr('card.idle'), words)

    def test_start_failure_keeps_reason_until_cleared(self):
        b = self.bar
        error = 'Antigravity 启动超时'
        states = self.feed(dict(running=False, start_error=error))
        self.assertEqual(states[AG], 'error')
        self.assertEqual(b.strip_label(AG)[0], widget.state_word('error'))
        self.assertEqual(b.peek_runs(AG, states)[-1][1], error)
        self.assertEqual(b.state_label(AG, states)[0], error)
        self.assertEqual(b.engine_rows(AG), [{'note': error}])
        self.assertEqual(b.card_status([], 1000, widget.THEMES['light'])[0], widget.state_word('error'))
        self.assertEqual(self.feed(dict(running=False))[AG], 'off')
        self.assertEqual(b.info['avail'][AG], widget.tr('avail.antigravity'))

    def test_refresh_message_and_localized_error(self):
        self.bar.refresh_req = False
        with patch.object(widget.u32, 'DefWindowProcW'):
            self.bar.wndproc(None, 0x8004, 0, 0)
        self.assertTrue(self.bar.refresh_req)
        with patch.object(widget, 'LANG', 'ko'):
            self.feed(dict(start_error='old', start_error_code='exit', start_error_value=0))
            self.assertIn('종료 코드 0', self.bar.info['ag_start'])

    def test_start_notification_refreshes_an_idle_offscreen_widget_before_next_poll(self):
        b = self.bar
        b.hwnd, b.interval, b.refresh_req = 42, 1000, False
        core = widget.council._real()
        idle = dict(antigravity={'running': False}, jobs=[])
        starting = dict(idle, antigravity={'running': False, 'starting': True})
        def wake(_):
            if clock.monotonic.return_value == 1000:
                self.assertEqual(b.info['S'][AG], 'off')
                timer.reset_mock()
                clock.monotonic.return_value += .1
                core._refresh_taskbar()
            else:
                b.exiting = True
        def owner(hwnd, output):
            output._obj.value = 23
        with (patch.object(widget, 'time', wraps=widget.time) as clock,
              patch.object(widget, 'PREVIEW', False), patch.object(widget, 'prefs_mtime', return_value=0),
              patch.object(widget, 'load_prefs', return_value=dict(mode='auto', size=100, gap=100,
                           position='taskbar', monitor='', y=.5, autohide=False, lang=widget.LANG, palette='clay', colors={})),
              patch.object(b, 'asset_sig'), patch.object(b, 'find_slot', return_value=b.slot),
              patch.object(widget.shell32, 'SHQueryUserNotificationState'), patch.object(widget, 'fullscreen_on_slot', return_value=False),
              patch.object(widget, 'read_panel_source', side_effect=[(idle, False), (starting, False)]) as read,
              patch.object(widget, 'read_live', return_value={}),
              patch.object(core, '_aux_object', return_value={'hwnd': 42, 'pid': 23}),
              patch('ctypes.windll.user32') as user, patch.object(widget.u32, 'PostMessageW') as timer):
            user.GetWindowThreadProcessId.side_effect = owner
            user.PostMessageW.side_effect = b.wndproc
            clock.time.return_value = clock.monotonic.return_value = 1000
            clock.sleep.side_effect = wake
            b.worker()
        self.assertEqual(read.call_count, 2)
        self.assertEqual(b.refreshed_at, 1000.1)
        timer.assert_called_once_with(42, widget.WM_TIMER, 1, 0)
        self.assertEqual(b.info['S'][AG], 'wait')
        self.assertTrue(b.wanted(1000.1)[0])
        self.assertEqual(b.engine_rows(AG), [{'note': widget.tr('say.starting')}])

    def test_cached_start_and_error_expire_by_wall_clock(self):
        b = self.bar
        other = dict(ASK, id='B', engines=['codex'])
        waiting = dict(ASK, ag_starting=True, progress='正在启动 Antigravity')
        for status, jobs, before, after in [({'starting': True}, [other, waiting], 'wait', 'run'),
                                            ({'start_error': '超时'}, [other], 'error', 'off')]:
            data = dict(antigravity=dict(status, running=False, start_until=1000.5), jobs=jobs)
            with (self.subTest(status=status), patch.object(widget, 'PREVIEW', False),
                  patch.object(widget, 'read_panel_source', return_value=(data, False)),
                  patch.object(widget, 'read_live', return_value={}), patch.object(b, 'poll_receipts')):
                b.poll_data(1000, elapsed=5000)
                self.assertEqual(b.info['S'][AG], before)
                b.poll_data(1000.5, elapsed=5000.5)
                self.assertEqual((b.info['S'][AG], b.info['S']['codex']), (after, 'run'))
                self.assertNotIn('ag_start', b.info)
                self.assertNotIn('超时', b.info['avail'].values())
                self.assertFalse(any(j.get('ag_starting') for j in b.info['running']))
                self.assertTrue(waiting['ag_starting'])
                self.assertEqual(data['antigravity'], dict(status, running=False, start_until=1000.5))
