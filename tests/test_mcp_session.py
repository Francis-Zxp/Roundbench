import json
import queue
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from _integration import integration
from unittest.mock import patch

import council as C
import mcp_server as MCP
from test_seen import CouncilEnv


@contextmanager
def mock_session(records):
    replies = []
    create = C.create_ask_job
    def call(params):
        MCP.handle_call(1, params)
        return replies.pop()['result']
    with (patch.multiple(C, create_ask_job=lambda target, *a, **kw: create('mock', *a, **kw),
                         REC_DIR=str(records), PANEL_ON=False, load_cfg=lambda: C.DEFAULTS,
                         spawn_runner=lambda d: None, ensure_taskbar=lambda: None,
                         desktop_session_title=lambda sid: None),
          patch.multiple(MCP, CLIENT={'name': 'claude-code'}, send=replies.append, show_panel=lambda d: None)):
        yield call


def serve_session(records):
    """独立的 MCP 进程与进程内测试走相同的模拟入口。"""
    with mock_session(records) as call:
        for line in sys.stdin:
            print(json.dumps(call(json.loads(line))), flush=True)


class McpSessionTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.write_seen(1.0)

    def local_session(self):
        send = self.enterContext(mock_session(self.records))
        def call(tool, *, error=False, **args):
            result = send({'name': tool, 'arguments': args})
            body = result['content'][0]['text']
            self.assertEqual(result['isError'], error, body)
            return body
        return call

    def session(self, runner=None, timeout=12):
        runner = runner or "import sys; sys.path.insert(0, 'tests'); from test_mcp_session import serve_session; serve_session(sys.argv[1])"
        stderr = tempfile.TemporaryFile()
        self.addCleanup(stderr.close)
        process = subprocess.Popen([sys.executable, '-X', 'utf8', '-c', runner, str(self.records)],
                                   cwd=MCP.HOME, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
                                   text=True, encoding='utf-8')
        replies = queue.Queue()
        def read():
            for line in process.stdout:
                replies.put(line)
            replies.put(None)
        reader = threading.Thread(target=read, daemon=True)
        reader.start()

        def close():
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            reader.join()
            process.stdout.close()
        self.addCleanup(close)

        def fail(reason):
            if process.poll() is None:
                process.kill()
            process.wait()
            stderr.seek(0)
            self.fail(f'{reason}, exit={process.returncode}, stderr={stderr.read().decode("utf-8", "replace")}')

        def call(tool, *, error=False, **args):
            try:
                process.stdin.write(json.dumps({'name': tool, 'arguments': args}) + '\n')
                process.stdin.flush()
                line = replies.get(timeout=timeout)
            except queue.Empty:
                fail('MCP response timed out')
            except OSError:
                fail('MCP input closed')
            if line is None:
                fail('MCP output closed')
            result = json.loads(line)
            body = result['content'][0]['text']
            self.assertEqual(result['isError'], error, body)
            return body
        return call

    def claim(self, text):
        match = re.search(r'council_result\(id="([^"]+)", receipt="([^"]+)"\)', text)
        self.assertIsNotNone(match, text)
        return {'id': match[1], 'receipt': match[2]}

    def finish(self, rid, answer):
        directory = self.records / rid
        (directory / 'answer.md').write_text(answer, encoding='utf-8')
        C.set_status(str(directory), state='done', finished=C.now(), publish=False)

    @integration
    def test_interleaved_sessions_retrieve_in_reverse_and_keep_foreign_results_unread(self):
        paper, course = self.session(), self.session()
        claim_a = self.claim(paper('council_ask', target='codex', prompt='A paper', window='文稿', wait_seconds=0))
        claim_b = self.claim(course('council_ask', target='codex', prompt='Z course', window='课程', wait_seconds=0))
        a, b = claim_a['id'], claim_b['id']
        self.finish(a, 'paper answer')
        self.finish(b, 'course answer')

        self.assertIn(a, paper('council_status', id=a))
        self.assertIn('course answer', paper('council_result', id=b))
        self.assertIn('course answer', paper('council_result', id='latest'))
        self.assertEqual(C.read_seen()['ids'], {})
        self.assertFalse((self.records / b / 'live.json').exists())

        self.assertIn('course answer', course('council_result', **claim_b))
        self.assertEqual(set(C.read_seen()['ids']), {b})
        self.assertTrue(C.is_unread(C.job_summary(str(self.records / a), C.DEFAULTS), C.read_seen()))
        self.assertIn('paper answer', paper('council_result', **claim_a))
        self.assertEqual(set(C.read_seen()['ids']), {a, b})

    def test_ambiguous_queries_list_titles_windows_and_reusable_ids(self):
        call = self.local_session()
        a = self.claim(call('council_ask', target='codex', prompt='第一份提纲', window='示例窗口', wait_seconds=0))['id']
        receipt = call('council_debate', question='第二份提纲', window='课程窗口', a='mock', b='mock', moderator='none')
        b = self.claim(receipt)['id']
        self.assertNotIn('自动', receipt)
        for tool in ('council_result', 'council_status'):
            choices = call(tool, error=True)
            self.assertIn('选择会商', choices)
            for rid, title, window in ((a, '第一份提纲', '示例窗口'), (b, '第二份提纲', '课程窗口')):
                self.assertIn(f'{tool}(id="{rid}") · {title} · {window}', choices)

    @integration
    def test_shared_transport_and_restarted_owner(self):
        call = self.session()
        claim = self.claim(call('council_ask', target='codex', prompt='one shared job', wait_seconds=0))
        self.finish(claim['id'], 'owner answer')
        for tool in ('council_status', 'council_result'):
            choices = call(tool, error=True)
            self.assertNotIn('owner answer', choices)
            self.assertNotIn(claim['receipt'], choices)
        self.assertIn('owner answer', call('council_result', id=claim['id']))
        self.assertNotIn('owner answer', call('council_result', id=claim['id'], receipt='wrong', error=True))
        self.assertEqual(C.read_seen()['ids'], {})
        restarted = self.session()
        self.assertIn('owner answer', restarted('council_result', **claim))
        self.assertIn(claim['id'], C.read_seen()['ids'])

    def test_deleted_receipt_cannot_resolve_to_similar_record(self):
        call = self.local_session()
        claim = self.claim(call('council_ask', target='codex', prompt='deleted', wait_seconds=0))
        original = self.records / claim['id']
        original.rename(self.root / 'removed')
        self.record(claim['id'] + '-2')
        self.finish(claim['id'] + '-2', 'another answer')
        for tool in ('council_result', 'council_status'):
            self.assertIn('原记录已移除', call(tool, error=True, id=claim['id']))
        self.assertIn('原记录已移除', call('council_result', error=True, **claim))
        self.assertEqual(C.read_seen()['ids'], {})
        self.assertEqual(C.resolve(claim['id']), str(self.records / (claim['id'] + '-2')))

    def test_launch_receipt_survives_temporarily_unreadable_status(self):
        call = self.local_session()
        claim = self.claim(call('council_ask', target='codex', prompt='status unavailable', wait_seconds=0))
        (self.records / claim['id'] / 'status.json').write_bytes(b'{')
        reply = call('council_result', **claim)
        self.assertIn('状态待核实', reply)
        self.assertEqual(self.claim(reply), claim)
        self.assertEqual(C.read_seen()['ids'], {})

    @integration
    def test_mcp_read_reports_eof_and_response_timeout(self):
        for script, timeout, reason in (
                ("import sys; input(); sys.exit('early exit')", 10, 'MCP output closed.*early exit'),
                ("import time; input(); time.sleep(30)", .2, 'MCP response timed out')):
            with self.subTest(reason=reason):
                call = self.session(script, timeout)
                with self.assertRaisesRegex(AssertionError, reason):
                    call('council_result')

    def test_fresh_session_cannot_take_the_only_global_result_implicitly(self):
        rid = self.record('20261130-110000-问-foreign', origin={'title': '来源窗口'}, prompt='其他会话的问题')
        self.finish(rid, 'private answer')
        call = self.local_session()
        for tool in ('council_result', 'council_status'):
            choices = call(tool, error=True)
            self.assertIn('其他会话的问题 · 来源窗口', choices)
            self.assertNotIn('private answer', choices)
        self.assertIn('private answer', call('council_result', id='latest'))
        self.assertEqual(C.read_seen()['ids'], {})

    def test_tool_descriptions_match_progress_and_panel_requests(self):
        desc = {tool['name']: tool['description'] for tool in MCP.TOOLS}
        self.assertIn('进度怎么样', desc['council_status'])
        self.assertIn('council_status(id)', desc['council_status'])
        self.assertIn('打开面板', desc['council_panel'])
        self.assertIn('council_panel(open=false, serve=true)', desc['council_panel'])
        self.assertNotIn('自动打开', desc['council_debate'])

    def test_uncertain_receipts_include_the_same_id_for_progress_and_result(self):
        rid = self.record('20261130-110001-问-waiting', state='running')
        for state, reason in (('running', 'timeout'), ('unknown', 'unreadable')):
            st = {'state': state, 'stale_reason': reason}
            with self.subTest(reason=reason), patch.object(C, 'read_job_status', return_value=st):
                text, failed = MCP.wait_done(str(self.records / rid), 10)
                self.assertFalse(failed)
                for name in ('council_status', 'council_result'):
                    self.assertIn(f'{name}(id="{rid}")', text)


if __name__ == '__main__':
    unittest.main()
