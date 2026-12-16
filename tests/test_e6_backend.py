import contextlib
import http.client
import http.server
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
import unittest
from _integration import integration
from unittest.mock import Mock, patch
from urllib.parse import quote
import zipfile

import council as C
import mcp_server as MCP
from test_seen import CouncilEnv, stamp
from test_stats import dir_link   # 先导入：设计预览在导入时读文件，不能在 HOME 被换掉之后才第一次导入


class BackendRecovery(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.patch = patch.multiple(
            C, HOME=str(self.root), CFG_PATH=str(self.root / 'config.json'), PANEL_STATE=str(self.root / '面板状态.json'),
            WIN_DIR=str(self.root / '窗口'), REMOTE_FILE=str(self.root / '远程访问.json'), PANEL_HTML=str(self.root / '面板.html'),
            claude_logged_in=lambda: None, detect_stale_clients=lambda: [], tailscale_exe=lambda: None,
            _RC={'t': 0, 'v': {}}, _PUBLISH_ERRORS={}, DEPTH=0)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        Path(C.PANEL_HTML).write_text('<title>fixture</title>', encoding='utf-8')

    def test_seen_failures_allow_all_four_operations_and_recover(self):
        for mode in ('invalid', 'directory', 'unwritable', 'locked'):
            with self.subTest(mode=mode), contextlib.ExitStack() as stack:
                self.seen_file.unlink(missing_ok=True)
                if mode == 'invalid':
                    self.seen_file.write_bytes(b'\xff')
                elif mode == 'directory':
                    self.seen_file.mkdir()
                elif mode == 'unwritable':
                    stack.enter_context(patch.object(C, '_seen_write', side_effect=PermissionError('read only')))
                else:
                    lock = Path(str(self.seen_file) + '.lock')
                    lock.write_text(str(os.getpid()), encoding='ascii')
                    stack.callback(lock.unlink, missing_ok=True)
                self.assertTrue(Path(C.create_ask_job('mock', 'ask')).is_dir())
                self.assertTrue(Path(C.create_debate_job('debate', a='mock', b='mock', moderator='none')).is_dir())
                self.assertTrue(C.write_panel())
                self.assertTrue(C.open_panel(False, serve=False))
                if mode in ('locked', 'unwritable'):
                    self.assertEqual(C.unread_count(), 0)
            self.assertTrue(C.ensure_seen())
        self.assertTrue(list(self.root.glob('已读.json.坏-*')))

    def test_word_limit_applies_to_xml_not_embedded_media(self):
        path = self.root / 'paper.docx'
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('word/media/photo', bytes(6 * 1024**2))
            z.writestr('word/document.xml', '<w:p><w:r><w:t>abcdefgh</w:t></w:r></w:p>')
        self.assertIn('abcdefgh', C.read_text_file(str(path), 80000))
        self.assertIn('截断', C.read_text_file(str(path), 3))
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('word/document.xml', bytes(2 * 1024**2))
        with self.assertRaises(C.CouncilError):
            C.read_text_file(str(path), 8)

    def test_config_backup_and_default_recovery(self):
        path = Path(C.CFG_PATH)
        for bad in (b'', b'\xff', b'[]', None):
            for backup in (None, b'[]', b'{"panel":{"lang":"ko"}}'):
                with self.subTest(bad=bad, backup=backup):
                    path.unlink(missing_ok=True)
                    bak = Path(str(path) + '.bak')
                    bak.unlink(missing_ok=True)
                    if backup is not None:
                        bak.write_bytes(backup)
                    if bad is None:
                        path.mkdir()
                    else:
                        path.write_bytes(bad)
                    before = set(self.root.glob('config.json.坏-*'))
                    buf = io.StringIO()
                    with contextlib.redirect_stderr(buf):
                        first = C.load_cfg()
                        self.assertEqual(C.load_cfg(), first)
                    self.assertEqual(first['panel'].get('lang'), 'ko' if backup and b'lang' in backup else None)
                    self.assertEqual(len(buf.getvalue().strip().splitlines()), 1)
                    self.assertEqual(len(set(self.root.glob('config.json.坏-*')) - before), 1)

    def test_auxiliary_damage_still_serves_page_and_both_datasets(self):
        for file, bad in [('远程访问.json', b'\xff'), ('远程访问.json', b'{"enabled":true,"port":-5}'),
                          ('面板服务.json', b'[1]'), ('面板服务.json', None), ('面板数据.js', b'\xff'),
                          ('面板索引.js', None), ('面板数据.js', None), ('config.json', b'[]'),
                          ('面板状态.json', b'[1]'), ('面板统计.js', None), ('保留.json', b'[1]')]:
            with self.subTest(file=file, bad=bad):
                path = self.root / file
                path.unlink(missing_ok=True)
                if bad is None:
                    path.mkdir()
                else:
                    path.write_bytes(bad)
                d = C.create_ask_job('mock', 'fixture')
                with patch.object(C, 'call_mock', return_value={'text': 'answer'}):
                    C.run_job(d)
                self.assertIn('fixture', C.list_text())
                self.assertTrue(C.write_panel())
                C.write_index(strict=True)
                def get_pages(server):
                    for name in ('面板.html', '面板数据.js', '面板索引.js'):
                        with contextlib.closing(http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)) as conn:
                            conn.request('GET', '/' + quote(name))
                            with conn.getresponse() as response:
                                self.assertEqual(response.status, 200)
                                self.assertTrue(response.read())
                # Real requests, one request-handling thread. Avoid a half-second shutdown poll per case.
                def serve(server):
                    client = threading.Thread(target=lambda: [server.handle_request() for _ in range(3)], daemon=True)
                    client.start()
                    get_pages(server)
                    client.join(3)
                with patch.object(http.server.ThreadingHTTPServer, 'serve_forever', serve):
                    C.serve_panel(port=0)

    def test_queue_rebuild_preserves_new_style_waiters_and_topic_recovery_instructions(self):
        first = C.create_ask_job('mock', 'first', thread='key')
        jp, _, _ = C.thread_paths('key')
        queue = Path(jp + '.queue')
        queue.write_bytes(b'\xff')
        second = C.create_ask_job('mock', 'second', thread='key')
        self.assertEqual(C.rjson(queue)['jobs'], [Path(first).name, Path(second).name])
        self.assertTrue(list(queue.parent.glob(queue.name + '.坏-*')))
        Path(jp).write_bytes(b'[')
        with self.assertRaisesRegex(C.CouncilError, '备份') as exc:
            C.require_topic(jp)
        self.assertIn(jp, str(exc.exception))

    def test_normalized_topic_lookup_unique_and_ambiguous(self):
        name = C.ensure_topic('ＡＢ　研究！')
        self.assertEqual(C.thread_key('AB_研 究'), C.thread_key(name))
        d = C.create_ask_job('mock', 'q', thread='AB_研究')
        self.assertEqual(C.rjson(Path(d, 'job.json'))['thread'], name)
        C.wjson(self.topics / 'legacy.json', {'name': 'AB研究。', 'sessions': {}})
        with self.assertRaisesRegex(C.CouncilError, '多个|歧义'):
            C.thread_key('AB__研究')

    def test_meaningful_symbols_keep_topics_apart(self):
        # 只去首尾句读和引号：C++ 与 C#、方案A+ 与 方案A 不能并成一个话题。
        for first, second in (('C++', 'C#'), ('方案A+', '方案A')):
            with self.subTest(first=first):
                C.ensure_topic(first)
                self.assertNotEqual(C.thread_key(first), C.thread_key(second))
        C.ensure_topic('问题清单')
        self.assertEqual(C.thread_key('「问题清单」？'), C.thread_key('问题清单'))

    def test_old_unclaimed_records_expire_after_two_minutes(self):
        for age, state in ((115, 'queued'), (125, 'error')):
            rid = self.record('q' + str(age), stamp(time.time() - age), state='queued')
            self.assertEqual(C.read_job_status(str(self.records / rid))['state'], state)

    def test_all_entrypoints_record_owner_and_fail_unclaimed_attempt(self):
        for entry in ('cli', 'background', 'mcp', 'panel'):
            with self.subTest(entry=entry), patch.object(C, '_require_runner_start', side_effect=C.CouncilError('fixture claim')), \
                    patch.object(C, 'cli_origin', return_value={}), patch.object(MCP, 'show_panel'), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                if entry in ('cli', 'background'):
                    self.assertNotEqual(C.main(['ask', 'mock', entry] + (['--background'] if entry == 'background' else [])), 0)
                elif entry == 'mcp':
                    with self.assertRaises(C.CouncilError):
                        MCP.tool_call('council_ask', {'target': 'codex', 'prompt': entry})
                else:
                    with self.assertRaises(C.CouncilError):
                        C._panel_action('/api/ask', dict(target='codex', prompt=entry, request_id='fixture'), lambda key: False)
                directory = next(self.records.glob('*-' + entry))
                st = C.rjson(directory / 'status.json')
                self.assertEqual(st['submitter_pid'], os.getpid())
                self.assertIn('submitter_birth', st)
                self.assertEqual((st['state'], 'fixture claim' in st['error']), ('error', True))

    def test_model_names(self):
        for model in ('opus[1m]', '厂商/模型名', '模型:标签', 'provider/opus[1m]:v2', 'gpt-6.1'):
            self.assertTrue(C.valid_model(model), model)
        for model in ('', ' ', '-m', '--model', 'a b', 'x\ny', 'a&b', 'a|b', 'a>b', "a'b", 'a"b', 'a%z%', 'a$z', 'x' + chr(96) + 'b'):
            self.assertFalse(C.valid_model(model), model)

    def test_disagreement_table(self):
        yes = ['无实质分歧', '没有实质分歧。', '无实质性分歧', '**无实质分歧。**', '“无实质分歧”',
               '无实质分歧（方案细节另定）', '无实质分歧，执行顺序可调整。', '无实质分歧 (已达成共识)',
               '「无实质分歧」。', '- 无实质分歧', '1. 无实质分歧', '> **没有实质分歧**', '无实质分歧。',
               '无实质分歧：双方都同意先做小样本。', '无实质分歧；执行顺序可调整', '没有实质性分歧']
        no = ['仍有分歧', '并非无实质分歧', '无实质分歧，但在 X 上反对', '无实质分歧（仍有分歧）',
              '仍有分歧：测量方法不同', '不认同“无实质分歧”', '无法判断', '无实质分歧吗？',
              '无实质分歧，但我不同意样本设计', '还没达成一致', '有实质性分歧', '似乎无实质分歧']
        for value in yes + no:
            with self.subTest(value=value):
                self.assertEqual(C.converged('### **【分歧状态】**\n' + value), value in yes)

    def test_claude_stderr_tail_scrubs_tokens_and_keeps_session_for_cleanup(self):
        sid = '12345678-1234-4234-a234-123456789012'
        d = Path(C.create_debate_job('q', a='claude', b='mock', moderator='none'))
        err = 'ignored-early ' + ('a' * 700) + '\nAuthorization: Bearer test-secret\nAPI_KEY=other-secret\nactionable tail'
        output = json.dumps(dict(type='result', is_error=True, session_id=sid))
        with patch.multiple(C, claude_command=lambda: ['fixture'], claude_env=lambda *a: {},
                            run_proc=lambda *a, **k: (1, output, err)):
            with self.assertRaises(C.CouncilError) as exc:
                C.call_claude('q', 'opus', 'high', cwd=str(self.root), log_path=d/'甲.log')
        for inspected in (str(exc.exception), (d/'甲.log').read_text(encoding='utf-8')):
            self.assertIn('actionable tail', inspected)
            for private in ('test-secret', 'other-secret', 'ignored-early'):
                self.assertNotIn(private, inspected)
        self.assertIn(('claude', sid), C.record_sessions(str(d)))

    def test_legacy_window_project_migration_raw_and_history(self):
        jp, _, _ = C.thread_paths('session')
        C.ensure_topic('session')
        window = C.engine_cwd('claude')
        topic = C.require_topic(jp)
        topic['sessions']['claude'] = {'id': 'original', 'cwd': window}
        topic['turns'] = [dict(engine='claude', question='old-q', answer='old-a')]
        C.save_topic(jp, topic)
        project = self.root.parent / (self.root.name + '-project')
        project.mkdir()
        self.addCleanup(project.rmdir)
        def answer(p, prompt, **kw):
            self.calls.append((p.session_id, kw, prompt))
            p.session_id = p.session_id or 'fresh'
            return {'text': 'answer'}
        self.calls = []
        with patch.object(C.Participant, 'ask', answer), patch.object(C, 'project_context', return_value=({}, '【项目现场】\n')):
            def ask(text, **kw):
                d = C.create_ask_job('claude', text, thread='session', **kw)
                C.run_job(d)
            ask('next', cwd=str(project))
            sid, opts, prompt = self.calls[-1]
            self.assertEqual((sid, opts['cwd']), ('original', window))
            self.assertIn(str(project), opts['dirs'])
            self.assertIn('【项目现场】', prompt)
            self.assertNotIn('old-q', prompt)
            ask('raw', cwd=str(project), raw=True)
            self.assertEqual(self.calls[-1][2], 'raw')
            current = C.require_topic(jp)
            current['sessions']['claude']['cwd'] = str(self.root/'moved-away')
            C.save_topic(jp, current)
            ask('after move')
            self.assertEqual(self.calls[-1][:1], (None,))
            self.assertEqual(self.calls[-1][1]['cwd'], window)
            self.assertIn('old-q', self.calls[-1][2])
            self.assertIn('original', C.require_topic(jp)['sessions']['claude']['previous'])

    def test_cli_relative_and_new_write_directory(self):
        missing = self.root/'sub'/'new'
        with patch.object(C, 'cli_origin', return_value={}), patch.object(C, 'run_job', return_value=None), \
                patch.object(C, 'record_fetched'), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(C.main(['ask', 'mock', 'relative', '--cwd', '.']), 0)
            d = next(self.records.glob('*-relative'))
            self.assertEqual(C.rjson(d/'job.json')['cwd'], os.path.realpath('.'))
            self.assertEqual(C.main(['ask', 'codex', 'write', '--cwd', str(missing), '--sandbox', 'workspace-write']), 0)
            self.assertTrue(missing.is_dir())
            self.assertEqual(C.main(['ask', 'mock', 'missing', '--cwd', str(missing/'no')]), 2)

    def test_cli_receipt_failure_keeps_answer_and_exit_code(self):
        with patch.object(C, 'cli_origin', return_value={}), patch.object(C, 'record_fetched', side_effect=OSError('receipt failure')), \
                patch.object(C, 'call_mock', return_value={'text':'fixture-answer'}):
            for args in (['ask', 'mock', 'delivery'], ['show', 'latest']):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(C.main(args), 0)
                self.assertIn('fixture-answer', out.getvalue())
                self.assertIn('receipt failure', err.getvalue())

    def test_panel_partial_warning_cli_mcp_and_visible_failure(self):
        with patch.multiple(C, write_panel=lambda: False, panel_url=lambda: 'http://127.0.0.1:1/test',
                            open_url=Mock(), reuse_panel_window=lambda *a, **k: False):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(C.main(['panel']), 0)
            self.assertIn(C.PANEL_DATA, err.getvalue())
            self.assertTrue(C.open_url.called)
            reply, failed = MCP.tool_call('council_panel', {'open':False})
            self.assertFalse(failed)
            self.assertIn(C.PANEL_DATA, reply)
        with patch.object(C, 'panel_url', side_effect=C.CouncilError('offline')), patch.object(C, 'open_url') as open_page, \
                patch.object(C, 'reuse_panel_window', return_value=False):
            self.assertEqual(C.main(['panel', '--app']), 0)
            open_page.assert_called_once_with(Path(C.PANEL_HTML).as_uri(), app=False)

    def test_antigravity_safe_model_fetch_retries_only_before_creation(self):
        failure = dict(error='failed to fetch available models: rpc error: code = Unavailable desc = use of closed network connection')
        hub = dict(pid=1, httpPort=1234)
        success = (0, {'response': {'newConversation': {'conversationId': 'conversation'}}}, hub)
        for outcomes, delays, ok in (([failure, failure, success], [2,5], True), ([failure]*4, [2,5,10], False),
                                      ([dict(error='invalid model')], [], False)):
            with self.subTest(delays=delays), patch.multiple(C, ag_exe=lambda *a:'fake', ag_hub=lambda deadline=None:hub,
                    ag_alive=lambda h:True, ag_project_id=lambda *a:None, ag_wait=lambda *a:('ok',{},[])), \
                    patch.object(C,'ag_cli',side_effect=[x if isinstance(x,tuple) else (1,x,hub) for x in outcomes]) as cli, \
                    patch.object(time, 'sleep') as sleep:
                progress = []
                if ok:
                    reply = C.call_antigravity('question','pro',on_progress=progress.append)
                    self.assertEqual(reply['warnings'], [])
                else:
                    with self.assertRaises(C.CouncilError) as exc:
                        C.call_antigravity('question','pro',on_progress=progress.append)
                    if delays:
                        self.assertIn('正忙', str(exc.exception))
                        self.assertIn('closed network connection', str(exc.exception))
                self.assertEqual([c.args[0] for c in sleep.call_args_list], delays)
                self.assertEqual(len(progress), len(delays))
                self.assertEqual(cli.call_count,len(outcomes))

    def test_antigravity_only_confirmed_end_allows_next_delivery(self):
        ticket = dict(turn='fixture', before=-1, sent_at=time.time(), delivery='accepted')
        for mode in ('quota', 'model', 'closed', 'idle', 'answered', 'busy'):
            with self.subTest(mode=mode):
                rows = [dict(type='USER_INPUT',step_index=0,content='[council-turn fixture]')]
                if mode in ('quota','model'):
                    rows.append(dict(type='PLANNER_RESPONSE',step_index=1,status='ERROR',content=mode))
                if mode == 'answered':
                    rows.append(dict(type='PLANNER_RESPONSE',step_index=1,status='DONE',content='previous'))
                def read(conv, cache):
                    cache['sig'] = (1,2,int((time.time()-(1000 if mode=='idle' else 4))*1e9))
                    return rows
                hub = dict(pid=2, httpPort=1)
                past = dict(ticket,sent_at=time.time()-(1000 if mode=='idle' else 4),host_pid=1 if mode=='closed' else 2)
                with patch.multiple(C,ag_exe=lambda *a:'fake',ag_rows=read,ag_hub=lambda deadline=None:hub,ag_wait=lambda *a:('ok',{},[])), \
                        patch.object(C,'ag_cli',side_effect=[(0,{},hub),(0,{'response':{'sendMessage':True}},hub)]) as cli:
                    if mode in ('busy', 'closed', 'idle'):
                        with self.assertRaisesRegex(C.CouncilError,'上一轮'):
                            C.call_antigravity('next','pro','conversation',pending=past)
                        self.assertEqual(cli.call_count,1)
                    else:
                        self.assertEqual(C.call_antigravity('next','pro','conversation',pending=past)['text'],'ok')
                        self.assertEqual(cli.call_count,2)

    @integration
    def test_actual_junction_parent_and_record_containment(self):
        real, alias = self.root/'real-parent', self.root/'alias-parent'
        app = real/'app'
        app.mkdir(parents=True)
        shutil.copy2(C.__file__, app/'council.py')
        shutil.copytree(C.TPL_DIR, app/'模板')
        (app/'面板.html').write_text('<html><body>fixture</body></html>',encoding='utf-8')
        dir_link(real, alias)
        probe = """
import contextlib,http.client,io,json,os,sys,threading
from pathlib import Path
from urllib.parse import quote
sys.path.insert(0,sys.argv[1])
import council as c
c.ensure_taskbar=lambda:None
c.panel_state=lambda **k:{}
c.ag_panel_info=lambda **k:{}
c.claude_plan_usage=c.claude_live_cached=lambda:{}
c.detect_stale_clients=lambda:[]
c.cli_origin=lambda *a:{}
out=io.StringIO()
with contextlib.redirect_stdout(out):
 assert c.main(['ask','mock','junction-test'])==0
 directory=c.resolve('latest')
 assert c.main(['list'])==0 and c.main(['status',Path(directory).name])==0
 assert c.read_job_status(directory)['state']=='done' and '待核实' not in out.getvalue()
 assert c.write_panel() and Path(directory).name in c.live_snapshot()['jobs']
 ready=threading.Event()
 servers=[]
 def capture(server):
  servers.append(server)
  ready.set()
 thread=threading.Thread(target=c.serve_panel,kwargs={'port':0,'on_ready':capture},daemon=True)
 thread.start()
 assert ready.wait(5)
 try:
  for name in ('面板.html','面板数据.js','面板索引.js'):
   with contextlib.closing(http.client.HTTPConnection('127.0.0.1',servers[0].server_port,timeout=3)) as conn:
    conn.request('GET','/'+quote(name))
    with conn.getresponse() as reply: assert reply.status==200 and reply.read()
 finally:
  servers[0].shutdown()
  thread.join(5)
print(json.dumps([c.HOME,Path(directory).name in c._record_names(contained=True),'junction-test' in out.getvalue()]))
"""
        env = dict(os.environ, USERPROFILE=str(self.root/'profile'), AI_COUNCIL_DEPTH='0',
                   COUNCIL_LIVE_HOME=str(app), AI_COUNCIL_MOCK_DELAY='0')
        for base in (alias, real):
            p = subprocess.run([sys.executable,'-B','-X','utf8','-c',probe,str(base/'app')], cwd=base/'app',
                               env=env, capture_output=True, encoding='utf-8', timeout=15, creationflags=C.NO_WINDOW)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(json.loads(p.stdout),[str(app.resolve()),True,True])

    def test_config_notice_is_delivered_once_on_the_local_page(self):
        Path(C.CFG_PATH).write_bytes(b'\xff')
        Path(C.PANEL_HTML).write_text('<html><body>fixture</body></html>',encoding='utf-8')
        C.load_cfg()
        def serve(server):
            client = threading.Thread(target=lambda:[server.handle_request() for _ in range(2)],daemon=True)
            client.start()
            for expected in (True, False):
                with contextlib.closing(http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=3)) as conn:
                    conn.request('GET','/'+quote('面板.html'))
                    with conn.getresponse() as response:
                        self.assertEqual(('配置已恢复' in response.read().decode()),expected)
            client.join(3)
        with patch.object(http.server.ThreadingHTTPServer,'serve_forever',serve):
            C.serve_panel(port=0)

    def test_ag_hub_pid_uncertainty_and_port_without_tasklist(self):
        root = self.root/'fake-ag'
        (root/'daemon').mkdir(parents=True)
        hub = dict(pid=123,httpPort=4567,csrfToken='synthetic')
        C.wjson(root/'daemon/hub_test.json',hub)
        for identity, port, available in ((None,True,True),(None,False,False),(True,False,False),(False,True,False),(True,True,True)):
            with self.subTest(identity=identity,port=port),patch.multiple(C,AG_DIR=str(root),ag_process=lambda pid:identity,
                    ag_port_open=lambda number:port), patch.object(subprocess,'run',side_effect=AssertionError('tasklist')):
                if available:
                    self.assertEqual(C.ag_hub(),hub)
                else:
                    # 进程确实在、端口连不上：应用开着但本机服务卡死了，不能说成没有打开。
                    with self.assertRaisesRegex(C.CouncilError,'没有响应' if identity else '没有打开'):
                        C.ag_hub()
                    self.assertEqual(C._ag_panel_fetch().get('stuck'), True if identity else None)
        with patch.object(subprocess,'run',side_effect=AssertionError('tasklist')):
            if os.name=='nt':
                self.assertIs(C.ag_process(os.getpid()),False)

    def test_cached_relay_choice_never_authorizes_a_new_request(self):
        cfg = dict(C.DEFAULTS,claude=dict(C.DEFAULTS['claude'],backend='relay'))
        with patch.object(C,'load_cfg',return_value=cfg):
            for kwargs,want in (({},'sub'),({'model':'opus','effort':'high'},'sub'),
                                ({'model':'opus','effort':'high','backend':'relay'},'relay')):
                job = C.rjson(Path(C.create_ask_job('claude','charge',**kwargs),'job.json'))
                self.assertEqual(job['target']['backend'],want)
                preview = C.ask_preview(job['id'])
                self.assertEqual((preview['target'],preview['backend']),('claude','sub'))

    def test_debate_fallback_moderator_is_always_subscription(self):
        # 用户只给辩手授权了中转站时，替补主持仍走订阅；任务里记下的替补也不带 relay。
        d = C.create_debate_job('q', a='claude:opus:high', b='mock', moderator='mock', claude_backend='relay', rounds=0)
        job = C.rjson(Path(d, 'job.json'))
        self.assertEqual(job['a']['backend'], 'relay')
        self.assertEqual(job['claude_fallback']['backend'], 'sub')

    def test_stopped_new_ag_delivery_is_cleared_and_unknown_error_not_replayed(self):
        for error, cleared in [('RESOURCE_EXHAUSTED: quota exceeded',True),('invalid model',True),('client connection lost',False)]:
            pending=[]
            with self.subTest(error=error),patch.multiple(C, ag_exe=lambda:'fake',ag_hub=lambda deadline=None:{'pid':1},
                    ag_project_id=lambda *a:None,ag_cli=lambda *a,**k:(1,{'error':error},{'pid':1})):
                with self.assertRaises(C.CouncilError):
                    C.call_antigravity('q','pro',on_pending=lambda conv,ticket:pending.append(ticket))
                self.assertEqual(pending[-1] is None,cleared)

    def test_unwritable_derived_file_still_served_from_memory(self):
        Path(C.PANEL_DATA).mkdir()
        Path(C.PANEL_INDEX).mkdir()
        real_write = C.write_atomic
        def write(path, text):
            return False if path in (C.PANEL_DATA,C.PANEL_INDEX) else real_write(path,text)
        def serve(server):
            client = threading.Thread(target=lambda:[server.handle_request() for _ in range(2)],daemon=True)
            client.start()
            for name in ('面板数据.js','面板索引.js'):
                with contextlib.closing(http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=3)) as conn:
                    conn.request('GET','/'+quote(name))
                    with conn.getresponse() as response:
                        self.assertEqual(response.status,200)
                        self.assertTrue(response.read().startswith(b'window.COUNCIL_'))
            client.join(3)
        with patch.object(C,'_archive_bad',side_effect=PermissionError('occupied')),patch.object(C,'write_atomic',write), \
                patch.object(http.server.ThreadingHTTPServer,'serve_forever',serve):
            C.create_ask_job('mock','live')
            C.serve_panel(port=0)

    def test_documented_receipt_and_project_root_for_both_assistants(self):
        package = Path(C.__file__).parent
        for name in ('claude','codex'):
            text=(package/'技能'/name/'SKILL.md').read_text(encoding='utf-8')
            for term in ('council_result(id=…, receipt=…)','project_dir','项目根目录','只读','左下角'):
                self.assertIn(term,text)
        readme=(package/'README.md').read_text(encoding='utf-8')
        for term in ('council ask gemini','按提交顺序排队','council panel','--file','指纹','单条删除','call.log',
                     'AI-Council-Backups','PATH 的第一项','Enable'):
            self.assertIn(term,readme)
