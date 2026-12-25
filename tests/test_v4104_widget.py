"""v4.10.4 小窗回归。只用离屏画布、内存账本和临时数据。"""
import ctypes
import importlib.util
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, mock_open, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget

AGENTS = ('claude', 'codex', 'antigravity', 'kimi', 'deepseek', 'qwen', 'grok', 'mistral')
SLOT = dict(scale=1, edge='right', work=(0, 0, 1366, 720), screen=(0, 0, 1366, 768), y=.5, monitor='m')


def job(jid, state='done', **kw):
    return dict(id=jid, state=state, kind='debate', engines=['claude'], title=jid, **kw)


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class WidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        token = ctypes.c_size_t()
        widget.gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(widget.GdiplusStartupInput(1, None, False, False)), None)

    def setUp(self):
        self.enterContext(patch.object(widget, 'PREVIEW', False))
        self.enterContext(patch.object(widget, 'debug_log'))
        self.enterContext(patch.object(widget, 'record_json', side_effect=AssertionError))
        b = self.bar = widget.Bar(offscreen=True)
        b.slot, b.visible, b.mode, b.press = SLOT, False, 'auto', None
        b.tracked, b.seen_info, b.results, b.done_set, b.done_until = {}, None, [], {}, 0
        b.idle_since, b.preview_until, b.hide_for_fullscreen = 0, 0, False
        b.refreshed_at, b.last_sig, b.theme = 0, None, lambda now: 'light'
        b.cursor = lambda: None
        b.info = dict(S=dict.fromkeys(widget.ENGINES, 'idle'), running=[], outcomes={}, quota={}, today=0)
        b.seen_store = Mock(return_value={'since': 1, 'ids': {}})
        self.enterContext(patch.object(widget.council._real(), 'is_unread', side_effect=lambda j, store: j.get('u')))

    def feed(self, now, *jobs):
        b = self.bar
        active = [j for j in jobs if j['state'] in ('queued', 'running')]
        b.info = dict(b.info, running=active, outcomes={j['id']: j for j in jobs if j not in active}, read_at=now)
        return b.wanted(now)[0]

    def test_ai_error_alert_is_not_signed_by_menu(self):
        b = self.bar
        def delivery(to):
            return {'id': to, 't': 990, 'from': 'claude', 'to': to, 'k': 'error'}
        ai = job('A', 'error', delivery=delivery('codex'), u=1)
        self.feed(1000, ai, job('B', 'error', delivery=delivery('user'), u=1))
        self.assertEqual(set(b.user_unread_ids()), {'A', 'B'})
        self.assertTrue(b.layout(SLOT, 1000, {}, False)['mail_alert'])
        with patch.object(widget, 'u32') as native, patch.object(widget.threading, 'Thread') as worker:
            b.menu_items = lambda: ([], {}, None)
            native.TrackPopupMenu.return_value = 15
            b.menu()
            self.assertEqual(set(worker.call_args.kwargs['args'][0]), {'B'})
            worker.reset_mock()
            self.feed(1001, dict(ai, delivery=None))
            b.menu()
            worker.assert_not_called()

    def test_menu_skips_ai_interrupted_and_error_without_delivery(self):
        b = self.bar
        def ask(jid, state, asker):
            return dict(job(jid, state, u=1, asker=asker), kind='ask', engines=['codex'])
        stopped = ask('stopped', 'interrupted', 'claude')
        failed = ask('failed', 'error', 'claude')
        with patch.object(widget, 'u32') as native, patch.object(widget.threading, 'Thread') as worker:
            b.menu_items = lambda: ([(15, 'read all', False, None)], {}, None)
            native.TrackPopupMenu.return_value = 15
            self.feed(1000, stopped, failed)
            self.assertEqual(set(b.user_unread_ids()), {'stopped', 'failed'})
            self.assertTrue(b.layout(SLOT, 1000, {}, False)['mail_alert'])
            b.menu()
            worker.assert_not_called()
            self.assertEqual(native.AppendMenuW.call_args.args[1], 1)
            self.feed(1001, stopped, failed, ask('mine', 'interrupted', 'user'))
            b.menu()
            self.assertEqual(set(worker.call_args.kwargs['args'][0]), {'mine'})

    def test_resume_clears_result_badge_queue_and_toast(self):
        b = self.bar
        self.feed(1000, job('A', 'running'), job('B', 'queued'))
        self.feed(1001, job('A', 'error'), job('B', 'done'))
        self.assertEqual(b.toast['id'], 'A')
        self.feed(1002, job('A', 'queued'), job('B', 'done'))
        self.assertEqual([j['id'] for j in b.results], ['B'])
        self.assertEqual((b.toast['id'], b.done_set, b.notice_queue), ('B', {'claude': 'done'}, []))
        self.feed(1003, job('A', 'running'), job('B', 'running'))
        self.assertEqual((b.results, b.toast, b.done_set, b.done_until), ([], None, {}, 0))
        self.feed(1004, job('A', 'running'), job('B'))
        self.assertEqual(b.toast['id'], 'B')

    def test_active_target_wins_by_id(self):
        b, layout = self.bar, {}
        current = job('A', 'running')
        b.info['running'] = [current]
        b.results, b.done_until = [job('A', 'error')], 1100
        b.bind_targets(layout, 1000)
        self.assertEqual(layout['member_targets']['claude'], (current,))

    def test_one_ledger_per_frame_and_expired_result_is_released(self):
        b = self.bar
        self.feed(1000, job('A', 'running'))
        b.seen_store.reset_mock()
        self.feed(1001, job('A', u=1))
        reads = b.seen_store.call_count
        b.advance(1010, True)
        b.seen_store.reset_mock()
        for i in range(10):
            b.wanted(1002 + widget.DONE_HOLD + i / 60)
        self.assertEqual((reads, b.seen_store.call_count, b.results, b.done_set), (1, 1, [], {}))
        self.assertEqual(b.unread[0]['id'], 'A')

    def test_index_failure_keeps_last_rows_and_retries_unchanged_file(self):
        data = 'data={"jobs":[],"records_total":2}'
        old, new = (([job(jid, u=1)], set()) for jid in ('old', 'newer'))
        with (patch.object(widget, '_panel_cache', {}), patch('builtins.open', mock_open(read_data=data)),
              patch.object(widget, 'file_stamp', return_value=(1, 1)) as stamp,
              patch.object(widget.time, 'monotonic', return_value=1000) as clock,
              patch.object(widget.os, 'stat'), patch.object(widget, 'local_unread_index', side_effect=[old, PermissionError, new])):
            self.assertEqual(widget.read_panel_source()[0]['unread_jobs'][0]['id'], 'old')
            stamp.return_value = (2, 1)
            partial = widget.read_panel_source()[0]
            clock.return_value += 1
            recovered = widget.read_panel_source()[0]
        self.assertEqual(recovered.get('unread_jobs', [{}])[0].get('id'), 'newer')
        self.assertEqual(partial['unread_jobs'][0]['id'], 'old')
        with patch.object(widget, 'record_json', return_value={}):
            self.assertLessEqual(widget.poll_interval(self.bar.read_data(partial, 1000)), 1)

    def test_index_retry_backs_off_without_reparsing_and_resets_on_success(self):
        data = 'data={"jobs":[],"records_total":2}'
        with (patch.object(widget, '_panel_cache', {}), patch('builtins.open', mock_open(read_data=data)) as reads,
              patch.object(widget, 'file_stamp', return_value=(1, 1)) as stamp, patch.object(widget.os, 'stat'),
              patch.object(widget.time, 'monotonic', return_value=1000) as clock,
              patch.object(widget, 'local_unread_index', side_effect=[PermissionError] * 7 + [([], set()), PermissionError]) as index):
            for n, delay in enumerate((1, 2, 4, 8, 16, 30, 30), 1):
                partial = widget.read_panel_source()[0]
                info = self.bar.read_data(partial, 1000)
                self.assertEqual(info['_index_retry'], delay)
                self.assertEqual(widget.poll_interval(info), min(8, delay))
                self.assertEqual(widget.poll_interval(dict(info, running=[{}])), 1)
                for _ in range(delay - 1):
                    clock.return_value += 1
                    widget.read_panel_source()
                self.assertEqual((reads.call_count, index.call_count), (n, n))
                clock.return_value += 1
            complete = widget.read_panel_source()[0]
            self.assertNotIn('_index_retry', complete)
            self.assertEqual(widget.poll_interval(self.bar.read_data(complete, 1000)), 8)
            stamp.return_value = (2, 1)
            self.assertEqual(widget.poll_interval(self.bar.read_data(widget.read_panel_source()[0], 1000)), 1)

    def test_index_backoff_allows_fresh_jobs_and_ends_on_index_replacement(self):
        main = mock_open(read_data='data={"jobs":[],"records_total":2}')
        stamps = [1, 1]
        def stamp(path):
            return stamps[path != widget.DATA_FILE], 1
        with (patch.object(widget, '_panel_cache', {}), patch('builtins.open', main),
              patch.object(widget, 'file_stamp', side_effect=stamp), patch.object(widget.os, 'stat'),
              patch.object(widget.time, 'monotonic', return_value=1000) as clock,
              patch.object(widget, 'local_unread_index', side_effect=[PermissionError, PermissionError, ([], set())]) as index):
            widget.read_panel_source()
            clock.return_value += 1
            widget.read_panel_source()
            clock.return_value += 1
            stamps[0] += 1
            main.return_value.read.return_value = 'data={"jobs":[{"id":"fresh"}],"records_total":2}'
            self.assertEqual(widget.read_panel_source()[0]['jobs'], [{'id': 'fresh'}])
            self.assertEqual(index.call_count, 2)
            stamps[1] += 1
            self.assertNotIn('_index_retry', widget.read_panel_source()[0])
            self.assertEqual(index.call_count, 3)

    def test_failed_reads_expire_from_last_good_run(self):
        b = self.bar
        self.feed(10, job('A', 'running'))
        for t in (11, 12, 13):
            b.poll_failed(t)
            b.wanted(t)
        self.assertTrue(b.wanted(60)[0])
        self.assertFalse(b.wanted(11 + widget.IDLE_EXIT)[0])
        self.assertEqual(b.idle_since, 10)

    def test_config_failure_expires_in_auto_mode(self):
        b = self.bar
        b.config_error = True
        self.assertTrue(b.wanted(1)[0])
        self.assertFalse(b.wanted(widget.IDLE_EXIT + 1)[0])
        b.mode = 'always'
        self.assertTrue(b.wanted(widget.IDLE_EXIT + 1)[0])

    def test_late_summary_reports_each_recent_version_once(self):
        b = self.bar
        self.feed(1000)
        self.feed(1008)
        late = job('A', result_at=1007.5, result_version='1')
        legacy = job('B', finished=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(1007)))
        stale = job('old', result_at=960, finished=legacy['finished'])
        self.feed(1016, late, legacy, stale)
        self.assertEqual({j['id'] for j in b.results}, {'A', 'B'})
        b.dismiss()
        self.feed(1017, late, legacy, stale)
        self.assertIsNone(b.toast)
        self.feed(1018, dict(late, result_at=1017.5, result_version='2'), legacy)
        self.assertEqual(b.toast['id'], 'A')
        b.dismiss()
        for now in range(1026, 1100, 8):
            self.feed(now)
        self.feed(1100, late, legacy)
        self.assertIsNone(b.toast)

    def test_no_moderator_toast_opens_tucked_strip(self):
        b = self.bar
        b.tucked = b.autohide = True
        self.feed(1000, job('A', 'running'))
        self.feed(1001, job('A', moderator_engine=None))
        self.assertIsNone(b.toast['engine'])
        for now in (1001, 1002):
            b.track(now, {}, True)
            b.advance(now, True)
        self.assertFalse(b.tucked)
        self.assertGreater(b.toast_a, .5)
        b.toast['deferred'], b.tucked = True, True
        b.track(1003, {}, True)
        self.assertTrue(b.tucked)

    def test_drag_uses_compact_scaled_pill_with_mail(self):
        b = self.bar
        b.mode, b.size, b.gap = 'always', 140, 160
        b.info['agents'] = AGENTS
        b.unread = ({'id': 'mail', 'to_user': True},)
        with patch.object(widget, 'u32'), patch.object(widget, 'LANG', 'en'), patch.object(widget, 'monitor_info') as monitor:
            for edge, width, height in (('top', 1366, 768), ('bottom', 1366, 768), ('left', 1280, 680), ('right', 1280, 1366)):
                mon = dict(scale=2, work=(-width, 0, 0, height), monitor='other')
                monitor.return_value = mon
                b.drag_slot = None
                b.press = dict(pt=(0, 0), moved=True, dock=True, taskbar=False, grip=.5, threshold=(4, 4))
                axis = int(edge in ('left', 'right'))
                for ratio in (.25, .75):
                    slot = dict(mon, edge=edge, y=ratio)
                    expected = b.layout(slot, 1000, {}, False)['center']
                    b.move_drag(widget.W.POINT(*map(round, expected)))
                    self.assertEqual(b.drag_slot['edge'], edge)
                    layout = b.layout(b.drag_slot, 1000, {}, False)
                    self.assertLessEqual(abs(layout['center'][axis] - expected[axis]), 1, (edge, ratio))

    def test_strip_words_are_not_trimmed_at_fractional_scales(self):
        b, engine = self.bar, widget.text_engine()
        if not engine:
            self.skipTest('DirectWrite 不可用')
        for lang, word in (('en', 'Searching'), ('ko', '검색 중'), ('ko', '답변 중'), ('zh', '≈100%')):
            with patch.object(widget, 'LANG', lang):
                for across in (True, False):
                    for dpi in (1, 1.25, 1.5, 2):
                        for size in range(60, 141):
                            _, _, metrics, _, widths = b.strip_size(dpi * size / 100, across)
                            face, bold = b.pick_face(b.strip_face(word, across), word)
                            lay = engine.layout(word, round(metrics['font'] * 4) / 4, face, bold, widths[0] + .02)
                            try:
                                line, count = widget.DWLineMetrics(), ctypes.c_uint32()
                                hr = widget.com(lay, 59, widget.HRESULT_, (ctypes.POINTER(widget.DWLineMetrics),
                                    ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)), ctypes.byref(line), 1, ctypes.byref(count))
                                self.assertEqual((hr, count.value, line.isTrimmed), (0, 1, 0), (lang, word, across, dpi, size))
                            finally:
                                widget.com_release(lay)

    def test_only_mail_cache_invalidates_when_verification_begins(self):
        b = self.bar
        self.feed(1000, job('A', 'error', u=1))
        b.alpha_tw.to(1, 990)
        b.settle()
        b.paint(1000)
        self.assertTrue(b.L['only_mail'])
        b.info = dict(b.info, running=[job('V', 'running', progress_detail={'stage': 'verify'})])
        b.paint(1001)
        self.assertIn('strip', b.visible_layers(b.L))
        self.assertIn('envelope', b.visible_layers(b.L))

    def test_dense_historical_windows_have_separate_text_lines(self):
        b = self.bar
        b.info.update(agents=AGENTS, quota_view={}, wins={'claude': [
            dict(name=name, historical=True, left=25, at='12-16 08:05') for name in ('5 小时', '本周')]})
        b.hit_rect = lambda *args: args[-2] == ('member', 'claude')
        b.ensure_surface(1100, 650)
        for lang, scale in (('zh', 1.5), ('ko', 2)):
            with patch.object(widget, 'LANG', lang), patch.object(b, 'text') as draw:
                layout = dict(member_rows=[], card_sec=b.card_sections())
                b.card_members(layout, {}, widget.THEMES['light'], 1000, 0, 0, 500*scale, scale, 1, (0, 0))
                first = draw.call_args_list[1:next(i for i, c in enumerate(draw.call_args_list) if c.args[0] == 'Codex')]
                self.assertEqual(' '.join(c.args[0] for c in first).count('12-16 08:05'), 2)
                for c in first:
                    self.assertGreaterEqual(c.args[4], c.args[5], (lang, c.args))

    def test_long_member_name_fits_both_sides(self):
        b = self.bar
        b.size, b.peek_eng = 140, 'claude'
        b.info['members'] = {'claude': {'name': '文' * 24}}
        for edge in ('right', 'left'):
            slot = dict(SLOT, work=(-960, 0, 0, 1920), scale=2, edge=edge)
            layout = b.layout(slot, 1000, {}, False)
            x, _, w, _ = layout['peek'][1]
            self.assertTrue(-960 <= x and x + w <= 0, (edge, x, w))
            self.assertTrue(layout['peek_runs'][0][1].endswith('…'))
            self.assertLessEqual(b.runs_width(layout['peek_runs'], layout['sc']), w - 2 * layout['m']['pad'])

    def test_sliding_tray_requires_full_pill_height(self):
        b = self.bar
        b.position, b.anchor = 'taskbar', .5
        mon = dict(screen=(0, 0, 1920, 1080), work=(0, 0, 1920, 1080), scale=1)
        rects = {1: (0, 1065, 1920, 1113), 2: (1450, 1065, 1920, 1113), 3: (0, 1065, 900, 1113)}
        with (patch.object(widget, 'u32') as native, patch.object(widget, 'monitor_info', return_value=mon),
              patch.object(widget, 'rect_of', side_effect=rects.get), patch.object(widget, 'reg_dword', return_value=0)):
            native.FindWindowW.return_value = 1
            native.FindWindowExW.side_effect = lambda p, c, name, t: {'TrayNotifyWnd': 2, 'MSTaskSwWClass': 3}.get(name)
            self.assertIsNone(b.find_slot())
            rects[1] = (0, 1032, 1920, 1080)
            slot = b.find_slot()
        self.assertIsNotNone(b.layout(slot, 1000, {}, False))
        self.assertIsNone(b.layout(dict(slot, top=1065), 1000, {}, False))

    def test_tucked_bar_hit_and_envelope_fit_all_corners(self):
        b = self.bar
        b.hide_k, b.autohide = 1, True
        b.unread = ({'id': 'alert', 'alert': True},)
        for edge in widget.EDGES:
            for y in (0, 1):
                slot = dict(SLOT, work=(-1366, -720, 0, 0), edge=edge, y=y)
                layout = b.layout(slot, 1000, {}, False)
                for key in ('bar', 'bar_hit', 'envelope'):
                    x, top, w, h = layout[key]
                    self.assertTrue(-1366 <= x and x + w <= 0 and -720 <= top and top + h <= 0, (edge, y, key, layout[key]))
                self.assertEqual(max(layout['bar'][2:]), widget.BAR_LONG)
                axis = int(edge in ('left', 'right'))
                def center(rect):
                    return rect[axis] + rect[axis + 2] / 2
                self.assertLessEqual(abs(center(layout['bar']) - center(layout['envelope'])), .5)

    def test_refreshed_note_repaints_after_two_seconds(self):
        b = self.bar
        b.mode, b.card_on, b.refreshed_at = 'always', True, 65
        b.info['generated'] = '2026-12-16 09:15:00'
        b.card_tw.to(1, 60)
        b.alpha_tw.to(1, 60)
        b.settle()
        b.track = Mock()
        b.zone = 'card:0'
        with patch.object(b, 'text') as text:
            b.paint(65)
            self.assertIn(widget.tr('card.refreshed'), [c.args[0] for c in text.call_args_list])
            text.reset_mock()
            b.paint(67)
            self.assertIn(widget.tr('card.updated', t='09:15'), [c.args[0] for c in text.call_args_list])
        b.drop_card_cache()

    def test_card_and_quota_draw_readable_light_text(self):
        b, th = self.bar, widget.THEMES['light']
        b.ensure_surface(640, 600)
        for state, tone in (('running', 'accent'), ('queued', 'ink2')):      # v4.12：进行中是蓝，等候是灰（颜色不再借用「完成」的绿、「警告」的黄）
            b.info['running'] = [job('A', state)]
            layout = b.layout(SLOT, 1000, {})
            layout['hits'] = []
            with patch.object(b, 'text') as draw:
                b.card_content(layout, {}, th, 1000, 0, 0, 540, 1, 1, (0, 0))
                label = b.card_status(b.info['running'], 1000, th)[0]
                colors = {c.args[0]: c.args[6] for c in draw.call_args_list}
                self.assertEqual(colors[label], th[tone])
        b.info.update(quota_view={}, wins={'claude': [dict(historical=True, used=75, left=25)]})
        tray = dict(SLOT, edge=None, left=0, right=1200, top=720, h=48)
        layout = b.layout(tray, 1000, {}, False)
        with patch.object(b, 'text') as draw:
            b.draw_strip(layout, {}, th, 1000, 0, 0)
        self.assertEqual({c.args[0] for c in draw.call_args_list}, {'≈25%', '--'})
        self.assertTrue(all(c.args[6] == th['ink2'] for c in draw.call_args_list))

    def test_wrapped_toast_title_keeps_primary_ink(self):
        b, th = self.bar, widget.THEMES['light']
        b.zone, b.toast_a = 'toast', 1
        b.toast = dict(id='a', engine='claude', title='完整题名' * 20, state='done', until=1005)
        layout = b.layout(SLOT, 1000, {}, False)
        b.ensure_surface(500, 400)
        with patch.object(b, 'text') as draw:
            b.draw_hint(layout, th, 0, 0)
        colors = [c.args[6] for c in draw.call_args_list]
        self.assertGreater(len(colors), 2)
        self.assertEqual(colors, [th['ink']] * (len(colors)-1) + [th['ink2']])

    def private_engine(self):
        engine = widget.TextEngine()
        if not engine.ok:
            self.skipTest('DirectWrite 不可用')
        self.addCleanup(engine.close)
        self.enterContext(patch.object(widget, '_TEXT_ENGINE', engine))
        return engine

    def test_incomplete_formats_are_released_and_never_cached(self):
        engine, native = self.private_engine(), widget.com
        for slot in (5, 20, 9):
            def fail(obj, index, *args):
                if index == slot and (index != 20 or obj is engine.dw):
                    return -1
                return native(obj, index, *args)
            before = len(engine.formats), len(engine.signs)
            with (self.subTest(slot=slot), patch.object(widget, 'com', side_effect=fail),
                  patch.object(widget, 'com_release', wraps=widget.com_release) as release):
                self.assertIsNone(engine.sprite('题目' * 20, 13 + slot, 'zh', False, 0xFFFFFF, 70))
                self.assertEqual((len(engine.formats), len(engine.signs)), before)
                self.assertEqual(sum(bool(c.args[0]) for c in release.call_args_list), 2 if slot == 9 else 1)
            self.assertLessEqual(engine.sprite('题目' * 20, 13 + slot, 'zh', False, 0xFFFFFF, 70)[5], 70)

    def test_lost_target_switches_both_text_paths_and_discards_layout(self):
        engine, native, b = self.private_engine(), widget.com, self.bar
        b.ensure_surface(280, 50)
        b._layout_key = b._base_layout = b.last_sig = ('old',)
        b.measure('Antigravity', 12)
        def fail(obj, slot, *args):
            if obj is engine.factory and slot == 16:
                return -1
            hr = native(obj, slot, *args)
            return -1 if obj is engine.rt and slot == 49 else hr
        with patch.object(widget, 'com', side_effect=fail):
            b.text('失去目标', 0, 0, 200, 50, 15, 0xFFFFFFFF)
        self.assertFalse(engine.ok)
        self.assertIsNone(widget.text_engine())
        self.assertFalse(b.mcache)
        self.assertIsNone(b._layout_key)
        self.assertIsNone(b.last_sig)
        with (patch.object(widget.gdip, 'GdipMeasureString', wraps=widget.gdip.GdipMeasureString) as measure,
              patch.object(widget.gdip, 'GdipDrawString', wraps=widget.gdip.GdipDrawString) as draw):
            self.assertGreater(b.measure('Antigravity', 12), 0)
            b.text('Antigravity', 0, 0, 200, 50, 12, 0xFFFFFFFF)
        measure.assert_called_once()
        self.assertTrue(draw.called)

    def test_dib_failure_preserves_text_bitmap_and_retries(self):
        e = self.private_engine()
        before = e.old, e.dib, e.bits.value, e.sw, e.sh
        args = ('增长' * 32, 16, 'zh', False, 0xFFFFFF, 1600)
        with (patch.object(widget.g32, 'SelectObject', return_value=None),
              patch.object(widget.g32, 'DeleteObject', wraps=widget.g32.DeleteObject) as delete):
            self.assertIsNone(e.sprite(*args))
            delete.assert_called_once()
            self.assertNotEqual(delete.call_args.args[0], before[1])
        self.assertEqual((e.old, e.dib, e.bits.value, e.sw, e.sh), before)
        self.assertGreater(max(e.sprite(*args)[6].raw[3::4]), 0)

    def test_main_dib_failure_keeps_previous_surface(self):
        b = self.bar
        b.ensure_surface(40, 30)
        before = b.dib, b.old, b.gfx, b.w, b.h
        with patch.object(widget.g32, 'SelectObject', return_value=None), self.assertRaises(OSError):
            b.ensure_surface(80, 60)
        self.assertEqual((b.dib, b.old, b.gfx, b.w, b.h), before)
        b.ensure_surface(80, 60)
        self.assertEqual((b.w, b.h), (80, 60))

    def test_blit_errors_draw_text_directly(self):
        self.private_engine()
        b = self.bar
        b.ensure_surface(200, 40)
        for api, alpha in (('GdipDrawImageRectI', 255), ('GdipDrawImageRectRectI', 128),
                           ('GdipSetImageAttributesColorMatrix', 128)):
            widget.gdip.GdipGraphicsClear(b.gfx, 0)
            with (self.subTest(api=api), patch.object(widget.gdip, api, return_value=2),
                  patch.object(widget.gdip, 'GdipDrawString', wraps=widget.gdip.GdipDrawString) as direct):
                b.text('等待中', 10, 0, 180, 40, 16, alpha << 24 | 0xFFFFFF)
                self.assertTrue(direct.called)
                self.assertEqual(direct.call_args.args[1], '等待中')
                self.assertGreater(max(self.alpha_pixels()), 0)

    def alpha_pixels(self):
        b, data = self.bar, widget.BitmapData()
        rect = widget.GpRect(0, 0, b.w, b.h)
        self.assertEqual(widget.gdip.GdipBitmapLockBits(b.bmp, ctypes.byref(rect), 1, widget.ARGB, ctypes.byref(data)), 0)
        try:
            return ctypes.string_at(data.Scan0, data.Stride * b.h)[3::4]
        finally:
            widget.gdip.GdipBitmapUnlockBits(b.bmp, ctypes.byref(data))

    def test_directwrite_measurements_share_quarter_pixel_cache(self):
        b, engine = self.bar, self.private_engine()
        with patch.object(engine, 'layout', wraps=engine.layout) as layout:
            b.measure('共享宽度', 14.01)
            b.measure('共享宽度', 14.11)
            b.measure('共享宽度', 14.13)
            self.assertEqual(layout.call_count, 2)
            b.strip_size(1.5, True)
            count = layout.call_count
            for _ in range(119):
                b.strip_size(1.5, True)
            self.assertEqual(layout.call_count, count)
        for i in range(620):
            b.measure(str(i), 15)
        self.assertTrue(0 < len(b.mcache) <= 600)

    def test_kopub_wws_family_and_separate_faces(self):
        for names, normal, bold in (
            (['KoPubWorldDotum'], ('KoPubWorldDotum', 500, 5), ('KoPubWorldDotum', 700, 5)),
            (['KoPubWorldDotum Medium', 'KoPubWorldDotum Bold'], ('KoPubWorldDotum Medium', 400, 5),
             ('KoPubWorldDotum Bold', 400, 5))):
            e = self.private_engine()
            with patch.object(e, 'has', side_effect=names.__contains__):
                self.assertEqual(e.style('ko', False, True), normal)
                self.assertEqual(e.style('ko', True, True), bold)

    def test_early_windows_import_and_drag_without_dpi_exports(self):
        real = ctypes.WinDLL
        native = Mock()
        del native.GetDpiForWindow, native.GetSystemMetricsForDpi
        def dll(name, *args, **kw):
            return native if name == 'user32' else real(name, *args, **kw)
        spec = importlib.util.spec_from_file_location('old_windows_widget', widget.__file__)
        module = importlib.util.module_from_spec(spec)
        with patch.object(ctypes, 'WinDLL', side_effect=dll):
            spec.loader.exec_module(module)
        b = self.bar
        b.L = b.layout(SLOT, 1000, {}, False)
        b.bind_targets(b.L, 1000)
        b.cursor = lambda: b.L['center']
        native.GetSystemMetrics.side_effect = lambda code: {68: 4, 69: 5}[code]
        with patch.object(widget, 'u32', native):
            b.begin_drag()
        self.assertEqual(b.press['threshold'], (4, 5))

    def test_state_birth_matches_backend_filetime(self):
        b = self.bar
        b.interval = 0
        b.proc = widget.WNDPROC(lambda *_: 0)
        with (patch.object(widget, 'u32') as native, patch.object(widget, 'write_atomic') as write,
              patch.object(widget.os, 'makedirs'), patch.object(widget.os, 'remove')):
            native.LoadCursorW.return_value = 0
            native.FindWindowW.return_value = 7
            native.CreateWindowExW.return_value = 8
            native.GetMessageW.return_value = 0
            b.run()
        state = json.loads(write.call_args.args[1])
        self.assertEqual(state['pid'], os.getpid())
        self.assertTrue(state['birth'].isdecimal())
        self.assertEqual(state['birth'], widget.council.pid_birth(os.getpid()))

    def test_panel_worker_posts_failure_even_on_unexpected_exception(self):
        b = self.bar
        b.hwnd, b.formal_targets = 42, [('#job=A', 'A')]
        with (patch.object(widget, 'u32') as native, patch.object(widget.subprocess, 'Popen', side_effect=AssertionError),
              patch.object(widget.council._real(), 'panel_url', side_effect=KeyError('nav'))):
            b.prepare_panel('#job=A')
            native.PostMessageW.assert_called_once_with(42, widget.WM_PANEL_READY, 0, 0)
            b.wndproc(*native.PostMessageW.call_args.args)
        self.assertFalse(b.formal_targets)

    def test_shadow_and_flight_pixels_only_reach_click_through_layer(self):
        b = self.bar
        b.mode, b.hwnd, b.interval = 'always', 41, 0
        b.slot = dict(SLOT, edge=None, left=300, right=1300, top=720, h=48)
        b.peek_eng, b.peek_on = 'claude', True
        b.track = Mock()
        for tween in (b.alpha_tw, b.peek_tw):
            tween.to(1, 900)
        b.settle()
        b.flights.active = {('claude', 'codex'): dict(mode='flight', event={'k': 'ask'}, start=999.4, duration=1.3, queued=0)}
        images = {}
        def capture(hwnd, *args):
            images[hwnd] = self.alpha_pixels()
            return 1
        with (patch.object(widget, 'u32') as native, patch.object(widget, 'animations_enabled', return_value=True),
              patch.object(b.flights, 'tick')):
            native.CreateWindowExW.return_value = 42
            native.UpdateLayeredWindow.side_effect = capture
            b.paint(1000)
            self.assertEqual(set(images), {41, 42})
            self.assertEqual(native.CreateWindowExW.call_args.args[0] & 0x80020, 0x80020)
            x, y, w, h = b.L['win']
            self.assertTrue(any(a and not images[41][i] and not b.hit((x + i % w, y + i // w))
                                for i, a in enumerate(images[42])))
            self.assertFalse(any(a and not b.hit((x + i % w, y + i // w)) for i, a in enumerate(images[41])))
            for rect in (b.L['pill'], b.L['peek'][1]):
                self.assertEqual(images[41][(rect[1]-y)*w + rect[0]-x], 0)
                cx, cy = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2
                self.assertGreater(images[41][(cy-y)*w + cx-x], 0)
            b.flights.active.clear()
            b.peek_on = False
            b.paint(1001)
            b.paint(1002)
            native.ShowWindow.assert_any_call(42, 0)

    def test_resume_does_not_replay_a_completed_toast(self):
        b = self.bar
        self.feed(1000, job('A', 'running'), job('B', 'running'))
        self.feed(1001, job('A'), job('B'))
        b.wanted(1006)
        self.assertEqual(b.toast['id'], 'B')
        self.assertEqual(b.notice_queue, [])
        deadline = b.done_until
        self.feed(1007, job('A'), job('B', 'queued'))
        self.assertIsNone(b.toast)
        self.assertEqual(b.done_until, deadline)
        self.assertEqual(b.done_set, {'claude': 'done'})

    def test_tucked_mail_tracks_running_layout_too(self):
        b = self.bar
        self.feed(1000, job('A', 'error', u=1))
        b.tucked = b.autohide = b.visible = True
        for tween in (b.alpha_tw, b.hide_tw):
            tween.to(1, 990)
        b.settle()
        b.paint(1000)
        self.assertTrue(b.L['only_mail'])
        b.info = dict(b.info, running=[job('V', 'running', progress_detail={'stage': 'verify'})])
        b.paint(1001)
        self.assertFalse(b.L['only_mail'])

    def test_receipt_changes_do_not_hide_late_results(self):
        history = job('old', result_at=500, result_version='old', u=1)
        self.feed(1000, history)
        self.feed(1008, dict(history, u=0))
        self.feed(1016, dict(history, u=0), job('short', result_at=1007.5, result_version='attempt'))
        self.assertEqual([j['id'] for j in self.bar.results], ['short'])

    def test_out_of_order_publications_keep_the_recent_window(self):
        self.feed(1000)
        early = job('published-first', result_at=1008, result_version='1')
        self.feed(1008, early)
        self.feed(1010, early, job('delayed', result_at=1007, result_version='2'),
                  job('history', result_at=998, result_version='3'))
        self.assertEqual(self.bar.notice_queue, ['delayed'])
        self.assertEqual(self.bar.toast['id'], 'published-first')
