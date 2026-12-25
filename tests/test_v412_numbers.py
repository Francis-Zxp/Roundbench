"""v4.12：额度窗口的长度、每场会商的用量、没写完的辩论怎么统计。"""
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import council as C
from test_v412_control import ControlCase, Killed

CLAUDE = {'input_tokens': 10, 'cache_read_input_tokens': 700, 'cache_creation_input_tokens': 90, 'output_tokens': 40}


class QuotaTests(unittest.TestCase):
    def test_every_window_of_known_length_says_how_long_it_is(self):
        now = 1_800_000_000
        win = lambda used: {'used': used, 'resets_at': now + 3600}
        view = C.quota_view({
            'claude_live': {'fetched_ts': now - 5, 'five_hour': win(30), 'seven_day': win(40), 'seven_day_opus': win(50), 'model': dict(win(60), name='某个模型')},
            'codex_quota': dict(win(20), sampled_ts=now - 5, five_hour=dict(win(10), sampled_ts=now - 5)),
            'antigravity': {'running': True, 'checked': now - 5, 'five_hour': .9, 'five_hour_reset': now + 60, 'weekly': .8, 'weekly_reset': now + 60,
                            'model_left': .7, 'model_reset': now + 60, 'model_label': 'Gemini'}}, now)
        got = {(e, r['k'], r['name']): r.get('len') for e, rows in view.items() for r in rows}
        self.assertEqual(got, {('claude', 'five_hour', ''): 18000, ('claude', 'weekly', ''): 604800, ('claude', 'model', 'Opus'): 604800,
                               ('claude', 'model', '某个模型'): None, ('codex', 'five_hour', ''): 18000, ('codex', 'weekly', ''): 604800,
                               ('antigravity', 'five_hour', ''): 18000, ('antigravity', 'weekly', ''): 604800, ('antigravity', 'model', 'Gemini'): None})


class CostTests(ControlCase):
    def test_each_engine_counts_its_cache_its_own_way(self):
        self.assertEqual(C.call_tokens('claude', CLAUDE), [800, 700, 40])
        self.assertEqual(C.call_tokens('codex', {'input_tokens': 800, 'cached_input_tokens': 700, 'output_tokens': 40}), [800, 700, 40])
        self.assertEqual(C.call_tokens('antigravity', {'input_tokens': 100, 'cache_read_tokens': 700, 'output_tokens': 40}), [800, 700, 40])
        for usage in (None, {}, {'input_tokens': 5}, {'output_tokens': 5}, {'input_tokens': '5', 'output_tokens': 5}, []):
            self.assertIsNone(C.call_tokens('claude', usage))
        self.assertIsNone(C.call_tokens('mock', CLAUDE))

    def spend(self, d, fail=None, resume=False, usage=True):
        """每次调用都带用量：Codex 给会话累计值，Claude 给这一次的。"""
        rounds = {}
        def ask(member, prompt, **kw):
            seat = Path(kw['log_path']).stem
            n = rounds[seat] = rounds.get(seat, self.done.get(seat, 0)) + 1
            if fail == (seat, n):
                raise C.CouncilError('额度用完了')
            self.done[seat] = n
            result = {'text': '发言\n【分歧状态】仍有分歧：样本', 'usage': CLAUDE}
            if member.engine == 'codex':
                result.update(session_id='s-' + seat, usage={'input_tokens': 1000 * n, 'cached_input_tokens': 100 * n, 'output_tokens': 10 * n})
            return result if usage else dict(result, usage={})
        with patch.object(C.Participant, 'ask', ask):
            C.run_job(d)

    def setUp(self):
        super().setUp()
        self.done = {}

    def test_a_debate_adds_up_every_seat_and_the_moderator(self):
        d = self.debate(rounds=2)
        self.spend(d)
        # Codex 三轮共 3000/300/30（累计值只取最后一次），Claude 三轮加主持人共 4 次
        expected = {'in': 3000 + 4 * 800, 'cached': 300 + 4 * 700, 'out': 30 + 4 * 40, 'calls': 7}
        st = C.read_job_status(d)
        self.assertEqual((st['cost'], st['spent']), (expected, None))
        self.assertEqual(C.job_summary(d, C.load_cfg())['cost'], expected)
        self.assertIn('"cost": ' + json.dumps(expected), C.record_view_js(d))

    def test_a_resumed_debate_keeps_adding(self):
        d = self.debate(rounds=2)
        with self.assertRaises(C.CouncilError):
            self.spend(d, fail=('乙', 2))
        self.assertNotIn('cost', C.job_summary(d, C.load_cfg()))
        self.spend(d)
        self.assertEqual(C.read_job_status(d)['cost'], {'in': 3000 + 4 * 800, 'cached': 300 + 4 * 700, 'out': 30 + 4 * 40, 'calls': 7})

    def test_no_numbers_no_field(self):
        d = self.debate(rounds=1)
        self.spend(d, usage=False)
        self.assertNotIn('cost', C.read_job_status(d))
        self.assertNotIn('cost', C.job_summary(d, C.load_cfg()))

    def ask(self, engine, usage, thread=None):
        d = C.create_ask_job(engine, '问题', thread=thread)
        with patch.object(C, 'call_' + engine, return_value={'text': '回答', 'session_id': 's', 'usage': usage}):
            C.run_job(d)
        return C.read_job_status(d).get('cost')

    def test_a_question_in_a_topic_counts_only_its_own_part(self):
        topic = C.ensure_topic('话题')
        total = lambda n: {'input_tokens': 1000 * n, 'cached_input_tokens': 100 * n, 'output_tokens': 10 * n}
        one = {'in': 1000, 'cached': 100, 'out': 10, 'calls': 1}
        self.assertEqual(self.ask('codex', total(1), topic), one)
        self.assertEqual(self.ask('codex', total(2), topic), one)   # 会话累计到 2000，这一问是 1000
        self.assertIsNone(self.ask('codex', {}, topic))
        jp = C.thread_paths(topic)[0]
        self.assertNotIn('used', C.require_topic(jp)['sessions']['codex'])
        self.assertIsNone(self.ask('codex', total(4), topic))       # 旧版留下的会话：之前用了多少不知道，不写
        self.assertEqual(self.ask('codex', total(5), topic), one)
        self.assertIsNone(self.ask('codex', total(1), topic))       # 累计值变小了：算不出来，不写负数
        self.assertEqual(self.ask('codex', total(1)), one)          # 单独问的
        self.assertEqual(self.ask('claude', CLAUDE, topic), {'in': 800, 'cached': 700, 'out': 40, 'calls': 1})
        self.assertEqual(self.ask('claude', CLAUDE, topic)['in'], 800)


class UnfinishedStatsTests(ControlCase):
    """B2 的 P1-4、P1-5：出错的说明不是回答，错在谁身上由后端直接给出。"""
    def stats(self, d):
        row, _ = C.stats_record(d, C.load_cfg())
        return row.get('al'), row.get('er')

    def fails(self, d, *seats):
        def script(seat, number):
            if (seat, number) in seats:
                raise C.CouncilError('额度用完了')
            return '发言'
        with self.assertRaises(C.CouncilError):
            self.play(d, script)

    def test_one_seat_fails_the_opening(self):
        d = self.debate()
        self.fails(d, ('b', 0))
        self.assertEqual(self.stats(d), ([[2, None]], [['b', 0]]))

    def test_one_seat_fails_a_later_round(self):
        d = self.debate(c='codex')
        self.fails(d, ('a', 1))
        self.assertEqual(self.stats(d), ([[2, 2, 2], [None, 2, 2]], [['a', 1]]))

    def test_every_seat_fails_the_opening(self):
        d = self.debate(c='codex')
        self.fails(d, ('a', 0), ('b', 0), ('c', 0))
        self.assertEqual(self.stats(d), ([[None] * 3], [['a', 0], ['b', 0], ['c', 0]]))

    def test_the_process_ends_while_one_seat_is_writing(self):
        d = self.debate()
        self.killed(d, 'b', 1)
        self.assertIsNone(self.stats(d)[1])   # 还在写，不是出错
        with patch.object(C, 'pid_alive', return_value=False):   # 执行进程没了，记录写着进行中
            self.assertEqual(C.job_summary(d, C.load_cfg())['stale_reason'], 'exited')
            al, er = self.stats(d)
        self.assertEqual(([len(row) for row in al], al[1][0] > 0, al[1][1], er), ([2, 2], True, None, [['b', 1]]))

    def test_the_process_ends_before_anyone_in_the_round_is_done(self):
        d = self.debate()
        def script(seat, number):
            if number == 1:
                raise Killed()
            return '发言'
        with self.assertRaises(Killed):
            self.play(d, script)
        with patch.object(C, 'pid_alive', return_value=False):
            self.assertEqual(self.stats(d), ([[2, 2], [None, None]], [['a', 1], ['b', 1]]))

    def test_the_summary_is_cut_off(self):
        d = self.debate(rounds=1)
        self.killed(d, 'mod', 0)
        with patch.object(C, 'pid_alive', return_value=False):
            al, er = self.stats(d)
        self.assertEqual((len(al), er), (2, [['mod', None]]))
        self.assertNotIn(None, al[0] + al[1])

    def test_a_stop_is_not_an_error(self):
        d = self.debate()
        self.killed(d, 'b', 1)
        self.stop(d)
        al, er = self.stats(d)
        self.assertEqual((al[1][1], er), (None, None))

    def test_a_resumed_seat_is_not_counted_as_answered(self):
        d = self.debate()
        self.fails(d, ('a', 1))
        during = []
        def script(seat, number):
            if (seat, number) == ('a', 1):
                during.append(self.stats(d))   # 甲正在重答：记录里还是上一次的出错说明
            return '补上的发言' if number == 1 else '发言'
        self.play(d, script, resume=True)
        self.assertEqual(during, [([[2, 2], [None, 2]], None)])
        self.assertEqual(self.stats(d), ([[2, 2], [5, 2], [2, 2]], None))

    def test_a_finished_answer_may_start_with_a_warning_sign(self):
        d = self.debate(rounds=1)
        self.play(d, lambda seat, number: '⚠ 注意样本')
        self.assertEqual(self.stats(d), ([[6, 6], [6, 6]], None))


if __name__ == '__main__':
    unittest.main()
