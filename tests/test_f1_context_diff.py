import json
from pathlib import Path
import shutil
import unittest
from _integration import integration
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

import council as C
import mcp_server as MCP
import test_panel_ask
from test_project_context import make_git_fixture
from test_seen import CouncilEnv


class HandoffBudgetTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        p = patch.multiple(C, HOME=str(self.root), CFG_PATH=str(self.root / 'config.json'),
                           WIN_DIR=str(self.work / 'windows'), PANEL_ON=False, DEPTH=0)
        p.start()
        self.addCleanup(p.stop)

    def test_long_whitespace_in_excerpt_counts_against_shared_budget(self):
        info = {'notes': [{'at': '2026-12-05 11:20:00', 'from': '审阅人',
                           'text': '原文' + ' ' * 3600 + '证据' * 4800 + '核对末尾'}]}
        history, _, omitted = C.topic_preamble(info, 'codex', None, None)
        self.assertLessEqual(len(history), 8000)
        self.assertEqual(omitted, 0)
        self.assertIn('核对末尾', history)

    def test_real_prompt_budget_and_omitted_field(self):
        topic = '交接验证'
        jp, md, _ = C.thread_paths(topic)
        turns = [dict(at=f'2026-12-05 11:{i:02}:00', seq=i, engine='codex',
                      question='保留原始文件' if i == 0 else f'复核第 {i} 项',
                      answer=('최종 수정은 원본의 복사본에만 적용합니다.' if i == 19 else '逐轮依据 ' * 350),
                      **{'from': '研究室', 'to': 'Codex'}) for i in range(20)]
        C.save_topic(jp, {'name': topic, 'turns': turns, 'sessions': {}})
        d = Path(C.create_ask_job('claude', '请核对末轮修正。', thread=topic))
        with patch.object(C, 'now', return_value='2026-12-05 11:20:00'):
            C.add_topic_note(topic, '带回附件已核对。' + '근거 ' * 3200, '审阅人')
        with patch.object(C.Participant, 'ask', return_value={'text': 'ok'}):
            C.run_job(str(d))
        prompt = (d / 'prompt.md').read_text(encoding='utf-8')
        history = prompt.removesuffix(C.fill(C.tpl('单问'), 材料='', 问题='请核对末轮修正。'))
        self.assertLessEqual(len(history), 8000)
        self.assertEqual(history.count('保留原始文件'), 1)
        self.assertLess(history.index('保留原始文件'), history.index('최종 수정'))
        self.assertLess(history.index('최종 수정'), history.index('带回附件已核对。'))
        self.assertIn('审阅人', history)
        self.assertIn(md, history)
        omitted = 19 - sum(f'复核第 {i} 项\n' in history for i in range(1, 20))
        view = json.loads(C.record_view_js(str(d)).split('] = ', 1)[1].rstrip(';\n'))
        self.assertEqual(view['omitted'], omitted)
        self.assertIn(f'已略去 {omitted} 条', history)
        self.assertTrue(prompt.endswith(C.fill(C.tpl('单问'), 材料='', 问题='请核对末轮修正。')))
        for kwargs in ({}, {'raw': True, 'thread': topic}):
            other = C.create_ask_job('mock', 'independent', **kwargs)
            C.run_job(other)
            self.assertNotIn('保留原始文件', Path(other, 'prompt.md').read_text(encoding='utf-8'))
            self.assertNotIn('"omitted":', C.record_view_js(other))


class DiffApiFixture(unittest.TestCase, CouncilEnv):
    quit = test_panel_ask.PanelApiTests.quit
    post = test_panel_ask.PanelApiTests.post

    def setUp(self):
        test_panel_ask.PanelApiTests.setUp(self)
        self.project = self.work / '假项目'
        self.project.mkdir()
        self.ref = self.record('source', cwd=str(self.project))
        self.url = f'http://127.0.0.1:{self.port}/api/diff?ref={self.ref}'
        self.quote = dict(path='审阅.md', staged=False, side='old', start=1, end=1, text='staged')


class RealDiffApiTests(DiffApiFixture):
    @unittest.skipUnless(shutil.which('git'), 'requires git')
    @integration
    def test_git_shape_both_sides_and_read_only(self):
        make_git_fixture(self.project, {
            '审阅.md': (b'original\nkeep\n', b'staged\nkeep\n', b'working\nkeep\n'),
            'archive.bin': (b'\0one', b'\0one', b'\0two'),
            'deleted.txt': (b'removed\n', b'removed\n', None),
            'encoded.txt': (b'old\n', b'old\n', b'\xffnew\n'),
            'draft.txt': (None, None, b'untracked contents must stay private')})
        def snapshot():
            return {p.relative_to(self.project): p.read_bytes() for p in self.project.rglob('*') if p.is_file()}
        before = snapshot()
        with self.opener.open(self.url) as response:
            data = json.load(response)
        self.assertEqual(snapshot(), before)
        self.assertEqual(set(data), {'root', 'at', 'files', 'truncated'})
        self.assertFalse(data['truncated'])
        rows = {(f['path'], f['staged']): f for f in data['files']}
        for staged, old, new in [(True, 'original', 'staged'), (False, 'staged', 'working')]:
            hunk, = rows['审阅.md', staged]['hunks']
            self.assertEqual(hunk, {'old_start': 1, 'new_start': 1, 'lines': [
                dict(t='-', old=1, new=None, text=old), dict(t='+', old=None, new=1, text=new),
                dict(t=' ', old=2, new=2, text='keep')]})
        self.assertEqual(rows['archive.bin', False], dict(path='archive.bin', staged=False, binary=True, hunks=[]))
        self.assertEqual(rows['draft.txt', False]['hunks'], [])
        self.assertEqual(rows['encoded.txt', False], dict(path='encoded.txt', staged=False, binary=True, hunks=[]))
        self.assertEqual(rows['deleted.txt', False]['hunks'][0]['lines'][0]['new'], None)
        self.assertNotIn('untracked contents', str(data))


class DiffApiTests(DiffApiFixture):
    def setUp(self):
        super().setUp()
        # 六项默认验证使用固定 git 输出，只让工作树一侧的内容随测试编辑变化。
        (self.project / '.git').mkdir()
        (self.project / '审阅.md').write_bytes(b'working\nkeep\n')
        self.enterContext(patch.object(C, '_diff_git', side_effect=self.diff_fixture))
        self.enterContext(patch.object(C, 'project_context', return_value=(None, '')))
        self.enterContext(patch.object(C, 'choice_context', side_effect=lambda job, cfg: (job, {})))

    def diff_fixture(self, root, args, limit):
        self.assertEqual(root, str(self.project))
        if args[0] == 'ls-files' or '--cached' in args:
            return b'', False
        lines = (self.project / '审阅.md').read_bytes().splitlines(keepends=True)
        raw = '1\t1\t审阅.md\0\0diff --git a/审阅.md b/审阅.md\n@@ -1 +1 @@\n-staged\n'.encode()
        raw += b''.join(b'+' + line for line in lines)
        return raw[:limit], len(raw) > limit

    def test_http_excerpt_checks_side_idempotency_and_changes(self):
        req = dict(ref=self.ref, target='claude', prompt='复核删除行', quote=self.quote, request_id='same-quote')
        code, answer = self.post('/api/ask', req)
        self.assertEqual(code, 200, answer)
        self.assertEqual(self.post('/api/ask', req), (code, answer))
        C.spawn_runner.assert_called_once()
        d = self.records / answer['id']
        with patch.object(C.Participant, 'ask', return_value={'text': 'ok'}):
            C.run_job(str(d))
        sent = (d / 'prompt.md').read_text(encoding='utf-8')
        self.assertIn('审阅.md · 未暂存 · 旧侧 1–1\nstaged', sent)
        self.assertEqual(C.rjson(d / 'job.json')['sandbox'], 'read-only')
        stale = dict(self.quote, side='new', text='working')
        (self.project / '审阅.md').write_bytes(b'changed\nkeep\n')
        changed = dict(req, quote=stale)
        changed.pop('request_id')
        for extra in ({}, {'request_id': 'changed-quote'}):
            self.assertEqual(self.post('/api/ask', dict(changed, **extra)), (409, {'ok': False, 'error': 'changed'}))
        self.assertEqual(C.spawn_runner.call_count, 1)

    def test_repeat_restores_original_quote_and_rechecks_even_after_another_repeat(self):
        quote = dict(self.quote, side='new', text='working')
        _, result = self.post('/api/ask', dict(ref=self.ref, target='codex', quote=quote, prompt='review'))
        first = result['id']
        repeat = dict(ref=first, again=True, prompt='second review')
        code, result = self.post('/api/ask', repeat)
        self.assertEqual(code, 200, result)
        second = result['id']
        job = C.rjson(self.records / second / 'job.json')
        self.assertEqual((job['ref']['id'], job['quote_ref'], job['quote']), (first, self.ref, quote))
        (self.project / '审阅.md').write_bytes(b'reselected\nkeep\n')
        for rid in (first, second):
            self.assertEqual(self.post('/api/ask', dict(repeat, ref=rid)), (409, {'ok': False, 'error': 'changed'}))
        self.assertEqual(C.spawn_runner.call_count, 2)
        code, result = self.post('/api/ask', dict(repeat, ref=second, quote=dict(quote, text='reselected')))
        self.assertEqual(code, 200, result)
        job = C.rjson(self.records / result['id'] / 'job.json')
        self.assertEqual((job['ref']['id'], job['quote_ref']), (second, self.ref))
        with patch.object(C.Participant, 'ask', return_value={'text': 'ok'}) as send:
            C.run_job(str(self.records / result['id']))
        self.assertEqual(send.call_args.args[0].count('reselected'), 1)

    def test_old_panel_draft_and_repeated_question_send_one_verified_excerpt(self):
        q = dict(self.quote, side='new', text='working')
        prompt = 'Review these lines\n\n审阅.md · Unstaged · New side 1–1\nworking\nMy comment.'
        _, result = self.post('/api/ask', dict(ref=self.ref, target='codex', quote=q, prompt=prompt))
        with patch.object(C.Participant, 'ask', return_value={'text': 'ok'}) as send:
            C.run_job(str(self.records / result['id']))
        self.assertEqual(send.call_args.args[0].count('working'), 1)
        self.assertIn('My comment.', send.call_args.args[0])

    def test_copy_only_and_mcp_never_dispatch_stale_quotes(self):
        args = dict(target='antigravity', ref=self.ref, quote=self.quote, prompt='Q')
        code, reply = self.post('/api/ask', args)
        self.assertEqual((code, reply['copy_only']), (200, True))
        with patch.object(MCP, 'start_job', return_value=None) as start, patch.object(MCP, 'wait_done', return_value=('ok', False)):
            self.assertEqual(MCP.tool_call('council_ask', args), (reply, False))
            start.assert_not_called()
            with self.assertRaises(C.QuoteChanged):
                MCP.tool_call('council_ask', dict(args, target='codex', quote=dict(self.quote, text='stale')))
            start.assert_not_called()
            self.assertEqual(MCP.tool_call('council_ask', dict(args, target='codex', project_dir=str(self.root))), ('ok', False))
            job = C.rjson(Path(start.call_args.args[0]) / 'job.json')
            self.assertEqual((job['cwd'], job['sandbox'], job['quote']), (str(self.project), 'read-only', self.quote))
        C.spawn_runner.assert_not_called()

    def test_queued_quote_is_checked_again_before_dispatch(self):
        args = dict(target='codex', prompt='Q', quote=dict(self.quote, side='new', text='working'), ref=self.ref)
        _, reply = self.post('/api/ask', args)
        (self.project / '审阅.md').write_bytes(b'other\n')
        with self.assertRaisesRegex(C.CouncilError, 'changed'), patch.object(C.Participant, 'ask') as ask:
            C.run_job(str(self.records / reply['id']))
        ask.assert_not_called()

    def test_bound_size_and_remote_refusal(self):
        (self.project / '审阅.md').write_text('large\n' * 100000, encoding='utf-8')
        with self.opener.open(self.url) as response:
            raw = response.read()
        self.assertLessEqual(len(raw), 400 * 1024)
        self.assertTrue(json.loads(raw)['truncated'])
        remote = {'enabled': True, 'port': self.port, 'dns': 'remote.example.test', 'owner': 'r@example.test'}
        req = Request(self.url, headers={'X-Forwarded-Host': remote['dns'], 'Tailscale-User-Login': remote['owner']})
        with patch.object(C, 'remote_cfg', return_value=remote), \
                patch.object(C, 'record_diff', side_effect=AssertionError('remote must not read git')), self.assertRaises(HTTPError) as err:
            self.opener.open(req)
        self.assertEqual(err.exception.code, 403)
        err.exception.close()
