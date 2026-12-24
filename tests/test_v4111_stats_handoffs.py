"""v4.11.1：面板统计里的 Muse 交接（handoffs）。没用过 Muse 时输出不变。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council


def flow(*events):
    out = []
    for i, (k, f, t, at, extra) in enumerate(events, 1):
        out.append(dict({'id': f'topic-abc:{i}', 't': at, 'k': k, 'from': f, 'to': t}, **extra))
    return {'v': 1, 'id': 'topic-abc', 'seats': {}, 'act': {}, 'flow': out}


class HandoffStatsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.rec = self.root / '会商记录'
        self.rec.mkdir()
        (self.root / '话题').mkdir()
        council._HANDOFF_MEM.clear()
        p = patch.multiple(council, TOPIC_DIR=str(self.root / '话题'))
        p.start()
        self.addCleanup(p.stop)

    def put(self, name, data):
        d = self.rec / name
        d.mkdir(exist_ok=True)
        (d / 'live.json').write_text(json.dumps(data), encoding='utf-8')

    def stats(self):
        return council.build_stats(str(self.rec), out=False, cache=False)

    def test_no_muse_means_no_field_and_identical_output(self):
        base = self.stats()
        self.assertNotIn('handoffs', base)
        # 别的成员的交接 / 带回不算
        self.put('topic-abc', flow(('handoff', 'claude', 'codex', 100, {}), ('return', 'codex', 'claude', 200, {})))
        other = self.stats()
        self.assertNotIn('handoffs', other)
        base.pop('generated'), other.pop('generated')
        self.assertEqual(json.dumps(base, sort_keys=True), json.dumps(other, sort_keys=True))

    def test_handoff_return_and_still_waiting(self):
        (self.root / '话题' / 'abc.json').write_text(json.dumps({'name': '阅览区采光复测'}), encoding='utf-8')
        self.put('topic-abc', flow(('handoff', 'claude', 'muse', 100, {}), ('return', 'muse', 'claude', 400, {'handoff_id': 'topic-abc:1'}),
                                   ('handoff', 'user', 'muse', 900, {})))
        h = self.stats()['handoffs']
        self.assertEqual([(x['f'], x['s'], x['r'], x['k'], x['n']) for x in h],
                         [('claude', 100, 400, 'abc', '阅览区采光复测'), ('user', 900, None, 'abc', '阅览区采光复测')])

    def test_unmatched_return_closes_the_oldest_open_handoff(self):
        self.put('topic-abc', flow(('handoff', 'claude', 'muse', 100, {}), ('handoff', 'codex', 'muse', 150, {}), ('return', 'muse', 'claude', 300, {})))
        self.assertEqual([x['r'] for x in self.stats()['handoffs']], [300, None])

    def test_cached_by_file_signature_and_dropped_with_the_topic(self):
        self.put('topic-abc', flow(('handoff', 'claude', 'muse', 100, {})))
        self.stats()
        with patch.object(council, 'rjson', side_effect=AssertionError('reread')):
            self.assertEqual(len(council._stats_handoffs(str(self.rec))), 1)   # 没变：不重读
        self.put('topic-abc', flow(('handoff', 'claude', 'muse', 100, {}), ('return', 'muse', 'claude', 200, {})))
        self.assertEqual(self.stats()['handoffs'][0]['r'], 200)
        import shutil
        shutil.rmtree(self.rec / 'topic-abc')
        self.assertNotIn('handoffs', self.stats())
        self.assertEqual(council._HANDOFF_MEM, {})

    def test_broken_live_json_is_skipped(self):
        d = self.rec / 'topic-bad'
        d.mkdir()
        (d / 'live.json').write_text('{oops', encoding='utf-8')
        self.assertNotIn('handoffs', self.stats())


if __name__ == '__main__':
    unittest.main()
