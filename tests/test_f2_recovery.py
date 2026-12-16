"""F2 regression tests use disposable topics, project folders and local-provider fixtures."""
import builtins
import json
from pathlib import Path
import time
import unittest
from unittest.mock import Mock, patch

import council as C
import mcp_server as MCP
import 设计预览 as preview
from test_seen import CouncilEnv


class RecoveryTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        local = patch.multiple(C, HOME=str(self.root), CFG_PATH=str(self.root / 'config.json'),
                               HANDOFF_DIR=str(self.root / 'drafts'), PANEL_STATE=str(self.work / 'state.json'),
                               WIN_DIR=str(self.work / 'windows'), PANEL_ON=False, DEPTH=0,
                               ag_rpc=Mock(side_effect=C.CouncilError('offline fixture')))
        local.start()
        self.addCleanup(local.stop)

    def blocked_read(self, file):
        read = builtins.open
        def simulate(path, mode='r', *args, **kwargs):
            if Path(path) == file and 'r' in mode:
                raise PermissionError('fixture sharing violation')
            return read(path, mode, *args, **kwargs)
        return patch('builtins.open', side_effect=simulate)

    def test_kept_topic_member_read_broken_or_busy(self):
        name = C.ensure_topic('first')
        jp, _, _ = C.thread_paths(name)
        rid = self.record('member', thread=name)
        C.save_topic(jp, dict(C.require_topic(jp), turns=[{'id': rid}]))
        C.save_json(C.KEEP_FILE, {'records': [rid]})
        job = self.records / rid / 'job.json'
        for mode in ('readable', 'busy', 'broken'):
            if mode == 'broken':
                job.write_bytes(b'{')
            with self.subTest(mode=mode), self.blocked_read(job if mode == 'busy' else self.root / 'unused'):
                C._SUM_CACHE.clear()
                for dry in (True, False):
                    result = C.delete_items(topics=[C.thread_key(name)], purge=False, permanent=True, dry_run=dry)
                    self.assertEqual((result['topics'], result['kept_skipped']), (0, 1))
                    self.assertTrue(result['skipped'])
                    self.assertTrue(Path(jp).exists())

    def test_old_topic_and_unknown_record_ownership_survive_force(self):
        name = C.ensure_topic('legacy archive')
        jp, _, _ = C.thread_paths(name)
        C.save_topic(jp, {'name': name, 'sessions': {}})
        rid = self.record('unreadable', thread=name)
        (self.records / rid / 'job.json').write_bytes(b'{')
        for dry in (True, False):
            result = C.delete_items(topics=[C.thread_key(name)], permanent=True, purge=False, force=True, dry_run=dry)
            self.assertEqual(result['topic_keys'], [])
            self.assertIn(rid, ' '.join(result['skipped']))

    def test_shared_external_session_retained_for_readable_broken_and_busy_dependencies(self):
        sid = 'b' * 36
        kept = self.records / self.record('kept')
        status = kept / 'status.json'
        C.save_json(status, dict(C.rjson(status), sessions=[dict(engine='claude', id=sid)]))
        external = self.work / 'shared.jsonl'
        external.touch()
        for mode in ('readable', 'busy', 'broken'):
            rid = self.record('remove-' + mode)
            selected = self.records / rid / 'status.json'
            C.save_json(selected, dict(C.rjson(selected), sessions=[dict(engine='claude', id=sid)]))
            if mode == 'broken':
                status.write_bytes(b'{')
            with (self.subTest(mode=mode), self.blocked_read(status if mode == 'busy' else self.root / 'unused'),
                  patch.object(C, '_claude_session_files', return_value=[str(external)])):
                for dry in (True, False):
                    result = C.delete_items([rid], purge=True, permanent=True, dry_run=dry)
                    self.assertEqual((result['record_ids'], result['sessions']), ([rid], 0))
                    if mode != 'readable':
                        self.assertIn(kept.name, ' '.join(result['skipped']))
                    self.assertTrue(external.exists())

    def test_only_explicit_handoff_topics_are_reused(self):
        with (patch.object(C, 'launch_codex', side_effect=AssertionError),
              patch.object(C, 'launch_antigravity', side_effect=AssertionError),
              patch.object(C, 'is_preview', return_value=True), patch.object(C, 'codex_has_council', return_value=True),
              patch.object(C, 'ag_has_council', return_value=True)):
            for target in ('codex', 'antigravity'):
                for title in (None, 'Shared title'):
                    req = dict(target=target, title=title, brief='# Task\nProject brief.')
                    with self.subTest(target=target, title=title):
                        a, b = (C.handoff_to(**req) for _ in range(2))
                        self.assertNotEqual(a['topic'], b['topic'])
                        for hand in (a, b):
                            self.assertIn(hand['topic'], Path(hand['file']).read_text(encoding='utf-8'))
                        self.assertEqual(C.handoff_to(topic=a['topic'], **req)['topic'], a['topic'])

    def test_antigravity_launch_binds_the_shared_or_configured_project(self):
        folder = str(self.work)
        projects = [{'id': 'default', 'name': '会商台'},
                    {'id': 'shared', 'name': 'fixture', 'projectResources': {'resources': [{'folderUri': C.file_uri(folder)}]}}]
        def rpc(method, *args, **kwargs):
            return {'GetCascadeModelConfigData': {'clientModelConfigs': [{'label': 'Gemini 4 Carbon (High)'}]},
                    'ListProjects': {'projectIds': ['default', 'shared']}, 'ReadProjects': {'projects': projects}}[method]
        cli = Mock(return_value=(0, {'response': {'newConversation': {'conversationId': 'c'}}}, {}))
        with patch.multiple(C, ag_rpc=rpc, ag_exe=lambda *a, **kw: 'fixture', ag_hub=lambda deadline=None: {'pid': 123}, ag_cli=cli,
                            focus_antigravity=Mock(), auto_choice=Mock(return_value=('gemini-4-carbon', 'high', '')),
                            _AG_PROJECT={}):
            for root, expected in ((None, 'default'), (folder, 'shared')):
                C.launch_antigravity(str(self.work / 'brief.md'), root, 'topic')
                self.assertEqual(cli.call_args.kwargs['extra_env']['ANTIGRAVITY_PROJECT_ID'], expected)

    def test_fileless_legacy_models_survive_seen_ledger_and_first_settings_save(self):
        self.record('old')
        self.write_seen(1)
        for save in (False, True):
            if save:
                C.write_cfg({'panel': {'lang': 'ko'}})
            for engine, preset in C._LEGACY_PRESETS.items():
                self.assertEqual(C.load_cfg()[engine]['model'], preset['model'])
        C.write_cfg({e: {'model': 'auto', 'effort': 'auto'} for e in C._LEGACY_PRESETS})
        self.assertTrue(all(C.load_cfg()[e]['model'] == 'auto' for e in C._LEGACY_PRESETS))

    def test_new_install_keeps_auto_after_new_history_and_restart(self):
        self.assertTrue(C.ensure_seen())
        self.record('new')
        with patch.object(C, '_SEEN_CACHE', {}):
            for read in (lambda: C.load_cfg(), lambda: C.load_cfg(self.root / 'config.json')):
                self.assertTrue(all(read()[e]['model'] == 'auto' for e in C._LEGACY_PRESETS))

    def test_offline_catalog_backoff_expires_and_preserves_last_success(self):
        rpc = C.ag_rpc
        with patch.object(C.time, 'time', return_value=time.time()) as clock:
            for i in range(4):
                self.assertEqual(len(C.ag_catalog(False)), 8)
            self.assertEqual(rpc.call_count, 1)
            clock.return_value += 601
            rpc.side_effect = None
            rpc.return_value = {'clientModelConfigs': [{'label': 'New Model (High)'}]}
            self.assertEqual(C.ag_catalog(False)[0]['id'], 'new-model')
            clock.return_value += 601
            rpc.side_effect = C.CouncilError('offline again')
            self.assertEqual(C.ag_catalog(False), C.ag_catalog(False))
            self.assertEqual(C.ag_catalog(False)[0]['id'], 'new-model')
            self.assertEqual(rpc.call_count, 3)

    def test_catalog_backoff_survives_a_process_restart(self):
        C.ag_catalog(True)
        with patch.object(C, '_AG_CATALOG_FAILED', {}):
            self.assertEqual(len(C.ag_catalog(True)), 8)
        self.assertEqual(C.ag_rpc.call_count, 1)

    def test_ambiguous_topic_turn_and_empty_status_are_protected(self):
        name = C.ensure_topic('partial')
        jp, _, _ = C.thread_paths(name)
        C.save_topic(jp, dict(C.require_topic(jp), turns=[{'at': 'old'}]))
        rid = self.record('empty')
        C.save_json(self.records / rid / 'status.json', {})
        for dry in (True, False):
            result = C.delete_items(topics=[C.thread_key(name)], permanent=True, force=True, purge=False, dry_run=dry)
            self.assertEqual(result['topic_keys'], [])
            self.assertTrue(result['skipped'])
        self.assertIsNone(C.record_sessions(str(self.records / rid), retained=True))

    def test_old_logs_decide_session_dependencies(self):
        name = C.ensure_topic('old logs')
        quiet = self.record('quiet', state='error', thread=name)   # failed before any session: log has no id
        (self.records / quiet / 'call.log').write_text('codex: not signed in', encoding='utf-8')
        self.assertEqual(C.record_sessions(str(self.records / quiet), retained=True), set())
        never_called = self.record('never called', state='error', thread=name)   # failed before calling anyone
        self.assertEqual(C.record_sessions(str(self.records / never_called), retained=True), set())
        silent = self.record('silent', thread=name)   # finished, yet nothing to examine: still unknown
        self.assertIsNone(C.record_sessions(str(self.records / silent), retained=True))
        big = self.record('big', thread=name)
        sid = '0123abcd-0123-4567-89ab-0123456789ab'
        with open(self.records / big / 'call.log', 'wb') as f:   # id straddles a read block past the old 8 MiB cap
            f.write(b'x' * (8 * 1024 * 1024 - 20) + ('{"thread_id": "' + sid + '"}').encode() + b'x' * 64)
        self.assertEqual(C.record_sessions(str(self.records / big), retained=True), {('codex', sid)})

    def test_unreadable_record_directory_keeps_candidate_topics(self):
        name = C.ensure_topic('directory offline')
        key = C.thread_key(name)
        with patch.object(C, '_record_names', side_effect=PermissionError('fixture directory locked')):
            for dry in (True, False):
                result = C.delete_items(topics=[key], permanent=True, force=True, purge=False, dry_run=dry)
                self.assertEqual(result['topic_keys'], [])
                self.assertTrue(result['skipped'])

    def test_mcp_tools_list_never_waits_for_an_ag_probe(self):
        with patch.object(MCP, 'send') as send:
            MCP.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
        self.assertIn('gemini-4-hydrogen', str(send.call_args.args))
        C.ag_rpc.assert_not_called()

    def test_long_history_reads_language_once(self):
        info = {'notes': [{'text': 'fixture' * 120, 'files': ['a.md'] if i == 499 else []} for i in range(500)]}
        with patch.object(C, 'load_cfg', wraps=C.load_cfg) as get:
            body, count, omitted = C.topic_preamble(info, 'codex', None, None)
        self.assertEqual(count, 500)
        self.assertGreater(omitted, 0)
        self.assertIn('a.md', body)
        self.assertLessEqual(get.call_count, 1)

    def test_preview_all_manifest_icon_revisions_match(self):
        for path in ('/面板.webmanifest', '/面板素材/语言/安装-en.webmanifest', '/面板素材/语言/安装-ko.webmanifest'):
            handler = Mock(path=path)
            handler.demo_clock.return_value = None
            with patch.object(C, 'panel_icon_version', return_value='f2revision'):
                preview.Preview.do_GET(handler)
            status, _, body = handler.send.call_args.args
            self.assertEqual(status, 200)
            icons = json.loads(body)['icons']
            self.assertEqual(sum(icon['src'].endswith('?icon=f2revision') for icon in icons), len(icons))
            self.assertEqual(len(icons), 9)
