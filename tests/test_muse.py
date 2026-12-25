"""v4.11：交给 Muse（半自动交接 + 自动收回）、写到一半的临时文件、Markdown 追加失败后的补写。
测试里一律模拟：不读本机注册表里的 Muse、不会真的打开任何程序。"""
import json
import os
from pathlib import Path
import stat
import sys
import time
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import council
import mcp_server as m
from test_seen import CouncilEnv

real_aumid, real_launch = council.muse_aumid, council.launch_muse   # 测试夹具会把它们换成空实现

BRIEF = '# 论文修改\n任务：把第 3 节改短\n已改：a.py'
AUMID = 'Facebook.Muse_8xx8rvfyw5nnt!App'


class MuseCase(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.ho_dir = self.root / '交接'
        self.launched = []
        p = patch.multiple(council, HANDOFF_DIR=str(self.ho_dir), HOME=str(self.root),
                           copy_to_clipboard=lambda text: self.launched.append(('copy', text)) or True,
                           muse_aumid=lambda: AUMID, launch_muse=lambda: self.launched.append(AUMID))
        p.start()
        self.addCleanup(p.stop)
        council._MUSE_STABLE.clear()

    def topic_json(self, name):
        return json.loads(Path(council.thread_paths(name)[0]).read_text(encoding='utf-8'))

    def hand_off(self, topic='论文修改', **kw):
        return council.handoff_to('muse', BRIEF, None, topic, **kw)

    def registry(self):
        return council._muse_items()

    def pending(self):
        return [i for i in council._muse_items() if not i.get('status')]   # 还在等的（带回记录不算）

    def write_reply(self, r, text):
        Path(r['reply_file']).write_text(text, encoding='utf-8')


class MuseHandoffTests(MuseCase):
    def test_hand_off_returns_the_text_to_copy_and_opens_muse(self):
        r = self.hand_off()
        # 先写剪贴板再打开：Muse 会抢走焦点，之后浏览器就写不了剪贴板了
        self.assertEqual(self.launched, [('copy', r['text']), AUMID])
        self.assertTrue(r['opened'] and r['copied'])
        self.assertEqual((r['how'], r['topic']), ('muse', '论文修改'))
        self.assertTrue(r['text'].startswith(BRIEF))
        self.assertIn('## 做完以后（Roundbench 话题：论文修改）', r['text'])
        self.assertIn(r['reply_file'], r['text'])
        self.assertIn('【完】', r['text'])
        self.assertTrue(r['file'].endswith('.md') and r['reply_file'] == r['file'][:-3] + '.回答.md')
        self.assertEqual(Path(r['file']).read_text(encoding='utf-8'), r['text'])

    def test_hand_off_is_recorded_in_the_topic_and_registered_for_pickup(self):
        r = self.hand_off()
        info = self.topic_json('论文修改')
        entry = info['handoffs'][0]
        self.assertEqual((entry['to'], entry['reply_file']), ('muse', r['reply_file']))
        (item,) = self.registry()
        self.assertEqual((item['id'], item['topic'], item['reply_file']), (entry['id'], '论文修改', r['reply_file']))
        flow = json.loads(Path(council.REC_DIR, 'topic-' + council.thread_key('论文修改'), 'live.json').read_text(encoding='utf-8'))['flow']
        self.assertEqual((flow[-1]['k'], flow[-1]['to']), ('handoff', 'muse'))
        self.assertEqual(item['flow_id'], flow[-1]['id'])

    def test_muse_that_cannot_be_opened_still_gives_the_text(self):
        with patch.object(council, 'launch_muse', side_effect=council.CouncilError('没找到')):
            r = self.hand_off()
        self.assertFalse(r['opened'])
        self.assertIn(BRIEF, r['text'])
        self.assertEqual(len(self.registry()), 1)

    def test_busy_clipboard_does_not_stop_the_hand_off(self):
        for clip in (lambda text: False, lambda text: 1 / 0):
            with patch.object(council, 'copy_to_clipboard', clip):
                r = self.hand_off()
                self.assertTrue(r['opened'] and not r['copied'])
                self.assertIn('请把下面的文字粘贴到 Muse', council.muse_result_text(r))

    def test_long_brief_points_muse_to_the_file(self):
        r = council.handoff_to('muse', 'x' * 31000, None, '长简报')
        self.assertLess(len(r['text']), 1000)
        self.assertIn(r['file'], r['text'])
        self.assertIn(r['reply_file'], r['text'])
        self.assertGreater(len(Path(r['file']).read_text(encoding='utf-8')), 31000)

    def test_text_follows_the_interface_language(self):
        with patch.object(council, 'ui_text', side_effect=lambda zh, en, ko, **kw: en):
            r = self.hand_off('English topic')
        self.assertIn('Write your complete answer', r['text'])

    def test_preview_only_saves_the_file(self):
        with patch.object(council, 'is_preview', return_value=True), patch.object(council, 'launch_muse') as launch:
            r = self.hand_off('预览')
        launch.assert_not_called()
        self.assertFalse(r['opened'])
        self.assertTrue(Path(r['file']).is_file())
        self.assertEqual(self.registry(), [])

    def test_targets_info_lists_muse_like_the_others(self):
        found = {t['id']: t for t in council.handoff_targets_info()['targets']}
        self.assertEqual(found['muse'], {'id': 'muse', 'ok': True})
        with patch.object(council, 'muse_aumid', return_value=''):
            found = {t['id']: t for t in council.handoff_targets_info()['targets']}
        self.assertEqual(found['muse'], {'id': 'muse', 'ok': False, 'why': 'missing'})

    def test_panel_api_returns_the_agreed_shape(self):
        out = council._panel_action('/api/handoff', {'target': 'muse', 'brief': BRIEF, 'topic': '面板'}, lambda name: False)
        self.assertEqual({k: out[k] for k in ('ok', 'how', 'topic', 'opened')}, {'ok': True, 'how': 'muse', 'topic': '面板', 'opened': True})
        self.assertIn(out['reply_file'], out['text'])
        self.assertIn(BRIEF, out['text'])

    def test_mcp_returns_the_text_and_accepts_muse_as_the_returning_member(self):
        text, failed = m.tool_call('council_handoff', {'brief': BRIEF, 'target': 'muse', 'topic': 'mcp 话题'})
        self.assertFalse(failed)
        self.assertIn('已复制并打开 Muse', text)
        self.assertIn(BRIEF, text)
        enum = next(t for t in m.TOOLS if t['name'] == 'council_handoff')['inputSchema']['properties']['target']['enum']
        self.assertIn('muse', enum)
        m.tool_call('council_handoff', {'brief': '新结论', 'mode': 'return', 'topic': 'mcp 话题', 'by': 'Muse'})
        note = self.topic_json('mcp 话题')['notes'][-1]
        self.assertEqual((note['from'], note['engine']), ('Muse', 'muse'))

    def test_muse_is_not_a_seat_for_asking_or_debating(self):
        self.assertNotIn('muse', council.member_engines())
        self.assertNotIn('muse', council.ENGINES)
        self.assertEqual(council.member_of('Meta Muse'), 'muse')
        self.assertEqual(council.flow_member('Muse'), 'muse')


class MuseAumidTests(unittest.TestCase):
    def fake_registry(self, names):
        winreg = types.ModuleType('winreg')
        winreg.HKEY_CURRENT_USER = 1
        class Key:
            def __enter__(self): return self
            def __exit__(self, *a): return False
        winreg.OpenKey = lambda *a: Key()
        def enum(key, i):
            if i >= len(names):
                raise OSError
            return names[i]
        winreg.EnumKey = enum
        return winreg

    @unittest.skipUnless(os.name == 'nt', 'Windows 注册表')
    def test_aumid_comes_from_the_newest_main_package(self):
        names = ['Other.App_1.0.0.0_x64__abc', 'Facebook.Muse_7.16.0.0_x64__8xx8rvfyw5nnt', 'Facebook.Muse_7.17.0.0_x64__8xx8rvfyw5nnt',
                 'Facebook.Muse_7.17.0.0_neutral_split.language-zh_8xx8rvfyw5nnt']
        council._MUSE_CACHE[:] = [None, 0.0]
        with patch.dict(sys.modules, {'winreg': self.fake_registry(names)}):
            self.assertEqual(real_aumid(), AUMID)
        council._MUSE_CACHE[:] = [None, 0.0]
        with patch.dict(sys.modules, {'winreg': self.fake_registry(['Other.App_1.0.0.0_x64__abc'])}):
            self.assertEqual(real_aumid(), '')
        council._MUSE_CACHE[:] = [None, 0.0]

    @unittest.skipUnless(os.name == 'nt', 'Windows')
    def test_launch_uses_explorer_and_the_apps_folder(self):
        calls = []
        with patch.object(council, 'muse_aumid', return_value=AUMID), \
                patch.object(council, 'spawn_window', lambda args, cwd, new_console: calls.append(args)):
            real_launch()
        self.assertEqual(calls, [[council.windows_program('explorer.exe'), 'shell:AppsFolder\\' + AUMID]])
        with patch.object(council, 'muse_aumid', return_value=''):
            with self.assertRaises(council.CouncilError):
                real_launch()


class MuseCollectTests(MuseCase):
    def test_nothing_waiting_means_no_disk_reads(self):
        with patch.object(council, 'rjson', side_effect=AssertionError('read')), patch.object(council.os, 'listdir', side_effect=AssertionError('scan')):
            self.assertEqual(council.collect_muse_replies(), 0)

    def test_finished_reply_is_brought_back_once(self):
        r = self.hand_off()
        self.assertEqual(council.collect_muse_replies(), 0)          # 回答文件还不存在
        self.write_reply(r, '结论：改短了。\n改过：a.py\n【完】')
        self.assertEqual(council.collect_muse_replies(), 1)
        (note,) = self.topic_json('论文修改')['notes']
        self.assertEqual((note['from'], note['engine']), ('Muse', 'muse'))
        self.assertEqual(note['text'], '结论：改短了。\n改过：a.py')
        self.assertEqual(self.pending(), [])
        self.assertEqual(council.collect_muse_replies(), 0)
        flow = json.loads(Path(council.REC_DIR, 'topic-' + council.thread_key('论文修改'), 'live.json').read_text(encoding='utf-8'))['flow']
        ret = flow[-1]
        self.assertEqual((ret['k'], ret['from']), ('return', 'muse'))
        self.assertEqual(ret['handoff_id'], flow[-2]['id'])

    def test_replaying_a_crashed_pickup_adds_no_second_note(self):
        r = self.hand_off()
        self.write_reply(r, '回答\n【完】')
        (item,) = self.registry()
        council._muse_put(item, '回答')
        council._muse_put(item, '回答')                               # 登记没来得及清掉时重复收：同一个交接编号只记一条
        self.assertEqual(council.collect_muse_replies(), 0)           # 已经带回过，不再收
        self.assertEqual(len(self.topic_json('论文修改')['notes']), 1)
        self.assertEqual(self.pending(), [])

    def test_reply_without_the_end_marker_waits_until_the_file_is_quiet(self):
        r = self.hand_off()
        self.write_reply(r, '写了一半')
        clock = [time.time()]
        with patch.object(council, '_muse_now', lambda: clock[0], create=True):
            self.assertEqual(council.collect_muse_replies(), 0)
            clock[0] += 170
            self.assertEqual(council.collect_muse_replies(), 0)
            self.write_reply(r, '写了一半，又写了一点')                # 还在变：重新计时
            clock[0] += 5
            self.assertEqual(council.collect_muse_replies(), 0)
            clock[0] += council.MUSE_QUIET_SECONDS - 1
            self.assertEqual(council.collect_muse_replies(), 0)     # 差一秒
            clock[0] += 1
            self.assertEqual(council.collect_muse_replies(), 1)
        text = self.topic_json('论文修改')['notes'][0]['text']
        self.assertTrue(text.startswith('写了一半，又写了一点'))
        self.assertIn('没有看到结束标记', text)

    def test_empty_file_is_not_a_reply(self):
        r = self.hand_off()
        self.write_reply(r, '')
        with patch.object(council.time, 'monotonic', side_effect=[0] + [999] * 20):
            self.assertEqual(council.collect_muse_replies(), 0)
        self.assertEqual(len(self.registry()), 1)

    def test_link_is_not_followed_and_the_reason_is_left_in_the_topic(self):
        r = self.hand_off()
        fake = types.SimpleNamespace(st_mode=stat.S_IFLNK, st_size=9, st_mtime_ns=1)
        real = os.lstat
        read = Path.read_bytes
        def guarded(path):
            if str(path) == r['reply_file']:
                raise AssertionError('followed')
            return read(path)
        with patch.object(council.os, 'lstat', lambda p: fake if str(p) == r['reply_file'] else real(p)), \
                patch.object(Path, 'read_bytes', guarded):
            self.assertEqual(council.collect_muse_replies(), 1)
        (note,) = self.topic_json('论文修改')['notes']
        self.assertEqual(note['from'], 'Roundbench')
        self.assertIn('链接', note['text'])
        self.assertIn(r['reply_file'], note['text'])
        self.assertEqual(self.pending(), [])

    def test_reparse_point_is_not_read(self):
        r = self.hand_off()
        self.write_reply(r, '回答\n【完】')
        real = os.lstat(r['reply_file'])
        fake = types.SimpleNamespace(st_mode=real.st_mode, st_size=real.st_size, st_mtime_ns=real.st_mtime_ns, st_file_attributes=0x400)
        with patch.object(council.os, 'lstat', lambda p: fake if str(p) == r['reply_file'] else os.stat(p)):
            self.assertEqual(council.collect_muse_replies(), 1)
        self.assertEqual(self.topic_json('论文修改')['notes'][0]['from'], 'Roundbench')

    def test_oversized_reply_is_refused_with_a_visible_reason(self):
        r = self.hand_off()
        self.write_reply(r, '字' * (council.MUSE_REPLY_MAX + 1) + '【完】')
        self.assertEqual(council.collect_muse_replies(), 1)
        note = self.topic_json('论文修改')['notes'][0]
        self.assertEqual(note['from'], 'Roundbench')
        self.assertIn(str(council.MUSE_REPLY_MAX), note['text'])

    def test_only_the_registered_file_is_read(self):
        r = self.hand_off()
        other = self.root / 'other.回答.md'
        other.write_text('别处\n【完】', encoding='utf-8')
        items = self.registry()
        items[0]['reply_file'] = str(other)
        council._muse_save(items)
        self.assertEqual(council.collect_muse_replies(), 1)
        self.assertEqual(self.topic_json('论文修改')['notes'][0]['from'], 'Roundbench')
        self.assertTrue(other.is_file() and r)

    def test_long_reply_is_cut_to_the_note_limit_and_points_to_the_file(self):
        r = self.hand_off()
        self.write_reply(r, '长' * 30000 + '\n【完】')
        self.assertEqual(council.collect_muse_replies(), 1)
        text = self.topic_json('论文修改')['notes'][0]['text']
        self.assertLessEqual(len(text), council.NOTE_MAX)
        self.assertIn(r['reply_file'], text)

    def test_manual_bring_back_first_means_no_second_note(self):
        r = self.hand_off()
        council.add_topic_note('论文修改', '我手动贴的总结', 'Muse', engine='muse', request_id='panel-1')
        self.write_reply(r, '自动的回答\n【完】')
        self.assertEqual(council.collect_muse_replies(), 0)
        self.assertEqual([n['text'] for n in self.topic_json('论文修改')['notes']], ['我手动贴的总结'])
        self.assertEqual(self.pending(), [])

    def test_two_hand_offs_in_one_topic_both_come_back(self):
        """先后交两次：不管哪一份先写完，两份都要收回，不能把第一份的带回当成第二份的。"""
        for order in ((0, 1), (1, 0)):
            with self.subTest(order=order):
                topic = f'连交两次{order[0]}'
                rs = [self.hand_off(topic), self.hand_off(topic)]
                for i in order:
                    self.write_reply(rs[i], f'回答{i}\n【完】')
                    self.assertEqual(council.collect_muse_replies(), 1)
                self.assertEqual([n['text'] for n in self.topic_json(topic)['notes']], [f'回答{i}' for i in order])
                self.assertEqual(self.pending(), [])

    def test_deleted_topic_quietly_cancels_the_wait(self):
        r = self.hand_off()
        self.write_reply(r, '回答\n【完】')
        for suffix in ('.json', '.md'):
            Path(council.thread_paths('论文修改')[0 if suffix == '.json' else 1]).unlink()
        self.assertEqual(council.collect_muse_replies(), 0)
        self.assertEqual(self.registry(), [])

    def test_waiting_stops_after_fourteen_days(self):
        self.hand_off()
        items = self.registry()
        items[0]['ts'] = 1.0
        council._muse_save(items)
        self.assertEqual(council.collect_muse_replies(), 1)         # v4.12：到期不再悄悄去掉，话题里留一条带文件路径的说明
        self.assertEqual(self.pending(), [])
        (note,) = self.topic_json('论文修改')['notes']
        self.assertEqual(note['from'], 'Roundbench')
        self.assertIn(self.registry()[0]['reply_file'], note['text'])

    def test_registry_survives_a_restart_and_a_busy_topic_is_retried(self):
        r = self.hand_off()
        self.write_reply(r, '回答\n【完】')
        council._MUSE_STABLE.clear()                                    # 重启：内存里的计时没了，登记还在
        with patch.object(council, 'add_topic_note', side_effect=council.CouncilError('占用')):
            self.assertEqual(council.collect_muse_replies(), 0)
        self.assertEqual(len(self.registry()), 1)
        self.assertEqual(council.collect_muse_replies(), 1)

    def test_two_pending_handoffs_are_collected_separately(self):
        a, b = self.hand_off(), self.hand_off()
        self.write_reply(b, 'B\n【完】')
        self.assertEqual(council.collect_muse_replies(), 1)
        self.assertEqual([n['text'] for n in self.topic_json('论文修改')['notes']], ['B'])
        self.assertEqual([i['reply_file'] for i in self.pending()], [a['reply_file']])

    def test_busy_registry_lock_skips_the_round(self):
        r = self.hand_off()
        self.write_reply(r, '回答\n【完】')
        with council.file_lock(council._muse_registry() + '.lock'):
            with patch.object(council, 'file_lock', side_effect=council.TopicBusy('忙')):
                self.assertEqual(council.collect_muse_replies(), 0)

    def test_collection_runs_from_the_servers_refresh_loop(self):
        source = Path(council.__file__).read_text(encoding='utf-8')
        loop = source.split('def refresher():', 1)[1].split('def backfiller', 1)[0]
        self.assertIn('collect_muse_replies()', loop)


class TempAndRepairTests(MuseCase):
    def test_sweep_removes_only_old_write_atomic_temp_files(self):
        self.ho_dir.mkdir()
        old = [self.root / 'tmpab12cd_9.tmp', Path(council.TOPIC_DIR) / 'tmpq0w1e2r3.tmp', self.ho_dir / 'tmpa1b2c3d4.tmp']
        keep = [self.root / 'tmpab12cd_9.json', self.root / 'tmp.tmp', self.root / 'tmpABCDEFGH.tmp', self.root / 'tmp0000_zzz.tmp',
                self.root / 'config.json', Path(council.REC_DIR) / 'tmpq1w2e3r4.tmp', self.root / 'tmpfresh01.tmp']   # 大写、位数不对、别的文件夹、不到一小时
        for f in (*old, *keep):
            f.write_text('半截', encoding='utf-8')
        for f in old:
            os.utime(f, (1, 1))
        self.assertEqual(council.sweep_atomic_temps(), 3)
        self.assertTrue(all(not f.exists() for f in old))
        self.assertTrue(all(f.exists() for f in keep))

    def test_sweep_matches_what_mkstemp_actually_names(self):
        import tempfile
        fd, name = tempfile.mkstemp(dir=self.root, suffix='.tmp')
        os.close(fd)
        os.utime(name, (1, 1))
        self.assertEqual(council.sweep_atomic_temps(), 1)
        self.assertFalse(os.path.exists(name))

    def test_write_atomic_retries_a_busy_unlink(self):
        real = os.unlink
        busy = [2]
        def flaky(path):
            if busy[0] and str(path).endswith('.tmp'):
                busy[0] -= 1
                raise PermissionError('占用')
            real(path)
        target = self.root / 'x.json'
        # replace 失败（一直被占）时，临时文件仍要在重试后清掉
        with patch.object(council.os, 'replace', side_effect=PermissionError('占用')), patch.object(council.time, 'sleep'), \
                patch.object(council.os, 'unlink', flaky):
            self.assertFalse(council.write_atomic(str(target), 'x'))
        self.assertEqual([p.name for p in self.root.glob('tmp*.tmp')], [])

    def test_failed_markdown_append_is_repaired_on_the_next_write(self):
        name = council.ensure_topic('补写', 'x')
        council.add_topic_note(name, '第一条', 'Codex')
        real = council.append
        with patch.object(council, 'append', side_effect=OSError('磁盘')):
            council.add_topic_note(name, '第二条', 'Codex')             # JSON 已保存、Markdown 没写上，不抛错也不丢
        info = self.topic_json(name)
        self.assertEqual([n['text'] for n in info['notes']], ['第一条', '第二条'])
        self.assertTrue(info['md_gap'])
        self.assertNotIn('第二条', Path(council.thread_paths(name)[1]).read_text(encoding='utf-8'))
        council.add_topic_note(name, '第三条', 'Codex')
        md = Path(council.thread_paths(name)[1]).read_text(encoding='utf-8')
        for text in ('第一条', '第二条', '第三条'):
            self.assertEqual(md.count(text), 1, text)
        self.assertNotIn('md_gap', self.topic_json(name))
        self.assertIs(council.append, real)

    def test_failed_answer_append_keeps_the_answer_and_repairs_later(self):
        name = council.ensure_topic('答案补写', 'x')
        jp, mp, _ = council.thread_paths(name)
        turn = {'id': 'a', 'from': '用户', 'to': 'Codex', 'question': '问', 'answer': '答一'}
        with patch.object(council, 'append', side_effect=OSError('磁盘')), patch.object(council, 'write_thread_view'):
            council._save_topic_answer(jp, mp, name, council.read_topic(jp), dict(turn))
        self.assertTrue(self.topic_json(name)['md_gap'])
        with patch.object(council, 'write_thread_view'):
            council._save_topic_answer(jp, mp, name, council.read_topic(jp), dict(turn, id='b', answer='答二'))
        md = Path(mp).read_text(encoding='utf-8')
        self.assertEqual((md.count('答一'), md.count('答二')), (1, 1))
        self.assertNotIn('md_gap', self.topic_json(name))


class OpusModelTests(unittest.TestCase):
    def test_opus_5_6_is_listed_and_is_the_new_strong_default(self):
        ids = [row['id'] for row in council.model_capabilities('claude')]
        self.assertIn('claude-opus-5-6', ids)
        self.assertIn('claude-opus-5-5', ids)          # 用户配置里写着旧编号照常可用
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(council.DEFAULTS['claude']['strong_model'], 'claude-opus-5-6')
        self.assertEqual(council.VERSION, '4.12.0')


if __name__ == '__main__':
    unittest.main()
