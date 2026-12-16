"""v4.1：成员注册表、界面语言 / 配色设置、小窗的多成员布局与三种语言。"""
import ctypes
import json
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import council
import 设计预览 as preview
if sys.platform == 'win32':
    import 任务栏小窗 as widget

HAN = re.compile('[一-鿿]')       # 汉字
HANGUL = re.compile('[가-힯]')    # 韩文音节


class MemberRegistryTests(unittest.TestCase):
    def test_agents_are_the_three_current_members_in_interface_order(self):
        agents = council.agents_list()
        self.assertEqual([a['id'] for a in agents], ['claude', 'codex', 'antigravity'])
        self.assertEqual([(a['name'], a['vendor']) for a in agents], [('Claude', 'Anthropic'), ('Codex', 'OpenAI'), ('Antigravity', 'Google')])
        self.assertTrue(all(set(a) >= {'id', 'name', 'vendor'} for a in agents))
        self.assertEqual(council.member_engines(), ('claude', 'codex', 'antigravity'))
        self.assertEqual(council.WIN_NAMES, {'codex': 'Codex', 'claude': 'Claude', 'antigravity': 'Antigravity'})   # 工作文件夹名没变
        self.assertIn('deepseek', council.MEMBER_IDS)                                  # 预设的成员认得（可以提前设颜色）
        self.assertNotIn('deepseek', [a['id'] for a in agents])                         # 但还没接入，不出现在界面上

    def test_adding_one_registry_row_adds_a_member_everywhere(self):
        extra = council.MEMBERS + ({'id': 'zhipu', 'name': 'GLM', 'vendor': 'Zhipu', 'species': 'cat'},)
        with patch.object(council, 'MEMBERS', extra):
            self.assertEqual([a['id'] for a in council.agents_list()][-1], 'zhipu')
            self.assertNotIn('zhipu', council.member_engines())                        # 还没接上调用方式：不能当辩论方

    def test_write_panel_adds_agents_and_keeps_every_old_field(self):
        with tempfile.TemporaryDirectory() as root:
            data_file = Path(root) / '面板数据.js'
            with patch.multiple(council, PANEL_ON=True, PANEL_DATA=str(data_file), PANEL_STATE=str(Path(root) / 'state.json'),
                                REC_DIR=str(Path(root) / '会商记录'), TOPIC_DIR=str(Path(root) / '话题'),
                                panel_state=lambda: {}, ag_panel_info=lambda: {}, claude_live_cached=lambda: {}, claude_plan_usage=lambda: None,
                                load_cfg=lambda: json.loads(json.dumps(council.DEFAULTS))):
                self.assertTrue(council.write_panel())
            data = json.loads(data_file.read_text(encoding='utf-8').split(' = ', 1)[1].rstrip(';\n'))
        self.assertEqual([a['id'] for a in data['agents']], ['claude', 'codex', 'antigravity'])
        for old in ('generated', 'version', 'home', 'jobs', 'records_total', 'threads', 'codex_weekly_used', 'codex_quota', 'claude_logged_in',
                    'antigravity', 'claude_live', 'claude_quota', 'panel', 'moderator', 'nav', 'defaults'):
            self.assertIn(old, data)
        self.assertEqual(data['panel']['taskbar'], 'auto')                              # 原有的面板设置原样保留
        self.assertEqual((data['panel']['lang'], data['panel']['palette'], data['panel']['colors']), ('zh', 'clay', {}))


class PanelLookSettingsTests(unittest.TestCase):
    """面板设置页：界面语言、配色方案、成员颜色覆盖（写进 config.json，model_options 里能读回来）。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'config.json'
        self.path.write_text(json.dumps({'panel': {'taskbar_gap': 110}, '_说明': '保留'}, ensure_ascii=False), encoding='utf-8')
        for name, value in (('CFG_PATH', str(self.path)), ('PANEL_STATE', str(Path(tmp.name) / '面板状态.json'))):
            p = patch.object(council, name, value)
            p.start()
            self.addCleanup(p.stop)
        for name in ('write_panel', 'ensure_taskbar', 'apply_taskbar'):
            p = patch.object(council, name)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(council, 'ag_rpc', side_effect=council.CouncilError('没开'))
        p.start()
        self.addCleanup(p.stop)
        real_load = council.load_cfg
        p = patch.object(council, 'load_cfg', side_effect=lambda path=None: real_load(path or str(self.path)))
        p.start()
        self.addCleanup(p.stop)

    def saved(self):
        return json.loads(self.path.read_text(encoding='utf-8'))['panel']

    def test_language_and_palette_are_saved_and_read_back(self):
        cur = council.save_settings({'panel': {'lang': 'ko'}})
        self.assertEqual(self.saved()['lang'], 'ko')
        self.assertEqual(cur['panel']['lang'], 'ko')
        cur = council.save_settings({'panel': {'palette': 'okabe', 'lang': 'en'}})
        self.assertEqual((cur['panel']['palette'], cur['panel']['lang']), ('okabe', 'en'))
        self.assertEqual(self.saved()['taskbar_gap'], 110)                              # 别的设置不动
        self.assertEqual(json.loads(self.path.read_text(encoding='utf-8'))['_说明'], '保留')
        opts = council.model_options()
        self.assertEqual({k: opts['current']['panel'][k] for k in ('lang', 'palette', 'colors')}, {'lang': 'en', 'palette': 'okabe', 'colors': {}})
        self.assertEqual([a['id'] for a in opts['agents']], ['claude', 'codex', 'antigravity'])

    def test_defaults_appear_before_anything_is_saved(self):
        panel = council.model_options()['current']['panel']
        self.assertEqual((panel['lang'], panel['palette'], panel['colors']), ('zh', 'clay', {}))

    def test_member_colours_merge_and_an_empty_value_restores_the_default(self):
        council.save_settings({'panel': {'colors': {'codex': '#3366FF'}}})
        self.assertEqual(self.saved()['colors'], {'codex': '#3366ff'})                 # 统一小写
        council.save_settings({'panel': {'colors': {'claude': '#abcdef'}}})
        self.assertEqual(self.saved()['colors'], {'codex': '#3366ff', 'claude': '#abcdef'})
        cur = council.save_settings({'panel': {'colors': {'codex': ''}}})
        self.assertEqual(self.saved()['colors'], {'claude': '#abcdef'})
        self.assertEqual(cur['panel']['colors'], {'claude': '#abcdef'})
        council.save_settings({'panel': {'colors': {'deepseek': '#112233'}}})          # 预设成员可以提前设
        self.assertEqual(self.saved()['colors']['deepseek'], '#112233')

    def test_invalid_values_are_rejected_and_nothing_is_written(self):
        council.save_settings({'panel': {'lang': 'zh', 'colors': {'codex': '#3366ff'}}})
        before = self.path.read_bytes()
        for bad in ({'lang': 'jp'}, {'lang': None}, {'palette': 'neon'}, {'palette': 1}, {'colors': {'nobody': '#123456'}},
                    {'colors': {'codex': '#12345'}}, {'colors': {'codex': 'red'}}, {'colors': {'codex': 123}}, {'colors': {'codex': None}},
                    {'colors': ['#123456']}, {'colors': {'codex': '#ABCDEF', 'claude': 'oops'}}):
            with self.subTest(bad=bad), self.assertRaises(council.CouncilError):
                council.save_settings({'panel': bad})
            self.assertEqual(self.path.read_bytes(), before)

    def test_hand_edited_bad_values_fall_back_to_defaults_when_read(self):
        self.path.write_text(json.dumps({'panel': {'lang': 'fr', 'palette': 'x', 'colors': {'codex': 'blue', 'claude': '#AbCdEf', 'who': '#000000'}}}),
                             encoding='utf-8')
        panel = council.model_options()['current']['panel']
        self.assertEqual((panel['lang'], panel['palette'], panel['colors']), ('zh', 'clay', {'claude': '#abcdef'}))

    def test_debate_roles_follow_the_registry(self):
        council.save_settings({'debate': {'moderator': 'none', 'a': 'antigravity'}})
        for bad in ({'moderator': 'deepseek'}, {'a': 'mock'}, {'b': 'qwen'}):
            with self.subTest(bad=bad), self.assertRaises(council.CouncilError):
                council.save_settings({'debate': bad})


class PreviewServerTests(unittest.TestCase):
    """新版设计预览：旧版数据里补上 agents（不改文件）、设置选项只读可看、保存照样拒绝、窗口标题带"新版设计预览"。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.live = Path(tmp.name)
        self.raw = 'window.COUNCIL_DATA = ' + json.dumps({'generated': '2026-11-27 03:00:00', 'version': '2.5.0', 'jobs': [], 'threads': []}) + ';\n'
        (self.live / '面板数据.js').write_text(self.raw, encoding='utf-8')
        (self.live / 'config.json').write_text(json.dumps({'panel': {'lang': 'ko', 'taskbar': 'auto'}}), encoding='utf-8')
        for target, name, value in ((preview, 'LIVE', self.live), (council, 'PANEL_STATE', str(self.live / '状态.json')),
                                    (council, 'SEEN_MEMORY', [None])):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(council, 'ag_rpc', side_effect=council.CouncilError('没开'))
        p.start()
        self.addCleanup(p.stop)
        self.server = preview.create_server(0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f'http://127.0.0.1:{self.server.server_address[1]}'

    def get(self, path, data=None):
        import urllib.error
        import urllib.parse
        import urllib.request
        req = urllib.request.Request(self.base + urllib.parse.quote(path), data=data, method='POST' if data is not None else 'GET')
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, dict(r.headers), r.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode('utf-8')

    def test_old_panel_data_gets_the_member_list_without_touching_the_file(self):
        status, _, body = self.get('/面板数据.js')
        self.assertEqual(status, 200)
        data = json.loads(body.split(' = ', 1)[1].rstrip(';\n'))
        self.assertEqual([a['id'] for a in data['agents']], ['claude', 'codex', 'antigravity'])
        self.assertEqual(data['version'], '2.5.0')
        self.assertEqual((self.live / '面板数据.js').read_text(encoding='utf-8'), self.raw)        # 正式版的文件原样不动
        with patch.dict('os.environ', {'COUNCIL_PREVIEW_AGENTS': 'claude,codex,antigravity,deepseek,qwen'}):
            data = json.loads(self.get('/面板数据.js')[2].split(' = ', 1)[1].rstrip(';\n'))
        self.assertEqual([a['id'] for a in data['agents']], ['claude', 'codex', 'antigravity', 'deepseek', 'qwen'])
        self.assertEqual(data['agents'][3]['species'], 'whale')

    def test_settings_options_are_readable_but_saving_is_still_refused(self):
        status, _, body = self.get('/api/options')
        self.assertEqual(status, 200)
        opts = json.loads(body)
        self.assertEqual(opts['current']['panel']['lang'], 'ko')                    # 当前值取自正式版的 config.json
        self.assertEqual(opts['current']['panel']['palette'], 'clay')
        status, _, _ = self.get('/api/settings', data=b'{"patch": {"panel": {"lang": "en"}}}')
        self.assertEqual(status, 403)
        self.assertIn('"ko"', (self.live / 'config.json').read_text(encoding='utf-8'))

    def test_window_title_keeps_the_preview_marker(self):
        status, headers, body = self.get('/面板.html')
        self.assertEqual(status, 200)
        self.assertRegex(re.search(r'<title>(.*?)</title>', body, re.S).group(1), '新版设计预览$')
        self.assertIn('Content-Security-Policy', headers)


def five():
    return [{'id': 'claude'}, {'id': 'codex'}, {'id': 'antigravity'},
            {'id': 'deepseek', 'name': 'DeepSeek', 'vendor': 'DeepSeek', 'species': 'whale'}, {'id': 'qwen', 'name': 'Qwen', 'vendor': 'Alibaba'}]


def contains(outer, inner):
    return outer[0] <= inner[0] and outer[1] <= inner[1] and inner[0] + inner[2] <= outer[0] + outer[2] and inner[1] + inner[3] <= outer[1] + outer[3]


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class WidgetMembersTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(widget.set_lang, 'zh')
        self.bar = widget.Bar.__new__(widget.Bar)   # 只测布局和状态
        self.bar.size = 100
        self.bar.reset_motion()
        self.bar.toast, self.bar.gfx = None, None
        self.bar.results, self.bar.done_until = [], 0

    def use(self, agents):
        members = widget.roster(agents)
        ids = tuple(m['id'] for m in members)
        self.bar.info = {'S': {e: 'idle' for e in ids}, 'running': [], 'outcomes': {}, 'quota': {}, 'today': 0, 'agents': ids,
                         'members': {m['id']: m for m in members}}
        return ids

    def layout(self, slot):
        return self.bar.layout(slot, time.time(), self.bar.info['S'])

    def test_roster_defaults_known_presets_and_unknown_newcomers(self):
        self.assertEqual([m['id'] for m in widget.roster(None)], ['claude', 'codex', 'antigravity'])
        r = widget.roster(five() + [{'id': 'acme', 'name': 'GLM'}, 'gemini', 'bad id!', {'id': ''}])
        self.assertEqual([m['id'] for m in r], ['claude', 'codex', 'antigravity', 'deepseek', 'qwen', 'acme'])   # gemini 就是 antigravity，去重
        by = {m['id']: m for m in r}
        self.assertEqual((by['deepseek']['sprite'], by['deepseek']['slot']), ('whale', 3))
        self.assertEqual((by['qwen']['sprite'], by['qwen']['species'], by['qwen']['slot']), ('meerkat', 'meerkat', 4))
        self.assertEqual(by['acme']['name'], 'GLM')
        self.assertEqual(by['acme']['slot'], 5)                                         # 不认得的：空着的第一个颜色槽位
        self.assertNotIn(by['acme']['sprite'], ('whale', 'meerkat'))                       # 和别人不重样的小动物
        self.assertEqual(len(widget.roster([f'ai{i}' for i in range(12)])), widget.MAX_AGENTS)

    def test_five_members_make_the_pill_longer_and_wider(self):
        work = (0, 0, 1920, 1040)
        self.use(None)
        v3 = self.layout({'edge': 'right', 'work': work, 'scale': 1.5, 'monitor': 'M', 'y': .5})
        h3 = self.layout({'edge': 'top', 'work': work, 'scale': 1.5, 'monitor': 'M', 'y': .5})
        ids = self.use(five())
        v5 = self.layout({'edge': 'right', 'work': work, 'scale': 1.5, 'monitor': 'M', 'y': .5})
        h5 = self.layout({'edge': 'top', 'work': work, 'scale': 1.5, 'monitor': 'M', 'y': .5})
        m = v5['m']
        self.assertEqual(v5['pill'][3] - v3['pill'][3], 2 * (m['mark'] + m['gap']))      # 竖排：多两行
        self.assertGreater(h5['pill'][2], h3['pill'][2] + 2 * m['mark'])                 # 横排：多两格
        for L in (v5, h5):
            self.assertEqual(len(L['cells']), 5)
            self.assertEqual(L['agents'], ids)
            for cx, cy, d in L['cells']:
                self.assertTrue(contains(L['pill'], (cx, cy, d, d)))
            self.assertTrue(contains((0, 0, 1920, 1040), L['card']))
            self.assertTrue(L['card_sec']['dense'])                                      # 4 位起：卡片里一位一行
        self.bar.peek_eng = 'qwen'                                                        # 第 5 位也能伸出悬停那一行
        L = self.layout({'edge': 'left', 'work': work, 'scale': 1, 'monitor': 'M', 'y': .5})
        full, vis = L['peek']
        cx, cy, d = L['cells'][4]
        self.assertAlmostEqual(vis[1] + vis[3] / 2, cy + d / 2, delta=1)
        self.bar.peek_eng = None

    def test_one_to_eight_members_fit_every_edge(self):
        for n in (1, 2, 3, 4, 5, 8):
            ids = self.use(['claude', 'codex', 'antigravity', 'deepseek', 'qwen', 'kimi', 'grok', 'mistral'][:n])
            for edge in widget.EDGES:
                for work, dpi in (((0, 0, 1920, 1040), 1.0), ((0, 0, 2560, 1400), 1.5), ((-1536, 48, 0, 960), 2.0)):
                    with self.subTest(n=n, edge=edge, dpi=dpi):
                        L = self.layout({'edge': edge, 'work': work, 'scale': dpi, 'monitor': 'M', 'y': .5})
                        area = (work[0], work[1], work[2] - work[0], work[3] - work[1])
                        self.assertEqual(len(L['cells']), n)
                        self.assertEqual(len(L['rows']), n)
                        self.assertTrue(contains(area, L['pill']))
                        self.assertTrue(contains(area, L['card']))
                        self.assertTrue(contains(area, L['win']))
                        self.assertEqual(L['card_sec']['dense'], n >= widget.DENSE_FROM)
                        px, py, pw, ph = L['pill']                                      # 点在第 i 位那一行上就是第 i 位
                        self.bar.L = L
                        for i, (x, y, w, h) in enumerate(L['rows']):
                            self.assertEqual(self.bar.hit((x + w // 2, y + h // 2)), 'row:' + ids[i])

    def test_taskbar_drops_the_percentages_before_giving_up(self):
        self.use(five())
        roomy = self.layout({'left': 100, 'right': 1100, 'top': 1000, 'h': 48, 'scale': 1})
        self.assertFalse(roomy['m']['compact'])
        tight = self.layout({'left': 100, 'right': 100 + roomy['pill'][2] - 10, 'top': 1000, 'h': 48, 'scale': 1})
        self.assertTrue(tight['m']['compact'])
        self.assertLess(tight['pill'][2], roomy['pill'][2])
        self.assertIsNone(self.layout({'left': 100, 'right': 140, 'top': 1000, 'h': 48, 'scale': 1}))

    def test_stage_and_toast_follow_the_member_list(self):
        ids = self.use(five())
        with patch.object(widget, 'current_job', side_effect=lambda j: j):
            S, running, _ = widget.stage({'agents': five(), 'jobs': [
                {'id': 'a', 'kind': 'ask', 'state': 'running', 'engines': ['qwen'], 'origin': {'app': 'DeepSeek'}},
                {'id': 'b', 'kind': 'debate', 'state': 'running', 'engines': ['claude', 'deepseek'], 'moderator_engine': 'codex', 'progress': '主持人总结'}]})
        self.assertEqual(tuple(S), ids)
        self.assertEqual((S['qwen'], S['deepseek'], S['codex'], S['claude'], S['antigravity']), ('run', 'wait', 'mod', 'wait', 'idle'))
        self.assertEqual(widget.lead_engine({'kind': 'ask', 'engines': ['qwen']}, ids), 'qwen')
        self.assertEqual(widget.lead_engine({'kind': 'ask', 'engines': ['nobody']}, ids), 'claude')

    def test_member_colours_follow_the_palette_and_overrides(self):
        self.use(five())
        light, dark = widget.THEMES['light'], widget.THEMES['dark']
        self.bar.palette = ('clay', {})
        self.assertEqual(self.bar.ident('codex', light), widget.argb('#4c7dd9'))
        self.assertEqual(self.bar.ident('qwen', dark), widget.argb('#76923f'))
        self.bar.palette = ('okabe', {'codex': '#3366ff'})
        self.assertEqual(self.bar.ident('claude', light), widget.argb('#d55e00'))
        self.assertEqual(self.bar.ident('codex', light), widget.argb('#3366ff'))
        self.assertEqual(self.bar.ident('codex', dark), widget.argb('#4372ff'))          # 暗色下提亮 8%（同 配色.js）
        self.assertEqual(widget.agent_hex(17, 'light'), '#a1a6b4')                         # 第 18 位起（17 个身份色用完）：中性灰
        self.assertEqual(widget.ink_hex('#4c7dd9', 'light'), widget.mix_hex('#4c7dd9', '#000000', 0.28))

    def test_palette_table_is_identical_to_the_shared_js(self):
        js = (ROOT / '面板素材' / '配色.js').read_text(encoding='utf-8')
        for scheme, modes in widget.PALETTES.items():
            block = re.search(scheme + r':\s*\{(.*?)\n\s*\},', js, re.S)
            self.assertIsNotNone(block, scheme)
            for mode in ('light', 'dark'):
                found = re.search(mode + r":\s*\[([^\]]*)\]", block.group(1))
                colors = tuple(c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}", found.group(1)))
                self.assertEqual(tuple(c.lower() for c in modes[mode]), colors, f'{scheme}.{mode}')
        self.assertIn(widget.OTHER_COLOR['light'], js)
        self.assertIn(widget.OTHER_COLOR['dark'], js)

    def test_language_palette_and_agents_come_from_the_config(self):
        with tempfile.TemporaryDirectory() as root:
            cfg, place = Path(root) / 'config.json', Path(root) / 'place.json'
            with patch.object(widget, 'CFG_FILE', str(cfg)), patch.object(widget, 'PLACE_FILE', str(place)):
                p = widget.load_prefs()
                self.assertEqual((p['lang'], p['palette'], p['colors'], p['agents']), ('zh', 'clay', {}, None))
                cfg.write_text(json.dumps({'panel': {'lang': 'ko', 'palette': 'okabe', 'colors': {'codex': '#3366FF', 'claude': 'nope'}}}), encoding='utf-8')
                p = widget.load_prefs()
                self.assertEqual((p['lang'], p['palette'], p['colors']), ('ko', 'okabe', {'codex': '#3366ff'}))
                cfg.write_text(json.dumps({'panel': {'lang': 'fr', 'palette': 'neon', 'colors': 'x'}}), encoding='utf-8')
                p = widget.load_prefs()
                self.assertEqual((p['lang'], p['palette'], p['colors']), ('zh', 'clay', {}))
                with patch.object(widget, 'PREVIEW', True):                             # 试用版：语言、成员可以另存（只读正式版的设置）
                    place.write_text(json.dumps({'lang': 'en', 'agents': ['claude', 'deepseek']}), encoding='utf-8')
                    p = widget.load_prefs()
                    self.assertEqual((p['lang'], p['agents']), ('en', ['claude', 'deepseek']))

    def test_every_phrase_exists_in_all_three_languages(self):
        keys = {lang: set(t) for lang, t in widget.TEXT.items()}
        optional = {'months', 'today.n.1'}
        self.assertEqual(keys['zh'] - keys['en'] - optional, set())
        self.assertEqual(keys['zh'] - keys['ko'] - optional, set())
        self.assertEqual(keys['en'] - keys['zh'] - optional, set())
        self.assertEqual(keys['ko'] - keys['zh'] - optional, set())
        for lang in ('en', 'ko'):
            for k, v in widget.TEXT[lang].items():
                for s in (v if isinstance(v, tuple) else (v,)):
                    self.assertIsNone(HAN.search(s), f'{lang}.{k} 里还有汉字：{s}')
            for k, v in widget.TEXT['zh'].items():
                if isinstance(v, str):
                    allowed = set(re.findall(r'\{(\w+)\}', v)) | ({'mon'} if k == 'when.md' else set())   # 英文日期用月份缩写
                    self.assertLessEqual(set(re.findall(r'\{(\w+)\}', widget.TEXT[lang].get(k, v))), allowed, k)

    def test_finishing_makes_the_member_hop_and_an_error_shakes(self):
        """会商刚结束：完成的那位跳两下（一下比一下低），出错的那位左右摇一摇；过了这一下就停，不一直动。"""
        ids = self.use(five())
        bar = self.bar
        bar.tracked, bar.seen_info, bar.toast, bar.done_set, bar.mode = {}, None, None, {}, 'auto'
        bar.results = [{'id': 'a', 'state': 'done', 'kind': 'ask', 'engines': ['qwen']},
                       {'id': 'b', 'state': 'error', 'kind': 'ask', 'engines': ['codex']}]
        bar.announce(1000.0, fresh=True)
        self.assertEqual(bar.cheer, {'qwen': (1000.0, 'done'), 'codex': (1000.0, 'error')})
        hops = [bar.cheer_offset('qwen', 1000.0 + t, 1.0) for t in (0.0, 0.27, 0.55, 0.82, 1.2)]
        self.assertEqual(hops[0][:2], (0, 0))
        self.assertLess(hops[1][1], 0)                                                  # 第一下往上跳
        self.assertLess(hops[3][1], 0)                                                  # 第二下
        self.assertLess(abs(hops[3][1]), abs(hops[1][1]))                               # 比第一下低
        self.assertEqual(hops[4], (0, 0, None))                                         # 跳完就停
        shakes = {bar.cheer_offset('codex', 1000.0 + t, 1.0)[0] for t in (0.05, 0.1, 0.2, 0.3)}
        self.assertTrue(any(x > 0 for x in shakes) and any(x < 0 for x in shakes))      # 左右都摇到
        self.assertEqual(bar.cheer_offset('codex', 1000.7, 1.0), (0, 0, None))
        self.assertEqual(bar.cheer_offset('claude', 1000.2, 1.0), (0, 0, None))
        self.assertIn(ids[4], bar.done_set)

    def test_words_in_each_language(self):
        now = time.time()
        started = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now - 125))
        ask = {'kind': 'ask', 'state': 'running', 'engines': ['claude'], 'origin': {'app': 'Codex'}, 'started': started}
        deb = {'kind': 'debate', 'state': 'running', 'engines': ['claude', 'codex'], 'started': started, 'progress': '第 2 轮质询'}
        want = {'zh': ('Codex 问 Claude · 2:05', '交叉质询 第 2 轮 · 2:05', '45 分钟后重置', '今天 3 场会商'),
                'en': ('Codex asks Claude · 2:05', 'Cross-exam round 2 · 2:05', 'Resets in 45 min', '3 sessions today'),
                'ko': ('Codex → Claude 질문 · 2:05', '교차 질의 2라운드 · 2:05', '45분 후 재설정', '오늘 회의 3건')}
        for lang, (a, d, r, t) in want.items():
            with self.subTest(lang=lang):
                widget.set_lang(lang)
                self.assertEqual(widget.job_line(ask, now), a)
                self.assertEqual(widget.job_line(deb, now), d)
                self.assertEqual(widget.reset_text(now + 45 * 60 + 5, now), r)
                self.assertEqual(widget.Bar.today_text(3), t)
        widget.set_lang('en')
        self.assertEqual(widget.Bar.today_text(1), '1 session today')
        self.assertEqual(widget.recent_meta({'kind': 'debate', 'engines': ['claude', 'codex', 'antigravity']}, now), '3-way debate')
        widget.set_lang('zh')
        self.assertEqual(widget.recent_meta({'kind': 'debate', 'engines': ['claude', 'codex', 'antigravity', 'deepseek']}, now), '四方辩论')


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class WidgetDrawingTests(unittest.TestCase):
    """真的画一帧（离屏，不建窗口）：5 位成员 × 三种语言，卡片、悬停那一行、提示条、右键菜单里的字都换成那种语言。"""

    @classmethod
    def setUpClass(cls):
        tok = ctypes.c_size_t()
        widget.gdip.GdiplusStartup(ctypes.byref(tok), ctypes.byref(widget.GdiplusStartupInput(1, None, False, False)), None)

    def setUp(self):
        self.addCleanup(widget.set_lang, 'zh')
        jc = patch.object(widget, 'current_job', side_effect=lambda j: j)
        jc.start()
        self.addCleanup(jc.stop)

    def make(self, lang, agents, titles):
        bar = widget.Bar(offscreen=True)
        bar.tracked, bar.results, bar.done_set, bar.done_until = {}, [], {}, 0
        bar.idle_since, bar.preview_until, bar.refreshed_at, bar.press, bar.last_sig = 0, 0, 0, None, None
        bar.position, bar.interval = 'right', 0
        widget.set_lang(lang)
        now = time.time()
        stamp = lambda ago: time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now - ago))
        d = {'generated': stamp(20), 'agents': agents, 'defaults': {'claude': 'claude-opus-5-5 · high', 'deepseek': 'deepseek-v4'},
             'jobs': [{'id': 'r', 'kind': 'debate', 'state': 'running', 'progress': '第 1 轮质询', 'started': stamp(300), 'title': titles[0],
                       'engines': ['claude', 'deepseek'], 'moderator_engine': 'codex'},
                      {'id': 'q', 'kind': 'ask', 'state': 'running', 'started': stamp(60), 'title': titles[1], 'engines': ['qwen'], 'origin': {'app': 'Codex'}},
                      {'id': 'o', 'kind': 'ask', 'state': 'done', 'started': stamp(4000), 'finished': stamp(3900), 'title': titles[1], 'engines': ['claude']}],
             'codex_quota': {'used': 53, 'resets_at': now + 86400 * 3, 'five_hour': {'used': 34, 'resets_at': now + 3600}},
             'claude_live': {'fetched_ts': now - 30, 'five_hour': {'used': 12}, 'seven_day': {'used': 79}},
             'antigravity': {'running': False}}
        bar.info = bar.read_data(d, now)
        bar.seen_info = bar.info
        bar.mode, bar.visible, bar.hide_for_fullscreen = 'always', True, False
        bar.cursor = lambda: None
        self.texts = []
        draw = bar.text
        bar.text = lambda s, *a, **k: (self.texts.append(s), draw(s, *a, **k))[1]
        return bar

    def frame(self, bar, theme, setup):
        bar.theme = lambda now: theme
        bar.theme_name = theme
        bar.slot = {'edge': 'right', 'work': (0, 0, 2560, 1400), 'scale': 1.5, 'monitor': 'M', 'y': .5}
        now = time.time()
        setup(bar, now)
        bar.paint(now)
        bar.settle()
        setup(bar, now)
        bar.last_sig = None
        bar.paint(now + 0.01)
        return bar.L

    def test_five_members_in_three_languages(self):
        titles = {'zh': ('数字贸易还是平台治理', '引言顺序要不要调整'), 'en': ('Digital trade or platform governance', 'Reorder the intro?'),
                  'ko': ('디지털 무역인가 플랫폼 거버넌스인가', '서론 순서를 바꿀까')}
        for lang in ('zh', 'en', 'ko'):
            for theme in ('light', 'dark'):
                with self.subTest(lang=lang, theme=theme):
                    bar = self.make(lang, five(), titles[lang])

                    def card(b, now):
                        b.card_on, b.away = True, None
                    L = self.frame(bar, theme, card)
                    self.assertEqual([e for e, _ in L['member_rows']], ['claude', 'codex', 'antigravity', 'deepseek', 'qwen'])   # 卡片按成员生成
                    shown = ' '.join(self.texts)
                    for name in ('Claude', 'Codex', 'Antigravity', 'DeepSeek', 'Qwen'):
                        self.assertIn(name, shown)
                    self.texts.clear()

                    def peek_and_toast(b, now):
                        b.card_on, b.peek_on, b.peek_eng, b.away = False, True, 'deepseek', None
                        b.toast = {'text': 'x', 'status': '', 'state': 'error', 'more': 2, 'tone': 'bad', 'engine': 'qwen', 'id': 'o', 'until': now + 4}
                    self.frame(bar, theme, peek_and_toast)
                    shown += ' ' + ' '.join(self.texts) + ' ' + ' '.join(label for it in bar.menu_items()[0] if it
                                                                          for label in [it[1]] + [s[1] for s in (it[3] or ())])
                    ui = shown
                    for t in titles[lang]:
                        ui = ui.replace(t, '')
                    ui = ui.replace('中文', '').replace('한국어', '')                   # 语言菜单里各语言用自己的名字
                    if lang == 'en':
                        self.assertIsNone(HAN.search(ui), ui)
                        self.assertIsNone(HANGUL.search(ui), ui)
                        self.assertIn('Session failed (2 total)', ui)
                    elif lang == 'ko':
                        self.assertIsNone(HAN.search(ui), ui)
                        self.assertIsNotNone(HANGUL.search(ui))
                        self.assertIn('회의 오류 (총 2건)', ui)
                    else:
                        self.assertIsNone(HANGUL.search(ui), ui)
                        self.assertIn('会商出错（共 2 项）', ui)
                    bar.drop_card_cache()

    def test_three_members_keep_one_block_each(self):
        bar = self.make('zh', ['claude', 'codex', 'antigravity'], ('题目', '另一个'))

        def card(b, now):
            b.card_on, b.away = True, None
        L = self.frame(bar, 'light', card)
        self.assertFalse(L['card_sec']['dense'])
        self.assertEqual(len(L['member_rows']), 3)
        self.assertGreater(min(r[3] for _, r in L['member_rows']), widget.DENSE_ROW * L['card_sc'])   # 每位一整块（比紧凑行高）
        self.assertIn('Antigravity 应用没有打开', self.texts)

    def test_new_member_without_any_picture_gets_a_monogram(self):
        bar = self.make('en', five() + [{'id': 'zhipu', 'name': 'GLM'}], ('t', 'u'))
        with tempfile.TemporaryDirectory() as empty, patch.object(widget, 'ASSET_DIR', empty):
            bar.reload_assets()

            def card(b, now):
                b.card_on, b.away = True, None
            self.frame(bar, 'light', card)
        self.assertIn('G', self.texts)                                                   # GLM 的首字母
        self.assertIn('D', self.texts)

    def test_bigger_avatar_pictures_line_up_like_the_old_ones(self):
        """A 把头像重新渲染成更大的毛绒图（例如 512×512）时：小家伙在图标位里一样大、一样居中，补画的眼睛也落在原来的位置
        （眼睛位置文件带 size 字段时按那个画布换算）。新成员有了自己的头像图就用它，不再画首字母。"""
        g = widget.gdip

        class GUID(ctypes.Structure):
            _fields_ = [('a', ctypes.c_uint32), ('b', ctypes.c_uint16), ('c', ctypes.c_uint16), ('d', ctypes.c_ubyte * 8)]
        png = GUID(0x557CF406, 0x1A04, 0x11D3, (ctypes.c_ubyte * 8)(0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E))
        g.GdipSaveImageToFile.argtypes = [widget.VP, ctypes.c_wchar_p, ctypes.c_void_p, widget.VP]
        src_dir = ROOT / '面板素材' / '任务栏'

        def upscale(src, dst, size):
            img = widget.Bar.load_scaled(None, str(src), size)
            self.assertEqual(g.GdipSaveImageToFile(img, str(dst), ctypes.byref(png), None), 0)
            g.GdipDisposeImage(img)

        bar = self.make('zh', five(), ('t', 'u'))
        bar.ensure_surface(240, 240)
        bar.cursor_pt = None

        def eyes_of(asset_dir):
            seen = []
            real = g.GdipFillEllipse
            with patch.object(widget, 'ASSET_DIR', str(asset_dir)), \
                    patch.object(widget, 'gdip', type('G', (), {'__getattr__': lambda s, n: getattr(g, n),
                                                                'GdipFillEllipse': staticmethod(lambda *a: (seen.append(tuple(float(v.value) for v in a[2:])), real(*a))[1])})()):
                bar.reload_assets()
                drawn = bar.mascot('claude', 'eyeless', 120, 120, 60, eyes=True, now=bar.t0 + 1.0, sc=1.0)
            return drawn, [(x + w / 2, y + h / 2, w) for x, y, w, h in seen]

        with tempfile.TemporaryDirectory() as big:
            big = Path(big)
            for face in widget.FACES:
                upscale(src_dir / f'小家伙-claude-{face}.png', big / f'小家伙-claude-{face}.png', 512)
                upscale(src_dir / f'小家伙-codex-{face}.png', big / f'小家伙-whale-{face}.png', 512)   # 假装 A 交了鲸鱼
            eyes = json.loads((src_dir / '小家伙-眼睛.json').read_text(encoding='utf-8'))
            (big / '小家伙-眼睛.json').write_text(json.dumps({'claude': dict(eyes['claude'], size=256)}), encoding='utf-8')
            ok_small, small = eyes_of(src_dir)
            ok_big, large = eyes_of(big)
            self.assertTrue(ok_small and ok_big)
            self.assertEqual(len(small), 4)                                              # 两只眼睛、两点高光
            for (x1, y1, w1), (x2, y2, w2) in zip(small, large):
                self.assertAlmostEqual(x1, x2, delta=0.75)
                self.assertAlmostEqual(y1, y2, delta=0.75)
                self.assertAlmostEqual(w1, w2, delta=0.5)
            self.assertEqual(widget.Bar.figure_box(bar, 'claude')[4:], (512, 512))
            self.texts.clear()
            with patch.object(widget, 'ASSET_DIR', str(big)):
                bar.reload_assets()
                self.assertTrue(bar.mascot('deepseek', 'normal', 60, 60, 30))           # DeepSeek 用鲸鱼头像
            self.assertNotIn('D', self.texts)
        bar.reload_assets()


if __name__ == '__main__':
    unittest.main()
