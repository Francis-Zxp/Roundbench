"""面板热刷新只核对摘录签名和实际存在的传递记录。"""
import os
import unittest
from unittest.mock import patch

from test_seen import CouncilEnv
import council as C


class IndexRefreshTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.enterContext(patch.object(C, 'HOME', str(self.root)))

    def test_absent_flow_skips_resolution_but_new_mirrors_are_visible(self):
        with patch.object(C, 'record_file', wraps=C.record_file) as resolve:
            self.assertEqual(C._topic_history('a'), [])
            resolve.assert_not_called()
        folder = self.records / 'topic-a'
        folder.mkdir()
        for i, name in enumerate(('status.json', 'live.json')):
            C.wjson(folder / name, {'flow': [{'id': f'topic-a:{i + 1}'}]})
        self.assertEqual(C._topic_history('a'), [{'id': 'topic-a:1'}, {'id': 'topic-a:2'}])

    def test_warm_index_only_resolves_changed_excerpts(self):
        files = []
        for kind, name in [('ask', 'answer.md'), ('debate', 'summary.md')]:
            path = self.records / self.record(kind, kind=kind) / name
            path.write_text('first', encoding='utf-8')
            files.append(path)
        def excerpts():
            return {r['kind']: r['excerpt'] for r in C.build_index()['records']}
        self.assertEqual(excerpts(), {'ask': 'first', 'debate': 'first'})
        with patch.object(C, 'record_file', wraps=C.record_file) as resolve:
            self.assertEqual(excerpts(), {'ask': 'first', 'debate': 'first'})
            resolve.assert_not_called()
            files[0].write_text('updated', encoding='utf-8')
            self.assertEqual(excerpts(), {'ask': 'updated', 'debate': 'first'})
            resolve.assert_called_once_with(str(files[0].parent), files[0].name)
        files[1].unlink()
        self.assertEqual(excerpts()['debate'], '')
        files[1].write_text('restored', encoding='utf-8')
        self.assertEqual(excerpts()['debate'], 'restored')

    def test_warm_excerpt_rejects_reparse_point_even_with_matching_signature(self):
        folder = self.records / self.record('a')
        path = folder / 'answer.md'
        path.write_text('original', encoding='utf-8')
        self.assertEqual(C.build_index()['records'][0]['excerpt'], 'original')
        plain = C._plain_sig
        def redirected(p):
            if p == str(path):
                raise C.CouncilError('redirected')
            return plain(p)
        with patch.object(C, '_plain_sig', redirected):
            self.assertEqual(C.build_index()['records'][0]['excerpt'], '')

    def test_index_checks_topic_root_once_and_rejects_redirected_markdown(self):
        for key in ('one', 'two', 'three'):
            C.wjson(self.topics / (key + '.json'), {'name': key, 'sessions': {}})
            (self.topics / (key + '.md')).write_text('## 2026-01-01 00:00:00\n', encoding='utf-8')
        with patch.object(os.path, 'realpath', wraps=os.path.realpath) as resolve:
            self.assertEqual([r['turns'] for r in C.build_index()['topics']], [1, 1, 1])
        self.assertEqual([c.args[0] for c in resolve.call_args_list if str(c.args[0]).startswith(C.TOPIC_DIR)],
                         [C.TOPIC_DIR])
        plain = C._plain_sig
        for ext in ('.md', '.json'):
            def redirected(path):
                if path == str(self.topics / ('two' + ext)):
                    raise C.CouncilError('redirected')
                return plain(path)
            with self.subTest(ext=ext), patch.object(C, '_plain_sig', redirected):
                self.assertEqual({t['name'] for t in C.build_index()['topics']}, {'one', 'three'})

    def test_bad_topic_does_not_block_index_or_stats_after_record_changes(self):
        for key in ('bad', 'a', 'b'):
            C.save_json(self.topics / (key + '.json'), {'name': key, 'sessions': {}})
        plain = C._plain_sig
        def check(path):
            if path.endswith('bad.md'):
                raise C.CouncilError('redirected')
            return plain(path)
        with patch.object(C, '_plain_sig', check), patch.object(C, 'stats_after_index') as stats:
            self.record('old')
            self.assertTrue(C.write_index(strict=True))
            (self.records / 'old').rename(self.work / 'old')
            self.record('new')
            self.assertTrue(C.write_index(strict=True))
            self.assertEqual([r['id'] for r in C.build_index()['records']], ['new'])
            self.assertEqual({t['key'] for t in C.build_index()['topics']}, {'a', 'b'})
            self.assertEqual([args.args for args in stats.call_args_list], [(True,), (True,)])
