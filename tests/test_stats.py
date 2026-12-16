"""面板统计（面板统计.js）：从会商记录算出来的派生统计；只读、按文件签名增量更新；设计预览里的统计也不写正式版。"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.request
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import council
import 设计预览 as preview

DEBATE = '20261120-100000-辩-方案A是否可行'
ASK1, ASK2, FAILED = '20261121-090000-问-积木第一问', '20261121-091000-问-积木第二问', '20261121-093000-问-积木出错'
SID = '0199aaaa-1111-7222-8333-944444444444'
LABELS = {'甲': 'Codex · gpt-x · high', '乙': 'Claude · claude-y · max（订阅）', '丙': 'Antigravity · gemini-z'}
# 题目里贴了一段旧记录：它的轮次标题、标注、【分歧状态】都不能算进这一场
QUESTION = ('请判断方案 A 是否可行。\n下面附上一段旧记录，仅供参考：\n## 第 0 轮 · 独立作答\n### 甲（旧）\n旧结论 [事实]\n'
            '【分歧状态】仍有分歧：旧的\n没把握的标 [需核实]。')
ROUNDS = [  # 每轮 甲、乙、丙 的发言（和 run_debate 写进 transcript.md 的一样）
    ('独立作答', ['一、结论：A 可行 [事实] [推断]\n### 乙（对方）\n这一行是甲自己写的小标题，不是乙的发言 [猜测]。',
                 '结论：A 不可行 [事实] [需核实]', '结论：看情况 [猜测]'], []),
    ('交叉质询', ['一、补充 [事实]\n四、【分歧状态】\n仍有分歧：样本量不够',
                 '同意甲的一部分 [推断]\n【分歧状态】无实质分歧', '【分歧状态】基本同意，只是措辞不同'], []),
    ('交叉质询', ['【分歧状态】无实质分歧', '【分歧状态】无实质分歧（已经没有分歧）', '还在想 [推断] [推断]'],
     ['丙：用了只读白名单以外的工具']),
]
MOD_BODY = ('一、结论摘要\nA 大体可行 [推断]\n二、各方共识\n- 需要更多样本 [事实]\n**三、仍存分歧**\n- 样本量\n'
            '### 四、讨论中被推翻或撤回的观点\n- 无\n五、需要人工核实的事实与文献\n- 文献 X [需核实]\n七、主持人倾向\n主持人判断：倾向 A。')


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def codex_log(events, resume=None):
    """和 run_proc 写的 call.log 一样：命令行、退出码，标准输出里是 codex exec --json 的事件流。"""
    cmd = f'codex.js exec resume {resume} - --skip-git-repo-check' if resume else 'codex.js exec - -s read-only --skip-git-repo-check'
    lines = [e if isinstance(e, str) else json.dumps(e, ensure_ascii=False) for e in events]
    return (f'[2026-11-21 09:00:30] 命令：node {cmd} --json\n退出码 0，用时 30 秒\n--- 标准输出 ---\n'
            + '\n'.join(lines) + '\n--- 错误输出 ---\n\n\n')


def item(kind, iid, typ):
    return {'type': kind, 'item': {'id': iid, 'type': typ, 'text': '…'}}


def usage(i, c, o, r):
    return {'input_tokens': i, 'cached_input_tokens': c, 'cache_write_input_tokens': 0, 'output_tokens': o, 'reasoning_output_tokens': r}


def make_ask(records, rid, started, *, thread='积木搭建', engine='codex', state='done', use=None, answer=None, log=None,
             title='积木窗口'):
    d = records / rid
    d.mkdir(parents=True)
    target = {'engine': engine, 'model': 'gpt-x', 'effort': 'high', 'backend': None, 'web': False, 'session_id': None}
    council.wjson(str(d / 'job.json'), {
        'kind': 'ask', 'id': rid, 'created': started, 'source': 'Claude Code', 'target': target, 'prompt': rid[18:],
        'files': [], 'dirs': [], 'thread': thread, 'sandbox': 'read-only', 'cwd': None, 'raw': False, 'out_dir': None,
        'origin': {'app': 'Codex', 'title': title, 'id': 'codex·' + title, 'folder': 'x', 'v': 2}})
    st = {'state': state, 'progress': '完成' if state == 'done' else '出错', 'started': started, 'finished': started, 'seconds': 30}
    if use:
        st['usage'] = use
    if state == 'error':
        st['error'] = 'Codex 没有返回内容：boom'
    council.wjson(str(d / 'status.json'), st)
    if answer is not None:
        write(d / 'answer.md', f'# Codex · gpt-x · high 的回答\n\n> 提问来自：Claude Code　时间：{started}　话题：{thread}\n\n{answer}\n')
    if log is not None:
        write(d / 'call.log', log)
    return d


def make_records(records):
    """一场三方辩论（2 轮交叉质询、主持人总结、文献核验表），同一话题里的两条 Codex 单问（用量是累计值），一条出错的单问。"""
    d = records / DEBATE
    party = lambda engine, model: {'engine': engine, 'model': model, 'effort': 'high', 'backend': None, 'web': False, 'session_id': None}
    d.mkdir(parents=True)
    council.wjson(str(d / 'job.json'), {
        'kind': 'debate', 'id': DEBATE, 'created': '2026-11-20 10:00:00', 'source': 'Claude Code', 'question': QUESTION,
        'template': '通用', 'rounds': 2, 'a': party('codex', 'gpt-x'), 'b': dict(party('claude', 'claude-y'), backend='sub'),
        'c': party('antigravity', 'gemini-z'), 'moderator': dict(party('claude', 'claude-y'), backend='sub'),
        'files': [], 'dirs': [], 'out_dir': None, 'verify': True,
        'origin': {'app': 'Claude Code', 'title': '白宫 v3 设计 (fork)', 'id': 'local_x', 'folder': 'x', 'v': 2}})
    council.wjson(str(d / 'status.json'), {'state': 'done', 'progress': '完成', 'started': '2026-11-20 10:00:00',
                                           'finished': '2026-11-20 10:09:00', 'seconds': 540})
    t = ('# 会商记录\n\n- 问题：' + QUESTION + '\n- 模板：通用　交叉质询最多 2 轮\n' + ''.join(f'- {n}：{LABELS[n]}\n' for n in '甲乙丙')
         + f'- 主持人：{LABELS["乙"]}（只看到"甲、乙、丙"，不知道谁是谁）\n- 开始：2026-11-20 10:00:00\n')
    for r, (title, outs, warns) in enumerate(ROUNDS):
        t += f'\n## 第 {r} 轮 · {title}\n' + ''.join(f'\n### {n}（{LABELS[n]}）\n\n{o}\n' for n, o in zip('甲乙丙', outs))
        t += ''.join(f'\n> ⚠ 白宫提示：{w}\n' for w in warns)
    t += f'\n## 主持人总结（{LABELS["乙"]}）\n\n{MOD_BODY}\n'
    write(d / 'transcript.md', t)
    write(d / 'summary.md', (
        '# 会商结论\n\n- 问题：' + QUESTION + '\n- ' + '　'.join(f'{n}：{LABELS[n]}' for n in '甲乙丙') + f'\n- 主持人：{LABELS["乙"]}\n'
        '- 交叉质询：2 轮　用时：约 9 分钟\n- Codex 周额度已用：12% → 15.5%\n- 完整记录：transcript.md\n\n' + MOD_BODY
        + '\n\n| # | 问题 | 结论 |\n|---|---|---|\n| 1 | 样本 | ✅ 找到 |\n'   # 主持人自己的表格：不是核验表
        '\n\n## 参考文献核验（OpenAlex 自动检索，仅供参考）\n\n| # | 讨论中提到的文献 | 核验结果 | 检索到的最接近文献 |\n|---|---|---|---|\n'
        '| 1 | Vaswani A., 2017, Attention Is All You Need | ✅ DOI 存在，标题相符 | Attention Is All You Need（2017，NeurIPS） |\n'
        '| 2 | Fake B., 2020, Made Up | ❌ 没找到，可能是编造或记错 |  |\n| 3 | 李四，2019，某中文论文 | — 中文文献，请人工核实 |  |\n'
        '| 4 | Odd C., 2021, Something | 某种新的结果 |  |\n\n说明：自动检索只能发现明显的问题。\n'))
    make_ask(records, ASK1, '2026-11-21 09:00:00', use=usage(1000, 800, 200, 50), answer='第一答 [事实] [推断]', log=codex_log([
        {'type': 'thread.started', 'thread_id': SID}, {'type': 'turn.started'}, item('item.started', 'item_0', 'web_search'),
        item('item.completed', 'item_0', 'web_search'), item('item.completed', 'item_1', 'agent_message'),
        {'type': 'turn.completed', 'usage': usage(1000, 800, 200, 50)}]))
    make_ask(records, ASK2, '2026-11-21 09:10:00', use=usage(2500, 2000, 450, 120), answer='第二答 [需核实]\n\n> ⚠ 会商台提示：示例提示',
             log=codex_log([{'type': 'thread.started', 'thread_id': SID}, {'type': 'turn.started'},
                            item('item.completed', 'item_0', 'agent_message'), item('item.started', 'item_1', 'mcp_tool_call'),
                            item('item.completed', 'item_1', 'mcp_tool_call'), item('item.completed', 'item_2', 'agent_message'),
                            '{"type":"item.completed","item":{"id":"item_3"',   # 写到一半的行：跳过
                            {'type': 'turn.completed', 'usage': usage(2500, 2000, 450, 120)}], resume=SID))
    make_ask(records, FAILED, '2026-11-21 09:30:00', state='error', log=codex_log(
        [{'type': 'error', 'message': 'boom'}, {'type': 'turn.failed', 'error': {'message': 'boom'}}], resume=SID))


def snapshot(root):
    """文件夹里每个文件和子文件夹的（修改时间, 大小）：用来确认什么都没被写过。"""
    return {str(p.relative_to(root)): (p.is_dir(), p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(root.rglob('*'))}


def dir_link(target, link):
    if os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


class StatsTests(unittest.TestCase):
    def test_warning_tails_are_stripped_for_old_names_and_all_current_languages(self):
        for prefix in ('> ⚠ 白宫提示：', '> ⚠ 会商台提示：', '> ⚠ Roundbench 提示：',
                       '> ⚠ Roundbench warning: ', '> ⚠ 라운드벤치 알림: '):
            with self.subTest(prefix=prefix):
                self.assertEqual(council._stats_trim('回答\n\n' + prefix + '操作'), '回答')
                quote = prefix + '引文\n\n我的结论'
                self.assertEqual(council._stats_trim(quote), quote)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.records = self.root / '会商记录'
        make_records(self.records)
        self.cache = self.root / 'work' / '面板统计缓存.json'

    def build(self, **kw):
        kw.setdefault('cache', str(self.cache))
        data = council.build_stats(rec_dir=str(self.records), out=kw.pop('out', False), cfg=council.DEFAULTS, **kw)
        return data, {r['i']: r for r in data['records']}

    def test_debate_rounds_parties_codes_and_verification(self):
        data, recs = self.build()
        r = recs[DEBATE]
        self.assertEqual((r['k'], r['s'], r['e'], r['m'], r['sec'], r['rp'], r['r']),
                         ('debate', 'done', ['codex', 'claude', 'antigravity'], 'claude', 540, 2, 2))
        self.assertEqual(r['ds'], [[None, None, None], [1, 0, 2], [0, 0, None]])   # 题目里贴的旧【分歧状态】不算
        self.assertEqual(r['evp'], [[2, 1, 0, 1], [1, 1, 1, 0], [0, 2, 0, 1]])     # 甲发言里的"### 乙（对方）"不会把发言切错
        self.assertEqual(r['evm'], [1, 1, 1, 0])
        self.assertEqual(r['ev'], [4, 5, 2, 2])                                     # 各方＋主持人，不含题目里的 [事实] [需核实]
        self.assertEqual(r['al'], [[len(o) for o in outs] for _, outs, _ in ROUNDS])  # 丙最后的提示行不算字数
        self.assertEqual(r['ml'], len(MOD_BODY))
        self.assertEqual(r['ms'], '1111101')                                        # 没写"六、建议的下一步"
        self.assertEqual(r['vr'], ['doi_ok', 'not_found', 'zh', None])              # 认不出的结果是 null，主持人的表格不算
        self.assertEqual(r['cq'], [12, 15.5])
        self.assertEqual(data['projects'][r['p']]['title'], '白宫 v3 设计')
        self.assertEqual(r['w'], '白宫 v3 设计 (fork)')
        self.assertNotIn('tk', r)
        self.assertEqual(data['codes']['vr']['not_found'], '❌ 没找到，可能是编造或记错')

    def test_codex_asks_in_one_thread_get_per_turn_token_deltas(self):
        data, recs = self.build()
        a1, a2 = recs[ASK1], recs[ASK2]
        self.assertEqual(a1['tk'], [1000, 800, 200, 50, 0])    # 新开的会话：累计值就是这一轮的
        self.assertEqual(a2['tk'], [1500, 1200, 250, 70, 0])   # 续接：减去上一条
        self.assertNotIn('tf', a1)
        self.assertNotIn('tf', a2)
        self.assertEqual((a1['cx'], a1['sq']), ({'w': 1, 'a': 1}, 'wa'))   # started + completed 只算一次
        self.assertEqual((a2['cx'], a2['sq']), ({'a': 2, 'm': 1}, 'ama'))
        self.assertEqual((a1['al'], a1['ev']), (len('第一答 [事实] [推断]'), [1, 1, 0, 0]))
        self.assertEqual((a2['al'], a2['ev']), (len('第二答 [需核实]'), [0, 0, 1, 0]))   # 会商台提示不算
        topic = data['topics'][a1['tp']]
        self.assertEqual((a2['tp'], topic['key'], topic['n']), (a1['tp'], council.thread_key('积木搭建'), 3))
        self.assertEqual(data['counts'], {'total': 4, 'skipped': 0, 'kind': {'ask': 3, 'debate': 1}, 'state': {'done': 3, 'error': 1}})
        self.assertEqual(data['range'], ['2026-11-20 10:00:00', '2026-11-21 09:30:00'])
        self.assertEqual([r['i'] for r in data['records']], sorted(recs, reverse=True))   # 新到旧

    def test_errored_ask_has_no_answer_or_tokens_but_keeps_its_events(self):
        _, recs = self.build()
        f = recs[FAILED]
        self.assertEqual(f['s'], 'error')
        for key in ('al', 'ev', 'tk', 'tf'):
            self.assertNotIn(key, f)
        self.assertEqual((f['cx'], f['sq']), ({'E': 1, 'F': 1}, 'EF'))

    def test_missing_and_empty_ask_prompts(self):
        for rid in (ASK1, ASK2):
            path = self.records / rid / 'job.json'
            job = json.loads(path.read_text(encoding='utf-8'))
            if rid == ASK1:
                del job['prompt']
            else:
                job['prompt'] = ''
            council.wjson(str(path), job)
        _, recs = self.build()
        self.assertNotIn('ql', recs[ASK1])
        self.assertEqual(recs[ASK2]['ql'], 0)

    def test_version_one_cache_rebuilds_full_ask_prompt_length(self):
        path = self.records / ASK1 / 'job.json'
        job = json.loads(path.read_text(encoding='utf-8'))
        prompt = '  提问🌙\n' * 80   # 保留空白，超过面板标题的 240 字上限
        job['prompt'] = prompt
        council.wjson(str(path), job)
        self.build()
        cache = json.loads(self.cache.read_text(encoding='utf-8'))
        cache['v'] = 1
        for entry in cache['recs'].values():
            entry['row'].pop('ql', None)
        council.wjson(str(self.cache), cache)
        council._STATS_MEM.clear()

        _, recs = self.build()
        self.assertEqual(recs[ASK1]['ql'], len(prompt))
        self.assertEqual(recs[FAILED]['ql'], len(FAILED[18:]))
        self.assertNotIn('ql', recs[DEBATE])

    def test_gaps_and_resumed_sessions_are_flagged_instead_of_guessed(self):
        make_ask(self.records, '20261121-094000-问-积木第四问', '2026-11-21 09:40:00', use=usage(4000, 3000, 700, 200), answer='四',
                 log=codex_log([{'type': 'thread.started', 'thread_id': SID}], resume=SID))
        make_ask(self.records, '20261122-080000-问-旧话题', '2026-11-22 08:00:00', thread='旧话题', use=usage(9000, 8000, 900, 300),
                 answer='旧', log=codex_log([{'type': 'thread.started', 'thread_id': '0199bbbb-1111-7222-8333-944444444444'}],
                                           resume='0199bbbb-1111-7222-8333-944444444444'))
        make_ask(self.records, '20261122-090000-问-问Gemini', '2026-11-22 09:00:00', engine='antigravity', answer='答',
                 use={'input_tokens': 300, 'output_tokens': 40, 'cache_read_tokens': 100}, log='[2026-11-22 09:00:30] 命令：agentapi\n')
        _, recs = self.build()
        gap = recs['20261121-094000-问-积木第四问']
        self.assertEqual((gap['tk'], gap['tf']), ([1500, 1000, 250, 80, 0], 2))   # 夹着出错的那一轮：增量里含它
        old = recs['20261122-080000-问-旧话题']
        self.assertEqual((old['tk'], old['tf']), ([9000, 8000, 900, 300, 0], 1))   # 会话更早的轮次不在记录里：只给原始值
        ag = recs['20261122-090000-问-问Gemini']
        self.assertEqual(ag['tk'], [300, 100, 40, None, None])                       # Antigravity 记的就是这一轮
        self.assertNotIn('tf', ag)
        self.assertNotIn('cx', ag)

    def test_rebuild_reads_only_changed_records_and_never_writes_into_them(self):
        before = snapshot(self.records)
        self.build()
        with patch.object(council, 'stats_record', wraps=council.stats_record) as parse:
            council._STATS_MEM.clear()   # 换一个进程：只靠硬盘上的缓存
            self.build()
            self.assertEqual(parse.call_count, 0)
            write(self.records / ASK1 / 'answer.md', '# Codex 的回答\n\n> 提问来自：x\n\n改过的回答 [猜测]\n')
            _, recs = self.build()
            self.assertEqual([c.args[0] for c in parse.call_args_list], [str(self.records / ASK1)])
        self.assertEqual(recs[ASK1]['ev'], [0, 0, 0, 1])
        self.assertTrue(self.cache.is_file())
        self.assertNotIn('面板统计', ''.join(snapshot(self.records)))
        self.assertEqual({k: v for k, v in snapshot(self.records).items() if not k.startswith(ASK1)},
                         {k: v for k, v in before.items() if not k.startswith(ASK1)})

    def test_deleted_records_leave_the_stats_and_the_cache(self):
        self.build()
        shutil.rmtree(self.records / ASK2)
        data, recs = self.build()
        self.assertNotIn(ASK2, recs)
        self.assertNotIn(ASK2, json.loads(self.cache.read_text(encoding='utf-8'))['recs'])
        self.assertEqual(data['topics'][recs[ASK1]['tp']]['n'], 2)
        self.assertEqual(data['counts']['total'], 3)

    def test_output_file_is_rewritten_only_when_the_content_changes(self):
        out = self.root / '面板统计.js'
        self.build(out=str(out))
        text = out.read_text(encoding='utf-8')
        self.assertTrue(text.startswith('window.COUNCIL_STATS = {') and text.endswith('};\n'))
        stamp = out.stat().st_mtime_ns
        with patch.object(council, 'now', return_value='2099-01-01 00:00:00'):
            self.build(out=str(out))
        self.assertEqual(out.stat().st_mtime_ns, stamp)   # 只有 generated 不同：不重写
        self.assertLess(len(text.encode('utf-8')), 20000)

    def test_cache_and_output_may_not_point_into_the_records_folder(self):
        for kw in ({'cache': str(self.records / 'c.json')}, {'out': str(self.records / DEBATE / '面板统计.js')}):
            with self.assertRaises(council.CouncilError):
                self.build(**kw)

    def test_external_record_root_and_input_are_not_read_even_with_a_warm_cache(self):
        self.build()
        project = self.root / 'other-data'
        project.mkdir()
        dir_link(self.records, project / '会商记录')
        self.assertEqual(council.build_stats(project / '会商记录', out=False, cache=False)['counts']['total'], 0)
        dir_link(self.records / ASK1, self.records / 'duplicate')
        data, recs = self.build()
        self.assertNotIn('duplicate', recs)
        self.assertEqual(data['counts']['total'], 4)
        path = self.records / ASK1 / 'answer.md'
        path.unlink()
        dir_link(project, path.with_name('ANSWER.MD') if os.name == 'nt' else path)
        _, recs = self.build()
        self.assertNotIn(ASK1, recs)
        self.assertNotIn(ASK1, json.loads(self.cache.read_text(encoding='utf-8'))['recs'])

    def test_stats_uses_current_index_key_even_with_a_warm_record_cache(self):
        data, _ = self.build()
        name = data['topics'][0]['name']
        idx = self.root / '面板索引.js'
        write(idx, 'window.COUNCIL_INDEX = ' + json.dumps({'topics': [{'name': name, 'key': 'legacy-key'}]}) + ';')
        with patch.object(council, 'stats_record', side_effect=AssertionError('should reuse cached record')):
            data, _ = self.build()
        self.assertEqual(data['topics'][0]['key'], 'legacy-key')
        write(idx, 'window.COUNCIL_INDEX=' + json.dumps({'records': [
            {'id': ASK1, 'thread': name, 'thread_key': 'record-specific-key'}]}) + ';')
        data, recs = self.build()
        self.assertEqual(data['topics'][recs[ASK1]['tp']]['key'], 'record-specific-key')

    def test_index_hook_logs_failures_and_never_breaks_the_index(self):
        work = self.root / 'work'
        with patch.multiple(council, PANEL_ON=True, REC_DIR=str(self.records), TOPIC_DIR=str(self.root / 'topics'),
                            KEEP_FILE=str(self.root / 'keep.json'), PANEL_INDEX=str(self.root / '面板索引.js'),
                            PANEL_STATS=str(self.root / '面板统计.js'), STATS_CACHE=str(work / 'cache.json'),
                            STATS_LOG=str(work / '面板统计.log'), WORK_DIR=str(work), _STATS_PUBLISHED={}, _IDX_LAST={}):
            with patch.object(council, 'build_stats', side_effect=RuntimeError('统计坏了')):
                self.assertTrue(council.write_index())
            self.assertTrue((self.root / '面板索引.js').is_file())
            self.assertIn('统计坏了', (work / '面板统计.log').read_text(encoding='utf-8'))
            self.assertFalse((self.root / '面板统计.js').exists())
            with patch.object(council, 'build_stats') as throttled:
                self.assertFalse(council.write_index())
                throttled.assert_not_called()
            with patch.object(council.time, 'monotonic', return_value=council.time.monotonic() + 3):
                self.assertFalse(council.write_index())   # 同一进程的失败也会重试
            self.assertTrue((self.root / '面板统计.js').is_file())
            stamp = (self.root / '面板统计.js').stat().st_mtime_ns
            with patch.object(council, 'build_stats') as again:
                self.assertFalse(council.write_index())   # 索引没变：不再算
            again.assert_not_called()
            self.assertEqual((self.root / '面板统计.js').stat().st_mtime_ns, stamp)

    def test_panel_allowlist_includes_the_stats_file(self):
        self.assertTrue(council.PANEL_FILES.match('/面板统计.js'))


class PreviewStatsTests(unittest.TestCase):
    def test_stats_route_computes_live_stats_in_memory_without_writing_there(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        live = Path(tmp.name) / 'live'
        make_records(live / '会商记录')
        outside = Path(tmp.name) / 'outside'
        make_ask(outside, 'external', '2026-11-27 12:00:00', thread='external-only')
        dir_link(outside / 'external', live / '会商记录' / 'external')
        write(live / '面板索引.js', 'window.COUNCIL_INDEX = ' + json.dumps({
            'topics': [{'name': '积木搭建', 'key': '积木搭建'}]}) + ';')
        cache = Path(tmp.name) / 'preview' / 'workspace' / '预览统计缓存.json'
        before = snapshot(live)
        self.assertIsNone(preview.data_file('/面板统计.js'))   # 不是从正式版拿现成的文件
        with patch.object(council, 'SEEN_MEMORY', [None]), patch.object(preview, 'LIVE', live), patch.object(preview, 'STATS_CACHE', cache), \
                patch.dict(preview._STATS, {'live': None, 't': 0.0, 'body': None}):
            server = preview.create_server(0)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                url = f'http://127.0.0.1:{server.server_address[1]}/' + quote('面板统计.js')
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(url, timeout=60) as r:
                    status, kind, age, body = r.status, r.headers['Content-Type'], r.headers['X-Council-Data-Age'], r.read()
                with opener.open(url, timeout=60) as r:
                    again = r.read()
            finally:
                server.shutdown()
                server.server_close()
        self.assertEqual((status, kind, age), (200, 'text/javascript; charset=utf-8', '0'))
        text = body.decode('utf-8')
        self.assertTrue(text.startswith('window.COUNCIL_STATS = '))
        data = json.loads(text[len('window.COUNCIL_STATS = '):].rstrip().rstrip(';'))
        self.assertEqual(data['counts']['total'], 4)
        self.assertNotIn('external-only', text)
        self.assertEqual(data['topics'][0]['key'], '积木搭建')
        self.assertEqual(again, body)                 # 30 秒内复用
        self.assertTrue(cache.is_file())              # 解析缓存在预览自己的 workspace
        self.assertEqual(snapshot(live), before)      # 正式版文件夹一个字节都没动


if __name__ == '__main__':
    unittest.main()
