"""v4.13 · 中途补充。复用控制操作的模拟发言、断点和隔离面板服务。"""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import council as C
import test_panel_ask
import test_v412_control as control


class NoteTests(control.ControlCase):
    def test_each_seat_gets_the_note_only_in_the_next_round(self):
        d = self.debate(c='codex')
        text = '只看南窗。\n## 第 8 轮 · 这是原文 {规则}'
        def script(seat, n):
            if (seat, n) == ('a', 0):
                C.note_job(d, text)
                self.assertIsNone(C.read_job_status(d)['notes'][0]['round'])
                self.assertIn('只看南窗', C.record_view_js(d))
        self.play(d, script)
        suffix = '【用户中途补充】\n' + text + '\n请在这一轮里照此调整；和原问题冲突时，以这条补充为准。'
        self.assertCountEqual([(s, n) for s, n, p in self.calls if s != 'mod' and text in p],
                              [('a', 1), ('b', 1), ('c', 1)])
        for s, n, p in self.calls:
            if s != 'mod' and n == 1:
                self.assertTrue(p.endswith(suffix))
        record = self.text(d)
        self.assertLess(record.index('只看南窗'), record.index('## 第 1 轮'))
        self.assertNotIn('\n## 第 8 轮', record)
        self.assertEqual(C.read_job_status(d)['notes'][0]['round'], 1)
        moderator = next(p for seat, _, p in self.calls if seat == 'mod')
        self.assertIn('（甲、乙、丙）或（甲、乙）', moderator)
        self.assertIn('（仅甲）', moderator)
        self.assertEqual(C.stats_transcript(record, '先做大样本吗', 3)['al'][0][2], len('c0 的发言\n【分歧状态】仍有分歧：样本'))

    def test_last_round_notes_reach_moderator_in_order(self):
        d = self.debate(rounds=1)
        def script(seat, n):
            if seat == 'a':
                C.note_job(d, '先看成本' if not n else '再看工期')
                if n:
                    C.note_job(d, '明年开工')
        self.play(d, script)
        for text in (self.text(d), next(p for s, _, p in self.calls if s == 'mod')):
            items = ['b0 的发言', '先看成本', 'a1 的发言', 'b1 的发言', '再看工期', '明年开工']
            self.assertEqual([text.count(k) for k in items], [1] * len(items))
            self.assertEqual(sorted(items, key=text.index), items)
        self.assertEqual([x['round'] for x in C.read_job_status(d)['notes']], [1, 'summary', 'summary'])
        self.assertFalse(any('再看工期' in p for s, _, p in self.calls if s != 'mod'))

    def test_pending_note_overrides_early_agreement(self):
        d = self.debate(rounds=3)
        def script(seat, n):
            if (seat, n) == ('a', 1):
                C.note_job(d, '算上维护费')
            return '【分歧状态】已无实质分歧'
        self.play(d, script)
        self.assertEqual(max(n for _, n, _ in self.calls), 2)
        self.assertEqual(sum(n == 2 and '算上维护费' in p for _, n, p in self.calls), 2)
        self.assertIn('二、双方共识', next(p for s, _, p in self.calls if s == 'mod'))
        self.assertEqual(self.text(d).count('都表示已无实质分歧'), 1)

    def test_resume_reuses_only_the_failed_seats_note_and_preserves_pending(self):
        d = self.debate()
        def script(seat, n):
            if (seat, n) == ('a', 0):
                C.note_job(d, '改用小样本')
            if (seat, n) == ('b', 1):
                C.note_job(d, '加上访谈')
                raise C.CouncilError('中断')
        with self.assertRaises(C.CouncilError):
            self.play(d, script)
        self.calls.clear()
        self.play(d, resume=True)
        self.assertCountEqual([(s, n, p.count('改用小样本'), p.count('加上访谈')) for s, n, p in self.calls],
                              [('b', 1, 1, 0), ('a', 2, 0, 1), ('b', 2, 0, 1), ('mod', 0, 1, 1)])
        for t in ('改用小样本', '加上访谈'):
            self.assertEqual(self.text(d).count(t), 1)

    def test_resume_after_agreement_and_stop_before_any_seat_finished(self):
        d = self.debate(rounds=3)
        def script(seat, n):
            if (seat, n) == ('a', 1):
                C.note_job(d, '再核对一次')
            if n == 2:
                if seat == 'a':
                    C.note_job(d, '重算预算')
                raise control.Killed()
            return '【分歧状态】无实质分歧'
        with self.assertRaises(control.Killed):
            self.play(d, script)
        self.stop(d)
        self.calls.clear()
        self.play(d, resume=True)
        self.assertCountEqual([(s, n, p.count('再核对一次'), p.count('重算预算')) for s, n, p in self.calls],
                              [('a', 2, 1, 0), ('b', 2, 1, 0), ('a', 3, 0, 1), ('b', 3, 0, 1), ('mod', 0, 1, 1)])
        for t in ('再核对一次', '重算预算'):
            self.assertEqual(self.text(d).count(t), 1)

    def test_no_moderator_cannot_leave_an_accepted_note_stranded(self):
        d = self.debate(moderator='none', rounds=1)
        def script(seat, n):
            if seat != 'a':
                return
            if not n:
                C.note_job(d, '最后再算一次')
                with self.assertRaisesRegex(C.CouncilError, '主持人'):
                    C.wrapup_job(d)
            else:
                with self.assertRaisesRegex(C.CouncilError, '主持人'):
                    C.note_job(d, '来不及了')
        self.play(d, script)
        self.assertEqual(sum('最后再算一次' in p for _, _, p in self.calls), 2)

    def test_resume_summary_after_wrapup(self):
        d = self.debate()
        def script(seat, n):
            if (seat, n) == ('a', 0):
                C.wrapup_job(d)
                C.note_job(d, '保留假设')
            if seat == 'mod':
                raise control.Killed()
        with self.assertRaises(control.Killed):
            self.play(d, script)
        self.stop(d)
        self.calls.clear()
        self.play(d, resume=True)
        self.assertEqual([(s, p.count('保留假设')) for s, _, p in self.calls], [('mod', 1)])
        self.assertEqual(self.text(d).count('保留假设'), 1)

    def test_reject_ask_queue_old_runner_summary_and_finished(self):
        with self.assertRaisesRegex(C.CouncilError, '只有辩论'):
            C.note_job(C.create_ask_job('mock', '问题'), '补充')
        old = self.debate()
        C.set_status(old, publish=False, state='running', pid=os.getpid(), runner_claimed=True, phase_at=1,
                     progress_detail={'stage': 'round', 'round': 0})
        with self.assertRaisesRegex(C.CouncilError, '旧版本'):
            C.note_job(old, '补充')
        d = self.debate(rounds=0)
        with self.assertRaises(C.CouncilError):
            C.note_job(d, '补充')
        def script(seat, n):
            if seat == 'mod':
                with self.assertRaisesRegex(C.CouncilError, '总结'):
                    C.note_job(d, '太晚')
        self.play(d, script)
        with self.assertRaisesRegex(C.CouncilError, '不在进行中'):
            C.note_job(d, '太晚')

    def test_limits_and_cli(self):
        d = self.debate(rounds=1)
        def script(seat, n):
            if (seat, n) != ('a', 0):
                return
            for bad in (None, '  ', '字' * 2001):
                with self.assertRaisesRegex(C.CouncilError, '2000'):
                    C.note_job(d, bad)
            with patch('builtins.print'):
                self.assertEqual(C.main(['note', Path(d).name, '看预算']), 0)
                self.assertEqual(C.main(['note', 'latest', '最近一场']), 0)   # 和 wrapup、stop 一样认 latest
            C.note_job(d, '字' * 2000)
            for i in range(7):
                C.note_job(d, str(i))
            with self.assertRaisesRegex(C.CouncilError, '10'):
                C.note_job(d, '第十一句')
        self.play(d, script)
        notes = C.read_job_status(d)['notes']
        self.assertEqual((len(notes), notes[0]['text']), (10, '看预算'))


class NoteApiTests(test_panel_ask.CouncilEnv, unittest.TestCase):
    setUp = test_panel_ask.PanelApiTests.setUp
    quit = test_panel_ask.PanelApiTests.quit
    post = test_panel_ask.PanelApiTests.post

    def test_only_authenticated_local_full_id(self):
        d = C.create_debate_job('题目', a='codex', b='claude', moderator='claude', rounds=2)
        C.set_status(d, state='running', pid=os.getpid(), runner_claimed=True, phase_at=1, notes=[],
                     progress_detail={'stage': 'round', 'round': 1})
        body = {'id': Path(d).name, 'text': '带句话'}
        self.assertEqual(self.post('/api/note', body)[0], 200)
        for headers in ({'X-Forwarded-For': '192.0.2.1'}, {'X-Council': ''}):
            self.assertEqual(self.post('/api/note', body, headers)[0], 403)
        for rid in ('latest', Path(d).name[:-1], '../x', None):
            self.assertEqual(self.post('/api/note', dict(body, id=rid))[0], 400)
        self.assertEqual(len(C.read_job_status(d)['notes']), 1)
