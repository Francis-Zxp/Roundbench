"""v4.10.4 贴边时降低存在感：只留图标和额度环、胶囊后面垫一层系统毛玻璃。离屏，不建真窗口。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class GlassPlacement(unittest.TestCase):
    def bar(self, alpha=1.0, available=True):
        bar = widget.Bar.__new__(widget.Bar)
        bar.hwnd, bar.alpha = 123, alpha
        bar.glass = Mock(available=Mock(return_value=available))
        return bar

    def L(self, pill, edge='right', work=(0, 0, 1920, 1040)):
        return {'edge': edge, 'pill': pill, 'work': work}

    def test_only_a_docked_and_visible_capsule_gets_glass(self):
        self.assertEqual(self.bar().glass_rect(self.L((1880, 400, 32, 120)), 0), (1880, 400, 32, 120))
        self.assertIsNone(self.bar().glass_rect(self.L((900, 1000, 200, 30), edge=None), 0))       # 任务栏上不用
        self.assertIsNone(self.bar(alpha=.3).glass_rect(self.L((1880, 400, 32, 120)), 0))          # 淡入淡出到一半不出来
        self.assertIsNone(self.bar(available=False).glass_rect(self.L((1880, 400, 32, 120)), 0))   # 关了透明效果 / Windows 10
        bar = self.bar()
        bar.hwnd = None                                                                             # 离屏画没有窗口
        self.assertIsNone(bar.glass_rect(self.L((1880, 400, 32, 120)), 0))

    def test_glass_is_cut_where_auto_hide_slides_the_capsule_off_this_screen(self):
        self.assertEqual(self.bar().glass_rect(self.L((1900, 400, 32, 120)), 0), (1900, 400, 20, 120))   # 滑出去一半：只留屏幕里的部分
        self.assertIsNone(self.bar().glass_rect(self.L((1918, 400, 32, 120)), 0))                         # 只剩两像素：不留一道模糊的细边

    def test_glass_needs_windows_11_and_transparency_effects(self):
        glass = widget.Glass()
        with patch.object(widget.sys, 'getwindowsversion', return_value=SimpleNamespace(build=26100)), \
                patch.object(widget, 'reg_dword', return_value=0):
            self.assertFalse(glass.available(100.0))
        glass = widget.Glass()
        with patch.object(widget.sys, 'getwindowsversion', return_value=SimpleNamespace(build=19045)), \
                patch.object(widget, 'reg_dword', return_value=1):
            self.assertFalse(glass.available(100.0))
        glass = widget.Glass()
        with patch.object(widget.sys, 'getwindowsversion', return_value=SimpleNamespace(build=26100)), \
                patch.object(widget, 'reg_dword', return_value=1) as reg:
            self.assertTrue(glass.available(100.0))
            self.assertTrue(glass.available(101.0))
            self.assertEqual(reg.call_count, 1)                    # 两秒内不重复读注册表
        glass.failed = True
        self.assertFalse(glass.available(200.0))

    def test_tint_keeps_the_theme_colour_for_when_blur_is_unavailable(self):
        glass = widget.Glass()
        glass.hwnd = 1
        seen = []

        def capture(hwnd, ref):                     # 结构体只在调用期间有效：当场读出来
            data = ref._obj
            accent = widget.ctypes.cast(data.data, widget.ctypes.POINTER(widget.AccentPolicy)).contents
            seen.append((data.attribute, accent.state, accent.color))
            return 1

        with patch.object(widget.u32, 'SetWindowCompositionAttribute', side_effect=capture) as call:
            self.assertTrue(glass.tint(0x99F5F5F7))
            self.assertEqual(seen, [(19, 4, 0x01F7F5F5)])        # WCA_ACCENT_POLICY；亚克力；ABGR，只留 1/255 的底色
            glass.tint(0x99F5F5F7)
            self.assertEqual(call.call_count, 1)                  # 颜色没变不重设

    def test_a_glass_window_that_cannot_round_its_corners_is_given_up(self):
        glass = widget.Glass()
        with patch.object(widget.u32, 'RegisterClassExW'), patch.object(widget.u32, 'CreateWindowExW', return_value=77), \
                patch.object(widget.dwmapi, 'DwmSetWindowAttribute', return_value=-2147024809), \
                patch.object(widget.u32, 'DestroyWindow') as destroy:
            self.assertFalse(glass.show((0, 0, 32, 120), 1, 0x73000000, 2))
        destroy.assert_called_once_with(77)
        self.assertTrue(glass.failed)
        self.assertIsNone(glass.hwnd)


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class DockedLook(unittest.TestCase):
    def test_docked_strip_uses_the_system_corner_radius_at_every_scale(self):
        for scale in (1.0, 1.25, 1.5, 2.0):
            bar = widget.Bar.__new__(widget.Bar)
            bar.reset_motion()
            bar.size, bar.gap, bar.toast, bar.results, bar.done_until = 100, 100, None, [], 0
            bar.mode, bar.press, bar.unread = 'auto', None, ()
            bar.info = dict(S={'claude': 'idle'}, running=[], outcomes={}, quota={}, today=0, agents=('claude',),
                            members={'claude': {'id': 'claude', 'name': 'Claude', 'slot': 0}},
                            wins={'claude': [dict(short='5h', name='5h', used=30, reset=None)]})
            bar.measure = lambda word, size, *a: len(word) * size * .6
            L = bar.layout(dict(edge='right', work=(0, 0, 1920, 1040), scale=scale, monitor='m', y=.5), 1000, {'claude': 'idle'}, with_card=False)
            with self.subTest(scale=scale):
                self.assertEqual(L['radius'], round(widget.DOCK_RADIUS * scale))
                self.assertTrue(L['m']['compact'])


if __name__ == '__main__':
    unittest.main()
