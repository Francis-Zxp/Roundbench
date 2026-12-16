import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council
if sys.platform == 'win32':
    import 任务栏小窗 as widget


class PanelPositionSettingTests(unittest.TestCase):
    def test_saving_a_position_preserves_older_preferences_and_rejects_invalid_values(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'config.json'
            path.write_text(json.dumps({'panel': {'taskbar_gap': 110}, '_note': 'keep'}))
            with patch.object(council, 'CFG_PATH', str(path)), patch.object(council, 'write_panel'), \
                    patch.object(council, 'ensure_taskbar') as wake, \
                    patch.object(council, 'model_options', return_value={'current': {}}):
                council.save_settings({'panel': {'widget_position': 'left'}})
                self.assertEqual(json.loads(path.read_text(encoding='utf-8')),
                                 {'panel': {'widget_position': 'left', 'taskbar_gap': 110}, '_note': 'keep'})
                saved = path.read_bytes()
                with self.assertRaises(council.CouncilError):
                    council.save_settings({'panel': {'widget_position': 'unknown'}})
                self.assertEqual(path.read_bytes(), saved)
                wake.assert_called_once()

    def test_v4_widget_edges_and_autohide_are_accepted_by_the_settings_page(self):
        """v4 小窗能贴上下边、能自动隐藏：小窗自己写进 config.json 的值，面板设置也要认得、能改回来"""
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'config.json'
            path.write_text(json.dumps({'panel': {}}))
            with patch.object(council, 'CFG_PATH', str(path)), patch.object(council, 'write_panel'), \
                    patch.object(council, 'ensure_taskbar'), patch.object(council, 'model_options', return_value={'current': {}}):
                for edge in ('top', 'bottom', 'left', 'right', 'taskbar'):
                    council.save_settings({'panel': {'widget_position': edge}})
                    self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['panel']['widget_position'], edge)
                council.save_settings({'panel': {'widget_autohide': True}})
                self.assertIs(json.loads(path.read_text(encoding='utf-8'))['panel']['widget_autohide'], True)
                for bad in ('yes', 1, None):
                    with self.assertRaises(council.CouncilError):
                        council.save_settings({'panel': {'widget_autohide': bad}})


def contains(outer, inner):
    return outer[0] <= inner[0] and outer[1] <= inner[1] and inner[0] + inner[2] <= outer[0] + outer[2] and inner[1] + inner[3] <= outer[1] + outer[3]


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class WidgetPositionTests(unittest.TestCase):
    """v4 小窗（Agent HUD 简洁模式）：贴左右边时竖排、贴上下边和任务栏时横排；悬停那一行、提示条、卡片都朝屏幕中间。"""

    def setUp(self):
        self.bar = widget.Bar.__new__(widget.Bar)   # 只测布局，不建窗口、不起后台线程
        self.bar.size = 100
        self.bar.reset_motion()
        self.bar.toast = None
        self.bar.gfx = None
        self.bar.info = {'S': {e: 'idle' for e in widget.ENGINES}, 'running': [], 'outcomes': {}, 'quota': {}, 'today': 0}
        self.bar.results, self.bar.done_until = [], 0

    def layout(self, slot):
        return self.bar.layout(slot, time.time(), self.bar.info['S'])

    def test_position_defaults_and_saved_edges(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'config.json'
            with patch.object(widget, 'CFG_FILE', str(path)):
                self.assertEqual(widget.load_prefs()['position'], 'taskbar')
                self.assertFalse(widget.load_prefs()['autohide'])
                for saved, expected in (('left', 'left'), ('right', 'right'), ('top', 'top'), ('bottom', 'bottom'), ('taskbar', 'taskbar'), ('invalid', 'taskbar')):
                    path.write_text(json.dumps({'panel': {'widget_position': saved}}))
                    self.assertEqual(widget.load_prefs()['position'], expected)
                path.write_text(json.dumps({'panel': {'widget_y': float('nan'), 'widget_autohide': True}}))
                self.assertEqual(widget.load_prefs()['y'], 0.5)
                self.assertTrue(widget.load_prefs()['autohide'])

    def test_pill_hugs_the_chosen_edge_inside_the_work_area(self):
        for work, dpi, size in [((60, 0, 1280, 720), 1, 60), ((0, 50, 1920, 1020), 1.5, 100), ((-1536, 48, 0, 960), 2, 140), ((80, 12, 500, 380), 1.25, 140)]:
            left, top, right, bottom = work
            self.bar.size = size
            sc = dpi * size / 100
            for edge in widget.EDGES:
                for y in (0.0, 0.5, 1.0):
                    with self.subTest(edge=edge, work=work, y=y):
                        L = self.layout({'edge': edge, 'work': work, 'scale': dpi, 'monitor': 'M', 'y': y})
                        px, py, pw, ph = L['pill']
                        self.assertTrue(contains((left, top, right - left, bottom - top), L['pill']))
                        gap = {'left': px - left, 'right': right - (px + pw), 'top': py - top, 'bottom': bottom - (py + ph)}[edge]
                        self.assertEqual(gap, round(6 * dpi))           # 离屏幕边一点点，像浮着
                        across = edge in ('top', 'bottom')
                        self.assertLessEqual(ph if across else pw, widget.STRIP_COLUMN * sc)  # 细长的一条，不是一大块
                        self.assertGreater(pw if across else ph, 3 * 22 * sc)
                        xs = [c[0] for c in L['cells']]
                        ys = [c[1] for c in L['cells']]
                        self.assertEqual(len(set(ys if across else xs)), 1)   # 横排同一行，竖排同一列
                        for cx, cy, d in L['cells']:                   # 三个图标位都在胶囊里，22 pt 按缩放
                            self.assertTrue(contains(L['pill'], (cx, cy, d, d)))
                            self.assertEqual(d, round(22 * sc))
                        for t in L['texts']:                           # 百分比也在胶囊里
                            self.assertTrue(contains(L['pill'], t))
                        cx, cy, cw, ch = L['card']                     # 卡片在朝屏幕中间的一侧，不出工作区
                        inward = {'left': cx >= px + pw, 'right': cx + cw <= px, 'top': cy >= py + ph, 'bottom': cy + ch <= py}[edge]
                        self.assertTrue(inward)
                        self.assertTrue(contains((left, top, right - left, bottom - top), L['card']))
                        self.assertTrue(contains((left, top, right - left, bottom - top), L['win']))

    def test_card_is_540_wide_with_room_and_shrinks_to_fit_a_small_screen(self):
        roomy = self.layout({'edge': 'right', 'work': (0, 0, 2560, 1400), 'scale': 1.5, 'monitor': 'M', 'y': .5})
        self.assertEqual(roomy['card'][2], round(540 * 1.5))
        small = self.layout({'edge': 'left', 'work': (80, 12, 500, 380), 'scale': 1.25, 'monitor': 'M', 'y': .5})
        self.assertLess(small['card'][2], 540 * 1.25)
        self.assertLessEqual(small['card'][3], 380 - 12)

    def test_window_grows_only_when_the_card_or_toast_is_showing(self):
        slot = {'edge': 'right', 'work': (0, 0, 1920, 1040), 'scale': 1, 'monitor': 'M', 'y': .5}
        small = self.layout(slot)['win']
        self.bar.card = 1.0
        big = self.layout(slot)['win']
        self.assertGreater(big[2], small[2] + 200)
        self.assertEqual(big[0] + big[2], small[0] + small[2])         # 贴右边时向左展开，右边不动
        self.bar.card = 0.0
        self.bar.toast = {'text': '会商完成 · x', 'status': '会商完成', 'tone': 'ok', 'engine': 'codex', 'id': 'x', 'until': time.time() + 4}
        self.assertEqual(self.layout(slot)['win'], small)               # 提示条还没滑出来：窗口不变
        self.bar.toast_a = 1.0
        grown = self.layout(slot)['win']
        self.assertGreater(grown[2], small[2] + 60)
        self.assertEqual(grown[0] + grown[2], small[0] + small[2])

    def test_peek_and_toast_sit_beside_their_engine_toward_the_centre(self):
        for edge in widget.EDGES:
            with self.subTest(edge=edge):
                self.bar.peek_eng = 'codex'
                self.bar.toast = {'text': 'x', 'status': '会商出错', 'tone': 'bad', 'engine': 'antigravity', 'id': 'x', 'until': time.time() + 4}
                L = self.layout({'edge': edge, 'work': (0, 0, 1920, 1040), 'scale': 1, 'monitor': 'M', 'y': .5})
                px, py, pw, ph = L['pill']
                for key, eng in (('peek', 'codex'), ('toast', 'antigravity')):
                    full, vis = L[key]
                    cx, cy, d = L['cells'][widget.ENGINES.index(eng)]
                    self.assertEqual(vis[3], round(widget.LINE_H))
                    if edge in ('left', 'right'):              # 和那一家同一行，从胶囊后面伸出来，露出的部分在胶囊外侧
                        self.assertAlmostEqual(vis[1] + vis[3] / 2, cy + d / 2, delta=1)
                        self.assertTrue(vis[0] >= px + pw if edge == 'left' else vis[0] + vis[2] <= px)
                        self.assertTrue(full[0] < px + pw and full[0] + full[2] > px)
                    else:                                       # 横排：在胶囊下方 / 上方
                        self.assertTrue(vis[1] >= py + ph if edge == 'top' else vis[1] + vis[3] <= py)

    def test_hover_shows_the_peek_then_the_card_and_collapses_after_leaving(self):
        bar = self.bar
        bar.slot = {'edge': 'right', 'work': (0, 0, 1920, 1040), 'scale': 1, 'monitor': 'M', 'y': .5}
        bar.press = bar.drag_slot = None
        bar.visible = True
        now = 1000.0
        S = bar.info['S']

        def frame(pt, dt):
            nonlocal now
            now += dt
            bar.cursor = lambda: pt
            bar.track(now, S, True)
            bar.advance(now, True)
            bar.L = bar.layout(bar.slot, now, S)
            bar.L['hits'] = []
        bar.L = bar.layout(bar.slot, now, S)
        cx, cy, d = bar.L['cells'][1]
        on_codex = (cx + d // 2, cy + d // 2)
        frame(on_codex, 0.05)
        frame(on_codex, 0.2)
        self.assertFalse(bar.peek_on)                    # 停了 0.25 秒：还没出来
        frame(on_codex, 0.2)
        self.assertTrue(bar.peek_on)                     # 停够 0.4 秒：伸出那一行
        self.assertEqual(bar.peek_eng, 'codex')
        frame(on_codex, widget.MOTION)
        self.assertEqual(bar.peek_a, 1.0)
        vis = bar.L['peek'][1]
        frame((vis[0] + vis[2] // 2, vis[1] + vis[3] // 2), 0.05)
        self.assertTrue(bar.card_on)                     # 移到那一行上：展开卡片
        frame((vis[0] + vis[2] // 2, vis[1] + vis[3] // 2), widget.MOTION)
        self.assertEqual(bar.card, 1.0)
        card = bar.L['card']
        frame((card[0] + 20, card[1] + 20), 0.1)
        self.assertTrue(bar.card_on)                     # 在卡片上：不收
        far = (100, 100)
        frame(far, 0.05)                                 # 鼠标离开
        frame(far, 0.1)
        self.assertTrue(bar.card_on)                     # 离开不到 0.2 秒：还在
        frame(far, 0.12)
        self.assertFalse(bar.card_on)                    # 离开 0.2 秒：收起
        frame(far, widget.MOTION)
        self.assertEqual(bar.card, 0.0)
        self.assertIsNone(bar.peek_eng)

    def test_toast_pauses_while_hovered(self):
        bar = self.bar
        bar.slot = {'edge': 'left', 'work': (0, 0, 1920, 1040), 'scale': 1, 'monitor': 'M', 'y': .5}
        bar.press = bar.drag_slot = None
        bar.visible = True
        bar.toast = {'text': 'x', 'status': '会商完成', 'tone': 'ok', 'engine': 'claude', 'id': 'x', 'until': 1004.0}
        bar.toast_a = 1.0
        bar.L = bar.layout(bar.slot, 1000.0, bar.info['S'])
        vis = bar.L['toast'][1]
        bar.cursor = lambda: (vis[0] + vis[2] // 2, vis[1] + vis[3] // 2)
        bar.last_tick = 1000.0
        bar.track(1003.0, bar.info['S'], True)
        self.assertEqual(bar.zone, 'toast')
        self.assertAlmostEqual(bar.toast['until'], 1007.0)              # 指着它的 3 秒不算

    def test_auto_hide_tucks_into_the_edge_leaving_a_thin_bar(self):
        self.bar.autohide = True
        for edge in widget.EDGES:
            with self.subTest(edge=edge):
                work = (1920, 0, 3840, 1040)
                slot = {'edge': edge, 'work': work, 'scale': 1.5, 'monitor': 'M', 'y': .5}
                self.bar.hide_k = 0.0
                out = self.layout(slot)
                self.bar.hide_k = 1.0
                L = self.layout(slot)
                bx, by, bw, bh = L['bar']
                self.assertEqual(sorted((bw, bh)), [round(4 * 1.5), round(64 * 1.5)])      # 4×64 DIP 的细条
                gap = {'left': bx - work[0], 'right': work[2] - (bx + bw), 'top': by - work[1], 'bottom': work[3] - (by + bh)}[edge]
                self.assertLessEqual(gap, round(3 * 1.5))                                    # 贴着屏幕边
                self.assertTrue(contains((work[0], work[1], work[2] - work[0], work[3] - work[1]), L['win']))   # 不会冒到旁边那块屏幕上
                self.assertLess(L['win'][2] * L['win'][3], out['win'][2] * out['win'][3])
                px, py, pw, ph = L['pill']                                                   # 胶囊整个收到屏幕外
                self.assertFalse(contains((work[0], work[1], work[2] - work[0], work[3] - work[1]), (px, py, pw, ph)))

    def test_slider_preview_unfolds_an_auto_hidden_capsule_for_the_hold(self):
        b = self.bar
        b.slot, b.autohide, b.visible, b.tucked = {'edge': 'right'}, True, False, True
        b.press = None
        b.last_tick, b.away, b.preview_until = 100, 90, 100 + widget.PREVIEW_HOLD
        b.track(101, b.info['S'], True)
        self.assertFalse(b.tucked)
        b.track(b.preview_until, b.info['S'], True)
        self.assertTrue(b.tucked)

    def test_native_slot_uses_the_saved_monitor(self):
        mon = {'work': (1920, 0, 3840, 1040), 'monitor': r'\\.\DISPLAY2', 'scale': 1.5}
        for edge in widget.EDGES:
            self.bar.position, self.bar.monitor, self.bar.anchor = edge, r'\\.\DISPLAY2', .25
            with patch.object(widget.u32, 'FindWindowW', return_value=50), patch.object(widget, 'saved_monitor', return_value=mon) as pick:
                self.assertEqual(self.bar.find_slot(), dict(mon, edge=edge, y=.25))
                pick.assert_called_once_with(50, r'\\.\DISPLAY2')

    def test_taskbar_strip_fits_the_free_slot_or_steps_aside(self):
        slot = {'left': 200, 'right': 1100, 'top': 1000, 'h': 48, 'scale': 1}
        L = self.layout(slot)
        px, py, pw, ph = L['pill']
        self.assertTrue(slot['left'] <= px and px + pw <= slot['right'])
        self.assertTrue(slot['top'] <= py and py + ph <= slot['top'] + slot['h'])      # 在任务栏里，竖直居中
        self.assertEqual(len({c[1] for c in L['cells']}), 1)                             # 横排
        self.assertEqual([c[0] for c in L['cells']], sorted(c[0] for c in L['cells']))
        self.assertLess(L['card'][1] + L['card'][3], slot['top'])        # 卡片在任务栏上方
        self.assertLessEqual(L['win'][1] + L['win'][3], py + ph)          # 不压住任务栏上胶囊以外的地方
        self.assertIsNone(self.layout(dict(slot, right=260)))

    def test_size_and_member_gap_work_at_both_docks_and_never_cross_the_taskbar_slot(self):
        b = self.bar
        base = dict(left=60, right=760, top=700, h=36, scale=1, work=(0, 0, 1000, 700))
        for edge in ('right', None):
            slot = dict(base, edge=edge)
            b.gap = 100
            marks = []
            for size in (60, 100, 140):
                b.size = size
                L = self.layout(slot)
                marks.append(L['m']['mark'])
                if edge is None:
                    self.assertTrue(contains((60, 700, 700, 36), L['pill']))
            self.assertLess(marks[0], marks[1])
            self.assertLess(marks[1], marks[2])
            b.size = 100
            for gap in (60, 100, 160):
                b.gap = gap
                L = self.layout(slot)
                if edge:
                    actual = L['cells'][1][1] - L['cells'][0][1] - L['m']['mark']
                else:
                    x, _, width, _ = L['texts'][0]
                    actual = L['cells'][1][0] - x - width
                self.assertEqual(actual, gap // 10)
                self.assertEqual(L['m']['lgap'], 0 if edge else 5)       # 贴边只留图标（v4.10.4），图标和字之间的空也不留
                self.assertEqual(L['m']['compact'], bool(edge))
        for height in range(14, 43):
            b.size = 140
            for dpi in (1, 1.5, 2):
                L = self.layout(dict(base, scale=dpi, h=height, right=240))
                self.assertTrue(L['edge'] or contains((60, 700, 180, height), L['pill']))

    def test_left_aligned_taskbar_only_uses_measured_space_between_buttons_and_tray(self):
        b = self.bar
        b.position, b.anchor, b.hwnd = 'taskbar', .5, 42
        mon = {'screen': (0, 0, 1600, 900), 'work': (0, 0, 1600, 850), 'scale': 1}
        handles = {'TrayNotifyWnd': 2, 'ReBarWindow32': 3, 'MSTaskSwWClass': 4}
        rects = {1: (0, 850, 1600, 900), 2: (1450, 850, 1600, 900), 4: (0, 850, 1340, 900)}
        with (patch.object(widget, 'u32') as native, patch.object(widget, 'monitor_info', return_value=mon),
              patch.object(widget, 'rect_of', side_effect=rects.get), patch.object(widget, 'reg_dword', return_value=0)):
            native.FindWindowW.return_value = 1
            native.FindWindowExW.side_effect = lambda parent, child, cls, title: handles.get(cls)
            slot = b.find_slot()
            self.assertGreater(slot['left'], 1340)
            self.assertLess(slot['right'], 1450)
            del handles['MSTaskSwWClass']
            self.assertEqual(b.find_slot()['edge'], 'bottom')

    def test_idle_worker_polls_data_and_scans_changed_assets_on_independent_deadlines(self):
        b = self.bar
        for busy, poll_count in ((False, 8), (True, 62)):
            t, sleeps = [0], []
            b.exiting = b.refresh_req = b.assets_dirty = False
            b.info = {'running': [1] if busy else []}
            b.position, b.gap, b.size = 'right', 100, 100
            with tempfile.TemporaryDirectory() as tmp:
                cfg, placement = Path(tmp, 'config.json'), Path(tmp, 'position.json')
                def settings(gap):
                    values = {'taskbar': 'always', 'widget_position': 'right', 'taskbar_gap': gap}
                    path = placement if busy else cfg
                    path.write_text(json.dumps(values if busy else {'panel': values}))
                    os.utime(path, ns=(1_780_000_000_000_000_000 + gap*10000,)*2)
                settings(100)
                def sleep(delay):
                    sleeps.append(delay)
                    t[0] += delay
                    if t[0] == 2:
                        settings(160)
                    if t[0] >= 62:
                        b.exiting = True
                with (patch.object(widget, 'CFG_FILE', str(cfg)), patch.object(widget, 'PREVIEW', busy),
                      patch.object(widget, 'PLACE_FILE', str(placement) if busy else None), patch.object(b, 'find_slot'),
                      patch.object(b, 'apply_look'), patch.object(b, 'asset_sig', side_effect=[1, 2]) as scan,
                      patch.object(b, 'poll_data') as poll, patch.object(widget.time, 'monotonic', side_effect=lambda: t[0]),
                      patch.object(widget.time, 'sleep', side_effect=sleep)):
                    b.worker()
                self.assertEqual((len(sleeps), scan.call_count, poll.call_count), (62, 2, poll_count))
                self.assertTrue(b.assets_dirty)
                self.assertEqual((b.gap, b.preview_until), (160, 2 + widget.PREVIEW_HOLD))

    def test_visible_top_and_side_taskbars_use_the_same_work_area_but_hidden_trays_stay_hidden(self):
        self.bar.position, self.bar.anchor = 'taskbar', .75
        screen = (-1280, 0, 0, 960)
        for rect, work, edge in (
                ((-1280, 0, 0, 50), (-1280, 50, 0, 960), 'top'),
                ((-1280, 0, -1220, 960), (-1220, 0, 0, 960), 'left'),
                ((-60, 0, 0, 960), (-1280, 0, -60, 960), 'right'),
                ((-2, 0, 58, 960), screen, None)):
            mon = dict(work=work, screen=screen, monitor='SECOND', scale=1.5)
            with self.subTest(edge=edge), patch.object(widget.u32, 'FindWindowW', return_value=42), \
                    patch.object(widget.u32, 'IsWindowVisible', return_value=1), patch.object(widget, 'rect_of', return_value=rect), \
                    patch.object(widget, 'monitor_info', return_value=mon):
                slot = self.bar.find_slot()
                self.assertEqual(slot, dict(mon, edge=edge, y=.75) if edge else None)

    def test_crowded_taskbar_recovers_without_changing_its_saved_position(self):
        self.bar.position = 'taskbar'
        self.bar.info['agents'] = tuple(widget.MEMBERS)[:8]
        slot = dict(left=-400, right=-300, top=960, h=60, work=(-1280, 0, 0, 960), scale=1.5)
        L = self.layout(slot)
        self.assertEqual(L['edge'], 'bottom')
        self.assertTrue(contains((-1280, 0, 1280, 960), L['pill']))
        self.assertEqual((len(L['cells']), self.bar.position), (8, 'taskbar'))
        expanded = self.layout(dict(slot, left=-1200))
        self.assertIsNone(expanded['edge'])
        self.assertGreaterEqual(expanded['pill'][1], slot['top'])

    def test_dense_card_preserves_active_job_and_fits_the_short_monitor(self):
        job = dict(id='current', state='running')
        self.bar.info.update(agents=tuple(widget.MEMBERS)[:8], running=[job], recent=[dict(id='old')])
        L = self.layout(dict(edge='right', work=(0, 0, 1366, 700), scale=1.5, y=.5))
        self.assertEqual(L['card_sec']['current'], job)
        self.assertEqual(L['card_sec']['recent'], [])
        self.assertTrue(contains((0, 0, 1366, 700), L['card']))

    def test_switching_edges_keeps_secondary_monitor_geometry_and_dpi(self):
        mon = dict(edge='right', work=(1920, -200, 4480, 1200), screen=(1920, -200, 4480, 1240), monitor='SECOND', scale=2)
        self.bar.slot, self.bar.anchor = mon, .75
        with patch.object(widget, 'save_placement'), patch.object(widget, 'saved_monitor', side_effect=AssertionError):
            self.bar.set_position('top')
        self.assertEqual(self.bar.slot, dict(mon, edge='top', y=.75))

    def test_fullscreen_only_silences_the_covered_monitor_except_presentation_mode(self):
        left = dict(screen=(-1280, 0, 0, 960))
        right = dict(screen=(0, 0, 1920, 1080))
        with patch.object(widget.u32, 'GetForegroundWindow', return_value=33), patch.object(widget, 'rect_of', return_value=left['screen']):
            for state in (2, 3):
                self.assertTrue(widget.fullscreen_on_slot(state, left))
                self.assertFalse(widget.fullscreen_on_slot(state, right))
            self.assertTrue(widget.fullscreen_on_slot(4, right))
            self.assertFalse(widget.fullscreen_on_slot(1, left))

    def test_card_frame_failure_releases_both_native_handles(self):
        self.bar.card, self.bar.refreshed_at = 1, 0
        self.bar.gfx = widget.VP(99)
        L = dict(card=(1, 2, 20, 50), card_sc=1)
        native = Mock()
        def handle(value):
            def create(*args):
                args[-1]._obj.value = value
                return 0
            return create
        native.GdipCreateBitmapFromScan0.side_effect = handle(31)
        native.GdipGetImageGraphicsContext.side_effect = handle(32)
        with patch.object(widget, 'gdip', native), patch.object(self.bar, 'card_frame', side_effect=RuntimeError('frame')):
            for reuse in (False, True):
                if reuse:
                    sh = round(widget.SHADOW)
                    self.bar.card_cache = ((), 20 + 2 * sh, 50 + 2 * sh, widget.VP(31), widget.VP(32), [])
                with self.assertRaisesRegex(RuntimeError, 'frame'):
                    self.bar.draw_card(L, {}, {'light': True}, 500, 0, 0)
                self.assertEqual(self.bar.gfx.value, 99)
                self.assertNotIn('card_cache', self.bar.__dict__)
                freed = native.mock_calls[-2:]
                self.assertEqual([(call[0], call.args[0].value) for call in freed],
                                 [('GdipDeleteGraphics', 32), ('GdipDisposeImage', 31)])

    def test_unrepresentable_quota_reset_has_a_localized_label(self):
        with patch.object(widget, 'LANG', 'zh'):
            for lang in widget.LANGS:
                widget.set_lang(lang)
                for ts in (1_800_000_000_000, float('nan'), float('inf')):
                    self.assertEqual(widget.reset_text(ts, 1_800_000_000), widget.TEXT[lang]['reset.unknown'])

    def test_startup_uses_per_icon_fallback_with_an_empty_asset_directory(self):
        with tempfile.TemporaryDirectory() as root, patch.object(widget, 'ASSET_DIR', root), \
                patch.object(widget, 'load_mode', return_value='always'), patch.object(widget.k32, 'CreateMutexW'), \
                patch.object(widget.ctypes, 'get_last_error', return_value=0), patch.object(widget.u32, 'SetProcessDpiAwarenessContext'), \
                patch.object(widget.gdip, 'GdiplusStartup', return_value=0), patch.object(widget, 'Bar') as bar:
            self.assertEqual(widget.main(), 0)
            bar.return_value.run.assert_called_once()


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class WidgetDataTests(unittest.TestCase):
    def test_preview_ready_receipt_lives_only_as_long_as_its_window(self):
        service = dict(service='white-house-preview', version='current', data='root-A')
        identity, suffix = widget.preview_widget_identity(19324, service)
        for port, other in ((19325, service), (19324, dict(service, version='next')), (19324, dict(service, data='root-B'))):
            self.assertNotEqual(widget.preview_widget_identity(port, other)[1], suffix)
        hwnd = 4242
        token = widget.ctypes.c_size_t()
        startup = widget.GdiplusStartupInput(1, None, False, False)
        self.assertEqual(widget.gdip.GdiplusStartup(widget.ctypes.byref(token), widget.ctypes.byref(startup), None), 0)
        bar = widget.Bar(offscreen=True)
        bar.slot, bar.hwnd = True, None
        bar.proc = widget.WNDPROC(lambda *_: 0)
        with tempfile.TemporaryDirectory() as root:
            receipt = Path(root, 'workspace', f'小窗预览-{suffix}.json')
            def read_receipt(*_):
                fields = json.loads(receipt.read_bytes())
                self.assertEqual(fields['pid'], os.getpid())
                self.assertEqual(fields['identity'], identity)
                self.assertEqual(bar.hwnd, hwnd)
                return 0
            with (patch.object(widget, 'PREVIEW', True), patch.object(widget, 'WIDGET_IDENTITY', identity, create=True),
                  patch.object(widget, 'STATE_FILE', str(receipt)),
                  patch.object(widget.u32, 'RegisterClassExW'), patch.object(widget.u32, 'FindWindowW', return_value=hwnd),
                  patch.object(widget.u32, 'CreateWindowExW', return_value=hwnd), patch.object(widget.u32, 'GetMessageW', side_effect=read_receipt),
                  patch.object(bar, 'pace')):
                bar.run()
            self.assertFalse(receipt.exists())

    def test_panel_navigation_publishes_off_the_window_thread_and_checks_the_actual_target(self):
        bar = widget.Bar.__new__(widget.Bar)
        bar.hwnd = 42
        started, release, posted = threading.Event(), threading.Event(), threading.Event()
        replies = []
        def publish(where):
            started.set()
            self.assertTrue(release.wait(5))
        def post(hwnd, message, ok, lp):
            replies.append((hwnd, message, ok, lp))
            posted.set()
        with (patch.object(widget, 'PREVIEW', False), patch.object(widget.time, 'time', return_value=1000),
              patch.object(widget.council, 'panel_url', return_value='http://fixture') as service,
              patch.object(widget.council, 'reuse_panel_window', return_value=True) as focus,
              patch.object(widget.council, 'request_nav', side_effect=publish) as nav,
              patch.object(widget, 'read_panel_source', side_effect=[
                  ({'nav': {'hash': '#job=B&src=click', 'ts': 998}}, False),
                  ({'nav': {'hash': '#job=C&src=click', 'ts': 1000}}, False)]),
              patch.object(widget.u32, 'PostMessageW', side_effect=post),
              patch.object(bar, 'show_feedback') as failed, patch.object(bar, 'await_receipt') as receipt):
            try:
                bar.open_panel('#job=B', clicked=True)
                self.assertTrue(started.wait(5))
                bar.open_panel('#job=C', clicked=True)
                self.assertEqual(nav.call_count, 1)
            finally:
                release.set()
            self.assertTrue(posted.wait(5))
            posted.clear()
            bar.wndproc(*replies.pop(0))
            failed.assert_called_once_with('open.failed')
            receipt.assert_not_called()
            self.assertTrue(posted.wait(5))
            bar.wndproc(*replies.pop(0))
            self.assertEqual(nav.call_args_list[-1].args, ('#job=C&src=click',))
            receipt.assert_called_once_with('C')
            self.assertEqual(focus.call_count, 2)
            self.assertEqual(service.call_count, 2)
            service.assert_called_with(start=True)

    def test_broken_preferences_keep_polling_tasks_and_monitor_through_clock_rollback(self):
        bar = widget.Bar.__new__(widget.Bar)
        bar.info = {'running': []}
        bar.exiting = bar.refresh_req = False
        bar.size, bar.position, bar.drag_slot = 100, 'right', None
        tick = [1, 5000]
        reads, placements, errors = [], [], []
        def step(delay):
            errors.append(bar.card_feedback(tick[0]))
            tick[0] += 2
            tick[1] -= 150
            if len(errors) == 6:
                bar.exiting = True
        with tempfile.TemporaryDirectory() as root:
            cfg = Path(root, 'config.json')
            cfg.write_text('{', encoding='utf-8')
            def locate():
                placements.append(tick[0])
                if len(placements) == 4:
                    cfg.write_text('{"panel":{"taskbar":"always"}}', encoding='utf-8')
                return {'edge': 'right'}
            with (patch.object(widget, 'CFG_FILE', str(cfg)), patch.object(widget, 'PLACE_FILE', None),
                  patch.object(bar, 'asset_sig', return_value=0), patch.object(bar, 'apply_look'),
                  patch.object(bar, 'find_slot', side_effect=locate), patch.object(widget, 'fullscreen_on_slot', return_value=False),
                  patch.object(bar, 'poll_data', side_effect=lambda wall, refresh, elapsed: reads.append((wall, elapsed))),
                  patch.object(widget.time, 'monotonic', side_effect=lambda: tick[0]),
                  patch.object(widget.time, 'time', side_effect=lambda: tick[1]), patch.object(widget.time, 'sleep', side_effect=step)):
                bar.worker()
        self.assertEqual(reads, [(5000, 1), (4400, 9)])
        self.assertEqual(placements, [1, 3, 5, 7, 9, 11])
        self.assertEqual(errors, [widget.tr('config.failed')] * 4 + [None, None])
        self.assertEqual((bar.slot['edge'], bar.mode), ('right', 'always'))
        self.assertFalse(bar.info.get('data_error'))

    def test_preview_session_retries_a_growing_windows_listener_table(self):
        import ctypes
        def fill(table, size, *_):
            if table is None:
                size._obj.value = 4
                return 122
            if len(table) == 4:
                size._obj.value = 28
                return 122
            words = (widget.W.DWORD * 7).from_buffer(table)
            words[:] = [1, 2, 0x0100007F, socket.htons(19422), 0, 0, 123]
            return 0
        with (patch.object(widget, 'preview_port', return_value=19422),
              patch.object(ctypes.windll.iphlpapi, 'GetExtendedTcpTable', side_effect=fill) as read,
              patch.object(widget.council, 'pid_birth', side_effect=['created', None])):
            self.assertEqual(widget.preview_session(), (123, 'created'))
            self.assertIsNone(widget.preview_session())
            self.assertEqual(read.call_count, 6)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            with patch.object(widget, 'preview_port', return_value=listener.getsockname()[1]):
                deadline = time.monotonic() + 5
                while True:
                    session = widget.preview_session()
                    if session or time.monotonic() >= deadline:
                        break
                    time.sleep(.02)
                self.assertEqual(session, (os.getpid(), widget.council.pid_birth(os.getpid())))

    def test_topic_scan_and_demo_timeline_use_elapsed_time(self):
        topics = {}
        with patch.object(widget, 'PREVIEW', False), patch.object(widget.os, 'scandir') as scan:
            for wall, elapsed in ((1000, 1), (800, 2), (805, 7), (807, 9)):
                self.assertEqual(widget.read_live({}, wall, topics, elapsed), {})
            self.assertEqual(scan.call_count, 2)
        bar = widget.Bar.__new__(widget.Bar)
        bar.exiting = False
        stages = []
        def snapshot(start, now):
            stages.append((now, now - start))
            bar.exiting = len(stages) == 2
            return {}
        with (patch.object(widget, 'demo_snapshot', side_effect=snapshot), patch.object(bar, 'find_slot'),
              patch.object(widget.time, 'time', side_effect=[1000, 800]), patch.object(widget.time, 'sleep'),
              patch.object(widget.time, 'monotonic', side_effect=[10, 11, 12])):
            bar.flow_demo_worker()
        self.assertEqual(stages, [(1000, 1), (800, 2)])

    def test_quota_reads_the_tightest_valid_window_and_ignores_stale_readings(self):
        now = 1_800_000_000
        d = {'codex_quota': {'used': 45, 'resets_at': now + 3600, 'five_hour': {'used': 70, 'resets_at': now + 60}},
             'claude_live': {'fetched_ts': now - 60, 'five_hour': {'used': 9, 'resets_at': '2027-01-01T00:00:00+00:00'}, 'seven_day': {'used': 38}},
             'antigravity': {'running': True, 'model_left': 0.981}}
        self.assertEqual(widget.quota_left(d, now), {'codex': 30, 'claude': 62, 'antigravity': 98})
        d['codex_quota']['five_hour']['resets_at'] = now - 1           # 已经重置的窗口不算
        d['claude_live']['fetched_ts'] = now - 3600                    # 一小时前的读数改用桌面端采样
        d['claude_quota'] = {'used_5h': 0, 'used_7d': 40}
        d['antigravity'] = {'running': False}
        self.assertEqual(widget.quota_left(d, now), {'codex': 55, 'claude': 60, 'antigravity': 'off'})
        self.assertEqual(widget.quota_left({}, now), {'codex': None, 'claude': None, 'antigravity': None})

    def test_stuck_antigravity_is_not_reported_as_closed(self):
        for lang in ('zh', 'en', 'ko'):
            with patch.object(widget, 'LANG', lang):
                closed = widget.backend_status({'antigravity': {'running': False}})['antigravity']
                stuck = widget.backend_status({'antigravity': {'running': False, 'stuck': True}})['antigravity']
                self.assertEqual((closed, stuck), (widget.tr('avail.antigravity'), widget.tr('avail.ag_stuck')))
                self.assertNotEqual(widget.tr('peek.app_off'), widget.tr('peek.app_stuck'))

    def test_quota_windows_give_each_ring_its_segments(self):
        now = 1_800_000_000
        d = {'codex_quota': {'used': 45, 'resets_at': now + 3600, 'five_hour': {'used': 70, 'resets_at': now + 60}},
             'claude_live': {'fetched_ts': now - 60, 'five_hour': {'used': 9, 'resets_at': now + 600}, 'seven_day': {'used': 38}},
             'antigravity': {'running': True, 'model_left': 0.981, 'model_reset': '2027-02-01T00:00:00Z', 'weekly': 0.5}}
        W = widget.quota_windows(d, now)
        self.assertEqual([(w['short'], w['used']) for w in W['claude']], [('5h', 9), ('周', 38)])     # Claude：5 小时、本周
        self.assertEqual([(w['short'], w['used']) for w in W['codex']], [('5h', 70), ('周', 45)])     # Codex：5 小时、本周
        self.assertEqual([(w['short'], w['used']) for w in W['antigravity']], [('模型', 2)])         # Antigravity：当前模型一段
        self.assertEqual(W['codex'][1]['reset'], now + 3600)
        d['codex_quota']['five_hour']['resets_at'] = now - 1
        d['antigravity'] = {'running': False, 'model_left': 0.5}
        W = widget.quota_windows(d, now)
        self.assertIsNone(W['codex'][0]['used'])                       # 重置了、等新采样：灰色
        self.assertIsNone(W['antigravity'][0]['used'])                 # 应用没开：没有读数
        self.assertEqual(widget.backend_status(d), {'antigravity': 'Antigravity 应用没有打开'})
        self.assertIn('claude', widget.backend_status({'claude_logged_in': False}))

    def test_usage_colours_follow_the_thresholds(self):
        self.assertEqual([widget.level(v) for v in (0, 69, 70, 89, 90, 100, None)], ['ok', 'ok', 'warn', 'warn', 'bad', 'bad', None])
        bar = widget.Bar.__new__(widget.Bar)
        bar.info = {'wins': {'claude': [widget._win('5h', '5 小时', 12, None), widget._win('周', '本周', 79, None)],
                             'codex': [widget._win('5h', '5 小时', None, None), widget._win('周', '本周', None, None)]}}
        self.assertEqual(bar.strip_label('claude'), ('79%', 'warn'))   # 胶囊上写用得最多的那个窗口
        self.assertEqual(bar.strip_label('codex'), ('--', None))
        self.assertEqual(bar.strip_label('antigravity'), ('--', None))

    def test_ease_is_the_agent_hud_curve(self):
        self.assertEqual((widget.ease(0), widget.ease(1)), (0.0, 1.0))
        self.assertAlmostEqual(widget.ease(0.5), 0.9, delta=0.05)     # cubic-bezier(.2,.8,.2,1)：前半段就走完九成
        t = widget.Tween(0.0)
        t.to(1.0, 10.0)
        self.assertLess(t.value(10.1), 1.0)
        self.assertEqual(t.value(10.0 + widget.MOTION), 1.0)

    def test_job_line_names_the_phase(self):
        now = time.time()
        started = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now - 125))
        ask = {'kind': 'ask', 'state': 'running', 'engines': ['claude'], 'origin': {'app': 'Codex'}, 'started': started}
        self.assertEqual(widget.job_line(ask, now), 'Codex 问 Claude · 2:05')
        deb = {'kind': 'debate', 'state': 'running', 'engines': ['claude', 'codex'], 'started': started}
        for progress, phase in (('第 0 轮作答', '开场陈述'), ('第 2 轮质询', '交叉质询 第 2 轮'), ('主持人总结', '主持总结')):
            self.assertEqual(widget.job_line(dict(deb, progress=progress), now), f'{phase} · 2:05')
        self.assertEqual(widget.job_line(dict(deb, progress='核验文献 3/9'), now), '核验文献 3/9')
        self.assertTrue(widget.job_line(dict(ask, state='queued'), now).startswith('排队中'))

    def test_stage_words_match_the_panel(self):
        say = {}
        S, _, _ = widget.stage({'jobs': [{'id': 'a', 'kind': 'debate', 'state': 'done', 'engines': ['claude', 'codex']}]}, say)
        self.assertEqual(S, {'claude': 'idle', 'codex': 'idle', 'antigravity': 'idle'})
        with patch.object(widget, 'current_job', side_effect=lambda j: j):
            S, running, _ = widget.stage({'jobs': [{'id': 'b', 'kind': 'debate', 'state': 'running', 'engines': ['claude', 'codex'],
                                                    'moderator_engine': 'antigravity', 'progress': '第 2 轮质询'}]}, say)
        self.assertEqual((S['claude'], S['antigravity']), ('think', 'wait'))
        self.assertEqual((say['claude'], say['antigravity']), ('第 2 轮质询', '等候主持'))


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class WidgetLiveTimelineTests(unittest.TestCase):
    @staticmethod
    def event(n, kind, sender, target, at, label=''):
        return {'id': f'job:{n}', 'k': kind, 'from': sender, 'to': target, 't': at, 'l': label}

    def test_late_receipt_uses_its_own_time_even_with_a_stale_live_copy(self):
        for delay in (30, 660):
            with self.subTest(delay=delay):
                ended = 1000 - delay
                answer = self.event(1, 'answer', 'claude', 'codex', ended)
                fetched = self.event(2, 'fetched', 'claude', 'codex', 1000)
                old = dict(id='job', kind='ask', state='done', engines=['claude'],
                           finished=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ended)), flow=[answer, fetched])
                info = dict(running=[], outcomes={'job': old}, recent=[],
                            live={'job': {'flow': [answer]}} if delay == 30 else {})
                widget.merge_live_roles(info, 1001)
                b = widget.Bar.__new__(widget.Bar)
                b.info, b.live_activity = info, widget.LiveActivity()
                flows = b.live_activity.update(info['live'], [], 1001)
                self.assertEqual(flows, [answer, fetched])
                self.assertEqual(b.card_sections()['timeline'][-1][1:3], ('fetched', 'codex'))
                self.assertEqual(widget.timeline_sources(dict(info, live={}), 1021), {})

    def test_ask_roles_and_failed_speaker_follow_flow_then_panel_fallback(self):
        ask = dict(id='job', state='running', kind='ask', engines=['claude'],
                   source='面板', origin={'app': 'Codex'})
        live_ask = self.event(1, 'ask', 'antigravity', 'claude', 1000)
        info = dict(running=[ask], outcomes={}, live={'job': {'flow': [live_ask]}})
        widget.merge_live_roles(info, 1000)
        self.assertEqual(info['S'], {'antigravity': 'wait', 'claude': 'run', 'codex': 'idle'})
        self.assertIn(widget.name_of('antigravity'), widget.job_line(info['running'][0], 1000))
        self.assertEqual(widget.active_states([ask], widget.ENGINES, {})['codex'], 'idle')
        for lang, name in zip(('zh', 'en', 'ko'), ('用户', 'User', '사용자')):
            with patch.object(widget, 'LANG', lang):
                self.assertIn(name, widget.job_line(ask, 1000))
        failed = dict(kind='debate', moderator_engine='codex', state='error',
                      flow=[self.event(2, 'error', 'claude', 'user', 1001)])
        self.assertEqual(widget.result_author(failed), 'claude')
        self.assertEqual(widget.lead_engine(failed), 'claude')
        answered = dict(ask, state='done', flow=[self.event(2, 'answer', 'other', 'user', 1001)])
        self.assertEqual(widget.result_author(answered), 'other')

    def test_submitted_seat_stops_until_reassigned_and_other_task_can_keep_it_busy(self):
        debate = dict(id='job', state='running', kind='debate', engines=['claude', 'codex'],
                      moderator_engine='antigravity', progress='第 1 轮质询')
        flows = [self.event(1, 'assign', 'antigravity', 'claude', 1000),
                 self.event(2, 'assign', 'antigravity', 'codex', 1000),
                 self.event(3, 'statement', 'claude', 'antigravity', 1001)]
        info = dict(running=[debate], outcomes={}, live={'job': {'flow': flows}})
        widget.merge_live_roles(info, 1001)
        self.assertEqual((info['S']['claude'], info['S']['codex']), ('idle', 'think'))
        ask = dict(id='another', state='running', kind='ask', engines=['claude'])
        self.assertEqual(widget.active_states(info['running'] + [ask], widget.ENGINES, {})['claude'], 'run')
        info['live']['job']['flow'] = [*flows, self.event(4, 'assign', 'antigravity', 'claude', 1002)]
        widget.merge_live_roles(info, 1002)
        self.assertEqual(info['S']['claude'], 'think')
        double = dict(debate, engines=['claude', 'claude'], flow=[flows[0], dict(flows[0], id='job:2'), flows[2]])
        self.assertEqual(widget.awaiting_statements(double), ['claude'])

    def test_same_activity_replaces_only_its_seats_label_and_flow_keeps_its_detail(self):
        activity = widget.LiveActivity()
        acts = {seat: dict(e='claude', k='read', t=1000, since=1000, l='common.md') for seat in 'ab'}
        ask = self.event(1, 'ask', 'codex', 'claude', 999, '题名')
        data = {'job': {'act': acts, 'flow': [ask]}}
        activity.update(data, [], 1000)
        acts['b'].update(l='next.md', t=1005)
        error = self.event(2, 'error', 'claude', 'codex', 1005, '错误摘要')
        data['job']['flow'].append(error)
        activity.update(data, [], 1005)
        rows = activity.rows['job']
        self.assertEqual([r[4] for r in rows], ['题名', 'common.md', 'next.md', '错误摘要'])
        renderer = Mock()
        renderer.ident.return_value = 0xff305070
        renderer.measure.return_value = 24
        renderer.member.return_value = {'name': 'Claude'}
        for row in (rows[0], rows[-1]):
            widget.Bar.timeline_row(renderer, row, 0, 0, 400, 1, widget.THEMES['light'], 1)
            self.assertIn(row[4], renderer.text.call_args.args[0])

    def test_recent_independent_handoffs_have_their_own_card_rows(self):
        b = widget.Bar.__new__(widget.Bar)
        job = dict(id='job', state='running')
        b.info = dict(running=[job], recent=[])
        b.live_activity = widget.LiveActivity()
        one = self.event(1, 'handoff', 'codex', 'claude', 999)
        two = self.event(2, 'return', 'claude', 'codex', 1000)
        data = {'topic-a': {'flow': [one]}, 'topic-b': {'flow': [two]}}
        b.live_activity.update(data, [job], 1000)
        sec = b.card_sections()
        self.assertIs(sec['current'], job)
        self.assertEqual([r[1] for r in sec['topics']], ['handoff', 'return'])
        self.assertEqual(sec['timeline'], ())
        b.live_activity.update({}, [], 1030)
        self.assertEqual(len(b.card_sections()['topics']), 2)
        b.live_activity.update({}, [], 1601)
        self.assertFalse(b.card_sections()['topics'])

    def test_future_tolerance_applies_to_flows_activity_and_clock_rollback(self):
        a = widget.LiveActivity()
        valid = self.event(1, 'ask', 'user', 'claude', 1005)
        future = self.event(2, 'error', 'claude', 'user', 1005.01)
        data = {'job': {'flow': [valid, future], 'act': {
            'a': dict(e='claude', k='read', t=1005, since=1111),
            'b': dict(e='codex', k='edit', t=1005.01)}}}
        self.assertEqual(a.update(data, [{'state': 'running', 'id': 'job'}], 1000), [valid])
        self.assertEqual(a.current(1000), {'claude': 'read'})
        self.assertEqual(a.current(999), {})
        self.assertEqual([r[0] for r in a.rows['job']], [1005, 1005])
        self.assertEqual(a.update(data, [], 999), [])
        self.assertEqual(a.rows['job'], [])


if __name__ == '__main__':
    unittest.main()
