"""小窗文字（v4.10.3）：DirectWrite 排字、Direct2D 灰阶抗锯齿，画成字图再贴。离屏画，不建窗口、不读真实数据。"""
import ctypes
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget


def start_gdiplus():
    token = ctypes.c_size_t()
    widget.gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(widget.GdiplusStartupInput(1, None, False, False)), None)


def red_channel(bar, w, h):
    data = widget.BitmapData()
    assert widget.gdip.GdipBitmapLockBits(bar.bmp, ctypes.byref(widget.GpRect(0, 0, w, h)), 1, widget.ARGB, ctypes.byref(data)) == 0
    try:
        raw = ctypes.string_at(data.Scan0, data.Stride * h)
    finally:
        widget.gdip.GdipBitmapUnlockBits(bar.bmp, ctypes.byref(data))
    return raw[2::4]


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class DirectWriteText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start_gdiplus()
        cls.engine = widget.text_engine()

    def setUp(self):
        if not self.engine:
            self.skipTest('这台机器上 DirectWrite 不可用，小窗会用 GDI+')
        self.bar = widget.Bar(offscreen=True)

    def test_the_engine_starts_and_passes_its_vtable_check(self):
        self.assertTrue(self.engine.ok)

    def test_widths_grow_with_size_and_figures_are_tabular(self):
        e = self.engine
        self.assertGreater(e.measure('等待中', 16.5, 'zh', False), e.measure('等待中', 13.5, 'zh', False))
        self.assertAlmostEqual(e.measure('11%', 16.5, 'num', False), e.measure('88%', 16.5, 'num', False), places=3)  # 百分比变了不跳
        self.assertEqual(e.measure('', 16.5, 'zh', False), 0.0)

    def test_text_drawn_in_its_measured_width_keeps_every_character(self):
        for text, face in (('1 小时 17 分后重置', 'ui'), ('Antigravity', 'numb'), ('71%', 'num'), ('검색 중', 'ui'),
                           ('Should the introduction present its evidence earlier?', 'ui')):
            with self.subTest(text=text):
                width = self.bar.measure(text, 16.5, face)
                real, bold = self.bar.pick_face(face, text, False)
                self.assertAlmostEqual(self.engine.sprite(text, 16.5, real, bold, 0xFFFFFF, width)[5], width, places=2)

    def test_long_text_is_cut_with_an_ellipsis_inside_its_box(self):
        bmp, w, h, pad, base, tw, buf = self.engine.sprite('重新核对引言、现场调查与文献中有关自然装配的论证顺序', 16.5, 'zh', False, 0xFFFFFF, 120.0)
        self.assertLessEqual(tw, 120.0)
        self.assertLessEqual(w, 120 + 2 * pad + 1)

    def test_the_baseline_sits_on_a_whole_pixel_row(self):
        bmp, w, h, pad, base, tw, buf = self.engine.sprite('HHH', 16.5, 'en', False, 0xFFFFFF, None)
        self.assertIsInstance(base, int)
        rows = [max(buf.raw[3::4][y * w:(y + 1) * w]) for y in range(h)]
        self.assertGreater(rows[base - 1], 230)       # 「H」的底边整行实心，没有被拆成两行半灰
        self.assertLess(rows[base], 40)

    def test_sprites_are_reused_and_the_cache_stays_within_budget(self):
        e = self.engine
        first = e.sprite('缓存的字', 16.5, 'zh', False, 0x123456, None)
        self.assertIs(e.sprite('缓存的字', 16.5, 'zh', False, 0x123456, None), first)
        with patch.object(widget, 'SPRITE_BUDGET', 200_000):
            for i in range(300):
                e.sprite(f'第 {i} 行字', 16.5, 'zh', False, 0xFFFFFF, None)
            self.assertLessEqual(e.used, 200_000)

    def test_chinese_strokes_are_crisper_than_with_gdiplus(self):
        """横笔多的字（目、重、量、看、查）：半灰像素和实心像素之比，DirectWrite 明显比 GDI+ 小。"""
        bar = self.bar
        bar.ensure_surface(300, 40)

        def blur(engine, ink, paper):
            widget.gdip.GdipGraphicsClear(bar.gfx, paper)
            with patch.object(widget, 'text_engine', return_value=engine):
                bar.text('目重量看查', 4, 0, 290, 40, 16.5, ink)
            values = red_channel(bar, 300, 40)
            if paper != 0xFF000000:
                values = bytes(255 - v for v in values)
            return sum(1 for v in values if 48 <= v < 208) / max(1, sum(1 for v in values if v >= 208))

        for ink, paper in ((0xFFF5F5F7, 0xFF000000), (0xFF1C1C1E, 0xFFF5F5F7)):
            with self.subTest(paper=hex(paper)):
                self.assertLess(blur(self.engine, ink, paper), blur(None, ink, paper) * 0.85)

    def test_text_lands_on_whole_pixels_with_the_colour_alpha(self):
        self.bar.ensure_surface(200, 30)
        with patch.object(self.bar, 'blit') as blit:
            self.bar.text('等待中', 10.3, 0.4, 100, 30, 16.5, 0x80FFFFFF, align=2)
        x, y, w, h, alpha = blit.call_args.args[1:]
        self.assertIsInstance(x, int)
        self.assertIsInstance(y, int)
        self.assertAlmostEqual(alpha, 0x80 / 255)

    def test_gdiplus_still_draws_when_directwrite_is_missing(self):
        self.bar.ensure_surface(200, 30)
        widget.gdip.GdipGraphicsClear(self.bar.gfx, 0xFF000000)
        with patch.object(widget, 'text_engine', return_value=None):
            self.bar.text('等待中', 4, 0, 190, 30, 16.5, 0xFFFFFFFF)
            self.assertGreater(self.bar.measure('等待中', 16.5), 0)
        self.assertGreater(max(red_channel(self.bar, 200, 30)), 200)

    def test_the_engine_starts_even_before_gdiplus_does(self):
        """只算布局的场合可能先用到引擎、GDI+ 还没启动：自检和画字都只靠 Direct2D，引擎不会因此整个进程停用。"""
        with patch.object(widget, 'gdip', None):
            engine = widget.TextEngine()
            try:
                self.assertTrue(engine.ok)
                got = engine.render('等待中', 16.5, 'zh', False, 0xFFFFFF, None)
                self.assertGreater(max(got[5].raw[3::4]), 200)
            finally:
                engine.close()

    def test_cleanup_never_raises(self):
        engine = widget.TextEngine()
        with patch.object(widget.g32, 'DeleteDC', side_effect=OSError('busy')):
            engine.close()
        self.assertFalse(engine.ok)

    def test_an_engine_that_cannot_start_is_never_used(self):
        with patch.object(widget.TextEngine, 'start', side_effect=OSError('d2d1.dll')):
            engine = widget.TextEngine()
        self.assertFalse(engine.ok)
        with patch.object(widget, '_TEXT_ENGINE', engine):
            self.assertIsNone(widget.text_engine())


if __name__ == '__main__':
    unittest.main()
