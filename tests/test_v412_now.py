"""「谁在做什么」：council.job_now() 的规则，和它进入 面板数据.js、/api/live 的路径。"""
import importlib.util
import json
from pathlib import Path
import random
import time
import unittest
from unittest.mock import patch

import pytest

import council as C
from test_seen import CouncilEnv, stamp

EXAMPLES = Path(__file__).resolve().parent / 'fixtures' / 'now'
spec = importlib.util.spec_from_file_location('now_examples', EXAMPLES / '生成例子.py')
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)
SAVED = json.loads((EXAMPLES / 'states.json').read_text(encoding='utf-8'))

T0 = 1790000000.0
STATES = ('queued', 'starting', 'running', 'done', 'error', 'interrupted', 'stopped', 'unknown')
SEAT_STATES = ('write', 'done', 'wait', 'start', 'fail')


def debate(**kw):
    return dict({'kind': 'debate', 'id': 'd', 'created_ns': int(T0 * 1e9), 'rounds': 2, 'a': {'engine': 'claude'}, 'b': {'engine': 'codex'},
                 'moderator': {'engine': 'antigravity'}}, **kw)


def ask(**kw):
    return dict({'kind': 'ask', 'id': 'q', 'created_ns': int(T0 * 1e9), 'target': {'engine': 'claude'}}, **kw)


def ev(k, seat, t, who='claude', to='antigravity'):
    """一条流水；seat 是 None 就是旧版写的，不带席位。"""
    event = {'id': f'd:{int(t) + 1}', 't': T0 + t, 'k': k, 'from': who, 'to': to, 'l': ''}
    return event if seat is None else dict(event, seat=seat)


def sent(seat, t, who):
    return ev('assign', seat, t, 'antigravity', who)


def running(stage='round', number=0, **kw):
    return dict({'state': 'running', 'progress_detail': {'stage': stage, 'round': number, 'done': 0, 'total': 2}}, **kw)


def now(job, st, live=None, after=600):
    result = C.job_now(job, st, live, at=T0 + after)
    check(result)
    return result


def seats(result):
    """{席位: (状态, 距整场开始多少秒)}"""
    return {r['seat']: (r['state'], None if 'since' not in r else round(r['since'] - T0, 3)) for r in result['seats']}


def check(result):
    """接口约定里的形状：多一个少一个都不行。"""
    json.dumps(result, allow_nan=False)
    assert set(result) <= {'v', 'state', 'phase', 'round', 'rounds', 'began', 'since', 'seen', 'seats', 'ahead', 'verify', 'failed',
                           'wrapping', 'resume'}
    assert result['v'] == 1 and result['state'] in STATES
    assert result['phase'] in ('ask', 'open', 'cross', 'summary', 'verify', None)
    names = [r['seat'] for r in result['seats']]
    assert len(names) == len(set(names)) and set(names) <= {'a', 'b', 'c', 'mod', 'answer', 'ask'}
    for row in result['seats']:
        assert row['state'] in SEAT_STATES and row['role'] in ('seat', 'mod', 'answer', 'ask') and row['id']
        assert 'doing' not in row or row['state'] == 'write' and result['state'] == 'running'
        assert 'what' not in row or row['doing'] and row['what']
        assert row['state'] != 'wait' or not {'since', 'seen'} & set(row)
        assert row.get('stance') in (None, 'pro', 'con', 'neutral')
        assert row.get('seen', 9e9) >= row.get('since', 0)
    if result['state'] == 'queued':
        assert all(r['state'] == 'wait' for r in result['seats']) and result['phase'] is None
    else:
        assert 'ahead' not in result
    if result['state'] == 'starting':
        assert any(r['state'] == 'start' for r in result['seats']) and not any(r['state'] == 'write' for r in result['seats'])
    if result['phase'] == 'cross':
        assert result['round'] >= 1
    assert ('verify' in result) <= (result['phase'] == 'verify')
    assert set(result.get('failed', [])) == {r['id'] for r in result['seats'] if r['state'] == 'fail'} | set(result.get('failed', []))
    if 'resume' in result:
        assert result['state'] in ('error', 'interrupted', 'stopped') and set(result['resume']) == {'phase', 'round', 'saved'}


# ---------------------------------------------------------------- states.json

def picture(state):
    """只比 now 和 Muse 部分：编号、日期文字随时区变。"""
    live = state['live']['jobs']
    return ([(row.get('now'), live.get(row['id'], {}).get('now')) for row in state['jobs']], len(live),
            state['guests'], [r['id'] for r in state['returns']], state['name'])


@pytest.mark.parametrize('key', list(G.STATES))
def test_examples_come_from_the_real_code(key):
    """真的运行器再跑一遍这种状态，和存下来的 states.json 一致。改了 job_now 就重新生成，并告诉用它的人。"""
    fresh = G.scene(C, key, Path(C.HOME).parent / f'now-{key}' / 'app')
    assert picture(fresh) == picture(SAVED['states'][key])


def test_examples_are_complete_and_well_formed():
    assert SAVED['v'] == 1 and set(SAVED['states']) == set(G.STATES)
    wanted = {'queued', 'askRun', 'askQuiet', 'open1', 'cross1', 'cross3', 'sum', 'verify', 'askDone', 'debDone', 'askErr', 'quotaOut',
              'debPartial', 'interrupted', 'unknown', 'unreadable', 'agStart', 'agMissing', 'agOff', 'museWait', 'museLate', 'museBack',
              'offline', 'liveDown', 'many', 'topicRun', 'queuedOnly'}
    assert wanted <= set(SAVED['states'])
    found = set()
    for key, state in SAVED['states'].items():
        assert state['name']
        for row in state['jobs'] + list(state['live']['jobs'].values()):
            check(row['now'])
            found.add(row['now']['state'])
            for event in row.get('flow', []):
                if key != 'legacy' and event['k'] in ('assign', 'statement', 'error'):
                    assert event.get('seat') in ('a', 'b', 'c', 'mod', 'answer'), (key, event)
        for live in state['live']['jobs'].values():
            assert 'seen' not in live   # 内部字段不外传
    assert found == set(STATES)


# ---------------------------------------------------------------- 规则

def test_a_new_round_restarts_every_seat():
    first = [sent('a', 0, 'claude'), sent('b', 0, 'codex'), ev('statement', 'a', 10), ev('statement', 'b', 20, 'codex')]
    status = running(phase_at=T0, attempt_at=T0, flow=first)
    result = now(debate(), status)
    assert (result['phase'], result['round'], result['since']) == ('open', 0, T0)
    assert seats(result) == {'a': ('done', 10), 'b': ('done', 20), 'mod': ('wait', None)}
    second = [*first, sent('a', 21, 'claude'), sent('b', 21, 'codex')]
    # 活已经派出去，status.json 还没来得及写新一轮
    result = now(debate(), dict(status, flow=second))
    assert (result['phase'], result['round'], result['since']) == ('cross', 1, T0 + 21)
    assert seats(result) == {'a': ('write', 21), 'b': ('write', 21), 'mod': ('wait', None)}
    result = now(debate(), running(number=1, phase_at=T0 + 21.02, attempt_at=T0, flow=[*second, ev('statement', 'b', 40, 'codex')]))
    assert (result['round'], seats(result)['b'], seats(result)['a']) == (1, ('done', 40), ('write', 21))


def test_retry_only_waits_for_the_missing_seat():
    old = [sent('a', 0, 'claude'), sent('b', 0, 'codex'), ev('statement', 'a', 10), ev('error', 'b', 20, 'codex')]
    status = running('partial', partial_round=0, attempt_at=T0 + 100, flow=old)
    # 刚按下重试，还没派活：没答上的那一席不能显示在写，也不能还显示出错
    assert seats(now(debate(), status)) == {'a': ('done', 10), 'b': ('wait', None), 'mod': ('wait', None)}
    result = now(debate(), running(attempt_at=T0 + 100, phase_at=T0 + 101, flow=[*old, sent('b', 101, 'codex')]))
    assert seats(result) == {'a': ('done', 10), 'b': ('write', 101), 'mod': ('wait', None)}
    assert result['since'] == T0 + 101 and 'failed' not in result


def test_one_member_in_two_seats():
    job = debate(a={'engine': 'codex'}, b={'engine': 'claude'}, c={'engine': 'codex'}, moderator={'engine': 'codex'})
    batch = [sent('a', 0, 'codex'), sent('b', 0, 'claude'), sent('c', 0, 'codex')]
    status = running(phase_at=T0, attempt_at=T0, flow=[*batch, ev('statement', 'c', 9, 'codex')])
    assert seats(now(job, status)) == {'a': ('write', 0), 'b': ('write', 0), 'c': ('done', 9), 'mod': ('wait', None)}
    # 旧流水没有席位：同一位成员的第一份算前面那席，不编造
    old = [dict((k, v) for k, v in e.items() if k != 'seat') for e in status['flow']]
    assert seats(now(job, running(flow=old))) == {'a': ('done', 9), 'b': ('write', 0), 'c': ('write', 0), 'mod': ('wait', None)}


def test_one_seat_can_fail_while_others_write():
    flow = [sent('a', 0, 'claude'), sent('b', 0, 'codex'), ev('error', 'a', 5)]
    result = now(debate(), running(phase_at=T0, attempt_at=T0, flow=flow))
    assert seats(result) == {'a': ('fail', 5), 'b': ('write', 0), 'mod': ('wait', None)}
    assert result['failed'] == ['claude'] and result['state'] == 'running'


def test_the_moderator_can_be_replaced():
    flow = [sent('a', 0, 'claude'), sent('b', 0, 'codex'), ev('statement', 'a', 10), ev('statement', 'b', 20, 'codex')]
    status = running('summary', None, phase_at=T0 + 20, attempt_at=T0, rounds_used=0, flow=flow)
    result = now(debate(), status)
    assert (result['phase'], result['since'], seats(result)['mod']) == ('summary', T0 + 20, ('write', 20))
    assert seats(result)['a'] == ('wait', None)
    broken = [*flow, ev('error', 'mod', 50, 'antigravity', 'user')]
    result = now(debate(), dict(status, flow=broken, moderator_used={'engine': 'codex'}))
    assert result['failed'] == ['antigravity']
    assert result['seats'][-1] == {'seat': 'mod', 'id': 'codex', 'role': 'mod', 'state': 'write', 'since': T0 + 50, 'seen': T0 + 50}
    done = [*broken, ev('summary', 'mod', 80, 'codex', 'user')]
    result = now(debate(), {'state': 'done', 'result_at': T0 + 81, 'rounds_used': 0, 'moderator_used': {'engine': 'codex'}, 'flow': done})
    assert (result['seats'][-1]['id'], result['seats'][-1]['state'], result['seats'][-1]['since']) == ('codex', 'done', T0 + 80)
    # 三位都没总结成：辩论照样完成，但主持那一席是失败
    lost = [*flow, *(ev('error', 'mod', 50 + i, e, 'user') for i, e in enumerate(('antigravity', 'claude', 'codex')))]
    result = now(debate(), {'state': 'done', 'result_at': T0 + 81, 'moderator_used': None, 'flow': lost})
    assert result['state'] == 'done' and result['seats'][-1]['state'] == 'fail'


def test_summary_and_verify_say_how_many_rounds_really_ran():
    job = debate(rounds=4)
    result = now(job, running('summary', None, phase_at=T0 + 90, rounds_used=1))
    assert (result['round'], result['rounds']) == (1, 4)
    assert 'round' not in now(job, {'state': 'done', 'result_at': T0 + 99})   # 旧记录没写，不猜
    status = running('verify', None, phase_at=T0 + 90, rounds_used=1, updated=stamp(T0 + 120))
    status['progress_detail'].update(done=3, total=9)
    result = now(job, status)
    assert (result['verify'], result['phase'], result['seen']) == ([3, 9], 'verify', T0 + 120)
    assert {r['state'] for r in result['seats']} == {'wait'}


def test_starting_antigravity_only_holds_its_own_seat():
    job = debate(a={'engine': 'antigravity'}, moderator={'engine': 'claude'})
    flow = [sent('a', 0, 'antigravity'), sent('b', 0, 'codex')]
    status = running(phase_at=T0, attempt_at=T0, flow=flow, ag_starting=True, ag_start_at=T0 + 1)
    result = now(job, status)
    assert (result['state'], seats(result)['a'], seats(result)['b']) == ('running', ('start', 1), ('write', 0))
    result = now(ask(target={'engine': 'antigravity'}), {'state': 'running', 'ag_starting': True, 'ag_start_at': T0 + 1})
    assert (result['state'], seats(result)['answer']) == ('starting', ('start', 1))
    # 别的成员不受影响：Antigravity 在启动时，Claude 的单问不会显示在启动
    result = now(ask(), {'state': 'running', 'ag_starting': True, 'ag_start_at': T0 + 1})
    assert result['state'] == 'running' and seats(result)['answer'][0] == 'write'


def test_queued_ended_and_unfinished_questions():
    result = now(ask(origin={'app': 'Codex', 'id': 'w', 'title': 'w', 'v': 2}), {'state': 'queued', 'queue': {'ahead': 2}})
    assert (result['state'], result['ahead'], result['phase'], seats(result)) == (
        'queued', 2, None, {'answer': ('wait', None), 'ask': ('wait', None)})
    asked = ev('ask', 'answer', 3, 'user', 'claude')
    result = now(ask(), {'state': 'running', 'flow': [asked]}, {'act': {'ask': {'k': 'read', 'l': 'a.md', 't': T0 + 590}},
                                                             'seen': {'ask': T0 + 588}, 'flow': [asked]})
    assert result['seats'] == [{'seat': 'answer', 'id': 'claude', 'role': 'answer', 'state': 'write', 'since': T0 + 3,
                                'seen': T0 + 588, 'doing': 'read', 'what': 'a.md'}]
    assert result['seen'] == T0 + 588
    # 出错只算在真的收到问题的那一位头上
    end = {'state': 'error', 'result_at': T0 + 9}
    assert now(ask(), dict(end, flow=[asked, ev('error', 'answer', 9, 'claude', 'user')]))['failed'] == ['claude']
    assert 'failed' not in now(ask(), dict(end, flow=[ev('error', None, 9, 'claude', 'user')]))
    assert now(ask(), dict(end, start_error_code='missing'))['failed'] == ['claude']
    result = now(ask(), {'state': 'running', 'stale_reason': 'exited', 'flow': [asked]})
    assert (result['state'], result['since'], seats(result)['answer']) == ('interrupted', T0 + 3, ('write', 3))
    assert now(ask(), {'state': 'running', 'stale_reason': 'timeout', 'flow': [asked]})['state'] == 'unknown'


def test_stances_and_wrapping():
    flow = [sent('a', 0, 'claude'), sent('b', 0, 'codex')]
    job = debate(stances={'a': 'pro', 'b': 'nonsense', 'mod': 'con'})
    result = now(job, running(phase_at=T0, attempt_at=T0, flow=flow, wrapup='x'))
    assert result['wrapping'] is True
    assert [r.get('stance') for r in result['seats']] == ['pro', None, None]
    assert 'wrapping' not in now(job, running('summary', None, wrapup='x'))
    assert 'wrapping' not in now(job, {'state': 'error', 'wrapup': 'x'})


def test_a_clock_set_back_does_not_erase_what_happened():
    flow = [sent('a', 1, 'claude'), sent('b', 1, 'codex'), ev('statement', 'a', 20)]
    st = running(flow=flow, attempt_at=T0, phase_at=T0 + 1)
    expected = seats(now(debate(), st, after=30))
    assert expected['a'] == ('done', 20) and expected['b'] == ('write', 1)
    back = now(debate(), st, after=-60)               # 校时把钟拨回一分半
    assert seats(back) == expected and back['began'] == T0
    assert seats(now(debate(), st, after=-90000))['b'] == ('wait', None)   # 差一天以上是坏数据


def test_sending_the_round_and_writing_its_phase_in_the_same_millisecond():
    """派活和写阶段只差几十微秒：不能因为取整把这一轮说成下一轮。真的已经派了下一轮时，照常先报下一轮。"""
    wrong = []
    for i in range(2000):
        at = 1 + i * .0137133                     # 落在毫秒里的各个位置
        flow = [sent('a', at, 'claude'), sent('b', at + .000009, 'codex')]
        st = running(number=1, flow=flow, attempt_at=T0, phase_at=T0 + at + .000024)
        wrong += [at] * (now(debate(), st, after=60)['round'] != 1)
    assert not wrong
    ahead = [*flow, ev('statement', 'a', 40), ev('statement', 'b', 41, 'codex'), sent('a', 41.02, 'claude'), sent('b', 41.02, 'codex')]
    assert now(debate(rounds=3), dict(st, flow=ahead), after=60)['round'] == 2


def test_missing_and_broken_data_never_raise():
    """缺文件、旧格式、随便什么坏数据：给 unknown 或少写字段，不报错，也不会写出 NaN。"""
    for job, status, live in ((None, None, None), ({}, {}, {}), ([], 'x', 3), (ask(), None, None), (debate(), {}, None),
                              (debate(), {'state': 'running', 'stale_reason': 'unreadable'}, None), ({'kind': 'topic'}, {'state': 'done'}, None)):
        result = now(job, status, live)
        assert result['state'] in ('unknown', 'done')
    rnd = random.Random(412)
    junk = [None, True, False, 0, 1, -1, 2.5, 1e308, float('nan'), float('inf'), T0, T0 + 5, 9e18, '', 'a', 'mod', 'codex', 'claude',
            'antigravity', 'running', 'done', 'error', 'round', 'verify', 'summary', 'partial', '2026-01-01 00:00:00', '9999-99-99', [], {},
            [1], {'a': 1}, [[]], '甲', '\ud800']
    keys = dict(job=['kind', 'created_ns', 'created', 'rounds', 'a', 'b', 'c', 'moderator', 'target', 'origin', 'stances', 'source', 'from'],
                status=['state', 'stale_reason', 'ag_starting', 'ag_start_at', 'attempt_at', 'phase_at', 'rounds_used', 'partial_round',
                        'progress_detail', 'moderator_used', 'queue', 'result_at', 'finished', 'updated', 'started', 'flow', 'seat_errors',
                        'wrapup', 'start_error_code', 'partial_offset'],
                live=['act', 'seen', 'flow', 'seats'],
                event=['k', 't', 'from', 'to', 'seat', 'id', 'l'], detail=['stage', 'round', 'done', 'total'])

    def value(depth=0):
        roll = rnd.random()
        if depth < 3 and roll < .2:
            return {k: value(depth + 1) for k in rnd.sample(['engine', 'a', 'ask', 'ahead', 'k', 't', 'l', 'seat', 'round', 'mod'], 4)}
        if depth < 3 and roll < .3:
            return [value(depth + 1) for _ in range(rnd.randrange(4))]
        return rnd.choice(junk)

    def event():
        base = ev(rnd.choice(['assign', 'statement', 'error', 'summary', 'ask', 'answer']), rnd.choice(['a', 'b', 'mod', None, 'answer']),
                  rnd.randrange(600), rnd.choice(['claude', 'codex']), rnd.choice(['claude', 'codex', 'user']))
        if rnd.random() < .3:
            base[rnd.choice(keys['event'])] = value()
        return base
    for _ in range(4000):
        job = rnd.choice([ask, debate])()
        status = rnd.choice([running(rnd.choice(['round', 'partial', 'summary', 'verify']), rnd.choice([0, 1, 2, None])),
                             {'state': rnd.choice(list(C.STATE_ZH))}])
        live = {'act': {'a': {'k': 'read', 'l': 'x', 't': T0 + 590}}, 'seen': {'a': T0 + 580}, 'flow': [event() for _ in range(rnd.randrange(8))]}
        status['flow'] = [event() for _ in range(rnd.randrange(8))]
        for target, names in ((job, keys['job']), (status, keys['status']), (live, keys['live'])):
            for name in rnd.sample(names, rnd.randrange(4)):
                target[name] = value()
        if isinstance(status.get('progress_detail'), dict) and rnd.random() < .3:
            status['progress_detail'][rnd.choice(keys['detail'])] = value()
        now(job, status, live)


# ---------------------------------------------------------------- 进入 面板数据.js 和 /api/live

class NowPathTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()

    def rows(self):
        C.write_panel()
        text = Path(C.PANEL_DATA).read_text(encoding='utf-8')
        return {j['id']: j for j in json.loads(text.split('=', 1)[1].strip().rstrip(';'))['jobs']}

    def start(self, name, **kw):
        d = self.records / self.record(name, state='running', **kw)
        C.wjson(d / 'status.json', {'state': 'running', 'started': stamp(time.time()), 'updated': stamp(time.time())})
        writer = C.LiveWriter(str(d), {'ask': 'codex'})
        self.addCleanup(writer.finish)
        return d, writer

    def test_seen_only_moves_on_real_events(self):
        clock = [100.0]
        d = self.records / self.record('q', state='running')
        writer = C.LiveWriter(str(d), {'ask': 'codex'}, clock=lambda: clock[0])
        person = type('P', (), {'engine': 'codex'})()
        with patch.object(C.threading, 'Timer'), patch.object(C.time, 'time', side_effect=lambda: T0 + clock[0]):
            writer.bind('ask', person)
            writer.flow('ask', 'user', 'codex', 'x', 'answer')
            seen = lambda: C.job_now(C.rjson(d / 'job.json'), {'state': 'running'}, C.rjson(d / 'live.json'))['seats'][0]['seen'] - T0
            writer._flush()
            self.assertEqual(seen(), 100)
            clock[0] = 220
            writer._flush()   # 每 30 秒自动续期：程序还在，但没有新动静
            self.assertEqual(C.rjson(d / 'live.json')['act']['ask']['t'], T0 + 220)
            self.assertEqual(seen(), 100)
            clock[0] = 230
            person.on_line({'type': 'turn.started'})   # 没有改变活动的事件也算动静；静了很久又有动静就马上写盘
            self.assertEqual(seen(), 230)
            clock[0] = 231
            person.on_line({'type': 'turn.started'})
            self.assertEqual(seen(), 230)   # 平时 15 秒内写一次
            self.assertEqual(writer.due, 245)
            clock[0] = 245
            writer._flush()
            self.assertEqual(seen(), 231)
            writer.closed = True

    def test_only_real_changes_rewrite_the_panel_data(self):
        d, writer = self.start('q')
        person = type('P', (), {'engine': 'codex'})()
        writer.bind('ask', person)
        writer.flow('ask', 'user', 'codex', 'x', 'answer')
        writer._flush()
        self.assertEqual(self.rows()['q']['now']['seats'][0]['state'], 'write')
        before = Path(C.PANEL_DATA).read_bytes()
        for query in ('一', '带 "引号" 和 \\ 反斜杠'):
            person.on_line({'type': 'item.started', 'item': {'id': query, 'type': 'web_search', 'query': query}})
            writer.data['seen']['ask'] += 7
            writer.last = float('-inf')
            writer._flush()
            self.assertEqual(C.live_snapshot()['jobs']['q']['now']['seats'][0]['doing'], 'search')
            C.write_panel()
            self.assertEqual(Path(C.PANEL_DATA).read_bytes(), before)
        with patch.object(C, 'refresh'):
            C.set_status(str(d), state='running', ag_starting=False, flow=writer.flows(), wrapup='x', progress='换了一句')
        self.assertEqual(self.rows()['q']['progress'], '换了一句')
        self.assertNotEqual(Path(C.PANEL_DATA).read_bytes(), before)

    def test_now_is_kept_for_a_day_after_the_end(self):
        hour = 3600
        for name, age, state in (('fresh', 23 * hour, 'done'), ('old', 25 * hour, 'done'), ('failed', 2 * hour, 'error'),
                                 ('stopped', 2 * hour, 'stopped')):
            self.record(name, stamp(time.time() - age), state=state)
            path = self.records / name / 'status.json'
            C.wjson(path, dict(C.rjson(path), finished=stamp(time.time() - age)))
        self.assertEqual({k for k, v in self.rows().items() if 'now' in v}, {'fresh', 'failed', 'stopped'})
        with patch.object(C.time, 'time', return_value=time.time() + 2 * hour):   # 摘要在缓存里，也要过期
            self.assertEqual({k for k, v in self.rows().items() if 'now' in v}, {'failed', 'stopped'})

    def test_waiting_and_dead_jobs_reach_the_live_endpoint(self):
        self.record('waiting', state='queued')
        path = self.records / 'waiting' / 'status.json'
        C.wjson(path, dict(C.rjson(path), queue={'ahead': 3}))
        live = C.live_snapshot()['jobs']['waiting']
        self.assertEqual((live['now']['state'], live['now']['ahead'], live['seats'], live['act']), ('queued', 3, {}, {}))
        d, writer = self.start('dying')
        writer.flow('ask', 'user', 'codex', 'x', 'answer')
        writer._flush()
        status = C.rjson(d / 'status.json')
        C.wjson(d / 'status.json', dict(status, pid=123, pid_birth='1', updated=stamp(time.time() - 700)))
        with patch.object(C, 'pid_alive', return_value=True), patch.object(C, 'pid_birth', return_value='1'):
            self.assertEqual(C.live_snapshot()['jobs']['dying']['now']['state'], 'running')
        start = time.time()
        with patch.object(C, 'pid_alive', return_value=False):   # 进程突然没了：马上变成中断，再带 20 秒
            self.assertEqual(C.live_snapshot()['jobs']['dying']['now']['state'], 'interrupted')
            for later, there in ((15, True), (21, False), (22, False)):
                with patch.object(C.time, 'time', return_value=start + later):
                    self.assertEqual('dying' in C.live_snapshot()['jobs'], there, later)

    def test_broken_files_only_lose_their_own_now(self):
        for name in ('good', 'nojob', 'badlive'):
            d, writer = self.start(name)
            writer._flush()
        (self.records / 'nojob' / 'job.json').write_text('{', encoding='utf-8')
        (self.records / 'badlive' / 'live.json').write_text('{', encoding='utf-8')
        jobs = C.live_snapshot()['jobs']
        self.assertEqual(jobs['good']['now']['state'], 'running')
        self.assertNotIn('badlive', jobs)
        self.assertEqual(jobs.get('nojob', {}).get('now', {}).get('seats', []), [])
        rows = self.rows()
        self.assertEqual(rows['badlive']['now']['state'], 'running')
