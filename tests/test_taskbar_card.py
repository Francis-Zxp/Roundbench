import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class TaskbarCardTests(unittest.TestCase):
    def setUp(self):
        self.bar = widget.Bar.__new__(widget.Bar)
        self.bar.reset_motion()
        self.bar.size, self.bar.toast, self.bar.results = 100, None, []
        self.bar.done_until = 0
        self.job = dict(id='current', title='First topic', kind='ask', engines=['claude'], state='running')
        self.bar.info = dict(running=[self.job], S={'claude': 'run'}, agents=('claude', 'codex'),
                             wins={e: [dict(short=e, name=e+' window', used=30, reset=1300)] for e in ('claude', 'codex')},
                             recent=[dict(id=str(i), title=str(i), state='done') for i in range(4)])
        self.slot = dict(edge='right', work=(0, 0, 1280, 860), y=.5, scale=1)
        self.bar.measure = lambda word, size, *args: len(word)*size*.6

    def test_capsule_and_peek_follow_same_activity_and_phase_in_three_languages(self):
        b = self.bar
        act = dict(e='claude', k='read', t=1000, l='references.md')
        b.live_activity.update({'current': {'act': {'a': act}}}, [self.job], 1000)
        for lang, reading, answering in zip(widget.LANGS, ('读文件', 'Read', '읽기'), ('作答中', 'Answering', '답변 중')):
            with self.subTest(lang=lang), patch.object(widget, 'LANG', lang):
                b.activities = b.live_activity.current(1060)
                self.assertEqual(b.strip_label('claude')[0], reading)
                runs = b.peek_runs('claude', b.info['S'])
                self.assertEqual([r[1] for r in runs], ['Claude', reading, 'references.md'])
                active_width = b.strip_size(1, True)[0]
                b.activities = b.live_activity.current(1060.01)
                self.assertEqual(b.strip_label('claude')[0], widget.tr('strip.run'))
                self.assertEqual([r[1] for r in b.peek_runs('claude', b.info['S'])], ['Claude', answering])
                self.assertEqual(b.strip_label('codex')[0], '30%')
                pw, _, metrics, _, widths = b.strip_size(1, True)
                self.assertEqual(pw, active_width)
                for state in (*widget.WORKING, 'wait'):
                    b.info['S']['claude'] = state
                    self.assertGreaterEqual(widths[0], b.measure(b.strip_label('claude')[0], metrics['font'], 'num'))
                b.info['S']['claude'] = 'run'
                self.assertEqual(b.strip_size(1, True, compact=True)[-1], [0, 0])

    def test_docked_capsule_keeps_only_icons_and_the_phase_moves_to_the_hover_row(self):
        b = self.bar
        b.info = dict(b.info, S={'claude': 'mod'})
        for name in ('shadow', 'fill_round', 'stroke_round', 'draw_slot', 'text'):
            setattr(b, name, Mock())
        del b.measure
        for lang in widget.LANGS:
            for scale in (1, 1.5, 2):
                with self.subTest(lang=lang, scale=scale), patch.object(widget, 'LANG', lang):
                    layout = b.layout(dict(self.slot, scale=scale), 1000, b.info['S'], with_card=False)
                    b.text.reset_mock()
                    b.fill_round.reset_mock()
                    b.draw_strip(layout, b.info['S'], widget.THEMES['light'], 1000, 0, 0)
                    self.assertEqual(b.text.call_count, 0)                      # 贴边存在感低一点：不写百分比和状态词
                    self.assertTrue(layout['m']['compact'])
                    cx, _, d = layout['cells'][0]
                    self.assertEqual(cx - layout['pill'][0], round(5 * scale))   # 只剩图标那一列，左右各留 5
                    self.assertEqual(layout['pill'][0] + layout['pill'][2] - (cx + d), round(5 * scale))
                    self.assertEqual(layout['radius'], min(round(widget.DOCK_RADIUS * scale), layout['pill'][2] / 2))
                    self.assertEqual(b.fill_round.call_args_list[0].args[5], widget.THEMES['light']['dock'])   # 没有毛玻璃时用实一点的底
                    self.assertEqual(b.peek_runs('claude', b.info['S'])[1][1], widget.state_word('mod'))   # 指到这位时旁边那一行照样写出来

    def test_capsule_phases_fit_the_longest_activity_word_in_each_language(self):
        b = self.bar
        for lang in widget.LANGS:
            with self.subTest(lang=lang), patch.object(widget, 'LANG', lang):
                activities = []
                for kind in widget.ACTIVITY_WORDS:
                    b.activities = {'claude': kind}
                    activities.append(b.strip_label('claude')[0])
                    self.assertEqual(b.peek_runs('claude', b.info['S'])[1][1], widget.tr('live.' + kind))
                b.activities = {}
                phases = []
                for phase in (*widget.WORKING, 'wait'):
                    b.info['S']['claude'] = phase
                    phases.append(b.strip_label('claude')[0])
                self.assertLessEqual(max(map(len, phases)), max(map(len, activities)))
                if lang == 'zh':
                    self.assertLessEqual(max(map(len, phases + activities)), 3)

    def test_queue_card_gives_the_count_once_and_names_only_the_waiting_member(self):
        b = self.bar
        self.job.update(state='queued', asker='codex', queue={'ahead': 2})
        for lang in widget.LANGS:
            with self.subTest(lang=lang), patch.object(widget, 'LANG', lang):
                say = {}
                states = widget.active_states([self.job], b.agents, say)
                b.info.update(S=states, say=say)
                words = self.draw_card(b.layout(self.slot, 1000, states))
                self.assertEqual(words.count(widget.queue_word(self.job)), 1)
                self.assertEqual(words.count(widget.tr('say.queued')), 1)
                self.assertIn(widget.state_word('idle'), words)
                self.assertEqual(b.peek_runs('codex', states)[-1][1], widget.queue_word(self.job))

    def test_state_drawings_have_five_distinct_shapes_and_separate_quota_text_ink(self):
        th, b = widget.THEMES['light'], self.bar
        self.assertEqual([b.text_tone(th, lev) for lev in ('ok', 'warn')], [0xff1b763d, 0xff875900])
        self.assertEqual([th[lev] for lev in ('ok', 'warn')], [0xff1f9d4c, 0xffc08000])
        b.gfx, b.pen, b.brush = None, None, None
        b.dot, b.pen_style = Mock(), Mock()
        signatures = []
        for kind in ('wait', 'error', 'interrupted', 'unknown', 'done'):
            with patch.object(widget, 'gdip') as g:
                b.status_mark(kind, 12, 15, 9, th)
                signatures.append(tuple((c[0], tuple(round(v.value, 2) for v in c.args[2:]))
                                        for c in g.mock_calls if c[0].startswith(('GdipDraw', 'GdipFill'))))
        self.assertEqual(len(set(signatures)), 5)
        self.assertEqual([name for name, _ in signatures[0]], ['GdipDrawLine', 'GdipDrawLine'])

    def draw_card(self, L, feedback=None):
        b = self.bar
        for attr in ('pen', 'brush', 'gfx'):
            setattr(b, attr, None)
        for method in ('fill_round', 'stroke_round', 'chevron', 'tab', 'member_icon', 'status_mark', 'dot'):
            setattr(b, method, Mock())
        b.text, b.card_feedback = Mock(), Mock(return_value=feedback)
        L['hits'] = []
        with patch.object(widget, 'gdip', Mock()):
            x, y, w, _ = L['card']
            b.card_content(L, b.info['S'], widget.THEMES['light'], 1000, 0, 0, w, L['card_sc'], 1, (x, y))
        return [c.args[0] for c in b.text.call_args_list]

    def test_history_starts_with_space_below_members_and_collapses_without_history(self):
        b = self.bar
        b.live_activity.rows = {'current': [(999, 'read', 'claude', None, 'a.md'), (1000, 'answer', 'claude', 'codex', '')]}
        L = b.layout(self.slot, 1000, b.info['S'])
        self.draw_card(L)
        _, (_, y, _, height) = L['member_rows'][-1]
        read_y = next(c.args[2] for c in b.text.call_args_list if 'a.md' in str(c.args[0]))
        self.assertGreaterEqual(read_y - y - height - 4*L['card_sc'], 8*L['card_sc'])
        section = L['card_sec']
        self.assertEqual(b.card_height(section) - b.card_height(dict(section, timeline=[], history_slots=0)), 26)

    def test_title_action_first_then_latest_activity_and_member_only_quota(self):
        b = self.bar
        b.live_activity.rows = {'current': [(999, 'read', 'claude', None, 'a.md'),
                                            (1000, 'answer', 'claude', 'codex', '')]}
        L = b.layout(self.slot, 1000, b.info['S'])
        words = self.draw_card(L)
        self.assertEqual(words[0], 'First topic')
        self.assertLess(words.index(widget.tr('live.answer')), words.index(widget.tr('live.read') + ' · a.md'))
        self.assertEqual(L['hits'][0][1], ('open', '#job=current'))
        self.assertEqual(len(L['card_sec']['recent']), 2)
        self.assertFalse(any('window' in w for w in words))
        hits = list(L['hits'])
        b.zone = 'card:' + str(next(i for i, (_, a) in enumerate(hits) if a == ('member', 'claude')))
        words = self.draw_card(L)
        self.assertIn('claude window  30%', words)
        self.assertIn(widget.reset_text(1300, 1000), words)
        self.assertFalse(any('codex window' in w for w in words))
        self.assertEqual(L['hits'], hits)
        b.card, b.card_on, b.L = 1., True, L
        b.info = dict(b.info, running=[dict(self.job, id='other', title='Other topic')], recent=[])
        pin = b.layout(self.slot, 1001, b.info['S'])
        self.assertEqual(pin['card'], L['card'])
        self.assertEqual(pin['card_sec']['current'], self.job)

    def test_incoming_envelope_preserves_card_and_screen_hits_until_move_or_collapse(self):
        b = self.bar
        for slot in (dict(self.slot, y=.25), dict(left=400, right=1000, top=860, h=48, work=(0, 0, 1280, 860), scale=1)):
            with self.subTest(slot=slot):
                b.card, b.card_on, b.zone, b.unread, b.L = 1., True, None, (), None
                before = b.layout(slot, 1000, b.info['S'])
                self.draw_card(before)
                b.L, b.zone = before, 'card:0'
                b.unread = ({'id': 'new', 'to_user': True},)
                after = b.layout(slot, 1001, b.info['S'])
                self.draw_card(after)
                self.assertNotEqual(before['pill'], after['pill'])
                self.assertEqual(before['card'], after['card'])
                self.assertEqual(before['hits'], after['hits'])
                b.L = after
                moved = b.layout(dict(slot, work=(-1280, 0, 0, 860), left=-880, right=-280), 1001, b.info['S'])
                self.assertLess(moved['card'][0], 0)
                b.card_on = False
                self.assertNotEqual(b.layout(slot, 1002, b.info['S'])['card'], before['card'])

    def test_pinned_card_refreshes_same_job_phase_and_completion_with_stable_hits(self):
        b = self.bar
        self.job.update(kind='debate', progress_detail={'stage': 'round', 'round': 1, 'done': 0, 'total': 2})
        b.live_activity.rows = {'current': [(990, 'read', 'claude', None, 'a.md'), (995, 'write', 'claude', None, 'b.md')]}
        before = b.layout(self.slot, 1000, b.info['S'])
        self.draw_card(before)
        hits = before['hits']
        b.card, b.card_on, b.zone, b.L = 1., True, 'card:0', before
        changed = dict(self.job, progress_detail={'stage': 'summary'}, updated='2026-01-01 00:00:00')
        b.info = dict(b.info, running=[dict(self.job, id='other', title='Other'), changed])
        during = b.layout(self.slot, 1001, b.info['S'])
        self.assertIn(widget.tr('line.mod'), self.draw_card(during))
        self.assertEqual(during['hits'], hits)
        b.L = during
        b.info = dict(b.info, running=[], outcomes={'current': dict(changed, state='done')})
        b.live_activity.rows = {}
        after = b.layout(self.slot, 1002, b.info['S'])
        self.assertIn(widget.result_word('done'), self.draw_card(after))
        self.assertEqual(after['card'], before['card'])
        self.assertEqual(after['hits'], hits)

    def test_pinned_choice_rows_refresh_by_id_and_show_save_failure(self):
        b = self.bar
        b.choice_jobs = (self.job, dict(self.job, id='other', title='Other'))
        before = b.layout(self.slot, 1000, b.info['S'])
        self.draw_card(before)
        b.L, b.card, b.card_on, b.zone = before, 1., True, 'card:0'
        b.info = dict(b.info, running=[], outcomes={'current': dict(self.job, title='Updated title', state='done')})
        after = b.layout(self.slot, 1001, b.info['S'])
        words = self.draw_card(after, widget.tr('save.autohide'))
        self.assertEqual(words, ['✓ ' + widget.result_word('done'), 'Updated title', 'Other', widget.tr('save.autohide')])
        self.assertEqual(before['hits'], after['hits'])
        feedback = b.text.call_args_list[-1].args
        self.assertLessEqual(feedback[2] + feedback[4], after['card'][3])

    def test_real_task_card_head_matches_queued_or_disconnected_status(self):
        b, th = self.bar, widget.THEMES['light']
        self.job['state'] = 'queued'
        for failed, tone in ((False, 'amber'), (True, 'bad')):
            b.info = dict(b.info, data_error=failed)
            layout = b.layout(self.slot, 1000, b.info['S'])
            self.assertEqual(layout['card_sec']['current']['id'], 'current')
            words = self.draw_card(layout, widget.tr('save.autohide'))
            self.assertIn(b.card_status([self.job], 1000, th)[0], words)
            if failed:
                self.assertEqual(b.dot.call_args_list[0].args[-1], th['text_bad' if tone == 'bad' else tone])
            else:
                self.assertEqual(b.status_mark.call_args_list[0].args[0], 'wait')
            self.assertIn(widget.tr('save.autohide'), words)

    def test_gemini_prefers_a_fresh_window_and_marks_old_only_sample_in_capsule_and_hover(self):
        b = self.bar
        stamp = '2026-01-01 10:05:21'
        ag = dict(running=True, model_left=.79, five_hour=0, weekly=.5, samples={
            'model': {'at': stamp, 'stale': True, 'error': 'rpc_failed'}})
        for lang in widget.LANGS:
            with self.subTest(lang=lang), patch.object(widget, 'LANG', lang):
                ag['five_hour'], ag['weekly'] = 0, .5
                d = {'antigravity': ag}
                self.assertEqual(widget.quota_left(d, 1000)['antigravity'], 0)
                b.info = dict(b.info, agents=('antigravity',), S={}, wins=widget.quota_windows(d, 1000))
                row, = b.ring_windows('antigravity')
                self.assertEqual((row['name'], row['used']), (widget.tr('win.5h'), 100))
                ag['five_hour'] = ag['weekly'] = None
                b.info = dict(b.info, wins=widget.quota_windows(d, 1000))
                row, = b.ring_windows('antigravity')
                self.assertIsNone(row['used'])
                self.assertEqual(b.strip_label('antigravity'), (widget.tr('win.old'), None))
                peek = ' '.join(r[1] for r in b.peek_runs('antigravity', {}))
                for expected in (widget.tr('win.old'), '21%', stamp, widget.tr('win.read_failed')):
                    self.assertIn(expected, peek)
                layout = b.layout(self.slot, 1000, {})
                self.draw_card(layout)
                idx = next(i for i, (_, a) in enumerate(layout['hits']) if a == ('member', 'antigravity'))
                b.zone = 'card:' + str(idx)
                detail = ' '.join(self.draw_card(layout))
                for expected in (widget.tr('win.old'), '21%', stamp, widget.tr('win.read_failed')):
                    self.assertIn(expected, detail)

    def test_published_quota_drives_ring_percent_hover_and_card_at_display_time(self):
        b = self.bar
        at = 1_780_000_000
        data = dict(codex_weekly_used=37, codex_checked_ts=at, claude_live={
            'fetched_ts': at, 'five_hour': {'used': 64, 'resets_at': at + 1800}},
            claude_quota={'used_5h': 12, 'sampled_ts': at-120})
        data['quota_view'] = widget.council.quota_view(data, at)
        # 更改旧字段；四处的读数应继续来自已发布的那份窗口。
        data['codex_quota'] = {'used': 99}
        data['claude_live'] = {'error': 'not_logged_in'}
        info = b.read_data(data, at)
        def render(wall):
            b.info = b.quota_frame(info, wall)
            return b.info
        render(at)
        self.assertEqual(b.strip_label('codex')[0], '63%')
        self.assertIn('剩余 63%', b.peek_runs('codex', {})[-1][1])
        b.gfx = b.pen = None
        with patch.object(widget, 'gdip') as native, patch.object(b, 'pen_style'):
            b.draw_ring('codex', 20, 20, 22, widget.THEMES['light'], 1)
            self.assertAlmostEqual(native.GdipDrawArc.call_args.args[-1].value, 360*.63, places=4)
        self.assertEqual(b.strip_label('claude')[0], '36%')
        cached = render(at + 899)
        self.assertIs(cached, render(at + 899.9))
        for tick in (900, 960, 1799):
            render(at + tick)
            self.assertEqual(b.strip_label('claude')[0], '≈36%')
            row, = b.engine_rows('claude')
            self.assertTrue(row['historical'])
            text = widget.quota_history(row)
            self.assertIn('剩余 36%', text)
            self.assertIn(row['at'], text)
            self.assertIn(text, b.peek_runs('claude', {})[-1][1])
            L = b.layout(self.slot, at + tick, {})
            self.draw_card(L)
            b.zone = 'card:' + str(next(i for i, (_, action) in enumerate(L['hits']) if action == ('member', 'claude')))
            words = self.draw_card(L)
            self.assertIn(row['at'], words)
            self.assertTrue(any('剩余 36%' in word for word in words))
        render(at + 1800)
        self.assertEqual(b.strip_label('claude'), ('--', None))
        self.assertEqual(b.engine_rows('claude'), [{'note': widget.tr('peek.no_quota')}])
        render(at + 10)
        self.assertEqual(b.strip_label('claude')[0], '36%')
        for empty in ({}, None, {'codex': [{'k': 'weekly', 'used': True}, {'k': 'unknown'}]}):
            b.info = b.read_data(dict(data, quota_view=empty), at)
            self.assertEqual(b.strip_label('codex'), ('--', None))

    def test_published_model_and_mixed_history_follow_the_panel_primary_window(self):
        b = self.bar
        sample = dict(k='five_hour', used=90, at=1000, reset=2500, stale_at=1200, gone_at=2500)
        model = dict(sample, k='model', used=37, name='Fable', stale_at=1800)
        b.info = b.read_data({'quota_view': {'antigravity': [sample, model]}}, 1500)
        self.assertEqual(b.strip_label('antigravity')[0], '63%')
        hover = ' / '.join(text for _, text, _ in b.peek_runs('antigravity', {}))
        self.assertIn('旧读数', hover)
        self.assertIn('Fable 剩余 63%', hover)

    def test_short_screen_discards_older_lines_and_retains_title_and_latest_action(self):
        b = self.bar
        b.live_activity.rows = {'current': [(990+n, 'read', 'claude', None, f'{n}.md') for n in range(5)]}
        L = b.layout(dict(self.slot, work=(0, 0, 1000, 230)), 1000, b.info['S'])
        self.assertFalse(L['card_sec']['quota_detail'])
        self.assertEqual(len(L['card_sec']['timeline']), 1)
        words = self.draw_card(L)
        self.assertEqual(words[0], 'First topic')
        self.assertIn(widget.tr('live.read') + ' · 4.md', words)

    def test_choice_card_keeps_every_title_reachable_on_short_screen(self):
        b = self.bar
        b.choice_jobs = tuple(dict(self.job, id=str(i), title=f'Title {i}') for i in range(20))
        slot = dict(self.slot, work=(0, 0, 1000, 300))
        seen = []
        b.choice_page = 0
        while True:
            L = b.layout(slot, 1000, b.info['S'])
            self.draw_card(L)
            seen.extend(a[1] for _, a in L['hits'] if a[0] == 'open')
            if b.choice_page + 1 == L['card_sec']['pages']:
                break
            b.choice_page += 1
            self.assertIn(('choice_page', b.choice_page), [a for _, a in L['hits']])
        self.assertEqual(seen, ['#job=' + j['id'] for j in b.choice_jobs])
