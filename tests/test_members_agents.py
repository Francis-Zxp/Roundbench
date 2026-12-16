"""v4.4：主流 AI 智能体的预设、别名、同一份名单里不撞色不撞物种、8 位上限；主题「跟随系统」的写法。"""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
# 与 panel_members_navigation.cjs 共用一份固定的成员表、别名和顺序样例。
FIXTURE = json.loads((ROOT / 'tests/fixtures/member_roster.json').read_text(encoding='utf-8'))
MEMBERS = FIXTURE['members']
ALIASES = {a.lower(): row[0] for row in MEMBERS for a in row[8]}


class AgentRosterTests(unittest.TestCase):
    SPECIES = {row[0]: row[4] for row in MEMBERS}

    def test_every_species_ships_all_widget_sprites(self):
        folder = ROOT / '面板素材' / '任务栏'
        self.assertEqual(len(set(self.SPECIES.values())), 17)
        for member, sp in self.SPECIES.items():
            name = member if member in ('claude', 'codex', 'antigravity') else sp   # 最早的三位按成员名存图
            for mood in ('normal', 'happy', 'closed', 'eyeless', 'x'):
                self.assertTrue((folder / f'小家伙-{name}-{mood}.png').is_file(), f'{name}-{mood}')   # 干净检出里也要齐


class ThemeAutoTests(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / '面板.html').read_text(encoding='utf-8')
        self.lang = (ROOT / '面板素材' / '语言' / '面板.js').read_text(encoding='utf-8')

    def test_auto_is_stored_as_a_new_value_and_resolved_to_a_concrete_theme(self):
        h = self.html
        self.assertIn('data-theme-set="auto"', h)
        self.assertIn("localStorage.getItem('council.theme4')", h)                        # 沿用原来的键
        self.assertIn("'(prefers-color-scheme: dark)'", h)
        self.assertIn("sysDark.addEventListener('change'", h)                              # 系统切换时实时跟着变
        self.assertIn("autoTheme = () => (sysDark && sysDark.matches ? 'obsidian' : 'light')", h)
        self.assertIn("localStorage.setItem('council.theme4', auto ? 'auto' : t)", h)
        self.assertIn('theme(themePref());', h)                                            # 启动时不能把 auto 存成具体值
        self.assertIn('data-theme="light"', h.split('\n', 3)[1] + h.split('\n', 3)[2])    # 新用户的默认值没变

    def test_auto_labels_in_three_languages(self):
        for key in ('panel.theme.auto', 'panel.theme.auto.tip', 'panel.theme.auto.sub'):
            line = next(l for l in self.lang.splitlines() if '`%s`' % key in l)
            self.assertEqual(line.count('`') // 2, 4, key)   # 键 + 中、英、韩


class CouncilMembersTests(unittest.TestCase):
    def test_council_registry_knows_every_member_and_aliases_match_js(self):
        import council
        self.assertEqual([[m['id'], m['name'], m['vendor'], m['species']] for m in council.MEMBERS],
                         [[row[0], row[1], row[2], row[4]] for row in MEMBERS])
        self.assertEqual(council.MEMBER_ALIASES, ALIASES)
        self.assertEqual([a['id'] for a in council.agents_list()], ['claude', 'codex', 'antigravity'])   # 预设不出现在界面上
        self.assertEqual(len(council.MEMBER_IDS), 17)
        self.assertTrue(all(row[0] in council.MEMBER_IDS for row in MEMBERS))                    # 设置里可以按成员改颜色


@unittest.skipUnless(sys.platform == 'win32', '需要 Windows')
class WidgetRosterParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT))
        import 任务栏小窗 as widget
        cls.w = widget

    def test_aliases_match_js(self):
        self.assertEqual({k: v for k, v in self.w.ALIASES.items() if k != 'agy'}, ALIASES)
        self.assertEqual(self.w.ALIASES['agy'], 'antigravity')

    def test_member_table_and_extra_colours_match_js(self):
        for mid, name, vendor, slot, species, sprite, light, dark, _ in MEMBERS:
            self.assertEqual(self.w.MEMBERS[mid], (name, vendor, slot, sprite), mid)
            self.assertEqual(self.w.SPECIES[mid], species, mid)
            self.assertEqual(self.w.agent_hex(slot, 'light'), light, mid)
            self.assertEqual(self.w.agent_hex(slot, 'dark'), dark, mid)
        self.assertEqual(self.w.agent_hex(17, 'light'), self.w.OTHER_COLOR['light'])
        self.assertEqual(self.w.agent_hex(-1, 'dark'), self.w.OTHER_COLOR['dark'])

    def test_roster_follows_the_same_shift_rules_as_js(self):
        for names, expected in FIXTURE['rosters']:
            got = self.w.roster(names)
            self.assertEqual([[m['id'], m['slot'], m['species'], m['sprite']] for m in got], expected, names)
            self.assertLessEqual(len(got), 8)
            for mid, slot, *_ in expected:
                self.assertEqual(self.w.agent_hex(slot, 'light'), MEMBERS[slot][6], (names, mid))
                self.assertEqual(self.w.agent_hex(slot, 'dark'), MEMBERS[slot][7], (names, mid))
            self.assertEqual(len({m['slot'] for m in got}), len(got))
            self.assertEqual(len({m['species'] for m in got}), len(got))

    def test_every_member_has_a_sprite_and_the_png_exists(self):
        got = {m['id']: m for m in self.w.roster(['claude', 'cursor'])}
        self.assertEqual(got['claude']['sprite'], 'claude')
        self.assertEqual(got['cursor']['sprite'], 'mouse')
        eyes = json.loads((ROOT / '面板素材' / '任务栏' / '小家伙-眼睛.json').read_text(encoding='utf-8'))
        for mid, k in self.w.MEMBERS.items():
            self.assertIsNotNone(k[3], mid)
            self.assertIn(k[3], eyes, mid)                                              # 眼睛位置文件里 17 种都有
            for face in ('normal', 'happy', 'closed', 'x', 'eyeless'):
                self.assertTrue((ROOT / '面板素材' / '任务栏' / f'小家伙-{k[3]}-{face}.png').is_file(), (mid, face))

    def test_eng_of_recognises_new_members_without_false_hits(self):
        w = self.w
        self.assertEqual([w.eng_of(s) for s in ('Cursor', 'GitHub Copilot', 'trae', 'betrae', 'Codex CLI', 'Claude Code', 'metadata')],
                         ['cursor', 'copilot', 'doubao', None, 'codex', 'claude', None])
