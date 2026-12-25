"""v4.12：停止、到此收尾、接着跑、换一位回答、直接开一场、立场。"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

import council as C
import mcp_server as MCP
from _integration import integration
import test_panel_ask   # 只借它的 HTTP 服务；按模块引用，免得父类的测试在这里又跑一遍
from test_seen import CouncilEnv


class Killed(BaseException):
    """执行进程在这一刻被结束：之后什么都不会再写。"""


def runner(root, directory, model):
    """真实执行进程里跑的：甲马上答完，乙起一个「引擎」，它还有自己的子进程。"""
    root = Path(root)
    C.TOPIC_DIR, C.REC_DIR, C.WIN_DIR, C.WORK_DIR = map(str, (root / '话题', root / '会商记录', root / 'windows', root / 'workspace'))
    C.PANEL_ON, C.ensure_taskbar, C.codex_weekly_used = False, lambda: None, lambda: None

    def ask(member, prompt, **kw):
        if member.engine == 'codex':
            return {'text': '甲已经写完的发言'}
        C.run_proc([sys.executable, '-c', model], '', str(root), os.environ, 60, None,
                   lambda line: Path(directory, 'pids').write_text(line, encoding='ascii'))
    C.Participant.ask = ask
    C.run_job(directory)


MODEL = ("import os, subprocess, sys, time; "
         "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); "
         "print(os.getpid(),p.pid,flush=True); time.sleep(30)")


class ControlCase(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        for p in (patch.multiple(C, PANEL_ON=False, codex_weekly_used=lambda: None, WIN_DIR=str(self.work)),
                  patch.object(C, 'ensure_ag_ready', return_value=({}, False))):
            p.start()
            self.addCleanup(p.stop)
        self.calls = []

    def debate(self, **kw):
        kw = {'a': 'codex', 'b': 'claude', 'moderator': 'claude', 'rounds': 2, 'verify': False, **kw}
        return C.create_debate_job('先做大样本吗', **kw)

    def play(self, d, script=None, resume=False):
        """真的跑一遍辩论。script(席位, 第几轮) 返回发言，或抛异常；没给就照常答。"""
        def ask(member, prompt, **kw):
            seat = {'甲': 'a', '乙': 'b', '丙': 'c'}.get(Path(kw['log_path']).stem, 'mod')
            found = re.search(r'第 (\d+) 轮交叉质询', prompt)
            number = int(found[1]) if found else 0
            self.calls.append((seat, number, prompt))
            text = script(seat, number) if script else None
            return {'text': text or f'{seat}{number} 的发言\n【分歧状态】仍有分歧：样本'}
        with patch.object(C.Participant, 'ask', ask):
            if resume:
                with patch.object(C, 'spawn_runner', side_effect=C.run_job):
                    return C.resume_job(d)
            return C.run_job(d)

    def killed(self, d, seat, number):
        """跑到某一席要写的时候，执行进程突然没了。其余席位照常写完。"""
        def script(s, n):
            if (s, n) == (seat, number):
                raise Killed()
        with self.assertRaises(Killed):
            self.play(d, script)
        self.calls.clear()

    def stop(self, d, **kw):
        with patch.object(C, '_end_process', return_value=True) as end:
            result = C.stop_job(d, **kw)
        st = C.read_job_status(d)
        end.assert_called_once_with(st['pid'], st['pid_birth'])
        return result

    def text(self, d, name='transcript.md'):
        return Path(d, name).read_text(encoding='utf-8')

    def now(self, d):
        return C.job_now(C.rjson(os.path.join(d, 'job.json')), C.job_status_readonly(d), C.rjson(os.path.join(d, 'live.json')), d)


class StopTests(ControlCase):
    def test_a_stopped_debate_keeps_its_statements_and_goes_on_from_there(self):
        d = self.debate()
        self.killed(d, 'b', 1)
        result = self.stop(d)
        self.assertEqual(result, {'id': Path(d).name, 'state': 'stopped'})
        st, text = C.read_job_status(d), self.text(d)
        self.assertEqual((st['state'], st['partial_round'], C.status_label(st)), ('stopped', 1, '已停止'))
        self.assertIn('## 第 1 轮 · 交叉质询 · 部分完成', text)
        self.assertIn('a1 的发言', text)
        self.assertEqual(text.count('⚠ 已停止'), 1)
        self.assertNotIn('seat_errors', {k for k, v in st.items() if v})
        now = self.now(d)
        self.assertEqual((now['state'], now['resume']), ('stopped', {'phase': 'cross', 'round': 1, 'saved': 3}))
        self.assertNotIn('failed', now)
        self.assertEqual(C.rjson(os.path.join(d, 'live.json'))['act'], {})
        self.assertFalse(C.is_unread(C.job_summary(d, C.load_cfg()), C.read_seen()))   # 自己按的停止不算未读
        answer = C.result_text(d)
        self.assertIn('不是出错', answer)
        self.assertIn('council resume', answer)
        old = st['attempt_id']
        self.play(d, resume=True)
        # 只补停下的那一席和后面的，已经交的不重写
        self.assertEqual(sorted((s, n) for s, n, _ in self.calls), [('a', 2), ('b', 1), ('b', 2), ('mod', 0)])
        st, text = C.read_job_status(d), self.text(d)
        self.assertEqual(st['state'], 'done')
        self.assertNotEqual(st['attempt_id'], old)
        self.assertEqual([text.count(f'## 第 {n} 轮 · ') for n in range(3)], [1, 1, 1])
        self.assertNotIn('已停止', text)
        self.assertNotIn('部分完成', text)
        self.assertEqual(self.now(d)['round'], 2)

    def test_nothing_saved_yet_starts_over(self):
        d = self.debate()
        def script(seat, number):
            raise Killed()
        with self.assertRaises(Killed):
            self.play(d, script)
        self.calls.clear()
        self.stop(d)
        self.assertEqual(self.now(d)['resume'], {'phase': 'open', 'round': 0, 'saved': 0})
        self.assertNotIn('## 第 0 轮', self.text(d))
        self.play(d, resume=True)
        self.assertEqual(C.read_job_status(d)['state'], 'done')
        self.assertEqual(self.text(d).count('# 会商记录'), 1)

    def test_a_round_with_no_statement_falls_back_to_the_last_finished_one(self):
        d = self.debate()
        def script(seat, number):
            if number == 1:
                raise Killed()
        with self.assertRaises(Killed):
            self.play(d, script)
        self.calls.clear()
        self.stop(d)
        self.assertEqual(self.now(d)['resume'], {'phase': 'cross', 'round': 1, 'saved': 2})
        self.assertNotIn('## 第 1 轮', self.text(d))
        self.play(d, resume=True)
        self.assertEqual(sorted((s, n) for s, n, _ in self.calls), [('a', 1), ('a', 2), ('b', 1), ('b', 2), ('mod', 0)])
        self.assertEqual(C.read_job_status(d)['state'], 'done')

    def test_a_seat_that_had_already_failed_stays_failed(self):
        d = self.debate(c='codex')
        def script(seat, number):
            if seat == 'b':
                raise C.CouncilError('额度用完了')
            if seat == 'c':
                while not (C.read_job_status(d).get('progress_detail') or {}).get('done'):
                    time.sleep(.01)   # 等甲交了稿、乙出了错
                time.sleep(.1)
                raise Killed()
        with self.assertRaises(Killed):
            self.play(d, script)
        self.stop(d)
        st, text = C.read_job_status(d), self.text(d)
        self.assertEqual([(e['seat'], e['round'], e['error']) for e in st['seat_errors']], [('乙', 0, '额度用完了')])
        self.assertIn('⚠ 额度用完了', text)
        self.assertIn('⚠ 已停止', text)
        self.assertEqual({s['seat']: s['state'] for s in self.now(d)['seats']}['b'], 'fail')

    def test_stopping_the_summary_keeps_every_round(self):
        d = self.debate(rounds=1)
        self.killed(d, 'mod', 0)
        before = self.text(d)
        self.stop(d)
        self.assertEqual(self.text(d), before)
        self.assertEqual(self.now(d)['resume'], {'phase': 'summary', 'round': 1, 'saved': 4})
        self.play(d, resume=True)
        self.assertEqual([(s, n) for s, n, _ in self.calls], [('mod', 0)])

    def test_a_question_that_never_started_is_stopped_without_ending_any_process(self):
        topic = C.ensure_topic('同一个话题')
        first, second = (C.create_ask_job('mock', q, thread=topic) for q in ('先问的', '后问的'))
        with patch.object(C, '_end_process') as end:
            C.stop_job(first)
        end.assert_not_called()
        self.assertEqual(C.read_job_status(first)['state'], 'stopped')
        self.assertNotIn('resume', self.now(first))
        with self.assertRaises(C.CouncilError):   # 晚一步才来启动的，认领不了
            C.run_job(first)
        self.assertEqual(C.read_job_status(first)['state'], 'stopped')
        C.run_job(second)   # 排在后面的照常前进
        self.assertEqual(C.read_job_status(second)['state'], 'done')

    def test_only_active_sessions_can_be_stopped(self):
        for state in ('done', 'error', 'interrupted'):
            d = str(self.records / self.record('结束-' + state, state=state))
            with self.subTest(state=state), patch.object(C, '_end_process') as end:
                with self.assertRaisesRegex(C.CouncilError, '不在进行中'):
                    C.stop_job(d)
                end.assert_not_called()
        d = str(self.records / self.record('坏掉的'))
        Path(d, 'status.json').write_text('{', encoding='utf-8')
        with self.assertRaisesRegex(C.CouncilError, '无法读取'):
            C.stop_job(d)

    def test_a_process_that_cannot_be_verified_is_left_alone(self):
        self.assertFalse(C._end_process(os.getpid(), C.pid_birth(os.getpid())))   # 绝不结束自己
        self.assertFalse(C._end_process(os.getpid(), None))
        d = self.debate()
        C.set_status(d, publish=False, state='running', pid=os.getpid(), pid_birth=C.pid_birth(os.getpid()), runner_claimed=True)
        with self.assertRaisesRegex(C.CouncilError, '没能停下'):
            C.stop_job(d)
        self.assertEqual(C.read_job_status(d)['state'], 'running')

    def test_stopping_twice_is_harmless(self):
        d = self.debate()
        with patch.object(C, '_end_process'):
            C.stop_job(d)
            version = C.result_version(C.read_job_status(d))
            self.assertEqual(C.stop_job(d)['state'], 'stopped')
        self.assertEqual(C.result_version(C.read_job_status(d)), version)

    def test_an_answer_written_at_the_last_moment_is_still_offered(self):
        d = C.create_ask_job('mock', '问题')
        Path(d, 'answer.md').write_text('写好的回答', encoding='utf-8')
        C.stop_job(d)
        self.assertIn('answer.md', C.result_text(d))

    def test_old_runners_status_without_phase_can_be_stopped(self):
        # v4.11 的执行进程正在跑：没有 phase_at、流水没有席位
        d = self.debate()
        Path(d, 'transcript.md').write_text('# 会商记录\n', encoding='utf-8')
        C.save_json(os.path.join(d, 'round-0.json'), {'甲': {'text': '旧版写的'}})
        C.set_status(d, publish=False, state='running', pid=4321, pid_birth='1', runner_claimed=True,
                     progress_detail={'stage': 'round', 'round': 0, 'done': 1, 'total': 2})
        with patch.object(C, 'pid_alive', return_value=True), patch.object(C, 'pid_birth', return_value='1'), \
                patch.object(C, '_end_process', return_value=True):
            C.stop_job(d)
        self.assertIn('旧版写的', self.text(d))
        self.assertEqual(C.read_job_status(d)['partial_round'], 0)


class RaceTests(ControlCase):
    def together(self, d, *actions):
        """都看过第一眼、都在等同一把锁，再一起放行。"""
        ready, results = threading.Barrier(len(actions) + 1), [None] * len(actions)
        look = C.read_job_status
        first = threading.local()
        def slow(*a, **kw):
            st = look(*a, **kw)
            if threading.current_thread() is not threading.main_thread() and not getattr(first, 'done', False):
                first.done = True
                ready.wait(10)
            return st
        def run(i, action):
            try:
                results[i] = action(d)
            except C.CouncilError as exc:
                results[i] = exc
        with patch.object(C, 'read_job_status', slow), C.file_lock(C.record_file(d, 'flow.lock')):
            threads = [threading.Thread(target=run, args=x) for x in enumerate(actions)]
            for t in threads:
                t.start()
            ready.wait(10)
            time.sleep(.1)
        for t in threads:
            t.join(15)
        return results

    def test_two_resumes_start_one_runner(self):
        d = self.debate()
        C.stop_job(d)
        with patch.object(C, 'spawn_runner') as spawn:
            results = self.together(d, C.resume_job, C.resume_job)
        self.assertEqual(spawn.call_count, 1)
        self.assertEqual(sorted(type(r).__name__ for r in results), ['CouncilError', 'dict'])

    def test_stop_and_resume_of_a_stopped_debate_agree_on_the_outcome(self):
        d = self.debate()
        C.stop_job(d)
        attempt = C.read_job_status(d)['attempt_id']
        with patch.object(C, 'spawn_runner') as spawn:
            stop, resume = self.together(d, C.stop_job, C.resume_job)
        spawn.assert_called_once()
        self.assertEqual(resume['state'], 'queued')
        # 停止要么先到（本来就停着，什么也没变），要么发现已经接着跑了而不动它；绝不会把刚接上的又停掉
        self.assertTrue(isinstance(stop, C.CouncilError) or stop['state'] == 'stopped')
        st = C.read_job_status(d)
        self.assertEqual(st['state'], 'queued')
        self.assertNotEqual(st['attempt_id'], attempt)

    def test_stop_and_resume_of_a_running_debate_only_stop(self):
        d = self.debate()
        self.killed(d, 'b', 0)
        with patch.object(C, 'spawn_runner') as spawn, patch.object(C, '_end_process', return_value=True):
            stop, resume = self.together(d, C.stop_job, C.resume_job)
        spawn.assert_not_called()
        self.assertEqual(stop['state'], 'stopped')
        self.assertIsInstance(resume, C.CouncilError)
        self.assertEqual(C.read_job_status(d)['state'], 'stopped')

    def test_a_late_runner_cannot_bring_back_a_stopped_resume(self):
        # 接着跑已经登记、执行进程还没认领时又按了停止
        d = self.debate()
        self.killed(d, 'b', 1)
        self.stop(d)
        C.reopen_debate(d)
        C.stop_job(d)
        with self.assertRaises(C.CouncilError):
            C.run_job(d)
        self.assertEqual(C.read_job_status(d)['state'], 'stopped')
        self.assertEqual(self.now(d)['resume']['round'], 1)


class WrapupTests(ControlCase):
    def test_the_round_in_progress_is_the_last_one(self):
        d = self.debate(rounds=4)
        seen = {}
        def script(seat, number):
            if (seat, number) == ('a', 1):
                seen.update(C.wrapup_job(d))
                seen['now'] = self.now(d)
        self.play(d, script)
        self.assertTrue(seen['wrapping'] and seen['now']['wrapping'])
        self.assertEqual({n for _, n, _ in self.calls}, {0, 1})
        self.assertIn('> 按要求到此收尾', self.text(d))
        self.assertIn('交叉质询：1 轮（按要求提前收尾）', self.text(d, 'summary.md'))
        now = self.now(d)
        self.assertEqual((now['state'], now['round'], now['rounds']), ('done', 1, 4))
        self.assertNotIn('wrapping', now)

    def test_the_request_survives_a_crash_and_a_resume(self):
        d = self.debate(rounds=3)
        def script(seat, number):
            if (seat, number) == ('a', 1):
                C.wrapup_job(d)
            if (seat, number) == ('b', 1):
                time.sleep(.2)
                raise C.CouncilError('断网了')
        with self.assertRaises(C.CouncilError):
            self.play(d, script)
        self.calls.clear()
        self.play(d, resume=True)
        self.assertEqual([(s, n) for s, n, _ in self.calls], [('b', 1), ('mod', 0)])
        self.assertEqual(self.text(d).count('按要求到此收尾'), 1)

    def test_the_round_it_was_pressed_in_is_written_even_if_nobody_had_answered(self):
        d = self.debate(rounds=3)
        def script(seat, number):
            if number == 1:
                if seat == 'a':
                    C.wrapup_job(d)
                time.sleep(.2)
                raise Killed()
        with self.assertRaises(Killed):
            self.play(d, script)
        self.stop(d)
        self.calls.clear()
        self.play(d, resume=True)
        self.assertEqual(sorted((s, n) for s, n, _ in self.calls), [('a', 1), ('b', 1), ('mod', 0)])
        self.assertEqual(self.text(d).count('按要求到此收尾'), 1)

    def test_only_a_debate_in_the_middle_of_a_round_can_be_wrapped_up(self):
        ask = C.create_ask_job('mock', '问题')
        with self.assertRaisesRegex(C.CouncilError, '只有辩论'):
            C.wrapup_job(ask)
        d = self.debate(rounds=1)
        with self.assertRaisesRegex(C.CouncilError, '没有正在进行的一轮'):
            C.wrapup_job(d)
        def script(seat, number):
            if seat == 'mod':
                with self.assertRaisesRegex(C.CouncilError, '没有正在进行的一轮'):
                    C.wrapup_job(d)
        self.play(d, script)
        with self.assertRaisesRegex(C.CouncilError, '不在进行中'):
            C.wrapup_job(d)

    def test_a_runner_from_an_older_version_says_so(self):
        d = self.debate()
        C.set_status(d, publish=False, state='running', pid=os.getpid(), runner_claimed=True,
                     progress_detail={'stage': 'round', 'round': 0, 'done': 0, 'total': 2})
        with self.assertRaisesRegex(C.CouncilError, '旧版本'):
            C.wrapup_job(d)


class AntigravityTests(ControlCase):
    def setUp(self):
        super().setUp()
        self.ticket = {'turn': 't1', 'before': -1, 'sent_at': time.time(), 'delivery': 'accepted', 'host_pid': 1}

    def test_a_stopped_question_leaves_its_conversation(self, clock=0):
        topic = C.ensure_topic('话题')
        d = C.create_ask_job('antigravity', '问题', thread=topic)
        jp = C.thread_paths(topic)[0]
        info = C.require_topic(jp)
        info['sessions']['antigravity'] = {'id': 'conv-2', 'previous': ['conv-1'],
                                           'pending': dict(self.ticket, job_id=Path(d).name, request_key='k')}
        C.save_topic(jp, info)
        real = time.time
        with patch.object(C.time, 'time', lambda: real() + clock):
            live = C.LiveWriter(d, {'ask': 'antigravity'})
            live.flow('ask', 'user', 'antigravity', '问题', 'answer')
            live.finish()
        C.set_status(d, publish=False, state='running', pid=os.getpid(), pid_birth=C.pid_birth(os.getpid()), flow=live.flows())
        self.assertEqual(self.stop(d)['left'], ['antigravity'])
        self.assertEqual(C.require_topic(jp)['sessions']['antigravity'], {'previous': ['conv-1', 'conv-2']})
        self.assertIn('自己的窗口', C.control_text({'id': Path(d).name, 'left': ['antigravity']}))

    def test_a_clock_that_was_set_back_changes_nothing(self):
        self.test_a_stopped_question_leaves_its_conversation(clock=90)

    def rejoin(self, rows, *, rejoin=True, **ticket):
        member = C.Participant('antigravity', C.load_cfg())
        member.request_key = 'k'
        run = self.run_ = unittest.mock.Mock(cfg=C.load_cfg(), rejoin=rejoin)
        saved = {'id': 'conv', 'model': 'gemini-hydrogen', 'effort': 'high', 'pending': dict(self.ticket, request_key='k', **ticket)}
        with patch.object(C, 'ag_rows', return_value=rows), patch.object(C, '_record_ag_choice'), patch.object(C, 'ag_hub', return_value={}), \
                patch.object(C, 'ag_wait', return_value=('等到的回答', {}, [])) as wait:
            return C._recover_ag_request({}, 'a', member, run, saved), wait

    def test_a_resumed_seat_waits_for_the_turn_it_already_sent(self):
        busy = [{'type': 'USER_INPUT', 'step_index': 0, 'content': f'只读\n[council-turn t1]\n\n问题'}]
        result, wait = self.rejoin(busy)
        self.assertEqual((result['text'], result['session_id']), ('等到的回答', 'conv'))
        self.assertEqual(wait.call_args.args[:2], ('conv', -1))
        model, progress = wait.call_args.args[8:]                 # 等的时候也看额度，用当时真正用的模型去查
        self.assertEqual(model, 'gemini-hydrogen-high')
        progress('额度用完了')
        self.run_.status.assert_called_once_with(progress='额度用完了')
        self.run_.live.bind.assert_called_once()
        self.run_.live.clear.assert_called_once_with('a')
        with self.assertRaises(C.CouncilError):   # 不是停过再接着跑的，照旧不等
            self.rejoin(busy, rejoin=False)

    def test_a_turn_that_ended_without_an_answer_is_let_go(self):
        d = self.debate(a='antigravity', b='codex')
        job, cfg = C.rjson(os.path.join(d, 'job.json')), C.load_cfg()
        file = C.record_file(d, 'ag-a-0.json')
        key = C._ag_request_key(job['id'], 'a', 0, job['question'])
        C.save_json(file, {'id': 'conv', 'pending': dict(self.ticket, request_key=key, host_pid=None)})
        busy = [{'type': 'USER_INPUT', 'step_index': 0, 'content': '只读\n[council-turn t1]\n\n问题'}]
        with patch.object(C, 'ag_rows', return_value=busy), patch.object(C, 'ag_hub', return_value={}), \
                patch.object(C, 'ag_wait', side_effect=C.AgStopped('5 小时额度用完了')), self.assertRaises(C.AgStopped):
            C.resolve_pending_ag(job, 'a', C.Participant('antigravity', cfg), unittest.mock.Mock(cfg=cfg, d=d, rejoin=True))
        self.assertEqual(C.rjson(file), {'id': 'conv'})   # 再接着跑时在原对话里重新问，不会一直说「上一轮还在进行」

    def test_a_turn_that_never_left_is_asked_again(self):
        result, wait = self.rejoin([], delivery='unknown')
        self.assertIsNone(result)
        wait.assert_not_called()


class StanceTests(ControlCase):
    def test_each_seat_gets_its_own_side_and_the_moderator_is_told(self):
        d = self.debate(rounds=1, c='codex', stances={'a': 'pro', 'b': '反方'})
        self.assertEqual(C.rjson(os.path.join(d, 'job.json'))['stances'], {'a': 'pro', 'b': 'con'})
        self.play(d)
        for seat, number, prompt in self.calls:
            sides = re.findall('【你的立场：(..)】', prompt)
            with self.subTest(seat=seat, number=number):
                self.assertEqual(sides, {'a': ['正方'], 'b': ['反方'], 'c': [], 'mod': []}[seat])
                self.assertEqual('如实承认' in prompt, seat in 'ab')
                self.assertEqual('【立场安排】甲 正方、乙 反方' in prompt, seat == 'mod')
        self.assertIn('- 立场：甲 正方、乙 反方\n', self.text(d))
        self.assertIn('- 立场：甲 正方、乙 反方（事先分配）', self.text(d, 'summary.md'))
        self.assertEqual({s['seat']: s.get('stance') for s in self.now(d)['seats']}, {'a': 'pro', 'b': 'con', 'c': None, 'mod': None})
        stats = C.stats_transcript(self.text(d), '先做大样本吗', 3)
        self.assertEqual((stats['r'], [None in row for row in stats['al']]), (1, [False, False]))

    def test_bad_stances_are_refused_before_anything_is_created(self):
        for stances in ({'c': 'pro'}, {'a': 'maybe'}, {'a': 1}, ['pro'], {'mod': 'pro'}, {'': 'pro'}, {'ab': 'pro'}):
            with self.subTest(stances=stances), self.assertRaises(C.CouncilError):
                self.debate(stances=stances)
        self.assertEqual(list(self.records.iterdir()), [])
        self.assertNotIn('stances', C.rjson(os.path.join(self.debate(), 'job.json')))


class EntryTests(ControlCase):
    def test_mcp_and_cli_share_one_wording(self):
        d = self.debate()
        rid = Path(d).name
        with self.assertRaisesRegex(C.CouncilError, '完整'):   # latest 可能是别的窗口的会商
            MCP.tool_call('council_stop', {'id': 'latest'})
        with self.assertRaisesRegex(C.CouncilError, '没有正在进行的一轮'):
            MCP.tool_call('council_stop', {'id': rid, 'mode': 'wrapup'})
        text, failed = MCP.tool_call('council_stop', {'id': rid})
        self.assertFalse(failed)
        self.assertIn('已停止', text)
        self.assertIn('council resume ' + rid, text)
        text, failed = MCP.tool_call('council_result', {'id': rid})
        self.assertFalse(failed)   # 停止不是出错，不能让 AI 当成失败去重试
        self.assertIn('不要重新提交', text)
        self.assertNotIn('council_result(', text)
        with patch('builtins.print') as out:
            self.assertEqual(C.main(['stop', rid]), 0)
            self.assertIn('已停止', out.call_args.args[0])
            self.assertEqual(C.main(['wrapup', rid]), 2)

    def test_mcp_passes_stances_and_cli_parses_them(self):
        with patch.object(C, 'create_debate_job', side_effect=C.CouncilError('记下参数')) as create:
            with self.assertRaises(C.CouncilError):
                MCP.tool_call('council_debate', {'question': '题目', 'stances': {'a': 'pro'}})
            self.assertEqual(create.call_args.kwargs['stances'], {'a': 'pro'})
            with patch('builtins.print'):
                self.assertEqual(C.main(['debate', '题目', '--stances', 'a=pro, b=con']), 2)
            self.assertEqual(create.call_args.kwargs['stances'], {'a': 'pro', 'b': 'con'})
        with self.assertRaisesRegex(C.CouncilError, 'stances'):
            MCP.tool_call('council_debate', {'question': '题目', 'stances': 'a=pro'})

    def test_cli_resumes_a_stopped_debate_in_the_foreground(self):
        d = self.debate(rounds=1)
        C.stop_job(d)
        with patch.object(C.Participant, 'ask', return_value={'text': '无实质分歧'}), patch('builtins.print'), patch.object(C, '_cli_receipt'):
            self.assertEqual(C.main(['resume', Path(d).name]), 0)
        self.assertEqual(C.read_job_status(d)['state'], 'done')


class ApiTests(test_panel_ask.PanelApiTests):
    def job(self, rid):
        return json.loads(Path(self.records, rid, 'job.json').read_text(encoding='utf-8'))

    def test_start_an_ask_and_a_debate_once_per_click(self):
        body = {'kind': 'ask', 'prompt': ' 这样行吗 ', 'target': 'codex', 'thread': '新话题', 'request_id': 'r-1'}
        code, first = self.post('/api/start', body)
        self.assertEqual((code, first['ok']), (200, True), first)
        self.assertEqual(self.post('/api/start', body)[1]['id'], first['id'])   # 重复点击不会做两遍
        self.assertEqual(self.post('/api/start', dict(body, prompt='换了内容'))[0], 409)
        job = self.job(first['id'])
        self.assertEqual((job['kind'], job['prompt'], job['thread'], job['source']), ('ask', '这样行吗', '新话题', '面板'))
        code, reply = self.post('/api/start', {'kind': 'debate', 'prompt': '先做大样本吗', 'a': 'codex', 'b': 'claude', 'c': 'antigravity',
                                               'moderator': 'claude', 'rounds': 1, 'stances': {'a': 'pro', 'b': 'con'}, 'request_id': 'r-2'})
        self.assertEqual((code, reply['ok']), (200, True), reply)
        job = self.job(reply['id'])
        self.assertEqual((job['kind'], job['rounds'], job['c']['engine'], job['stances']), ('debate', 1, 'antigravity', {'a': 'pro', 'b': 'con'}))
        self.assertEqual(C.spawn_runner.call_count, 2)

    def test_start_refuses_what_it_does_not_know(self):
        good = {'kind': 'debate', 'prompt': '题目', 'a': 'codex', 'b': 'claude', 'moderator': 'none', 'rounds': 1}
        for change in ({'kind': 'talk'}, {'kind': ['ask']}, {'prompt': ' '}, {'rounds': '2'}, {'rounds': 9}, {'a': ''}, {'a': 3}, {'files': ['x']},
                       {'stances': {'c': 'pro'}}, {'stances': 'pro'}, {'template': '没有这个'}):
            with self.subTest(change=change):
                code, reply = self.post('/api/start', {**good, **change})
                self.assertEqual((code, reply['ok']), (400, False))
        self.assertEqual(self.post('/api/start', {'kind': 'ask', 'prompt': '没说问谁'})[0], 400)
        self.assertEqual(list(self.records.iterdir()), [])

    def test_stop_wrapup_and_resume(self):
        d = C.create_debate_job('题目', a='codex', b='claude', moderator='none')
        rid = Path(d).name
        self.assertEqual(self.post('/api/wrapup', {'id': rid})[0], 400)
        code, reply = self.post('/api/stop', {'id': rid, 'request_id': 's-1'})
        self.assertEqual((code, reply['ok'], reply['state']), (200, True, 'stopped'))
        self.assertEqual(self.snapshot_jobs(rid)[rid]['now']['state'], 'stopped')
        code, reply = self.post('/api/resume', {'id': rid, 'request_id': 's-2'})
        self.assertEqual((code, reply['ok'], reply['state']), (200, True, 'queued'))
        self.assertEqual(self.post('/api/resume', {'id': rid, 'request_id': 's-2'})[1], reply)   # 重复点击拿到同一个结果
        self.assertEqual(self.post('/api/resume', {'id': rid})[0], 400)   # 已经在排队了
        C.spawn_runner.assert_called_once()
        for bad in ('latest', '没有这一条', '../x', None, 3):
            with self.subTest(bad=bad):
                self.assertEqual(self.post('/api/stop', {'id': bad})[0], 400)

    def test_a_phone_cannot_use_any_of_them(self):
        for path in ('/api/start', '/api/stop', '/api/wrapup', '/api/resume'):
            with self.subTest(path=path):
                self.assertEqual(self.post(path, {'id': 'x'}, {'X-Council': ''})[0], 403)

    def test_someone_else_answers_the_same_question(self):
        name = self.record('20261201-100000-问-a', state='done', target={'engine': 'codex', 'model': 'gpt-6-astra', 'effort': 'high'}, thread='话题')
        code, reply = self.post('/api/ask', {'ref': name, 'again': True, 'prompt': '同一个问题', 'target': 'claude'})
        self.assertEqual((code, reply['ok']), (200, True), reply)
        job = self.job(reply['id'])
        self.assertEqual((job['target']['engine'], job['target'].get('backend'), job['thread'], job['ref']['id']), ('claude', 'sub', '话题', name))
        self.assertNotEqual(job['target'].get('model'), 'gpt-6-astra')   # 模型和强度不会带给另一位
        code, reply = self.post('/api/ask', {'ref': name, 'again': True, 'prompt': '同一个问题', 'target': 'codex'})
        self.assertEqual(self.job(reply['id'])['target']['model'], 'gpt-6-astra')   # 还是原来那位：和以前一样
        self.assertEqual(self.post('/api/ask', {'ref': name, 'again': True, 'prompt': '问题', 'target': ' '})[0], 400)


for _name in [n for n in dir(test_panel_ask.PanelApiTests) if n.startswith('test_')]:   # 父类的测试由它自己的文件跑
    setattr(ApiTests, _name, None)


class RealProcessTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        p = patch.multiple(C, PANEL_ON=False, codex_weekly_used=lambda: None, WIN_DIR=str(self.work / 'windows'))
        p.start()
        self.addCleanup(p.stop)

    def launch(self, *command, **kw):
        proc = subprocess.Popen([sys.executable, *command], creationflags=C.NO_WINDOW, stderr=subprocess.PIPE, encoding='utf-8',
                                cwd=Path(C.__file__).parent, **kw)
        def close():
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=5)
        self.addCleanup(close)
        return proc

    def until(self, condition, proc=None):
        end = time.monotonic() + 15
        while not condition():
            if time.monotonic() > end or proc and proc.poll() is not None:
                self.fail(proc and proc.poll() is not None and proc.stderr.read() or '等得太久')
            time.sleep(.02)

    @unittest.skipUnless(C.IS_WIN, 'Windows job object')
    @integration
    def test_stop_ends_the_real_runner_and_its_engine_tree(self):
        d = C.create_debate_job('先做大样本吗', a='codex', b='claude', moderator='claude', rounds=1, verify=False)
        bystander = self.launch('-c', 'import time; time.sleep(30)')
        proc = self.launch('-B', '-X', 'utf8', '-c', "import sys; sys.path.insert(0, 'tests'); from test_v412_control import runner; runner(*sys.argv[1:])",
                           str(self.root), d, MODEL)
        pids = Path(d, 'pids')
        self.until(lambda: pids.is_file() and len(pids.read_text().split()) == 2 and
                   (C.read_job_status(d).get('progress_detail') or {}).get('done') == 1, proc)
        tree = [int(x) for x in pids.read_text().split()]
        self.assertTrue(all(map(C.pid_alive, tree)))
        self.assertEqual(C.read_job_status(d)['pid'], proc.pid)
        begun = time.monotonic()
        self.assertEqual(C.stop_job(d)['state'], 'stopped')
        took = time.monotonic() - begun
        self.assertFalse(C.pid_alive(proc.pid))
        self.until(lambda: not any(map(C.pid_alive, tree)))   # 引擎和它自己的子进程都没了
        self.assertIsNone(bystander.poll())   # 旁边的程序不受影响
        self.assertLess(took, 5)
        self.assertIn('甲已经写完的发言', Path(d, 'transcript.md').read_text(encoding='utf-8'))
        self.assertEqual(C.job_status_readonly(d)['state'], 'stopped')
        with patch.object(C.Participant, 'ask', return_value={'text': '补上的发言'}) as ask, patch.object(C, 'spawn_runner', side_effect=C.run_job):
            C.resume_job(d)
        self.assertEqual(ask.call_count, 4)   # 乙补第 0 轮，两位各写第 1 轮，主持人总结；甲写过的不重写
        self.assertEqual(C.read_job_status(d)['state'], 'done')

    @unittest.skipUnless(C.IS_WIN, 'process handles')
    @integration
    def test_a_reused_process_number_is_never_ended(self):
        bystander = self.launch('-c', 'import time; time.sleep(30)')
        birth = C.pid_birth(bystander.pid)
        self.assertTrue(C._end_process(bystander.pid, str(int(birth) - 1)))   # 原来的进程不在了
        self.assertIsNone(bystander.poll())
        d = C.create_debate_job('题目', a='codex', b='claude', moderator='none')
        C.set_status(d, publish=False, state='running', pid=bystander.pid, pid_birth=str(int(birth) - 1), runner_claimed=True)
        with self.assertRaisesRegex(C.CouncilError, '不在进行中'):
            C.stop_job(d)
        self.assertIsNone(bystander.poll())
        self.assertTrue(C._end_process(bystander.pid, birth))   # 身份对得上才结束
        self.assertIsNotNone(bystander.wait(timeout=5))
        self.assertTrue(C._end_process(bystander.pid, birth))   # 已经不在的，算已经结束

    @integration
    def test_stopping_the_head_lets_the_next_question_run(self):
        topic = C.ensure_topic('same topic')
        first, second, third = (C.create_ask_job('mock', q, thread=topic) for q in ('head', 'middle', 'last'))
        script = "import sys; sys.path.insert(0, 'tests'); from test_topic_queue import worker; worker(*sys.argv[1:3], sys.argv[3]=='hold')"
        def start(d, hold=''):
            return self.launch('-B', '-X', 'utf8', '-c', script, str(self.root), d, hold)
        head = start(first, 'hold')
        self.until(lambda: Path(first, 'entered.json').is_file(), head)
        waiting = start(second)
        last = start(third)
        self.until(lambda: all(C.read_job_status(d).get('runner_claimed') for d in (second, third)))
        C.stop_job(second)   # 排队中的
        self.until(lambda: C.read_job_status(third).get('queue') == {'ahead': 1}, last)
        C.stop_job(first)    # 正在写的
        self.assertEqual(last.wait(timeout=10), 0)
        self.assertEqual([C.read_job_status(d)['state'] for d in (first, second, third)], ['stopped', 'stopped', 'done'])
        self.assertIsNotNone(waiting.poll())
        self.assertEqual([t['id'] for t in C.require_topic(C.thread_paths(topic)[0])['turns']], [Path(third).name])


if __name__ == '__main__':
    unittest.main()
