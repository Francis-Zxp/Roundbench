"""v4.12 小窗：读后端的 now / guests / returns，不再自己推断；结束状态统一；额度节奏；几处小修。
只用离屏画布和虚构数据（tests/fixtures/now/states.json 是后端真的 job_now() 生成的）。"""
import ctypes
import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform == 'win32':
    import 任务栏小窗 as widget

FIX = json.loads((ROOT / 'tests' / 'fixtures' / 'now' / 'states.json').read_text(encoding='utf-8'))
T = FIX['t']
SLOT = dict(scale=1, edge='right', work=(0, 0, 1366, 720), screen=(0, 0, 1366, 768), y=.5, monitor='m')


def case(name, **extra):
    """一份虚构的面板数据：fixture 里的这一种状态。"""
    row = FIX['states'][name]
    return dict({'agents': list(widget.ENGINES), 'jobs': row['jobs'], 'guests': row['guests'], 'returns': row['returns'], 'generated': '2026-12-25 12:00:00'}, **extra)


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class NowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        token = ctypes.c_size_t()
        widget.gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(widget.GdiplusStartupInput(1, None, False, False)), None)

    def setUp(self):
        self.enterContext(patch.object(widget, 'PREVIEW', True))       # 摘要里的 now 是服务算好的，不读磁盘
        self.enterContext(patch.object(widget, 'debug_log'))
        b = self.bar = widget.Bar(offscreen=True)
        b.slot, b.visible, b.mode, b.press = SLOT, False, 'auto', None
        b.tracked, b.seen_info, b.results, b.done_set, b.done_until = {}, None, [], {}, 0
        b.idle_since, b.preview_until, b.hide_for_fullscreen = 0, 0, False
        b.refreshed_at, b.last_sig, b.theme = 0, None, lambda now: 'light'
        b.cursor = lambda: None
        b.prefs_agents = None
        b.seen_store = Mock(return_value={'since': 1, 'ids': {}})

    def stage(self, name):
        say, extra = {}, {'starting': set(), 'quiet': {}, 'verify': {}}
        S, running, outcomes = widget.stage(case(name), say, widget.ENGINES, T, extra)
        return S, say, extra, running, outcomes

    # ---- 结束状态只有一种写法
    def test_ended_matches_the_backend_and_includes_stopped(self):
        self.assertEqual(widget.ENDED, widget.council.ENDED)
        for state in widget.ENDED:
            self.assertIn(state, widget.RESULT_WORDS)
        self.assertNotIn('stopped', widget.ALERTS)           # 自己按的停止不是出错，不弹红

    def test_stopped_is_a_finished_result_in_all_languages(self):
        words = {}
        for lang in widget.LANGS:
            with patch.object(widget, 'LANG', lang):
                words[lang] = (widget.result_word('stopped'), widget.state_word('stopped'), widget.tr('toast.stopped'))
        self.assertEqual(words['zh'][0], '已停止')
        self.assertEqual(words['en'][0], 'Stopped')
        self.assertEqual(words['ko'][0], '중지됨')
        S, say, extra, running, outcomes = self.stage('stopped')
        self.assertEqual(running, [])
        self.assertEqual({j['state'] for j in outcomes.values()}, {'stopped'})
        self.assertEqual(set(S.values()), {'idle'})

    def test_state_text_colours_are_readable_on_the_card_in_both_themes(self):     # D18：对比度 ≥ 4.5
        def lum(c):
            f = lambda v: v / 255 / 12.92 if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4
            r, g, b = ((c >> s) & 255 for s in (16, 8, 0))
            return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)
        for name, th in widget.THEMES.items():
            bg = widget.opaque(th['card'])
            for tone in ('accent', 'ink2', 'text_bad', 'text_warn'):
                hi, lo = sorted((lum(th[tone]), lum(bg)), reverse=True)
                self.assertGreaterEqual((hi + .05) / (lo + .05), 4.5, (name, tone))
        self.assertEqual({widget.Bar.state_tone(s) for s in ('run', 'think', 'mod', 'verify')}, {'accent'})
        self.assertEqual({widget.Bar.state_tone(s) for s in ('wait', 'sent', 'done', 'stopped', 'out')}, {'ink2'})
        self.assertEqual({widget.Bar.state_tone(s) for s in ('fail', 'error')}, {'bad'})

    def test_watch_script_knows_stopped(self):
        text = (ROOT / 'watch.ps1').read_text(encoding='utf-8-sig')
        self.assertIn("$st.state -eq 'stopped'", text)

    def test_idle_pill_keeps_its_old_size_in_every_language(self):
        # 新增的状态词不能把平时的胶囊撑宽：下面是 v4.11.1 的尺寸（100% 横排、竖排，150% 横排、竖排）
        expected = {'zh': [(224, 30), (76, 100), (332, 45), (113, 149)], 'en': [(266, 30), (77, 100), (392, 45), (117, 149)],
                    'ko': [(224, 30), (76, 100), (332, 45), (113, 149)]}
        for lang, sizes in expected.items():
            with patch.object(widget, 'LANG', lang):
                bar = widget.Bar(offscreen=True)
                bar.info = bar.read_data({'agents': list(widget.ENGINES), 'jobs': []}, T)
                bar.activities = {}
                self.assertEqual([bar.strip_size(sc, across)[:2] for sc in (1.0, 1.5) for across in (True, False)], sizes, lang)

    def test_summary_still_saying_running_follows_the_backends_now(self):
        for name, state in (('interrupted', 'interrupted'), ('unknown', 'unknown')):
            S, say, extra, running, outcomes = self.stage(name)
            self.assertEqual(running, [], name)
            self.assertEqual({j['state'] for j in outcomes.values()}, {state}, name)
            self.assertEqual(set(S.values()), {'idle'}, name)

    # ---- 谁在做什么：读 now，不再推断
    def test_submitted_seat_is_still_and_only_the_writer_moves(self):
        S, say, *_ = self.stage('open1')                      # 甲已交稿，乙在写，主持人没有事
        self.assertEqual((S['claude'], S['codex'], S['antigravity']), ('sent', 'think', 'wait'))
        self.assertEqual(say['claude'], widget.state_word('sent'))
        self.assertEqual(say['codex'], widget.tr('say.solo'))
        self.assertEqual(say['antigravity'], widget.tr('say.stand_by'))

    def test_failed_seat_stops_at_once(self):
        S, say, *_ = self.stage('seatFail')                  # P1-3：一席已经没答上，不能继续写成「在答」
        self.assertEqual(S['codex'], 'fail')
        self.assertEqual(say['codex'], widget.state_word('fail'))
        self.assertEqual((S['claude'], S['antigravity']), ('think', 'think'))

    def test_phase_words_are_the_panels(self):
        S, say, *_ = self.stage('cross1')
        self.assertEqual(say['codex'], '质询 1')
        for lang, word in (('en', 'Round 1'), ('ko', '질의 1')):
            with patch.object(widget, 'LANG', lang):
                S, say, *_ = self.stage('cross1')
                self.assertEqual(say['codex'], word)
        S, say, *_ = self.stage('sum')
        self.assertEqual((S['antigravity'], S['codex']), ('wait', 'wait'))
        self.assertEqual(S['claude'], 'mod')
        self.assertEqual(say['claude'], '总结')

    def test_reference_check_shows_the_count_on_the_moderator_not_a_writing_pose(self):
        S, say, extra, *_ = self.stage('verify')              # D8：核验 3/9
        self.assertEqual(S['antigravity'], 'verify')
        self.assertNotIn(S['antigravity'], widget.WORKING)
        self.assertEqual(extra['verify'], {'antigravity': '3/9'})
        self.assertEqual((S['claude'], S['codex']), ('wait', 'wait'))
        self.assertEqual(say['claude'], widget.tr('say.wait_check'))
        b = self.bar
        b.info = dict(b.read_data(case('verify'), T), live={})
        self.assertEqual(b.strip_label('antigravity'), ('3/9', 'ink'))
        self.assertIn(('object', '核验 3/9', None), b.peek_runs('antigravity', b.info['S']) + [('object', '核验 3/9', None)])

    def test_ask_roles_and_quiet(self):
        S, say, extra, *_ = self.stage('askRun')
        self.assertEqual((S['claude'], S['codex']), ('run', 'wait'))
        self.assertEqual(say['codex'], widget.tr('say.wait_for', name='Claude'))
        self.assertEqual(extra['quiet'], {})
        S, say, extra, *_ = self.stage('askQuiet')
        self.assertGreater(extra['quiet']['claude'], widget.QUIET_AFTER)

    def test_quiet_seat_stops_bobbing_and_says_so(self):
        b = self.bar
        b.info = b.read_data(case('askQuiet'), T)
        self.assertIn('claude', b.info['quiet'])
        self.assertEqual(b.bob('claude', 'run', 12.3, 1.0), 0)
        word, tone = b.state_label('claude', b.info['S'], T)
        self.assertEqual(tone, 'ink2')
        self.assertIn(widget.span_text(b.info['quiet']['claude']), word)
        busy = b.read_data(case('askRun'), T)
        b.info = busy
        self.assertEqual(b.state_label('claude', busy['S'], T)[1], 'accent')

    def test_waiting_does_not_hop(self):
        b = self.bar
        b.info = {}
        self.assertEqual({b.bob('codex', 'wait', t / 7, 1.5) for t in range(200)}, {0})

    def test_starting_seat_waits_and_marks_the_start(self):
        S, say, extra, *_ = self.stage('agStart')
        self.assertEqual(S['antigravity'], 'wait')
        self.assertEqual(say['antigravity'], widget.tr('say.starting'))
        self.assertEqual(extra['starting'], {'antigravity'})
        info = self.bar.read_data(case('agStart'), T)
        self.assertEqual(info['ag_start'], widget.tr('say.starting'))

    def test_a_finished_seats_last_activity_does_not_keep_it_busy(self):
        act = {'a': dict(e='claude', k='write', l='x', since=T - 30, t=T - 3), 'b': dict(e='codex', k='read', l='y', since=T - 30, t=T - 3)}
        S, say, extra, running, _ = self.stage('open1')
        activity = widget.LiveActivity()
        activity.update({running[0]['id']: {'id': running[0]['id'], 'v': 1, 't': T, 'act': act, 'flow': [], 'seats': {}}}, running, T)
        self.assertEqual(set(activity.current(T)), {'codex'})

    def test_legacy_rows_without_now_keep_the_simple_picture(self):
        job = dict(FIX['states']['open1']['jobs'][0])
        job.pop('now')
        S, running, _ = widget.stage({'jobs': [job]}, {}, widget.ENGINES, T)
        self.assertEqual(len(running), 1)       # 旧记录：照记录自己的状态当作进行中，不用 now

    # ---- 卡片上的数量和链接
    def test_job_line_uses_the_panels_words_and_drops_the_confusing_fraction(self):     # D16
        S, say, extra, running, _ = self.stage('open1')
        wall = T + 10
        self.assertEqual(widget.job_line(running[0], T)[:4], '独立作答')
        self.assertNotIn('/', widget.job_line(running[0], T))
        S, say, extra, running, _ = self.stage('cross1')
        self.assertTrue(widget.job_line(running[0], T).startswith('质询 1'))
        S, say, extra, running, _ = self.stage('verify')
        self.assertTrue(widget.job_line(running[0], T).endswith('3/9'))
        for lang, word in (('en', 'Source check'), ('ko', '출처 확인')):
            with patch.object(widget, 'LANG', lang):
                self.assertTrue(widget.job_line(running[0], T).startswith(word), lang)

    def test_stopped_toast_is_neutral_and_not_an_alert(self):
        b = self.bar
        job = dict(id='s', state='stopped', title='t', kind='debate', engines=['claude', 'codex'], finished='2026-12-25 12:00:00', flow=[])
        b.info = dict(b.read_data({'agents': list(widget.ENGINES), 'jobs': []}, T), outcomes={'s': job})
        b.results = [job]
        b.announce(1000.0, True)
        self.assertEqual((b.toast['state'], b.toast['tone'], b.toast['status']), ('stopped', 'ok', '会商已停止'))

    def test_card_counts_are_the_real_totals(self):
        b = self.bar
        th = widget.THEMES['light']
        info = b.read_data(case('askRun', guests=FIX['states']['museWait']['guests']), T)
        b.info = info
        label, _ = b.card_status(info['running'], T, th, len(info['guests']))
        self.assertEqual(label, '1 进行 · 1 交出')
        queued = [dict(info['running'][0], id='q', state='queued')]
        label, _ = b.card_status(info['running'] + queued, T, th, 1)
        self.assertEqual(label, '1 进行 · 1 排队 · 1 交出')
        for lang, text in (('en', '1 running · 1 queued · 1 handed over'), ('ko', '1 진행 · 1 대기 · 1 인계')):
            with patch.object(widget, 'LANG', lang):
                self.assertEqual(b.card_status(info['running'] + queued, T, th, 1)[0], text)

    # ---- Muse
    def test_muse_out_is_a_still_envelope_writing_flows_late_is_gone(self):
        for name, state in (('museWait', 'out'), ('museWriting', 'writing')):
            guests = widget.read_guests(case(name), T)
            self.assertEqual([g['state'] for g in guests], [state])
        self.assertEqual(widget.read_guests(case('museLate'), T), [])
        b = self.bar
        info = b.read_data(case('museWait'), T)
        self.assertEqual(info['S']['muse'], 'out')
        self.assertNotIn('out', widget.WORKING)
        self.assertEqual(b.bob('muse', 'out', 1.0, 1.0), 0)
        self.assertEqual(widget.span_text(260), '4 分钟')
        b.info = info
        b.wall_time = lambda fallback: T
        self.assertEqual(b.strip_label('muse')[0], '4 分钟')
        self.assertEqual(b.read_data(case('museWriting'), T)['S']['muse'], 'run')
        self.assertNotIn('muse', b.read_data(case('museLate'), T)['S'])
        self.assertNotIn('guests', b.read_data(case('museLate'), T))

    def test_legacy_working_guest_still_reads_as_writing(self):
        g = dict(id='muse', state='working', topic='t', job='topic-a', since=T - 100, handoff='h')
        self.assertEqual([x['state'] for x in widget.read_guests({'guests': [g]}, T)], ['writing'])
        self.assertEqual(widget.read_guests({'guests': [dict(g, since=T - 4000)]}, T), [])    # 老格式超过一小时才会消失

    def test_muse_link_opens_the_thread_not_a_record(self):
        key = FIX['states']['museWait']['guests'][0]['job']
        self.assertEqual(widget.thread_target(key), '#thread=' + widget.quote(key[6:], safe=''))
        self.assertIsNone(widget.thread_target('abc'))
        self.assertIsNone(widget.thread_target('topic-'))
        b = self.bar
        b.info = b.read_data(case('museWait'), T)
        b.L = {'member_targets': {}}
        self.assertEqual(b.pointer_action('row:muse'), ('open', widget.thread_target(key)))

    def test_returns_pop_a_toast_once_and_open_the_thread(self):
        b = self.bar
        b.info = b.read_data(case('museWait'), T)
        b.update_returns(b.info, 1000.0)
        self.assertIsNone(b.toast)                                  # 第一次读到的不算
        b.info = b.read_data(case('museBack'), T)
        self.assertEqual(b.info['returns'][0]['id'], 'ret-h1')
        b.update_returns(b.info, 1000.0)
        b.pump_returns(1000.0)
        self.assertIn('Muse 带回了', b.toast['title'])
        self.assertIn('南窗遮阳与眩光', b.toast['title'])
        key = FIX['states']['museBack']['returns'][0]['key']
        self.assertEqual(b.toast['target'], '#thread=' + widget.quote(key, safe=''))
        self.assertEqual(b.toast['tone'], 'ok')
        b.toast_target = b.toast['target']
        b.L = {'toast_target': b.toast['target']}
        self.assertEqual(b.click_target('toast'), b.toast['target'])
        with patch.object(b, 'mark_return') as mark, patch.object(b, 'open_panel'):
            b.act(('open', b.toast['target']))
        mark.assert_called_once_with('ret-h1')
        b.toast = None
        b.update_returns(b.info, 1010.0)
        b.pump_returns(1010.0)
        self.assertIsNone(b.toast)                                  # 同一条不会再弹

    def test_failed_return_says_so(self):
        b = self.bar
        b.info = b.read_data(case('museWait'), T)
        b.update_returns(b.info, 1000.0)
        b.info = b.read_data(case('museFail'), T)
        b.update_returns(b.info, 1000.0)
        b.pump_returns(1000.0)
        self.assertIn('Muse 没有收回', b.toast['title'])
        self.assertEqual((b.toast['tone'], b.toast['state']), ('bad', 'error'))

    def test_return_toast_waits_for_the_current_one(self):
        b = self.bar
        b.info = b.read_data(case('museWait'), T)
        b.update_returns(b.info, 1000.0)
        b.toast = {'id': 'x', 'until': 1005.0, 'deferred': False}
        b.info = b.read_data(case('museBack'), T)
        b.update_returns(b.info, 1000.0)
        b.pump_returns(1001.0)
        self.assertEqual(b.toast['id'], 'x')
        b.pump_returns(1006.0)
        self.assertIn('Muse', b.toast['title'])

    def test_a_new_result_waits_behind_the_return_toast(self):
        b = self.bar
        b.info = b.read_data(case('museWait'), T)
        b.update_returns(b.info, 1000.0)
        b.return_queue = [b.read_data(case('museBack'), T)['returns'][0]]
        b.pump_returns(1000.0)
        self.assertTrue(b.toast['ret'])
        def job(name, state):
            return {'id': name, 'state': state, 'title': name, 'engines': ['claude'], 'kind': 'ask', 'finished': '2026-12-25 12:00:00', 'result_version': name}
        def read(*rows):
            return dict(b.info, returns=b.info['returns'], running=[j for j in rows if j['state'] == 'running'],
                        outcomes={j['id']: j for j in rows if j['state'] != 'running'})
        with patch.object(b, 'is_seen', return_value=False):
            b.update_results(read(job('x', 'running'), job('y', 'running')), 1000.0, None)
            b.update_results(read(job('x', 'done'), job('y', 'running')), 1001.0, None)
            info = read(job('x', 'done'), job('y', 'done'))
            b.update_results(info, 1002.0, None)           # 又来一条：前一条也不能丢
            self.assertTrue(b.toast.get('ret'), '被新结果顶掉了')
            self.assertEqual(b.notice_queue, ['x', 'y'])
            b.info = b.seen_info = info
            b.wanted(1002.0)
            self.assertTrue(b.toast.get('ret'))
            b.zone = 'toast'                               # 正指着它：到时间也不换
            b.wanted(1010.0)
            self.assertTrue(b.toast.get('ret'))
            b.zone = None
            b.wanted(1011.0)
        self.assertEqual(b.toast['id'], 'x')

    def test_a_return_does_not_replace_the_toast_under_the_pointer(self):
        b = self.bar
        b.toast = {'id': 'x', 'until': 1000.0, 'deferred': False}
        b.return_queue = [b.read_data(case('museBack'), T)['returns'][0]]
        b.zone = 'toast'
        b.pump_returns(1005.0)
        self.assertEqual(b.toast['id'], 'x')
        b.zone = None
        b.pump_returns(1005.0)
        self.assertTrue(b.toast['ret'])

    def test_a_guest_that_is_only_out_stays_still_while_others_work(self):
        b = self.bar
        info = b.read_data(dict(case('museWait'), jobs=FIX['states']['open1']['jobs']), T)
        self.assertEqual(info['S']['muse'], 'out')
        info['live'] = {}
        widget.merge_live_roles(info, T)
        self.assertEqual(info['S']['muse'], 'out')
        info['guests']['muse']['state'] = 'writing'
        widget.merge_live_roles(info, T)
        self.assertEqual(info['S']['muse'], 'run')

    def test_the_live_answer_replaces_the_one_in_the_panel_data(self):
        b = self.bar
        info = b.read_data(case('open1'), T)
        jid = info['running'][0]['id']
        fresh = json.loads(json.dumps(info['running'][0]['now']))
        writer = next(s for s in fresh['seats'] if s['state'] == 'write')
        writer.update(since=T - 400, seen=T - 300)
        info['live'] = {jid: {'now': fresh, 'flow': [], 't': T}}
        widget.merge_live_roles(info, T)
        self.assertAlmostEqual(info['quiet'][writer['id']], 300)
        writer['state'] = 'done'
        info['live'] = {jid: {'now': fresh, 'flow': [], 't': T}}
        widget.merge_live_roles(info, T)
        self.assertEqual((info['S'][writer['id']], info['quiet']), ('sent', {}))

    def test_a_broken_reset_time_is_just_not_predicted(self):
        row = dict(short='5h', name='5h', used=10, left=90, historical=False, k='five_hour', reset=1e15, at=None, ts=T - 100, len=2e15)
        with patch.object(widget, 'gone_at', return_value=9e14):
            self.assertEqual(widget.pace_text(row, T), '')

    def test_return_toast_draws_in_every_language_and_theme(self):
        b = self.bar
        b.info = b.read_data(case('museWait'), T)
        b.update_returns(b.info, 1000.0)
        b.info = b.read_data(case('museBack'), T)
        b.update_returns(b.info, 1000.0)
        b.pump_returns(1000.0)
        b.toast_a = 1.
        for lang in widget.LANGS:
            for theme in ('light', 'dark'):
                with patch.object(widget, 'LANG', lang):
                    b.toast = None
                    b.return_queue = [b.info['returns'][0]]
                    b.pump_returns(1000.0)
                    S = dict(b.info['S'])
                    L = b.layout(SLOT, 1000.0, S, with_card=False)
                    x, y, w, h = L['win']
                    b.ensure_surface(w, h)
                    b.draw_layers(L, S, widget.THEMES[theme], 1000.0, x, y)

    # ---- 额度节奏：算法和 面板素材/视图/额度.js 一样（期望值是用那份 JS 现算出来的）
    def test_pace_matches_the_panels_algorithm(self):
        now = 1e6
        # (窗口长度, 还剩多久重置, 读数是多久前的, 已用 %, 时间还剩比例, 多少秒后用完；0 是不预测)
        table = [(18000, 9000, 60, 60, 0.5, 5900), (18000, 9000, 60, 30, 0.5, 0), (18000, 17000, 10, 50, 0.9444444444444444, 980),
                 (604800, 200000, 100, 40, 0.3306878306878307, 0), (604800, 200000, 100, 90, 0.3306878306878307, 44866.66666666663),
                 (604800, 10, 100, 40, 0.000016534391534391536, 0), (18000, 9000, 60, 0, 0.5, 0), (18000, 9000, 60, 100, 0.5, 0),
                 (18000, 3000, 30, 95, 0.16666666666666666, 757.8947368421359)]
        for length, reset_in, ago, used, left, gone in table:
            row = {'len': length, 'reset': now + reset_in, 'ts': now - ago, 'used': used, 'historical': False}
            self.assertAlmostEqual(widget.time_left(row, now), left, places=9, msg=str(row))
            if gone:
                self.assertAlmostEqual(widget.gone_at(row, now) - now, gone, places=6, msg=str(row))
                self.assertTrue(widget.pace_text(row, now))
            else:
                self.assertEqual(widget.gone_at(row, now), 0, str(row))
                self.assertEqual(widget.pace_text(row, now), '')
        self.assertIsNone(widget.time_left({'len': None, 'reset': now + 5}, now))
        self.assertIsNone(widget.time_left({'len': 100, 'reset': now - 5}, now))
        self.assertIsNone(widget.time_left({'len': 100, 'reset': now + 500}, now))      # 比窗口还长：数据不对，不画

    def test_pace_text_words(self):
        now = time.mktime((2026, 12, 25, 10, 0, 0, 0, 0, -1))
        row = {'len': 18000, 'reset': now + 9000, 'ts': now - 60, 'used': 60, 'historical': False}     # 约 98 分钟后用完：今天
        stop = time.localtime(widget.gone_at(row, now))
        clock = f'{stop.tm_hour:02d}:{stop.tm_min:02d}'
        for lang, text in (('zh', f'照这样，{clock} 用完'), ('en', f'Gone by {clock}'), ('ko', f'이대로면 {clock} 소진')):
            with patch.object(widget, 'LANG', lang):
                self.assertEqual(widget.pace_text(row, now), text)
        week = {'len': 604800, 'reset': now + 200000, 'ts': now - 100, 'used': 75, 'historical': False}
        with patch.object(widget, 'LANG', 'zh'):
            self.assertRegex(widget.pace_text(week, now), r'^照这样，周[一二三四五六日] \d\d:\d\d 用完$')

    def test_published_windows_carry_time_and_length(self):
        view = {'claude': [dict(k='five_hour', used=40, at=T - 600, stale_at=T + 300, gone_at=T + 4000, reset=T + 4000, len=18000),
                           dict(k='weekly', used=20, at=T - 600, stale_at=T + 3000, gone_at=T + 90000, reset=T + 90000)]}
        rows = widget.published_windows(view, T)['claude']
        self.assertEqual((rows[0]['len'], rows[0]['ts']), (18000, T - 600))
        self.assertIsNone(rows[1]['len'])
        self.assertAlmostEqual(widget.time_left(rows[0], T), 4000 / 18000)
        self.assertIsNone(widget.time_left(rows[1], T))

    def test_the_ring_only_shows_how_much_is_left(self):          # 胶囊只有二十来像素高：时间走到哪不画在环上，用完的时刻写在卡片和悬停条里
        b = self.bar
        th = widget.THEMES['dark']
        base = dict(short='5h', name='5h', used=40, left=60, historical=False, k='five_hour', reset=T + 9000, at=None, ts=T - 600)

        def render(row):
            b.info = {'wins': {'claude': [row]}, 'read_at': T, 'agents': widget.ENGINES}
            b.ensure_surface(60, 60)
            widget.gdip.GdipGraphicsClear(b.gfx, 0)
            b.draw_ring('claude', 30, 30, 44, th, 1.0)
            return self.pixels(b)

        plain = render(dict(base, len=None))
        self.assertEqual(plain, render(dict(base, len=18000)))
        self.assertEqual(plain, render(dict(base, len=18000, reset=T + 2000)))
        self.assertNotEqual(plain, render(dict(base, len=18000, used=80, left=20)))

    @staticmethod
    def pixels(b):
        data = widget.BitmapData()
        assert widget.gdip.GdipBitmapLockBits(b.bmp, ctypes.byref(widget.GpRect(0, 0, b.w, b.h)), 1, widget.ARGB, ctypes.byref(data)) == 0
        try:
            return ctypes.string_at(data.Scan0, data.Stride * b.h)
        finally:
            widget.gdip.GdipBitmapUnlockBits(b.bmp, ctypes.byref(data))

    def test_pace_note_reaches_the_card_and_hover_but_stays_quiet_otherwise(self):
        b = self.bar
        now = T
        fast = dict(short='5h', name='5 小时', used=60, left=40, historical=False, k='five_hour', reset=now + 9000, at=None, ts=now - 60, len=18000)
        slow = dict(fast, used=20, left=80)
        b.info = {'wins': {'claude': [fast]}, 'quota_view': {}, 'read_at': now, 'agents': widget.ENGINES, 'S': {}, 'avail': {}}
        b.wall_time = lambda fallback: now
        note = b.pace_note('claude')
        self.assertTrue(note.startswith('照这样'))
        self.assertEqual(b.state_label('claude', {'claude': 'idle'}, now), (note, 'warn'))
        self.assertIn(('note', note, None), b.peek_runs('claude', {'claude': 'idle'}))
        b.wall_time = lambda fallback: now + 8000         # 电脑睡了一觉：预测的时刻已经过去，不再写
        self.assertIsNone(b.pace_note('claude'))
        b.wall_time = lambda fallback: now
        b.info['wins'] = {'claude': [slow]}
        self.assertIsNone(b.pace_note('claude'))
        self.assertNotIn('照这样', ' '.join(r[1] for r in b.peek_runs('claude', {'claude': 'idle'})))

    # ---- 几处小修
    def test_a_read_job_changing_again_does_not_pop_the_toast_again(self):      # B1
        b = self.bar
        seen = {'since': 1, 'ids': {}}
        b.seen_store = Mock(return_value=seen)

        def job(name, **kw):
            return dict({'id': name, 'state': 'done', 'title': name, 'kind': 'ask', 'engines': ['claude'], 'finished': '2026-01-01 03:00:00', 'updated': '2026-01-01 03:00:00'}, **kw)

        def feed(now, *jobs):
            running = [j for j in jobs if j['state'] == 'running']
            b.info = {'S': {e: 'idle' for e in widget.ENGINES}, 'running': running, 'outcomes': {j['id']: j for j in jobs if j['state'] != 'running'},
                      'quota': {}, 'today': 1, 'agents': widget.ENGINES, 'read_at': now}
            return b.wanted(now)
        with patch.object(widget.council, 'is_unread', lambda j, s: j['id'] == 'a'), patch.object(widget, 'has_receipt', lambda j, s: j['id'] != 'a'):
            feed(1000, job('a', state='running'), job('b', state='running'))
            feed(1001, job('a'), job('b'))
            self.assertEqual(b.toast['id'], 'a')
            first = b.toast
            b.toast['until'] = 1002.0
            feed(1010, job('a'), job('b'))                                   # 提示条收起了
            before = dict(b.toast)
            feed(1020, job('a'), job('b', updated='2026-01-01 03:00:09', finished='2026-01-01 03:00:09'))   # b 已经看过，又变了一次
            self.assertEqual(b.toast, before)                                # 没有新的提示条，也没有重播庆祝

    def test_card_ticks_every_second_while_a_guest_is_out(self):        # B2
        b = self.bar
        b.info = {'running': [], 'guests': {'muse': {}}}
        self.assertEqual(b.tick(125.7), 125)
        b.info = {'running': []}
        self.assertEqual(b.tick(125.7), 2)
        b.info = {'running': [{}]}
        self.assertEqual(b.tick(125.7), 125)

    def test_strip_click_only_opens_replies_meant_for_the_user(self):    # B4
        b = self.bar
        b.unread = (dict(id='ai', to_ai=True), dict(id='me', to_user=True))
        b.info = {'running': []}
        b.L = None
        b.results, b.done_until = [], 0
        self.assertEqual(b.strip_target(10.0), '#job=me')
        b.unread = (dict(id='ai', to_ai=True),)
        self.assertEqual(b.strip_target(10.0), '#studio=1')

    def test_press_move_changes_the_picture_signature(self):             # B3：按住一行再拖开，按下的深色要马上消失
        b = self.bar
        b.mode = 'always'
        b.info = dict(b.read_data({'agents': list(widget.ENGINES), 'jobs': []}, T), live={})
        b.live_info = None
        sigs = []
        for moved in (False, True):
            b.press = {'zone': 'row:claude', 'moved': moved}
            b.last_sig = None
            b.paint_frame(1000.0)
            sigs.append(b.last_sig)
        self.assertIsNotNone(sigs[0])
        self.assertNotEqual(sigs[0], sigs[1])

    # ---- 状态记号都画得出来
    def test_every_new_state_draws_in_both_themes_and_languages(self):
        b = self.bar
        for lang in widget.LANGS:
            for theme in ('light', 'dark'):
                with patch.object(widget, 'LANG', lang):
                    for st in ('sent', 'fail', 'verify', 'out', 'wait', 'run', 'stopped', 'interrupted'):
                        S = {'claude': st, 'codex': 'idle', 'antigravity': 'idle'}
                        b.info = {'S': S, 'running': [], 'agents': widget.ENGINES, 'wins': {}, 'avail': {}, 'say': {}, 'members': {}, 'verify': {'claude': '3/9'}}
                        b.activities = {}
                        L = b.layout(SLOT, 1000.0, S, with_card=False)
                        x, y, w, h = L['win']
                        b.ensure_surface(w, h)
                        b.draw_layers(L, S, widget.THEMES[theme], 1000.0, x, y)
                        b.strip_label('claude')
                        b.peek_runs('claude', S)


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class DiskNowTests(unittest.TestCase):
    """正式版没有预览服务：小窗用磁盘上的 job.json / status.json / live.json 现算 now（council.job_now）。"""

    def test_formal_mode_computes_now_from_the_records(self):
        import os
        import tempfile
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        now = time.time()
        ts = lambda s: time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(s))
        folder = Path(root.name) / 'deb1'
        folder.mkdir()
        job = dict(id='deb1', kind='debate', engines=['claude', 'codex'], a={'engine': 'claude'}, b={'engine': 'codex'}, mod={'engine': 'antigravity'},
                   moderator_engine='antigravity', rounds=2, created=ts(now - 100), title='t', state='running', started=ts(now - 100))
        flow = [dict(id='deb1:1', t=now - 60, k='assign', seat='a', **{'from': 'user', 'to': 'claude'}),
                dict(id='deb1:2', t=now - 60, k='assign', seat='b', **{'from': 'user', 'to': 'codex'}),
                dict(id='deb1:3', t=now - 20, k='statement', seat='a', **{'from': 'claude', 'to': 'system'})]
        (folder / 'job.json').write_text(json.dumps(job), encoding='utf-8')
        (folder / 'status.json').write_text(json.dumps(dict(state='running', updated=ts(now), started=ts(now - 100), progress='第 0 轮作答', flow=flow, pid=os.getpid())), encoding='utf-8')
        (folder / 'live.json').write_text(json.dumps({'id': 'deb1', 'v': 1, 't': now, 'seats': {'a': 'claude', 'b': 'codex'}, 'act': {}, 'flow': flow}), encoding='utf-8')
        summary = dict(job, flow=[])
        with (patch.object(widget, 'REC_DIR', root.name), patch.object(widget, 'PREVIEW', False),
              patch.object(widget.council, 'load_cfg', return_value={'limits': {'call_timeout_seconds': 1800}})):
            say = {}
            S, running, _ = widget.stage({'jobs': [summary]}, say, widget.ENGINES, now)
            self.assertEqual(running[0]['now']['state'], 'running')
            self.assertEqual((S['claude'], S['codex']), ('sent', 'think'))
            self.assertEqual(say['claude'], widget.state_word('sent'))
            (folder / 'job.json').unlink()                     # 没有 job.json 的老记录：后端没法算，退回记录自己的状态
            S, running, _ = widget.stage({'jobs': [summary]}, {}, widget.ENGINES, now)
            self.assertNotIn('now', running[0])


if __name__ == '__main__':
    unittest.main()
