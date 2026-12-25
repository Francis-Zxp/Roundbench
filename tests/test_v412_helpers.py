"""Antigravity 派出子助手后先说一句“正在等子助手”就停下，子助手回信后才写正式回答。
这句过场话不能当成回答收走；子助手一直不回信也不能永远等；子助手做了什么要一起检查。
记录文件的写法照真实对话（2026-12-25 的几次提问），时钟是假的。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import council as C

MAIN = '11111111-1111-4111-8111-111111111111'
ONE = '22222222-2222-4222-8222-222222222222'
TWO = '33333333-3333-4333-8333-333333333333'
MARK = '[council-turn abc]'
LONG = '结论：两处都要改。' * 40


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(C, 'AG_DIR', str(self.base)))
        self.enterContext(patch.object(C, 'ag_alive', lambda hub: True))
        self.clock, self.events, self.steps = 1000.0, [], {}
        self.enterContext(patch.object(C.time, 'monotonic', lambda: self.clock))
        self.enterContext(patch.object(C.time, 'sleep', self.sleep))

    def sleep(self, seconds):
        self.clock += seconds
        while self.events and self.events[0][0] <= self.clock - 1000:
            self.events.pop(0)[1]()

    def write(self, conv, *rows):
        f = self.base / 'brain' / conv / '.system_generated' / 'logs' / 'transcript_full.jsonl'
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, 'a', encoding='utf-8') as out:
            for row in rows:
                self.steps[conv] = self.steps.get(conv, -1) + 1
                out.write(json.dumps(dict(step_index=self.steps[conv], status='DONE', source='MODEL', **row), ensure_ascii=False) + '\n')

    @staticmethod
    def say(text, tokens=10):
        return dict(type='PLANNER_RESPONSE', content=text, output_tokens=tokens)

    @staticmethod
    def use(*tools, tokens=10):
        return dict(type='PLANNER_RESPONSE', content='', output_tokens=tokens, tool_calls=[dict(name=n, args=a) for n, a in tools])

    @staticmethod
    def made(helper):
        return dict(type='GENERIC', content='Created At: 2026-12-25T16:53:40+09:00\nCompleted At: 2026-12-25T16:53:40+09:00\nCreated the following subagent:\n'
                    + json.dumps(dict(conversationId=helper, logAbsoluteUri=f'file:///C:/x/{helper}/transcript.jsonl'), indent=1)
                    + '\nThe subagent will send you a message when it has completed its task or requires guidance.')

    @staticmethod
    def mail(helper, text='查到了'):
        return dict(type='SYSTEM_MESSAGE', content='The following is a <SYSTEM_MESSAGE> not actually sent by the user.\n<SYSTEM_MESSAGE>\n[Message] '
                    f'timestamp=2026-12-25T07:54:52Z sender={helper} priority=MESSAGE_PRIORITY_HIGH content={text}\n</SYSTEM_MESSAGE>')

    def start(self, *helpers, said='Waiting for the locator subagent.'):
        self.write(MAIN, dict(type='USER_INPUT', content=f'只读\n{MARK}\n问题'),
                   self.use(*[('invoke_subagent', dict(Role='x'))] * len(helpers)), *map(self.made, helpers), self.say(said))
        for h in helpers:
            self.write(h, self.use(('read_file', {})))

    def wait(self, **kw):
        args = dict(timeout=1800, idle_limit=900, marker=MARK)
        args.update(kw)
        return C.ag_wait(MAIN, -1, {}, args['timeout'], args['idle_limit'], args['marker'])

    def test_the_line_before_the_helper_reports_back_is_not_the_answer(self):
        self.start(ONE)
        self.events = [(60, lambda: self.write(MAIN, self.mail(ONE))),
                       (75, lambda: self.write(MAIN, self.use(('read_file', {})))),      # 回信后隔了 15 秒才接着动
                       (90, lambda: self.write(MAIN, self.say(LONG)))]
        text, _, notes = self.wait()
        self.assertEqual(text, LONG)
        self.assertEqual(notes, [])

    def test_two_helpers_both_have_to_report_back(self):
        self.start(ONE, TWO)
        self.events = [(30, lambda: self.write(MAIN, self.mail(TWO), self.say('还差一个。'))),
                       (80, lambda: self.write(MAIN, self.mail(ONE))),
                       (95, lambda: self.write(MAIN, self.say(LONG)))]
        self.assertEqual(self.wait()[0], LONG)

    def test_a_short_line_after_the_report_does_not_replace_the_long_answer(self):
        self.start(ONE, said=LONG)
        self.events = [(20, lambda: self.write(MAIN, self.mail(ONE))), (30, lambda: self.write(MAIN, self.say('子助手确认无误。')))]
        self.assertEqual(self.wait()[0], LONG + '\n\n子助手确认无误。')

    def test_a_helper_that_works_for_long_counts_as_progress(self):
        self.start(ONE)
        self.events = [(60 * n, lambda: self.write(ONE, self.use(('read_file', {})))) for n in range(1, 21)]
        self.events += [(1210, lambda: self.write(MAIN, self.mail(ONE))), (1220, lambda: self.write(MAIN, self.say(LONG)))]
        self.assertEqual(self.wait(idle_limit=300)[0], LONG)

    def test_a_helper_that_never_reports_back_does_not_block_forever(self):
        self.start(ONE)
        text, _, notes = self.wait()
        self.assertEqual(text, 'Waiting for the locator subagent.')
        self.assertIn('可能不是它的最终回答', notes[-1])
        self.assertLess(self.clock - 1000, C.AG_HELPER_QUIET + 10)

    def test_a_report_without_any_following_words_returns_what_was_said(self):
        self.start(ONE, said=LONG)
        self.events = [(20, lambda: self.write(MAIN, self.mail(ONE)))]
        text, _, notes = self.wait()
        self.assertEqual(text, LONG)
        self.assertIn('可能不是它的最终回答', notes[-1])

    def test_without_helpers_the_answer_comes_back_as_quickly_as_before(self):
        self.write(MAIN, dict(type='USER_INPUT', content=f'只读\n{MARK}\n问题'), self.say('好'))
        self.assertEqual(self.wait()[0], '好')
        self.assertLessEqual(self.clock - 1000, C.AG_SETTLE + 1)

    def test_what_the_helper_ran_is_reported_and_its_usage_counts(self):
        self.start(ONE)
        self.write(ONE, self.use(('run_command', dict(CommandLine='Get-ChildItem')), ('send_message', dict(Recipient=MAIN, Message='查到了')), tokens=500))
        self.write(MAIN, self.use(('update_focus', dict(focus='x')), ('schedule', {}), ('manage_task', {})), self.mail(ONE), self.say(LONG))
        _, usage, notes = self.wait()
        self.assertEqual(len(notes), 1)
        self.assertIn('run_command', notes[0])
        for own in ('update_focus', 'schedule', 'manage_task', 'invoke_subagent', 'send_message'):
            self.assertNotIn(own, notes[0])
        self.assertGreaterEqual(usage['output_tokens'], 500)

    def test_a_message_to_someone_elses_conversation_is_still_reported(self):
        self.write(MAIN, dict(type='USER_INPUT', content=f'只读\n{MARK}\n问题'),
                   self.use(('send_message', dict(Recipient=TWO, Message='请改文件'))), self.say(LONG))
        self.assertIn('send_message', self.wait()[2][0])

    def pending(self, age):
        cache = {}
        rows = C.ag_rows(MAIN, cache)
        now = max(cache['sig'][2], *(s[1] for s in C._ag_log_sigs([ONE]))) / 1e9
        with patch.object(C.time, 'time', lambda: now + age):
            return C.check_ag_pending(MAIN, dict(before=-1, turn='abc', request_key='k', host_pid=1), rows, cache, 'zh', dict(pid=2), '', 'k')

    def test_asking_again_while_the_helper_works_does_not_take_the_line_as_the_answer(self):
        self.start(ONE)
        with self.assertRaisesRegex(C.CouncilError, '还在进行'):
            self.pending(age=30)                      # 哪怕 Antigravity 换过进程，也不能拿“正在等”当答案
        got = self.pending(age=C.AG_HELPER_QUIET + 1)
        self.assertIn('可能不是它的最终回答', got['warnings'][-1])
        self.write(MAIN, self.mail(ONE), self.say(LONG))
        self.assertEqual(self.pending(age=30)['text'], LONG)

    def test_a_turn_that_only_said_it_is_waiting_is_given_up_when_antigravity_is_gone(self):
        self.start(ONE)
        ticket = dict(before=-1, turn='abc', host_pid=1, sent_at=C.time.time())
        with patch.object(C, 'ag_process', lambda pid: True):
            self.assertIsNone(C.ag_ticket_abandoned(ticket, MAIN, True))
        with patch.object(C, 'ag_process', lambda pid: False):
            self.assertEqual(C.ag_ticket_abandoned(ticket, MAIN, True), MAIN)
            self.write(MAIN, self.mail(ONE), self.say(LONG))
            self.assertIsNone(C.ag_ticket_abandoned(ticket, MAIN, True))      # 已经有正式回答：照常取回


if __name__ == '__main__':
    unittest.main()
