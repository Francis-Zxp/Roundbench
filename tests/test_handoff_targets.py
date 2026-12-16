"""v4.5：换到 Codex / Antigravity 接着做、带回时记下来源、council_topic 接回来。
测试里一律模拟启动：不会真的开 Codex、不会碰 Antigravity、不会改剪贴板、不会写真实数据。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import council
import mcp_server as m
from test_seen import CouncilEnv

BRIEF = '# 示例修改\n任务：把第 3 节改短\n已改：a.py'


class HandoffTargetTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.ho_dir = self.root / '交接'
        self.proj = tempfile.TemporaryDirectory(prefix='proj ')
        self.addCleanup(self.proj.cleanup)
        self.cfg = self.root / 'config.toml'
        self.cfg.write_text('[mcp_servers.node_repl]\ncommand = "x"\n', encoding='utf-8')
        self.calls = []
        p = patch.multiple(council, HANDOFF_DIR=str(self.ho_dir), AG_DIR=str(self.root / 'ag'),
                           codex_home_config=lambda: str(self.cfg),
                           find_codex=lambda: ['codex.exe'], IS_WIN=True,
                           spawn_window=lambda args, cwd, new_console: self.calls.append((list(args), cwd, new_console)))
        p.start()
        self.addCleanup(p.stop)
        w = patch.object(council.shutil, 'which', lambda n: r'C:\wt.exe' if n == 'wt' else None)
        w.start()
        self.addCleanup(w.stop)

    def topic_json(self, name):
        return json.loads(Path(council.thread_paths(name)[0]).read_text(encoding='utf-8'))

    # ---- 交给 Codex
    def test_codex_opens_a_terminal_in_the_project_and_binds_a_topic(self):
        with patch.dict(m.CLIENT, {'name': 'claude-code'}):
            text, failed = m.tool_call('council_handoff', {'brief': BRIEF, 'target': 'codex', 'project_dir': self.proj.name})
        self.assertFalse(failed)
        (args, cwd, new_console), = self.calls
        folder = os.path.normpath(self.proj.name)
        self.assertEqual(args[:5], [r'C:\wt.exe', '-d', folder, '--title', 'Roundbench 交接 · 示例修改'])
        self.assertEqual(args[5:8], ['codex.exe', '-C', folder])
        first = args[-1]
        self.assertEqual((cwd, new_console), (folder, False))
        files = list(self.ho_dir.glob('*.md'))
        self.assertEqual(len(files), 1)
        self.assertIn(str(files[0]), first)
        self.assertNotIn(';', first)                      # wt 用分号分隔多条命令
        self.assertLess(len(first) - len(str(files[0])), 100)  # 不把安装路径长度算进首句正文
        saved = files[0].read_text(encoding='utf-8')
        self.assertTrue(saved.startswith(BRIEF))
        self.assertIn('## 做完以后（Roundbench 话题：示例修改）', saved)
        self.assertIn('点“带回”，选 Codex', saved)        # 配置里没有 Roundbench：让用户手动带回
        info = self.topic_json('示例修改')
        self.assertEqual(info['handoffs'][0]['to'], 'codex')
        self.assertEqual(info['handoffs'][0]['file'], str(files[0]))
        self.assertIn('示例修改', text)
        self.assertIn(str(files[0]), text)

    def test_codex_with_council_in_its_config_is_told_to_call_the_tool(self):
        script = (Path(council.HOME) / 'mcp_server.py').as_posix()
        self.cfg.write_text(f'[mcp_servers.ai-council]\ncommand = "python"\nargs = ["{script}"]\n', encoding='utf-8')
        r = council.handoff_to('codex', BRIEF, self.proj.name, '我的话题')
        self.assertTrue(r['mcp'])
        saved = Path(r['file']).read_text(encoding='utf-8')
        self.assertIn('council_handoff', saved)
        self.assertIn('mode="return"，topic="我的话题"', saved)
        self.assertEqual(r['topic'], '我的话题')

    def test_both_tools_recognize_the_old_and_new_configuration_names(self):
        ag = Path(council.AG_DIR)
        ag.mkdir()
        for name in ('白宫', 'ai-council', 'Roundbench', '라운드벤치', 'unrelated'):
            with self.subTest(name=name):
                script = 'other_tool.py' if name == 'unrelated' else (Path(council.HOME) / 'mcp_server.py').as_posix()
                self.cfg.write_text(f'[mcp_servers."{name}"]\ncommand = "python"\nargs = ["{script}"]\n', encoding='utf-8')
                (ag / 'mcp_config.json').write_text(json.dumps({'mcpServers': {name: {'command': 'python', 'args': [script]}}},
                                                               ensure_ascii=False), encoding='utf-8')
                self.assertEqual(council.codex_has_council(), name != 'unrelated')
                self.assertEqual(council.ag_has_council(), name != 'unrelated')

    def test_codex_without_windows_terminal_uses_a_new_console(self):
        with patch.object(council.shutil, 'which', lambda n: None):
            r = council.handoff_to('codex', BRIEF, self.proj.name)
        (args, cwd, new_console), = self.calls
        self.assertEqual(args[:3], ['codex.exe', '-C', os.path.normpath(self.proj.name)])
        self.assertTrue(new_console)
        self.assertEqual(r['how'], 'console')

    def test_codex_environment_is_not_marked_as_nested(self):
        with patch.dict(os.environ, {'AI_COUNCIL_DEPTH': '1', 'CLAUDE_CODE_SESSION': 'x', 'KEEP_ME': 'y'}):
            env = council.handoff_env()
        self.assertNotIn('AI_COUNCIL_DEPTH', env)
        self.assertNotIn('CLAUDE_CODE_SESSION', env)
        self.assertEqual(env['KEEP_ME'], 'y')

    def test_semicolon_in_the_folder_is_refused_before_anything_starts(self):
        d = Path(self.proj.name) / 'a;b'
        d.mkdir()
        with self.assertRaisesRegex(council.CouncilError, '分号'):
            council.handoff_to('codex', BRIEF, str(d))
        self.assertEqual(self.calls, [])
        self.assertFalse(self.ho_dir.exists())
        self.assertEqual(list(self.topics.iterdir()), [])

    def test_launch_failure_preserves_a_draft_without_claiming_delivery(self):
        with patch.object(council, 'launch_codex', side_effect=OSError('launch failed')), \
                patch.object(council, 'topic_flow') as flow:
            with self.assertRaisesRegex(council.CouncilError, '已保存草稿') as err:
                council.handoff_to('codex', BRIEF, self.proj.name, '重试')
            draft, = self.ho_dir.glob('*.md')
            self.assertIn(str(draft), str(err.exception))
            self.assertIn(BRIEF, draft.read_text(encoding='utf-8'))
            self.assertFalse(self.topic_json('重试').get('handoffs'))
            flow.assert_not_called()

    def test_simultaneous_briefs_keep_their_own_contents(self):
        import datetime
        from concurrent.futures import ThreadPoolExecutor
        fixed = datetime.datetime(2026, 11, 30)
        with patch.object(council.dt, 'datetime', wraps=datetime.datetime) as clock, ThreadPoolExecutor(8) as pool:
            clock.now.return_value = fixed
            texts = [f'brief {i}' for i in range(24)]
            files = list(pool.map(lambda t: council.save_handoff_file('same', 'codex', t), texts))
        self.assertEqual(len(set(files)), len(texts))
        self.assertEqual([Path(f).read_text(encoding='utf-8') for f in files], texts)

    # ---- 交给 Antigravity
    def ag_patches(self, hub=True, conv='conv-123'):
        sent = []

        def cli(args, log_path=None, timeout=90, extra_env=None, *, cancelled=None, expected_hub=None):
            sent.append((list(args), extra_env))
            return 0, {'response': {'newConversation': {'conversationId': conv}}}, {'httpPort': 1}
        ps = [patch.object(council, 'ag_exe', lambda *a, **kw: r'C:\ag\language_server.exe'),
              patch.object(council, 'ag_hub', (lambda deadline=None: {'httpPort': 1, 'pid': 1}) if hub else
                           (lambda deadline=None: (_ for _ in ()).throw(council.CouncilError(council.AG_NOT_RUNNING)))),
              patch.object(council, 'ag_rpc', return_value={'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (High)'}]}),
              patch.object(council, 'ag_cli', cli), patch.object(council, 'ag_project_id', lambda hub, log=None, root=None, cancelled=None: None),
              patch.object(council, 'focus_antigravity', lambda: self.calls.append('focus') or True)]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        return sent

    def test_warm_handoff_uses_default_auto_start_path(self):
        self.assertIs(council.load_cfg()['antigravity']['auto_start'], True)
        sent = self.ag_patches()
        with patch.object(council, 'ag_app_running', side_effect=AssertionError), \
                patch.object(council.subprocess, 'Popen', side_effect=AssertionError):
            council.handoff_to('antigravity', BRIEF)
        self.assertEqual([args[0] for args, _ in sent], ['new-conversation'])

    def test_antigravity_gets_a_new_conversation_without_the_readonly_prefix(self):
        sent = self.ag_patches()
        r = council.handoff_to('gemini', BRIEF, self.proj.name, '示例修改')
        (args, env), = sent
        self.assertEqual(args[0], 'new-conversation')
        self.assertEqual(args[1], '--model=gemini-4-hydrogen-high')
        self.assertEqual(args[2], '--title=Roundbench 交接·示例修改')
        self.assertIn(r['file'], args[3])
        self.assertIn(BRIEF, Path(r['file']).read_text(encoding='utf-8'))
        self.assertNotIn('把第 3 节改短', ' '.join(args))
        self.assertIn('项目目录：', args[3])
        self.assertNotIn(council.AG_READONLY, args[3])
        self.assertEqual((r['how'], r['conv'], r['launched']), ('sent', 'conv-123', True))
        self.assertIn('focus', self.calls)               # 窗口提到前面
        self.assertEqual(self.topic_json('示例修改')['handoffs'][0]['to'], 'antigravity')

    def test_antigravity_long_brief_is_sent_as_a_file_pointer(self):
        sent = self.ag_patches()
        r = council.handoff_to('antigravity', BRIEF + '\n' + '长' * 13000, None, '长简报')
        body = sent[0][0][3]
        self.assertIn(r['file'], body)
        self.assertLess(len(body), 400)
        self.assertNotIn(council.AG_READONLY, body)

    def test_antigravity_without_a_topic_keeps_short_brief_out_of_title_and_file_pointer(self):
        sent = self.ag_patches()
        brief = 'private short request'
        result = council.handoff_to('antigravity', brief)
        self.assertNotIn(brief, ' '.join(sent[0][0]))
        self.assertIn(result['file'], sent[0][0][-1])
        self.assertIn(brief, Path(result['file']).read_text(encoding='utf-8'))

    def test_antigravity_not_open_copies_the_brief_and_opens_the_app(self):
        self.enterContext(patch.dict(council.DEFAULTS['antigravity'], auto_start=False))
        sent = self.ag_patches(hub=False)
        with patch.object(council, 'copy_file_to_clipboard', lambda p: self.calls.append(('clip', p)) or True):
            r = council.handoff_to('antigravity', BRIEF, None, '没开')
        self.assertEqual(sent, [])
        self.assertEqual((r['how'], r['launched']), ('clipboard', False))
        self.assertIn(('clip', r['file']), self.calls)
        self.assertIn('focus', self.calls)
        self.assertIn('粘贴', council.handoff_result_text(r))

    # ---- 预览绝不写真实数据、不启动程序
    def test_preview_only_saves_a_file_in_its_own_sandbox(self):
        sent = self.ag_patches()
        council.SEEN_MEMORY[0] = {}
        for target in ('codex', 'antigravity'):
            r = council.handoff_to(target, BRIEF, None, '预览话题')
            self.assertEqual((r['how'], r['launched']), ('preview', False))
            self.assertTrue(Path(r['file']).resolve().is_relative_to(self.ho_dir.resolve()))
        self.assertEqual(self.calls, [])
        self.assertEqual(sent, [])
        self.assertTrue(council.handoff_targets_info()['preview'])

    def test_bad_target_and_empty_brief(self):
        with self.assertRaisesRegex(council.CouncilError, 'target'):
            council.handoff_to('claude', BRIEF)
        with self.assertRaises(council.CouncilError):
            council.handoff_to('codex', '   ')
        with self.assertRaisesRegex(council.CouncilError, '项目目录'):
            council.handoff_to('codex', BRIEF, r'Z:\没有这个目录')
        with self.assertRaisesRegex(council.CouncilError, 'target'):
            m.tool_call('council_handoff', {'brief': BRIEF, 'target': 'grok'})
        self.assertEqual(self.calls, [])

    def test_targets_info_says_why_a_target_is_unavailable(self):
        def no_codex():
            raise council.CouncilError('x')
        with patch.dict(council.DEFAULTS['antigravity'], auto_start=False), \
                patch.object(council, 'find_codex', no_codex), patch.object(council, 'ag_exe', lambda: 'x'), \
                patch.object(council, 'ag_hub', lambda: (_ for _ in ()).throw(council.CouncilError('closed'))):
            t = {x['id']: x for x in council.handoff_targets_info()['targets']}
        self.assertTrue(t['claude']['ok'])
        self.assertEqual((t['codex']['ok'], t['codex']['why']), (False, 'missing'))
        self.assertEqual((t['antigravity']['ok'], t['antigravity']['why']), (False, 'closed'))
        self.ag_patches()
        t = {x['id']: x for x in council.handoff_targets_info()['targets']}
        self.assertTrue(t['codex']['ok'] and t['antigravity']['ok'])


class BringBackTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.name = '示例修改'
        jp, self.mp, _ = council.thread_paths(self.name)
        Path(jp).write_text(json.dumps({'name': self.name, 'created': '2026-11-28 10:00:00', 'sessions': {}}), encoding='utf-8')
        Path(self.mp).write_text('\n## 2026-11-28 10:00:00 · 终端 → Codex · gpt\n\n第一问\n\n### 回复\n\n第一答\n', encoding='utf-8')
        self.jp = Path(jp)

    def test_manual_bring_records_who_and_which_files(self):
        council.add_topic_note(self.name, '第 3 节改短了', 'Codex', ['a.py', '- b.py', 'a.py', ''], 'codex')
        note = json.loads(self.jp.read_text(encoding='utf-8'))['notes'][0]
        self.assertEqual((note['from'], note['engine'], note['files']), ('Codex', 'codex', ['a.py', 'b.py']))
        md = Path(self.mp).read_text(encoding='utf-8')
        self.assertIn(' · 带回 · Codex\n', md)
        self.assertTrue(md.endswith('第 3 节改短了\n\n改过的文件：\n- a.py\n- b.py\n'))
        self.assertEqual(council.topic_turns(md), 1)      # 带回不算问答轮数

    def test_source_is_recognised_from_the_client_name(self):
        for src, eng in (('Codex', 'codex'), ('Claude Code', 'claude'), ('Gemini', 'antigravity'), ('Antigravity', 'antigravity'),
                         ('Claude 桌面端（聊天）', 'claude'), ('随便什么', '')):
            self.assertEqual(council.member_of(src), eng, src)
        council.add_topic_note(self.name, '进展', 'Antigravity')
        self.assertEqual(json.loads(self.jp.read_text(encoding='utf-8'))['notes'][0].get('engine'), 'antigravity')
        council.add_topic_note(self.name, '进展', '其他')
        self.assertNotIn('engine', json.loads(self.jp.read_text(encoding='utf-8'))['notes'][1])

    def test_return_mode_passes_files_and_by(self):
        with patch.dict(m.CLIENT, {'name': 'codex-mcp-client'}):
            m.tool_call('council_handoff', {'brief': '改完了', 'mode': 'return', 'topic': self.name, 'files': ['x.py']})
        with patch.dict(m.CLIENT, {'name': 'codex-mcp-client'}):
            m.tool_call('council_handoff', {'brief': '又改了', 'mode': 'return', 'topic': self.name, 'by': 'Antigravity'})
        notes = json.loads(self.jp.read_text(encoding='utf-8'))['notes']
        self.assertEqual([(n['from'], n.get('engine'), n.get('files')) for n in notes],
                         [('Codex', 'codex', ['x.py']), ('Antigravity', 'antigravity', None)])

    def test_next_member_sees_files_in_the_preamble(self):
        council.add_topic_note(self.name, '改完了', 'Codex', ['x.py'])
        pre, n = council.notes_preamble(json.loads(self.jp.read_text(encoding='utf-8')), 'claude')
        self.assertIn('· Codex\n改完了\n\n改过的文件：\n- x.py', pre)
        self.assertEqual(n, 1)

    def test_council_topic_lists_every_entry_with_its_source(self):
        rid = self.record('20261128-100000-问-第一问', '2026-11-28 10:00:00', thread=self.name,
                          prompt='第一问', target={'engine': 'codex', 'model': 'gpt', 'effort': 'high'})
        (self.records / rid / 'answer.md').write_text('第一答', encoding='utf-8')
        council.add_topic_note(self.name, '第 3 节改短了', 'Codex', ['a.py'])
        council.add_topic_note(self.name, '核对了引用', 'Antigravity')
        text, failed = m.tool_call('council_topic', {'topic': self.name})
        self.assertFalse(failed)
        self.assertIn('话题：示例修改（1 轮问答，2 次带回）', text)
        self.assertIn('【提问 · 终端 → Codex · gpt · high · 11-28 10:00】', text)
        self.assertIn('第一问', text)
        self.assertIn('第一答', text)
        self.assertRegex(text, r'【带回 · Codex · \d\d-\d\d \d\d:\d\d】\n第 3 节改短了\n\n改过的文件：\n- a.py')
        self.assertRegex(text, r'【带回 · Antigravity · \d\d-\d\d \d\d:\d\d】\n核对了引用')
        self.assertLess(text.index('【提问'), text.index('【带回 · Codex'))

    def test_council_topic_shows_handoffs_and_truncates_unless_full(self):
        jp = self.jp
        info = json.loads(jp.read_text(encoding='utf-8'))
        info['handoffs'] = [{'at': '2026-11-28 21:40:00', 'to': 'codex', 'file': 'x', 'dir': ''}]
        jp.write_text(json.dumps(info), encoding='utf-8')
        Path(self.mp).write_text('\n## 2026-11-28 10:00:00 · 终端 → Codex\n\n问\n\n### 回复\n\n' + '长' * 3000 + '\n', encoding='utf-8')
        short = council.topic_timeline(self.name)
        self.assertIn('交出去过：11-28 21:40 → Codex', short)
        self.assertIn('略', short)
        self.assertNotIn('略', council.topic_timeline(self.name, True))

    def test_council_topic_errors(self):
        with self.assertRaisesRegex(council.CouncilError, '找不到这个话题'):
            council.topic_timeline('没有这个话题')
        with self.assertRaises(council.CouncilError):
            council.topic_timeline('')
        self.assertIn('council_topic', {t['name'] for t in m.TOOLS})
        self.assertIn('council_topic', m.INSTRUCTIONS)
        self.assertIn('target=codex', m.INSTRUCTIONS)


if __name__ == '__main__':
    unittest.main()
