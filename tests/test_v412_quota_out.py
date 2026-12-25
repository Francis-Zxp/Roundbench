"""Antigravity 的额度在回答途中用完：它停在半路，日志里什么也不写。
以前会干等 15 分钟才说「没有任何进展」，之后一小时里还不能重问。返回的格式照 2026-12-25 用完那一刻读到的。"""
import datetime as dt
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import council as C

HUB = {'pid': 7, 'httpPort': 1, 'csrfToken': 'x'}
CONV = '11111111-1111-4111-8111-111111111111'
MARK = '[council-turn abc]'


def iso(seconds):
    return dt.datetime.fromtimestamp(time.time() + seconds, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def summary(gemini=(0, .7474965), third=(1, .5), reset=600):
    def bucket(name, left, seconds):
        return {'bucketId': name, 'remainingFraction': left, 'resetTime': iso(seconds)}
    return {'response': {'groups': [
        {'displayName': 'Gemini Models', 'buckets': [bucket('gemini-weekly', gemini[1], 200000), bucket('gemini-5h', gemini[0], reset)]},
        {'displayName': 'Claude and GPT models', 'buckets': [bucket('3p-weekly', third[1], 500000), bucket('3p-5h', third[0], reset)]}]}}


class QuotaOutTests(unittest.TestCase):
    def rpc(self, reply):
        self.calls = []
        def ask(method, body=None, hub=None, timeout=20, **kw):
            self.calls.append(method)
            if isinstance(reply, Exception):
                raise reply
            return reply() if callable(reply) else reply
        self.enterContext(patch.object(C, 'ag_rpc', ask))

    def test_it_names_the_limit_and_when_it_comes_back(self):
        self.rpc(summary())
        at = dt.datetime.fromtimestamp(time.time() + 600)
        text = C.ag_quota_out(HUB, 'gemini-4-hydrogen-high')
        self.assertIn('Antigravity', text)
        self.assertIn('5 小时额度用完了', text)
        self.assertIn(f'{at:%H:%M} 恢复', text)
        self.assertEqual(C.ag_quota_out(HUB, 'claude-opus-5-5-high'), '')     # 两组额度分开算

    def test_the_longer_wait_wins_and_other_groups_do_not_count(self):
        self.rpc(summary(gemini=(0, 0), third=(0, .5)))
        self.assertIn('周额度用完了', C.ag_quota_out(HUB, 'gemini-hydrogen'))
        self.assertIn('Claude 和 GPT 模型的 5 小时额度用完了', C.ag_quota_out(HUB, 'claude-opus-5-5-high'))

    def test_anything_unclear_is_not_called_used_up(self):
        gone = summary(reset=-30)                                                # 恢复时间已经过了：读数是旧的
        missing = {'response': {'groups': [{'buckets': [{'bucketId': 'gemini-5h', 'resetTime': iso(600)}, None, {}]}, None]}}
        for reply in (summary(gemini=(.002, .7)), gone, missing, {}, {'response': None}, C.CouncilError('offline')):
            with self.subTest(reply=str(reply)[:60]):
                self.rpc(reply)
                self.assertEqual(C.ag_quota_out(HUB, 'gemini-hydrogen'), '')


class WaitingTests(unittest.TestCase):
    rpc = QuotaOutTests.rpc

    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(C, 'AG_DIR', str(self.base)))
        self.enterContext(patch.object(C, 'ag_alive', lambda hub: True))
        self.clock, self.events, self.step, self.said = 1000.0, [], -1, []
        self.enterContext(patch.object(C.time, 'monotonic', lambda: self.clock))
        self.enterContext(patch.object(C.time, 'sleep', self.sleep))
        self.write(dict(type='USER_INPUT', content=MARK), dict(type='PLANNER_RESPONSE', content='', tool_calls=[dict(name='read_file', args={})]),
                   dict(type='GENERIC', content='文件内容'))

    def sleep(self, seconds):
        self.clock += seconds
        while self.events and self.events[0][0] <= self.clock - 1000:
            self.events.pop(0)[1]()

    def write(self, *rows):
        f = self.base / 'brain' / CONV / '.system_generated' / 'logs' / 'transcript_full.jsonl'
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, 'a', encoding='utf-8') as out:
            for row in rows:
                self.step += 1
                out.write(json.dumps(dict(step_index=self.step, status='DONE', source='MODEL', **row), ensure_ascii=False) + '\n')

    def wait(self, model='gemini-hydrogen'):
        return C.ag_wait(CONV, -1, HUB, 7200, 900, MARK, None, None, model, self.said.append)

    def test_a_turn_that_ran_out_stops_within_minutes_and_says_so_meanwhile(self):
        self.rpc(summary())
        with self.assertRaisesRegex(C.AgStopped, '5 小时额度用完了'):      # AgStopped：旧票据随之放开，恢复后马上能重问
            self.wait()
        self.assertLessEqual(self.clock - 1000, 310)
        self.assertIn('恢复', self.said[0])
        self.assertLess(len(self.calls), 8)

    def test_a_last_answer_that_was_still_being_written_is_kept(self):
        self.rpc(summary())
        self.events.append((200, lambda: self.write(dict(type='PLANNER_RESPONSE', content='最后这段写完了'))))
        self.assertEqual(self.wait()[0], '最后这段写完了')

    def test_a_long_think_with_quota_left_is_not_disturbed(self):
        self.rpc(summary(gemini=(.4, .7)))
        self.events.append((800, lambda: self.write(dict(type='PLANNER_RESPONSE', content='想了很久的回答'))))
        self.assertEqual(self.wait()[0], '想了很久的回答')
        self.assertEqual(self.said, [])

    def test_quick_answers_never_ask_about_quota(self):
        self.rpc(summary())
        self.events.append((30, lambda: self.write(dict(type='PLANNER_RESPONSE', content='答'))))
        self.wait()
        self.assertEqual(self.calls, [])


class BeforeSendingTests(unittest.TestCase):
    rpc = QuotaOutTests.rpc

    def send(self, cached, reply):
        sent = []
        self.rpc(reply)
        with patch.object(C, '_aux_object', lambda path: {'antigravity': cached}), patch.object(C, 'ag_project_id', lambda *a: None), patch.object(C, 'ag_exe', lambda *a: 'fake'), \
                patch.object(C, 'ag_wait', return_value=('答', {}, [])), \
                patch.object(C, 'ag_cli', lambda args, *a, **kw: (sent.append(args[0]), {'response': {'newConversation': {'conversationId': CONV}}}, HUB)[-3:]):
            try:
                return C.call_antigravity('问题', 'gemini-hydrogen', ready_hub=dict(HUB))['text'], sent
            except C.CouncilError as exc:
                return str(exc), sent

    def test_nothing_is_sent_when_the_quota_is_already_gone(self):
        text, sent = self.send({'five_hour': .002, 'weekly': .74}, summary())
        self.assertIn('5 小时额度用完了', text)
        self.assertEqual(sent, [])

    def test_an_old_low_reading_alone_never_blocks(self):
        for reply in (summary(gemini=(.9, .7)), C.CouncilError('offline')):
            self.assertEqual(self.send({'five_hour': 0, 'weekly': .74}, reply), ('答', ['new-conversation']))

    def test_with_plenty_left_there_is_no_extra_request(self):
        self.assertEqual(self.send({'five_hour': .5, 'weekly': .74}, summary()), ('答', ['new-conversation']))
        self.assertEqual(self.calls, [])


class PanelReadingTests(unittest.TestCase):
    def test_a_used_up_model_reads_zero_instead_of_the_previous_number(self):
        old = {'model_left': .3, 'model_label': 'Gemini Hydrogen (Medium)', 'model_reset': iso(600),
               'requested_model': C._ag_want(), 'samples': {'model': {'at': C.now()}}}
        with C.edit_panel_state() as ps:
            ps['antigravity'] = old
        def rpc(method, body=None, hub=None, timeout=20, **kw):
            if method == 'RetrieveUserQuotaSummary':
                return summary()
            return {'clientModelConfigs': [{'label': 'Gemini Hydrogen (Medium)', 'quotaInfo': {'resetTime': iso(600)}}]}
        with patch.object(C, 'ag_hub', lambda *a, **kw: dict(HUB)), patch.object(C, 'ag_rpc', rpc), \
                patch.object(C, '_model_choice', lambda *a, **kw: dict(model='gemini-hydrogen', effort='medium')):
            info = C._ag_panel_fetch()
        self.assertEqual(info['model_left'], 0)
        self.assertFalse(info['samples']['model']['stale'])


if __name__ == '__main__':
    unittest.main()
