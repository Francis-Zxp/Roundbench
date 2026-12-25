"""v4.11.1 小窗：面板数据里的 guests（Muse 在干活）。只用离屏画布和虚构数据。"""
import ctypes
import re
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform == 'win32':
    import 任务栏小窗 as widget

SLOT = dict(scale=1, edge='right', work=(0, 0, 1366, 720), screen=(0, 0, 1366, 768), y=.5, monitor='m')
NOW = 1_780_000_000.0


def guest(**kw):
    return dict(dict(id='muse', state='working', topic='引言的论证顺序', job='topic-a', since=NOW - 300, handoff='h1'), **kw)


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class MuseWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        token = ctypes.c_size_t()
        widget.gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(widget.GdiplusStartupInput(1, None, False, False)), None)

    def setUp(self):
        self.enterContext(patch.object(widget, 'PREVIEW', False))
        self.enterContext(patch.object(widget, 'debug_log'))
        b = self.bar = widget.Bar(offscreen=True)
        b.slot, b.visible, b.mode, b.press = SLOT, False, 'auto', None
        b.tracked, b.seen_info, b.results, b.done_set, b.done_until = {}, None, [], {}, 0
        b.idle_since, b.preview_until, b.hide_for_fullscreen = 0, 0, False
        b.refreshed_at, b.last_sig, b.theme = 0, None, lambda now: 'light'
        b.cursor = lambda: None
        b.prefs_agents = None
        b.seen_store = Mock(return_value={'since': 1, 'ids': {}})

    def read(self, **extra):
        return self.bar.read_data(dict({'agents': list(widget.ENGINES), 'jobs': []}, **extra), NOW)

    def test_guest_validity(self):
        ok = widget.read_guests({'guests': [guest()]}, NOW)
        self.assertEqual([(g['id'], g['topic'], g['since']) for g in ok], [('muse', '引言的论证顺序', NOW - 300)])
        for bad in (guest(state='done'), guest(id='nobody'), guest(since=NOW - 3601), guest(since=NOW + 600), guest(since='x'),
                    guest(since=float('nan')), 'oops', None):
            self.assertEqual(widget.read_guests({'guests': [bad]}, NOW), [], bad)
        self.assertEqual(widget.read_guests({}, NOW), [])
        self.assertEqual(widget.read_guests({'guests': 'x'}, NOW), [])

    def test_sixty_minute_cutoff_is_judged_at_read_time(self):
        data = {'guests': [guest(since=NOW - 3590)]}
        self.assertTrue(widget.read_guests(data, NOW))
        self.assertFalse(widget.read_guests(data, NOW + 20))

    def test_several_handoffs_make_one_icon(self):
        found = widget.read_guests({'guests': [guest(since=NOW - 100, topic='新'), guest(since=NOW - 900, topic='旧')]}, NOW)
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]['topic'], found[0]['count']), ('旧', 2))

    def test_no_guests_leaves_widget_unchanged(self):
        plain = self.read()
        for data in ({'guests': []}, {}):
            info = self.read(**data)
            self.assertEqual(info['agents'], widget.ENGINES)
            self.assertNotIn('guests', info)
            self.assertEqual(info['S'], plain['S'])
        self.assertEqual(tuple(plain['members']), widget.ENGINES)

    def test_muse_joins_while_working_and_leaves_after(self):
        info = self.read(guests=[guest()])
        self.assertEqual(info['agents'], (*widget.ENGINES, 'muse'))
        self.assertEqual(info['S']['muse'], 'run')
        self.assertEqual(info['members']['muse']['name'], 'Muse')
        self.assertEqual(info['members']['muse']['sprite'], 'alpaca')
        self.assertEqual(info['guests']['muse']['since'], NOW - 300)
        self.assertEqual(self.read(guests=[])['agents'], widget.ENGINES)

    def test_muse_avoids_llama_by_existing_rule(self):
        info = self.bar.read_data({'agents': [*widget.ENGINES, 'llama'], 'guests': [guest()]}, NOW)
        llama, muse = info['members']['llama'], info['members']['muse']
        self.assertEqual(llama['sprite'], 'alpaca')
        self.assertIsNone(muse['sprite'])           # 头像图让给 Llama，Muse 用梅紫色首字母圆片
        self.assertNotEqual(muse['species'], llama['species'])

    def test_widget_shows_for_guest_only(self):
        b = self.bar
        b.info = self.read(guests=[guest()])
        show, S = b.wanted(1000.0)
        self.assertTrue(show)
        self.assertEqual(S['muse'], 'run')
        b.info = self.read()
        b.seen_info = None
        self.assertFalse(b.wanted(1000.0)[0])
        b.info = dict(self.read(guests=[guest()]), data_error=True)
        self.assertEqual(b.wanted(1000.0)[1]['muse'], 'unavailable')   # 读不到数据时不再说它在干活

    def test_polls_faster_while_guest_works(self):
        self.assertEqual(widget.poll_interval(self.read(guests=[guest()])), 2.0)
        self.assertGreater(widget.poll_interval(self.read()), 2.0)

    def test_guest_survives_job_state_recompute(self):
        info = self.read(guests=[guest()])
        info['running'] = [dict(id='r', state='running', kind='ask', engines=['claude'], title='t', origin={})]
        widget.merge_live_roles(info, NOW)
        self.assertEqual(info['S']['muse'], 'run')
        self.assertEqual(info['S']['claude'], 'run')

    def test_colors_match_palette_file(self):
        text = (ROOT / '面板素材' / '配色.js').read_text(encoding='utf-8')
        found = re.search(r"GUESTS\s*=\s*\{\s*muse:\s*\{\s*light:\s*'(#\w+)',\s*dark:\s*'(#\w+)'", text)
        self.assertEqual(widget.GUEST_COLORS['muse'], {'light': found[1], 'dark': found[2]})
        self.assertEqual(widget.GUEST_COLORS['muse'], {'light': '#8f3470', 'dark': '#d98fd3'})

    def test_species_matches_member_table(self):
        text = (ROOT / '面板素材' / '成员.js').read_text(encoding='utf-8')
        row = next(line for line in text.splitlines() if "id: 'muse'" in line)
        species = re.search(r"species: '(\w*)'", row)[1]
        self.assertIn(species, ('', widget.GUESTS['muse'][2]))   # 成员.js 还没写小动物时，小窗用羊驼

    def test_guest_without_roster_row_is_still_named_and_colored(self):
        b = self.bar
        b.info = self.read()
        self.assertEqual(b.member('muse')['name'], 'Muse')
        th = widget.THEMES['dark']
        self.assertEqual(b.ident('muse', th), widget.argb('#d98fd3'))
        self.assertEqual(widget.name_of('muse'), 'Muse')

    def test_strip_size_same_without_guest_and_wider_with(self):
        b = self.bar
        b.info = self.read()
        plain = b.strip_size(1.0, True)[:2]
        b.info = self.read()
        self.assertEqual(b.strip_size(1.0, True)[:2], plain)
        b.info = self.read(guests=[guest()])
        self.assertGreater(b.strip_size(1.0, True)[0], plain[0])

    def test_card_and_labels_for_guest(self):
        b = self.bar
        for lang in ('zh', 'en', 'ko'):
            widget.set_lang(lang)
            b.info = self.read(guests=[guest()])
            S = b.info['S']
            word, tone = b.state_label('muse', S, NOW)
            self.assertEqual((word, tone), ('引言的论证顺序 · 5:00', 'accent'))
            self.assertNotIn('未知', word)
        widget.set_lang('zh')

    def test_card_draws_hovered_guest_row_without_quota(self):
        b = self.bar
        widget.set_lang('zh')
        b.info = self.read(guests=[guest()])
        texts = []
        draw = b.text
        b.text = lambda s, *a, **k: (texts.append(s), draw(s, *a, **k))[1]
        b.reset_motion()
        b.peek_eng, b.card, b.card_on = 'muse', 1., True
        S = b.info['S']
        L = b.layout(SLOT, NOW, S, with_card=True)
        x, y, w, h = L['win']
        b.ensure_surface(w, h)
        b.draw_layers(L, S, widget.THEMES['light'], NOW, x, y)
        b.zone = next(f'card:{i}' for i, (_, act) in enumerate(L['hits']) if act == ('member', 'muse'))
        texts.clear()
        b.draw_layers(L, S, widget.THEMES['light'], NOW, x, y)
        self.assertIn('Muse', texts)
        self.assertTrue(any('引言的论证顺序' in t for t in texts))
        self.assertFalse(any('未知' in t or '--' in t for t in texts if t not in ('', None)))

    def test_card_headline_is_guest_topic_when_only_guest_works(self):
        b = self.bar
        widget.set_lang('zh')
        b.info = dict(self.read(guests=[guest()]), recent=[dict(id='old', state='done', kind='ask', engines=['claude'], title='上一场', finished='2026-05-29 12:00:00')])
        texts = []
        draw = b.text
        b.text = lambda s, *a, **k: (texts.append(s), draw(s, *a, **k))[1]
        b.reset_motion()
        b.card, b.card_on = 1., True
        S = b.info['S']
        L = b.layout(SLOT, NOW, S, with_card=True)
        self.assertIsNone(L['card_sec']['current'])
        x, y, w, h = L['win']
        b.ensure_surface(w, h)
        b.draw_layers(L, S, widget.THEMES['dark'], NOW, x, y)
        self.assertIn('引言的论证顺序', texts)
        self.assertIn('1 交出', texts)
        self.assertTrue(any(t.startswith('Muse · ') for t in texts))
        self.assertNotIn('完成', texts)
        self.assertTrue(any(act == ('open', '#thread=a') for _, act in L['hits']))

    def test_status_counts_session_and_guest_together(self):
        b = self.bar
        b.info = self.read(guests=[guest()])
        label, _ = b.card_status([dict(state='running')], NOW, widget.THEMES['light'], 1)
        self.assertEqual(label, '1 进行 · 1 交出')

    def test_alpaca_head_crop_only_for_guest(self):
        self.assertIn('alpaca', widget.HEAD_CROPS)
        self.assertIn('muse', widget.GUESTS)

    def test_handoff_rows_name_muse(self):
        b = self.bar
        b.info = self.read()
        b.reset_motion()
        row = (NOW - 60, 'handoff', 'claude', 'muse', '')
        texts = []
        draw = b.text
        b.text = lambda s, *a, **k: (texts.append(s), draw(s, *a, **k))[1]
        b.ensure_surface(400, 40)
        b.timeline_row(row, 0, 0, 380, 1.0, widget.THEMES['dark'], 1.0)
        self.assertIn('Muse', texts)


if __name__ == '__main__':
    unittest.main()
