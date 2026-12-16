"""一次输出只读取一份配置，下一次输出立即使用新语言。"""
import json
import unittest
from unittest.mock import patch

from test_seen import CouncilEnv
import council as C


class TextConfigTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.enterContext(patch.object(C, 'HOME', str(self.root)))

    def render(self, lang, fn, *args):
        panel = {'lang': lang} if lang else {}
        (self.root / 'config.json').write_text(json.dumps({'panel': panel}), encoding='utf-8')
        with patch.object(C, 'load_cfg', wraps=C.load_cfg) as load:
            text = fn(*args)
        load.assert_called_once_with()
        return text

    def test_threads_read_config_once_including_unreadable_topics(self):
        for i in range(3):
            (self.topics / f'{i}.json').write_text(json.dumps({'name': str(i), 'sessions': {}}), encoding='utf-8')
        (self.topics / 'broken.json').write_text('{', encoding='utf-8')
        self.assertEqual(self.render(None, C.threads_text).count('参与：'), 3)
        self.assertIn('broken.json　Topic record unreadable', self.render('en', C.threads_text))
        self.assertEqual(self.render('ko', C.threads_text).count('참여:'), 3)

    def test_list_reads_config_once_for_all_status_and_progress_labels(self):
        for i in range(3):
            name = self.record(f'20260101-11000{i}-问-a', state='running')
            C.save_json(str(self.records / name / 'status.json'),
                        dict(state='running', started=C.now(), ag_starting=True))
        self.assertEqual(self.render(None, C.list_text).count('进行中　正在启动 Antigravity'), 3)
        self.assertEqual(self.render('en', C.list_text).count('Running　Starting Antigravity'), 3)
        self.assertEqual(self.render('ko', C.list_text).count('진행 중　Antigravity 시작 중'), 3)

    def test_status_reads_config_once_including_error_and_files(self):
        d = self.records / self.record('20260101-110000-问-a')
        C.save_json(str(d / 'status.json'), dict(state='error', progress='出错', error='test', transcript='log'))
        self.assertIn('错误：test', self.render(None, C.status_text, str(d)))
        self.assertIn('Status: Error  Progress: Error', self.render('en', C.status_text, str(d)))
        self.assertIn('전체 기록: log', self.render('ko', C.status_text, str(d)))
