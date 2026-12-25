"""v4.11.1：面板数据和 /api/live 里的 guests（正在替我们干活的 Muse）。测试里不打开任何程序。"""
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import council
from test_muse import MuseCase


class GuestTests(MuseCase):
    def test_no_handoff_means_empty_guests(self):
        self.assertEqual(council.muse_guests(), [])
        self.assertEqual(council.live_snapshot()['guests'], [])

    def test_handoff_registers_a_working_guest_with_the_agreed_shape(self):
        r = self.hand_off('论文修改')
        g = council.muse_guests()
        self.assertEqual(len(g), 1)
        self.assertEqual({k: g[0][k] for k in ('id', 'state', 'topic', 'job')},
                         {'id': 'muse', 'state': 'out', 'topic': '论文修改', 'job': 'topic-' + council.thread_key('论文修改')})
        self.assertIsInstance(g[0]['since'], int)
        self.assertEqual(g[0]['handoff'], self.registry()[0]['id'])
        self.assertTrue(r['reply_file'])
        self.assertEqual(council.live_snapshot()['guests'], g)   # /api/live 和面板数据是同一份

    def test_two_pending_handoffs_are_two_guests(self):
        self.hand_off('话题甲')
        self.hand_off('话题乙')
        self.assertEqual(sorted(x['topic'] for x in council.muse_guests()), ['话题乙', '话题甲'])

    def test_guest_turns_late_after_sixty_minutes_and_stays_while_the_wait_continues(self):
        self.hand_off()
        t = self.registry()[0]['ts']
        self.assertEqual(council.muse_guests(t + 3599)[0]['state'], 'out')
        self.assertEqual(council.muse_guests(t + 3601)[0]['state'], 'late')   # v4.12：不再从列表里消失
        self.assertEqual(len(self.registry()), 1)   # 仍在等待收回

    def test_guest_leaves_when_the_reply_is_collected(self):
        r = self.hand_off()
        self.assertEqual(len(council.muse_guests()), 1)
        self.write_reply(r, '好的，改完了。\n【完】')
        self.assertEqual(council.collect_muse_replies(), 1)
        self.assertEqual(council.muse_guests(), [])

    def test_guest_leaves_when_the_topic_is_gone(self):
        self.hand_off()
        Path(council.thread_paths('论文修改')[0]).unlink()
        council.collect_muse_replies()
        self.assertEqual(council.muse_guests(), [])

    def test_handoff_and_collection_refresh_the_panel_data_right_away(self):
        with patch.object(council, 'write_panel') as write:
            r = self.hand_off()
            self.assertTrue(write.called)
            write.reset_mock()
            self.write_reply(r, '完成\n【完】')
            council.collect_muse_replies()
            self.assertTrue(write.called)

    def test_panel_data_carries_guests_and_a_bad_registry_never_breaks_it(self):
        self.hand_off()
        with patch.object(council, 'PANEL_ON', True), patch.object(council, 'PANEL_DATA', str(self.root / '面板数据.js')), \
                patch.object(council, '_publish_script', lambda path, text: Path(path).write_text(text, encoding='utf-8') or True):
            self.assertTrue(council.write_panel())
            body = Path(self.root / '面板数据.js').read_text(encoding='utf-8')
            data = json.loads(body.split('=', 1)[1].strip().rstrip(';'))
            self.assertEqual([g['id'] for g in data['guests']], ['muse'])
            with patch.object(council, 'muse_guests', side_effect=ValueError):
                self.assertEqual(council._safe_guests(), [])


if __name__ == '__main__':
    unittest.main()
