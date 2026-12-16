import concurrent.futures as cf
import json
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

import council as C
import mcp_server as MCP
from test_seen import CouncilEnv


class FlowTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        for p in (patch.multiple(C, PANEL_ON=False, codex_weekly_used=lambda: None,
                                 WIN_DIR=str(self.work), HANDOFF_DIR=str(self.root / 'handoffs')),
                  patch.object(C, 'ensure_ag_ready', return_value=({}, False)), patch.object(C, 'ensure_taskbar')):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def read(d, file):
        return json.loads(Path(d, file).read_text(encoding='utf-8'))

    def final_flow(self, d):
        live = self.read(d, 'live.json')
        self.assertEqual(live['act'], {})
        self.assertEqual(live['flow'], self.read(d, 'status.json')['flow'])
        self.assertEqual([e['id'] for e in live['flow']],
                         [f'{Path(d).name}:{n}' for n in range(1, len(live['flow']) + 1)])
        return [(e['k'], e['from'], e['to']) for e in live['flow']]

    def test_ask_mcp_delivery_once(self):
        d = C.create_ask_job('mock', '核对引用', origin={'app': 'Claude Code'})
        with patch.object(C, 'spawn_runner'), patch.object(MCP, 'show_panel'):
            receipt = MCP.start_job(d)
        C.run_job(d)
        with patch.dict(MCP.CLIENT, name='codex'):
            MCP.tool_call('council_result', {'id': Path(d).name})
        self.assertEqual(len(self.final_flow(d)), 2)
        with patch.dict(MCP.CLIENT, name='claude-code'):
            self.assertIn('模拟回答', MCP.tool_call('council_result', {'id': Path(d).name})[0])
            params = {'name': 'council_result', 'arguments': {'id': Path(d).name, 'receipt': receipt}}
            with patch.object(MCP, 'send', side_effect=BrokenPipeError), self.assertRaises(BrokenPipeError):
                MCP.handle_call(1, params)
            self.assertEqual(len(self.final_flow(d)), 2)
            self.assertNotIn(Path(d).name, C.read_seen()['ids'])
            with patch.object(MCP, 'send'):
                MCP.handle_call(2, params)
                MCP.handle_call(3, params)
        self.assertEqual(self.final_flow(d), [('ask', 'claude', 'mock'), ('answer', 'mock', 'claude'),
                                               ('fetched', 'mock', 'claude')])

    def test_mcp_readonly_limit_and_live_panel_defaults(self):
        tools = {tool['name']: tool for tool in MCP.TOOLS}
        target = tools['council_ask']['inputSchema']['properties']['target']
        self.assertIn('只读靠提示词约束', target['description'])
        self.assertIn('只读靠提示词约束', MCP.INSTRUCTIONS)
        for tool in ('council_ask', 'council_debate'):
            self.assertIn('只读靠提示词约束', tools[tool]['inputSchema']['properties']['project_dir']['description'])
        with patch.object(C, 'open_panel', return_value='http://127.0.0.1/test') as launch:
            MCP.tool_call('council_panel', {'open': False})
            launch.assert_called_once_with(False, True, False)

    def test_mcp_short_writes_finish_before_receipt_and_flush_failure_keeps_unread(self):
        d = C.create_ask_job('mock', '完整响应', origin={'app': 'Claude Code'})
        with patch.object(C, 'spawn_runner'), patch.object(MCP, 'show_panel'):
            receipt = MCP.start_job(d)
        C.run_job(d)
        params = {'name': 'council_result', 'arguments': {'id': Path(d).name, 'receipt': receipt}}
        response = bytearray()
        def short_write(data):
            chunk = data[:23]
            response.extend(chunk)
            return len(chunk)
        with patch.dict(MCP.CLIENT, name='claude-code'), patch.object(MCP.sys, 'stdout') as output:
            output.buffer.write.side_effect = short_write
            output.buffer.flush.side_effect = BrokenPipeError
            with self.assertRaises(BrokenPipeError):
                MCP.handle_call(1, params)
            self.assertNotIn(Path(d).name, C.read_seen()['ids'])
            response.clear()
            output.buffer.flush.side_effect = None
            MCP.handle_call(2, params)
        self.assertIn('模拟回答', json.loads(response)['result']['content'][0]['text'])
        self.assertIn(Path(d).name, C.read_seen()['ids'])

    def test_concurrent_receipts_and_partially_written_receipt(self):
        d = C.create_ask_job('mock', '检查签收')
        C.run_job(d)
        before = self.read(d, 'status.json')
        with cf.ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda _: C.record_fetched(d, 'panel'), range(4)))
        C.wjson(Path(d, 'status.json'), before)
        C.record_fetched(d, 'panel')
        self.assertEqual([k for k, _, _ in self.final_flow(d)], ['ask', 'answer', 'fetched'])

    def test_terminal_live_replace_failure_preserves_answer_and_receipt_number(self):
        d = C.create_ask_job('mock', '签收前最后一次实时写入失败')
        write = C.wjson
        def held(path, data):
            if Path(path).name == 'live.json' and any(e['k'] == 'answer' for e in data['flow']):
                return False
            return write(path, data)
        with patch.object(C, 'wjson', side_effect=held):
            C.run_job(d)
        self.assertEqual([e['k'] for e in self.read(d, 'live.json')['flow']], ['ask'])
        self.assertEqual([e['k'] for e in self.read(d, 'status.json')['flow']], ['ask', 'answer'])
        C.record_fetched(d, 'cli')
        self.assertEqual([k for k, _, _ in self.final_flow(d)], ['ask', 'answer', 'fetched'])

    def test_topic_history_read_failure_and_mirror_retry(self):
        name = C.ensure_topic('独立传递')
        key = 'topic-' + C.thread_key(name)
        d = self.records / key
        C.topic_flow(name, 'handoff', 'codex', 'claude', 'first')
        before = {f: (d / f).read_bytes() for f in ('status.json', 'live.json')}
        real_open = open
        def held_open(path, *args, **kw):
            if Path(path) == d / 'live.json':
                raise PermissionError('test read failure')
            return real_open(path, *args, **kw)
        with patch('builtins.open', side_effect=held_open), self.assertRaises(C.CouncilError):
            C.topic_flow(name, 'return', 'claude', 'codex', 'second')
        for f, contents in before.items():
            self.assertEqual((d / f).read_bytes(), contents)
        write = C.wjson
        with patch.object(C, 'wjson', side_effect=lambda p, data:
                          False if Path(p) == d / 'status.json' else write(p, data)), self.assertRaises(C.CouncilError):
            C.topic_flow(name, 'return', 'claude', 'codex', 'second')
        self.assertEqual((d / 'status.json').read_bytes(), before['status.json'])
        self.assertEqual(len(self.read(d, 'live.json')['flow']), 2)
        C.topic_flow(name, 'return', 'claude', 'codex', 'second')
        self.assertEqual([k for k, _, _ in self.final_flow(d)], ['handoff', 'return'])
        self.assertEqual([e['request_id'] for e in self.read(d, 'live.json')['flow']], ['first', 'second'])
        self.assertEqual(C.ensure_taskbar.call_count, 2)

    def test_workspace_write_never_resumes_in_old_directory(self):
        old, new = self.root / 'a', self.root / 'b'
        old.mkdir()
        new.mkdir()
        jp, _, _ = C.thread_paths('续问')
        C.wjson(jp, {'name': '续问', 'sessions': {'codex': {'id': 'old', 'cwd': str(old)}}})
        d = C.create_ask_job('codex', '修改', thread='续问', sandbox='workspace-write', cwd=new)
        def answer(p, prompt, **kw):
            self.assertIsNone(p.session_id)
            self.assertEqual(kw['cwd'], str(new))
            self.assertEqual(kw['sandbox'], 'workspace-write')
            p.session_id = 'new'
            return {'text': '已经完成'}
        with patch.object(C.Participant, 'ask', answer):
            C.run_job(d)
        st = self.read(d, 'status.json')
        for key in (st['cwd'], st['project']['root'], st['project_after']['root']):
            self.assertEqual(Path(key), new)
        self.assertEqual(C.read_topic(jp)['sessions']['codex']['id'], 'new')

    def test_debate_routes_statements_stances_verify_and_alternate_moderator(self):
        first = threading.Event()
        d = C.create_debate_job('课题', rounds=1, a='claude', b='codex', moderator='antigravity', verify=True)
        def answer(p, prompt, **kw):
            if '主持' in p.title:
                if p.engine == 'antigravity':
                    p.on_warning('Antigravity 的只读只靠提示词约束。')
                    raise C.CouncilError('主持超时')
                return {'text': '总结'}
            if p.engine == 'claude':
                first.wait(2)
            else:
                first.set()
            state = '仍有分歧：证据来源' if p.engine == 'claude' else '无实质分歧'
            return {'text': '【分歧状态】' + state + '\n【参考文献】\nTest Reference 2020, example title'}
        with patch.object(C.Participant, 'ask', answer), patch.object(C, 'verify_refs_md', return_value='核验完毕'):
            C.run_job(d)
        flow = self.final_flow(d)
        self.assertEqual(flow.count(('assign', 'antigravity', 'codex')), 2)
        self.assertEqual(flow.count(('statement', 'claude', 'antigravity')), 2)
        for stance, sender, target in [('challenge', 'claude', 'codex'), ('agree', 'codex', 'claude')]:
            index = flow.index((stance, sender, target))
            self.assertEqual(flow[index - 1], ('statement', sender, 'antigravity'))
        self.assertEqual(flow[-2:], [('summary', 'claude', 'user'), ('verify', 'system', 'claude')])
        self.assertEqual(self.read(d, 'live.json')['seats']['mod'], 'claude')
        self.assertEqual(self.read(d, 'status.json')['warnings'][0]['seat'], 'mod')
        self.assertIn('只读只靠提示词约束', Path(d, 'summary.md').read_text(encoding='utf-8'))

    def test_agree_after_blank_headings_ends_debate_at_first_cross_round(self):
        d = C.create_debate_job('课题', rounds=3, a='claude', b='codex', moderator='none', verify=False)
        def answer(p, prompt, **kw):
            heading = '**分歧状态**' if p.engine == 'claude' else '### 五、【分歧状态】'
            return {'text': heading + '\r\n\r\n无实质分歧。'}
        with patch.object(C.Participant, 'ask', answer):
            C.run_job(d)
        flow = self.final_flow(d)
        self.assertEqual(sum(k == 'statement' for k, _, _ in flow), 4)
        self.assertCountEqual([(a, b) for k, a, b in flow if k == 'agree'], [('claude','codex'),('codex','claude')])
        self.assertIn('质询结束', Path(d, 'transcript.md').read_text(encoding='utf-8'))

    def test_three_way_no_moderator_and_unrecognized_stance(self):
        d = C.create_debate_job('设计', rounds=1, a='codex', b='claude', c='antigravity', moderator='none', verify=False)
        def answer(p, prompt, **kw):
            state = '无实质分歧' if p.engine == 'claude' else '尚未达到无实质分歧'
            return {'text': '【分歧状态】' + state}
        with patch.object(C.Participant, 'ask', answer):
            C.run_job(d)
        flow = self.final_flow(d)
        self.assertEqual([e for e in flow if e[0] in ('agree', 'challenge')], [('agree', 'claude', 'user')])
        self.assertIn(('assign', 'user', 'antigravity'), flow)
        self.assertNotIn('mod', self.read(d, 'live.json')['seats'])

    def test_warning_and_pending_survive_timeout_then_resume(self):
        topic = '待接回'
        jp, _, _ = C.thread_paths(topic)
        pending = {'before': 5, 'turn': 'turn-id'}
        def timeout(p, prompt, **kw):
            p.on_warning('Antigravity 的只读只靠提示词约束。')
            p.on_pending('conversation', pending)
            raise C.CouncilError('等待超时')
        d = C.create_ask_job('antigravity', '问题', thread=topic)
        with patch.object(C.Participant, 'ask', timeout), self.assertRaises(C.CouncilError):
            C.run_job(d)
        self.assertEqual(self.final_flow(d)[-1], ('error', 'antigravity', 'user'))
        self.assertIn('只读只靠提示词约束', C.result_text(d))
        self.assertEqual(C.read_topic(jp)['sessions']['antigravity']['pending'], pending)
        def resume(p, prompt, **kw):
            self.assertEqual((p.session_id, p.pending), ('conversation', pending))
            return {'text': '答复'}
        with patch.object(C.Participant, 'ask', resume):
            C.run_job(C.create_ask_job('antigravity', '再问', thread=topic))
        self.assertNotIn('pending', C.read_topic(jp)['sessions']['antigravity'])

    def test_handoff_and_return_survive_without_an_active_ask(self):
        with patch.multiple(C, codex_has_council=lambda: False, launch_codex=lambda *a: 'console'):
            C.handoff_to('codex', '修改文稿', topic='文稿', source='Claude Code')
        C.add_topic_note('文稿', '进展正文不能作为飞行标签', 'Codex')
        self.assertEqual(C.ensure_taskbar.call_count, 2)
        transfer, = C.live_snapshot()['jobs'].values()
        self.assertEqual([(e['k'], e['from'], e['to']) for e in transfer['flow']],
                         [('handoff', 'claude', 'codex'), ('return', 'codex', 'claude')])
        self.assertNotIn('正文', json.dumps(transfer, ensure_ascii=False))
        self.assertEqual(self.read(self.records / transfer['id'], 'status.json')['flow'], transfer['flow'])
        self.assertEqual(C._record_names(), [])

    def test_project_switch_cannot_bypass_pending_antigravity_turn(self):
        first, second = self.root / 'project-a', self.root / 'project-b'
        first.mkdir()
        second.mkdir()
        jp, _, _ = C.thread_paths('审阅')
        pending = {'id': 'previous-conv', 'cwd': str(first), 'pending': {'turn': 'old-turn', 'before': -1}}
        C.wjson(jp, {'sessions': {'antigravity': pending}})
        d = C.create_ask_job('antigravity', '在新目录工作', cwd=second, thread='审阅')
        with patch.object(C, 'ag_rows', return_value=[]), patch.object(C.Participant, 'ask') as ask:
            with self.assertRaisesRegex(C.CouncilError, '没有重复投递'):
                C.run_job(d)
            ask.assert_not_called()
        self.assertEqual(C.read_topic(jp)['sessions']['antigravity'], pending)

    def test_template_and_strict_stance(self):
        self.assertEqual(C.fill('{材料}/{问题}/{未知}', 材料='原文{问题}', 问题='{材料}'), '原文{问题}/{材料}/{未知}')
        for line, expected in [('【分歧状态】无实质分歧。', 'agree'), ('【分歧状态】仍有分歧：审查范围', 'challenge'),
                               ('【分歧状态】尚未达到无实质分歧', None), ('正文说【分歧状态】无实质分歧', None),
                               ('【分歧状态】仍有分歧：', None), ('【分歧状态】仍有分歧也许', None),
                               ('【分歧状态】仍有分歧：不再有争议', None), ('五、【分歧状态】\n无实质分歧', 'agree'),
                               ('```\n【分歧状态】无实质分歧\n```', None),
                               ('【分歧状态】\n正文无实质分歧', None)]:
            with self.subTest(line=line):
                self.assertEqual(C.disagreement(line), expected)
                self.assertEqual(C.converged(line), expected == 'agree')

    def test_markdown_stance_headings_and_blank_lines(self):
        for text, expected in [
            ('### 五、【分歧状态】\n\n仍有分歧：样本量不够', 'challenge'),
            ('### 五、【分歧状态】\n\n无实质分歧', 'agree'),
            ('**【分歧状态】**\n\n无实质分歧。', 'agree'),
            ('五、【分歧状态】\r\n \r\n\r\n仍有分歧：口径\r\n', 'challenge'),
            ('【分歧状态】\n\n- 仍有分歧：A\n- 仍有分歧：B', 'challenge'),
            ('### 五、分歧状态\n\n仍有分歧：范围', 'challenge'),
            ('**分歧状态**\r\n\r\n无实质分歧', 'agree'),
            ('五、**分歧状态**\n无实质分歧。', 'agree'),
            ('2. 分歧状态：\n无实质分歧', 'agree'),
            ('【分歧状态】\n\n正文无实质分歧', None),
            ('【分歧状态】\n\n## 无实质分歧', None),
            ('【分歧状态】\n# 无实质分歧', None),
            ('【分歧状态】\n\n~~~\n无实质分歧\n~~~', None),
            ('【分歧状态】\n\n' + '```' + '\n无实质分歧', None),
            ('【分歧状态】\n\n【其他结论】\n无实质分歧', None),
            ('【分歧状态】\n\n仍有分歧：\n- 样本量', None),
            ('【分歧状态】\n\n', None),
            ('【分歧状态】\n\n仍有分歧：A\n\n**分歧状态**\n无实质分歧', None),
            ('分歧状态\n无实质分歧', None),
            ('分歧状态仍需讨论\n无实质分歧', None),
            ('**分歧状态**记录如下\n无实质分歧', None),
            ('分歧状态：无实质分歧', None),
            ('~~~md\n### 分歧状态\n无实质分歧\n~~~', None),
        ]:
            with self.subTest(text=text):
                self.assertEqual(C.disagreement(text), expected)
                self.assertEqual(C.converged(text), expected == 'agree')
