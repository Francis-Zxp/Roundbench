"""离屏轮询的时间解析，不访问记录目录。"""
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class WidgetTimeTests(unittest.TestCase):
    def test_live_poll_reuses_dates_but_rechecks_local_time(self):
        rows = {str(i): {'finished': f'1997-03-19 04:{i // 60:02}:{i % 60:02}'} for i in range(300)}
        info = {'outcomes': rows}
        topics = {'scan': 1000, 'candidates': {}}
        with (patch.object(widget, 'PREVIEW', False), patch.object(widget, 'record_json', return_value={}) as read,
              patch.object(widget.os, 'scandir', side_effect=AssertionError),
              patch.object(widget.time, 'strptime', wraps=time.strptime) as parse):
            widget.read_live(info, 1000, topics)
            read.assert_not_called()
            with patch.object(widget.time, 'mktime', return_value=990):
                widget.read_live(info, 1001, topics)
                self.assertEqual(read.call_count, 300)
                widget.read_live(info, 1011, topics, elapsed=1002)
            self.assertEqual(read.call_count, 300)
            self.assertLessEqual(parse.call_count, 300)
        for invalid in (None, {}, [], '1997-02-30 00:00:00'):
            self.assertIsNone(widget.parse_time(invalid))
