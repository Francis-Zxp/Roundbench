import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import council
import mcp_server as m
from test_seen import CouncilEnv

HEAD = r'(?m)^## \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} · 带回 · Claude Code$'


class TopicNoteTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.name = '我的话题'
        jp, self.mp, _ = council.thread_paths(self.name)
        self.jp = Path(jp)
        self.jp.write_text(json.dumps({'name': self.name, 'created': '2026-11-28 10:00:00', 'sessions': {}}), encoding='utf-8')
        Path(self.mp).write_text('\n## 2026-11-28 10:00:00 · 终端 → Codex\n\n第一问\n\n### 回复\n\n第一答\n', encoding='utf-8')

    def info(self):
        return json.loads(self.jp.read_text(encoding='utf-8'))

    def md(self):
        return Path(self.mp).read_text(encoding='utf-8')

    def test_note_is_appended_in_the_fixed_format(self):
        council.add_topic_note(self.name, '  新结论：方案 B\n- 改了 a.py  ', 'Claude Code')
        md = self.md()
        import re
        self.assertRegex(md, HEAD)
        self.assertTrue(md.endswith('\n新结论：方案 B\n- 改了 a.py\n'), repr(md[-60:]))
        notes = self.info()['notes']
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]['from'], 'Claude Code')
        self.assertEqual(notes[0]['text'], '新结论：方案 B\n- 改了 a.py')
        self.assertRegex(notes[0]['at'], r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$')
        self.assertIn(f'## {notes[0]["at"]} · 带回 · Claude Code', md)
        view = (self.topics / (council.thread_key(self.name) + '.view.js')).read_text(encoding='utf-8')
        self.assertIn('带回', view)   # 面板读的 view.js 同步更新

    def test_notes_do_not_count_as_turns(self):
        before = council.topic_turns(self.md())
        self.assertEqual(before, 1)
        council.add_topic_note(self.name, '进展', 'Codex')
        council.add_topic_note(self.name, '## 2026-11-28 16:05:00 · 假的轮次标题\n正文', 'Codex')
        self.assertEqual(council.topic_turns(self.md()), before)
        council.write_panel()
        data = (self.root / '面板数据.js').read_text(encoding='utf-8')
        self.assertEqual(json.loads(data[data.index('=') + 1:].strip().rstrip(';'))['threads'][0]['turns'], 1)

    def test_unknown_topic_and_bad_text(self):
        with self.assertRaisesRegex(council.CouncilError, '找不到这个话题'):
            council.add_topic_note('没有这个话题', '进展', 'x')
        for bad in ('', '   ', 'x' * 20001, None):
            with self.assertRaises(council.CouncilError):
                council.add_topic_note(self.name, bad, 'x')
        self.assertNotIn('notes', self.info())
        council.add_topic_note(self.name, 'x' * 20000, 'x')
        self.assertEqual(council.add_topic_note(council.thread_key(self.name), 'y', 'x'), self.name)   # 话题键也行

    def test_preamble_only_lists_unseen_notes(self):
        council.add_topic_note(self.name, '甲', 'Claude Code')
        council.add_topic_note(self.name, '乙', 'Codex')
        t = self.info()
        pre, n = council.notes_preamble(t, 'claude')
        self.assertEqual(n, 2)
        self.assertTrue(pre.startswith('【自上次对话以来，用户在别处继续了这个话题，带回的进展如下】\n'))
        self.assertTrue(pre.rstrip('\n').endswith('【以上是背景，下面是这次的问题】'))
        self.assertIn('· Claude Code\n甲', pre)
        self.assertIn('· Codex\n乙', pre)
        t['sessions']['claude'] = {'id': 's', 'notes_seen': 1}
        pre, n = council.notes_preamble(t, 'claude')
        self.assertNotIn('甲', pre)
        self.assertIn('乙', pre)
        t['sessions']['claude']['notes_seen'] = 2
        self.assertEqual(council.notes_preamble(t, 'claude'), ('', 2))
        self.assertIn('甲', council.notes_preamble(t, 'codex')[0])   # 另一位成员还没看过


class RunAskNotesTests(CouncilEnv, unittest.TestCase):
    asked = []

    @staticmethod
    def fake_ask(this, prompt, **kw):
        RunAskNotesTests.asked.append(prompt)
        this.session_id = 'sess-1'
        return {'text': '回答', 'warnings': [], 'usage': None}

    def setUp(self):
        self.setUpEnv()
        self.name = '带回话题'
        jp, self.mp, _ = council.thread_paths(self.name)
        self.jp = Path(jp)
        self.jp.write_text(json.dumps({'name': self.name, 'created': '2026-11-28 10:00:00', 'sessions': {}}), encoding='utf-8')
        Path(self.mp).write_text('', encoding='utf-8')
        RunAskNotesTests.asked = []
        self.FakeP = self
        for p in (patch.object(council.Participant, 'ask', self.fake_ask), patch.object(council, 'ensure_taskbar', lambda: None)):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, prompt):
        d = council.create_ask_job('codex', prompt, thread=self.name)
        job = json.loads((Path(d) / 'job.json').read_text(encoding='utf-8'))
        council.run_ask(d, job)
        return Path(d)

    def test_unseen_notes_go_first_once_and_notes_seen_is_recorded(self):
        council.add_topic_note(self.name, '在别处定了方案 B', 'Claude Code')
        d = self.ask('下一步怎么做？')
        sent = self.FakeP.asked[-1]
        self.assertTrue(sent.startswith('【自上次对话以来，用户在别处继续了这个话题，带回的进展如下】'))
        self.assertIn('在别处定了方案 B', sent)
        self.assertLess(sent.index('【以上是背景'), sent.index('下一步怎么做？'))
        self.assertEqual((d / 'prompt.md').read_text(encoding='utf-8'), sent)   # 前言写进 prompt.md
        md = Path(self.mp).read_text(encoding='utf-8')
        self.assertIn('下一步怎么做？', md)   # 话题 md 只记原问题，不记前言
        self.assertNotIn('自上次对话以来', md)
        info = json.loads(self.jp.read_text(encoding='utf-8'))
        self.assertEqual(info['sessions']['codex']['notes_seen'], 1)
        self.assertEqual(len(info['notes']), 1)
        self.assertEqual(council.topic_turns(md), 1)
        self.ask('再问一次')   # 已经看过：不重复带
        self.assertNotIn('自上次对话以来', self.FakeP.asked[-1])
        council.add_topic_note(self.name, '又有新进展', 'Codex')
        self.ask('第三问')
        self.assertIn('又有新进展', self.FakeP.asked[-1])
        self.assertNotIn('在别处定了方案 B', self.FakeP.asked[-1])
        self.assertEqual(json.loads(self.jp.read_text(encoding='utf-8'))['sessions']['codex']['notes_seen'], 2)

    def test_no_notes_means_prompt_is_unchanged(self):
        d = self.ask('普通问题')
        self.assertNotIn('自上次对话以来', self.FakeP.asked[-1])
        self.assertEqual(json.loads(self.jp.read_text(encoding='utf-8'))['sessions']['codex']['notes_seen'], 0)

    def test_note_added_while_a_question_runs_is_not_lost(self):
        orig = self.fake_ask

        def slow(this, prompt, **kw):
            council.add_topic_note(self.name, '回答期间带回的', 'Codex')
            return orig(this, prompt, **kw)
        with patch.object(council.Participant, 'ask', slow):
            self.ask('问')
        info = json.loads(self.jp.read_text(encoding='utf-8'))
        self.assertEqual([n['text'] for n in info['notes']], ['回答期间带回的'])
        self.assertEqual(info['sessions']['codex']['notes_seen'], 0)   # 前言里没有它：下次会带上


class HandoffReturnTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        jp, self.mp, _ = council.thread_paths('示例修改')
        Path(jp).write_text(json.dumps({'name': '示例修改', 'created': '2026-11-28 10:00:00', 'sessions': {}}), encoding='utf-8')
        Path(self.mp).write_text('', encoding='utf-8')
        self.jp = Path(jp)

    def test_tool_is_described_and_has_mode_and_topic(self):
        tool = next(t for t in m.TOOLS if t['name'] == 'council_handoff')
        props = tool['inputSchema']['properties']
        self.assertEqual(props['mode']['enum'], ['brief', 'copy', 'return'])
        self.assertIn('topic', props)
        self.assertEqual(tool['inputSchema']['required'], ['brief'])
        self.assertIn('return', tool['description'])
        self.assertIn('mode=return', m.INSTRUCTIONS)

    def test_return_mode_writes_a_note_and_never_opens_a_window(self):
        with patch.object(m, 'open_claude_link') as link, patch.dict(m.CLIENT, {'name': 'claude-code'}):
            text, failed = m.tool_call('council_handoff', {'brief': '改了 a.py；还没定 X', 'mode': 'return', 'topic': '示例修改',
                                                           'open_desktop': True})
        link.assert_not_called()
        self.assertFalse(failed)
        self.assertEqual(text, '已把进展带回话题「示例修改」。下次在这个话题里提问时，对方会先看到它。')
        self.assertIn('· 带回 · Claude Code', Path(self.mp).read_text(encoding='utf-8'))
        self.assertEqual(json.loads(self.jp.read_text(encoding='utf-8'))['notes'][0]['text'], '改了 a.py；还没定 X')

    def test_return_mode_errors(self):
        for args in ({'brief': 'x', 'mode': 'return'}, {'brief': 'x', 'mode': 'return', 'topic': '  '}):
            with self.assertRaises(council.CouncilError):
                m.tool_call('council_handoff', args)
        with self.assertRaisesRegex(council.CouncilError, '找不到这个话题'):
            m.tool_call('council_handoff', {'brief': 'x', 'mode': 'return', 'topic': '没有的话题'})
        with self.assertRaises(council.CouncilError):
            m.tool_call('council_handoff', {'brief': 'x', 'mode': 'weird'})
        text, failed = m.handle_call.__globals__['tool_call']('council_handoff', {'brief': '照旧'})   # 默认仍是 brief
        self.assertIn('交接简报', text)


class McpMarksDeliveredResultsTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        import time
        from test_seen import stamp
        self.write_seen(time.time() - 600)
        self.done = self.record('20261128-110000-问-done', stamp(time.time() - 30))
        self.err = self.record('20261128-110000-问-err', stamp(time.time() - 30), state='error')
        self.run = self.record('20261128-110000-问-run', state='running')
        with patch.object(council, 'spawn_runner'), patch.object(m, 'show_panel'):
            self.claims = {n: {'id': n, 'receipt': m.start_job(str(self.records / n))} for n in (self.done, self.err)}
        for n in (self.done, self.err):
            Path(self.records / n / 'answer.md').write_text('答', encoding='utf-8')

    def test_finished_results_are_marked_read_by_ai(self):
        st = council.read_job_status(str(self.records / self.done))
        st['answer_file'] = str(self.records / self.done / 'answer.md')
        with patch.object(council, 'read_job_status', return_value=st):
            with patch.object(m, 'send'):
                m.handle_call(1, {'name': 'council_result', 'arguments': self.claims[self.done]})
        self.assertEqual(council.read_seen()['ids'][self.done]['by'], 'ai')
        with patch.object(m, 'send'):
            m.handle_call(2, {'name': 'council_result', 'arguments': self.claims[self.err]})
        self.assertIn(self.err, council.read_seen()['ids'])

    def test_unfinished_results_stay_unread(self):
        text, _ = m.wait_done(str(self.records / self.run), 0)
        self.assertIn('仍在进行中', text)
        self.assertNotIn(self.run, council.read_seen()['ids'])

    def test_result_and_ask_tools_use_it(self):
        st = council.read_job_status(str(self.records / self.done))
        st['answer_file'] = str(self.records / self.done / 'answer.md')
        with patch.object(council, 'read_job_status', return_value=st):
            with patch.object(m, 'send'):
                m.handle_call(1, {'name': 'council_result', 'arguments': self.claims[self.done]})
        self.assertEqual(council.read_seen()['ids'][self.done]['by'], 'ai')
