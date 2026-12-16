import ctypes
import json
import sys
import time
import unittest
from unittest.mock import patch

if sys.platform == 'win32':
    import 任务栏小窗 as widget


@unittest.skipUnless(sys.platform == 'win32', 'Windows widget')
class WidgetF1Tests(unittest.TestCase):
    def setUp(self):
        self.bar = widget.Bar.__new__(widget.Bar)

    def test_18_versioned_batches_retry_only_unconfirmed(self):
        jobs = {str(i): {'id': str(i), 'state': 'done', 'result_version': 'v' + str(i)} for i in range(800)}
        bar = self.bar
        bar.info = {'outcomes': jobs}
        calls = []
        def reply(path, payload):
            ids = payload['ids']
            self.assertLessEqual(len(ids), 500)
            self.assertEqual(payload['versions'], {i: jobs[i]['result_version'] for i in ids})
            calls.append(ids)
            confirmed = ids[1:] if len(calls) == 2 else ids
            return json.dumps({'ok': True, 'confirmed': confirmed})
        with (patch.object(widget, 'PREVIEW', True), patch.object(widget, 'check_preview'),
              patch.object(widget, 'preview_request', side_effect=reply), patch.object(bar, 'unread_now')):
            self.assertFalse(bar.mark_read(tuple(jobs)))
            self.assertTrue(bar.mark_read(tuple(jobs)))
        self.assertEqual([len(x) for x in calls], [500, 300, 1])
        self.assertEqual(len(bar.seen_local), 800)

    def test_19_quit_before_window_and_during_slot_wait(self):
        bar = self.bar
        bar.hwnd = bar.slot = None
        bar.proc = widget.WNDPROC(lambda *_: 0)
        for already in (True, False):
            bar.exiting = already
            with (patch.object(widget, 'u32') as api,
                  patch.object(widget.time, 'sleep', side_effect=lambda _: (bar.quit_soon(), setattr(bar, 'slot', True)))):
                api.LoadCursorW.return_value = None
                api.FindWindowW.return_value = 1
                api.CreateWindowExW.return_value = 0
                bar.run()
                api.CreateWindowExW.assert_not_called()
            bar.slot = None

    def test_20_index_counts_archived_read_rows_and_merges_the_live_summary(self):
        today = time.strftime('%Y-%m-%d') + ' 10:00:00'
        rows = [{'id': str(i), 'started': today, 'state':'done'} for i in range(800)]
        snapshot = {'jobs': rows[-300:], 'records_total':800, 'unread_jobs':[]}
        index = {'records':rows}
        def read(path):
            value = snapshot if path == '/面板数据.js' else index
            return ('snap=' + json.dumps(value)).encode()
        with (patch.object(widget,'PREVIEW', True), patch.object(widget,'check_preview'),
              patch.object(widget,'preview_request',side_effect=read)):
            data, _ = widget.read_panel_source()
            bar = self.bar
            bar.prefs_agents = widget.ENGINES
            self.assertEqual(bar.read_data(data,time.time())['today'], 800)
            snapshot['jobs'][-1] = dict(rows[-1],started='2000-01-01 12:00:00')
            updated, _ = widget.read_panel_source()
            self.assertEqual(bar.read_data(updated,time.time())['today'], 799)

    def test_23_wide_monitor_uses_physical_pixel_distance(self):
        b = self.bar
        mon = dict(monitor='wide',work=(0,0,3440,1440),scale=1.5)
        b.press = dict(pt=(10,10),threshold=(4,4),moved=True,dock=True,taskbar=False,grip=.5)
        b.slot = b.drag_slot = None
        b.size, b.toast, b.info = 100, None, {'S': {}, 'running': []}
        with patch.object(widget,'monitor_info',return_value=mon), patch.object(widget,'u32'):
            b.move_drag(widget.W.POINT(350,180))
        self.assertEqual(b.drag_slot['edge'],'top')

    def test_24_korean_bold_releases_the_displaced_family(self):
        bar = self.bar
        bar.families = {}
        handles = iter((101,202))
        def create(name, collection, out):
            ctypes.cast(out, ctypes.POINTER(widget.VP))[0] = next(handles)
            return 0
        with patch.object(widget, 'gdip') as g:
            g.GdipCreateFontFamilyFromName.side_effect=create
            self.assertEqual(bar.family('ko', True)[0].value,202)
            self.assertEqual(bar.family('ko', True)[0].value,202)
            self.assertEqual([c.args[0].value for c in g.GdipDeleteFontFamily.call_args_list],[101])

    def test_window_title_follows_language_and_preview(self):
        samples = {'zh': ('Roundbench 小窗', 'Roundbench 小窗（试用）'),
                   'en': ('Roundbench widget', 'Roundbench widget (preview)'),
                   'ko': ('라운드벤치 위젯', '라운드벤치 위젯 (미리보기)')}
        with patch.object(widget, 'LANG', 'zh'), patch.object(widget, 'u32') as win:
            for preview in (False, True):
                with patch.object(widget, 'PREVIEW', preview):
                    for lang, titles in samples.items():
                        widget.set_lang(lang)
                        self.assertEqual(widget.window_title(), titles[preview])
            widget.set_lang('en', 42)
            widget.set_lang('en', 42)
            win.SetWindowTextW.assert_called_once_with(42, widget.window_title())

    def test_envelope_freezes_priority_order_without_acknowledging(self):
        bar = self.bar
        jobs = {key: dict(id=key,state=state,title='同名',result_version='v1') for key,state in
                [('done2','done'),('stop','interrupted'),('done1','done'),('bad','error')]}
        bar.info = {'running':[], 'outcomes':jobs,'agents':widget.ENGINES}
        bar.results, bar.toast, bar.unread, bar.done_until = [], None, (), 0
        bar.user_unread_ids = lambda: tuple(jobs)
        bar.L = {}
        with patch.object(bar,'mark_read') as seen, patch.object(bar,'open_panel') as opened:
            bar.bind_targets(bar.L,0)
            bar.act(bar.pointer_action('envelope'))
            self.assertEqual([j['id'] for j in bar.choice_jobs],['stop','bad','done2','done1'])
            jobs['new'] = dict(id='new',state='error',title='同名')
            bar.bind_targets(bar.L,1)
            seen.assert_not_called()
            bar.L['hits'] = [((0,0,10,8),('open','#job='+bar.choice_jobs[1]['id']))]
            bar.act(bar.pointer_action('card:0'))
            opened.assert_called_once_with('#job=bad', clicked=True)
