"""v4.12：交给 Muse 的回答，要么完整进话题一次，要么留下说得清原因、带文件路径的说明；不丢、不重复、不收半篇。
时间一律用 council._muse_now 控制（登记、安静计时、期限、迟到都读它）；测试里不打开任何程序。"""
import json
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import council
import mcp_server as m
from test_muse import MuseCase, BRIEF

END = council.MUSE_END
QUIET = 180


class Base(MuseCase):
    def setUp(self):
        super().setUp()
        self.clock = [time.time()]
        p = patch.object(council, '_muse_now', lambda: self.clock[0], create=True)
        p.start()
        self.addCleanup(p.stop)
        p = patch.object(council.time, 'monotonic', lambda: self.clock[0])   # 旧实现用单调时钟计时：让它也跟着走
        p.start()
        self.addCleanup(p.stop)
        if '_MUSE_OPP' in council.__dict__:
            council._MUSE_OPP[:] = [0.0]

    def tick(self, seconds):
        self.clock[0] += seconds

    def notes(self, topic='论文修改'):
        return self.topic_json(topic).get('notes') or []

    def md(self, topic='论文修改'):
        return Path(council.thread_paths(topic)[1]).read_bytes().decode('utf-8')

    def collect(self):
        return council.collect_muse_replies()

    def put(self, r, data, encoding='utf-8'):
        Path(r['reply_file']).write_bytes(data if isinstance(data, bytes) else data.encode(encoding))

    def returned_events(self, topic='论文修改'):
        flow = json.loads(Path(council.REC_DIR, 'topic-' + council.thread_key(topic), 'live.json').read_text(encoding='utf-8'))['flow']
        return [e for e in flow if e['k'] == 'return']


class SegmentedReplyTests(Base):
    def test_segmented_writing_is_collected_once_with_the_whole_text(self):          # B1 P1-3、B2 P1-2
        r = self.hand_off()
        self.put(r, '先写个提纲，')
        self.assertEqual(self.collect(), 0)
        self.tick(30)
        self.assertEqual(self.collect(), 0)                                           # 以前 10 秒就收走半篇
        self.put(r, '先写个提纲，\n样本量应为 312。\n' + END)
        self.assertEqual(self.collect(), 1)
        (note,) = self.notes()
        self.assertEqual(note['text'], '先写个提纲，\n样本量应为 312。')
        self.assertEqual(self.collect(), 0)

    def test_a_long_pause_collects_with_a_warning_and_the_late_rest_updates_the_same_note(self):
        r = self.hand_off()
        self.put(r, '前半篇。')
        self.collect()
        self.tick(QUIET + 5)
        self.assertEqual(self.collect(), 1)
        (note,) = self.notes()
        self.assertIn('前半篇。', note['text'])
        self.assertIn('没有看到结束标记', note['text'])
        self.assertIn(r['reply_file'], note['text'])
        self.put(r, '前半篇。\n后半篇。\n' + END)                                         # 收回以后又补写
        self.tick(1)
        self.collect()
        (note,) = self.notes()                                                         # 同一条，不是两条
        self.assertEqual(note['text'], '前半篇。\n后半篇。')
        md = self.md()
        self.assertEqual((md.count('后半篇。'), md.count('前半篇。'), md.count('roundbench-return')), (1, 1, 1))
        self.assertNotIn('没有看到结束标记', md)
        self.assertEqual(len(self.returned_events()), 1)
        self.assertEqual(self.collect(), 0)

    def test_a_reply_that_keeps_growing_is_never_collected_early(self):
        r = self.hand_off()
        text = ''
        for i in range(8):
            text += f'第{i}段。\n'
            self.put(r, text)
            self.assertEqual(self.collect(), 0)
            self.tick(QUIET - 30)
        self.assertEqual(self.notes(), [])
        self.put(r, text + END)
        self.assertEqual(self.collect(), 1)
        self.assertEqual(self.notes()[0]['text'], text.strip())

    def test_the_quiet_time_survives_a_restart(self):
        r = self.hand_off()
        self.put(r, '写了一半')
        self.collect()
        council._MUSE_STABLE.clear()
        self.tick(QUIET + 1)
        self.assertEqual(self.collect(), 1)

    def test_late_text_after_the_marker_updates_the_same_note(self):
        r = self.hand_off()
        self.put(r, '完整回答\n' + END)
        self.collect()
        self.put(r, '完整回答\n' + END + '\n又补了一句')
        self.collect()
        self.tick(QUIET + 1)
        self.collect()
        self.assertEqual(len(self.notes()), 1)
        self.assertIn('又补了一句', self.notes()[0]['text'])

    def test_updating_a_note_keeps_crlf_markdown_and_other_notes(self):
        r = self.hand_off()
        council.add_topic_note('论文修改', '别人的带回', 'Codex', request_id='x-1')
        self.put(r, '半篇')
        self.tick(1)
        self.collect()
        self.tick(QUIET + 1)
        self.collect()
        mp = Path(council.thread_paths('论文修改')[1])
        mp.write_bytes(mp.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
        self.put(r, '半篇，补全。\n' + END)
        self.tick(1)
        self.collect()
        self.assertEqual([n['text'] for n in self.notes()][0], '别人的带回')
        self.assertTrue(self.notes()[1]['text'].startswith('半篇，补全。'))
        md = self.md()
        self.assertEqual((md.count('半篇，补全。'), md.count('别人的带回')), (1, 1))


class MarkerAndEncodingTests(Base):
    def test_marker_written_in_other_ways_is_still_an_end(self):                     # B2 P2-16
        for i, tail in enumerate(('“【完】”', '**【完】**', '【完】。', '【完】\n```', '“【完】”。', '[完]', '- 【完】', '> 【完】', '【完】  \n\n')):
            with self.subTest(tail=tail):
                topic = f'标记{i}'
                r = self.hand_off(topic)
                self.put(r, '结论在这里。\n' + tail)
                self.assertEqual(self.collect(), 1)
                text = self.notes(topic)[0]['text']
                self.assertEqual(text, '结论在这里。')

    def test_text_that_only_mentions_the_marker_is_not_cut(self):
        r = self.hand_off()
        self.put(r, f'在末尾写“{END}”表示写完。\n还没写完')
        self.assertEqual(self.collect(), 0)

    def test_encodings_from_powershell_and_legacy_editors(self):                      # B2 P2-2
        zh = '这是一个关于论文方法的回答：样本量应为三百一十二，请核对。\n' * 3
        ko = '이것은 논문 방법에 대한 답변입니다. 표본 크기는 312여야 합니다.\n' * 3
        en = 'The sample size should be 312, please check the table.\n' * 3
        cases = {
            'utf8': (zh.encode('utf-8'), zh), 'bom': (zh.encode('utf-8-sig'), zh),
            'utf16-bom': (zh.encode('utf-16'), zh), 'utf16le-bom-en': (b'\xff\xfe' + en.encode('utf-16-le'), en),
            'utf16le-nobom-en': (en.encode('utf-16-le'), en), 'utf16be-nobom-en': (en.encode('utf-16-be'), en),
            'gbk': (zh.encode('gbk'), zh), 'cp949': (ko.encode('cp949'), ko),
            'cp949-short': ('결론: 3장을 고쳐야 합니다.\n'.encode('cp949'), '결론: 3장을 고쳐야 합니다.'),
        }
        for i, (name, (raw, want)) in enumerate(cases.items()):
            with self.subTest(name):
                topic = f'编码{i}'
                r = self.hand_off(topic)
                self.put(r, raw + (END + '\n').encode('utf-8') if name in ('utf8', 'bom') else raw)
                self.collect()
                self.tick(QUIET + 1)
                self.collect()
                (note,) = self.notes(topic)
                self.assertEqual(note['from'], 'Muse', note['text'][:80])
                self.assertTrue(note['text'].startswith(want.strip()), note['text'][:60])
                self.assertNotIn('\x00', note['text'])

    def test_utf16_with_the_marker_is_recognised_at_once(self):
        r = self.hand_off()
        self.put(r, ('结论\n' + END).encode('utf-16'))
        self.assertEqual(self.collect(), 1)
        self.assertEqual(self.notes()[0]['text'], '结论')

    def test_unreadable_bytes_leave_a_note_with_the_path(self):                      # B2 P2-2
        r = self.hand_off()
        self.put(r, bytes(range(128, 256)) * 6 + b'\xff\xfe\xfd')
        self.collect()
        self.tick(QUIET + 1)
        self.collect()
        (note,) = self.notes()
        self.assertEqual(note['from'], 'Roundbench')
        self.assertIn(r['reply_file'], note['text'])
        (ret,) = council.muse_returns()
        self.assertEqual((ret['fail'], ret['path']), ('encoding', r['reply_file']))

    def test_a_character_cut_in_half_is_never_taken_for_a_foreign_encoding(self):
        r = self.hand_off()
        self.put(r, '写到一半的汉字'.encode('utf-8')[:-1])
        self.assertEqual(self.collect(), 0)
        self.tick(5)
        self.assertEqual(self.collect(), 0)
        self.assertEqual(self.notes(), [])


class FailureVisibleTests(Base):
    def test_oversize_gets_a_note_with_the_path(self):
        r = self.hand_off()
        self.put(r, '字' * (council.MUSE_REPLY_MAX + 1) + END)
        self.collect()
        self.assertIn(r['reply_file'], self.notes()[0]['text'])                       # 以前没有路径
        self.assertEqual(council.muse_returns()[0]['fail'], 'size')

    def test_marker_only_is_a_visible_failure_not_a_forever_wait(self):                # B1 A1、B2 P2-5
        r = self.hand_off()
        self.put(r, END)
        self.tick(QUIET + 1)
        self.collect()
        self.tick(QUIET + 1)
        self.collect()
        (note,) = self.notes()
        self.assertEqual(note['from'], 'Roundbench')
        self.assertIn(r['reply_file'], note['text'])
        self.assertEqual(council.muse_guests(), [])

    def test_fourteen_days_without_an_answer_leaves_a_note_and_stops_waiting(self):
        r = self.hand_off()
        self.tick(14 * 86400 + 10)
        self.collect()
        (note,) = self.notes()
        self.assertIn(r['reply_file'], note['text'])
        (ret,) = council.muse_returns()
        self.assertEqual((ret['fail'], ret['path']), ('expired', r['reply_file']))
        self.assertEqual(council.muse_guests(), [])
        self.collect()
        self.assertEqual(len(self.notes()), 1)

    def test_expiry_is_checked_even_when_the_file_never_has_content(self):
        r = self.hand_off()
        Path(r['reply_file']).write_bytes(b'')
        self.tick(14 * 86400 + 10)
        self.collect()
        self.assertEqual(len(self.notes()), 1)

    def test_a_failed_file_that_is_fixed_later_is_still_brought_back(self):
        r = self.hand_off()
        self.put(r, bytes(range(128, 256)) * 6 + b'\xff\xfe\xfd')
        self.collect()
        self.tick(QUIET + 1)
        self.collect()
        self.put(r, '改好了，重新写。\n' + END)
        self.tick(1)
        self.collect()
        self.assertEqual([n['from'] for n in self.notes()], ['Roundbench', 'Muse'])
        (ret,) = council.muse_returns()
        self.assertNotIn('fail', ret)

    def test_returns_entries_have_the_agreed_shape_and_unread_flag(self):
        r = self.hand_off()
        self.put(r, '好\n' + END)
        self.collect()
        (ret,) = council.muse_returns()
        item_id = r['file'].rsplit('.', 1)[0] and self.topic_json('论文修改')['handoffs'][0]['id']
        self.assertEqual({k: ret[k] for k in ('id', 'from', 'topic', 'key', 'to')},
                         {'id': 'ret-' + item_id, 'from': 'muse', 'topic': '论文修改', 'key': council.thread_key('论文修改'), 'to': 'user'})
        self.assertIsInstance(ret['t'], int)
        self.assertNotIn('fail', ret)
        self.assertEqual(ret.get('u'), 1)                                              # 新带回、还没看过：未读
        council.mark_seen(['ret-' + item_id])
        self.assertNotIn('u', council.muse_returns()[0])

    def test_returns_are_limited_and_a_deleted_topic_has_none(self):
        for i in range(35):
            r = self.hand_off(f'话题{i}')
            self.put(r, f'答{i}\n' + END)
            self.collect()
            self.tick(1)
        rets = council.muse_returns()
        self.assertEqual(len(rets), 30)
        self.assertGreaterEqual(rets[0]['t'], rets[-1]['t'])
        Path(council.thread_paths('话题34')[0]).unlink()
        self.assertNotIn('话题34', [x['topic'] for x in council.muse_returns()])
        self.tick(15 * 86400)
        self.assertEqual(council.muse_returns(), [])

    def test_panel_data_has_the_returns(self):
        r = self.hand_off()
        self.put(r, '好\n' + END)
        self.collect()
        with patch.object(council, '_publish_script', lambda path, text: Path(path).write_text(text, encoding='utf-8') or True):
            self.assertTrue(council.write_panel())
        data = json.loads(Path(council.PANEL_DATA).read_text(encoding='utf-8').split('=', 1)[1].strip().rstrip(';'))
        self.assertEqual([x['from'] for x in data['returns']], ['muse'])


class GuestStateTests(Base):
    def test_out_then_writing_then_gone(self):
        r = self.hand_off()
        (g,) = council.muse_guests(self.clock[0])
        self.assertEqual((g['state'], g['topic'], g['from']), ('out', '论文修改', 'user'))
        self.assertIn('seen', g)
        self.put(r, '开头')
        (g,) = council.muse_guests(self.clock[0])
        self.assertEqual(g['state'], 'writing')
        self.put(r, '开头\n' + END)
        self.collect()
        self.assertEqual(council.muse_guests(), [])

    def test_empty_file_is_still_out(self):
        r = self.hand_off()
        Path(r['reply_file']).write_bytes(b'')
        self.assertEqual(council.muse_guests(self.clock[0])[0]['state'], 'out')

    def test_late_after_an_hour_and_it_does_not_vanish(self):
        self.hand_off()
        self.tick(3601)
        (g,) = council.muse_guests(self.clock[0])
        self.assertEqual(g['state'], 'late')
        self.tick(13 * 86400)
        self.assertEqual(council.muse_guests(self.clock[0])[0]['state'], 'late')
        self.tick(2 * 86400)
        self.assertEqual(council.muse_guests(self.clock[0]), [])

    def test_a_file_being_written_right_now_is_writing_even_after_an_hour(self):
        r = self.hand_off()
        self.tick(4000)
        self.put(r, '刚写')
        os.utime(r['reply_file'], (self.clock[0], self.clock[0]))
        with patch('time.time', lambda: self.clock[0]):
            self.assertEqual(council.muse_guests(self.clock[0])[0]['state'], 'writing')

    def test_clock_going_back_does_not_hide_muse_and_the_answer_still_comes(self):     # B2 P2-15
        r = self.hand_off()
        self.tick(-7200)
        (g,) = council.muse_guests(self.clock[0])
        self.assertEqual(g['state'], 'out')
        self.put(r, '回答\n' + END)
        self.assertEqual(self.collect(), 1)

    def test_no_guest_for_a_muse_that_was_never_installed(self):                      # B2 P2-6
        with patch.object(council, 'muse_aumid', return_value=''), \
                patch.object(council, 'launch_muse', side_effect=council.CouncilError('没找到')):
            r = self.hand_off('没装')
        self.assertIs(r.get('reply_watch'), False)
        self.assertEqual(council.muse_guests(), [])
        self.assertEqual(self.registry(), [])
        self.assertIn('带回', council.muse_result_text(r))

    def test_unwritable_registry_tells_the_user_to_bring_it_back_by_hand(self):       # B2 P2-6
        with patch.object(council, 'muse_register', side_effect=OSError('写不进')):
            r = self.hand_off('登记失败')
        self.assertIs(r.get('reply_watch'), False)
        text = council.muse_result_text(r)
        self.assertIn('登记失败', text)
        self.assertRegex(text, '手动|点.带回')


class RegistrySafetyTests(Base):
    def registry_path(self):
        return council._muse_registry()

    def test_one_failed_read_while_registering_never_wipes_the_others(self):          # B1 A2、B2 P2-4
        a = self.hand_off('话题甲')
        real = council.rjson
        misses = [1]

        def flaky(path, default=None):
            if str(path) == self.registry_path() and misses[0]:
                misses[0] -= 1
                return default
            return real(path, default)
        calls = []
        real_open = open

        def busy_open(path, mode='r', *args, **kw):
            if str(path) == self.registry_path() and 'r' in mode and not calls:
                calls.append(1)
                raise PermissionError('被杀毒占用')
            return real_open(path, mode, *args, **kw)
        with patch.object(council, 'rjson', flaky), patch('builtins.open', busy_open), patch.object(council.time, 'sleep'):
            b = self.hand_off('话题乙')
        self.assertEqual(sorted(i['topic'] for i in self.registry()), ['话题乙', '话题甲'])
        self.put(a, '甲\n' + END)
        self.put(b, '乙\n' + END)
        self.assertEqual(self.collect(), 2)

    def test_registry_that_cannot_be_read_at_all_fails_the_register_and_changes_nothing(self):
        self.hand_off('话题甲')
        before = Path(self.registry_path()).read_bytes()
        real_open = open

        def locked(path, mode='r', *args, **kw):
            if str(path) == self.registry_path() and 'r' in mode:
                raise PermissionError('一直占用')
            return real_open(path, mode, *args, **kw)
        with patch('builtins.open', locked), patch.object(council.time, 'sleep'):
            r = self.hand_off('话题乙')
        self.assertIs(r.get('reply_watch'), False)
        self.assertEqual(Path(self.registry_path()).read_bytes(), before)

    def test_corrupt_registry_is_archived_and_rebuilt_from_the_topics(self):          # B1「登记文件丢一条都不行」
        a, b = self.hand_off('话题甲'), self.hand_off('话题乙')
        Path(self.registry_path()).write_text('{这不是 json', encoding='utf-8')
        self.put(a, '甲\n' + END)
        self.put(b, '乙\n' + END)
        self.assertEqual(self.collect(), 2)
        self.assertEqual(self.notes('话题甲')[0]['text'], '甲')
        self.assertEqual(self.notes('话题乙')[0]['text'], '乙')
        self.assertTrue(list(self.ho_dir.glob('muse待收回.json.坏-*')))

    def test_corrupt_registry_does_not_hide_when_registering_a_new_one(self):
        self.hand_off('话题甲')
        Path(self.registry_path()).write_bytes(b'\x00\x01garbage')
        self.hand_off('话题乙')
        self.assertEqual(sorted(i['topic'] for i in self.registry()), ['话题乙', '话题甲'])

    def test_one_bad_item_does_not_block_the_others(self):                            # B2 P2-5
        a, b = self.hand_off('话题甲'), self.hand_off('话题乙')
        items = self.registry()
        council._muse_save([{'id': 'broken', 'reply_file': 1}, {'id': 'bad2', 'topic': 5, 'reply_file': 'x', 'ts': 1.0}] + items)
        self.put(a, '甲\n' + END)
        self.put(b, '乙\n' + END)
        self.assertEqual(self.collect(), 2)

    def test_a_topic_whose_flow_file_is_a_list_does_not_block_collection(self):
        a, b = self.hand_off('话题甲'), self.hand_off('话题乙')
        Path(council.REC_DIR, 'topic-' + council.thread_key('话题甲'), 'live.json').write_text('[]', encoding='utf-8')
        self.put(a, '甲\n' + END)
        self.put(b, '乙\n' + END)
        self.collect()
        self.assertEqual(self.notes('话题乙')[0]['text'], '乙')
        self.assertEqual(self.notes('话题甲')[0]['text'], '甲')                            # 话题里的带回照样在，不重复
        self.collect()
        self.assertEqual(len(self.notes('话题甲')), 1)

    def test_a_crash_between_the_note_and_the_registry_never_doubles_the_note(self):
        r = self.hand_off()
        self.put(r, '回答\n' + END)
        with patch.object(council, '_muse_save', side_effect=council.CouncilError('磁盘')):
            self.collect()
        self.assertEqual(len(self.notes()), 1)
        self.collect()
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(len(self.returned_events()), 1)

    def test_a_note_failure_is_retried_and_nothing_is_lost(self):
        r = self.hand_off()
        self.put(r, '回答\n' + END)
        with patch.object(council, 'add_topic_note', side_effect=council.CouncilError('占用')):
            self.assertEqual(self.collect(), 0)
        self.assertEqual(len(self.registry()), 1)
        self.assertEqual(self.collect(), 1)


class TopicIdentityTests(Base):
    def test_a_new_topic_with_the_same_name_never_gets_the_old_answer(self):          # B2 P2-15
        r = self.hand_off('同名')
        for ext in (0, 1):
            Path(council.thread_paths('同名')[ext]).unlink()
        council.ensure_topic('同名')                                                   # 同一秒内建好：创建时间一样，也要认得出不是原来那个
        self.put(r, '旧任务的回答\n' + END)
        self.collect()
        self.assertEqual(self.notes('同名'), [])
        self.assertEqual(self.registry() and [i for i in self.registry() if not i.get('status')], [])

    def test_two_handoffs_in_one_topic_return_in_any_order_with_their_own_links(self):
        for order in ((0, 1), (1, 0)):
            with self.subTest(order=order):
                topic = f'双份{order[0]}'
                rs = [self.hand_off(topic), self.hand_off(topic)]
                ids = [h['id'] for h in self.topic_json(topic)['handoffs']]
                flows = [i['flow_id'] for i in self.registry() if i['topic'] == topic]
                for i in order:
                    self.put(rs[i], f'回答{i}\n' + END)
                    self.assertEqual(self.collect(), 1)
                self.assertEqual([n['text'] for n in self.notes(topic)], [f'回答{i}' for i in order])
                self.assertEqual([e['handoff_id'] for e in self.returned_events(topic)], [flows[i] for i in order])
                self.assertEqual([n['request_id'] for n in self.notes(topic)], ['muse-' + ids[i] for i in order])

    def test_deleted_topic_is_dropped_quietly_with_no_return_entry(self):
        r = self.hand_off()
        self.put(r, '回答\n' + END)
        for ext in (0, 1):
            Path(council.thread_paths('论文修改')[ext]).unlink()
        self.collect()
        self.assertEqual(council.muse_returns(), [])
        self.assertEqual(council.muse_guests(), [])


class NoServiceTests(Base):
    def test_any_roundbench_call_collects_without_the_panel_service(self):            # B1 P1-4、B2 P1-1
        for tool, args in (('council_topic', {'topic': '论文修改'}), ('council_list', {}), ('council_status', {})):
            with self.subTest(tool=tool):
                topic = '论文修改' if tool == 'council_topic' else f'话题-{tool}'
                r = self.hand_off(topic)
                self.put(r, f'来自 Muse 的回答 {tool}\n' + END)
                if '_MUSE_OPP' in council.__dict__:
                    council._MUSE_OPP[:] = [0.0]
                try:
                    m.tool_call(tool, dict(args, topic=topic) if tool == 'council_topic' else args)
                except council.CouncilError:
                    pass
                self.assertEqual([n['text'] for n in self.notes(topic)], [f'来自 Muse 的回答 {tool}'])

    def test_opportunistic_collection_is_throttled_and_free_when_nothing_waits(self):
        with patch.object(council, 'rjson', side_effect=AssertionError('read')), \
                patch.object(council.os, 'listdir', side_effect=AssertionError('scan')):
            self.assertEqual(council.collect_muse_opportunistic(), 0)
        r = self.hand_off()
        self.put(r, '答\n' + END)
        with patch.object(council, 'collect_muse_replies', wraps=council.collect_muse_replies) as spy:
            council._MUSE_OPP[:] = [0.0]
            council.collect_muse_opportunistic()
            council.collect_muse_opportunistic()
            self.assertEqual(spy.call_count, 1)

    def test_the_service_does_not_leave_while_a_handoff_is_waiting(self):              # B2 P1-1
        self.assertFalse(council.muse_service_needed())
        self.hand_off()
        self.assertTrue(council.muse_service_needed())
        self.tick(25 * 3600)
        self.assertFalse(council.muse_service_needed(), '一天以上没人理的交接不再拖住服务（下次调用照样会顺手收）')
        source = Path(council.__file__).read_text(encoding='utf-8')
        watchdog = source.split('def watchdog():', 1)[1].split('def refresher', 1)[0]
        self.assertIn('muse_service_needed()', watchdog)

    def test_a_service_idle_loop_keeps_running_with_a_handoff_waiting(self):
        source = Path(council.__file__).read_text(encoding='utf-8')
        loop = source.split('def refresher():', 1)[1].split('def backfiller', 1)[0]
        self.assertIn('muse_sync_panel()', loop)

    def test_old_process_overwriting_the_panel_data_is_repaired(self):                # B2 P2-9
        self.hand_off()
        with patch.object(council, '_publish_script', lambda path, text: Path(path).write_text(text, encoding='utf-8') or True):
            council.write_panel()
            Path(council.PANEL_DATA).write_text('window.COUNCIL_DATA = {"jobs": []};\n', encoding='utf-8')
            self.assertTrue(council.muse_sync_panel())
            data = json.loads(Path(council.PANEL_DATA).read_text(encoding='utf-8').split('=', 1)[1].strip().rstrip(';'))
            self.assertEqual([g['id'] for g in data['guests']], ['muse'])
            self.assertFalse(council.muse_sync_panel())                               # 已经对了：不再写


class HandoffRecordTests(Base):
    def test_handoff_entry_remembers_who_handed_it_off(self):
        self.hand_off(source='codex')
        self.assertEqual(self.topic_json('论文修改')['handoffs'][0]['from'], 'codex')
        self.assertTrue(self.registry()[0]['topic_created'])
        self.assertTrue(self.registry()[0]['key'])


class ExtraSafetyTests(Base):
    def test_a_topic_text_that_was_busy_is_completed_on_the_next_round(self):
        r = self.hand_off()
        self.put(r, '完整回答\n【完】')
        real, busy = council.write_atomic, [True]
        def write(path, data, *args, **kwargs):
            return False if busy[0] and str(path).endswith('.md') else real(path, data, *args, **kwargs)
        with patch.object(council, 'write_atomic', write):
            self.collect()
            self.assertEqual([i for i in council._muse_items() if i.get('status')], [])   # 正文没写上，不能算已经带回
            busy[0] = False
            self.tick(10)
            self.collect()
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(self.md().count('完整回答'), 1)
        self.assertEqual([i['status'] for i in council._muse_items()], ['returned'])

    def test_the_panel_data_is_rewritten_after_the_lock_is_released(self):
        r = self.hand_off()
        self.put(r, '完整回答\n【完】')
        free = []
        def changed():
            with council.file_lock(council._muse_registry() + '.lock', wait=False):
                free.append(True)
        with patch.object(council, '_muse_guests_changed', changed):
            self.collect()
        self.assertEqual(free, [True])

    def test_updating_twice_or_after_a_half_done_update_never_doubles_the_text(self):
        r = self.hand_off()
        self.put(r, '半篇')
        self.collect()
        self.tick(QUIET + 1)
        self.collect()
        rid = self.notes()[0]['request_id']
        self.assertTrue(council.update_topic_note('论文修改', rid, '全文'))
        self.assertFalse(council.update_topic_note('论文修改', rid, '全文'))
        note = dict(self.notes()[0], text='全文')
        council._replace_return_block(council.thread_paths('论文修改')[1], note, note)   # Markdown 已经是新的：什么也不做
        self.assertEqual((self.md().count('全文'), self.md().count('半篇')), (1, 0))

    def test_markdown_that_lost_the_old_block_still_gets_the_new_text_once(self):
        r = self.hand_off()
        self.put(r, '半篇')
        self.collect()
        self.tick(QUIET + 1)
        self.collect()
        rid = self.notes()[0]['request_id']
        Path(council.thread_paths('论文修改')[1]).write_text('', encoding='utf-8')
        council.update_topic_note('论文修改', rid, '全文补上')
        self.assertEqual(self.md().count('全文补上'), 1)

    def test_topic_updated_time_moves_on_return_and_on_update(self):
        r = self.hand_off()
        before = self.topic_json('论文修改')['updated']
        with patch.object(council, 'now', lambda: '2031-01-01 00:00:00'):
            self.put(r, '半篇')
            self.collect()
            self.tick(QUIET + 1)
            self.collect()
        self.assertEqual(self.topic_json('论文修改')['updated'], '2031-01-01 00:00:00')
        self.assertNotEqual(before, '2031-01-01 00:00:00')

    def test_guests_survive_a_registry_that_is_locked_for_a_moment(self):
        self.hand_off()
        self.assertEqual(len(council.muse_guests(self.clock[0])), 1)
        real_open = open

        def locked(path, mode='r', *args, **kw):
            if str(path) == council._muse_registry() and 'r' in mode:
                raise PermissionError('占用')
            return real_open(path, mode, *args, **kw)
        with patch('builtins.open', locked):
            self.assertEqual(len(council.muse_guests(self.clock[0])), 1)                  # 小窗不闪一下就没了

    def test_cli_calls_collect_too(self):
        r = self.hand_off()
        self.put(r, '命令行也收\n' + END)
        council._MUSE_OPP[:] = [0.0]
        with patch.object(council, 'list_records', create=True, return_value=[]):
            try:
                council.main(['version'])
            except SystemExit:
                pass
        self.assertEqual([n['text'] for n in self.notes()], ['命令行也收'])

    def test_live_snapshot_carries_the_new_guest_fields(self):
        self.hand_off()
        g = council.live_snapshot()['guests'][0]
        self.assertEqual((g['id'], g['state']), ('muse', 'out'))
        self.assertTrue({'since', 'seen', 'handoff', 'job', 'topic'} <= set(g))

    def test_old_registry_items_from_v4_11_are_still_understood(self):
        r = self.hand_off()
        items = self.registry()
        for key in ('topic_created', 'key', 'noted', 'obs', 'status', 'res'):
            items[0].pop(key, None)
        council._muse_save(items)
        self.assertEqual(council.muse_guests(self.clock[0])[0]['state'], 'out')
        self.put(r, '旧登记也收\n' + END)
        self.assertEqual(self.collect(), 1)

    def test_ledger_is_capped_but_waiting_items_are_never_dropped(self):
        waiting = self.hand_off('一直在等')
        items = self.registry()
        for i in range(council.MUSE_LEDGER_MAX + 10):
            items.append({'id': f'old{i}', 'topic': '论文修改', 'reply_file': waiting['reply_file'], 'ts': self.clock[0], 'status': 'returned',
                          'res': {'at': self.clock[0]}})
        council._muse_save(items)
        self.hand_off('又一份')
        left = self.registry()
        self.assertLessEqual(len(left), council.MUSE_LEDGER_MAX + 1)
        self.assertEqual(sorted(i['topic'] for i in left if not i.get('status')), ['一直在等', '又一份'])


class StatsHandoffTests(Base):
    def stats(self):
        council._HANDOFF_MEM.clear()
        return council.build_stats(str(self.records), out=False, cache=False)

    def test_return_time_goes_to_the_right_handoff_when_the_later_one_returns_first(self):  # B2 P2-7
        topic = '统计'
        a, b = self.hand_off(topic), self.hand_off(topic)
        self.tick(100)
        self.put(b, 'B\n' + END)
        self.collect()
        ids = [h['id'] for h in self.topic_json(topic)['handoffs']]
        hs = {x['i']: x['r'] is not None for x in self.stats()['handoffs']}
        self.assertEqual([hs[i] for i in ids], [False, True])

    def test_many_handoffs_in_one_topic_are_all_counted(self):
        topic = '很多次'
        for i in range(25):                                    # 25 次交出、25 次带回：流水只留 40 条，只剩 20 次
            r = self.hand_off(topic)
            self.put(r, f'答{i}\n' + END)
            self.collect()
        hs = self.stats()['handoffs']
        self.assertEqual((len(hs), sum(x['r'] is not None for x in hs)), (25, 25))

    def test_a_flow_file_that_cannot_be_read_once_is_not_cached_as_empty(self):
        self.hand_off('偶发')
        real = council.rjson
        key = 'topic-' + council.thread_key('偶发')

        def flaky(path, default=None):
            if str(path).endswith('live.json') and key in str(path):
                return default
            return real(path, default)
        with patch.object(council, 'rjson', flaky):
            self.stats()
        self.assertEqual(len(self.stats()['handoffs']), 1)

    def test_one_broken_topic_does_not_stop_the_statistics(self):
        self.hand_off('好的')
        bad = Path(council.REC_DIR, 'topic-bad-' + 'x' * 8)
        bad.mkdir()
        (bad / 'live.json').write_text('[]', encoding='utf-8')
        with patch.object(council, 'rjson', side_effect=lambda p, d=None: [] if str(p).endswith('live.json') and 'bad-' in str(p) else json.loads(Path(p).read_text(encoding='utf-8-sig')) if Path(p).exists() else d):
            self.assertEqual(len(self.stats()['handoffs']), 1)

    def test_failed_handoff_is_marked_as_ended(self):
        r = self.hand_off('失败')
        self.put(r, bytes(range(128, 256)) * 6 + b'\xff\xfe\xfd')
        self.collect()
        self.tick(QUIET + 1)
        self.collect()
        (h,) = self.stats()['handoffs']
        self.assertEqual(h.get('x'), 'failed')


if __name__ == '__main__':
    unittest.main()
