import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mcp_server as m


class HandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='handoff & ')
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        paths = patch.multiple(m.C, TOPIC_DIR=str(Path(tmp.name) / 'topics'), REC_DIR=str(Path(tmp.name) / 'records'),
                               PANEL_ON=False, ensure_taskbar=lambda: None)
        paths.start()
        self.addCleanup(paths.stop)
        self.brief = '项目 A & B\n已完成 50%（含 # 和 ?）\n下一步：核对 🔍'
        self.args = {'project_dir': self.folder, 'brief': self.brief}

    def test_registered_tool_defaults_to_local_preview(self):
        self.assertIn('council_handoff', {tool['name'] for tool in m.TOOLS})
        with patch.object(m, 'open_claude_link') as open_link:
            for extra in ({}, {'topic': '待建话题'}):
                text, failed = m.tool_call('council_handoff', dict(self.args, **extra))
                self.assertFalse(failed)
                self.assertEqual(text.split('\n\n交接简报\n\n', 1)[1], self.brief)
        open_link.assert_not_called()
        self.assertFalse(Path(m.C.TOPIC_DIR).exists())

    def test_requested_launch_contains_only_draft_and_folder(self):
        with patch.object(m.C, 'IS_WIN', True), patch.object(m.os, 'startfile', create=True) as open_link:
            text, failed = m.tool_call('council_handoff', dict(self.args, open_desktop=True))
        self.assertFalse(failed)
        self.assertIn('已请求', text)
        url = urlsplit(open_link.call_args.args[0])
        self.assertEqual((url.scheme, url.netloc, url.path), ('claude', 'code', '/new'))
        draft = text.split('\n\n交接简报\n\n', 1)[1]
        self.assertEqual(parse_qs(url.query), {'q': [draft], 'folder': [self.folder]})
        self.assertIn(self.brief, draft)
        topic_file, = Path(m.C.TOPIC_DIR).glob('*.json')
        topic = m.C.read_topic(str(topic_file))
        self.assertIn(f'topic="{topic["name"]}"', draft)
        self.assertFalse(topic.get('handoffs'))
        self.assertFalse(Path(m.C.REC_DIR).exists())

    def test_copy_creates_or_reuses_a_return_topic_in_each_language_without_opening_claude(self):
        known = set()
        with patch.object(m, 'open_claude_link') as launch, patch.object(m.C, 'topic_flow') as flow:
            for lang, label, footer in (('zh', '预览', '做完以后'), ('en', 'Preview', 'When you finish'),
                                        ('ko', '미리보기', '작업을 마치면')):
                with self.subTest(lang=lang), patch.object(m.C, 'load_cfg', return_value={'panel': {'lang': lang}}):
                    preview, failed = m.handoff(self.args)
                    self.assertFalse(failed)
                    self.assertIn(label, preview)
                    self.assertIn('mode="copy"', preview)
                    self.assertEqual(set(Path(m.C.TOPIC_DIR).glob('*.json')), known)
                    short, failed = m.handoff(dict(self.args, mode='copy', open_desktop=True))
                    self.assertFalse(failed)
                    topics = set(Path(m.C.TOPIC_DIR).glob('*.json'))
                    added, = topics - known
                    known = topics
                    name = m.C.read_topic(str(added))['name']
                    self.assertTrue(short.startswith(self.brief))
                    self.assertIn(f'topic="{name}"', short)
                    self.assertIn(footer, short)
                    long = 'long brief ' * 2000
                    full, failed = m.handoff(dict(self.args, brief=long, mode='copy', topic=name))
                    self.assertFalse(failed)
                    self.assertEqual(full, long + short[len(self.brief):])
                    self.assertEqual(set(Path(m.C.TOPIC_DIR).glob('*.json')), known)
        launch.assert_not_called()
        flow.assert_not_called()

    def test_copy_cannot_launch_other_targets(self):
        with patch.object(m.C, 'handoff_to') as other, patch.object(m, 'open_claude_link') as claude:
            for target in ('codex', 'antigravity'):
                with self.assertRaisesRegex(m.C.CouncilError, 'copy'):
                    m.handoff(dict(self.args, mode='copy', target=target, open_desktop=True))
        other.assert_not_called()
        claude.assert_not_called()
        self.assertFalse(Path(m.C.TOPIC_DIR).exists())

    def test_nonzero_platform_launcher_exit_reports_failure(self):
        opener = m.open_claude_link
        def open_non_windows(url):
            with patch.object(m.C, 'IS_WIN', False):
                opener(url)
        with patch.object(m, 'open_claude_link', open_non_windows), \
                patch.object(m.subprocess, 'run', side_effect=subprocess.CalledProcessError(2, 'opener')) as launch:
            text, failed = m.tool_call('council_handoff', dict(self.args, open_desktop=True))
        self.assertTrue(launch.call_args.kwargs['check'])
        self.assertTrue(failed)
        self.assertNotIn('已请求', text)
        self.assertIn(self.brief, text)

    def test_launcher_fails_with_usable_preview(self):
        with patch.object(m, 'open_claude_link', side_effect=OSError('no handler')):
            text, failed = m.tool_call('council_handoff', dict(self.args, open_desktop=True))
        self.assertTrue(failed)
        self.assertIn(self.brief, text)
        self.assertIn('复制', text)

    def test_overlong_brief_is_kept_whole_for_pasting(self):
        long_text = '请核实此项 ' * 4000
        with patch.object(m, 'open_claude_link') as open_link, patch.object(m.C, 'topic_flow') as flow:
            text, failed = m.tool_call('council_handoff', dict(self.args, brief=long_text, open_desktop=True, topic='long'))
        flow.assert_not_called()
        topic_file, = Path(m.C.TOPIC_DIR).glob('*.json')
        self.assertEqual(m.C.read_topic(str(topic_file))['name'], 'long')
        self.assertIn('topic="long"', text)
        self.assertFalse(failed)
        self.assertEqual(parse_qs(urlsplit(open_link.call_args.args[0]).query), {'folder': [self.folder]})
        self.assertIn(long_text, text)

    def test_existing_topic_instruction_counts_toward_both_claude_link_limits(self):
        import json
        topic = '主题 "A" / 한글'
        m.C.ensure_topic(topic)
        jp, _, _ = m.C.thread_paths(topic)
        info = m.C.require_topic(jp)
        info['turns'] = [{'question':'Old question sentinel', 'answer':'Old reply sentinel'}]
        m.C.save_topic(jp, info)
        with patch.object(m, 'open_claude_link') as launch:
            for brief in ('continue', 'x' * 12998, '研' * 3280, '😀' * 6500):
                with self.subTest(length=len(brief)):
                    text, failed = m.handoff(dict(self.args, brief=brief, topic=topic, open_desktop=True))
                    self.assertFalse(failed)
                    url = launch.call_args.args[0]
                    self.assertLess(len(url), 30000)
                    self.assertIn('已请对方先读话题', text)
                    draft = text.split('\n\n交接简报\n\n')[1]
                    call = 'council_topic(topic=' + json.dumps(topic,ensure_ascii=False) + ')'
                    self.assertIn(call, draft.splitlines()[0])
                    self.assertEqual(draft.count(call), 1)
                    self.assertNotIn('Old reply sentinel', draft)
                    q = parse_qs(urlsplit(url).query).get('q')
                    if brief == 'continue':
                        self.assertEqual(q, [draft])
                        self.assertLessEqual(len(q[0].encode('utf-16-le')) // 2, 13000)
                    else:
                        self.assertIsNone(q)
                        self.assertIn(brief, draft)

    def test_invalid_folder_does_not_open_a_different_project(self):
        with patch.object(m, 'open_claude_link') as open_link:
            text, failed = m.tool_call('council_handoff', dict(self.args, project_dir=os.path.join(self.folder, 'missing'), open_desktop=True))
        open_link.assert_not_called()
        self.assertTrue(failed)
        self.assertIn(self.brief, text)
        self.assertNotIn('复制', text)
        self.assertFalse(Path(m.C.TOPIC_DIR).exists())


if __name__ == '__main__':
    unittest.main()
