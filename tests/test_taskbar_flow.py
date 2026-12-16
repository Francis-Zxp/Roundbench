import math
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class TaskbarFlowTests(unittest.TestCase):
    def event(self, n, k='ask', sender='codex', target='claude', stamp=1000):
        return {'id': f'job:{n}', 'k': k, 'from': sender, 'to': target, 't': stamp}

    def test_activity_label_languages_and_expiration(self):
        live = widget.LiveActivity()
        info = widget.demo_snapshot(1000, 1004)
        live.update(info['live'], info['running'], 1004)
        bar = widget.Bar.__new__(widget.Bar)
        bar.info, bar.activities = info, live.current(1004)
        for lang, word, detail in (('zh', '查资料', '查资料'), ('en', 'Searching', 'Search'), ('ko', '검색 중', '검색')):
            with patch.object(widget, 'LANG', lang):
                self.assertEqual(bar.strip_label('claude'), (word, 'ink'))
                self.assertEqual(bar.peek_runs('claude', info['S'])[1][1], detail)
        self.assertEqual(live.current(1065), {})
        bar.activities = live.current(1065)
        with patch.object(widget, 'LANG', 'zh'):
            self.assertEqual(bar.strip_label('claude')[0], '作答中')

    def test_timeline_deduplicates_and_keeps_latest_five(self):
        live = widget.LiveActivity()
        for age in (3, 4, 5, 6, 8, 10, 13, 16):
            info = widget.demo_snapshot(1000, 1000+age)
            for job in info['live'].values():
                for act in job['act'].values():
                    act['l'] += str(age)
            live.update(info['live'], info['running'], 1000+age)
            if age == 5:
                self.assertEqual([r[1] for r in live.rows['demo-0-0']], ['ask', 'search'])
        rows = live.rows['demo-0-0']
        self.assertEqual([r[1] for r in rows], ['search', 'read', 'write', 'answer', 'fetched'])
        self.assertEqual(rows[-1][2:4], ('codex', None))

    def test_think_remains_current_without_creating_history(self):
        live = widget.LiveActivity()
        job = {'a': dict(e='claude', k='think', since=100, t=100)}
        running = [dict(id='one', state='running')]
        for second, kind in [(100, 'think'), (101, 'read'), (105, 'think'), (106, 'think')]:
            job['a'].update(k=kind, t=second)
            live.update({'one': {'act': job}}, running, second)
            self.assertEqual(live.current(second), {'claude': kind})
        self.assertEqual([row[1] for row in live.rows['one']], ['read'])

    def test_two_seats_and_system_verification(self):
        live = widget.LiveActivity()
        data = {'job': {'act': {'a': dict(e='claude', k='read', t=1000),
                                'b': dict(e='claude', k='edit', t=1001),
                                'x': dict(e='system', k='tool', t=1002)}}}
        task = dict(id='job', state='running')
        live.update(data, [task], 1002)
        self.assertEqual(live.current(1002), {'claude': 'edit'})
        live.update(data, [dict(task, progress='核验文献 3/12')], 1003)
        self.assertEqual(live.current(1003), {})
        live.update(data, [dict(task, progress_detail={'stage': 'verify', 'done': 0, 'total': 12})], 1004)
        self.assertEqual(live.current(1004), {})

    def test_one_per_pair_and_three_pairs_simultaneously(self):
        q = widget.FlightQueue()
        for n, target in enumerate(('claude', 'claude', 'antigravity', 'user', 'system')):
            q.push(self.event(n, target=target), 1000)
        q.tick(1000)
        self.assertEqual(len(q.active), 3)
        self.assertEqual(q.active[('codex', 'claude')]['queued'], 1)
        q.push(self.event(1), 1001)
        self.assertEqual(len(q.pending), 2)
        q.tick(1002.41)
        self.assertEqual(q.active[('codex', 'claude')]['event']['id'], 'job:1')
        self.assertFalse(q.pending)

    def test_assignments_depart_250ms_apart(self):
        q = widget.FlightQueue()
        for n, target in enumerate(('claude', 'antigravity', 'kimi')):
            q.push(self.event(n, 'assign', target=target), 1000)
        for t, count in ((1000, 1), (1000.24, 1), (1000.25, 2), (1000.49, 2), (1000.50, 3)):
            q.tick(t)
            self.assertEqual(len(q.active), count)
            self.assertTrue(all(f['queued'] == 0 for f in q.active.values()))

    def test_inflight_question_waits_for_landing_before_reply_and_receipt(self):
        q = widget.FlightQueue()
        q.push(self.event(1), 1000)
        q.tick(1000)
        q.push(self.event(2, 'answer', 'claude', 'codex'), 1000.1)
        q.push(dict(self.event(1, 'answer', 'gemini', 'codex'), id='other:1'), 1000.1)
        q.tick(1000.1)
        self.assertEqual({f['event']['id'] for f in q.active.values()}, {'job:1', 'other:1'})
        q.tick(1001.31)
        self.assertEqual(q.active['claude', 'codex']['event']['k'], 'answer')
        q.push(self.event(3, 'fetched', 'claude', 'codex'), 1001.35)
        q.tick(1001.35)
        self.assertEqual(q.active['claude', 'codex']['event']['k'], 'answer')
        q.tick(1002.62)
        self.assertEqual(q.active['claude', 'codex']['event']['k'], 'fetched')

    def test_reply_waits_only_for_the_corresponding_jobs_reverse_flight(self):
        for outbound, inbound in (('ask', 'error'), ('ask', 'fetched'), ('handoff', 'return'),
                                  ('assign', 'statement')):
            with self.subTest(outbound=outbound, inbound=inbound):
                q = widget.FlightQueue()
                q.push(self.event(1, outbound), 1000)
                q.tick(1000)
                q.push(self.event(2, inbound, 'claude', 'codex'), 1000.1)
                q.tick(1000.1)
                self.assertEqual({f['event']['id'] for f in q.active.values()}, {'job:1'})
                q.push(dict(self.event(2, inbound, 'claude', 'codex'), id='other:2'), 1000.1)
                q.tick(1000.1)
                self.assertEqual({f['event']['id'] for f in q.active.values()}, {'job:1', 'other:2'})
                q.tick(1001.41)
                self.assertEqual(q.active['claude', 'codex']['event']['id'], 'job:2')

    def test_moderators_summary_lands_before_its_receipt_even_with_different_recipient(self):
        q = widget.FlightQueue()
        q.push(self.event(1, 'summary', 'codex', 'user'), 1000)
        q.tick(1000)
        q.push(self.event(2, 'fetched', 'codex', 'claude'), 1000.1)
        q.tick(1000.1)
        self.assertEqual(set(q.active), {('codex', 'user')})
        q.tick(1001.31)
        self.assertEqual(set(q.active), {('codex', 'claude')})

    def test_inflight_duration_and_assignment_spacing_survive_wall_clock_rollback(self):
        q = widget.FlightQueue()
        q.push(self.event(1, 'assign'), 30, wall_now=1000)
        q.tick(30, wall_now=1000)
        q.push(self.event(2, 'assign', target='gemini', stamp=700), 30.1, wall_now=700)
        q.tick(30.24, wall_now=700)
        self.assertEqual(set(q.active), {('codex', 'claude')})
        q.tick(30.25, wall_now=700)
        self.assertEqual(len(q.active), 2)
        q.tick(31.31, wall_now=701)
        self.assertEqual(set(q.active), {('codex', 'gemini')})
        q.tick(31.56, wall_now=701)
        self.assertFalse(q.active)

    def test_receipt_skips_unstarted_roundtrip_only_for_its_job_and_direction(self):
        q = widget.FlightQueue()
        for event in (self.event(3, 'fetched', 'claude', 'codex'), self.event(2, 'answer', 'claude', 'codex'),
                      self.event(1), self.event(4, 'ask', 'codex', 'gemini'),
                      dict(self.event(1), id='other:1')):
            q.push(event, 1000)
        q.tick(1000)
        self.assertEqual({f['event']['id'] for f in q.active.values()}, {'job:3', 'job:4', 'other:1'})
        self.assertEqual(q.pending, [])

    def test_finished_snapshot_skips_pending_debate_or_interrupted_actions(self):
        q = widget.FlightQueue()
        q.push(self.event(1, 'assign'), 1000)
        q.tick(1000)
        q.push(self.event(2, 'challenge'), 1000)
        q.push(dict(self.event(1, 'verify'), id='stopped:1'), 1000)
        q.push(self.event(3, 'summary', 'codex', 'user'), 1000)
        q.drop_finished({'job': {'state': 'done'}, 'stopped': {'state': 'interrupted'}})
        q.tick(1000.50)
        self.assertFalse(q.pending)
        self.assertEqual({f['event']['id'] for f in q.active.values()}, {'job:1', 'job:3'})

    def test_visible_delivery_hidden_replay_and_future_clock_tolerance(self):
        q = widget.FlightQueue()
        for n, stamp, visible in ((1, 980, True), (2, 979.99, True), (3, 995.99, False),
                                  (4, 996, False), (5, 1005, True), (6, 1005.01, True)):
            q.push(self.event(n, 'fetched', stamp=stamp), 1000, visible)
        self.assertEqual([e['event']['id'] for e in q.pending], ['job:1', 'job:4', 'job:5'])
        q.tick(999.9, visible=False)  # 时钟回拨，也需在补播前重查未来时间。
        self.assertEqual([e['event']['id'] for e in q.pending], ['job:4'])

    def flight_layer(self):
        bar = Mock()
        bar.flights = widget.FlightQueue()
        bar.measure.return_value = 10
        layout = dict(sc=1, inward=(0, -1), across=True, work=(0, 0, 500, 300),
                      pill=(10, 230, 120, 28), agents=('codex', 'claude'),
                      cells=[(14, 233, 22), (74, 233, 22)], avatar_sizes={'codex': 12, 'claude': 16})
        return bar, layout

    def test_badge_counts_only_waiting_flights_and_clears_after_replay_expires(self):
        bar, layout = self.flight_layer()
        for i, t in enumerate((997, 997, 998)):
            bar.flights.push(self.event(i, stamp=t), t, visible=False)
        bar.flights.tick(1000)
        with patch.object(widget, '_FlightArt'), patch.object(widget, '_trail'):
            for now, label in ((1000.15, '+2'), (1001.1, '+1'), (1002.1, None)):
                bar.flights.tick(now)
                bar.text.reset_mock()
                widget.draw_flights(bar, layout, widget.THEMES['light'], now, 0, 0)
                self.assertEqual([c.args[0] for c in bar.text.call_args_list], [label] if label else [])

    def test_receipt_stamp_sits_above_avatar_and_rebounds_once_before_hold(self):
        bar, layout = self.flight_layer()
        bar.flights.push(self.event(1, 'fetched', 'claude', 'codex'), 1000)
        bar.flights.tick(1000)
        x, y, cell = layout['cells'][0]
        avatar = layout['avatar_sizes']['codex']
        center = x + cell/2 + .39*avatar, y + cell/2 - .39*avatar
        with patch.object(widget, '_FlightArt') as art:
            for age in (0, .14, .25, 1.10, 1.24):
                widget.draw_flights(bar, layout, widget.THEMES['dark'], 1000+age, 0, 0)
            poses = art.return_value.pose.call_args_list
        for pose in poses:
            self.assertEqual(pose.args[0], center)
            self.assertAlmostEqual(pose.args[1], math.radians(-12))
        diameters = [p.args[2] for p in poses]
        self.assertAlmostEqual(diameters[0], 9 * 1.25)
        self.assertLess(diameters[1], 9)
        self.assertEqual(diameters[2:], [9] * 3)
        self.assertAlmostEqual(poses[3].kwargs['alpha'], 1)
        self.assertLess(poses[4].kwargs['alpha'], 1)

    def test_queue_badge_is_visible_on_paper_quiet_envelope_and_receipt(self):
        for kind, animate in (('ask', True), ('answer', False), ('fetched', True)):
            with self.subTest(kind=kind, animate=animate):
                bar, layout = self.flight_layer()
                for i in range(2):
                    bar.flights.push(self.event(i, kind), 1000)
                bar.flights.tick(1000, animate=animate)
                layout['win'] = layout['pill']
                widget.expand_flight_window(layout, bar.flights.active)
                x, y, w, h = layout['win']
                with patch.object(widget, '_FlightArt'), patch.object(widget, '_trail'):
                    widget.draw_flights(bar, layout, widget.THEMES['light'], 1000.4, x, y)
                self.assertEqual([call.args[0] for call in bar.text.call_args_list], ['+1'])
                _, left, top, width, height, *_ = bar.text.call_args.args
                self.assertTrue(0 <= left <= left+width <= w and 0 <= top <= top+height <= h)

    def test_absent_endpoint_draws_name_and_receives_flight_or_stamp(self):
        for kind, inward in ((k, v) for k in ('answer', 'fetched') for v in ((0, -1), (0, 1), (-1, 0), (1, 0))):
            with self.subTest(kind=kind, inward=inward):
                bar, layout = self.flight_layer()
                layout['win'] = layout['pill']
                layout.update(inward=inward, across=inward[0] == 0)
                bar.member.side_effect = lambda e: {'name': e.upper()}
                bar.flights.push(self.event(1, kind, 'former-a', 'former-b'), 1000)
                bar.flights.tick(1000)
                widget.expand_flight_window(layout, bar.flights.active)
                x, y, w, h = layout['win']
                with patch.object(widget, '_FlightArt') as art, patch.object(widget, '_trail'):
                    widget.draw_flights(bar, layout, widget.THEMES['light'], 1000.4, x, y)
                self.assertEqual([call.args[0] for call in bar.text.call_args_list], ['FORMER-A', 'FORMER-B'])
                a, b = [call.args[1:3] for call in bar.member_icon.call_args_list]
                self.assertNotEqual(a, b)
                for call, icon in zip(bar.text.call_args_list, (a, b)):
                    _, left, top, width, height, *_ = call.args
                    self.assertTrue(0 <= left <= left + width <= w and 0 <= top <= top + height <= h)
                    if inward[0] > 0:
                        self.assertLess(left + width, icon[0])
                    else:
                        self.assertGreater(left, icon[0])
                if kind == 'fetched':
                    art.return_value.stamp.assert_called_once()
                else:
                    art.return_value.paper.assert_called_once()

    def test_envelope_folded_plane_and_letter_share_the_smaller_scale(self):
        bar, layout = self.flight_layer()
        bar.flights.push(self.event(1), 1000)
        bar.flights.tick(1000)
        with patch.object(widget, '_FlightArt') as art, patch.object(widget, '_trail'):
            for age, shape in ((.13, (0, 0)), (.60, (1, 0)), (1.061, (1, 1))):
                widget.draw_flights(bar, layout, widget.THEMES['light'], 1000+age, 0, 0)
                self.assertAlmostEqual(art.return_value.pose.call_args.args[2], .85, places=4)
                self.assertEqual(tuple(round(v) for v in art.return_value.paper.call_args.args[:2]), shape)
            self.assertTrue(1.2 <= bar.flights.active['codex', 'claude']['duration'] <= 1.4)
            bar.flights.tick(1001.1, animate=False)
            widget.draw_flights(bar, layout, widget.THEMES['light'], 1001.2, 0, 0)
            self.assertAlmostEqual(art.return_value.pose.call_args.kwargs['scale'], .85)

    def test_hidden_replays_only_last_four_seconds(self):
        q = widget.FlightQueue()
        q.push(self.event(1), 1000, False)
        q.push(self.event(2, stamp=1001), 1001, False)
        q.tick(1003, False)
        self.assertFalse(q.active)
        q.tick(1005, True)
        self.assertEqual([f['event']['id'] for f in q.active.values()], ['job:2'])

    def test_error_pulses_sender_and_receipt_stamps_receiver(self):
        q = widget.FlightQueue()
        q.push(self.event(1, 'error'), 1000)
        q.push(self.event(2, 'fetched', 'claude', 'codex'), 1000)
        q.tick(1000)
        self.assertEqual([f['mode'] for f in q.active.values()], ['error', 'fetched'])
        dx, scale = widget.flight_avatar(q.active, 'codex', 1000.96, 1.5)
        self.assertEqual(dx, 0.)
        self.assertLess(scale, 1.)
        self.assertEqual(widget.flight_avatar(q.active, 'claude', 1000.96, 1.5), (0., 1.))
        q.tick(1001.31)
        self.assertFalse(q.active)

    def test_reduced_motion_envelope_expires_in_1_2_seconds(self):
        q = widget.FlightQueue()
        q.push(self.event(1), 1000)
        q.tick(1000, animate=False)
        self.assertEqual(q.active[('codex', 'claude')]['mode'], 'quiet')
        q.tick(1001.19, animate=False)
        self.assertTrue(q.active)
        q.tick(1001.21, animate=False)
        self.assertFalse(q.active)

    def test_terminal_symbols_and_endpoints_in_motion_and_quiet_mode(self):
        for animate in (False, True):
            for kind in ('answer', 'fetched', 'error'):
                with self.subTest(animate=animate, kind=kind):
                    bar, layout = self.flight_layer()
                    bar.flights.push(self.event(1, kind), 1000)
                    bar.flights.tick(1000, animate=animate)
                    age = 1.245 if animate else 0
                    with patch.object(widget, '_FlightArt') as drawing, patch.object(widget, '_trail'):
                        widget.draw_flights(bar, layout, widget.THEMES['light'], 1000+age, 0, 0)
                    art = drawing.return_value
                    if kind == 'fetched':
                        art.stamp.assert_called_once()
                        art.paper.assert_not_called()
                    elif kind == 'error':
                        art.returned.assert_called_once()
                        art.stamp.assert_not_called()
                    else:
                        self.assertEqual(art.paper.call_args.args[1:3], (1, 'answer'))
                        art.stamp.assert_not_called()
                    pos = art.pose.call_args.args[0]
                    sender, receiver = layout['cells']
                    distance = lambda cell: math.dist(pos, (cell[0]+cell[2]/2, cell[1]+cell[2]/2))
                    self.assertEqual(distance(sender) < distance(receiver), kind == 'error')
                    if not animate:
                        self.assertEqual(art.pose.call_args.kwargs.get('alpha', 1), 1)

    def test_reply_page_draws_bent_return_arrow(self):
        art = Mock()
        widget._FlightArt.paper(art, 0, 1, 'answer')
        shaft, point = [c.args[0] for c in art.stroke.call_args_list[-2:]]
        self.assertEqual(shaft[0][0], shaft[1][0])
        self.assertEqual(shaft[1][1], shaft[2][1])
        self.assertLess(point[1][0], min(point[0][0], point[2][0]))

    def test_card_over_route_uses_stationary_endpoint(self):
        bar, layout = self.flight_layer()
        pair = ('codex', 'claude')
        cx, cy = widget._curve(widget._flight_route(layout, pair), .5)
        layout['card'] = (cx-10, cy-10, 20, 20)
        bar.flights.push(self.event(1, 'answer'), 1000)
        bar.flights.tick(1000)
        with patch.object(widget, '_FlightArt') as drawing, patch.object(widget, '_trail') as trail:
            widget.draw_flights(bar, layout, widget.THEMES['light'], 1000.5, 0, 0)
            trail.assert_not_called()
            drawing.return_value.paper.assert_called_once_with(0, 1, 'answer')

    def test_external_ports_separated_along_capsule_and_arc_height_capped(self):
        for sc in (1., 2.):
            for nx, ny in ((0,-1), (0,1), (1,0), (-1,0)):
                with self.subTest(scale=sc, inward=(nx,ny)):
                    layout = dict(sc=sc, across=not nx, inward=(nx,ny), work=(0,0,1600,900),
                                  pill=(900,400,(28 if nx else 280)*sc,(280 if nx else 28)*sc),
                                  agents=('a', 'b'), cells=[(900,400,20*sc),
                                       (900+(0 if nx else 240)*sc,400+(240 if nx else 0)*sc,20*sc)])
                    route = widget._flight_route(layout, ('system','user'))
                    (sx,sy,_), (ux,uy,_) = route[3:]
                    self.assertGreaterEqual(abs((sy-uy) if nx else (sx-ux)), 20*sc)
                    self.assertEqual(sx if nx else sy, ux if nx else uy)
                    route = widget._flight_route(layout, ('a','b'))
                    p, _, q = route[:3]
                    summit = widget._curve(route, .5)
                    rise = nx*(summit[0]-(p[0]+q[0])/2) + ny*(summit[1]-(p[1]+q[1])/2)
                    self.assertAlmostEqual(rise, 1.25*28*sc)

    def test_fullscreen_skips_layout_and_paces_at_250ms_while_working(self):
        bar = widget.Bar.__new__(widget.Bar)
        bar.reset_motion()
        bar.info = widget.demo_snapshot(1000, 1004)
        bar.wanted = Mock(return_value=(False, bar.info['S']))
        bar.slot, bar.hide_for_fullscreen, bar.visible, bar.mode = {'edge': 'right'}, True, False, 'always'
        bar.press, bar.toast, bar.results = None, None, []
        bar.layout, bar.pace = Mock(), Mock()
        bar.paint(1004)
        bar.layout.assert_not_called()
        bar.pace.assert_called_once_with(250)

    def test_static_frame_slows_while_pointer_entry_and_motion_keep_fast_timers(self):
        b = widget.Bar.__new__(widget.Bar)
        b.reset_motion()
        b.info = dict(S={'claude': 'idle'}, agents=('claude',), running=[], outcomes={}, live={})
        b.slot = dict(edge='right', scale=1., work=(0,0,1000,700))
        b.visible, b.mode, b.size, b.hwnd, b.interval = True, 'always', 100, None, 500
        b.results, b.press, b.toast, b.away = [], None, None, 900
        b.hide_for_fullscreen, b.refreshed_at, b.done_until = False, 0, 0
        b.alpha_tw.to(1, 990)
        b.settle()
        b.wanted = Mock(return_value=(True, b.info['S']))
        b.cursor, b.theme, b.ensure_surface, b.draw_layers = Mock(return_value=None), Mock(return_value='dark'), Mock(), Mock()
        b.pace = Mock()
        b.last_sig, b.t0 = None, 990
        with patch.object(widget, 'gdip'), patch.object(widget, 'u32'):
            b.paint(1000)
            b.pace.assert_called_with(500)
            b.wndproc(42, widget.WM_MOUSEMOVE, 0, 0)
            b.pace.assert_called_with(33)
            b.press = {'zone': 'strip'}
            b.paint(1000.05)
            b.pace.assert_called_with(16)

    def test_auto_delivery_wakes_after_idle_poll_but_respects_fullscreen_and_hidden_replay(self):
        for kind in ('handoff', 'return', 'fetched'):
            for age, fullscreen, tucked, wakes in ((4, False, False, True), (7, False, False, True),
                                                   (7, True, False, False), (7, False, True, False),
                                                   (20, False, False, True), (20.01, False, False, False)):
                with self.subTest(kind=kind, age=age, fullscreen=fullscreen, tucked=tucked):
                    b = widget.Bar.__new__(widget.Bar)
                    b.reset_motion()
                    event = dict(self.event(1, kind, stamp=1008-age), id='topic-a:1')
                    b.info = dict(S={}, running=[], live={'topic-a': {'flow': [event]}})
                    b.mode, b.visible, b.size, b.hide_for_fullscreen = 'auto', False, 100, fullscreen
                    b.slot, b.tucked, b.idle_since = {'edge': 'right'}, tucked, 40
                    b.press, b.toast, b.results = None, None, []
                    b.wanted = Mock(return_value=(False, {}))
                    b.track, b.pace, b.layout = Mock(), Mock(), Mock(return_value=None)
                    with patch.object(widget, 'animations_enabled', return_value=True):
                        b.paint(48, wall_now=1008)
                    self.assertEqual(bool(b.flights.active), wakes)
                    if wakes and kind == 'fetched':
                        self.assertEqual(next(iter(b.flights.active.values()))['mode'], 'fetched')
                    self.assertEqual(b.track.call_args.args[-1], wakes)
                    self.assertFalse(b.flights.pending)

    def test_fast_poll_ends_thirty_seconds_after_completion_even_if_unclaimed(self):
        info = {'running': [], 'recent': [{'finished': 1000, 'state': 'done'}]}
        for age, expected in ((0, 1), (29, 1), (30, 1), (30.01, 8), (600, 8)):
            with self.subTest(age=age), patch.object(widget.time, 'time', return_value=1000 + age):
                self.assertEqual(widget.poll_interval(info), expected)
        self.assertEqual(widget.poll_interval({'running': [{}]}), 1)
        self.assertEqual(widget.poll_interval({}), 8)

    def test_frame_keeps_its_roster_during_publication(self):
        b = widget.Bar.__new__(widget.Bar)
        b.info = {'agents': ('claude', 'codex')}

        def draw(_):
            thread = threading.Thread(target=lambda: setattr(b, 'info', {'agents': ('kimi',)}))
            thread.start()
            thread.join()
            self.assertEqual(b.agents, ('claude', 'codex'))

        b.paint_frame = draw
        b.paint(1000)
        self.assertEqual(b.agents, ('kimi',))

    def test_tucked_widget_queues_late_receipt_without_repainting(self):
        b = widget.Bar.__new__(widget.Bar)
        b.reset_motion()
        b.slot = dict(edge='right', scale=1, work=(0, 0, 1600, 900))
        b.mode, b.visible, b.hide_for_fullscreen = 'always', True, False
        b.autohide, b.tucked, b.size = True, True, 100
        b.alpha_tw.to(1, 990)
        b.hide_tw.to(1, 990)
        b.settle()
        b.press, b.toast, b.results = None, None, []
        b.cursor, b.theme = Mock(return_value=None), Mock(return_value='dark')
        b.layout, b.pace = Mock(), Mock()
        receipt = self.event(77, 'fetched', 'claude', 'codex', stamp=1000)
        b.info = dict(S=dict.fromkeys(widget.ENGINES, 'idle'), running=[], outcomes={'job': {'id': 'job', 'state': 'done', 'flow': [receipt]}})
        b.wanted = Mock(return_value=(True, b.info['S']))
        b.last_sig = ('tucked', b.slot, 100, widget.ENGINES, widget.LANG, 'dark', ((), False, None), b.palette)
        b.paint(1000)
        b.layout.assert_not_called()
        b.pace.assert_called_once_with(250)
        self.assertFalse(b.flights.active)
        self.assertEqual(b.flights.pending[0]['event']['id'], 'job:77')
        b.flights.tick(1002, True)
        self.assertEqual(b.flights.active[('claude', 'codex')]['mode'], 'fetched')

    def test_flight_layer_keeps_capsule_and_hit_positions(self):
        b = widget.Bar.__new__(widget.Bar)
        b.reset_motion()
        b.info, b.size, b.toast = widget.demo_snapshot(1000, 1004), 100, None
        for edge in ('left', 'top', 'right', 'bottom'):
            slot = dict(edge=edge, scale=1, work=(0, 0, 1600, 900))
            L = b.layout(slot, 1004, b.info['S'], with_card=False)
            original = L['pill'], tuple(L['cells'])
            b.flights.push(self.event(1), 1000)
            b.flights.tick(1000)
            widget.expand_flight_window(L, b.flights.active)
            self.assertEqual((L['pill'], tuple(L['cells'])), original)
            self.assertNotIn('card', L)
            b.L = L
            x, y, w, h = L['win']
            self.assertIsNone(b.hit((x + 1, y + 1)))

    def test_demo_includes_all_three_sessions_and_loops(self):
        snapshots = [widget.demo_snapshot(1000, 1000+t) for t in (16, 33, 40)]
        events = {f['k'] for info in snapshots for job in info['live'].values() for f in job['flow']}
        self.assertTrue({'ask', 'answer', 'fetched', 'assign', 'statement', 'challenge', 'agree', 'summary', 'error'} <= events)
        self.assertIn('demo-1-0', widget.demo_snapshot(1000, 1046)['live'])
