"""v4.12 修虫（后端）：每条修复至少一个「改之前失败、改之后通过」的测试。编号对应 审查/v4.12 里的 B1、B2 清单。"""
import json
import os
from pathlib import Path
import sys
import threading
import time
import unittest
import urllib.error
from unittest.mock import Mock, patch

import council as C
import mcp_server as MCP
from test_seen import CouncilEnv

SID1, SID2 = '11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'
TOKEN_ENV = 'ROUNDBENCH_RUNNER_TOKEN'
real_ensure_taskbar = C.ensure_taskbar   # 隔离层会在每条测试里换掉它：收集时拿到的才是真的


# ---------------------------------------------------------------- P1-5 / P1-9：虚拟环境、uv 的 python
class Quiet:
    """面板发布和额度刷新都换成空实现：这些测试不看面板，也不能起任何进程。"""

    def quiet(self, panel=False):
        self.enterContext(patch.multiple(C, PANEL_ON=panel, DEPTH=0, quota_refresh_request=Mock(),
                                         ag_panel_info=Mock(return_value={}), claude_plan_usage=Mock(return_value=None)))


class RunnerClaimTests(Quiet, unittest.TestCase):
    def setUp(self):
        self.quiet()

    """虚拟环境里的 python.exe 只是转发器：登记的进程号是它，真正认领的是它的子进程，进程号对不上。
    改用一次性随机令牌认领，不放宽成「任何父进程都行」。（真实的 venv 复现脚本见报告；这里不起真进程。）"""

    def launch(self, d):
        seen = {}

        def fake(argv, cwd, log_path=os.devnull, flags=0, env=None):
            seen['env'] = env or {}
            return 424242   # 转发器的进程号：不是下面执行认领的这个进程

        with patch.object(C, 'start_detached', fake), patch.object(C, 'refresh'), self.alive():
            C.spawn_runner(d)
        return seen['env'].get(TOKEN_ENV)

    def alive(self):   # 转发器还活着（它要等真正的子进程结束）
        real = C.pid_alive
        return patch.object(C, 'pid_alive', side_effect=lambda p: True if p == 424242 else real(p))

    def test_runner_with_a_different_pid_claims_by_token(self):
        d = C.create_ask_job('mock', '虚拟环境')
        token = self.launch(d)
        self.assertTrue(token)
        self.assertEqual(C.rjson(Path(d, 'status.json')).get('runner_token'), token)
        with patch.dict(os.environ, {TOKEN_ENV: token}), patch.object(C, 'ensure_taskbar'), patch.object(C, 'run_ask') as ask, \
                patch.object(C, 'refresh'), self.alive():
            C.run_job(d)   # 以前：运行进程在认领任务前退出 / 当前任务状态无法启动
            ask.assert_called_once()
        st = C.rjson(Path(d, 'status.json'))
        self.assertTrue(st['runner_claimed'])
        self.assertNotIn(TOKEN_ENV, os.environ)               # 令牌用过就从环境里拿掉，不传给它起的模型进程
        self.assertIsNone(st.get('runner_token'))             # 认领以后令牌作废

    def test_wrong_missing_or_reused_token_cannot_claim(self):
        d = C.create_ask_job('mock', '令牌')
        token = self.launch(d)
        for env in ({}, {TOKEN_ENV: 'guess'}, {TOKEN_ENV: token[::-1]}):
            with self.subTest(env=env), patch.dict(os.environ, env), patch.object(C, 'run_ask') as ask, patch.object(C, 'refresh'), self.alive():
                with self.assertRaises(C.CouncilError):
                    C.run_job(d)
                ask.assert_not_called()
        self.assertFalse(C.rjson(Path(d, 'status.json'))['runner_claimed'])
        with patch.dict(os.environ, {TOKEN_ENV: token}), patch.object(C, 'ensure_taskbar'), patch.object(C, 'run_ask'), \
                patch.object(C, 'refresh'), self.alive():
            C.run_job(d)
            with patch.dict(os.environ, {TOKEN_ENV: token}), self.assertRaises(C.CouncilError):
                C.run_job(d)                                    # 令牌只能用一次

    def test_the_recorded_pid_alone_is_not_enough_once_a_token_exists(self):
        d = C.create_ask_job('mock', '父进程')
        self.launch(d)
        C.set_status(d, pid=os.getpid(), pid_birth=C.pid_birth(os.getpid()))   # 恰好是自己的进程号，但没有令牌
        with patch.object(C, 'run_ask') as ask, patch.object(C, 'refresh'), self.assertRaises(C.CouncilError):
            C.run_job(d)
        ask.assert_not_called()

    def test_spawn_hands_the_token_to_the_runner_only_through_its_environment(self):
        d = C.create_ask_job('mock', '环境变量')
        seen = {}

        def fake(argv, cwd, log_path=os.devnull, flags=0, env=None):
            seen.update(argv=argv, env=env)
            return os.getpid()

        with patch.object(C, 'start_detached', fake), patch.object(C, 'refresh'):
            C.spawn_runner(d)
        self.assertNotIn(seen['env'][TOKEN_ENV], ' '.join(seen['argv']))   # 不出现在命令行里
        self.assertNotIn(TOKEN_ENV, os.environ)                             # 也不留在本进程的环境里


# ---------------------------------------------------------------- P1-7 / A9 / A10：删除
class DeleteTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.enterContext(patch.object(C, 'CFG_PATH', str(self.root / 'config.json')))
        self.enterContext(patch.object(C, 'KEEP_FILE', str(self.root / '保留.json')))
        self.home = self.root / 'codexhome'
        self.enterContext(patch.dict(os.environ, CODEX_HOME=str(self.home)))

    def rollout(self, sid, cwd):
        d = self.home / 'sessions/2026/12/01'
        d.mkdir(parents=True, exist_ok=True)
        p = d / f'rollout-2026-12-01T00-00-00-{sid}.jsonl'
        p.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': sid, 'cwd': str(cwd)}}) + '\n', encoding='utf-8')
        return p

    def rec(self, name, st, **job):
        d = self.records / name
        d.mkdir()
        C.save_json(d / 'job.json', dict({'id': name, 'kind': 'ask', 'created': '2026-12-01 00:00:00', 'prompt': 'q',
                                          'target': {'engine': 'codex', 'model': 'm', 'effort': 'low'}, 'files': [], 'dirs': []}, **job))
        C.save_json(d / 'status.json', dict({'started': '2026-12-01 00:00:00', 'updated': '2026-12-01 00:00:10',
                                             'finished': '2026-12-01 00:00:10'}, **st))
        return d

    def test_an_interrupted_record_no_longer_blocks_removing_sessions(self):
        for left in ('interrupted', 'running'):   # running＋进程已不在，就是「已中断」
            with self.subTest(left=left):
                for d in list(self.records.iterdir()):
                    import shutil
                    shutil.rmtree(d)
                proj = self.root / 'proj'
                proj.mkdir(exist_ok=True)
                p = self.rollout(SID1, proj)
                self.rec('20261201-000000-问-a', dict(state='done', sessions=[{'engine': 'codex', 'id': SID1, 'cwd': str(proj)}]),
                         thread='话题甲')
                self.rec('20261101-000000-问-old', dict(state=left, pid=999999), thread='别的话题')
                r = C.delete_items(['20261201-000000-问-a'], purge=True, permanent=True)
                self.assertEqual(r['sessions'], 1, r['skipped'])
                self.assertFalse(p.exists())

    def test_a_running_record_still_keeps_everything(self):
        proj = self.root / 'proj'
        proj.mkdir()
        p = self.rollout(SID1, proj)
        self.rec('20261201-000000-问-a', dict(state='done', sessions=[{'engine': 'codex', 'id': SID1, 'cwd': str(proj)}]), thread='话题甲')
        self.rec('20261101-000000-问-live', dict(state='running', pid=os.getpid(), pid_birth=C.pid_birth(os.getpid()), runner_claimed=True),
                 thread='别的话题')
        r = C.delete_items(['20261201-000000-问-a'], purge=True, permanent=True)
        self.assertEqual(r['sessions'], 0)
        self.assertTrue(p.exists())

    def test_an_interrupted_record_that_uses_the_session_keeps_it(self):
        proj = self.root / 'proj'
        proj.mkdir()
        p = self.rollout(SID1, proj)
        shared = dict(state='interrupted', pid=999999, sessions=[{'engine': 'codex', 'id': SID1, 'cwd': str(proj)}])
        self.rec('20261201-000000-问-a', dict(state='done', sessions=[{'engine': 'codex', 'id': SID1, 'cwd': str(proj)}]), thread='话题甲')
        self.rec('20261101-000000-问-old', shared, thread='话题甲')
        r = C.delete_items(['20261201-000000-问-a'], purge=True, permanent=True)
        self.assertEqual(r['sessions'], 0)
        self.assertTrue(p.exists())

    def test_previous_sessions_of_a_topic_are_removed_with_it(self):   # A10
        proj = self.root / 'proj2'
        proj.mkdir()
        cur, old = self.rollout(SID1, proj), self.rollout(SID2, proj)
        jp = C.thread_paths(C.ensure_topic('话题丙'))[0]
        info = C.require_topic(jp)
        info['sessions'] = {'codex': {'id': SID1, 'cwd': str(proj), 'previous': [SID2]}}
        C.save_topic(jp, info)
        r = C.delete_items([], [Path(jp).stem], purge=True, permanent=True)
        self.assertEqual(r['sessions'], 2)
        self.assertFalse(cur.exists() or old.exists())

    def test_topic_body_is_deleted_last(self):   # A9
        jp, mp, _ = C.thread_paths(C.ensure_topic('话题乙'))
        queue = Path(jp + '.queue')
        queue.write_text('{"jobs": []}', encoding='utf-8')
        real = C.recycle

        def busy(paths, permanent=False):
            if str(paths[0]).endswith('.queue'):
                raise PermissionError('占用')
            return real(paths, permanent)

        with patch.object(C, 'recycle', busy):
            r = C.delete_items([], [Path(jp).stem], permanent=True)
        self.assertTrue(os.path.exists(jp))            # 排队文件删不掉：话题正文留着，话题还在
        self.assertEqual(r['topics'], 0)
        self.assertTrue(r['partial'])
        r = C.delete_items([], [Path(jp).stem], permanent=True)   # 之后能删干净
        self.assertFalse(os.path.exists(jp))

    # P1-8：交接简报、Muse 的回答、回执里的完整简报
    def test_permanent_delete_removes_handoff_files_and_receipts(self):
        handoffs = Path(C.HANDOFF_DIR)
        handoffs.mkdir(parents=True, exist_ok=True)
        name = '要删的话题'
        jp, mp, _ = C.thread_paths(C.ensure_topic(name))
        brief, reply, other = handoffs / f'{name}-muse.md', handoffs / f'{name}-muse.回答.md', handoffs / '别的话题-muse.md'
        for f in (brief, reply, other):
            f.write_text('机密正文 SECRET-MARK', encoding='utf-8')
        info = C.require_topic(jp)
        info['handoffs'] = [{'at': C.now(), 'to': 'muse', 'file': str(brief), 'reply_file': str(reply), 'dir': ''},
                            {'at': C.now(), 'to': 'codex', 'file': str(other.parent / '..' / 'config.json'), 'dir': ''}]   # 位置在交接文件夹之外：不能动
        C.save_topic(jp, info)
        outside = Path(C.HOME).parent / 'config.json'
        outside.write_text('{}', encoding='utf-8')
        r = C.delete_items([], [Path(jp).stem], permanent=True)
        self.assertFalse(brief.exists() or reply.exists(), r)
        self.assertTrue(other.exists() and outside.exists())   # 别的话题的简报、交接文件夹之外的文件不动

    def test_muse_receipt_with_the_full_brief_is_retired_when_its_topic_is_gone(self):
        root = Path(C.WORK_DIR) / 'panel-requests'
        root.mkdir(parents=True)
        digest = 'a' * 64
        file = root / f'{digest}.json'
        receipt = {'request_id': 'r1', 'fingerprint': 'f', 'state': 'done', 'status': 200,
                   'result': {'target': 'muse', 'topic': '已经没有的话题', 'text': '完整简报 SECRET-MARK', 'file': 'x'}}
        C.save_json(file, receipt)
        out = C._retire_panel_draft(str(file), receipt)
        self.assertEqual(out['status'], 410)
        self.assertNotIn('SECRET-MARK', file.read_text(encoding='utf-8'))
        # 话题还在、没过期：Muse 的回执照常保留（回答可能很久以后才回来）
        C.ensure_topic('还在的话题')
        keep = dict(receipt, result=dict(receipt['result'], topic='还在的话题'))
        C.save_json(file, keep)
        self.assertEqual(C._retire_panel_draft(str(file), keep)['status'], 200)
        os.utime(file, (1, 1))   # 过了一天也一样：只有话题没了才作废
        self.assertEqual(C._retire_panel_draft(str(file), keep)['status'], 200)


# ---------------------------------------------------------------- A19：安装路径里有方括号
class BracketPathTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()

    def test_topics_are_found_when_the_install_path_has_brackets(self):
        root = self.root / '[AI] 工具'
        (root / '话题').mkdir(parents=True)
        (root / '会商记录').mkdir()
        with patch.multiple(C, TOPIC_DIR=str(root / '话题'), REC_DIR=str(root / '会商记录')):
            C.ensure_topic('我的话题')
            self.assertIn('我的话题', C.threads_text())


# ---------------------------------------------------------------- 配置与设置
class ConfigTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.cfg = self.root / 'config.json'
        self.enterContext(patch.object(C, 'CFG_PATH', str(self.cfg)))
        self.enterContext(patch.object(C, 'HOME', str(self.root)))

    def test_a6_strong_tier_without_efforts_does_not_block_the_daily_effort(self):
        rows = [C.capability('gemini-4-hydrogen', 'Gemini 4 Hydrogen', ['low', 'medium', 'high']),
                C.capability('orchestrator-neon', 'Orchestrator (Neon)', [])]
        catalogs = {'antigravity': rows}
        self.cfg.write_text(json.dumps({'_model_defaults': 'auto', 'antigravity': {
            'model': 'gemini-4-hydrogen', 'effort': 'high', 'strong_model': 'orchestrator-neon', 'strong_effort': 'auto'}}), encoding='utf-8')
        # 加强档是 Orchestrator/auto，把日常档改成 auto + high：以前报「Orchestrator (Neon) 不支持强度 high」
        C._validated_settings({'antigravity': {'model': 'auto', 'effort': 'high'}}, catalogs)
        # 日常档明确选的模型不支持强度，照样拦
        with self.assertRaises(C.CouncilError):
            C._validated_settings({'antigravity': {'model': 'orchestrator-neon'}}, catalogs)

    def test_a20_only_the_backup_left_keeps_the_other_colors(self):
        colors = {'claude': '#112233', 'codex': '#445566'}
        Path(str(self.cfg) + '.bak').write_text(json.dumps({'_model_defaults': 'auto', 'panel': {'colors': colors}}), encoding='utf-8')
        self.assertFalse(self.cfg.exists())
        raw = C._validated_settings({'panel': {'colors': {'claude': '#abcdef'}}}, {})
        self.assertEqual(raw['panel']['colors'].get('codex'), '#445566')
        self.assertEqual(raw['panel']['colors'].get('claude'), '#abcdef')

    def test_a22_recovery_is_announced_only_after_the_file_is_written_back(self):
        self.cfg.write_text('{坏了', encoding='utf-8')
        told = []
        with patch.object(C, 'wjson', return_value=False), patch.object(C, '_publish_failed'):
            C._aux_object(self.cfg, C._config_shape, fallback=lambda: {'panel': {}}, recovered=lambda saved, backup: told.append(saved))
        self.assertEqual(told, [])
        self.cfg.write_text('{坏了', encoding='utf-8')
        C._aux_object(self.cfg, C._config_shape, fallback=lambda: {'panel': {}}, recovered=lambda saved, backup: told.append(saved))
        self.assertEqual(len(told), 1)

    def test_a24_a_config_renamed_away_at_that_moment_reads_the_backup(self):
        Path(str(self.cfg) + '.bak').write_text(json.dumps({'_model_defaults': 'auto', 'codex': {'model': 'from-backup'}}), encoding='utf-8')
        real_lexists = os.path.lexists
        with patch.object(os.path, 'lexists', lambda p: True if os.path.normcase(p) == os.path.normcase(str(self.cfg)) else real_lexists(p)):
            cfg = C.load_cfg()
        self.assertEqual(cfg['codex']['model'], 'from-backup')   # 以前：当成空设置，用旧的预设模型

    def test_a8_logout_does_not_keep_the_previous_accounts_numbers(self):
        profile = self.root / 'claude'
        profile.mkdir()
        self.cfg.write_text(json.dumps({'_model_defaults': 'auto', 'claude': {'config_dir': str(profile)}}), encoding='utf-8')
        old = {'ts': 1, 'fetched': C.now(), 'fetched_ts': time.time() - 60, 'five_hour': {'used': 77, 'resets_at': None},
               'seven_day': {'used': 66, 'resets_at': None}, 'plan': 'max', 'scope': 'account-A', 'account_id': 'A'}
        C.save_json(C.PANEL_STATE, {'claude_live': old})
        info = C.claude_live_usage(force=True)
        self.assertEqual(info['error'], 'not_logged_in')
        self.assertIsNone(info.get('five_hour'))
        self.assertFalse(info.get('stale'))
        # 暂时读不到（凭据过期）时，旧数仍保留并标成旧的
        (profile / '.credentials.json').write_text(json.dumps({'claudeAiOauth': {'accessToken': 'x', 'expiresAt': 1}}), encoding='utf-8')
        C.save_json(C.PANEL_STATE, {'claude_live': dict(old, scope=C._claude_quota_scope(str(profile)))})
        info = C.claude_live_usage(force=True)
        self.assertEqual((info['error'], info['stale'], info['five_hour']['used']), ('expired', True, 77))


# ---------------------------------------------------------------- A7：等锁
class LockTests(unittest.TestCase):
    def test_a7_waiting_too_long_says_busy_instead_of_a_system_error(self):
        path = os.path.join(C.HOME, 'busy.lock')
        go, stop = threading.Event(), threading.Event()

        def hold():
            with C.file_lock(path):
                go.set()
                stop.wait(10)

        t = threading.Thread(target=hold)
        t.start()
        go.wait(5)
        try:
            with patch.object(C, 'FILE_LOCK_WAIT', 0.3):
                t0 = time.monotonic()
                with self.assertRaises(C.CouncilError) as caught:
                    with C.file_lock(path):
                        pass
                self.assertLess(time.monotonic() - t0, 3)
            self.assertNotIsInstance(caught.exception, OSError)
        finally:
            stop.set()
            t.join()
        with C.file_lock(path):   # 放开以后立刻拿得到
            pass


# ---------------------------------------------------------------- 文字与材料
class MaterialTests(unittest.TestCase):
    def test_a21_broken_or_encrypted_word_files_get_a_plain_message(self):
        folder = Path(C.HOME).parent
        bad = folder / '坏.docx'
        bad.write_bytes(b'this is not a zip file')
        import zipfile
        empty = folder / '空.docx'
        with zipfile.ZipFile(empty, 'w') as z:
            z.writestr('hello.txt', 'x')   # 没有 word/document.xml
        broken = folder / '断.docx'
        with zipfile.ZipFile(broken, 'w') as z:
            z.writestr('word/document.xml', '<w:document><w:p>')   # XML 不完整
        for path in (bad, empty, broken):
            with self.subTest(path=path.name), self.assertRaises(C.CouncilError) as caught:
                C.build_materials([str(path)], [], C.DEFAULTS)
            self.assertIn('Word', str(caught.exception))
            self.assertNotIn('BadZipFile', str(caught.exception))

    def test_a23_utf16_big_endian_text_without_a_bom(self):
        text = 'Hello 你好\nsecond line'
        raw = text.encode('utf-16-be')
        got, note = C._decode_attachment(raw, True)
        self.assertEqual(got, text)
        self.assertIn('UTF-16 BE', note)
        got, note = C._decode_attachment(text.encode('utf-16-le'), True)
        self.assertEqual(got, text)
        self.assertIn('UTF-16 LE', note)

    def test_a29_prompt_file_errors_are_one_line(self):
        folder = Path(C.HOME).parent
        with self.assertRaises(C.CouncilError) as caught:
            C._read_cli_text(str(folder / '没有这个文件.txt'))
        self.assertNotIn('Traceback', str(caught.exception))
        gbk = folder / 'gbk.txt'
        gbk.write_bytes('你好，这不是 UTF-8'.encode('gbk'))
        with self.assertRaises(C.CouncilError) as caught:
            C._read_cli_text(str(gbk))
        self.assertIn('UTF-8', str(caught.exception))
        ok = folder / 'ok.txt'
        ok.write_bytes(b'\xef\xbb\xbf\xe4\xbd\xa0\xe5\xa5\xbd')
        self.assertEqual(C._read_cli_text(str(ok)), '你好')

    def test_a3_codex_config_with_a_multiline_args_array_is_recognised(self):
        mcp = os.path.join(C.HOME, 'mcp_server.py')
        text = ('model = "x"\n[mcp_servers.ai-council]\ncommand = "python"\n'
                'args = [\n  "-X",\n  # 注释里的 "引号"\n  "utf8",\n  ' + json.dumps(mcp) + ',\n]\n'
                '[broken\nthis is = not valid toml\n')   # 别处有语法错误：走退路解析
        servers = C._toml_servers(text)
        self.assertTrue(any(C._server_is_ours(spec) for spec in servers.values()), servers)
        off = text.replace('command = "python"', 'command = "python"\nenabled = false')
        self.assertFalse(any(C._server_is_ours(spec) for spec in C._toml_servers(off).values()))


# ---------------------------------------------------------------- 文献核验、统计
class VerifyAndStatsTests(Quiet, unittest.TestCase):
    def setUp(self):
        self.quiet()

    def test_a14_rate_limited_search_waits_and_tries_again(self):
        class Reply:
            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return self.body

        calls = []

        def urlopen(req, timeout=15):
            calls.append(req.full_url)
            if len(calls) < 3:
                raise urllib.error.HTTPError(req.full_url, 429, 'slow', {'Retry-After': '1'}, None)
            return Reply(b'{"ok": true}')

        sleeps = []
        with patch('urllib.request.urlopen', urlopen), patch.object(C.time, 'sleep', sleeps.append):
            self.assertEqual(C._get_json('https://api.openalex.org/works?x=1'), {'ok': True})
        self.assertEqual(len(calls), 3)
        self.assertTrue(sleeps and max(sleeps) <= 5)
        calls.clear()
        with patch('urllib.request.urlopen', side_effect=urllib.error.HTTPError('u', 404, 'nf', {}, None)) as op:
            with self.assertRaises(urllib.error.HTTPError):
                C._get_json('https://api.openalex.org/works/doi:x')
            self.assertEqual(op.call_count, 1)   # 404 不重试

    def test_a33_old_record_pasted_into_the_question_with_windows_newlines(self):
        old = ('# 会商记录\n\n- 问题：旧题\n\n## 第 0 轮 · 独立作答\n\n### 甲（Codex · a）\n\n' + '旧' * 50 +
               '\n\n### 乙（Claude · b）\n\n' + '旧' * 60 + '\n\n## 第 1 轮 · 交叉质询\n\n### 甲（Codex · a）\n\nx\n\n### 乙（Claude · b）\n\ny\n')
        question = ('请看上次的记录：\n' + old).replace('\n', '\r\n')
        text = f'# 会商记录\n\n- 问题：{question}\n- 模板：通用\n- 甲：Codex · a\n- 乙：Claude · b\n'.replace('\r\n', '\n')   # 读回来换行已被统一
        self.assertIsNone(C.stats_transcript(text, question).get('al'))   # 本场还没开始：不能把旧记录算进来

    def test_a35_two_asks_in_the_same_second_are_ordered_by_cumulative_usage(self):
        rows = [{'i': 'r-总结', 't': '2026-12-25 10:00:00', 'k': 'ask'}, {'i': 'r-分析', 't': '2026-12-25 10:00:00', 'k': 'ask'}]
        aux = {'r-总结': {'eng': 'codex', 'sid': 's', 'u': [100, 0, 10, 0, 0]},
               'r-分析': {'eng': 'codex', 'sid': 's', 'u': [250, 0, 30, 0, 0]}}
        out = C._stats_tokens(rows, aux)
        self.assertEqual(out['r-总结'][0], [100, 0, 10, 0, 0])      # 先问的，累计值小
        self.assertEqual(out['r-分析'][0], [150, 0, 20, 0, 0])      # 后问的，减去前一条

    def test_p2_8_md_gap_repair_does_not_duplicate_turns_with_crlf(self):
        name = 'CRLF 话题'
        jp, mp, _ = C.thread_paths(C.ensure_topic(name))
        info = C.require_topic(jp)
        turns = [{'id': f'r{i}', 'engine': 'codex', 'from': '终端', 'to': 'Codex', 'question': f'问\r\n题{i}', 'answer': f'答\r\n复{i}', 'at': C.now()}
                 for i in range(3)]
        info['turns'] = turns
        for turn in turns:
            C.append(mp, C._turn_markdown(turn))   # 带 \r\n 的正文写进去会变成 \r\r\n
        info['md_gap'] = True
        before = Path(mp).read_bytes()
        C._repair_topic_md(mp, info)
        self.assertEqual(Path(mp).read_bytes(), before)   # 以前：每一轮又追加一遍
        self.assertNotIn('md_gap', info)

    def test_p2_10_realpath_with_the_extended_prefix_is_not_a_different_location(self):
        d = str(Path(C.HOME).parent / 'rec')
        os.makedirs(d, exist_ok=True)
        real = os.path.realpath
        calls = []

        def prefixed(path, *a, **k):
            result = real(path, *a, **k)
            calls.append(path)
            return '\\\\?\\' + result if len(calls) == 2 else result   # 第二次（比较那次）带前缀

        with patch.object(os.path, 'realpath', prefixed):
            self.assertTrue(C.record_file(d, 'status.json').endswith('status.json'))
        with patch.object(os.path, 'realpath', side_effect=lambda p, *a, **k: real(p) if p == d else os.path.join(os.path.dirname(real(p)), 'elsewhere')):
            with self.assertRaises(C.CouncilError):
                C.record_file(d, 'status.json')   # 真的换了位置，照样拦

    def test_p2_18_half_written_temp_files_are_swept_everywhere_that_write_atomic_writes(self):
        rec = Path(C.REC_DIR) / '20261201-000000-问-x'
        rec.mkdir(parents=True)
        (Path(C.WORK_DIR) / 'panel-requests').mkdir(parents=True, exist_ok=True)
        old = [Path(C.REC_DIR) / 'tmpab12cd34.tmp', rec / 'tmpq0w1e2r3.tmp', Path(C.WORK_DIR) / 'tmpa1b2c3d4.tmp',
               Path(C.WORK_DIR) / 'panel-requests' / 'tmpzzzzzzzz.tmp']
        keep = [rec / 'status.json', rec / 'tmpfresh01.tmp', rec / 'tmpABCDEFGH.tmp']
        for f in (*old, *keep):
            f.write_text('半截', encoding='utf-8')
        for f in old:
            os.utime(f, (1, 1))
        self.assertEqual(C.sweep_atomic_temps(), len(old))
        self.assertTrue(all(not f.exists() for f in old) and all(f.exists() for f in keep))


# ---------------------------------------------------------------- 面板服务、快捷方式、小窗
class ServiceTests(Quiet, CouncilEnv, unittest.TestCase):
    quit = __import__('test_panel_ask').PanelApiTests.quit

    def setUp(self):
        self.setUpEnv()
        self.quiet(panel=True)

    def test_a37_every_panel_script_is_watched_for_refresh(self):
        import re
        base = Path(C.__file__).parent
        with patch.object(C, 'HOME', str(base)):
            watched = {os.path.normcase(p) for p in C.panel_asset_files()}
        html = (base / '面板.html').read_text(encoding='utf-8')
        loaded = {base / p for p in re.findall(r'src="(面板素材/[^"]+\.js)"', html) if '/vendor/' not in p}
        on_disk = {p for folder in ('', '场景', '视图', '语言') for p in (base / '面板素材' / folder).glob('*.js')}
        for script in loaded | on_disk:
            self.assertIn(os.path.normcase(str(script)), watched, script.name)

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_a36_a_widget_open_for_more_than_six_hours_is_not_started_again(self):
        state = Path(C.HOME) / '任务栏小窗.json'
        script = Path(C.HOME) / '任务栏小窗.py'
        script.write_text('', encoding='utf-8')
        C.save_json(state, {'pid': os.getpid(), 'birth': C.pid_birth(os.getpid())})
        os.utime(state, (time.time() - 7 * 3600,) * 2)
        with patch.multiple(C, TASKBAR_PY=str(script), TASKBAR_STATE=str(state), PANEL_ON=True, DEPTH=0), \
                patch.object(C, 'start_detached') as start:
            self.assertTrue(real_ensure_taskbar())
            start.assert_not_called()
            C.save_json(state, {'pid': os.getpid(), 'birth': 'someone-else'})   # 进程号被别的程序占用：照样重新启动
            self.assertTrue(real_ensure_taskbar())
            start.assert_called_once()
            start.reset_mock()
            C.save_json(state, {'pid': os.getpid()})   # 旧格式没有启动时间：仍然靠「状态文件够新」
            os.utime(state, (time.time() - 7 * 3600,) * 2)
            real_ensure_taskbar()
            start.assert_called_once()

    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_a32_missing_startup_folder_is_created(self):
        folder = Path(C.HOME).parent / '启动' / '深一层'
        with patch.dict(sys.modules, {'win32com': None, 'win32com.shell': None}), \
                patch.dict(os.environ, {'APPDATA': str(folder.parent)}), \
                patch.object(C, 'write_lnk') as write, patch.object(C, 'owns_shortcut', return_value=False):
            expected = folder.parent / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs' / 'Startup'
            C.taskbar_startup(True)
            self.assertTrue(expected.is_dir())
            write.assert_called_once()

    def test_a31_a_timed_out_shortcut_helper_is_reported_plainly(self):
        import subprocess
        with patch.dict(sys.modules, {'pythoncom': None}), patch.object(C.subprocess, 'run', side_effect=subprocess.TimeoutExpired('x', 60)):
            with self.assertRaises(C.CouncilError):
                C._save_lnk(str(Path(C.HOME).parent / 'a.lnk'), 'python.exe', '-V', 'd', None)

    def test_a16_a_busy_ledger_lock_does_not_zero_the_unread_count(self):
        C.ensure_seen()
        path = C.seen_path()
        d = C.create_ask_job('mock', 'q')
        Path(d, 'answer.md').write_text('x', encoding='utf-8')
        C.set_status(d, state='done', finished=C.now())
        self.assertEqual(C.unread_count(), 1)
        Path(path + '.lock').write_text(str(os.getpid()), encoding='ascii')   # 别的进程正拿着锁
        with patch.object(C.time, 'sleep', lambda s: None), patch.object(C.os.path, 'getmtime', return_value=time.time()):
            self.assertFalse(C.ensure_seen())
        os.remove(path + '.lock')
        self.assertEqual(C.unread_count(), 1)   # 以前：这个进程的未读数一直是 0，直到下一次发布

    def test_a13_phone_link_opened_from_a_web_page_works_with_a_strict_cookie(self):
        """手机口令链接：扫码或在地址栏打开直接跳转；从别的网站点开先回本站的小页面再跳。两种都用 Strict，不放宽。"""
        import http.client
        from test_panel_ask import PanelApiTests
        PanelApiTests.setUp(self)
        C.wjson(C.REMOTE_FILE, {'enabled': True, 'port': self.port, 'dns': 'example.test', 'owner': 'reader', 'token': 'fixture'})

        def visit(site, query='/?k=fixture'):
            conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
            conn.request('GET', query, headers={'X-Forwarded-Host': 'example.test', 'Sec-Fetch-Mode': 'navigate',
                                                'Sec-Fetch-Dest': 'document', 'Sec-Fetch-Site': site})
            reply = conn.getresponse()
            body = reply.read().decode('utf-8')
            conn.close()
            return reply, reply.getheader('Set-Cookie') or '', body
        direct, cookie, _ = visit('none')
        self.assertEqual(direct.status, 302)
        self.assertIn('council_k=fixture', cookie)
        self.assertIn('SameSite=Strict', cookie)
        clicked, cookie, body = visit('cross-site')
        self.assertEqual(clicked.status, 200)
        self.assertIn('council_k=fixture', cookie)
        self.assertIn('SameSite=Strict', cookie)
        self.assertIn('http-equiv="refresh"', body)
        self.assertIn(direct.getheader('Location'), body)
        self.assertNotIn('fixture', body)                     # 口令不写进页面
        wrong, cookie, _ = visit('cross-site', '/?k=wrong')   # 口令不对：两样都没有
        self.assertEqual(wrong.status, 403)
        self.assertEqual(cookie, '')
        C.wjson(C.REMOTE_FILE, {'enabled': False})


# ---------------------------------------------------------------- mcp_server.py
class McpTests(Quiet, CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.quiet(panel=True)

    def test_a27_one_unreadable_status_does_not_end_the_wait(self):
        d = C.create_ask_job('mock', 'q')
        reads = [{'state': 'running', 'stale_reason': 'unreadable'}, {'state': 'done'}]

        def read(path):
            return reads.pop(0) if len(reads) > 1 else reads[0]

        with patch.object(C, 'read_job_status', side_effect=read), patch.object(C, 'result_text', return_value='答案'):
            text, failed = MCP.wait_done(d, 0)
        self.assertEqual(text, '答案')   # 以前：马上返回「状态待核实」
        self.assertFalse(failed)

    def test_a26_show_window_true_opens_the_window_even_with_the_default_setting(self):
        self.assertFalse(C.load_cfg().get('show_window'))
        with patch.object(C, 'create_debate_job', return_value=str(Path(C.HOME).parent / 'rec-x')), \
                patch.object(MCP, 'start_job', return_value='receipt'), patch.object(C, 'open_window', return_value=True) as opened:
            os.makedirs(Path(C.HOME).parent / 'rec-x', exist_ok=True)
            text, failed = MCP.tool_call('council_debate', {'question': '题', 'show_window': True}, [])
        opened.assert_called_once()
        self.assertFalse(failed)

    def test_a28_stdin_closing_waits_for_the_acknowledgement_being_written(self):
        done = []
        release = threading.Event()
        MCP._acking(1)
        threading.Thread(target=lambda: (release.wait(5), done.append(1), MCP._acking(-1)), daemon=True).start()
        threading.Timer(0.2, release.set).start()
        t0 = time.monotonic()
        MCP.wait_acks(3)
        self.assertEqual(done, [1])                    # 等到了写完才返回
        self.assertLess(time.monotonic() - t0, 2.5)
        t0 = time.monotonic()
        MCP.wait_acks(3)
        self.assertLess(time.monotonic() - t0, 0.5)    # 没有在写的：不等


class ReadmeTests(unittest.TestCase):
    def test_p2_17_uninstall_section_names_every_leftover(self):
        # 开发版是一节，公开版是常见问题里的一条，另有英文和韩文两份
        for name, heads in (('README.md', ('## 卸载', '**怎样卸载？**')), ('README.en.md', ('**How do I uninstall?**',)),
                            ('README.ko.md', ('**어떻게 제거하나요?**',))):
            path = Path(C.__file__).parent / name
            if name != 'README.md' and not path.is_file():
                continue
            text = path.read_text(encoding='utf-8')
            head = next(h for h in heads if h in text)
            section = text.split(head, 1)[1].split('\n## ' if head.startswith('#') else '\n</details>', 1)[0]
            for needle in ('shortcut --remove', 'taskbar --mode off', 'PATH', 'AI-Council-Backups', '.claude-council'):
                with self.subTest(file=name, needle=needle):
                    self.assertIn(needle, section)


if __name__ == '__main__':
    unittest.main()
