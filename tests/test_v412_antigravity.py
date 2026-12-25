"""v4.12 修虫 P1-1：Antigravity 的话题不能永久卡住，也不能把两次提问的回答弄混。
分类：①没送到（拒绝连接、令牌无效）→ 清票据重来；②本轮已被打断、承载它的进程已不在、卡住太久 → 放弃旧票据，另开新对话；
③没有任何凭据的同一个问题 → 仍然不自动重发。"""
import time
import unittest
from unittest.mock import patch

import council as C
from test_v4105_backend import HUB, StartupEnv

real_wait = C.ag_wait
REFUSED = 'rpc error: code = Unavailable desc = connection refused'


class Silent(StartupEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.multiple(C, PANEL_ON=False, handoff_to=None, launch_antigravity=None))
        self.opened()
        self.created = []
        self.sent = []
        self.cli.side_effect = self.reply
        self.rows = {}                                  # 对话编号 → 记录行
        self.age = 4                                    # 记录文件多久没变了（秒）
        C.ag_rows.side_effect = self.read_rows
        self.jp, self.md, _ = C.thread_paths(C.ensure_topic('topic'))

    def read_rows(self, conv, cache):
        cache['sig'] = (1, 2, int((time.time() - self.age) * 1e9))
        return self.rows.get(conv)

    def reply(self, args, *a, **kw):
        if args[0] == 'new-conversation':
            self.created.append(args[-1])
            return 0, {'response': {'newConversation': {'conversationId': f'conv{len(self.created)}'}}}, HUB
        if args[0] == 'send-message':
            self.sent.append(args[1])
            return 0, {'response': {'sendMessage': True}}, HUB
        return 0, {}, HUB

    def ask(self, q):
        try:
            return 'OK ' + C.run_job(C.create_ask_job('antigravity', q, thread='topic'))
        except C.CouncilError as e:
            return 'ERR ' + str(e)

    def pending(self):
        return (C.require_topic(self.jp)['sessions'].get('antigravity') or {}).get('pending')

    def stuck(self, question='A', **ticket):
        """先发一个问题，等待中途出错，留下一张还没结论的票据，返回它。"""
        with patch.object(C, 'ag_wait', side_effect=C.CouncilError('timeout')):
            self.assertTrue(self.ask(question).startswith('ERR'))
        t = self.pending()
        self.assertTrue(t)
        if ticket:
            info = C.require_topic(self.jp)
            info['sessions']['antigravity']['pending'].update(ticket)
            C.save_topic(self.jp, info)
        return self.pending()

    def marker_rows(self, t, *more):
        return [dict(type='USER_INPUT', step_index=0, content=C.AG_READONLY + '\n[council-turn ' + t['turn'] + ']'),
                dict(type='PLANNER_RESPONSE', step_index=1, status='DONE', content='', tool_calls=[{'name': 'view_file'}]),
                *more]

    # ---- 触发 1：用户在对话里自己发了话 ----
    def test_user_typed_in_the_conversation_does_not_block_the_topic(self):
        t = self.stuck()
        conv = C.require_topic(self.jp)['sessions']['antigravity']['id']
        self.rows[conv] = self.marker_rows(t, dict(type='USER_INPUT', step_index=2, content='继续'),
                                           dict(type='PLANNER_RESPONSE', step_index=3, status='DONE', content='这是别的回答'))
        for q in ('A', 'B'):
            self.assertTrue(self.ask(q).startswith('OK'), q)
        self.assertTrue(len(self.created) >= 2)   # 没有往被用户占用的旧对话里再发

    def test_wait_stops_at_once_when_the_turn_was_interrupted(self):
        clock = [0.0]
        rows = [dict(type='USER_INPUT', step_index=0, content='[m]'),
                dict(type='PLANNER_RESPONSE', step_index=1, status='DONE', content='', tool_calls=[{'name': 'x'}]),
                dict(type='USER_INPUT', step_index=2, content='继续')]
        count = [0]

        def fake_rows(conv, cache):
            count[0] += 1
            cache['sig'] = count[0]   # 对话还在往下写
            return list(rows)

        with patch.object(C, 'ag_rows', fake_rows), patch.object(C.time, 'monotonic', lambda: clock[0]), \
                patch.object(C.time, 'sleep', lambda s: clock.__setitem__(0, clock[0] + s)), patch.object(C, 'ag_alive', return_value=True):
            with self.assertRaises(C.AgStopped):
                real_wait('conv', -1, HUB, 1800, 900, '[m]')
        self.assertLess(clock[0], 5)   # 以前要干等到 1800 秒超时

    # ---- 触发 2：答到一半 Antigravity 被关掉或电脑重启 ----
    def test_restarted_host_releases_the_unfinished_turn(self):
        t = self.stuck()
        conv = C.require_topic(self.jp)['sessions']['antigravity']['id']
        self.rows[conv] = self.marker_rows(t)
        self.hub.return_value = dict(HUB, pid=999)
        with patch.object(C, 'ag_process', return_value=False):
            self.assertTrue(self.ask('A').startswith('OK'))
        self.assertNotIn(conv, self.sent)                       # 没有往旧对话里发
        self.assertIn(conv, C.require_topic(self.jp)['sessions']['antigravity'].get('previous', []))

    def test_live_host_with_recent_activity_still_blocks(self):
        t = self.stuck()
        conv = C.require_topic(self.jp)['sessions']['antigravity']['id']
        self.rows[conv] = self.marker_rows(t)
        with patch.object(C, 'ag_process', return_value=True):
            for q in ('A', 'B'):
                self.assertIn('没有重复投递', self.ask(q))
        self.assertEqual(self.pending()['turn'], t['turn'])

    def test_a_turn_silent_for_an_hour_is_given_up_in_a_new_conversation(self):
        t = self.stuck()
        conv = C.require_topic(self.jp)['sessions']['antigravity']['id']
        self.rows[conv] = self.marker_rows(t)
        self.age = C.AG_QUIET_AFTER - 60
        with patch.object(C, 'ag_process', return_value=True):
            self.assertIn('没有重复投递', self.ask('A'))
        self.age = C.AG_QUIET_AFTER + 60
        with patch.object(C, 'ag_process', return_value=True):
            self.assertTrue(self.ask('A').startswith('OK'))
        self.assertNotIn(conv, self.sent)
        self.assertEqual(len(self.created), 2)

    # ---- 触发 3、4：根本没送到 ----
    def test_connection_refused_never_leaves_a_ticket(self):
        self.cli.side_effect = lambda args, *a, **k: (1, {'error': REFUSED}, HUB) if args[0] == 'new-conversation' else self.reply(args)
        self.assertTrue(self.ask('A').startswith('ERR'))
        self.assertFalse(self.pending())
        self.cli.side_effect = self.reply
        self.assertTrue(self.ask('A').startswith('OK'))

    def test_rejected_token_never_leaves_a_ticket(self):
        for text in ('Unauthenticated: invalid CSRF token', 'rpc error: code = Unavailable desc = connectex: No connection could be made '
                     'because the target machine actively refused it'):
            with self.subTest(text=text):
                self.cli.side_effect = lambda args, *a, **k: (1, {'error': text}, HUB) if args[0] == 'new-conversation' else self.reply(args)
                self.assertTrue(self.ask('A').startswith('ERR'))
                self.assertFalse(self.pending())

    def test_refusal_while_sending_into_an_existing_conversation_is_safe_to_retry(self):
        self.assertTrue(self.ask('first').startswith('OK'))
        self.cli.side_effect = lambda args, *a, **k: (1, {'error': 'Unauthenticated'}, HUB) if args[0] == 'send-message' else self.reply(args)
        self.assertTrue(self.ask('second').startswith('ERR'))
        self.assertFalse(self.pending())
        self.cli.side_effect = self.reply
        self.assertTrue(self.ask('second').startswith('OK'))

    def test_a_lost_receipt_is_not_mistaken_for_a_refusal(self):
        def lose(args, *a, **k):
            if args[0] == 'new-conversation':
                raise C.CouncilError('lost receipt')
            return self.reply(args)
        self.cli.side_effect = lose
        self.assertTrue(self.ask('A').startswith('ERR'))
        self.assertTrue(self.pending())   # 不确定有没有送到：票据还在

    # ---- 触发 5：辩论里那一席 ----
    def test_debate_seat_resumes_after_a_refused_connection(self):
        self.cli.side_effect = lambda args, *a, **k: (1, {'error': REFUSED}, HUB)
        d = C.create_debate_job('question', a='antigravity', b='mock', moderator='none', rounds=0, verify=False)
        with self.assertRaises(C.CouncilError):
            C.run_job(d)
        self.cli.side_effect = self.reply
        C.run_job(d)   # 以前这里永远是“原请求尚未确认受理”

    # ---- 不确定的，仍不自动重发 ----
    def test_unconfirmed_delivery_is_released_only_for_a_different_question_after_a_long_wait(self):
        self.stuck(sent_at=time.time() - C.AG_ORPHAN_AFTER - 60)   # 对话里始终没有本轮的标记
        self.assertIn('没有重复投递', self.ask('A'))                   # 同一个问题：不管过了多久都不自动重发
        self.assertTrue(self.pending())
        self.assertTrue(self.ask('B').startswith('OK'))             # 换了问题：放行，另开新对话
        self.assertEqual(len(self.created), 2)

    def test_unconfirmed_delivery_is_kept_for_a_different_question_while_recent(self):
        self.stuck(sent_at=time.time() - 30)
        self.assertIn('没有重复投递', self.ask('B'))
        self.assertTrue(self.pending())


class ReviewTests(Silent):
    """Antigravity 复查合并后的代码时找到的两处：放弃旧票据之后，附件和前几轮的内容不能丢。"""

    def gone(self, turn):
        """那一轮已经开始，但承载它的 Antigravity 已经关了。"""
        self.rows['conv1'] = [dict(type='USER_INPUT', step_index=0, content=f'[council-turn {turn}]')]
        self.enterContext(patch.object(C, 'ag_process', lambda pid: False))

    def test_asking_again_after_giving_up_still_sends_the_attachments(self):
        note = self.root / '附件.txt'
        note.write_text('附件里的内容', encoding='utf-8')
        d = C.create_ask_job('antigravity', 'A', files=[str(note)])
        with patch.object(C, 'ag_wait', side_effect=C.CouncilError('timeout')), self.assertRaises(C.CouncilError):
            C.run_job(d)
        self.gone(C.rjson(C.record_file(d, 'ag-target-0.json'))['pending']['turn'])
        self.assertIn('附件里的内容', self.created[0])
        with patch.object(C, 'spawn_runner'), patch.object(C, 'write_index'):
            again = C._panel_action('/api/ask', dict(ref=C.os.path.basename(d), prompt='A', again=True, target='antigravity'), lambda k: k == 'again')
        with patch.object(C, 'ag_wait', return_value=('答', {}, [])):
            C.run_job(C.record_file(C.REC_DIR, again['id']))
        self.assertEqual(len(self.created), 2)
        self.assertIn('附件里的内容', self.created[1])

    def test_a_resumed_debate_does_not_go_back_to_the_conversation_it_gave_up(self):
        d = C.create_debate_job('辩题', a='antigravity', b='mock', moderator='none', rounds=1, verify=False)
        with open(C.record_file(d, 'transcript.md'), 'w', encoding='utf-8') as f:
            f.write('header\n')
        C.save_json(C.record_file(d, 'round-0.json'), {   # 第一轮用的模型和续跑时选的一样：这时才会想接回原来的对话
            '甲': {'text': '甲第一轮说的话', 'session_id': 'conv1', 'model': 'gemini-4-hydrogen', 'effort': 'high'}, '乙': {'text': '乙第一轮', 'session_id': 'm'}})
        C.save_json(C.record_file(d, 'round-1.json'), {'乙': {'text': '乙第二轮', 'session_id': 'm'}})
        ticket = dict(turn='t1', before=-1, host_pid=7, sent_at=time.time(), request_key='k')
        C.save_json(C.record_file(d, 'ag-a-1.json'), dict(id='conv1', pending=ticket))
        self.gone('t1')
        C.set_status(d, state='running', pid=124, runner_claimed=True, partial_round=1, partial_offset=7,
                     progress_detail={'stage': 'round', 'round': 1, 'done': 0, 'total': 2})
        asked = []
        def ask(who, prompt, *a, **kw):
            asked.append((who.engine, who.session_id, prompt))
            return {'text': who.engine + ' 第二轮'}
        with patch.object(C, 'pid_alive', side_effect=lambda pid: pid != 124), patch.object(C.Participant, 'ask', ask):
            C.run_job(d)
        (session, prompt), = [(s, p) for e, s, p in asked if e == 'antigravity']
        self.assertIsNone(session)
        self.assertIn('甲第一轮说的话', prompt)

if __name__ == '__main__':
    unittest.main()
