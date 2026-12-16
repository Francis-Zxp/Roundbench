import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import time
import unittest
from _integration import integration
from unittest.mock import patch

import council as C
import mcp_server as MCP
from test_seen import CouncilEnv, stamp


def worker(root, directory, hold):
    root, directory = Path(root), Path(directory)
    C.TOPIC_DIR, C.REC_DIR, C.WIN_DIR = map(str, (root / '话题', root / '会商记录', root / 'windows'))
    C.PANEL_ON = False
    C.ensure_taskbar = lambda: None
    def answer(member, prompt, **kw):
        return mock_answer(directory, hold, member, prompt)
    C.Participant.ask = answer
    C.run_job(str(directory))


def mock_answer(directory, hold, member, prompt):
    C.save_json(directory / 'entered.json', {'session': member.session_id, 'prompt': prompt})
    if hold:
        deadline = time.monotonic() + 15
        while not (directory / 'release').exists():
            if time.monotonic() >= deadline:
                raise TimeoutError('test did not release this worker')
            time.sleep(.025)
    member.session_id = directory.name
    return {'text': 'reply'}


class TopicQueueTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        env = patch.multiple(C, PANEL_ON=False, WIN_DIR=str(self.work / 'windows'))
        env.start()
        self.addCleanup(env.stop)
        self.topic = C.ensure_topic('same topic')

    def submit(self, question):
        return Path(C.create_ask_job('mock', question, thread=self.topic))

    def start(self, directory, hold=False):
        script = "import sys; sys.path.insert(0, 'tests'); from test_topic_queue import worker; worker(*sys.argv[1:3], sys.argv[3]=='hold')"
        proc = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', '-c', script, str(self.root), str(directory),
                                 'hold' if hold else ''], cwd=Path(C.__file__).parent, stderr=subprocess.PIPE,
                                encoding='utf-8', creationflags=C.NO_WINDOW)
        def close():
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)
        self.addCleanup(close)
        return proc

    def until(self, condition):
        deadline = time.monotonic() + 10
        while not condition():
            if time.monotonic() >= deadline:
                self.fail('Timed out waiting for ' + str(condition))
            time.sleep(.025)

    def local_runners(self, *held):
        def answer(member, prompt, **kw):
            directory = Path(kw['log_path']).parent
            return mock_answer(directory, directory in held, member, prompt)
        self.enterContext(patch.object(C.Participant, 'ask', answer))
        # 断言提前失败时，未提交的队首不能让线程池清理等待一整天。
        cfg = dict(C.DEFAULTS, limits=dict(C.DEFAULTS['limits'], queue_timeout_seconds=30))
        self.enterContext(patch.object(C, 'load_cfg', return_value=cfg))
        pool = self.enterContext(ThreadPoolExecutor(max_workers=3))
        for directory in held:
            self.addCleanup((directory / 'release').touch)
        return lambda d: pool.submit(C.run_job, str(d))

    def test_reverse_runner_order_uses_creation_order_and_fresh_context(self):
        # The oldest question sorts last by name; the third was created after a wall-clock rollback.
        same_second = time.time()
        with patch.object(C, 'now', return_value=stamp(same_second)):
            first = self.submit('Z')
            second = self.submit('B')
        with patch.object(C, 'now', return_value=stamp(same_second - 1)):
            third = self.submit('A')
        self.assertEqual(C.read_job_status(third)['queue'], {'ahead': 2})
        start = self.local_runners(first, second)
        last_worker = start(third)
        mid_worker = start(second)
        self.until(lambda: all(C.read_job_status(d).get('runner_claimed') for d in (second, third)))
        for directory, ahead in ((second, 1), (third, 2)):
            info = C.job_summary(str(directory), C.DEFAULTS)
            self.assertEqual((info['state'], info['queue']), ('queued', {'ahead': ahead}))
            for tool in ('council_result', 'council_status'):
                text, failed = MCP.tool_call(tool, {'id': directory.name})
                self.assertFalse(failed)
                self.assertIn(C.queue_progress(ahead), text)
        index = {r['id']: r for r in C.build_index()['records']}
        self.assertEqual(index[third.name]['queue'], {'ahead': 2})
        head_worker = start(first)
        self.until(lambda: (first / 'entered.json').is_file())
        # Both operations need the topic metadata lock while other runners are waiting for the turn.
        C.add_topic_note(self.topic, 'late note', 'Codex')
        C.note_handoff(self.topic, 'claude', 'handoff.md', '')
        (first / 'release').touch()
        self.until(lambda: (second / 'entered.json').is_file() and C.read_job_status(third).get('queue') == {'ahead': 1})
        self.assertFalse((third / 'entered.json').exists())
        self.assertNotIn('queue', C.read_job_status(second))
        self.assertEqual(C.rjson(second / 'entered.json')['session'], first.name)
        self.assertIn('late note', C.rjson(second / 'entered.json')['prompt'])
        (second / 'release').touch()
        for job in (head_worker, mid_worker, last_worker):
            job.result(timeout=12)
        self.assertEqual(C.rjson(third / 'entered.json')['session'], second.name)
        topic = C.require_topic(C.thread_paths(self.topic)[0])
        self.assertEqual([t['id'] for t in topic['turns']], [d.name for d in (first, second, third)])
        self.assertEqual(topic['handoffs'][0]['file'], 'handoff.md')
        self.assertNotIn('queue', C.read_job_status(third))

    @integration
    def test_killed_owner_and_killed_waiter_release_the_third_runner(self):
        first, second, third = (self.submit(q) for q in ('head', 'middle', 'last'))
        head = self.start(first, hold=True)
        self.until(lambda: (first / 'entered.json').is_file())
        middle = self.start(second)
        last = self.start(third)
        self.until(lambda: all(C.read_job_status(d).get('runner_claimed') for d in (second, third)))
        middle.kill()
        middle.wait(timeout=5)
        self.until(lambda: C.read_job_status(third).get('queue') == {'ahead': 1})
        head.kill()
        head.wait(timeout=5)
        self.assertEqual(last.wait(timeout=10), 0, last.stderr.read())
        self.assertEqual(C.read_job_status(third)['state'], 'done')
        self.assertEqual([C.read_job_status(d).get('stale_reason') for d in (first, second)], ['exited', 'exited'])

    def test_queue_timeout_uses_monotonic_clock_and_error_does_not_block_next(self):
        first, second = self.submit('first'), self.submit('waiting')
        cfg = dict(C.DEFAULTS, limits=dict(C.DEFAULTS['limits'], queue_timeout_seconds=.08))
        with patch.object(C, 'load_cfg', return_value=cfg), patch.object(C.time, 'time', return_value=10.0):
            with self.assertRaisesRegex(C.TopicBusy, '排队超时'):
                C.run_ask(str(second), C.rjson(second / 'job.json'))
        self.assertNotIn('queue', C.read_job_status(second))
        third = self.submit('third')
        with patch.object(C.Participant, 'ask', side_effect=C.CouncilError('failed')):
            with self.assertRaisesRegex(C.CouncilError, 'failed'):
                C.run_job(str(first))
        C.run_job(str(third))
        self.assertEqual(C.read_job_status(third)['state'], 'done')

    @integration
    def test_simultaneous_claims_of_the_head_run_it_only_once(self):
        head = self.submit('same ticket')
        workers = [self.start(head, hold=True), self.start(head, hold=True)]
        self.until(lambda: (head / 'entered.json').is_file() and any(p.poll() is not None for p in workers))
        (head / 'release').touch()
        self.assertEqual(sorted(p.wait(timeout=10) for p in workers), [0, 1])
        self.assertEqual([t['id'] for t in C.require_topic(C.thread_paths(self.topic)[0])['turns']], [head.name])

    def test_external_topic_lock_times_out_without_holding_the_metadata_lock(self):
        directory = self.submit('busy')
        cfg = dict(C.DEFAULTS, limits=dict(C.DEFAULTS['limits'], queue_timeout_seconds=.08))
        jp, _, lp = C.thread_paths(self.topic)
        with C.ThreadLock(lp), patch.object(C, 'load_cfg', return_value=cfg):
            with self.assertRaisesRegex(C.CouncilError, '排队超时'):
                C.run_job(str(directory))
            with C.file_lock(jp + '.lck', wait=False):
                self.assertEqual(C.read_job_status(directory)['state'], 'error')

    def test_abandoned_submitter_before_runner_assignment_is_skipped(self):
        first = self.submit('orphan')
        C.set_status(str(first), publish=False, pid=0)
        self.assertEqual(C.read_job_status(first)['stale_reason'], 'unreadable')
        alive = C.pid_alive
        self.enterContext(patch.object(C, 'pid_alive', side_effect=lambda pid: False if pid == 42 else alive(pid)))
        C.set_status(str(first), publish=False, pid=None, submitter_pid=42, submitter_birth=None)
        second = self.submit('after orphan')
        self.assertNotIn('queue', C.read_job_status(second))
        C.run_job(str(second))
        self.assertEqual(C.read_job_status(first)['state'], 'error')

    def test_preexisting_jobs_without_tickets_stay_ahead_of_new_asks(self):
        older = []
        for i, rid in enumerate(('legacy-z', 'legacy-a')):
            self.record(rid, state='queued', target={'engine': 'mock'}, thread=self.topic, files=[], dirs=[],
                        sandbox='read-only')
            path = self.records / rid / 'job.json'
            os.utime(path, (100 + i, 100 + i))
            older.append(path.parent)
        new = self.submit('new')
        self.assertEqual(C.read_job_status(new)['queue'], {'ahead': 2})
        start = self.local_runners()
        last = start(new)
        middle = start(older[1])
        self.until(lambda: C.read_job_status(older[1]).get('queue') == {'ahead': 1})
        C.run_job(str(older[0]))
        for job in (middle, last):
            job.result(timeout=10)
        history = C.require_topic(C.thread_paths(self.topic)[0])['turns']
        self.assertEqual([t['id'] for t in history], ['legacy-z', 'legacy-a', new.name])

    def test_mcp_ask_timeout_returns_queue_number_and_claim(self):
        self.submit('first')
        create = C.create_ask_job
        with patch.object(C, 'create_ask_job', lambda target, *a, **kw: create('mock', *a, **kw)), \
                patch.object(C, 'spawn_runner'), patch.object(MCP, 'show_panel'), patch.object(MCP, 'origin', return_value={}):
            answer, failed = MCP.tool_call('council_ask', {'target': 'codex', 'prompt': 'second',
                                                          'thread': self.topic, 'wait_seconds': 0})
        self.assertFalse(failed)
        self.assertIn(C.queue_progress(1), answer)
        self.assertRegex(answer, r'council_result\(id="[^"]+", receipt="[^"]+"\)')
