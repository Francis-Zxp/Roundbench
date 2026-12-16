"""v4.3：文献核验边核边写三格计数（工作室分拣台用），记录摘要带出 verify_counts。"""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))   # 单独跑这个文件时也能导入 test_seen
import council  # noqa: E402
from test_seen import CouncilEnv  # noqa: E402


class VerifyKindTests(unittest.TestCase):
    def test_results_map_to_the_three_bins(self):
        cases = {
            '✅ 找到': 'verified',
            '✅ DOI 存在，标题相符': 'verified',
            '✅ 找到（但年份与引用不一致，请核对）': 'doubtful',
            '⚠️ DOI 存在，但对应的论文标题不同': 'doubtful',
            '❓ 只找到相近的': 'doubtful',
            '❌ 没找到，可能是编造或记错': 'missing',
            '❌ 这个 DOI 不存在': 'missing',
            '— 中文文献，请人工核实': None,
            '— 未能核验（网络）': None,
        }
        for text, kind in cases.items():
            self.assertEqual(council.verify_kind(text), kind, text)


class VerifyProgressTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()

    def test_counts_are_written_after_every_reference(self):
        rid = self.record('20261128-120000-辩-核验', state='running', kind='debate')
        d = str(self.records / rid)
        results = iter([('✅ 找到', ''), ('❌ 没找到，可能是编造或记错', ''), ('— 中文文献，请人工核实', ''),
                        ('❓ 只找到相近的', '')])
        seen = []
        real_set = council.set_status

        def spy(dd, **kw):
            real_set(dd, **kw)
            seen.append(dict(kw.get('verify_counts') or {}))
        with patch.object(council, 'verify_ref', lambda line: next(results)), \
                patch.object(council.time, 'sleep', lambda s: None), patch.object(council, 'set_status', spy):
            md = council.verify_refs_md(['A 2020', 'B 2021', '中文文献', 'C 2022'], d)
        self.assertIn('| 4 |', md)
        self.assertEqual([c['done'] for c in seen], [1, 2, 3, 4])
        self.assertEqual(seen[-1], {'verified': 1, 'doubtful': 1, 'missing': 1, 'done': 4, 'total': 4})
        st = json.loads((self.records / rid / 'status.json').read_text(encoding='utf-8'))
        self.assertEqual(st['verify_counts']['total'], 4)
        s = council.job_summary(d, council.load_cfg())
        self.assertEqual(s['verify_counts'], {'verified': 1, 'doubtful': 1, 'missing': 1, 'done': 4, 'total': 4})

    def test_without_a_record_dir_nothing_is_written(self):
        with patch.object(council, 'verify_ref', lambda line: ('✅ 找到', '')), \
                patch.object(council.time, 'sleep', lambda s: None), \
                patch.object(council, 'set_status', side_effect=AssertionError('不该写状态')):
            council.verify_refs_md(['A 2020'])

    def test_bad_counts_in_status_are_ignored(self):
        rid = self.record('20261128-120500-辩-坏数据', state='running', kind='debate')
        p = self.records / rid / 'status.json'
        st = json.loads(p.read_text(encoding='utf-8'))
        st['verify_counts'] = {'verified': -1, 'doubtful': '2', 'missing': 0}
        p.write_text(json.dumps(st), encoding='utf-8')
        s = council.job_summary(str(self.records / rid), council.load_cfg())
        self.assertNotIn('verify_counts', s)


if __name__ == '__main__':
    unittest.main()
