"""Native catalogs, the deterministic routing table, and the choices published by real entry points."""
import copy
import json
import os
from pathlib import Path
import ctypes
import sys
import time
import unittest
from _integration import integration
from ctypes import wintypes as W
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council as C
import mcp_server as MCP
from test_seen import CouncilEnv


# Each example is evaluated in every interface language; request language is independent.
QUESTIONS = (
    ('light', '是什么让这个词变成复数？', {}),
    ('light', '查询这个缩写', {}),
    ('light', '翻译这句话', {}),
    ('light', '润色这段话', {}),
    ('light', '把标题改格式', {}),
    ('light', '总结一下这段话', {}),
    ('light', '列出月份', {}),
    ('light', 'What is a lintel?', {}),
    ('light', 'Translate this sentence.', {}),
    ('light', 'Polish the abstract.', {}),
    ('light', 'List the headings.', {}),
    ('light', '이 문장을 번역해 주세요.', {}),
    ('light', '두 줄로 요약해 주세요.', {}),
    ('light', '제목의 서식을 바꿔 주세요.', {}),
    ('regular', '给新同事写封欢迎信', {}),
    ('regular', 'Write a closing paragraph.', {}),
    ('regular', '짧은 초대장을 써 주세요.', {}),
    ('regular', '列出' + '一' * 199, {}),
    ('regular', 'List the months.', {'role': 'debater'}),
    ('heavy', '请审稿', {}),
    ('heavy', 'Debug the failing test.', {}),
    ('heavy', '이 명제를 증명해 주세요.', {}),
    ('heavy', '请推导方程', {}),
    ('heavy', 'Refactor this function.', {}),
    ('heavy', 'Compare the two datasets.', {}),
    ('heavy', '권한 설정의 보안을 점검해 주세요.', {}),
    ('heavy', 'List the headings.', {'files': ['draft']}),
    ('heavy', '열 이름을 나열해 주세요.', {'dirs': ['data']}),
    ('heavy', '改代码', {'project': {'dirty': 2}}),
    ('heavy', 'Review this review.', {}),
    ('very_heavy', '核对', {'files': ['a', 'b', 'c', 'd']}),
    ('very_heavy', 'x' * 6000, {}),
    ('very_heavy', 'List three headings.', {'role': 'moderator'}),
    ('heavy', '请审查这个架构', {}),                       # 只有关键词：最多到「重」
    ('heavy', '코드를 검토해 주세요.', {'project': {'dirty': 1}}),
    ('very_heavy', 'Debug this issue.', {'dirs': ['src']}),
)


load_config = C.load_cfg


class ModelChoiceTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.cfg = copy.deepcopy(C.DEFAULTS)
        self.profile = self.root / 'profile'
        cache = self.profile / '.codex/models_cache.json'
        cache.parent.mkdir(parents=True)
        def model(slug, levels, default='medium', visible='list'):
            return dict(slug=slug, display_name=slug.title(), default_reasoning_level=default, visibility=visible,
                        supported_reasoning_levels=[dict(effort=e) for e in levels.split()])
        self.models = [model('hidden', 'high', visible='hide'), model('daily', 'low medium high xhigh max'),
                       model('strong', 'low medium high xhigh max ultra', 'high')]
        cache.write_text(json.dumps({'models': self.models}), encoding='utf-8')
        self.cfg['codex']['strong_model'] = 'strong'
        self.rpc = Mock(side_effect=C.CouncilError('offline fixture'))
        for ctx in (patch.dict(os.environ, USERPROFILE=str(self.profile), CODEX_HOME=str(cache.parent)),
                    patch.multiple(C, HOME=str(self.root), WIN_DIR=str(self.work), PANEL_STATE=str(self.work / 'state.json'),
                                   load_cfg=Mock(return_value=self.cfg), ag_rpc=self.rpc, PANEL_ON=False, DEPTH=0)):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_legacy_ag_suffix_and_later_explicit_effort(self):
        path = self.root / 'config.json'
        C.save_json(path, {'antigravity': {'model': 'gemini-4-hydrogen-high', 'strong_model': 'gemini-4-carbon-high'}})
        with patch.object(C, 'CFG_PATH', str(path)), patch.object(C, 'load_cfg', load_config):
            self.assertEqual(C.load_cfg()['antigravity']['effort'], 'high')
            for value in ('low', 'auto'):
                current = C.save_settings({'antigravity': {'effort': value}})
                self.assertEqual((current['antigravity']['model'], current['antigravity']['effort']), ('gemini-4-hydrogen', value))
            current = C.save_settings({'antigravity': {'model': 'auto'}})
            args = C.auto_choice('antigravity', {'role': 'moderator'}, C.load_cfg(), {})
            self.assertEqual(args[:2], ('gemini-4-carbon', 'high'))
            self.assertNotIn('已下架', args[2])
            self.assertEqual(current['antigravity']['strong_model'], 'gemini-4-carbon')

    def test_choice_uses_only_verified_subscription_quota_and_raw_boundaries(self):
        from urllib import request
        from io import BytesIO
        profile = self.root / 'subscription'
        profile.mkdir()
        self.cfg['claude']['config_dir'] = str(profile)
        C.save_json(profile / '.credentials.json', {'claudeAiOauth': {
            'accessToken': 'fixture', 'expiresAt': (time.time()+3600)*1000, 'accountId': 'sub'}})
        future = time.time() + 30
        samples = [dict(account_id='other', sampled_ts=future-1, used_5h=99),
                   dict(sampled_ts=future-1, used_7d=100)]
        for usage, tier in [(12, 3), (89.6, 3), (90, 2), (96.6, 2), (97, 0)]:
            with self.subTest(usage=usage), patch.object(request, 'urlopen', return_value=BytesIO(
                    json.dumps({'five_hour': {'utilization': usage}}).encode())):
                live = C.claude_live_usage(force=True)
                self.assertEqual(live['five_hour']['used'], usage)
                with patch.object(C, 'claude_plan_usage', return_value={'samples': samples}), patch.object(C.time, 'time', return_value=future):
                    ctx, quota = C.choice_context({'role': 'moderator'}, self.cfg)
                    self.assertEqual(C.choice_tier('claude', ctx, quota)[0], tier)
                    self.assertGreater(len(C.quota_view({'claude_live': live, 'claude_quota': {'samples': samples}}, future)['claude']), 1)
        with patch.object(C, 'claude_plan_usage', return_value={'samples': [dict(account_id='sub', sampled_ts=future, used_5h=12)]}), patch.object(C.time, 'time', return_value=future):
            ctx, quota = C.choice_context({'role': 'moderator'}, self.cfg)
            self.assertEqual(C.choice_tier('claude', ctx, quota)[0], 3)
            self.cfg['claude']['config_dir'] = str(self.root / 'other-profile')
            ctx, quota = C.choice_context({'role': 'moderator'}, self.cfg)
            self.assertEqual(quota['claude'], [])

    def test_ag_tier_uses_fraction_before_display_rounding(self):
        for remaining, tier in ((.104, 3), (.10, 2), (.034, 2), (.03, 0)):
            C.save_json(C.PANEL_STATE, {'antigravity': {'running': True, 'checked': time.time(), 'weekly': remaining}})
            ctx, quota = C.choice_context({'role': 'moderator'}, self.cfg)
            self.assertEqual(C.choice_tier('antigravity', ctx, quota)[0], tier)
            self.assertEqual(C.quota_view(C.rjson(C.PANEL_STATE), time.time())['antigravity'][0]['used'], round((1-remaining)*100))

    def test_strong_fallback_keeps_the_alternate_moderator_preset(self):
        self.cfg['codex'].update(model='daily', effort='low', strong_model='strong', strong_effort='ultra')
        d = C.create_debate_job('summary', a='mock', b='mock', moderator='claude', strong=True, rounds=0, verify=False)
        seats = []
        def answer(p, prompt, **kwargs):
            if p.engine != 'mock':
                seats.append((p.engine, p.model, p.effort))
            if p.engine == 'claude':
                raise C.CouncilError('unavailable')
            return {'text': 'ok'}
        with patch.object(C.Participant, 'ask', answer):
            C.run_job(d)
        self.assertEqual(seats[-1], ('codex', 'strong', 'ultra'))

    def test_pending_ag_ask_and_partial_debate_use_actual_models_without_relabeling_saved_speech(self):
        self.enterContext(patch.object(C, 'ensure_ag_ready', return_value=({}, False)))
        old = dict(engine='antigravity', model='gemini-4-argon-medium', effort=None, backend=None, web=False)
        d = Path(C.create_ask_job('mock', 'question'))
        C.save_json(d / 'job.json', dict(C.rjson(d / 'job.json'), target=old))
        with patch.object(C, 'call_antigravity', return_value={'text': 'ok', 'session_id': 'fixture'}) as send:
            C.run_job(str(d))
        self.assertEqual((send.call_args.args[1], send.call_args.args[6]), ('gemini-4-hydrogen', 'medium'))
        self.assertIn('gemini-4-hydrogen', (d / 'answer.md').read_text(encoding='utf-8'))
        d = Path(C.create_debate_job('question', a='mock', b='mock', moderator='none', rounds=0, verify=False))
        C.save_json(d / 'job.json', dict(C.rjson(d / 'job.json'), a=dict(old, effort='low'), b=dict(old, model='gemini-4-carbon-xhigh')))
        (d / 'transcript.md').write_text('header\n', encoding='utf-8')
        C.save_json(d / 'round-0.json', {'甲': {'text': 'saved speech', 'session_id': 'original'}})
        C.set_status(str(d), state='error', partial_round=0, partial_offset=len(b'header\n'))
        with patch.object(C, 'call_antigravity', return_value={'text': 'new speech', 'session_id': 'new'}) as send:
            C.run_job(str(d))
        send.assert_called_once()
        self.assertEqual((send.call_args.args[1], send.call_args.args[6]), ('gemini-4-carbon', 'high'))
        transcript = (d / 'transcript.md').read_text(encoding='utf-8')
        self.assertRegex(transcript, r'### 甲[^\n]*argon[^\n]*medium[^\n]*\n\nsaved speech')
        self.assertRegex(transcript, r'### 乙[^\n]*carbon[^\n]*high[^\n]*\n\nnew speech')
        labels = C.job_summary(str(d), self.cfg)['labels']
        self.assertIn('argon-medium', labels[0])
        self.assertEqual(labels[1], 'Antigravity · gemini-4-carbon · high')
        actual = C.read_job_status(str(d))['actual_seats']['b']
        self.assertEqual((actual['model'], actual['effort']), ('gemini-4-carbon', 'high'))

    def test_custom_codex_home_never_borrows_another_profiles_catalog(self):
        isolated = self.root / 'separate'
        with patch.dict(os.environ, CODEX_HOME=str(isolated)):
            rows = C.model_capabilities('codex')
            self.assertEqual([r['id'] for r in rows], ['gpt-6.1-sol', 'gpt-6-astra'])
            self.assertEqual(C.auto_choice('codex', {}, self.cfg, {})[0], 'gpt-6.1-sol')

    def test_question_matrix(self):
        for expected, prompt, context in QUESTIONS:
            for language in ('zh', 'en', 'ko'):
                with self.subTest(expected=expected, prompt=prompt[:32], language=language):
                    self.cfg['panel']['lang'] = language
                    job = dict(context, prompt=prompt, source='面板')
                    model, effort, reason = C.auto_choice('codex', job, self.cfg, {})
                    tier = C.TIERS.index(expected)
                    self.assertEqual((model, effort), ('strong' if tier > 1 else 'daily', ('low', 'medium', 'high', 'max')[tier]))
                    self.assertIn({'zh':'面板用户', 'en':'panel user', 'ko':'패널 사용자'}[language], reason)

    def test_only_large_materials_reach_the_top_tier(self):
        small, large = self.root / 'small.py', self.root / 'large.md'
        small.write_text('print(1 / 0)', encoding='utf-8')
        large.write_text('测量记录 ' * 8000, encoding='utf-8')
        for path, want in ((small, ('strong', 'high')), (large, ('strong', 'max'))):
            with self.subTest(path=path.name):
                job = dict(prompt='请审查附件里的代码，找出 bug 并说明怎么修。', files=[str(path)], source='面板')
                self.assertEqual(C.auto_choice('codex', job, self.cfg, {})[:2], want)

    def test_sources_do_not_change_tier(self):
        choices = [C.auto_choice('codex', {'prompt':'翻译一句话', 'source':src}, self.cfg, {}) for src in ('Codex', 'Claude Code', '面板')]
        self.assertEqual({c[:2] for c in choices}, {('daily', 'low')})
        self.assertEqual(len({c[2] for c in choices}), 3)

    def test_a_claude_version_newer_than_the_table_is_used_as_written(self):
        def pick(model):
            job = {'prompt':'翻译一句话', 'target':{'model':model, 'effort':'low'}}
            return C._model_choice('claude', job, self.cfg, {})
        for model in ('claude-sonnet-5-6', 'claude-sonnet-5-9', 'claude-opus-6', 'claude-haiku-6-1'):
            with self.subTest(model=model):
                self.assertNotIn('已下架', str(pick(model))); self.assertIn(model, str(pick(model)))
        for model in ('claude-opus-4-8', 'claude-opus-5', 'claude-sonnet-5-20260101', 'claude-nova-9-9'):
            with self.subTest(model=model):
                self.assertIn(f'{model} 已下架，改用 Opus', str(pick(model)))
        cfg = dict(self.cfg, claude=dict(self.cfg.get('claude') or {}, model='claude-opus-6-1', strong_model='claude-opus-4-8'))
        rows = {r['id']: r for r in C.configured_options({**C.DEFAULTS, **cfg}, {e: C.model_capabilities(e, False) for e in C.EFFORTS})['options']['claude']}
        self.assertEqual((rows['claude-opus-6-1']['available'], rows['claude-opus-6-1']['label'], rows['claude-opus-4-8']['available']), (True, 'Opus 6.1', False))

    def test_capabilities_and_native_ids(self):
        rows = C.model_options(self.cfg, persist=False)['options']
        for members in rows.values():
            for row in members:
                self.assertEqual(set(row), {'id', 'label', 'efforts', 'default_effort', 'available'})
        self.assertEqual([r['id'] for r in rows['codex']], ['daily', 'strong'])
        self.assertEqual(rows['codex'][1]['default_effort'], 'high')
        self.assertEqual({r['id'] for r in rows['claude']},
                         {'opus','sonnet','haiku','fable','claude-fable-5-2','claude-opus-5-6','claude-opus-5-5','claude-sonnet-5-6','claude-sonnet-5-5','claude-haiku-5-5'})
        ag = {r['id']: r for r in rows['antigravity']}
        self.assertEqual(len(ag), 8)
        self.assertNotIn('gemini-4-argon', ag)
        self.assertEqual(ag['gemini-4-hydrogen']['efforts'][-1], 'xhigh')
        self.assertEqual(ag['gemini-4-carbon']['efforts'][-1], 'high')
        self.assertEqual(ag['orchestrator-neon']['efforts'], [])
        samples = [('Gemini 4 Hydrogen (XHigh)', 'gemini-4-hydrogen-xhigh'), ('Orchestrator (Neon)', 'orchestrator-neon'),
                   ('Claude Opus 5.5 (High)', 'claude-opus-5-5-high'), ('New Family (Max)', 'new-family-max'),
                   ('Orchestrator (Quartz) (Max)', 'orchestrator-quartz-max')]
        for label, expected in samples:
            row, = C.ag_capabilities([label, label])
            self.assertEqual(C.ag_model_id(row['id'], row['default_effort']), expected)
            self.assertEqual(C.ag_model_id(expected, row['default_effort']), expected)

    def test_discovery_cache_last_good_and_readonly(self):
        self.rpc.side_effect = None
        self.rpc.return_value = {'clientModelConfigs':[{'label':'A New Model (Max)'}]}
        rows = C.ag_catalog(False)
        self.assertFalse(Path(C.PANEL_STATE).exists())
        self.assertEqual(C.ag_catalog(True), rows)
        self.assertEqual(self.rpc.call_count, 1)
        self.assertEqual(C.rjson(C.PANEL_STATE)['ag_models'], rows)
        with patch.object(C, '_AG_CATALOG', {}), patch.object(C.time, 'time', return_value=time.time() + 601):
            self.rpc.side_effect = C.CouncilError('closed')
            self.assertEqual(C.ag_catalog(True), rows)
            self.assertEqual(self.rpc.call_count, 2)

    def test_overrides_and_retired_models(self):
        self.cfg['codex']['model'] = 'daily'
        job = {'prompt':'review architecture'}
        for target, result in (({'model':'daily','effort':'auto'}, ('daily','high')),   # 只靠关键词：最多到「重」
                               ({'model':'auto','effort':'low'}, ('strong','low')),
                               ({'model':'daily','effort':'xhigh'}, ('daily','xhigh'))):
            self.assertEqual(C.auto_choice('codex', dict(job, target=target), self.cfg, {})[:2], result)
        for engine, old, model, effort in (('antigravity','gemini-4-argon','gemini-4-hydrogen','xhigh'),
                                          ('claude','claude-fable-5-1','opus','xhigh'), ('codex','hidden','daily','xhigh')):
            self.cfg[engine].update(model=old, effort='xhigh')
            actual = C.auto_choice(engine, job, self.cfg, {})
            self.assertEqual(actual[:2], (model, effort))
            self.assertIn(old, actual[2])
            row = next(r for r in C.model_options(self.cfg, False)['options'][engine] if r['id'] == old)
            self.assertFalse(row['available'])
            self.assertEqual(self.cfg[engine]['model'], old)

    def test_effort_clamping_and_effortless_orchestrator(self):
        for engine, model, wanted, used in (('antigravity','gemini-4-carbon','xhigh','high'),
                                            ('antigravity','orchestrator-neon','high',None),
                                            ('codex','daily','ultra','max'), ('claude','fable','ultra','max')):
            job = dict(prompt='question', target=dict(model=model, effort=wanted))
            result = C.auto_choice(engine, job, self.cfg, {})
            self.assertEqual(result[:2], (model, used))
            self.assertTrue(result[2])
        with self.assertRaises(C.CouncilError):
            C.auto_choice('codex', dict(target={'effort':'garbage'}), self.cfg, {})

    def test_quota_thresholds_and_missing_samples(self):
        for engine, top in (('codex','max'), ('claude','xhigh'), ('antigravity','xhigh')):
            job = {'role':'moderator', 'question':'hello'}
            for k in ('weekly','five_hour'):
                for used, effort in ((89,top),(90,'high'),(96,'high'),(97,'low'),(100,'low')):
                    with self.subTest(engine=engine, k=k, used=used):
                        model, actual, reason = C.auto_choice(engine, job, self.cfg, {engine:[dict(k=k, used=used)]})
                        self.assertEqual(actual, effort)
                        if used >= 90:
                            self.assertIn(f'{used}%', reason)
            for rows in ([], [dict(k='model',used=100)], [dict(k='weekly',used=99,stale_at=1)], [dict(k='five_hour',used=None)]):
                self.assertEqual(C.auto_choice(engine, job, self.cfg, {engine:rows})[1], top)
        self.assertEqual(C.auto_choice('codex', dict(job, target={'effort':'ultra','model':'strong'}), self.cfg,
                                      {'codex':[dict(k='weekly',used=100)]})[:2], ('strong','ultra'))

    def test_job_to_adapter_progress_footer_mcp_and_repeat(self):
        self.enterContext(patch.object(C, 'ensure_ag_ready', return_value=({}, False)))
        self.cfg['antigravity']['model'] = 'gemini-4-carbon'
        d = C.create_ask_job('antigravity', 'Review the architecture. ' + 'x' * 6000, effort='auto', source='面板')   # 长问题才到「很重」
        job = C.rjson(Path(d, 'job.json'))
        target = job['target']
        self.assertEqual(target['auto']['tier'], 'very_heavy')
        self.assertEqual(target['effort'], 'high')
        reason = target['auto']['reason']
        self.assertIn('没有 XHigh，改用 High', reason)
        self.assertIn(reason, C.status_text(d))
        self.assertIn(reason, C.result_text(d))
        with patch.object(C,'call_antigravity', return_value={'text':'answer','session_id':'id'}) as send:
            C.run_job(d)
        self.assertEqual((send.call_args.args[1], send.call_args.args[6]), ('gemini-4-carbon','high'))
        self.assertEqual(Path(d, 'answer.md').read_text(encoding='utf-8').count(reason), 1)
        result, failed = MCP.wait_done(d, 0)
        self.assertFalse(failed)
        self.assertEqual(result.count(reason), 1)
        self.assertEqual(C.job_summary(d,self.cfg)['choices']['target']['auto'], target['auto'])
        self.assertEqual(C.ask_preview(Path(d).name)['effort'],'auto')
        self.assertTrue(all('auto' not in r['id'] for r in C.ask_preview(Path(d).name)['models']))

    def test_changed_antigravity_model_starts_new_thread_with_history(self):
        self.enterContext(patch.object(C, 'ensure_ag_ready', return_value=({}, False)))
        with patch.object(C,'call_antigravity', side_effect=[{'text':'first answer','session_id':'A'},
                          {'text':'second answer','session_id':'B'}, {'text':'third','session_id':'B'}]) as send:
            for question, effort in (('first','low'), ('second','xhigh'), ('third','xhigh')):
                C.run_job(C.create_ask_job('antigravity', question, thread='topic', model='gemini-4-hydrogen', effort=effort))
        self.assertEqual([c.args[2] for c in send.call_args_list], [None,None,'B'])
        self.assertIn('first answer', send.call_args_list[1].args[0])
        self.assertEqual(C.require_topic(C.thread_paths('topic')[0])['sessions']['antigravity']['previous'], ['A'])

    def test_debate_seats_and_non_billable_fallback(self):
        d = C.create_debate_job('列出要点', a='codex', b='claude', c='antigravity:orchestrator-argon:auto',
                                moderator='antigravity', verify=False, rounds=0)
        job = C.rjson(Path(d, 'job.json'))
        self.assertEqual([job[k]['auto']['tier'] for k in ('a','b','c','moderator')], ['regular']*3 + ['very_heavy'])
        self.assertEqual([job[k]['effort'] for k in ('a','b','c','moderator')], ['medium','medium',None,'xhigh'])
        self.assertEqual(job['claude_fallback']['backend'], 'sub')
        self.assertIn(job['moderator']['auto']['reason'], C.status_text(d))
        for model, effort in (('auto','high'), ('opus','auto')):
            with self.assertRaises(C.CouncilError):
                C.create_ask_job('claude','test',model=model,effort=effort,backend='relay')

    def test_agentapi_receives_exact_complete_slug(self):
        with patch.multiple(C, ag_exe=lambda:'fixture', ag_hub=lambda deadline=None:{}, ag_project_id=lambda *a:None,
                            ag_wait=lambda *a:('ok',{},[])), patch.object(C,'ag_cli',return_value=(
                            0, {'response':{'newConversation':{'conversationId':'new'}}}, {})) as cli:
            for model, effort, expected in (('gemini-4-hydrogen','xhigh','gemini-4-hydrogen-xhigh'),
                                            ('orchestrator-neon',None,'orchestrator-neon'),
                                            ('claude-opus-5-5','high','claude-opus-5-5-high')):
                C.call_antigravity('test', model, effort=effort)
                self.assertEqual(cli.call_args.args[0][:2], ['new-conversation','--model=' + expected])

    def test_mcp_and_cli_advertise_native_pairs(self):
        tools = {tool['name']:tool['inputSchema']['properties'] for tool in MCP.tools_with_models()}
        for tool, name in (('council_ask','effort'), ('council_debate','moderator')):
            help_text = tools[tool][name]['description']
            self.assertIn('daily [low/medium/high/xhigh/max]',help_text)
            self.assertIn('orchestrator-argon [—]',help_text)
            self.assertIn('gemini-4-hydrogen [low/medium/high/xhigh]',help_text)
        self.assertNotIn('hidden', C.model_help('codex'))


    def test_icon_revision_changes_for_the_page_and_manifest(self):
        folder = self.root / 'icons'
        folder.mkdir()
        icon = folder / '图标.ico'
        icon.write_bytes(b'first')
        with patch.object(C, 'APP_ICON', str(icon)):
            first = C.panel_icon_version()
            icon.write_bytes(b'replacement')
            second = C.panel_icon_version()
        self.assertNotEqual(first, second)
        source = Path(__file__).resolve().parents[1]
        page = C.version_panel_icons((source / '面板.html').read_bytes(), second).decode()
        manifest = json.loads(C.version_panel_icons((source / '面板.webmanifest').read_bytes(), second))
        for row in manifest['icons']:
            path, version = row['src'].split('?icon=')
            self.assertTrue((source / path).is_file())
            self.assertEqual(version, second)
        self.assertEqual(page.count('?icon=' + second), 5)

    @unittest.skipUnless(os.name == 'nt', 'Windows window icon messages')
    @integration
    def test_native_small_and_large_icons_on_hidden_window(self):
        u = ctypes.windll.user32
        create = u.CreateWindowExW
        create.argtypes = [W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,
                           W.HWND,W.HMENU,W.HINSTANCE,W.LPVOID]
        create.restype = W.HWND
        hwnd = create(0, 'STATIC', 'icon fixture', 0, 0, 0, 32, 32, None, None, None, None)
        self.assertTrue(hwnd)
        u.DestroyWindow.argtypes = [W.HWND]
        self.addCleanup(u.DestroyWindow, hwnd)
        C.tag_panel_window(hwnd)
        get_icon = u.SendMessageW
        get_icon.argtypes = [W.HWND,W.UINT,W.WPARAM,W.LPARAM]
        get_icon.restype = W.LPARAM
        for kind, x, y in ((0,49,50),(1,11,12)):
            actual = get_icon(hwnd, 0x7F, kind, 0)
            self.assertTrue(actual)
            self.assertEqual(actual, C._window_icon(C.APP_ICON,u.GetSystemMetrics(x),u.GetSystemMetrics(y)))

    def test_fresh_install_and_partial_legacy_presets(self):
        config = self.root / 'config.json'
        with patch.object(C, 'CFG_PATH', str(config)):
            self.assertEqual(load_config(str(config))['claude']['model'], 'auto')
            C.write_cfg({'panel': {'lang': 'en'}})
            self.assertEqual(load_config(str(config))['claude']['effort'], 'auto')
            config.write_text('{"codex":{"model":"daily"},"antigravity":{"model":"gemini-4-argon","effort":"high"}}')
            original = config.read_bytes()
            cfg = load_config(str(config))
            self.assertEqual((cfg['codex']['model'], cfg['codex']['effort']), ('daily','ultra'))
            self.assertEqual((cfg['antigravity']['model'],cfg['antigravity']['effort']), ('gemini-4-argon','high'))
            self.assertEqual(C.auto_choice('antigravity',{},cfg,{})[:2], ('gemini-4-hydrogen','high'))
            self.assertEqual(config.read_bytes(), original)

    def test_native_cache_with_only_hidden_models(self):
        (self.profile / '.codex/models_cache.json').write_text(json.dumps({'models':self.models[:1]}))
        self.assertEqual(C.model_capabilities('codex'), [])
        with self.assertRaisesRegex(C.CouncilError,'No available models'):
            C.auto_choice('codex', {}, self.cfg, {})

    def test_model_quota_tracks_replacement_and_clamped_level_without_an_extra_rpc(self):
        self.cfg['antigravity'].update(model='gemini-4-argon', effort='xhigh')
        def native(label, remaining):
            return {'label': label, 'quotaInfo': {'remainingFraction': remaining}}
        rows = [native('Gemini 4 Carbon (High)', .4), native('Gemini 4 Hydrogen (XHigh)', .8)]
        self.rpc.side_effect = [{}, {'clientModelConfigs': rows}, {}, {'clientModelConfigs': rows},
                                {}, {'clientModelConfigs': [native('Gemini 4 Carbon (Medium)', None)]}]
        with patch.object(C, 'ag_hub', return_value={}):
            first = C._ag_panel_fetch()
            self.assertEqual((first['model_label'],first['model_left']), ('Gemini 4 Hydrogen (XHigh)', .8))
            self.cfg['antigravity']['model'] = 'gemini-4-carbon'
            second = C._ag_panel_fetch()
            self.assertEqual((second['model_label'],second['model_left']), ('Gemini 4 Carbon (High)', .4))
            self.assertNotIn('model_left', C._ag_panel_fetch())
        self.assertEqual([c.args[0] for c in self.rpc.call_args_list],
                         ['RetrieveUserQuotaSummary','GetCascadeModelConfigData'] * 3)

    @unittest.skipUnless(os.name == 'nt', 'Windows shortcut and widget')
    def test_shortcut_refresh_is_best_effort_and_widget_translates_auto(self):
        import 任务栏小窗 as widget
        from types import SimpleNamespace
        folder = str(self.root / 'shortcuts')
        with patch.object(C, 'shortcut_dirs', return_value=[folder]), patch.object(C, 'write_lnk') as link:
            for failure in (None, OSError('unavailable')):
                with patch.object(C.subprocess, 'run', side_effect=failure) as refresh:
                    self.assertEqual(C.make_shortcuts(), [str(Path(folder)/C.APP_LNK)])
                    self.assertEqual(refresh.call_args.args[0], [C.windows_program('System32', 'ie4uinit.exe'), '-show'])
            self.assertEqual(link.call_count, 2)
        info = {'models': {'claude': 'auto · auto', 'codex': 'auto · high'}}
        for lang, word in [('zh','自动'), ('en','Auto'), ('ko','자동')]:
            with patch.object(widget, 'LANG', lang):
                self.assertEqual(widget.Bar.member_sub(SimpleNamespace(info=info), 'claude'), word)
                self.assertEqual(widget.Bar.member_sub(SimpleNamespace(info=info), 'codex'), word + ' · high')
