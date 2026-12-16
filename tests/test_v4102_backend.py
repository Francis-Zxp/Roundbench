"""v4.10.2 后端：B1 分歧状态、B2 对方有没有本工具、B3 辩论续跑、B4–B9。
只用内置模拟引擎和假的 Participant.ask；不启动任何真实 AI、终端或窗口。"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council as C
import mcp_server as MCP

QUALIFIED = ['无实质分歧；第二点除外', '无实质分歧（第二点有异议）', '无实质分歧，但第三点存疑',
             '无实质分歧：对方的第2点我并不接受', '无实质分歧，对第2点持保留态度']


class DisagreementTests(unittest.TestCase):
    def test_qualified_agreement_is_not_agreement(self):
        for tail in QUALIFIED:
            for fmt in ('【分歧状态】{}', '### 五、【分歧状态】\n\n{}', '**【分歧状态】**\n{}'):
                text = fmt.format(tail)
                with self.subTest(text=text):
                    self.assertIsNone(C.disagreement(text))
                    self.assertFalse(C.converged(text))

    def test_every_converged_ignores_a_qualified_seat(self):
        outs = ['【分歧状态】无实质分歧', '【分歧状态】' + QUALIFIED[0]]
        self.assertFalse(all(C.converged(o) for o in outs))

    def test_plain_agreement_still_counts(self):
        for text in ('【分歧状态】无实质分歧', '【分歧状态】无实质分歧。', '【分歧状态】没有实质性分歧',
                     '【分歧状态】无实质分歧（方案细节另定）', '【分歧状态】无实质分歧，执行顺序可调整。',
                     '【分歧状态】无实质分歧（已经没有分歧）', '### 五、【分歧状态】\n\n无实质分歧',
                     '**分歧状态**\r\n\r\n无实质分歧'):
            with self.subTest(text=text):
                self.assertEqual(C.disagreement(text), 'agree')

    def test_remaining_disagreement_with_a_reason_is_a_challenge_but_none_is_not(self):
        self.assertEqual(C.disagreement('【分歧状态】仍有分歧：证据来源'), 'challenge')
        for reason in ('无', '没有', '无。', '没有。', '不再有争议', '已无分歧'):
            with self.subTest(reason=reason):
                self.assertIsNone(C.disagreement('【分歧状态】仍有分歧：' + reason))
                self.assertFalse(C.converged('【分歧状态】仍有分歧：' + reason))


class ConfigDetectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / 'install' / '会商台'
        self.home.mkdir(parents=True)
        self.codex = self.root / 'codex'
        self.codex.mkdir()
        self.ag = self.root / 'ag'
        self.ag.mkdir()
        for p in (patch.object(C, 'HOME', str(self.home)), patch.object(C, 'AG_DIR', str(self.ag)),
                  patch.dict(os.environ, {'CODEX_HOME': str(self.codex)})):
            p.start()
            self.addCleanup(p.stop)

    def toml(self, text, encoding='utf-8'):
        (self.codex / 'config.toml').write_bytes(text.encode(encoding))
        return C.codex_has_council()

    def test_absolute_path_to_this_installation_counts(self):
        script = (self.home / 'mcp_server.py').as_posix()
        self.assertTrue(self.toml(f"[mcp_servers.ai-council]\ncommand = 'python'\nargs = ['{script}']\n"))

    def test_codex_rejects_disabled_commented_and_unrelated_entries(self):
        self.assertFalse(self.toml('[mcp_servers.ai-council]\nenabled = false\nargs = ["mcp_server.py"]\n'))
        self.assertFalse(self.toml('# [mcp_servers.ai-council]\n# args = ["mcp_server.py"]\n'))
        self.assertFalse(self.toml('[mcp_servers.other]\nargs = ["D:/tools/other/mcp_server.py"]\n'))
        self.assertFalse(self.toml('[mcp_servers.council-notes]\ncommand = "node"\nargs = ["notes.js"]\n'))
        self.assertFalse(self.toml('[mcp_servers.node_repl]\ncommand = "x"\n'))

    def test_codex_reads_a_file_with_a_bom_and_enabled_true(self):
        script = (self.home / 'mcp_server.py').as_posix()
        self.assertTrue(self.toml(f'[mcp_servers.x]\nenabled = true\nargs = ["{script}"]\n', 'utf-8-sig'))

    def test_codex_fallback_parser_without_tomllib_agrees(self):
        import builtins
        real_import = builtins.__import__
        def no_tomllib(name, *args, **kwargs):
            if name == 'tomllib':
                raise ImportError(name)
            return real_import(name, *args, **kwargs)
        script = (self.home / 'mcp_server.py').as_posix()
        cases = [(f"[mcp_servers.ai-council]\ncommand = 'python'\nargs = ['{script}']\n", True),
                 ('[mcp_servers.a]\nenabled = false\nargs = ["mcp_server.py"]\n', False),
                 ('# [mcp_servers.a]\n# args = ["mcp_server.py"]\n', False),
                 ('[mcp_servers.a]\nargs = ["other/mcp_server.py"]\n', False)]
        with patch.object(builtins, '__import__', no_tomllib):
            for text, expected in cases:
                with self.subTest(text=text):
                    self.assertEqual(self.toml(text), expected)

    def test_antigravity_json(self):
        def write(data, encoding='utf-8'):
            (self.ag / 'mcp_config.json').write_bytes(json.dumps(data, ensure_ascii=False).encode(encoding))
            return C.ag_has_council()
        ours = {'command': 'python', 'args': [(self.home / 'mcp_server.py').as_posix()]}
        self.assertTrue(write({'mcpServers': {'ai-council': ours}}))
        self.assertTrue(write({'mcpServers': {'x': ours}}, 'utf-8-sig'))
        self.assertFalse(write({'mcpServers': {'ai-council': dict(ours, disabled=True)}}))
        self.assertFalse(write({'mcpServers': {'ai-council': dict(ours, enabled=False)}}))
        self.assertFalse(write({'mcpServers': {'council': {'command': 'node', 'args': ['x.js']}}}))
        self.assertFalse(write({'mcpServers': {'other': {'args': ['D:/tools/other/mcp_server.py']}}}))
        (self.ag / 'mcp_config.json').write_text('{broken', encoding='utf-8')
        self.assertFalse(C.ag_has_council())


class RunEnv:
    def setUpRun(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.records = root / 'records'
        self.records.mkdir()
        overrides = patch.multiple(C, REC_DIR=str(self.records), TOPIC_DIR=str(root / 'topics'),
                                   WORK_DIR=str(root / 'work'), KEEP_FILE=str(root / 'keep.json'),
                                   HOME=str(root), PANEL_ON=False, DEPTH=0, codex_weekly_used=lambda: None)
        overrides.start()
        self.addCleanup(overrides.stop)


class DebateResumeTests(RunEnv, unittest.TestCase):
    def setUp(self):
        self.setUpRun()

    def test_round_where_every_seat_failed_can_be_resumed(self):
        d = C.create_debate_job('全员失败', rounds=1, a='mock', b='claude', moderator='none', verify=False)
        calls = []
        failing = [True]
        def answer(p, prompt, **kw):
            round_no = 1 if calls.count(p.engine) >= 1 else 0
            calls.append(p.engine)
            if round_no == 1 and failing[0]:
                raise C.CouncilError('第一轮全部超时')
            return {'text': f'answer-{p.engine}-{len(calls)}\n【分歧状态】仍有分歧：x'}
        with patch.object(C.Participant, 'ask', answer):
            with self.assertRaises(C.CouncilError):
                C.run_job(d)
            st = C.read_job_status(d)
            self.assertEqual((st['state'], st['partial_round']), ('error', 1))
            self.assertIsInstance(st['partial_offset'], int)
            before = len(calls)
            failing[0] = False
            C.run_job(d)
        self.assertEqual(len(calls) - before, 2)       # 只重跑第 1 轮的两个席位
        self.assertEqual(C.read_job_status(d)['state'], 'done')
        text = Path(d, 'transcript.md').read_text(encoding='utf-8')
        self.assertEqual(text.count('## 第 0 轮'), 1)
        self.assertEqual(text.count('## 第 1 轮'), 1)
        self.assertEqual(text.count('answer-mock-1'), 1)
        self.assertNotIn('第一轮全部超时', text)

    def test_interrupted_moderator_summary_resumes_with_only_the_moderator(self):
        d = C.create_debate_job('总结中断', rounds=1, a='mock', b='claude', moderator='mock', verify=False)
        seat_calls, mod_calls = [], []
        state = {'interrupt': True}
        def answer(p, prompt, **kw):
            if kw.get('persist') is False:       # 主持人调用
                mod_calls.append(p.engine)
                if state['interrupt']:
                    raise RuntimeError('总结时被中断')
                return {'text': '主持人总结正文'}
            seat_calls.append(p.engine)
            return {'text': f'answer-{p.engine}-{len(seat_calls)}\n【分歧状态】仍有分歧：x'}
        with patch.object(C.Participant, 'ask', answer):
            with self.assertRaises(C.CouncilError):
                C.run_job(d)
            st = C.read_job_status(d)
            self.assertEqual((st['state'], st['partial_round']), ('error', 1))
            self.assertEqual(len(seat_calls), 4)
            state['interrupt'] = False
            C.run_job(d)
        self.assertEqual(len(seat_calls), 4)           # 席位一个都没重跑
        self.assertEqual(len(mod_calls), 2)
        self.assertEqual(C.read_job_status(d)['state'], 'done')
        text = Path(d, 'transcript.md').read_text(encoding='utf-8')
        for n in range(1, 5):
            self.assertEqual(text.count(f'answer-{"mock" if n in (1, 3) else "claude"}-{n}'), 1)
        self.assertEqual(text.count('## 第 0 轮'), 1)
        self.assertEqual(text.count('## 第 1 轮'), 1)
        self.assertEqual(text.count('## 主持人总结'), 1)
        self.assertIn('主持人总结正文', Path(d, 'summary.md').read_text(encoding='utf-8'))

    def test_stale_exited_runner_in_the_summary_stage_may_restart(self):
        d = C.create_debate_job('退出', rounds=0, a='mock', b='mock', moderator='mock', verify=False)
        st = {'state': 'running', 'stale_reason': 'exited', 'partial_round': 0, 'partial_offset': 3,
              'progress_detail': {'stage': 'summary'}}
        C._require_runner_start(d, st)                  # 不抛错
        C._require_runner_start(d, dict(st, progress_detail={'stage': 'verify'}))
        with self.assertRaises(C.CouncilError):
            C._require_runner_start(d, dict(st, progress_detail={'stage': 'done'}))
        with self.assertRaises(C.CouncilError):
            C._require_runner_start(d, dict(st, partial_round=None))


class SettingsAndTextTests(RunEnv, unittest.TestCase):
    def setUp(self):
        self.setUpRun()

    def test_b4_boolean_rounds_are_rejected(self):
        cfg = Path(C.WORK_DIR).parent / 'config.json'
        cfg.write_text('{}', encoding='utf-8')
        with patch.object(C, 'CFG_PATH', str(cfg)):
            for bad in (True, False, 2.0, '2'):
                with self.subTest(bad=bad):
                    with self.assertRaises(C.CouncilError):
                        C._write_settings_patch({'debate': {'rounds': bad}})
            C._write_settings_patch({'debate': {'rounds': 2}})
        self.assertEqual(json.loads(cfg.read_text(encoding='utf-8'))['debate']['rounds'], 2)

    def test_b5_status_and_list_follow_the_interface_language(self):
        d = C.create_ask_job('mock', '语言')
        C.set_status(d, state='done', progress='完成')
        for lang, word in (('zh', '完成'), ('en', 'Done'), ('ko', '완료')):
            with self.subTest(lang=lang), patch.object(C, 'load_cfg', return_value=dict(C.load_cfg(), panel={'lang': lang})):
                self.assertIn(word, C.status_label(C.read_job_status(d)))
                self.assertIn(word, C.list_text())
        with patch.object(C, 'load_cfg', return_value=dict(C.load_cfg(), panel={'lang': 'en'})):
            text = C.status_text(d)
            self.assertIn('Status:', text)
            self.assertNotIn('状态', text)
            self.assertIn('Recent sessions', MCP.tool_call('council_list', {})[0])
        with patch.object(C, 'load_cfg', return_value=dict(C.load_cfg(), panel={'lang': 'zh'})):
            self.assertIn('状态：', C.status_text(d))
            self.assertIn('【最近的会商】', MCP.tool_call('council_list', {})[0])

    def test_b5_result_tail_and_errors_are_translated(self):
        d = C.create_ask_job('mock', '尾部', thread='话题甲')
        C.run_job(d)
        with patch.object(C, 'load_cfg', return_value=dict(C.load_cfg(), panel={'lang': 'en'})):
            tail = C.result_text(d)
            self.assertIn('Topic: 话题甲', tail)
            self.assertNotIn('继续问时用同一个话题名', tail)
            with self.assertRaisesRegex(C.CouncilError, 'cannot be empty'):
                C.create_debate_job('', a='mock', b='mock')
            with self.assertRaisesRegex(C.CouncilError, 'must be 0'):
                C.create_debate_job('问', rounds=9, a='mock', b='mock')
            with self.assertRaisesRegex(C.CouncilError, 'Topic not found'):
                C.topic_timeline('不存在的话题')
        with patch.object(C, 'load_cfg', return_value=dict(C.load_cfg(), panel={'lang': 'ko'})):
            with self.assertRaisesRegex(C.CouncilError, '질문'):
                C.create_debate_job('', a='mock', b='mock')

    def test_b5_topic_timeline_is_translated(self):
        d = C.create_ask_job('mock', '时间线', thread='线')
        C.run_job(d)
        with patch.object(C, 'load_cfg', return_value=dict(C.load_cfg(), panel={'lang': 'en'})):
            text = C.topic_timeline('线')
            self.assertIn('Topic: 线', text)
            self.assertIn('[Question', text)
            self.assertNotIn('【提问', text)
        with patch.object(C, 'load_cfg', return_value=dict(C.load_cfg(), panel={'lang': 'zh'})):
            text = C.topic_timeline('线')
            self.assertIn('话题：线', text)
            self.assertIn('【提问', text)

    def test_b5_debate_progress_is_translated_and_zh_is_unchanged(self):
        seen = []
        original = C.set_status
        def spy(directory, **values):
            original(directory, **values)
            if values.get('progress'):
                seen.append(values['progress'])
        for lang in ('zh', 'en'):
            seen.clear()
            with patch.object(C, 'load_cfg', return_value=dict(C.load_cfg(), panel={'lang': lang})), \
                    patch.object(C, 'set_status', spy):
                d = C.create_debate_job('进度' + lang, rounds=0, a='mock', b='mock', moderator='mock', verify=False)
                C.run_job(d)
            joined = '\n'.join(seen)
            if lang == 'zh':
                self.assertIn('第 0 轮（独立作答）', joined)
                self.assertIn('主持人总结中', joined)
            else:
                self.assertIn('Round 0 (Independent answers)', joined)
                self.assertIn('Moderator summarizing', joined)
                self.assertNotIn('第 0 轮', joined)

    def test_b6_threads_text_has_no_none_or_blank_fields(self):
        topics = Path(C.TOPIC_DIR)
        topics.mkdir(parents=True, exist_ok=True)
        C.wjson(topics / '甲.json', {'name': '甲', 'sessions': {'codex': {'model': None, 'id': 'a'}}})
        C.wjson(topics / '乙.json', {'name': '乙', 'sessions': {}})
        C.wjson(topics / '丙.json', {'name': '丙', 'updated': '2026-01-02 03:04:05',
                                    'sessions': {'codex': {'model': 'gpt-x', 'id': 'a'}}})
        text = C.threads_text()
        self.assertNotIn('None', text)
        rows = {line.split('　')[0]: line for line in text.splitlines()}
        self.assertIn('参与：codex', rows['甲'])
        self.assertIn('最近：—', rows['甲'])
        self.assertIn('参与：—', rows['乙'])
        self.assertIn('codex（gpt-x）', rows['丙'])
        self.assertIn('2026-01-02', rows['丙'])

    def test_b7_mcp_arguments_are_validated(self):
        for args in ({}, {'target': ''}, {'target': 5}):
            with self.subTest(args=args), self.assertRaises(C.CouncilError):
                MCP.tool_call('council_ask', dict(args, prompt='q'))
        with self.assertRaises(C.CouncilError):
            MCP.tool_call('council_debate', {})
        for bad in ('abc', -1, 0, True, 1.5, '-3'):
            with self.subTest(limit=bad), self.assertRaises(C.CouncilError):
                MCP.tool_call('council_list', {'limit': bad})
        self.assertEqual(MCP.list_limit(None), 10)
        self.assertEqual(MCP.list_limit('3'), 3)
        self.assertEqual(MCP.list_limit(1), 1)
        with patch.object(C, 'load_cfg', return_value=dict(C.load_cfg(), panel={'lang': 'en'})):
            with self.assertRaisesRegex(C.CouncilError, 'integer'):
                MCP.list_limit('abc')
            with self.assertRaisesRegex(C.CouncilError, 'Required'):
                MCP.tool_call('council_ask', {'prompt': 'q'})
        MCP.tool_call('council_list', {'limit': 1})

    def test_b8_bring_to_a_missing_topic_leaves_no_lock_file(self):
        Path(C.TOPIC_DIR).mkdir(parents=True, exist_ok=True)
        with self.assertRaises(C.CouncilError):
            C.add_topic_note('不存在的话题', '一段总结', 'Codex')
        self.assertEqual([p.name for p in Path(C.TOPIC_DIR).iterdir()], [])

    def test_b9_punctuation_only_topic_names_stay_distinct(self):
        self.assertNotEqual(C._normalized_topic_name('。。。'), C._normalized_topic_name('！！！'))
        self.assertEqual(C._normalized_topic_name('。。。'), '。。。')
        self.assertEqual(C._normalized_topic_name('「方案 A」。'), '方案A')
        self.assertNotEqual(C.thread_paths('。。。')[0], C.thread_paths('！！！')[0])


if __name__ == '__main__':
    unittest.main()
