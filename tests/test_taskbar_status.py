import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from _integration import integration
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget


@unittest.skipUnless(sys.platform == 'win32', '任务栏小窗使用 Windows 系统库')
class TaskbarStatusTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        patcher = patch.object(widget, 'REC_DIR', root.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        config = patch.object(widget.council, 'load_cfg', return_value={'limits': {'call_timeout_seconds': 1800}})
        config.start()
        self.addCleanup(config.stop)
        seen = patch.object(widget.council._real(), 'read_seen', return_value={'v': 1, 'since': 1.0, 'ids': {}})   # 不读真实的已读文件
        seen.start()
        self.addCleanup(seen.stop)
        self.bar = widget.Bar.__new__(widget.Bar)  # 使用状态逻辑，不创建窗口或后台线程
        self.bar.slot, self.bar.mode = True, 'auto'
        self.bar.preview_until, self.bar.hide_for_fullscreen = 0, False
        self.bar.tracked, self.bar.seen_info = {}, None
        self.bar.results, self.bar.done_set, self.bar.done_until, self.bar.toast = [], {}, 0.0, None
        self.bar.press, self.bar.idle_since = None, 0

    def title(self):
        """卡片和任务栏上的标题（第一行）。"""
        return self.bar.summary(1000)[0]

    def notice(self):
        """会商结束时旁边弹出的提示条。"""
        return (self.bar.toast or {}).get('text', '')

    def job(self, name, state, kind='ask', engine='claude'):
        return {'id': name, 'state': state, 'title': name, 'kind': kind, 'engines': [engine],
                'finished': '2026-01-01 03:00:00' if state in ('error', 'done') else None}

    def write_status(self, job, **fields):
        folder = self.root / job['id']
        folder.mkdir(exist_ok=True)
        st = dict(state=job['state'], updated=time.strftime('%Y-%m-%d %H:%M:%S'))
        (folder / 'status.json').write_text(json.dumps(st | fields), encoding='utf-8')

    def read(self, *jobs):
        states, running, ended = widget.stage({'jobs': jobs})
        self.bar.info = {'S': states, 'running': running, 'outcomes': ended, 'quota': {}, 'today': 0}
        return self.bar.wanted(1000)

    def test_disk_error_beats_old_success_and_outdated_index(self):
        active = self.job('当前任务', 'running')
        old = self.job('以前成功', 'done')
        self.write_status(active)
        self.read(active, old)
        self.write_status(active, state='error')
        _, engines = self.read(active, old)
        self.assertEqual(engines['claude'], 'error')
        self.assertEqual(self.title(), '当前任务')
        self.assertIn('出错', self.notice())
        self.assertEqual(self.bar.toast['tone'], 'bad')
        self.read(self.job('无关的新任务', 'done'), old)
        self.assertEqual(self.title(), '当前任务')

    def test_lost_runner_never_claims_success(self):
        active = self.job('断开的任务', 'running')
        self.write_status(active)
        self.read(active)
        self.write_status(active, pid=42)
        with patch.object(widget.council, 'pid_alive', return_value=False):
            _, engines = self.read(active, self.job('旧任务', 'done'))
        self.assertNotEqual(engines['claude'], 'done')
        self.assertIn('中断', self.notice())

    @integration
    def test_real_pid_liveness_uses_process_exit_not_exit_code(self):
        self.assertTrue(widget.council.pid_alive(os.getpid()))
        with subprocess.Popen([sys.executable, '-c', 'raise SystemExit(259)']) as child:
            self.assertEqual(child.wait(timeout=10), 259)
            self.assertFalse(widget.council.pid_alive(child.pid))

    def test_status_poll_reads_only_contained_status_without_recovery(self):
        job = self.job('atomic', 'queued')
        self.write_status(job, pid=42, runner_claimed=False)
        directory = self.root / job['id']
        (directory / 'terminal.json').write_text('{"state":"done"}', encoding='utf-8')
        before = {p.name: p.read_bytes() for p in directory.iterdir()}
        with (patch.object(widget.council, 'pid_alive', return_value=False),
              patch.object(widget.council, 'read_job_status', side_effect=AssertionError),
              patch.object(widget.council, 'rjson', wraps=widget.council.rjson) as read):
            self.assertEqual(widget.current_job(job)['state'], 'error')  # runner 在认领前退出
        self.assertEqual({Path(c.args[0]).name for c in read.call_args_list}, {'status.json', 'terminal.json'})
        self.assertEqual(before, {p.name: p.read_bytes() for p in directory.iterdir()})

    def test_fallback_result_has_its_attempt_version_and_reused_pid_is_interrupted(self):
        job = self.job('attempt', 'running')
        self.write_status(job, pid=42, pid_birth=100)
        directory = self.root / job['id']
        with patch.object(widget.council, 'pid_alive', return_value=True), patch.object(widget.council, 'pid_birth', return_value=200):
            self.assertEqual(widget.current_job(job)['state'], 'interrupted')
            (directory / 'terminal.json').write_text('{"state":"done","attempt_id":"second"}')
            (directory / 'answer.md').write_text('fixture')
            result = widget.current_job(job)
            self.assertEqual((result['state'], result['result_version']), ('done', 'done:second'))

    def test_final_record_and_file_paths_must_each_be_contained(self):
        job = self.job('linked', 'running')
        root = str(self.root)
        folder = os.path.join(root, job['id'])
        target = os.path.join(folder, 'status.json')
        outside = root + '-neighbor'
        for redirected in (folder, target):
            with (self.subTest(redirected=redirected), patch.object(widget.os.path, 'realpath',
                  side_effect=lambda p: outside if p == redirected else p), patch.object(widget, 'read_json') as read):
                self.assertEqual(widget.current_job(job)['state'], 'unknown')
                read.assert_not_called()

    def test_preview_normalizes_stale_summaries_without_reading_disk(self):
        with patch.object(widget, 'PREVIEW', True), patch.object(widget, 'record_json', side_effect=AssertionError):
            for reason, expected in (('exited', 'interrupted'), ('timeout', 'unknown'), ('unreadable', 'unknown')):
                job = dict(self.job('offline', 'running'), stale_reason=reason)
                self.assertEqual(widget.current_job(job)['state'], expected)
                self.assertFalse(widget.stage({'jobs': [job]})[1])

    def test_new_widget_reads_exited_runner_from_uncorrected_preview_summary(self):
        import 设计预览 as preview
        job = dict(self.job('stopped-runner', 'running', kind='debate'), moderator_engine='claude')
        summary = self.root / '面板数据.js'
        raw = 'window.COUNCIL_DATA=' + json.dumps({'jobs': [job], 'agents': [{'id': 'codex'}, {'id': 'claude'}]})
        summary.write_text(raw, encoding='utf-8')
        directory = self.root / '会商记录' / job['id']
        directory.mkdir(parents=True)
        status = dict(state='running', updated=time.strftime('%Y-%m-%d %H:%M:%S'), pid=42,
                      moderator_used={'engine': 'codex', 'label': 'Codex'})
        (directory / 'status.json').write_text(json.dumps(status), encoding='utf-8')
        with (patch.object(widget.council._real(), 'pid_alive', return_value=False),
              patch.object(preview, 'LIVE', self.root), patch.object(widget.council._real(), 'SEEN_MEMORY', [None]),
              patch.object(widget, 'PREVIEW', True), patch.object(widget, 'record_json', side_effect=AssertionError),
              preview.create_server(0) as server, patch.dict(os.environ, COUNCIL_PREVIEW_PORT=str(server.server_port))):
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                self.bar.poll_data(time.time())
            finally:
                server.shutdown()
                thread.join()
        self.assertTrue(self.bar.info['preview_http'])
        self.assertFalse(self.bar.info['running'])
        result = self.bar.info['outcomes'][job['id']]
        self.assertEqual((result['state'], result['stale_reason'], result['moderator_engine']),
                         ('interrupted', 'exited', 'codex'))
        self.assertEqual(summary.read_text(encoding='utf-8'), raw)

    def test_empty_and_long_history_open_only_candidate_live_files_per_minute(self):
        start = round(time.time())
        recent = self.job('recent', 'done')
        recent['finished'] = start
        for count in (0, 300):
            outcomes = {str(i): dict(self.job(str(i), 'done'), finished=start - 3600) for i in range(count)}
            for name in outcomes:
                (self.root / name).mkdir(exist_ok=True)
            for active in (False, True):
                with self.subTest(history=count, active=active):
                    info = {'running': [self.job('running', 'running')] if active else [],
                            'outcomes': dict(outcomes, recent=recent) if active else outcomes}
                    cache = {}
                    if active:
                        for name in ('running', 'recent'):
                            folder = self.root / name
                            folder.mkdir(exist_ok=True)
                            (folder / 'live.json').write_text(json.dumps(dict(id=name, v=1, seats={}, act={}, flow=[])))
                    with (patch('builtins.open', wraps=open) as opened,
                          patch.object(widget.os, 'scandir', wraps=os.scandir) as scan,
                          patch.object(widget.council, 'live_snapshot', side_effect=AssertionError)):
                        for elapsed in range(0, 60, int(widget.poll_interval(info))):
                            widget.read_live(info, start + elapsed, cache)
                    self.assertEqual(scan.call_count, 8)
                    ids = [Path(c.args[0]).parent.name for c in opened.call_args_list]
                    self.assertEqual(ids.count('running'), 60 if active else 0)
                    self.assertEqual(ids.count('recent'), 21 if active else 0)
                    self.assertEqual(len(ids), 81 if active else 0)

    def test_idle_discovers_new_topic_then_drops_it_after_twenty_seconds(self):
        info, cache = {}, {}
        start = int(time.time())
        self.assertFalse(widget.read_live(info, start, cache))
        folder = self.root / 'topic-new'
        folder.mkdir()
        (folder / 'live.json').write_text(json.dumps(dict(id=folder.name, v=1, t=start+1, seats={}, act={}, flow=[])))
        os.utime(folder, (start+1, start+1))
        self.assertIn(folder.name, widget.read_live(info, start+8, cache))
        self.assertNotIn(folder.name, widget.read_live(info, start+24, cache))

    def test_reused_topic_with_stale_directory_listing_is_still_discovered(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        topic = self.root / 'topic-reused'
        topic.mkdir()
        now = time.time()
        (topic / 'live.json').write_text(json.dumps({
            'id': topic.name, 'v': 1, 'seats': {}, 'act': {}, 'flow': [], 't': now
        }), encoding='utf-8')
        os.utime(topic, (now, now))
        entry = SimpleNamespace(name=topic.name, path=str(topic),
                                stat=lambda **kw: SimpleNamespace(st_mtime=now - 3600))
        with patch.object(widget.os, 'scandir', return_value=nullcontext([entry])):
            self.assertIn(topic.name, widget.read_live({}, now))

    def test_poll_recovers_after_reader_council_error(self):
        self.bar.info = {'S': {}, 'running': [], 'outcomes': {}, 'live': {'same': {}}, 'read_at': 1000}
        with patch.object(widget, 'read_panel_source', side_effect=widget.council.CouncilError('invalid')):
            self.bar.poll_data(1001, refresh=True)
            self.assertFalse(self.bar.info.get('data_error'))      # 一次失败不算故障
            self.bar.poll_data(1001.5, refresh=True)
            self.bar.poll_data(1002, refresh=True)
        self.assertTrue(self.bar.info['data_error'])
        self.assertEqual(self.bar.info['read_at'], 1000)
        self.assertEqual(self.bar.refreshed_at, 0)
        with (patch.object(widget, 'read_panel_source', return_value=({'jobs': []}, False)),
              patch.object(widget, 'read_live', return_value={})):
            self.bar.poll_data(1003, refresh=True)
        self.assertFalse(self.bar.info.get('data_error'))
        self.assertEqual(self.bar.refreshed_at, 1003)

    def test_terminal_file_overrules_a_stale_index(self):
        job = dict(self.job('缓存中断', 'running'), stale=True, stale_reason='exited')
        self.write_status(job, state='done')
        self.assertEqual(widget.current_job(job)['state'], 'done')

    def test_legacy_stale_reason_and_new_progress(self):
        job = dict(self.job('旧摘要', 'running'), stale_reason='timeout', updated='2026-01-01 03:00:00')
        self.write_status(job, updated=job['updated'])
        self.assertEqual(widget.current_job(job)['state'], 'unknown')
        self.write_status(job)
        self.assertEqual(widget.current_job(job)['state'], 'running')

    def test_unreadable_stale_job_is_unknown(self):
        job = dict(self.job('缺状态文件', 'running'), stale=True, stale_reason='exited')
        self.assertEqual(widget.current_job(job)['state'], 'unknown')
        folder = self.root / job['id']
        folder.mkdir()
        for invalid in ('{', 'null', '[]', '{}'):
            with self.subTest(invalid=invalid):
                (folder / 'status.json').write_text(invalid, encoding='utf-8')
                self.assertEqual(widget.current_job(job)['state'], 'unknown')

    def test_runner_can_finish_between_read_and_exit_check(self):
        job = self.job('退出时已有结果', 'running')
        self.write_status(job, pid=42)

        def finished(_):
            self.write_status(job, state='done')
            return False
        with patch.object(widget.council, 'pid_alive', side_effect=finished):
            self.assertEqual(widget.current_job(job)['state'], 'done')

    def test_missing_result_preserves_uncertainty(self):
        active = self.job('随后移除', 'running')
        self.write_status(active)
        self.read(active)
        self.read(self.job('旧任务', 'done'))
        self.assertIn(widget.result_word('unknown'), self.notice())
        _, engines = self.read(self.job('随后移除', 'done'))
        self.assertTrue(self.notice().startswith('会商完成'), self.notice())   # 后来读到回执，纠正过来
        self.assertEqual(engines['claude'], 'done')

    def test_history_alone_does_not_show_a_notice(self):
        show, _ = self.read(self.job('上次的错误', 'error'))
        self.assertTrue(show)
        self.assertIsNone(self.bar.toast)
        self.assertEqual(self.bar.user_unread_ids(), ('上次的错误',))

    def test_mixed_results_keep_error_visible_until_dismissed(self):
        first = self.job('先出错', 'running')
        second = self.job('后完成', 'running', engine='codex')
        for job in (first, second):
            self.write_status(job)
        self.read(first, second)
        failed = self.job('先出错', 'error')
        self.read(failed, second)
        _, engines = self.read(failed, self.job('后完成', 'done', engine='codex'))
        self.assertIn('出错', self.notice())
        self.assertIn('共 2 项', self.notice())
        self.assertEqual(engines['claude'], 'error')
        self.assertEqual(engines['codex'], 'done')
        self.bar.dismiss()
        self.assertTrue(self.read(failed)[0])
        self.assertEqual(self.bar.user_unread_ids(), (failed['id'],))
        widget.council.read_seen.return_value = {'since': 1, 'ids': {failed['id']: {'version': widget.result_version(failed)}}}
        self.assertFalse(self.read(failed)[0])

    def test_toast_sits_beside_the_engine_that_finished_for_four_seconds(self):
        ask = self.job('单问', 'running', engine='codex')
        self.write_status(ask)
        self.read(ask)
        self.read(self.job('单问', 'done', engine='codex'))
        self.assertEqual(self.bar.toast['engine'], 'codex')             # 单问：贴在回答的那一家旁边
        self.assertEqual(self.bar.toast['status'], '会商完成')
        self.assertEqual(self.bar.toast['until'], 1000 + widget.TOAST_HOLD)
        self.assertEqual(widget.TOAST_HOLD, 4.0)
        debate =dict(self.job('辩论', 'running', kind='debate', engine='claude'), moderator_engine='antigravity')
        self.write_status(debate)
        self.read(debate)
        self.read(dict(debate, state='error'))
        self.assertEqual(self.bar.toast['engine'], 'system')            # 老记录缺少失败席位
        self.assertEqual(self.bar.toast['anchor'], 'antigravity')       # 提示仍贴在主持人旁边
        self.assertEqual(self.bar.toast['tone'], 'bad')

    def test_results_already_read_do_not_toast_and_a_read_toast_fades(self):
        job = self.job('已经读过', 'running')
        self.write_status(job)
        self.read(job)
        delivered_at = widget.parse_time(self.job('已经读过', 'done')['finished']) + 1
        widget.council.read_seen.return_value = {'v': 1, 'since': 1.0, 'ids': {'已经读过': {'t': delivered_at, 'by': 'ai'}}}
        show, _ = self.read(self.job('已经读过', 'done'))
        self.assertFalse(show)
        self.assertIsNone(self.bar.toast)
        fresh = self.job('新结果', 'running')
        self.write_status(fresh)
        widget.council.read_seen.return_value = {'v': 1, 'since': 1.0, 'ids': {}}
        self.read(fresh)
        self.read(self.job('新结果', 'done'))
        self.assertGreater(self.bar.toast['until'], 1001)
        widget.council.read_seen.return_value = {'v': 1, 'since': 1.0, 'ids': {'新结果': {'t': delivered_at, 'by': 'panel'}}}
        self.read(self.job('新结果', 'done'))
        self.assertLessEqual(self.bar.toast['until'], 1000)

    def test_queued_ask_and_debate_show_waiting(self):
        for kind in ('ask', 'debate'):
            with self.subTest(kind=kind):
                job = self.job(kind, 'queued', kind=kind)
                self.write_status(job)
                _, states = self.read(job)
                self.assertEqual(states['claude'], 'wait')
                self.assertIn('排队中', self.bar.summary(1000)[1])

    def test_queue_count_follows_disk_including_zero_and_running(self):
        job = self.job('queue-test', 'queued')
        for lang, words in [('zh', '排队中 · 前面还有 {} 个'), ('en', 'Queued · {} ahead'), ('ko', '대기 중 · 앞에 {}개')]:
            with patch.object(widget, 'LANG', lang):
                for ahead in (3, 1, 0):
                    self.write_status(job, queue={'ahead': ahead})
                    say = {}
                    states, tasks, _ = widget.stage({'jobs': [job]}, say)
                    self.assertEqual(states['claude'], 'wait')
                    self.assertEqual(say['claude'], words.format(ahead))
                    self.assertEqual(widget.job_line(tasks[0], 1000), say['claude'])
                    self.bar.info = {'S': states, 'running': tasks, 'say': say}
                    self.bar.activities = {}
                    self.assertEqual(self.bar.card_status(tasks, 1000, widget.THEMES['light'])[0], widget.tr('card.queued', n=1))
                    self.assertEqual(self.bar.strip_label('claude')[0], widget.tr('say.queued'))
                    self.assertEqual(self.bar.peek_runs('claude', states)[-1][1], say['claude'])
        panel_job = dict(job, asker='user', origin={'app': 'Codex'}, queue={'ahead': 0})
        self.assertEqual(widget.ask_parties(panel_job), ('user', 'claude'))
        self.assertEqual(widget.active_states([panel_job], ('codex', 'claude'), {}), {'codex': 'idle', 'claude': 'wait'})
        far = dict(job, id='later', queue={'ahead': 4})
        near = dict(job, queue={'ahead': 1})
        for order in ([far, near], [near, far]):
            say = {}
            widget.active_states(order, ('claude',), say)
            self.assertEqual(say['claude'], widget.queue_word(near))
        job['queue'] = {'ahead': 1}
        self.write_status(job, state='running')
        states, tasks, _ = widget.stage({'jobs': [job]})
        self.assertNotIn('queue', tasks[0])
        self.assertEqual(states['claude'], 'run')

    def test_only_the_asker_queues_and_the_target_keeps_its_other_work(self):
        queued = dict(self.job('next', 'queued'), asker='codex', queue={'ahead': 2})
        live = dict(self.job('active', 'running'), asker='user')
        for jobs, expected in (([queued], 'idle'), ([queued, live], 'run'), ([live, queued], 'run')):
            self.assertEqual(widget.active_states(jobs, widget.ENGINES, {}),
                             {'codex': 'wait', 'claude': expected, 'antigravity': 'idle'})
        stale_flow = [dict(k='ask', **{'from': 'codex', 'to': 'claude'})]
        user_question = dict(queued, asker='user', flow=stale_flow)
        self.assertEqual(widget.active_states([user_question], widget.ENGINES, {}),
                         {'codex': 'idle', 'claude': 'wait', 'antigravity': 'idle'})

    def test_asker_shows_the_running_wait_before_its_queued_question(self):
        running = dict(self.job('active', 'running'), asker='codex')
        queued = dict(self.job('next', 'queued'), asker='codex', queue={'ahead': 1})
        for jobs in ([running, queued], [queued, running]):
            say = {}
            states = widget.active_states(jobs, widget.ENGINES, say)
            self.assertEqual(states, {'codex': 'wait', 'claude': 'run', 'antigravity': 'idle'})
            self.assertEqual(say['codex'], widget.tr('say.wait_for', name=widget.name_of('claude')))
        say = {}
        widget.active_states([queued], widget.ENGINES, say)
        self.assertEqual(say['codex'], widget.queue_word(queued))

    def test_short_job_and_parallel_error_are_not_lost(self):
        self.read()
        long = self.job('long', 'running', engine='codex')
        self.write_status(long)
        _, states = self.read(long, self.job('short', 'error'))
        self.assertEqual(self.bar.toast['id'], 'short')
        self.assertEqual(states['codex'], 'run')
        self.assertEqual(states['claude'], 'error')
        self.read(long, self.job('short', 'error'))
        self.assertEqual([j['id'] for j in self.bar.results], ['short'])

    def test_results_queue_advances_to_the_other_reply(self):
        self.read()
        self.read(self.job('one', 'done'), self.job('two', 'done'))
        self.assertEqual(self.bar.toast['id'], 'one')
        self.bar.wanted(1005)
        self.assertEqual(self.bar.toast['id'], 'two')

    def test_partial_bad_jobs_and_failed_refresh_preserve_last_good_read(self):
        job = self.job('ok', 'done')
        with (patch.object(widget, 'read_panel_source', return_value=({'jobs': [None, {'id': ['bad']}, job]}, False)),
              patch.object(widget, 'read_live', return_value={})):
            self.bar.poll_data(1010, refresh=True)
        self.assertEqual(list(self.bar.info['outcomes']), ['ok'])
        with patch.object(widget, 'read_panel_source', side_effect=ValueError):
            for at in (1011, 1011.5, 1012):
                self.bar.poll_data(at, refresh=True)
        self.assertEqual(self.bar.refreshed_at, 0.0)
        self.assertEqual(self.bar.info['read_at'], 1010)
        self.assertEqual(set(self.bar.wanted(1011)[1].values()), {'unavailable'})
        self.assertEqual(self.bar.summary(1011)[0], '任务数据不可用')
        self.assertIn('上次成功读取于', self.bar.data_status())

    def test_status_change_keeps_new_moderator_and_terminal_metadata(self):
        job = self.job('mod', 'running', kind='debate')
        self.write_status(job, state='done', finished='2026-11-20 01:02:03', moderator_used={'engine': 'codex', 'label': 'Codex'})
        current = widget.current_job(job)
        self.assertEqual(current['finished'], '2026-11-20 01:02:03')
        self.assertEqual(current['moderator_engine'], 'codex')
        self.write_status(job, pid=123)
        with patch.object(widget.council, 'pid_alive', return_value=False):
            self.assertEqual(widget.current_job(job)['stale_reason'], 'exited')

    def test_reference_check_only_describes_the_job(self):
        job = dict(self.job('refs', 'running', kind='debate'), moderator_engine='codex')
        self.write_status(job, progress='自动核验文献', verify_counts={'done': 3, 'total': 12})
        self.read(job)
        self.assertEqual(set(self.bar.info['S'].values()), {'idle'})
        self.assertEqual(widget.job_line(self.bar.info['running'][0], 1000), '核验 3/12')

    def test_disk_progress_detail_overrides_conflicting_summary_and_legacy_progress(self):
        job = dict(self.job('detail', 'running', kind='debate'), moderator_engine='codex',
                   progress_detail={'stage': 'summary'}, progress='主持人总结中')
        for lang in widget.LANGS:
            with self.subTest(lang=lang), patch.object(widget, 'LANG', lang):
                for phase, count, word, states in (
                        ('round', 1, widget.tr('line.round', n=2), ('think', 'wait')),
                        ('verify', 0, widget.tr('say.review'), ('idle', 'idle')),
                        ('partial', 1, widget.tr('line.partial'), ('think', 'wait'))):
                    self.write_status(job, progress='主持人总结中 · 2/2',
                                      progress_detail={'stage': phase, 'round': 2, 'done': count, 'total': 2})
                    state, running, _ = widget.stage({'jobs': [job]})
                    self.assertEqual((state['claude'], state['codex']), states)
                    line = widget.job_line(running[0], 1000)
                    self.assertIn(word, line)
                    self.assertIn(f'{count}/2', line)
                self.write_status(job, progress='核验文献', progress_detail={'stage': 'summary'})
                state, running, _ = widget.stage({'jobs': [job]})
                self.assertEqual((state['codex'], widget.job_line(running[0], 1000)), ('mod', widget.tr('line.mod')))

    def test_one_malformed_quota_window_does_not_discard_job_or_other_windows(self):
        job = self.job('working', 'running')
        self.write_status(job)
        data = {'jobs': [job], 'codex_quota': {'five_hour': ['bad'], 'used': 29},
                'claude_live': {'fetched_ts': 999, 'five_hour': 5, 'seven_day': {'used': 0}},
                'antigravity': {'samples': []}}
        with (patch.object(widget, 'read_panel_source', return_value=(data, False)),
              patch.object(widget, 'read_live', return_value={})):
            self.bar.poll_data(1000)
        self.assertFalse(self.bar.info.get('data_error'))
        self.assertEqual([r['id'] for r in self.bar.info['running']], ['working'])
        self.assertEqual(self.bar.info['quota'], {'codex': 71, 'claude': 100, 'antigravity': None})

    @integration
    def test_settings_merge_under_the_backend_process_lock(self):
        path = self.root / 'config.json'
        ready = self.root / 'ready'
        path.write_text('{"panel":{"lang":"en"}}', encoding='utf-8')
        script = """import sys
from pathlib import Path
import council, 任务栏小窗 as widget
council.CFG_PATH = widget.CFG_FILE = sys.argv[1]
Path(sys.argv[2]).touch()
widget.save_prefs({'lang':'ko'})
"""
        with patch.object(widget.council, 'CFG_PATH', str(path)):
            with widget.council.cfg_lock():
                child = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', '-c', script, str(path), str(ready)],
                                         cwd=Path(widget.__file__).parent)
                self.addCleanup(child.wait, 10)
                deadline = time.monotonic() + 5
                while not ready.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(ready.is_file())
                widget.council.write_cfg({'models': {'claude': 'chosen'}})
            self.assertEqual(child.wait(10), 0)
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), {'models': {'claude': 'chosen'}, 'panel': {'lang': 'ko'}})

    def test_invalid_palette_only_falls_back_that_preference(self):
        cfg = self.root / 'config.json'
        cfg.write_text('{"panel":{"palette":{},"lang":"ko"}}', encoding='utf-8')
        with patch.object(widget, 'CFG_FILE', str(cfg)):
            prefs = widget.load_prefs()
        self.assertEqual((prefs['palette'], prefs['lang']), ('clay', 'ko'))

    def test_feedback_preserves_setting_and_off_roster_reply_title(self):
        self.bar.autohide = False
        with patch.object(widget, 'save_prefs', side_effect=OSError):
            self.bar.set_autohide(True)
        self.assertFalse(self.bar.autohide)
        self.assertEqual(self.bar.toast['status'], '自动隐藏设置未保存')
        self.read()
        self.read(self.job('outside', 'done', engine='deepseek'))
        with patch.object(self.bar, 'measure', return_value=8):
            anchor, title, *_ = self.bar.toast_parts(1)
        self.assertEqual(anchor, widget.ENGINES[0])
        self.assertEqual(title, 'outside')
        self.assertEqual(self.bar.toast['engine'], 'deepseek')

    def test_snap_states_writes_every_native_view_and_the_overview(self):
        from PIL import Image
        output = self.root / '审图'
        # 在当前测试进程走 CLI 分支，禁止创建真正的小窗和后台线程。
        bar = widget.Bar
        def render_bar(*, offscreen):
            self.assertTrue(offscreen)
            return bar(offscreen=True)
        with (patch.object(widget, 'LANG', 'zh'), patch.object(widget, 'Bar', side_effect=render_bar),
              patch.object(sys, 'argv', [widget.__file__, '--snap-states', str(output)])):
            self.assertEqual(widget.main(), 0)
        cases = ('idle', 'working', 'peek', 'card', 'done-toast', 'error-toast', 'toast-hover',
                 'envelope', 'envelope-hover', 'wait', 'error', 'interrupted', 'stopped', 'unknown', 'done', 'queued', 'alert-envelope', 'reply-notice',
                 'muse', 'muse-peek', 'muse-card')
        self.assertEqual({p.name for p in output.glob('*.png')}, {'states-overview.png'} | {
            f'state-{case}-{pos}-{theme}.png' for case in cases for pos in ('taskbar', 'right') for theme in ('light', 'dark')})
        for pos in ('taskbar', 'right'):
            for theme in ('light', 'dark'):
                gray = []
                for state in ('wait', 'error', 'interrupted', 'stopped', 'unknown', 'done'):
                    with Image.open(output / f'state-{state}-{pos}-{theme}.png') as im:
                        gray.append(im.convert('L').tobytes())
                self.assertEqual(len(set(gray)), 6)      # 去掉颜色也分得清：六种状态的灰度图各不相同
