"""额度刷新只在后台：写面板、提问、runner 启动路径上，额度服务挂住也不能让任何一步多等。"""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council as C


def panel_data():
    text = Path(C.PANEL_DATA).read_text(encoding='utf-8')
    return json.loads(text.split(' = ', 1)[1].rstrip(';\n'))


class QuotaRefreshTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='council-quota-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ('会商记录', '话题', 'workspace'):
            (self.root / name).mkdir()
        self.gate, self.entered = threading.Event(), threading.Event()
        self.calls = {'hub': 0, 'rpc': 0, 'codex': 0, 'claude': 0}
        self.hub_error = None
        self.weekly = [0.2]
        p = patch.multiple(
            C, HOME=str(self.root), CFG_PATH=str(self.root / 'config.json'), REC_DIR=str(self.root / '会商记录'),
            TOPIC_DIR=str(self.root / '话题'), WORK_DIR=str(self.root / 'workspace'), KEEP_FILE=str(self.root / 'keep.json'),
            PANEL_ON=True, PANEL_DATA=str(self.root / '面板数据.js'), PANEL_INDEX=str(self.root / '面板索引.js'),
            PANEL_STATS=str(self.root / '面板统计.js'), STATS_CACHE=str(self.root / 'workspace' / 'cache.json'),
            STATS_LOG=str(self.root / 'workspace' / 'stats.log'), SERVER_FILE=str(self.root / '面板服务.json'),
            PANEL_STATE=str(self.root / '面板状态.json'), REMOTE_FILE=str(self.root / '远程访问.json'),
            _IDX_LAST={}, _SUM_CACHE={}, _TXT_CACHE={}, _SEEN_CACHE={}, SEEN_MEMORY=[None], _PUBLISH_ERRORS={},
            ensure_taskbar=lambda: None, agents_list=lambda: [], detect_stale_clients=lambda: [],
            claude_logged_in=lambda: None, claude_plan_usage=lambda: None,
            ag_hub=self.fake_hub, ag_rpc=self.fake_rpc, codex_quota=self.fake_codex, claude_live_usage=self.fake_claude)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.drain)
        C._QUOTA.update(running=False, want=set(), force=set())

    def drain(self):
        """刷新线程清掉 running 之后还会补发一次面板：等线程真的结束，再撤掉替身、删临时目录。"""
        self.gate.set()
        deadline = time.time() + 10
        while time.time() < deadline:
            worker = next((t for t in threading.enumerate() if t.name == 'quota-refresh'), None)
            if not worker:
                break
            worker.join(0.2)

    def fake_hub(self):
        self.calls['hub'] += 1
        if self.hub_error:
            raise C.CouncilError(self.hub_error)
        return {'lsVersion': 'fixture'}

    def fake_rpc(self, method, body=None, hub=None, timeout=20):
        self.calls['rpc'] += 1
        self.entered.set()
        if not self.gate.wait(min(timeout, 30)):   # 本机服务挂住：一直不答，直到超时或测试放行
            raise C.CouncilError('timeout')
        if method == 'RetrieveUserQuotaSummary':
            return {'response': {'groups': [{'buckets': [
                {'bucketId': 'gemini-weekly', 'remainingFraction': self.weekly[0], 'resetTime': 'W'}]}]}}
        return {'clientModelConfigs': []}

    def fake_codex(self):
        self.calls['codex'] += 1
        return {'used': 10, 'resets_at': None, 'sampled_ts': time.time()}

    def fake_claude(self, force=False):
        self.calls['claude'] += 1
        info = {'ts': time.time(), 'checked': C.now(), 'five_hour': {'used': 5}}
        C.wjson(C.PANEL_STATE, dict(C.rjson(C.PANEL_STATE, {}), claude_live=info))
        return info

    def seed_old_reading(self):
        old = time.time() - 3600
        C.wjson(C.PANEL_STATE, {
            'ag_checked': 'old', 'ag_checked_ts': old, 'codex_checked_ts': old, 'codex_quota': {'used': 33},
            'antigravity': {'running': True, 'requested_model': C._ag_want(), 'weekly': 0.5, 'weekly_reset': 'old',
                            'samples': {k: {'at': 'old', 'stale': False, 'error': None} for k in ('weekly', 'five_hour', 'model')}},
            'claude_live': {'ts': old, 'five_hour': {'used': 1}}})

    def finish_refresh(self, limit=10):
        deadline = time.time() + limit
        while C._QUOTA['running'] and time.time() < deadline:
            time.sleep(0.02)
        self.assertFalse(C._QUOTA['running'])

    def test_write_panel_and_ask_never_wait_for_a_hung_quota_service(self):
        self.seed_old_reading()
        start = time.perf_counter()
        self.assertTrue(C.write_panel())
        first = panel_data()   # 刷新还没回来时发布的这一份：保留上一次的读数
        self.assertEqual((first['antigravity']['weekly'], first['codex_quota']), (0.5, {'used': 33}))
        d = C.create_ask_job('mock', 'while the quota service hangs')
        out = io.StringIO()
        with patch.object(C, 'cli_origin', return_value={}), contextlib.redirect_stdout(out):
            self.assertEqual(C.main(['ask', 'mock', 'whole command']), 0)
        elapsed = time.perf_counter() - start
        self.assertTrue(Path(d).is_dir())
        self.assertLess(elapsed, 1.2)
        self.assertTrue(self.entered.wait(3), 'the background refresh never started')
        self.assertEqual(panel_data()['antigravity']['weekly'], 0.5)   # 额度服务还挂着：面板照常发布，读数不丢
        # 刷新标志比文件发布先结束。等发布返回再读，避免 Windows 替换文件时抢读。
        published = threading.Event()
        publish = C._publish_script

        def observe_publish(path, text):
            ok = publish(path, text)
            if ok and path == C.PANEL_DATA:
                published.set()
            return ok

        with patch.object(C, '_publish_script', side_effect=observe_publish):
            self.gate.set()
            self.assertTrue(published.wait(5), 'the refreshed panel was never published')
        data = panel_data()
        self.assertEqual((data['antigravity']['weekly'], data['codex_quota']['used']), (0.2, 10))
        self.assertEqual(data['claude_live']['five_hour'], {'used': 5})

    def test_twenty_concurrent_writers_trigger_one_refresh(self):
        self.seed_old_reading()
        threads = [threading.Thread(target=C.write_panel) for _ in range(20)]
        start = time.perf_counter()
        [t.start() for t in threads]
        [t.join(5) for t in threads]
        self.assertLess(time.perf_counter() - start, 3)
        self.assertTrue(self.entered.wait(3))
        self.gate.set()
        self.finish_refresh()
        self.assertEqual((self.calls['hub'], self.calls['codex'], self.calls['claude']), (1, 1, 1))
        self.assertEqual(self.calls['rpc'], 2)   # 一次额度汇总 + 一次模型额度，各一份

    def test_failed_refresh_backs_off_and_keeps_the_last_reading(self):
        self.seed_old_reading()
        self.hub_error = 'Antigravity 没有打开'
        C.write_panel()
        self.finish_refresh()
        self.assertEqual(self.calls['hub'], 1)
        self.assertGreater(C.rjson(C.PANEL_STATE)['ag_next_ts'], time.time() + 60)
        for _ in range(3):
            C.write_panel()
        self.finish_refresh()
        self.assertEqual(self.calls['hub'], 1)   # 退避期内不再去撞
        self.assertEqual(panel_data()['antigravity']['weekly'], 0.5)   # 没打开也保留上一次读数
        self.hub_error = None
        self.gate.set()
        C.wjson(C.PANEL_STATE, dict(C.rjson(C.PANEL_STATE), ag_next_ts=0, ag_checked_ts=0))
        C.write_panel()
        self.finish_refresh()
        self.assertEqual(self.calls['hub'], 2)

    def test_another_process_holding_the_refresh_lock_means_no_second_refresh(self):
        self.seed_old_reading()
        with C.file_lock(C.PANEL_STATE + '.refresh.lock'):
            result = []
            t = threading.Thread(target=lambda: result.append(C._quota_pass({'ag', 'codex', 'claude'}, set())))
            t.start()
            t.join(5)
        self.assertEqual(result, [False])
        self.assertEqual(self.calls['hub'], 0)

    def test_open_panel_waits_at_most_two_seconds_then_opens_anyway(self):
        self.seed_old_reading()
        start = time.perf_counter()
        self.assertTrue(C.open_panel(False, serve=False))
        elapsed = time.perf_counter() - start
        self.assertTrue(self.entered.is_set())
        self.assertGreaterEqual(elapsed, 1.9)
        self.assertLess(elapsed, 4)
        self.gate.set()
        self.finish_refresh()

    def test_quick_cli_exit_is_not_held_by_the_refresh_thread(self):
        self.seed_old_reading()
        C.write_panel()
        self.assertTrue(self.entered.wait(3))
        worker = [t for t in threading.enumerate() if t.name == 'quota-refresh']
        self.assertTrue(worker and all(t.daemon for t in worker))


if __name__ == '__main__':
    unittest.main()
