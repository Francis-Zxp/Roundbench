import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from _integration import integration
from unittest.mock import patch

import council as C
import mcp_server as MCP
from test_seen import CouncilEnv


class TopicContextTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.topic = 'synthetic'
        self.calls = []
        self.jp, self.md, _ = C.thread_paths(self.topic)

        def reply(p, prompt, **kw):
            self.calls.append((p.engine, p.session_id, prompt))
            p.session_id = p.session_id or f'session-{len(self.calls)}'
            return {'text': f'reply-{len(self.calls)}'}

        for ctx in (patch.multiple(C, PANEL_ON=False, WIN_DIR=str(self.work / 'windows')),
                    patch.object(C.Participant, 'ask', reply)):
            ctx.start()
            self.addCleanup(ctx.stop)

    def ask(self, engine, question, **kw):
        d = Path(C.create_ask_job(engine, question, thread=self.topic, **kw))
        C.run_job(str(d))
        self.assertEqual((d / 'prompt.md').read_text(encoding='utf-8'), self.calls[-1][2])
        return d

    def test_alternating_members_with_three_rounds_each_and_a_repeat(self):
        for i, engine in enumerate(['codex', 'claude'] * 3, 1):
            d = self.ask(engine, f'question-{i}')
            prompt = self.calls[-1][2]
            for j in range(1, i):
                for word in (f'question-{j}', f'reply-{j}'):
                    self.assertEqual(prompt.count(word), int(j == i - 1))
        topic = C.require_topic(self.jp)
        self.assertEqual([t['engine'] for t in topic['turns']], ['codex', 'claude'] * 3)
        self.assertEqual([topic['sessions'][e]['turns_seen'] for e in ('codex', 'claude')], [5, 6])
        self.assertNotIn('此前的讨论', Path(self.md).read_text(encoding='utf-8'))
        self.ask('codex', 'new material')
        args = C._repeat_ask(d.name)
        repeated = C.create_ask_job(prompt='edited question', **args)
        C.run_job(repeated)
        sent = self.calls[-1][2]
        self.assertEqual(sent.count('new material'), 1)
        self.assertNotIn('question-6', sent)
        self.assertIn('edited question', sent)

    def test_panel_excerpt_repeat_and_mcp_use_the_named_topic(self):
        original = self.ask('codex', 'previous work')
        with patch.object(C, 'spawn_runner', side_effect=C.run_job), patch.object(C, 'write_index'), \
                patch.object(MCP, 'show_panel'), patch.object(MCP, 'origin', return_value={}):
            body = dict(target='claude', prompt='explain the selection', ref=original.name)
            result = C._panel_action('/api/ask', body, body.get)
            self.assertEqual(C.rjson(self.records / result['id'] / 'job.json')['thread'], self.topic)
            self.assertIn('previous work', self.calls[-1][2])
            body = dict(again=True, prompt='reconsider', ref=original.name)
            C._panel_action('/api/ask', body, body.get)
            self.assertEqual(self.calls[-1][2].count('explain the selection'), 1)
            self.assertNotIn('previous work', self.calls[-1][2])
            _, failed = MCP.tool_call('council_ask', dict(target='claude', prompt='MCP question', thread=self.topic))
            self.assertFalse(failed)
            self.assertEqual(self.calls[-1][2].count('reconsider'), 1)

    def test_directory_switch_restores_own_and_foreign_turns_in_write_mode(self):
        d1, d2 = self.root / 'a', self.root / 'b'
        d1.mkdir()
        d2.mkdir()
        self.ask('codex', 'my earlier question', cwd=d1)
        self.ask('claude', 'other question', cwd=d1)
        C.add_topic_note(self.topic, 'separate note', 'Desktop')
        self.ask('codex', 'write now', cwd=d2, sandbox='workspace-write')
        _, previous, sent = self.calls[-1]
        self.assertIsNone(previous)
        self.assertLess(sent.index('my earlier question'), sent.index('other question'))
        self.assertLess(sent.index('other question'), sent.index('separate note'))
        self.assertLess(sent.index('separate note'), sent.index('write now'))
        self.assertEqual(C.require_topic(self.jp)['sessions']['codex']['cwd'], str(d2))

    def test_repeated_writes_in_one_directory_keep_the_session(self):
        folder = self.root / 'write'
        folder.mkdir()
        self.ask('codex', 'first write', cwd=folder, sandbox='workspace-write')
        session = C.require_topic(self.jp)['sessions']['codex']['id']
        self.ask('codex', 'second write', cwd=folder, sandbox='workspace-write')
        self.assertEqual(self.calls[-1][1], session)            # 同一目录连续写入：接着同一个会话
        self.assertNotIn('first write', self.calls[-1][2])      # 会话里已有，不再重复前情

    def test_explicit_readonly_directory_switch_even_when_project_summary_is_disabled(self):
        one, two = self.root / 'one', self.root / 'two'
        one.mkdir()
        two.mkdir()
        cfg = dict(C.DEFAULTS, project_context=False)
        with patch.object(C, 'load_cfg', return_value=cfg):
            self.ask('claude', 'old cwd question', cwd=one)
            self.ask('claude', 'new cwd question', cwd=two)
        self.assertIsNone(self.calls[-1][1])
        self.assertIn('old cwd question', self.calls[-1][2])

    def test_old_session_inference_and_unidentifiable_member(self):
        info = {'turns': [dict(at='', to=name, question='legacy-' + str(i))
                          for i, name in enumerate(('Gemini', 'Claude Code · old', 'Codex · old'))]}
        text = C.turns_preamble(info, 'claude', {'id': 'legacy'}, self.md)
        self.assertIn('legacy-2', text)
        self.assertNotIn('legacy-1', text)
        self.assertNotIn('legacy-0', text)
        self.assertEqual(C.turns_preamble(info, 'mock', {'id': 'legacy'}, self.md), '')
        self.assertIn('legacy-0', C.turns_preamble(info, 'mock', {'id': None}, self.md))

    def test_raw_does_not_consume_another_members_turn_even_after_a_move(self):
        self.ask('codex', 'first')
        self.ask('claude', 'foreign turn')
        self.ask('codex', 'raw message', raw=True)
        self.assertEqual(self.calls[-1][2], 'raw message')
        self.assertEqual(C.require_topic(self.jp)['sessions']['codex']['turns_seen'], 1)
        self.ask('codex', 'next')
        self.assertIn('foreign turn', self.calls[-1][2])
        self.assertNotIn('raw message', self.calls[-1][2])
        self.ask('claude', 'another raw', raw=True, cwd=self.root)
        self.assertEqual(C.require_topic(self.jp)['sessions']['claude']['turns_seen'], 2)
        self.ask('claude', 'after move', cwd=self.root)
        self.assertIn('raw message', self.calls[-1][2])

    def test_failed_answer_does_not_advance_cursor(self):
        self.ask('claude', 'start')
        self.ask('codex', 'pending context')
        with patch.object(C.Participant, 'ask', side_effect=C.CouncilError('failure')), self.assertRaises(C.CouncilError):
            self.ask('claude', 'failure')
        self.assertEqual(C.require_topic(self.jp)['sessions']['claude']['turns_seen'], 1)
        self.ask('claude', 'retry')
        self.assertIn('pending context', self.calls[-1][2])

    def test_markdown_archive_only_reads_its_own_headings_and_original_byte_range(self):
        archive = ''.join(f'\n## 2026-12-04 04:08:00 · Caller → Codex\n\nold-{i}\n\n### 回复\n\n답변-{i}\n'
                          for i in range(5))
        archive += '\n## 2026-12-04 04:08:00 · 带回 · Caller\n\nnot a turn\n'
        Path(self.md).write_bytes(archive.replace('\n', '\r\n').encode())
        C.save_topic(self.jp, {'name': self.topic, 'sessions': {}})
        with patch.object(C, 'legacy_topic_turns', side_effect=AssertionError('must not look up records')):
            self.write_seen(time.time())
            self.record('20010101-000000-问-private', thread='unrelated')
            reader = C.rjson
            def guarded(path, *args):
                self.assertNotIn('问-private', str(path))
                return reader(path, *args)
            with patch.object(C, 'rjson', guarded):
                self.ask('claude', 'structured-first')
                for i in range(5):
                    self.assertIn(f'답변-{i}', self.calls[-1][2])
                self.assertNotIn('not a turn', self.calls[-1][2])
                self.ask('codex', 'newcomer')
                self.assertEqual(self.calls[-1][2].count('structured-first'), 1)
                self.assertEqual(self.calls[-1][2].count('old-4'), 1)
                with patch.object(C, '_legacy_prompt_tail', side_effect=AssertionError('should resume')):
                    self.ask('claude', 'resume')
                    self.assertIn('newcomer', self.calls[-1][2])
                    self.assertNotIn('old-4', self.calls[-1][2])

    def test_caps_newest_complete_turns_and_translated_chrome(self):
        turns = [dict(at='2026-12-04 04:08:00', to='Codex', question=f'Q{i} ' + '问' * 800,
                      answer=f'A{i} ' + '한' * 4000) for i in range(12)]
        for lang, title, marker, q, a in [('zh', '此前的讨论', '已略去', '问：', '答：'),
                                          ('en', 'Earlier discussion', 'items omitted', 'Q: ', 'A: '),
                                          ('ko', '이전 대화', '생략', '질문: ', '답변: ')]:
            with self.subTest(lang=lang), patch.object(C, 'load_cfg', return_value={'panel': {'lang': lang}}):
                text = C.turns_preamble({'turns': turns}, 'claude', None, self.md)
                self.assertLessEqual(len(text), 8000)
                self.assertIn(title, text)
                self.assertIn(marker, text)
                self.assertIn(self.md, text)
                self.assertIn('Q11 ', text)
                self.assertIn('A11 ', text)
                self.assertEqual(text.count('Q0 '), 1)
                included = sum('Q%d ' % i in text for i in range(12))
                self.assertIn(str(12 - included), text.splitlines()[1])
                for line in text.splitlines():
                    if line.startswith(q):
                        self.assertLessEqual(len(line[len(q):]), 600)
                    if line.startswith(a):
                        self.assertLessEqual(len(line[len(a):]), 2000)

    def test_large_legacy_archive_uses_most_recent_complete_turns(self):
        archive = ''.join(f'## 2020-01-01 00:00:00 · User → Codex\n\nbody-{i}\n\n### 回复\n\n' + '甲' * 50000 + '\n' for i in range(15))
        Path(self.md).write_text(archive, encoding='utf-8')
        text = C.turns_preamble({'sessions': {}}, 'codex', None, self.md)
        self.assertEqual(text.count('body-0\n'), 1)
        included = sum(f'body-{i}\n' in text for i in range(15))
        self.assertIn(f'已略去 {15 - included} 条', text)
        self.assertLess(text.index('body-12'), text.index('body-14'))
        self.assertLessEqual(len(text), 8000)
        self.assertNotIn('body-11', text)

    def test_pending_checks_original_antigravity_marker_after_context_changes(self):
        self.enterContext(patch.object(C, 'ensure_ag_ready', return_value=({}, False)))
        self.enterContext(patch.object(C, 'ag_rpc', side_effect=C.CouncilError('offline fixture')))
        self.ask('codex', 'before delivery')
        original = {'turn': 'original-marker', 'before': 2, 'delivery': 'accepted'}
        def interrupted(p, prompt, **kw):
            p.on_pending('conversation', original)
            raise C.CouncilError('timeout')
        with patch.object(C.Participant, 'ask', interrupted), self.assertRaises(C.CouncilError):
            self.ask('antigravity', 'old prompt')
        self.ask('codex', 'later discussion')
        def retry(p, prompt, **kw):
            self.assertIn('later discussion', prompt)
            self.assertEqual(p.pending, original)
            return C.call_antigravity(prompt, p.model, p.session_id, pending=p.pending, on_pending=p.on_pending)
        rows = [dict(type='USER_INPUT', step_index=3, content='[council-turn original-marker]\nold prompt'),
                dict(type='PLANNER_RESPONSE', step_index=4, status='DONE', content='previous reply'),
                dict(type='USER_INPUT', step_index=5, content='another turn')]
        with patch.object(C.Participant, 'ask', retry), patch.object(C, 'ag_exe', return_value='fixture'), \
                patch.object(C, 'ag_hub', return_value={}), \
                patch.object(C, 'ag_cli', side_effect=[(0, {}, {}), (0, {'response': {'sendMessage': True}}, {})]) as cli, \
                patch.object(C, 'ag_rows', return_value=rows), patch.object(C, 'ag_wait', return_value=('resumed', {}, [])):
            C.run_job(C.create_ask_job('antigravity', 'new prompt', thread=self.topic))
        self.assertEqual([c.args[0][0] for c in cli.call_args_list], ['get-conversation-metadata', 'send-message'])
        self.assertNotIn('pending', C.require_topic(self.jp)['sessions']['antigravity'])

    def test_blind_ask_outside_topic_and_mcp_guidance(self):
        self.ask('codex', 'only in topic')
        C.run_job(C.create_ask_job('claude', 'independent question'))
        self.assertNotIn('only in topic', self.calls[-1][2])
        tool = next(t for t in MCP.TOOLS if t['name'] == 'council_ask')
        for text in (MCP.INSTRUCTIONS, tool['description']):
            for phrase in ('独立意见', 'independent opinions', '독립적인 의견'):
                self.assertIn(phrase, text)
        self.assertEqual(MCP.INSTRUCTIONS.count('会商台'), 1)
        self.assertIn('Roundbench 专用的 Claude 登录还没有完成', MCP.INSTRUCTIONS)
        descriptions = [MCP.INSTRUCTIONS]
        for client in ('claude', 'codex'):
            skill = Path(C.__file__).parent / '技能' / client / 'SKILL.md'
            descriptions.append(skill.read_text(encoding='utf-8').splitlines()[2])
        for text in descriptions:
            for trigger in ('打开白宫', '让白宫开个会', 'White House', '백악관', '打开 Roundbench', '让 Roundbench 开个会'):
                self.assertIn(trigger, text)


class ShortActivityTests(unittest.TestCase):
    def setUp(self):
        self.t, self.write_delay, self.frames = 0., 0., []
        class Timer:
            def __init__(self, _, callback):
                self.callback = callback
            def start(self):
                pass
            def cancel(self):
                pass
        def save(path, data):
            self.t += self.write_delay
            self.frames.append((self.t, dict(data['act'].get('ask', {}))))
            return True
        for ctx in (patch.object(C.threading, 'Timer', Timer), patch.object(C, 'wjson', save)):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.writer = C.LiveWriter('synthetic', {}, clock=lambda: self.t)
        self.addCleanup(self.writer.finish)
        self.member = SimpleNamespace(engine='codex')
        self.writer.bind('ask', self.member)

    def advance(self, until):
        while self.writer.timer and self.writer.due <= until:
            self.t = self.writer.due
            self.writer.timer.callback()
        self.t = until

    def emit(self, phase, ident, kind, **kw):
        self.member.on_line({'type': 'item.' + phase, 'item': dict(id=ident, type=kind, **kw)})

    def test_parallel_read_visible_for_1_5_seconds_from_publication_then_search_resumes(self):
        self.advance(1)
        self.emit('started', 'web', 'web_search', query='original query')
        search = self.frames[-1][1]
        self.advance(1.1)
        self.emit('started', 'read', 'command_execution', command='rg sample')
        self.advance(1.3)
        self.emit('completed', 'read', 'command_execution')
        self.assertEqual(self.frames[-1][1]['k'], 'search')
        self.advance(2.5)
        self.assertEqual((self.frames[-1][1]['k'], self.frames[-1][1]['n']), ('read', 2))
        self.advance(3.99)
        self.assertEqual(self.frames[-1][1]['k'], 'read')
        self.advance(4.)
        self.assertEqual(self.frames[-1][1]['k'], 'search')
        self.assertEqual(self.frames[-1][1]['since'], search['since'])

    def test_hold_starts_after_the_write_succeeds(self):
        self.advance(1)
        self.write_delay = .2
        self.emit('started', 'web', 'web_search')
        self.assertAlmostEqual(self.frames[-1][0], 1.2)
        self.write_delay = 0.
        self.advance(1.3)
        self.emit('completed', 'short', 'command_execution', command='rg example')
        self.advance(2.69)
        self.assertEqual(self.frames[-1][1]['k'], 'search')
        self.advance(2.7)
        self.assertEqual(self.frames[-1][1]['k'], 'read')

    def test_twenty_rapid_tools_leave_at_most_two_waiting_and_clear_immediately(self):
        for i in range(20):
            self.advance(1 + i / 10)
            self.emit('completed', f'read-{i}', 'command_execution', command='rg file')
            self.assertLessEqual(len(self.writer.bindings['ask'].waiting), 2)
        self.advance(5.9)
        self.assertEqual(self.writer.published['ask'][3], 'read-19')
        self.assertEqual(self.frames[-1][1]['n'], 20)
        times = [t for t, _ in self.frames]
        self.assertTrue(all(b-a >= .499 for a,b in zip(times, times[1:])))
        self.emit('started', 'other', 'web_search')
        self.writer.finish()
        self.assertEqual(self.frames[-1], (5.9, {}))
        self.assertIsNone(self.writer.timer)

    def test_text_events_do_not_interrupt_and_a_denied_queued_action_is_discarded(self):
        self.advance(1.)
        self.emit('started', 'a', 'web_search')
        self.advance(1.1)
        self.emit('started', 'b', 'command_execution', command='rg x')
        call = self.writer.bindings['ask']
        call.end('b', denied=True)
        self.emit('started', 'text', 'agent_message')
        self.advance(2.49)
        self.assertEqual(self.frames[-1][1]['k'], 'search')
        self.advance(2.5)
        self.assertEqual((self.frames[-1][1]['k'], self.frames[-1][1]['n']), ('write', 1))
        self.assertFalse(any(frame['k'] == 'read' for _, frame in self.frames))


class QueueAndPublishTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()

    @integration
    def test_cli_loads_the_http_client_on_its_first_network_operation(self):
        code = ("import council, sys, os, socket, tempfile; from unittest.mock import Mock; "
                "from pathlib import Path; root=Path(os.environ['ROUNDBENCH_TEST_ROOT']); "
                "assert Path(tempfile.gettempdir()).is_relative_to(root) and Path(council.REC_DIR).is_relative_to(root); "
                "assert isinstance(council.call_codex, Mock) and isinstance(council.subprocess.Popen, Mock); "
                "assert hasattr(socket.socket.connect, '__code__'); assert 'urllib.request' not in sys.modules; "
                "assert council._get_json('data:application/json,%7B%22ok%22:true%7D') == {'ok': True}; "
                "assert 'urllib.request' in sys.modules")
        subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', code], cwd=Path(C.__file__).parent, check=True)

    def test_cached_record_dates_still_use_current_local_timezone_conversion(self):
        date, rid = '1987-09-17 06:42:03', '19870917-064203-问-synthetic'
        with patch.object(C.time, 'strptime', wraps=time.strptime) as parse:
            self.assertEqual(C._ts(date), C._rec_epoch(rid))
            with patch.object(C.time, 'mktime', return_value=123):
                self.assertEqual((C._ts(date), C._rec_epoch(rid)), (123, 123))
            self.assertEqual(parse.call_count, 2)
        self.assertIsNone(C._ts({}))
        self.assertIsNone(C._rec_epoch('old-unparseable-name'))

    def test_ticket_scan_ignores_old_dated_rows_and_keeps_unknown_and_recent(self):
        stamp = time.time()
        old = time.strftime('%Y%m%d-%H%M%S-问-old', time.localtime(stamp-86401))
        recent = time.strftime('%Y%m%d-%H%M%S-问-recent', time.localtime(stamp-86399))
        for rid in (old, recent, 'old-format'):
            self.record(rid, state='queued', thread='topic')
        reader = C.rjson
        def guarded(path, *args):
            self.assertNotIn(old, str(path))
            return reader(path, *args)
        with patch.object(C, 'rjson', guarded), patch.object(C.time, 'time', return_value=stamp):
            items = C._topic_tickets(C.thread_paths('topic')[0], 'topic')
        self.assertEqual(set(items), {recent, 'old-format'})

    def test_grace_is_per_ticket_and_restarts_after_successful_read(self):
        for rid in ('intermittent', 'broken'):
            self.record(rid, state='queued')
        tickets = ['intermittent', 'broken']
        grace, stamp = {}, [10.]
        broken = {'state': 'unknown', 'stale_reason': 'unreadable'}
        states = dict.fromkeys(tickets, broken)
        with patch.object(C.time, 'monotonic', lambda: stamp[0]), patch.object(
                C, 'job_status_readonly', lambda directory, cfg: states[Path(directory).name]):
            self.assertEqual(C._pending_tickets(tickets, {}, grace), tickets)
            stamp[0] = 19.99
            states['intermittent'] = {'state': 'running'}
            self.assertEqual(C._pending_tickets(tickets, {}, grace), tickets)
            stamp[0] = 20
            states['intermittent'] = {'state': 'queued', 'stale_reason': 'unreadable'}
            self.assertEqual(C._pending_tickets(tickets, {}, grace), ['intermittent'])
            stamp[0] = 30
            self.assertEqual(C._pending_tickets(tickets, {}, grace), [])

    def test_synchronous_ask_only_publishes_created_running_done_and_reuses_old_bodies(self):
        history = [self.record('old-' + str(i)) for i in range(6)]
        reader, atomic = C.rjson, C.write_atomic
        for topic in (None, 'fresh', 'fresh'):
            states, reads = [], []
            def record_read(path, *args):
                p = Path(path)
                if p.name == 'job.json' and p.parent.name in history:
                    reads.append(p.parent.name)
                return reader(path, *args)
            def record_write(path, data):
                if path == C.PANEL_DATA:
                    panel = json.loads(data.split(' = ', 1)[1].strip().rstrip(';'))
                    states.append(next(j['state'] for j in panel['jobs'] if j['title'] == question))
                return atomic(path, data)
            C._SUM_CACHE.clear()
            question = 'publish ' + str(time.time_ns())
            with patch.object(C, 'rjson', record_read), patch.object(C, 'write_atomic', record_write), \
                    patch.object(C, 'call_mock', return_value=dict(text='sample', session_id='fake')):
                C.run_job(C.create_ask_job('mock', question, thread=topic))
            self.assertEqual(states, ['queued', 'running', 'done'])
            self.assertTrue(all(reads.count(rid) <= 1 for rid in history))

    def test_unchanged_active_body_and_flow_are_cached_but_pid_is_rechecked(self):
        rid = self.record('active', state='running')
        d = self.records / rid
        self.write_seen(time.time())
        C.wjson(d / 'status.json', dict(state='running', pid=123, updated=C.now(), runner_claimed=True))
        C.wjson(d / 'live.json', dict(flow=[]))
        with patch.object(C, 'pid_alive', return_value=True):
            self.assertTrue(C.write_panel())
            reader = C.rjson
            def check(path, *args):
                if Path(path).parent == d:
                    self.fail('unchanged record file was read: ' + str(path))
                return reader(path, *args)
            with patch.object(C, 'rjson', check):
                self.assertTrue(C.write_panel())
        with patch.object(C, 'pid_alive', return_value=False):
            self.assertTrue(C.write_panel())
        data = json.loads(Path(C.PANEL_DATA).read_text(encoding='utf-8').split(' = ')[1].strip().rstrip(';'))
        self.assertEqual(data['jobs'][0]['stale_reason'], 'exited')

    def test_panel_checks_topic_root_once_and_only_reopens_changed_unlinked_files(self):
        for key in ('one', 'two', 'three'):
            C.wjson(str(self.topics / (key + '.json')), {'name': key, 'sessions': {}})
            (self.topics / (key + '.md')).write_text('## 2026-01-01 00:00:00 · A → B\n', encoding='utf-8')
        def rows():
            self.assertTrue(C.write_panel())
            data = json.loads(Path(C.PANEL_DATA).read_text(encoding='utf-8').split(' = ')[1].strip().rstrip(';'))
            return {r['key']: r['turns'] for r in data['threads']}
        realpath = os.path.realpath
        with patch.object(C.os.path, 'realpath', wraps=realpath) as checked:
            self.assertEqual(rows(), {'one': 1, 'two': 1, 'three': 1})
        topic_checks = [Path(call.args[0]) for call in checked.call_args_list if Path(call.args[0]).is_relative_to(self.topics)]
        self.assertEqual(topic_checks, [self.topics])
        changed = self.topics / 'two.md'
        with changed.open('a', encoding='utf-8') as file:
            file.write('## 2026-01-01 00:01:00 · B → A\n')
        with patch.object(C, '_read', wraps=C._read) as opened:
            self.assertEqual(rows()['two'], 2)
        texts = [Path(call.args[0]) for call in opened.call_args_list if Path(call.args[0]).parent == self.topics]
        self.assertEqual(texts, [changed])
        sig = C._plain_sig
        def linked(path):
            if Path(path) == changed:
                raise C.CouncilError('linked')
            return sig(path)
        with patch.object(C, '_plain_sig', linked):
            self.assertNotIn('two', rows())
        with patch.object(C.os.path, 'realpath', lambda p: str(p) + '.other' if Path(p) == self.topics else realpath(p)):
            self.assertEqual(rows(), {})

    def test_skipping_bad_ticket_still_waits_for_the_actual_topic_lock(self):
        self.record('broken', state='queued')
        self.write_seen(time.time())
        topic = 'waiting'
        jp, _, lp = C.thread_paths(topic)
        job = C.create_ask_job('mock', 'wait', thread=topic)
        C.wjson(jp + '.queue', {'jobs': ['broken', Path(job).name, 'later-waiter']})
        (self.records / 'broken' / 'status.json').write_bytes(b'{')
        real_lock, tick, attempts = C.ThreadLock, [0.], []
        def acquire(path):
            attempts.append(tick[0])
            if tick[0] < 11:
                raise C.TopicBusy('busy')
            return real_lock(path)
        def advance(delay):
            tick[0] = round(tick[0] + delay, 3)
        with patch.object(C, 'ThreadLock', acquire), patch.object(C.time, 'monotonic', lambda: tick[0]), \
                patch.object(C.time, 'sleep', advance), patch.object(C, 'refresh'):
            with C.topic_turn(job, topic, jp, lp, C.DEFAULTS):
                self.assertGreaterEqual(tick[0], 11)
        self.assertEqual(attempts[0], 10.)
        self.assertEqual(C.rjson(jp + '.queue')['jobs'], [Path(job).name, 'later-waiter'])
        self.assertTrue((self.records / 'broken' / 'job.json').is_file())

    def test_panel_and_preview_publish_identical_windows_and_preserve_old_fields(self):
        import importlib
        with patch.dict(os.environ, COUNCIL_LIVE_HOME=str(self.root)):
            preview = importlib.import_module('设计预览')
        stamp = time.time()
        ps = {'codex_weekly_used': 37, 'codex_checked': C.now()}
        desk = {'sampled_ts': stamp, 'used_5h': 12}
        with patch.object(C, 'panel_state', return_value=ps), patch.object(C, 'claude_plan_usage', return_value=desk):
            self.assertTrue(C.write_panel())
        def unpack(body):
            return json.loads(body.split(b' = ', 1)[1].strip().rstrip(b';'))
        published = unpack(Path(C.PANEL_DATA).read_bytes())
        self.assertEqual(published['codex_weekly_used'], 37)
        self.assertEqual(published['claude_quota'], desk)
        legacy = dict(published)
        del legacy['quota_view']
        def served(data):
            raw = ('window.COUNCIL_DATA = ' + json.dumps(data) + ';').encode()
            with patch.object(preview, 'seen_memory', return_value={'ids': {}}):
                return unpack(preview.with_unread(raw, 'jobs', 'COUNCIL_DATA', (',', ':')))
        self.assertEqual(served(legacy)['quota_view'], published['quota_view'])
        published['quota_view']['codex'][0]['src'] = 'already-selected'
        self.assertEqual(served(published)['quota_view'], published['quota_view'])

    def test_old_timeline_filters_index_and_views_and_falls_back_when_missing(self):
        ids = ['idx-match', 'idx-other', 'view-match', 'view-other', 'missing', 'broken']
        for rid in ids:
            name = 'unrelated' if 'other' in rid else 'topic'
            self.record(rid, thread=name, prompt=rid)
            (self.records / rid / 'answer.md').write_text('reply', encoding='utf-8')
            if rid.startswith('view'):
                self.assertTrue(C.write_view(str(self.records / rid)))
        (self.records / 'broken' / 'view.js').write_text('corrupt', encoding='utf-8')
        Path(C.PANEL_INDEX).write_text('window.COUNCIL_INDEX = ' + json.dumps({'records': [
            dict(id='idx-match', kind='ask', thread='topic'), dict(id='idx-other', kind='ask', thread='unrelated')]}) + ';', encoding='utf-8')
        reader, touched = C.rjson, []
        def track(path, *args):
            if Path(path).name == 'job.json':
                touched.append(Path(path).parent.name)
            return reader(path, *args)
        with patch.object(C, 'rjson', track):
            rows = list(C.legacy_topic_turns('topic', {'idx-match'}))
        self.assertEqual({row['question'] for row in rows}, {'view-match', 'missing', 'broken'})
        self.assertEqual(set(touched), {'view-match', 'missing', 'broken'})


class QuotaViewTests(unittest.TestCase):
    at = 1796320000.

    def test_legacy_codex_week_is_37_percent_used_and_not_rejuvenated_by_poll(self):
        data = {'codex_weekly_used': 37, 'codex_checked': C.dt.datetime.fromtimestamp(self.at).isoformat()}
        row, = C.quota_view(data, self.at)['codex']
        self.assertEqual(row, dict(k='weekly', used=37, at=self.at, reset=None, stale_at=self.at+3600,
                                   gone_at=self.at+604800, src='legacy', name='', len=604800))
        data['codex_quota'] = {'used': 37, 'sampled_ts': self.at-200, 'resets_at': self.at + 1}
        row, = C.quota_view(data, self.at+2)['codex']
        self.assertEqual((row['src'], row['at'], row['gone_at']), ('codex', self.at-200, self.at+1))
        data['codex_quota'].update(used=None, reset_passed=True)
        self.assertEqual(C.quota_view(data, self.at+2)['codex'], [])

    def test_claude_minute_16_uses_newer_sample_and_each_rows_own_reset(self):
        data = {'claude_live': {'five_hour': {'used': 64, 'resets_at': self.at+2000}, 'fetched_ts': self.at},
                'claude_quota': {'used_5h': 12, 'sampled_ts': self.at+100}}
        row, = C.quota_view(data, self.at+960)['claude']
        self.assertEqual((row['used'], row['src'], row['stale_at'], row['reset']), (12, 'desktop', self.at+1000, None))
        data['claude_quota']['sampled_ts'] = self.at-100
        row, = C.quota_view(data, self.at+960)['claude']
        self.assertEqual((row['used'], row['src'], row['stale_at'], row['gone_at']), (64, 'live', self.at+900, self.at+2000))
        self.assertLessEqual(row['stale_at'], self.at+960)
        self.assertEqual(C.quota_view(data, self.at+2000)['claude'], [row])

    def test_distinct_accounts_stay_separate_and_model_and_ag_use_weekly_defaults(self):
        data = {'claude_live': {'account_id': 'a', 'fetched_ts': self.at, 'five_hour': {'used': 99},
                                'seven_day_fable': {'used': 20.2}},
                'claude_quota': {'account_id': 'b', 'used_5h': 3, 'sampled_ts': self.at+1},
                'antigravity': {'model_left': .63, 'model_label': 'Gemini', 'samples': {'model': {'at': self.at}}}}
        view = C.quota_view(data, self.at+2)
        self.assertEqual([(r['src'], r['used']) for r in view['claude'] if r['k']=='five_hour'], [('live',99),('desktop',3)])
        data['claude_quota']['account_id'] = 'a'
        self.assertEqual([r['used'] for r in C.quota_view(data, self.at+2)['claude'] if r['k']=='five_hour'], [3])
        for row, name, used in [(view['claude'][-1], 'Fable', 20), (view['antigravity'][0], 'Gemini', 37)]:
            self.assertEqual((row['name'], row['used'], row['stale_at'], row['gone_at']),
                             (name, used, self.at+3600, self.at+604800))

    def test_out_of_order_desktop_and_statusline_preserve_each_windows_newest_sample(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, APPDATA=folder, LOCALAPPDATA=folder), \
                patch.object(C.tempfile, 'gettempdir', return_value=folder):
            desktop = Path(folder) / 'Claude' / 'plan-usage-history.json'
            desktop.parent.mkdir()
            C.wjson(desktop, {'samples': [
                {'t': (self.at-4000)*1000, 'u': {'sd': 31}}, {'t': (self.at-5000)*1000, 'u': {'sd': 88}},
                {'t': (self.at-10)*1000, 'u': {'fh': 70}}]})
            C.wjson(Path(folder) / 'tidepool_quota.json', {'tool':'claude', 'ts':self.at-4, 'used_5h':12})
            desk = C.claude_plan_usage(self.at)
            rows = C.quota_view({'claude_quota': desk}, self.at)['claude']
            self.assertEqual([(w['k'], w['src'], w['used']) for w in rows],
                             [('five_hour', 'statusline', 12), ('weekly', 'desktop', 31)])
            self.assertLess(rows[1]['stale_at'], self.at)

    def test_malformed_samples_missing_times_and_future_do_not_create_readings(self):
        data = {'claude_live': {'fetched_ts': self.at, 'five_hour': {'used': True}, 'seven_day': {'used': float('nan')}},
                'claude_quota': {'samples': [None, 'bad', {'used_5h': 3, 'sampled_ts': self.at+1}]},
                'codex_quota': {'five_hour': {'used': 12, 'resets_at': 'invalid'}},
                'codex_weekly_used': -5, 'antigravity': {'five_hour': 2, 'weekly': .5, 'samples': []}}
        self.assertEqual(C.quota_view(data, self.at), dict(claude=[], codex=[], antigravity=[]))
        self.assertEqual(C.quota_view(None, self.at), dict(claude=[], codex=[], antigravity=[]))
