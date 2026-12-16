import os
import sys
import unittest
from unittest.mock import Mock, patch

if sys.platform == 'win32':
    import 任务栏小窗 as widget


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class WidgetClickTests(unittest.TestCase):
    def setUp(self):
        self.native = self.enterContext(patch.object(widget, 'u32'))
        self.native.GetSystemMetricsForDpi.return_value = 4
        self.native.GetAsyncKeyState.return_value = 0
        self.native.GetCursorPos.side_effect = self.cursor_at
        self.enterContext(patch.object(widget, 'debug_log', side_effect=AssertionError))
        self.bar = b = widget.Bar.__new__(widget.Bar)
        b.reset_motion()
        self.mon = dict(monitor='test', scale=1, work=(0, 0, 1200, 700), screen=(0, 0, 1200, 750))
        self.enterContext(patch.object(widget, 'monitor_info', return_value=self.mon))
        b.slot = dict(self.mon, left=20, right=600, top=700, h=50)
        b.hwnd, b.interval, b.size = 44, 33, 100
        b.position, b.mode = 'taskbar', 'auto'
        b.press = b.drag_slot = b.toast = None
        b.results, b.done_until, b.unread = [], 0, ()
        b.info = dict(agents=('claude', 'codex'), running=[], outcomes={}, quota={}, S={}, today=0)
        b.user_unread_ids = lambda: ()
        b.open_panel = Mock()
        b.apply_placement = Mock()
        b.L = b.layout(b.slot, 1000, {})
        b.bind_targets(b.L, 1000)
        self.pt = self.row('claude')

    def row(self, member):
        x, y, width, height = self.bar.L['rows'][self.bar.agents.index(member)]
        return x + width // 2, y + height // 2

    def cursor_at(self, dst):
        dst._obj.x, dst._obj.y = self.pt
        return 1

    def send(self, msg):
        self.bar.wndproc(self.bar.hwnd, msg, 0, 0)

    def ask(self, jid, sender, target):
        return dict(id=jid, kind='ask', state='running', engines=[target], question=jid,
                    flow=[dict(k='ask', t=1000, id=jid + ':1', **{'from': sender, 'to': target})])

    def jobs(self, *jobs):
        self.bar.info['running'] = list(jobs)
        self.bar.bind_targets(self.bar.L, 1000)

    def test_first_release_opens_the_pressed_members_painted_job_once(self):
        self.jobs(self.ask('oldest', 'user', 'codex'), self.ask('visible', 'user', 'claude'))
        self.send(widget.WM_LBUTTONDOWN)
        self.bar.open_panel.assert_not_called()
        self.jobs(self.ask('newer', 'user', 'claude'))
        self.send(widget.WM_LBUTTONUP)
        self.bar.open_panel.assert_called_once_with('#job=visible', clicked=True)
        self.send(widget.WM_LBUTTONDBLCLK)
        self.send(widget.WM_LBUTTONUP)
        self.bar.open_panel.assert_called_once()
        self.native.SetTimer.assert_called_once_with(self.bar.hwnd, 1, 16, None)  # 按下立即切换动画帧率

    def test_changing_hit_or_crossing_threshold_then_returning_cancels_click(self):
        with patch.object(self.bar, 'hit', side_effect=['row:claude', 'row:codex']):
            self.send(widget.WM_LBUTTONDOWN)
            self.send(widget.WM_LBUTTONUP)
        for return_to_start in (False, True):
            with self.subTest(return_to_start=return_to_start):
                self.pt = self.row('claude')
                self.send(widget.WM_LBUTTONDOWN)
                self.pt = self.row('codex')
                self.send(widget.WM_MOUSEMOVE)
                if return_to_start:
                    self.pt = self.row('claude')
                self.send(widget.WM_LBUTTONUP)
        self.bar.open_panel.assert_not_called()
        self.bar.apply_placement.assert_not_called()

    def test_drag_from_taskbar_requires_entry_into_work_area_and_can_be_cancelled(self):
        start = self.pt
        for finish in ('back', 'escape', 'dock'):
            with self.subTest(finish=finish):
                self.pt = start
                self.send(widget.WM_LBUTTONDOWN)
                self.pt = (300, 720)
                self.send(widget.WM_MOUSEMOVE)
                self.assertIsNone(self.bar.drag_slot)
                self.pt = (1190, 350)
                self.send(widget.WM_MOUSEMOVE)
                self.assertEqual(self.bar.drag_slot['edge'], 'right')
                if finish == 'back':
                    self.pt = start
                elif finish == 'escape':
                    self.native.GetAsyncKeyState.side_effect = lambda k: 0x8000 if k == 0x1B else 0
                self.send(widget.WM_LBUTTONUP)
                self.native.GetAsyncKeyState.side_effect = None
                self.assertIsNone(self.bar.press)
                if finish == 'dock':
                    saved = self.bar.apply_placement.call_args.args[0]
                    self.assertEqual((saved['edge'], saved['monitor']), ('right', 'test'))
                    self.bar.apply_placement.assert_called_once()
                else:
                    self.bar.apply_placement.assert_not_called()
        self.bar.open_panel.assert_not_called()

    def test_two_jobs_including_the_asking_member_show_stable_titles_for_selection(self):
        one, two = self.ask('one', 'user', 'claude'), self.ask('two', 'claude', 'codex')
        self.jobs(one, two)
        self.send(widget.WM_LBUTTONDOWN)
        self.jobs(self.ask('replacement', 'user', 'claude'))
        self.send(widget.WM_LBUTTONUP)
        self.bar.open_panel.assert_not_called()
        self.assertTrue(self.bar.card_on)
        self.assertEqual(self.bar.choice_jobs, (one, two))
        self.bar.act(('choice_page', 1))
        self.assertEqual(self.bar.choice_page, 1)
        self.bar.L['hits'] = [((0, 0, 80, 20), ('open', '#job=two'))]
        self.bar.act(self.bar.pointer_action('card:0'))
        self.bar.open_panel.assert_called_once_with('#job=two', clicked=True)

    def test_every_completed_badge_opens_its_own_results(self):
        a = self.ask('ask', 'claude', 'codex') | {'state': 'done'}
        debate = dict(id='debate', kind='debate', state='done', engines=['claude', 'codex'], flow=[])
        error = self.ask('fault', 'claude', 'codex') | {'state': 'error'}
        error['flow'].append(dict(k='error', id='fault:2', t=1000, **{'from': 'codex', 'to': 'claude'}))
        b = self.bar
        for jobs, expected in (([debate], {'claude': [debate], 'codex': [debate]}),
                               ([a, error], {'claude': [a], 'codex': [error, a]})):
            with self.subTest(ids=[j['id'] for j in jobs]):
                b.results = list(jobs)
                b.announce(1000, True)
                b.bind_targets(b.L, 1000)
                self.assertEqual(set(b.done_set), set(expected))
                for member, records in expected.items():
                    action = ('choose', tuple(records)) if len(records) > 1 else ('open', '#job=' + records[0]['id'])
                    self.assertEqual(b.pointer_action('row:' + member), action)

    def test_envelope_and_toast_bind_their_own_targets(self):
        one, two = self.ask('one', 'user', 'claude'), self.ask('two', 'user', 'codex')
        self.bar.info['outcomes'] = {'one': one, 'two': two}
        for ids, expected in (((), None), (('two',), ('open', '#job=two')), (('one', 'two'), ('choose', (one, two)))):
            self.bar.user_unread_ids = lambda: ids
            self.bar.bind_targets(self.bar.L, 1000)
            self.assertEqual(self.bar.pointer_action('envelope'), expected)
        self.bar.toast = {'id': 'one'}
        self.bar.bind_targets(self.bar.L, 1000)
        with patch.object(self.bar, 'hit', return_value='toast'):
            self.send(widget.WM_LBUTTONDOWN)
            self.bar.toast = {'id': 'two'}
            self.bar.bind_targets(self.bar.L, 1000)
            self.send(widget.WM_LBUTTONUP)
        self.bar.open_panel.assert_called_once_with('#job=one', clicked=True)
        self.bar.toast = {'id': ''}
        self.bar.bind_targets(self.bar.L, 1000)
        self.assertIsNone(self.bar.pointer_action('toast'))

    def test_click_source_is_added_after_encoding_and_receipt_uses_raw_id(self):
        self.bar.await_receipt = Mock()
        targets = (('#studio=1', '#studio=1&src=click', None),
                   ('#view=flow', '#view=flow&src=click', None),
                   ('#job=a&b', '#job=a%26b&src=click', 'a&b'))
        for preview in (False, True):
            with self.subTest(preview=preview), patch.object(widget, 'PREVIEW', preview), \
                    patch.object(widget.council, 'panel_url', return_value='http://fixture'), \
                    patch.object(widget.council, 'reuse_panel_window', return_value=True) as reuse, \
                    patch.object(widget.council, 'request_nav', return_value=True) as nav, \
                    patch.object(widget.threading, 'Thread'), patch.object(os, 'startfile') as launch:
                for target, actual, jid in targets:
                    widget.Bar.open_panel(self.bar, target, clicked=True)
                    if preview:
                        self.bar.finish_preview_open(True)
                        self.assertTrue(launch.call_args.args[0].endswith(actual))
                    else:
                        self.bar.prepare_panel(actual)
                        reuse.assert_called_with(activate=True)
                        nav.assert_called_with(actual)
                        self.bar.wndproc(self.bar.hwnd, widget.WM_PANEL_READY, 1, 0)
                    self.bar.await_receipt.assert_called_with(jid)

    def test_four_menu_groups_preserve_position_alignment_language_and_modes(self):
        for lang, labels in (('zh', ('放回任务栏', '位置', '对齐', '显示方式')),
                             ('en', ('Move to taskbar', 'Position', 'Align', 'Display')),
                             ('ko', ('작업 표시줄로 이동', '위치', '정렬', '표시 방식'))):
            for preview in (False, True):
                with self.subTest(lang=lang, preview=preview), patch.object(widget, 'LANG', lang), patch.object(widget, 'PREVIEW', preview):
                    self.bar.position, self.bar.slot = 'right', dict(self.mon, edge='right', y=.5)
                    items, _, _ = self.bar.menu_items()
                    self.assertEqual([i[1] for i in items[:2]], [widget.tr('menu.panel'), widget.tr('menu.read_all')])
                    self.assertIsNone(items[2])
                    items = items[3:]
                    self.assertEqual(tuple(x[1] for x in items), labels)
                    self.assertEqual([x[0] for x in items[1][3]], [9, 10, 12, 13])
                    self.assertEqual([x[2] for x in items[2][3]], [False, True, False])
                    display = items[3][3]
                    self.assertEqual([x[0] for x in display], [14, 0, 5] if preview else [14, 0, 2, 3, 4])
                    self.assertEqual([x[0] for x in display[1][3]], [20, 21, 22])
                    with patch.object(widget, 'save_prefs') as save, patch.object(self.bar, 'find_slot', return_value=self.mon):
                        self.bar.set_position('taskbar')
                        save.assert_called_once_with({'widget_position': 'taskbar'})
                        self.assertEqual(self.bar.position, 'taskbar')

    def test_escaping_a_submenu_has_no_action(self):
        self.bar.slot = dict(self.mon, edge='right', y=.5)
        self.native.TrackPopupMenu.return_value = 0
        with patch.object(self.bar, 'set_position') as position, patch.object(self.bar, 'set_mode') as mode, \
                patch.object(self.bar, 'set_language') as language, patch.object(self.bar, 'set_autohide') as hide:
            self.bar.menu()
            for action in (position, mode, language, hide, self.bar.open_panel, self.bar.apply_placement):
                action.assert_not_called()
        self.native.DestroyMenu.assert_called_once()

    def test_open_panel_menu_focuses_without_navigation_and_starts_service_before_focus(self):
        b = self.bar
        self.native.TrackPopupMenu.return_value = 1
        b.menu()
        b.open_panel.assert_called_once_with()
        events = []
        with (patch.object(widget.council, 'panel_url', side_effect=lambda start: events.append(('service', start)) or 'http://fixture'),
              patch.object(widget.council, 'reuse_panel_window', side_effect=lambda activate: events.append(('focus', activate)) or True),
              patch.object(widget.council, 'request_nav') as nav, patch.object(widget.subprocess, 'Popen') as launch):
            b.prepare_panel(None)
            self.assertEqual(events, [('service', True), ('focus', True)])
            nav.assert_not_called()
            launch.assert_not_called()
            with patch.object(widget.council, 'reuse_panel_window', return_value=False):
                b.prepare_panel(None)
                self.assertEqual(launch.call_args.args[0][-2:], ['panel', '--app'])
        with (patch.object(widget.council, 'panel_url', side_effect=OSError('offline')),
              patch.object(widget.council, 'reuse_panel_window') as focus, patch.object(widget, 'debug_log')):
            b.prepare_panel('#job=a')
            focus.assert_not_called()
            self.native.PostMessageW.assert_called_with(b.hwnd, widget.WM_PANEL_READY, 0, 0)
        with patch.object(widget, 'focus_preview_window', return_value=True) as preview, patch.object(os, 'startfile') as browser:
            b.preview_targets = [(None, None)]
            b.finish_preview_open(True)
            preview.assert_called_once()
            browser.assert_not_called()

    def test_mark_all_uses_the_versions_visible_when_the_menu_opened(self):
        b = self.bar
        old = dict(self.ask('a','claude','codex'), state='error', result_version='first')
        stopped = dict(old, id='b', state='interrupted', result_version='second')
        b.unread_outcomes = {'a': old, 'b': stopped}
        b.unread = tuple(dict(id=j['id'], version=j['result_version'], alert=True) for j in (old, stopped))
        b.user_unread_ids = lambda: ('a', 'b')
        def select(*args):
            b.unread_outcomes = {'a': dict(old, result_version='third')}
            return 15
        self.native.TrackPopupMenu.side_effect = select
        with patch.object(widget.threading, 'Thread') as worker, patch.object(b, 'mark_read', return_value=False) as mark:
            b.menu()
            worker.return_value.start.assert_called_once()
            task = worker.call_args.kwargs
            task['target'](*task['args'])
            self.assertEqual(mark.call_args.args[0], ('a', 'b'))
            self.assertEqual(mark.call_args.kwargs['snapshot']['outcomes']['a']['result_version'], 'first')
            self.native.PostMessageW.assert_called_with(b.hwnd, widget.WM_READ_READY, 0, 0)
            with patch.object(b, 'show_feedback') as feedback:
                b.wndproc(b.hwnd, widget.WM_READ_READY, 0, 0)
                feedback.assert_called_once_with('read.failed')
