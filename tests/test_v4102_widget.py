"""v4.10.2 小窗修复（W1–W10）。离屏、不碰真实窗口与真实数据；Win32 一律用假的。"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget

IDS = ('claude', 'codex', 'antigravity', 'deepseek', 'qwen', 'kimi', 'grok', 'mistral')


def make_bar(n=3, size=100, gap=100, lang='zh'):
    """只算布局的小窗：不建窗口，文字宽度用固定比例估计。"""
    bar = widget.Bar.__new__(widget.Bar)
    bar.reset_motion()
    members = widget.roster([{'id': i, 'name': widget.MEMBERS[i][0] if i in widget.MEMBERS else i} for i in IDS[:n]])
    bar.size, bar.gap, bar.toast, bar.results, bar.done_until = size, gap, None, [], 0
    bar.mode, bar.press, bar.unread = 'auto', None, ()
    S = {m['id']: 'idle' for m in members}
    bar.info = dict(S=S, running=[], outcomes={}, quota={}, today=0, agents=tuple(S), members={m['id']: m for m in members},
                    wins={e: [dict(short='5h', name='5h', used=30, reset=None)] for e in S})
    bar.measure = lambda word, font, *a: len(word) * font * .6
    return bar, S


def slot(edge, scale=1.0, mon=(0, 0, 1366, 768)):
    l, t, r, b = mon
    return dict(edge=edge, work=(l, t, r, b - 40), screen=mon, y=.5, scale=scale, monitor='t')


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W1SwappedButtons(unittest.TestCase):
    def native(self, swap, down):
        native = self.enterContext(patch.object(widget, 'u32'))
        native.GetSystemMetrics.return_value = swap
        native.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if vk in down else 0
        return native

    def test_primary_button_follows_the_swap_setting(self):
        self.native(0, {1})
        self.assertTrue(widget.primary_button_down())
        self.native(1, {1})          # 对调后物理左键是“次键”，不算按着主键
        self.assertFalse(widget.primary_button_down())
        self.native(1, {2})
        self.assertTrue(widget.primary_button_down())
        self.native(0, {2})
        self.assertFalse(widget.primary_button_down())

    def test_left_handed_press_is_not_ended_by_the_first_timer_tick(self):
        native = self.native(1, {2})
        native.GetSystemMetricsForDpi.return_value = 4
        native.GetCursorPos.side_effect = lambda dst: 1
        bar = widget.Bar.__new__(widget.Bar)
        bar.press = dict(zone='row:claude', moved=False)
        bar.end_drag, bar.move_drag, bar.paint = Mock(), Mock(), Mock()
        bar.wndproc(44, widget.WM_TIMER, 0, 0)
        bar.end_drag.assert_not_called()
        native.GetAsyncKeyState.side_effect = lambda vk: 0      # 松开
        bar.wndproc(44, widget.WM_TIMER, 0, 0)
        bar.end_drag.assert_called_once_with(True)


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W2ReadFailures(unittest.TestCase):
    def bar(self):
        bar = widget.Bar.__new__(widget.Bar)
        bar.info = {'S': {}, 'running': [], 'outcomes': {}, 'read_at': 1}
        bar.refreshed_at = 5.0
        return bar

    def fail(self, bar, at):
        with patch.object(widget, 'read_panel_source', side_effect=ValueError), patch.object(widget, 'debug_log'):
            bar.poll_data(at, elapsed=at)

    def test_one_or_two_misses_are_not_an_error_but_three_are(self):
        bar = self.bar()
        self.fail(bar, 100)
        self.fail(bar, 101)
        self.assertFalse(bar.info.get('data_error'))
        self.assertEqual(bar.refreshed_at, 0.0)
        self.fail(bar, 102)
        self.assertTrue(bar.info['data_error'])

    def test_three_seconds_of_failure_is_enough_and_a_good_read_resets_the_count(self):
        bar = self.bar()
        self.fail(bar, 100)
        self.fail(bar, 103.2)
        self.assertTrue(bar.info['data_error'])
        bar = self.bar()
        self.fail(bar, 100)
        self.fail(bar, 100.5)
        with patch.object(widget, 'read_panel_source', return_value=({'jobs': []}, False)), patch.object(widget, 'read_live', return_value={}):
            bar.poll_data(101, elapsed=101)
        self.assertEqual(bar.poll_misses, 0)
        self.fail(bar, 102)
        self.fail(bar, 102.5)
        self.assertFalse(bar.info.get('data_error'))

    def test_worker_retries_every_second_while_reads_fail(self):
        bar = widget.Bar.__new__(widget.Bar)
        bar.info = {'running': []}
        bar.exiting = bar.refresh_req = False
        bar.size, bar.position, bar.drag_slot = 100, 'right', None
        tick, polls = [0], []

        def poll(wall, refresh, elapsed):
            polls.append(elapsed)
            bar.poll_misses = 1          # 每次都读失败，还没到报错的程度

        def step(delay):
            tick[0] += 1
            if tick[0] > 6:
                bar.exiting = True
        with tempfile.TemporaryDirectory() as root:
            cfg = Path(root, 'config.json')
            cfg.write_text('{"panel":{"taskbar":"auto"}}', encoding='utf-8')
            with (patch.object(widget, 'CFG_FILE', str(cfg)), patch.object(widget, 'PLACE_FILE', None),
                  patch.object(bar, 'asset_sig', return_value=0), patch.object(bar, 'apply_look'),
                  patch.object(bar, 'find_slot', return_value={'edge': 'right'}), patch.object(widget, 'fullscreen_on_slot', return_value=False),
                  patch.object(bar, 'poll_data', side_effect=poll),
                  patch.object(widget.time, 'monotonic', side_effect=lambda: tick[0]),
                  patch.object(widget.time, 'time', return_value=1000), patch.object(widget.time, 'sleep', side_effect=step)):
                bar.worker()
        self.assertEqual(polls, [0, 1, 2, 3, 4, 5, 6])      # 以前要隔 8 秒

    def test_missing_file_still_lets_an_idle_widget_exit(self):
        bar = widget.Bar.__new__(widget.Bar)
        bar.slot, bar.mode = True, 'auto'
        bar.preview_until, bar.hide_for_fullscreen, bar.tracked, bar.seen_info = 0, False, {}, None
        bar.results, bar.done_set, bar.done_until, bar.toast, bar.press = [], {}, 0.0, None, None
        bar.config_error, bar.unread = False, ()
        bar.idle_since = 0
        bar.info = {'S': {'claude': 'idle'}, 'running': [], 'outcomes': {}, 'data_error': True, 'agents': ('claude',)}
        with patch.object(widget.council._real(), 'read_seen', return_value={'v': 1, 'since': 1.0, 'ids': {}}):
            self.assertTrue(bar.wanted(60)[0])                         # 刚出错：显示出错状态
            self.assertFalse(bar.wanted(widget.IDLE_EXIT + 1)[0])      # 一直缺着：和平常一样 20 分钟后不再撑着显示
            bar.mode = 'always'
            self.assertTrue(bar.wanted(widget.IDLE_EXIT + 1)[0])


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W3PeekFitsOnScreen(unittest.TestCase):
    def test_stale_quota_row_is_clipped_with_an_ellipsis_inside_the_work_area(self):
        for lang in widget.LANGS:
            for scale, pos in ((1.5, 'bottom'), (1.5, 'right'), (1.0, 'left'), (2.0, 'top')):
                with self.subTest(lang=lang, scale=scale, pos=pos), patch.object(widget, 'LANG', lang):
                    bar, S = make_bar(8, size=140, gap=160)
                    rows = [dict(short='5h', name='five hour window with a long name', used=None, old_used=40, at='2026-12-10 09:12',
                                 error='hub_unavailable', reset=None),
                            dict(short='7d', name='weekly quota window with a long name', used=None, old_used=71, at='2026-12-10 09:12',
                                 error='sample_missing', reset=None)]
                    for e in S:
                        bar.info['wins'][e] = rows
                    bar.peek_eng, bar.peek_a = 'claude', 1.0
                    layout = bar.layout(slot(pos, scale), 1000, S, with_card=False)
                    x, y, w, h = layout['peek'][1]
                    wl, wt, wr, wb = layout['work']
                    self.assertTrue(wl <= x and x + w <= wr and wt <= y and y + h <= wb, (layout['peek'], layout['work']))
                    self.assertTrue(any(text.endswith('…') for _, text, _ in layout['peek_runs']))

    def test_short_rows_are_left_alone(self):
        bar, S = make_bar(3)
        bar.peek_eng, bar.peek_a = 'claude', 1.0
        layout = bar.layout(slot('right'), 1000, S, with_card=False)
        self.assertEqual(layout['peek_runs'], bar.peek_runs('claude', S))


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W4WrapAtSpaces(unittest.TestCase):
    def fits(self, limit):
        return lambda text: len(text) <= limit

    def test_latin_text_breaks_at_the_last_space_and_next_line_has_no_leading_space(self):
        lines = widget.wrap_label('Which inclusion criteria should the introduction state first', self.fits(20))
        self.assertEqual(lines, ['Which inclusion', 'criteria should the', 'introduction state', 'first'])
        self.assertTrue(all(not line.startswith(' ') and not line.endswith(' ') for line in lines))

    def test_cjk_still_breaks_by_character_and_long_words_are_not_lost(self):
        self.assertEqual(widget.wrap_label('结果之前引言要先给出纳入标准吗', self.fits(5)), ['结果之前引', '言要先给出', '纳入标准吗'])
        lines = widget.wrap_label('see Supercalifragilisticexpialidocious now', self.fits(12))
        self.assertEqual(''.join(lines).replace(' ', ''), 'seeSupercalifragilisticexpialidociousnow')
        self.assertTrue(all(len(line) <= 12 for line in lines))

    def test_fitting_text_is_one_line(self):
        self.assertEqual(widget.wrap_label('Short', self.fits(20)), ['Short'])
        self.assertEqual(widget.wrap_label('', self.fits(20)), [])


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W5EyeSignature(unittest.TestCase):
    def test_signature_ignores_far_cursor_jitter_but_follows_a_real_turn(self):
        bar, S = make_bar(3)
        S['claude'] = 'run'
        layout = bar.layout(slot('right'), 1000, S, with_card=False)
        agents = bar.agents
        bar.cursor_pt = (900, 500)
        base = bar.eye_sig(layout, S, agents)
        for dx, dy in ((1, 0), (0, 1), (-1, 1), (2, -2)):
            bar.cursor_pt = (900 + dx, 500 + dy)
            self.assertEqual(bar.eye_sig(layout, S, agents), base)
        bar.cursor_pt = (100, 100)
        self.assertNotEqual(bar.eye_sig(layout, S, agents), base)

    def test_only_working_members_count(self):
        bar, S = make_bar(3)
        layout = bar.layout(slot('right'), 1000, S, with_card=False)
        bar.cursor_pt = (500, 500)
        self.assertEqual(bar.eye_sig(layout, S, bar.agents), ())


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W6Contrast(unittest.TestCase):
    @staticmethod
    def luminance(argb):
        def channel(v):
            v /= 255
            return v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4
        return .2126 * channel((argb >> 16) & 255) + .7152 * channel((argb >> 8) & 255) + .0722 * channel(argb & 255)

    def ratio(self, fg, bg):
        a, b = sorted((self.luminance(fg), self.luminance(bg)), reverse=True)
        return (a + .05) / (b + .05)

    def test_text_colours_reach_aa_on_both_themes(self):
        light, dark = widget.THEMES['light'], widget.THEMES['dark']
        for key in ('text_bad', 'ink3', 'ink2', 'text_ok', 'text_warn', 'ink'):
            self.assertGreaterEqual(self.ratio(light[key], 0xFFF5F5F7), 4.5, key)
        for key in ('text_bad', 'ink3', 'ink2', 'text_ok', 'text_warn', 'ink'):
            self.assertGreaterEqual(self.ratio(dark[key], 0xFF000000), 4.5, key)

    def test_bad_text_uses_the_text_tone_but_the_status_dot_keeps_the_bright_red(self):
        self.assertEqual(widget.Bar.text_tone(widget.THEMES['light'], 'bad'), widget.THEMES['light']['text_bad'])
        self.assertNotEqual(widget.THEMES['light']['text_bad'], widget.THEMES['light']['bad'])


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W7BigCapsuleStaysOnScreen(unittest.TestCase):
    def test_eight_members_at_maximum_size_and_gap_fit_every_screen_and_dock(self):
        for mon in ((0, 0, 1366, 768), (0, 0, 1920, 1080), (-1920, 0, 0, 1080)):
            for scale in (1.0, 1.5, 2.0):
                for pos in ('left', 'right', 'top', 'bottom', 'taskbar'):
                    with self.subTest(mon=mon, scale=scale, pos=pos):
                        bar, S = make_bar(8, size=140, gap=160)
                        if pos == 'taskbar':
                            l, t, r, b = mon
                            s = dict(work=(l, t, r, b - int(48 * scale)), screen=mon, left=l + int(500 * scale), right=r - int(300 * scale),
                                     top=b - int(48 * scale), h=int(48 * scale), scale=scale, monitor='t')
                        else:
                            s = slot(pos, scale, mon)
                        layout = bar.layout(s, 1000, S, with_card=False)
                        px, py, pw, ph = layout['pill']
                        wl, wt, wr, wb = layout['work'] if layout['edge'] else mon
                        self.assertTrue(wl <= px and px + pw <= wr and wt <= py and py + ph <= wb, (layout['pill'], layout['work']))
                        x, y, w, h = layout['win']
                        l, t, r, b = mon
                        self.assertTrue(l <= x and x + w <= r and t <= y and y + h <= b, layout['win'])

    def test_roomy_layouts_are_unchanged(self):
        bar, S = make_bar(3)
        before = bar.strip_size(1.0, False, compact=True)            # 贴边一律只留图标（v4.10.4）
        layout = bar.layout(slot('right', 1.0, (0, 0, 1920, 1080)), 1000, S, with_card=False)
        self.assertEqual(layout['pill'][2:], before[:2])
        self.assertAlmostEqual(layout['sc'], 1.0)


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W8PanelCache(unittest.TestCase):
    def test_unchanged_file_is_parsed_once_and_a_change_is_picked_up(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, '面板数据.js')
            path.write_text('window.COUNCIL_DATA=' + json.dumps({'jobs': [{'id': 'a'}]}), encoding='utf-8')
            widget._panel_cache.clear()
            with patch.object(widget, 'DATA_FILE', str(path)), patch.object(widget, 'PREVIEW', False), \
                    patch.object(widget.json, 'loads', wraps=json.loads) as parse:
                first, _ = widget.read_panel_source()
                second, _ = widget.read_panel_source()
                self.assertEqual(parse.call_count, 1)
                self.assertEqual(first, second)
                second['jobs'].append({'id': 'mutated'})           # 调用方改动不会污染缓存
                self.assertEqual(widget.read_panel_source()[0]['jobs'], [{'id': 'a'}])
                path.write_text('window.COUNCIL_DATA=' + json.dumps({'jobs': [{'id': 'a'}, {'id': 'b'}]}), encoding='utf-8')
                self.assertEqual([j['id'] for j in widget.read_panel_source()[0]['jobs']], ['a', 'b'])
                self.assertEqual(parse.call_count, 2)
            widget._panel_cache.clear()

    def test_missing_file_is_never_cached(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, '面板数据.js')
            widget._panel_cache.clear()
            with patch.object(widget, 'DATA_FILE', str(path)), patch.object(widget, 'PREVIEW', False):
                with self.assertRaises(OSError):
                    widget.read_panel_source()
                path.write_text('window.COUNCIL_DATA=' + json.dumps({'jobs': []}), encoding='utf-8')
                self.assertEqual(widget.read_panel_source()[0]['jobs'], [])
            widget._panel_cache.clear()


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W9MemberNames(unittest.TestCase):
    def test_long_names_end_with_an_ellipsis_and_short_ones_are_untouched(self):
        long_name = 'Claude Opus Extended Reasoning Edition'
        members = widget.roster([{'id': 'claude', 'name': long_name}, {'id': 'deepseek', 'name': '  Deep  '},
                                 {'id': 'qwen', 'name': '深' * 30}])
        names = {m['id']: m['name'] for m in members}
        self.assertEqual(len(names['claude']), 24)
        self.assertTrue(names['claude'].endswith('…'))
        self.assertTrue(long_name.startswith(names['claude'][:-1]))
        self.assertEqual(names['deepseek'], 'Deep')
        self.assertEqual(names['qwen'], '深' * 23 + '…')
        self.assertEqual(widget.clip_name('x' * 24), 'x' * 24)


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class W10MarkAllOnlyTouchesUserResults(unittest.TestCase):
    def setUp(self):
        self.native = self.enterContext(patch.object(widget, 'u32'))
        self.native.GetSystemMetricsForDpi.return_value = 4
        self.bar = b = widget.Bar.__new__(widget.Bar)
        b.reset_motion()
        b.hwnd = 44
        b.unread = ({'id': 'for-user', 'version': 'v1', 'to_user': True}, {'id': 'for-ai', 'version': 'v2', 'to_user': False},
                    {'id': 'broken', 'version': 'v3', 'alert': True})
        b.unread_outcomes = {i: dict(id=i, state='done', result_version=v) for i, v in (('for-user', 'v1'), ('for-ai', 'v2'), ('broken', 'v3'))}
        b.info = dict(agents=('claude',), running=[], outcomes={}, S={}, quota={}, today=0)
        b.menu_items = lambda: ([], {}, None)
        self.native.TrackPopupMenu.return_value = 15

    def test_menu_marks_only_user_facing_results(self):
        b = self.bar
        with patch.object(widget.threading, 'Thread') as worker, patch.object(widget, 'result_version', side_effect=lambda j: j['result_version']):
            b.menu()
        snapshot = worker.call_args.kwargs['args'][0]
        self.assertEqual(sorted(snapshot), ['broken', 'for-user'])

    def test_menu_item_is_disabled_when_only_ai_bound_results_wait(self):
        b = self.bar
        b.unread = ({'id': 'for-ai', 'version': 'v2', 'to_user': False},)
        flags = []
        self.native.AppendMenuW.side_effect = lambda h, f, i, t: flags.append((i, f))
        self.native.TrackPopupMenu.return_value = 0
        b.menu_items = lambda: ([(15, 'read all', False, None)], {}, None)
        b.menu()
        self.assertEqual(flags, [(15, 1)])      # MF_GRAYED
