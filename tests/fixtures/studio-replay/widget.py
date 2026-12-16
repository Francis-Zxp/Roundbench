"""Replay a sampled stream through the old and new native widget without opening a desktop window."""
import json
import ctypes
from pathlib import Path
import subprocess
import sys
import types
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import 任务栏小窗 as current


def flight_painter(module):
    surface = module.Bar(offscreen=True)
    states = dict.fromkeys(module.ENGINES, 'idle')
    surface.info = dict(S=states, agents=module.ENGINES, wins={})
    slot = dict(edge='right', scale=1., left=950, right=1800, top=640, h=80, y=.42, work=(0,0,1920,640))
    layout = surface.layout(slot, 0, states, with_card=False)
    drawn = set()

    class MeasuredArt(module._FlightArt):
        def check_ink(self, kind):
            color = ctypes.c_uint32()
            for dx, dy in ((0,0), (1,0), (-1,0), (0,1)):
                rc = module.gdip.GdipBitmapGetPixel(surface.bmp,round(self.x)+dx,round(self.y)+dy,ctypes.byref(color))
                if rc == 0 and color.value >> 24 > 12 and self.alpha > .05:
                    drawn.add(kind)
                    break

        def paper(self, folded, opened, kind, flap=0):
            super().paper(folded, opened, kind, flap)
            self.check_ink('errors' if kind == 'error' else 'planes')

        def stamp(self, ink, theme):
            super().stamp(ink, theme)
            self.check_ink('stamps')

    def paint(flight, now):
        drawn.clear()
        visible = dict(layout)
        surface.flights.active = {flight['pair']: flight}
        module.expand_flight_window(visible, surface.flights.active)
        x, y, w, h = visible['win']
        surface.ensure_surface(w, h)
        module.gdip.GdipGraphicsClear(surface.gfx, 0)
        with patch.object(module, '_FlightArt', MeasuredArt):
            module.draw_flights(surface, visible, module.THEMES['light'], now, x, y)
        return drawn
    return paint


def replay(module, samples, paint_flight):
    def make_bar(t):
        bar = module.Bar.__new__(module.Bar)
        bar.reset_motion()
        bar.mode, bar.slot, bar.size = 'auto', {'edge': 'right'}, 100
        bar.results, bar.press, bar.toast = [], None, None
        bar.visible = bar.hide_for_fullscreen = False
        bar.idle_since, bar.done_until, bar.preview_until = t, 0, 0
        bar.seen_info = None
        bar.seen_store = lambda: None
        bar.is_seen = lambda jid, store, job=None: jid in fetched
        bar.layout = lambda *args, **kw: None
        bar.track = bar.pace = lambda *args: None
        bar.quit_soon = lambda: setattr(bar, 'exiting', True)
        return bar

    rows, idx, fetched = samples['rows'], 0, set()
    t = rows[0]['t']
    bar, prev_jobs, next_poll = make_bar(t), set(), t
    counts = {k: set() for k in ('planes', 'stamps', 'errors')}
    with patch.object(module, 'animations_enabled', return_value=True), patch.object(module.time, 'time', lambda: t):
        while t <= samples['last']:
            while idx+1 < len(rows) and rows[idx+1]['t'] <= t:
                idx += 1
            data = rows[idx]['data']
            jobs = {j['id'] for j in data['jobs']}
            if jobs - prev_jobs:
                if bar.exiting:
                    bar = make_bar(t)
                next_poll = t
            prev_jobs = jobs
            if not bar.exiting:
                if t >= next_poll:
                    live = data['live']
                    fetched.update(jid for jid, job in live.items() if any(f['k'] == 'fetched' for f in job['flow']))
                    recent = [dict(j, finished=j['at']/1000, u=0) for j in data['finished']]
                    bar.info = dict(running=data['jobs'], outcomes={j['id']: j for j in recent}, recent=recent,
                                    read_at=t, live=live, S={}, agents=module.ENGINES)
                    next_poll = t + module.poll_interval(bar.info)
                for n in range(5):
                    wall = t + n/5
                    bar.paint(wall, wall_now=wall)
                    if bar.alpha <= .05:
                        continue
                    for flight in bar.flights.active.values():
                        event = flight['event']['id']
                        if not any(event in seen for seen in counts.values()):
                            for kind in paint_flight(flight, wall):
                                counts[kind].add(event)
            t += 1
    return {k: len(v) for k, v in counts.items()}


if __name__ == '__main__':
    old = types.ModuleType('studio_replay_widget_before')
    old.__file__ = current.__file__
    code = subprocess.check_output(['git', 'show', sys.argv[1]+':./任务栏小窗.py'], cwd=ROOT)
    exec(compile(code, old.__file__, 'exec'), old.__dict__)
    token = ctypes.c_size_t()
    startup = current.GdiplusStartupInput(1, None, False, False)
    assert current.gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(startup), None) == 0
    try:
        before, after = flight_painter(old), flight_painter(current)
        print(json.dumps({name: [replay(old, rows, before), replay(current, rows, after)] for name, rows in json.load(sys.stdin).items()}))
    finally:
        current.gdip.GdiplusShutdown(token)
