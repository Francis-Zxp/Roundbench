import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_seen import CouncilEnv
import council as C


class HandoffRecoveryTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        local = patch.multiple(C, HOME=str(self.root), PANEL_ON=False, DEPTH=0)
        for name in ('launch_codex', 'launch_antigravity'):
            self.enterContext(patch.object(C, name, side_effect=AssertionError(name)))
        local.start()
        self.addCleanup(local.stop)

    def language(self, lang):
        (self.root / 'config.json').write_text(json.dumps({'panel': {'lang': lang}}), encoding='utf-8')

    def test_localized_footer_preserves_original_topic_and_tool_arguments(self):
        topic = '手册 "A" / 예시'
        arg = 'topic=' + json.dumps(topic, ensure_ascii=False)
        for lang, heading, action in [('zh', '做完以后', '点“带回”'), ('en', 'When you finish', 'Bring back'),
                                      ('ko', '작업을 마치면', '가져오기')]:
            with self.subTest(lang=lang):
                self.language(lang)
                tool = C.handoff_footer('claude', topic, True)
                for word in (heading, topic, 'council_handoff', 'mode="return"', arg, 'brief', 'files'):
                    self.assertIn(word, tool)
                manual = C.handoff_footer('antigravity', topic, False)
                for word in (heading, topic, 'Antigravity', action):
                    self.assertIn(word, manual)

    def test_draft_preview_does_not_create_or_deliver_a_topic(self):
        for topic in (None, 'missing'):
            self.assertEqual(C.claude_handoff_draft('Edited body', topic), ('', 'Edited body'))
        self.assertEqual(list(self.topics.iterdir()), [])
        C.ensure_topic('existing')
        name, draft = C.claude_handoff_draft('Edited body', 'existing')
        self.assertEqual(name, 'existing')
        self.assertIn('topic="existing"', draft)
        self.assertNotIn('handoffs', C.require_topic(C.thread_paths(name)[0]))

    def test_standalone_record_binds_same_return_topic_for_short_and_long_drafts(self):
        record = self.record('20261130-104001-问-手册')
        with patch.object(C, 'topic_flow') as delivered:
            for i, brief in enumerate(('short', '긴 초안 ' * 5000)):
                body = {'target': 'claude', 'record': record, 'brief': brief, 'request_id': f'draft-{i}'}
                status, result = C._panel_submit('/api/handoff', body, None)
                self.assertEqual((status, result['state'], result['topic']), (200, 'draft', record))
                self.assertTrue(result['brief'].startswith(brief))
                self.assertIn(f'topic="{record}"', result['brief'])
                self.assertEqual(C.claude_handoff_draft(result['brief'], record, create=True), (record, result['brief']))
                self.assertEqual(C._panel_submit('/api/handoff', body, None), (status, result))
            delivered.assert_not_called()
        self.assertNotIn('handoffs', C.require_topic(C.thread_paths(record)[0]))
        self.assertEqual(C.add_topic_note(record, 'result', 'Claude'), record)

    def test_record_with_a_topic_reuses_its_original_name(self):
        name = '논문 / Paper'
        record = self.record('20261130-104002-问-Paper', thread=name)
        C.ensure_topic(name)
        body = {'target': 'claude', 'record': record, 'title': 'display title', 'brief': 'continue'}
        result = C._panel_action('/api/handoff', body, None)
        self.assertEqual(result['topic'], name)
        self.assertIn(f'topic="{name}"', result['brief'])
        self.assertEqual(len(list(self.topics.glob('*.json'))), 1)

    def test_invalid_record_cannot_create_a_return_topic(self):
        self.record('20261130-104002-问-词')
        for short in ('latest', '104002', '../escaped'):
            with self.subTest(record=short), self.assertRaises(C.CouncilError):
                C._panel_action('/api/handoff', {'target': 'claude', 'record': short, 'brief': 'text'}, None)
        self.assertEqual(list(self.topics.iterdir()), [])

    def handoff_fixture(self, turns=1, notes=1):
        topic = '复核 "A" / 연구'
        C.ensure_topic(topic)
        jp, _, _ = C.thread_paths(topic)
        info = C.require_topic(jp)
        info['turns'] = [dict(at=f'2026-12-01 12:{i:02d}:00', to='Codex', question=f'Q{i:02d} unique',
                              answer=f'A{i:02d} answer ' + '甲' * 1600) for i in range(turns)]
        info['notes'] = [dict(at='2026-12-02 13:00:00', text=f'NOTE{i} ' + '乙' * 1700) for i in range(notes)]
        C.save_topic(jp, info)
        return topic

    def test_with_tools_both_file_targets_and_claude_start_with_one_quoted_timeline_call(self):
        topic = self.handoff_fixture()
        call = 'council_topic(topic=' + json.dumps(topic, ensure_ascii=False) + ')'
        for lang, phrase in [('zh', '已请对方先读话题'), ('en', 'read the topic first'), ('ko', '먼저 주제를 읽도록')]:
            self.language(lang)
            for target in ('claude', 'codex', 'antigravity'):
                with self.subTest(lang=lang, target=target), patch.multiple(C, HANDOFF_DIR=str(self.root / 'handoff'),
                        is_preview=lambda: True, codex_has_council=lambda: True, ag_has_council=lambda: True):
                    if target == 'claude':
                        _, text = C.claude_handoff_draft('task', topic)
                        self.assertEqual(C.claude_handoff_draft(text, topic), (topic, text))
                    else:
                        result = C.handoff_to(target, 'task', topic=topic)
                        text = Path(result['file']).read_text(encoding='utf-8')
                        self.assertIn(phrase, C.handoff_result_text(result))
                    self.assertIn(call, text.splitlines()[0])
                    self.assertEqual(text.count(call), 1)
                    self.assertNotIn('Q00 unique', text)
                    self.assertNotIn('NOTE0', text)

    def test_file_history_keeps_first_latest_and_return_within_a_single_budget(self):
        import re
        topic = self.handoff_fixture(24, 3)
        for target in ('codex', 'antigravity'):
            for lang, omitted, label in [('zh', r'已略去 (\d+) 条', '已附上话题前情'),
                                         ('en', r'(\d+) items omitted', 'Topic history is attached'),
                                         ('ko', r'항목 (\d+)개 생략', '이전 대화를 첨부')]:
                self.language(lang)
                with self.subTest(target=target, lang=lang), patch.multiple(C, HANDOFF_DIR=str(self.root / 'handoff'),
                        is_preview=lambda: True, codex_has_council=lambda: False, ag_has_council=lambda: False):
                    r = C.handoff_to(target, 'task', topic=topic)
                    text = Path(r['file']).read_text(encoding='utf-8')
                    footer = C.handoff_footer(target, topic, False)
                    self.assertTrue(text.startswith('task\n\n') and text.endswith(footer))
                    history = text[len('task\n\n'):-len(footer)]
                    self.assertLessEqual(len(history), 8000)
                    for mark in ('Q00 unique', 'Q23 unique', 'A23 answer', 'NOTE2'):
                        self.assertEqual(history.count(mark), 1)
                    present = len(re.findall(r'Q\d\d unique|NOTE\d', history))
                    self.assertEqual(int(re.search(omitted, history)[1]), 27 - present)
                    self.assertIn(label, C.handoff_result_text(r))
                    repeat = C.handoff_to(target, text, topic=topic)
                    self.assertEqual(Path(repeat['file']).read_text(encoding='utf-8'), text)

    def test_card_scope_and_empty_topic_do_not_append_another_history(self):
        topic = self.handoff_fixture()
        with patch.multiple(C, HANDOFF_DIR=str(self.root / 'handoff'), is_preview=lambda: True, codex_has_council=lambda: False):
            result = C._panel_action('/api/handoff', {'target':'codex', 'topic':topic, 'brief':'Q00 unique', 'history_in_brief':True}, None)
            text = Path(result['file']).read_text(encoding='utf-8')
            self.assertEqual(text.count('Q00 unique'), 1)
            self.assertNotIn('NOTE0', text)
            for has_tool in (False, True):
                with patch.object(C, 'codex_has_council', return_value=has_tool):
                    r = C.handoff_to('codex', 'task', topic='empty')
                    self.assertEqual(r['context'], '')
                    self.assertEqual(Path(r['file']).read_text(encoding='utf-8'), 'task' + C.handoff_footer('codex', 'empty', has_tool))
            self.assertEqual(C.claude_handoff_draft('task', 'empty')[1], 'task' + C.handoff_footer('claude', 'empty', True))

    def test_archived_turn_and_return_only_topic_are_available_on_handoff(self):
        topic = self.handoff_fixture(0, 0)
        jp, md, _ = C.thread_paths(topic)
        info = C.require_topic(jp)
        del info['turns']
        C.save_topic(jp, info)
        Path(md).write_text('## 2026-12-01 10:00:00 · User → Claude\n\nArchiveQ\n\n### 回复\n\nArchiveA\n', encoding='utf-8')
        self.assertIn('council_topic(', C.claude_handoff_draft('task', topic)[1].splitlines()[0])
        with patch.multiple(C, HANDOFF_DIR=str(self.root / 'handoff'), is_preview=lambda: True, ag_has_council=lambda: False):
            draft = C.handoff_to('antigravity', 'task', topic=topic)
            self.assertIn('ArchiveA', Path(draft['file']).read_text(encoding='utf-8'))
            self.handoff_fixture(0, 1)
            draft = C.handoff_to('antigravity', 'task', topic=topic)
            self.assertIn('NOTE0', Path(draft['file']).read_text(encoding='utf-8'))

    def test_unknown_status_gives_same_id_and_read_only_check_in_each_language(self):
        rid = self.record("20261130-104003-问-Kim's")
        directory = self.records / rid
        with patch.object(C, 'spawn_runner') as rerun:
            for lang, label in [('zh', '再查进度'), ('en', 'Check status'), ('ko', '진행 상태 확인')]:
                self.language(lang)
                for why in ('unreadable', 'timeout'):
                    with self.subTest(lang=lang, reason=why):
                        text = C.result_text(directory, {'state': 'unknown', 'stale_reason': why})
                        self.assertIn(label, text)
                        self.assertIn(f'council_status(id="{rid}")', text)
                        self.assertIn("council status '20261130-104003-问-Kim''s'", text)
            rerun.assert_not_called()

    def test_exit_points_to_transcript_and_completed_seats_before_round_is_flushed(self):
        rid = self.record('20261130-104004-辩-设计', kind='debate')
        directory = self.records / rid
        transcript = directory / 'transcript.md'
        transcript.write_text('# 会商记录\n', encoding='utf-8')
        saved = directory / 'round-0.json'
        saved.write_text(json.dumps({'甲': {'text': 'first statement'}}), encoding='utf-8')
        failed = directory / 'round-1.json'
        failed.write_text(json.dumps({'甲': {'error': 'failed'}}), encoding='utf-8')
        with patch.object(C, 'spawn_runner') as rerun:
            for lang, label in [('zh', '查看记录'), ('en', 'View record'), ('ko', '기록 보기')]:
                self.language(lang)
                for st in ({'state': 'interrupted'}, {'state': 'running', 'stale_reason': 'exited'}):
                    with self.subTest(lang=lang, status=st):
                        text = C.result_text(directory, st)
                        self.assertIn(label, text)
                        self.assertIn(str(transcript), text)
                        self.assertIn(str(saved), text)
                        self.assertNotIn(str(failed), text)
                        self.assertNotIn('council_status', text)
            rerun.assert_not_called()

    def test_exit_before_first_statement_links_existing_record(self):
        rid = self.record('20261130-104005-问-中断')
        directory = self.records / rid
        text = C.result_text(directory, {'state': 'interrupted'})
        self.assertIn(str(directory), text)
        self.assertNotIn('transcript.md', text)
        self.assertNotIn('已保存的发言', text)


if __name__ == '__main__':
    unittest.main()
