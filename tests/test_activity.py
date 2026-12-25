import json
from itertools import count
from pathlib import Path
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import council


class ActivityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)

    def check_events(self, engine, cases):
        writer = council.LiveWriter(str(self.path), {'ask': engine})
        self.addCleanup(writer.finish)
        member = SimpleNamespace(engine=engine)
        writer.bind('ask', member)
        member.on_line('broken JSON')
        member.on_line(json.dumps({'type': 'user', 'message': 'private prompt'}))
        self.assertEqual((writer.data['act']['ask']['k'], writer.data['act']['ask']['n']), ('think', 0))
        for event, kind, label in cases:
            with self.subTest(engine=engine, event=event):
                member.on_line(json.dumps(event, ensure_ascii=False))
                act = writer.data['act']['ask']
                self.assertEqual((act['k'], act['l']), (kind, label))

    def test_codex_jsonl(self):
        def item(kind, **kw):
            return {'type': 'item.started', 'item': dict(type=kind, id='item_42', **kw)}
        self.check_events('codex', [
            (item('reasoning', text='private thoughts'), 'think', ''),
            (item('web_search', query='plants ghp_hiddenvalue'), 'search', 'plants …'),
            (item('command_execution', command=r'''"C:\Program Files\PowerShell\7\pwsh.exe" -NoProfile -Command "Get-Content C:\secret.txt"'''), 'read', 'Get-Content'),
            (item('command_execution', command=r'cmd.exe /d /s /c "npm test"'), 'shell', 'npm test'),
            (item('command_execution', command='pwsh -c "git status"'), 'read', 'git'),
            (item('file_change', changes=[{'path': r'C:\work\app.py'}]), 'edit', 'app.py'),
            (item('mcp_tool_call', server='foo', tool='list_issues', arguments={'body': 'private'}), 'tool', 'list_issues'),
            (item('agent_message', text='private answer'), 'write', ''),
        ])

    def test_claude_stream_jsonl(self):
        ids = count()
        def msg(block):
            return {'type': 'assistant', 'message': {'role': 'assistant', 'content': [block]}}

        def tool(name, **args):
            return msg({'type': 'tool_use', 'id': str(next(ids)), 'name': name, 'input': args})
        self.check_events('claude', [
            (tool('WebSearch', query='soil\nBearer abc.def'), 'search', 'soil …'),
            (tool('WebSearch', query='植' * 55), 'search', '植' * 39 + '…'),
            (tool('WebFetch', url='https://name:secret@host.test:81/private?k=pwd#token'), 'search', 'host.test'),
            (tool('WebFetch', url='https://[bad'), 'search', ''),
            (tool('Read', file_path='/private/paper.pdf'), 'read', 'paper.pdf'),
            (tool('Edit', file_path=r'C:\src\x.py', new_string='private replacement'), 'edit', 'x.py'),
            (tool('Bash', command='python -c "private"'), 'shell', 'python'),
            (tool('Task', prompt='private prompt'), 'tool', 'Task'),
            (msg({'type': 'thinking', 'thinking': 'private thought'}), 'think', ''),
            (msg({'type': 'text', 'text': 'private answer'}), 'write', ''),
            ({'type': 'stream_event', 'event': {'type': 'content_block_start', 'content_block': {'type': 'text'}}}, 'write', ''),
        ])

    def test_claude_only_matching_live_block_deltas_renew_activity_without_text(self):
        member = SimpleNamespace(engine='claude')
        writer = council.LiveWriter(str(self.path), {'ask': 'claude'})
        self.addCleanup(writer.finish)
        writer.bind('ask', member)
        def emit(phase, **fields):
            member.on_line({'type': 'stream_event', 'event': dict(type=phase, **fields)})
        for field, kind in [('text', 'write'), ('thinking', 'think')]:
            with self.subTest(field=field):
                emit('message_start', message={'id': 'msg-' + field})
                with patch.object(council.time, 'time', return_value=100.0):
                    emit('content_block_start', index=2, content_block={'type': field})
                delta = {'type': field + '_delta', field: 'private payload'}
                with patch.object(council.time, 'time', return_value=175.0):
                    emit('content_block_delta', index=1, delta=delta)
                    emit('content_block_delta', index=2, delta=dict(delta, **{field: ''}))
                    self.assertEqual(writer.data['act']['ask']['t'], 100.0)
                    emit('content_block_delta', index=2, delta=delta)
                act = writer.data['act']['ask']
                self.assertEqual((act['k'], act['since'], act['t'], act['action_id']),
                                 (kind, 100.0, 175.0, f'msg-{field}:2'))
                self.assertNotIn('private payload', json.dumps(writer.data))
                emit('content_block_stop', index=1)
                self.assertIn('ask', writer.data['act'])
                emit('content_block_stop', index=2)
                emit('content_block_delta', index=2, delta=delta)
                self.assertEqual(writer.data['act']['ask']['k'], 'think')
                self.assertNotIn('action_id', writer.data['act']['ask'])

    def test_antigravity_transcript(self):
        def tool(name, **args):
            return {'type': 'PLANNER_RESPONSE', 'step_index': 3, 'tool_calls': [{'name': name, 'args': args}]}
        self.check_events('antigravity', [
            (tool('view_file', AbsolutePath='C:/work/paper.pdf'), 'read', 'paper.pdf'),
            (tool('search_web', Query='a' * 24 + ' moss'), 'search', '… moss'),
            (tool('run_command', CommandLine='cmd /c node private.js'), 'shell', 'node'),
            (tool('replace_file_content', TargetFile='/src/a.py', ReplacementContent='body'), 'edit', 'a.py'),
            (tool('task_boundary', TaskSummary='private'), 'tool', 'task_boundary'),
            ({'type': 'PLANNER_RESPONSE', 'thinking': 'private'}, 'think', ''),
            ({'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'content': 'private'}, 'write', ''),
        ])

    def test_claude_full_arguments_and_results_keep_the_same_tool(self):
        writer = council.LiveWriter(str(self.path), {'ask': 'claude'})
        self.addCleanup(writer.finish)
        member = SimpleNamespace(engine='claude')
        writer.bind('ask', member)
        def start(ident, name):
            member.on_line({'type': 'stream_event', 'event': {'type': 'content_block_start', 'index': 1,
                            'content_block': {'type': 'tool_use', 'id': ident, 'name': name, 'input': {}}}})
            member.on_line({'type': 'stream_event', 'event': {'type': 'content_block_stop', 'index': 1}})
        def full(ident, name, args):
            member.on_line({'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'id': ident, 'name': name, 'input': args}]}})
        def result(ident):
            member.on_line({'type': 'user', 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': ident, 'content': 'private result'}]}})
        start('a', 'Read')
        original = writer.data['act']['ask'].copy()
        self.assertEqual((original['k'], original['l']), ('read', ''))
        member.on_line({'type': 'assistant', 'message': {'content': [
            {'type': 'thinking', 'thinking': 'private thoughts'},
            {'type': 'tool_use', 'id': 'a', 'name': 'Read', 'input': {'file_path': 'private/notes.md'}}]}})
        result('a')
        held = writer.data['act']['ask']
        self.assertEqual((held['k'], held['l'], held['since'], held['n']), ('read', 'notes.md', original['since'], 1))
        start('b', 'WebSearch')
        since = writer.data['act']['ask']['since']
        result('b')
        full('b', 'WebSearch', {'query': 'publication dates'})
        full('a', 'Read', {'file_path': 'old/late.md'})
        held = writer.data['act']['ask']
        self.assertEqual((held['k'], held['l'], held['since'], held['n']), ('search', 'publication dates', since, 2))
        self.assertNotIn('private', json.dumps(writer.data))

    def test_claude_denial_does_not_count_or_hold_a_tool(self):
        writer = council.LiveWriter(str(self.path), {'ask': 'claude'})
        self.addCleanup(writer.finish)
        member = SimpleNamespace(engine='claude')
        writer.bind('ask', member)
        for event in ({'type': 'permission_denied', 'tool_use_id': 'b'},
                      {'type': 'result', 'permission_denials': [{'tool_use_id': 'b', 'tool_name': 'Bash'}]}):
            writer.bind('ask', member)
            request = {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'id': 'b', 'name': 'Bash', 'input': {'command': 'node'}}]}}
            member.on_line(request)
            member.on_line(event)
            member.on_line(request)
            self.assertEqual((writer.data['act']['ask']['k'], writer.data['act']['ask']['n']), ('think', 0))
        member.on_line({'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': 'c', 'name': 'WebSearch', 'input': {}}]}})
        member.on_line({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'c',
                        'is_error': True, 'content': 'Claude requested permissions to use WebSearch'}]}})
        self.assertEqual((writer.data['act']['ask']['k'], writer.data['act']['ask']['n']), ('think', 0))
        member.on_line({'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': 'd', 'name': 'Read', 'input': {'file_path': '/notes.md'}}]}})
        member.on_line({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'd',
                        'is_error': True, 'content': "OSError: Permission denied: '/notes.md'"}]}})
        self.assertEqual((writer.data['act']['ask']['k'], writer.data['act']['ask']['n']), ('read', 1))

    def test_codex_completion_fills_query_queries_and_url_without_recounting(self):
        writer = council.LiveWriter(str(self.path), {'ask': 'codex'})
        self.addCleanup(writer.finish)
        member = SimpleNamespace(engine='codex')
        writer.bind('ask', member)
        for i, (args, label) in enumerate([({'query': 'late query'}, 'late query'),
                                           ({'action': {'queries': ['one', 'two']}}, 'one · two'),
                                           ({'action': {'url': 'https://host.test/private?k=secret'}}, 'host.test')], 1):
            item = {'type': 'web_search', 'id': str(i)}
            member.on_line({'type': 'item.started', 'item': item})
            before = writer.data['act']['ask'].copy()
            member.on_line({'type': 'item.completed', 'item': dict(item, **args)})
            member.on_line({'type': 'item.completed', 'item': item})
            act = writer.data['act']['ask']
            self.assertEqual((before['l'], act['k'], act['l'], act['since'], act['n']),
                             ('', 'search', label, before['since'], i))

    def test_writer_deadlines_tool_ids_and_finish(self):
        member = SimpleNamespace(engine='codex')
        clock = [100.0]
        snapshots = []

        class Timer:
            def __init__(self, delay, callback):
                self.delay, self.callback = delay, callback

            def start(self):
                pass

            def cancel(self):
                pass

        def save(path, data):
            snapshots.append(json.loads(json.dumps(data)))
            return True

        def event(phase, ident, kind, **args):
            member.on_line(json.dumps({'type': 'item.' + phase, 'item': dict(id=ident, type=kind, **args)}))

        with patch.object(council.time, 'monotonic', lambda: clock[0]), patch.object(council.threading, 'Timer', Timer), \
                patch.object(council, 'wjson', save):
            live = council.LiveWriter(str(self.path), {'ask': 'codex'})
            live.bind('ask', member)
            self.assertEqual(snapshots[-1]['act']['ask']['k'], 'think')
            clock[0] = 101.0
            event('started', 'x', 'web_search', query='first')
            self.assertEqual(len(snapshots), 2)
            clock[0] += .1
            event('updated', 'x', 'web_search', query='second')
            self.assertAlmostEqual(live.timer.delay, 4.9)
            live.flow('ask', 'user', 'codex')
            self.assertAlmostEqual(live.timer.delay, .4)
            clock[0] = 101.5
            live.timer.callback()
            self.assertEqual(snapshots[-1]['act']['ask']['l'], 'first')
            self.assertEqual(snapshots[-1]['act']['ask']['n'], 1)
            clock[0] = 106.0
            live.timer.callback()
            self.assertEqual(snapshots[-1]['act']['ask']['l'], 'second')
            clock[0] += 1
            event('started', 'y', 'command_execution', command='node app.js')
            self.assertEqual(snapshots[-1]['act']['ask']['k'], 'shell')
            self.assertEqual(snapshots[-1]['act']['ask']['n'], 2)
            event('completed', 'x', 'web_search')
            self.assertEqual(live.data['act']['ask']['k'], 'shell')
            event('completed', 'y', 'command_execution')
            self.assertEqual(live.data['act']['ask']['l'], 'node')
            event('completed', 'z', 'web_search', query='already finished')
            self.assertEqual(live.data['act']['ask']['l'], 'already finished')
            self.assertEqual(live.data['act']['ask']['n'], 3)
            clock[0] += .5
            live.timer.callback()
            self.assertEqual(snapshots[-1]['act']['ask']['k'], 'shell')
            clock[0] += 1
            live.timer.callback()
            self.assertEqual(snapshots[-1]['act']['ask']['k'], 'search')
            clock[0] += 2.5
            live.timer.callback()
            self.assertEqual(snapshots[-1]['act']['ask']['k'], 'think')
            live.remove_seat('ask')
            event('completed', 'y', 'command_execution', command='node app.js')
            self.assertFalse(live.data['act'])
            live.finish()
            self.assertFalse(snapshots[-1]['seats'])
            self.assertFalse(snapshots[-1]['act'])
            self.assertEqual(snapshots[-1]['flow'][0]['k'], 'ask')

    def test_poll_sees_late_label_then_idle_without_another_provider_event(self):
        member = SimpleNamespace(engine='codex')
        writer = council.LiveWriter(str(self.path), {'ask': 'codex'})
        self.addCleanup(writer.finish)
        writer.bind('ask', member)
        item = {'type': 'web_search', 'id': 'query'}
        act = lambda: council.rjson(writer.path)['act']['ask']
        self.assertEqual(act()['k'], 'think')
        member.on_line({'type': 'item.started', 'item': item})
        def wait_for(predicate):
            until = time.monotonic() + 6
            while time.monotonic() < until:
                a = act()
                if predicate(a):
                    return a
                time.sleep(.04)
            self.fail(str(act()))
        start = wait_for(lambda a: a['k'] == 'search')
        self.assertEqual(start['l'], '')
        member.on_line({'type': 'item.completed', 'item': dict(item, action={'query': 'field study'})})
        filled = wait_for(lambda a: a['l'] == 'field study')
        self.assertEqual((filled['since'], filled['n']), (start['since'], 1))
        self.assertEqual(wait_for(lambda a: a['k'] == 'think')['n'], 1)
        member.on_line({'type': 'item.completed', 'item': {'type': 'command_execution', 'id': 'cmd',
                        'command': 'pwsh.exe -NoProfile -Command "rg notes.md"'}})
        read = wait_for(lambda a: a['k'] == 'read')
        self.assertEqual((read['l'], read['n']), ('rg', 2))


class AntigravityTurnTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.log = self.root / 'brain' / 'test' / '.system_generated' / 'logs' / 'transcript_full.jsonl'
        self.log.parent.mkdir(parents=True)
        ag = patch.multiple(council, AG_DIR=str(self.root), ag_exe=lambda: 'fake.exe', ag_hub=lambda deadline=None: {},
                            ag_project_id=lambda *args: None, load_cfg=lambda: {})
        ag.start()
        self.addCleanup(ag.stop)

    def test_byte_cursor_partial_multibyte_and_truncated_file(self):
        row1 = b'{"step_index":1}\n'
        row2 = '{"step_index":2,"content":"春"}\n'.encode()
        cut = row2.index('春'.encode()) + 1
        self.log.write_bytes(row1 + row2[:cut])
        cache = {}
        rows = council.ag_rows('test', cache)
        self.assertEqual(rows, [{'step_index': 1}])
        self.assertEqual(cache['offset'], len(row1) + cut)
        with self.log.open('ab') as f:
            f.write(row2[cut:])
        self.assertIs(council.ag_rows('test', cache), rows)
        self.assertEqual(rows[1]['content'], '春')
        self.log.write_bytes(b'{"step_index":8}\n')
        self.assertEqual(council.ag_rows('test', cache), [{'step_index': 8}])

    def test_new_turn_saved_before_wait_and_warning_survives_timeout(self):
        saved, warnings = [], []

        def wait(conv, before, hub, timeout, idle, marker, on_line, on_warning, *rest):
            self.assertEqual([(c, p['delivery']) for c, p in saved], [(None, 'unknown'), (conv, 'accepted')])
            self.assertTrue(all(p['before'] == -1 and p['turn'] == marker[14:-1] for _, p in saved))
            raise council.CouncilError('timeout')

        reply = (0, {'response': {'newConversation': {'conversationId': 'test'}}}, {})
        with patch.object(council, 'ag_cli', return_value=reply) as cli, patch.object(council, 'ag_wait', wait):
            with self.assertRaisesRegex(council.CouncilError, 'timeout'):
                council.call_antigravity('prompt', 'pro', on_pending=lambda c, p: saved.append((c, p)),
                                         on_warning=warnings.append, project_root='/example/project')
        self.assertIn('/example/project', cli.call_args.args[0][-1])
        self.assertEqual(warnings, [])

    def test_pending_turn_must_finish_before_send_and_ignore_other_turn(self):
        pending = {'turn': 'abc', 'before': 7}
        rows = [{'type': 'USER_INPUT', 'step_index': 8, 'content': '[council-turn abc]'},
                {'type': 'PLANNER_RESPONSE', 'step_index': 9, 'status': 'DONE', 'tool_calls': [{'name': 'read_file'}]},
                {'type': 'USER_INPUT', 'step_index': 10, 'content': 'another turn quoting\n[council-turn abc]'},
                {'type': 'PLANNER_RESPONSE', 'step_index': 11, 'status': 'DONE', 'content': 'unrelated answer'}]
        self.log.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
        with patch.object(council, 'ag_cli', side_effect=[(0, {}, {}), (0, {'response': {'sendMessage': True}}, {})]) as cli, \
                patch.object(council, 'ag_wait', return_value=('new answer', {}, [])):
            self.assertEqual(council.call_antigravity('prompt', 'pro', 'test', pending=pending)['text'], 'new answer')
            self.assertEqual([c.args[0][0] for c in cli.call_args_list], ['get-conversation-metadata', 'send-message'])
        rows[1] = {'type': 'PLANNER_RESPONSE', 'step_index': 9, 'status': 'DONE', 'content': 'original answer'}
        self.log.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
        with patch.object(council, 'ag_cli', side_effect=[(0, {}, {}), (0, {'response': {'sendMessage': True}}, {})]) as cli, \
                patch.object(council, 'ag_wait', return_value=('ok', {}, [])):
            result = council.call_antigravity('prompt', 'pro', 'test', pending=pending)
            self.assertEqual(result['warnings'], [])
            self.assertEqual(cli.call_args.args[0][0], 'send-message')

    def test_timed_out_turn_is_not_delivered_again_on_retry(self):
        session, warnings, commands = {}, [], []

        def cli(args, *pos, **kw):
            commands.append(args[0])
            if args[0] == 'new-conversation':
                rows = [{'step_index': 0, 'type': 'USER_INPUT', 'content': args[-1]},
                        {'step_index': 1, 'type': 'PLANNER_RESPONSE', 'status': 'DONE',
                         'tool_calls': [{'name': 'write_to_file', 'args': {'TargetFile': '/project/x.py'}}]}]
                self.log.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
                return 0, {'response': {'newConversation': {'conversationId': 'test'}}}, {}
            self.assertEqual(args[0], 'get-conversation-metadata')
            return 0, {}, {}

        with patch.object(council, 'ag_cli', cli):
            with self.assertRaisesRegex(council.CouncilError, '停止等待'):
                council.call_antigravity('first', 'pro', timeout=0, on_warning=warnings.append,
                                         on_pending=lambda conv, p: session.update(id=conv, pending=p))
            self.assertEqual(session['id'], 'test')
            self.assertTrue(any('write_to_file' in w for w in warnings))
            with self.assertRaisesRegex(council.CouncilError, '没有重复投递'):
                council.call_antigravity('retry', 'pro', session['id'], pending=session['pending'])
            self.assertEqual(commands, ['new-conversation', 'get-conversation-metadata'])

    def test_new_conversation_id_is_saved_even_with_agentapi_error(self):
        saved = []
        reply = (1, {'response': {'newConversation': {'conversationId': 'test'}}, 'error': 'busy'}, {})
        with patch.object(council, 'ag_cli', return_value=reply), patch.object(council, 'ag_wait') as wait:
            with self.assertRaisesRegex(council.CouncilError, 'busy'):
                council.call_antigravity('first', 'pro', on_pending=lambda conv, p: saved.append((conv, p)))
            wait.assert_not_called()
        self.assertEqual(saved[-1][0], 'test')
        self.assertEqual(saved[-1][1]['delivery'], 'accepted')

    def test_lost_first_receipt_reconciles_by_marker_before_any_new_send(self):
        saved, commands = {}, []
        def publish(args, *pos, **kw):
            self.assertEqual(saved['pending']['delivery'], 'unknown')
            self.assertIsNone(saved['id'])
            commands.append(args[0])
            self.log.write_text(json.dumps({'type': 'USER_INPUT', 'step_index': 0, 'content': args[-1]}) + '\n')
            raise council.CouncilError('lost receipt')
        def save(conv, ticket):
            saved.update(id=conv, pending=ticket)
        with patch.object(council, 'ag_cli', publish), self.assertRaisesRegex(council.CouncilError, 'lost receipt'):
            council.call_antigravity('first', 'pro', on_pending=save)
        with patch.object(council, 'ag_cli', return_value=(0, {}, {})) as cli:
            with self.assertRaisesRegex(council.CouncilError, '没有重复投递'):
                council.call_antigravity('retry', 'pro', pending=saved['pending'])
            self.assertEqual(cli.call_args.args[0], ['get-conversation-metadata', 'test'])
            self.log.unlink()
            with self.assertRaisesRegex(council.CouncilError, '没有重复投递'):
                council.call_antigravity('retry', 'pro', pending=saved['pending'])
            self.assertEqual(cli.call_count, 1)
        self.assertEqual(commands, ['new-conversation'])

    def test_client_not_started_clears_pending_for_first_and_existing_turn(self):
        hub = {'pid': 1, 'csrfToken': 'fixture-token', 'httpPort': 1}
        for conv in (None, 'test'):
            responses = ([(0, '{}', '')] if conv else []) + [council._ProcessNotCreated('fixture launch failure')]
            tickets = []
            with self.subTest(conv=conv), patch.object(council, 'run_proc', side_effect=responses), \
                    patch.object(council, 'ag_hub', return_value=hub), patch.object(council, 'child_env', return_value={}):
                with self.assertRaisesRegex(council.AgNotStarted, 'fixture launch failure'):
                    council.call_antigravity('ask', 'pro', conv, on_pending=lambda c, p: tickets.append((c, p)))
                self.assertEqual(tickets[0][1]['delivery'], 'unknown')
                self.assertEqual(tickets[-1], (conv, None))

    def test_agentapi_is_a_separate_managed_client_with_redacted_logging(self):
        hub = {'pid': 99, 'csrfToken': 'syntheticHubToken', 'httpPort': 123}
        path = self.root / 'call.log'
        args = ['send-message', 'test', 'short private prompt']
        with patch.object(council, 'ag_hub', return_value=hub), patch.object(council, 'child_env', return_value={}), \
                patch.object(council, 'run_proc', return_value=(0, '{"ok":true}', hub['csrfToken'])) as run:
            code, reply, connected = council.ag_cli(args, str(path))
        self.assertEqual((code, reply, connected), (0, {'ok': True}, hub))
        argv, stdin, cwd, env, timeout, raw_log = run.call_args.args
        self.assertEqual(argv, ['fake.exe', 'agentapi', *args])
        self.assertEqual(env['ANTIGRAVITY_CSRF_TOKEN'], hub['csrfToken'])
        self.assertIsNone(raw_log)
        log = path.read_text(encoding='utf-8')
        self.assertNotIn(hub['csrfToken'], log)
        self.assertNotIn(args[-1], log)
        self.assertIn('send-message test', log)

    def test_windows_units_include_quoting_and_terminator(self):
        self.assertEqual(council.windows_cmd_units(['a', '😀 😀']), 10)


if __name__ == '__main__':
    unittest.main()
