import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from _integration import integration
from unittest.mock import patch
import zlib

import council as C


def make_git_fixture(root, files=None):
    """Write a synthetic HEAD, index and worktree directly. No Git mutation commands."""
    files = files or {'现场.md': (b'old\n', b'old\n', b'one\ntwo\n')}
    db = root / '.git'
    (db / 'refs' / 'heads').mkdir(parents=True)
    (db / 'HEAD').write_bytes(b'ref: refs/heads/field\n')

    def git_object(kind, data):
        obj = kind + b' ' + str(len(data)).encode() + b'\0' + data
        digest = hashlib.sha1(obj).hexdigest()
        target = db / 'objects' / digest[:2] / digest[2:]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(zlib.compress(obj))
        return digest

    tree_rows, entries = [], []
    for name, (committed, staged, working) in sorted(files.items()):
        filename = name.encode()
        if committed is not None:
            tree_rows.append(b'100644 ' + filename + b'\0' + bytes.fromhex(git_object(b'blob', committed)))
        if staged is not None:
            blob = bytes.fromhex(git_object(b'blob', staged))
            entry = struct.pack('>10L20sH', 0, 0, 0, 0, 0, 0, 0o100644, 0, 0, len(staged), blob, len(filename)) + filename + b'\0'
            entries.append(entry + bytes(-len(entry) % 8))
        if working is not None:
            (root / name).write_bytes(working)
    tree = git_object(b'tree', b''.join(tree_rows))
    author = 'Test <test@example.org> 1577836800 +0000'
    head = git_object(b'commit', f'tree {tree}\nauthor {author}\ncommitter {author}\n\nFixture title\n'.encode())
    (db / 'refs' / 'heads' / 'field').write_text(head + '\n', encoding='ascii')
    index = struct.pack('>4sLL', b'DIRC', 2, len(entries)) + b''.join(entries)
    (db / 'index').write_bytes(index + hashlib.sha1(index).digest())
    return head


class ProjectContextTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    @unittest.skipUnless(shutil.which('git'), 'requires git')
    @integration
    def test_git_snapshot_changes_limit_and_language(self):
        head = make_git_fixture(self.root)
        sub = self.root / 'docs'
        sub.mkdir()
        for i in range(17):
            (sub / f'{i:02d}.txt').touch()
        job = {'origin': {'cwd': str(self.root.parent)}, 'cwd': str(sub)}
        root = C.project_root(job, {})
        self.assertEqual(root, str(self.root))
        index = self.root / '.git' / 'index'
        before = index.read_bytes()
        for lang, title in [('zh', '项目现场'), ('en', 'Project context'), ('ko', '프로젝트 현황')]:
            with self.subTest(lang=lang):
                info, prefix = C.project_context(root, lang=lang)
                self.assertEqual(info, dict(root=root, branch='field', head=head[:8], dirty=18))
                for expected in [title, 'M 现场.md (+2 −1)', '?? docs/13.txt', 'Fixture title']:
                    self.assertIn(expected, prefix)
                self.assertNotIn('docs/14.txt', prefix)
                self.assertLessEqual(len(prefix.splitlines()), 25)
        self.assertEqual(before, index.read_bytes())
        _, prefix = C.project_context(root, 'workspace-write', write_dir=str(sub))
        self.assertIn(str(sub), prefix.splitlines()[0])

    def test_no_git_retains_project_directory_without_prefix(self):
        root = str(self.root)
        self.assertEqual(C.project_root({'origin': {'cwd': root}}, C.DEFAULTS), root)
        with patch.object(C.subprocess, 'run') as git:
            self.assertEqual(C.project_context(root), (dict(root=root, branch=None, head=None, dirty=None), ''))
            git.assert_not_called()
        with patch.object(C, 'HOME', root):
            self.assertIsNone(C.project_root({'cwd': root}, {}))
        self.assertIsNone(C.project_root({'cwd': root}, {'project_context': False}))
        self.assertEqual(C.project_context(None), (None, ''))

    def test_git_timeout_omits_whole_prefix_but_keeps_root(self):
        (self.root / '.git').write_text('gitdir: example', encoding='ascii')
        sub = self.root / 'sub'
        sub.mkdir()
        root = C.project_root({'project_dir': str(sub), 'cwd': str(self.root.parent)}, {})
        with patch.object(C.subprocess, 'run', side_effect=subprocess.TimeoutExpired('git', 2)) as run:
            self.assertEqual(root, str(self.root))
            self.assertEqual(C.project_context(root), (dict(root=root, branch=None, head=None, dirty=None), ''))
        self.assertEqual(run.call_args.kwargs['timeout'], 2)
        self.assertEqual(run.call_args.kwargs['creationflags'], C.NO_WINDOW)
        self.assertEqual(run.call_args.kwargs['env']['GIT_OPTIONAL_LOCKS'], '0')

    def test_explicit_directory_is_checked_before_creating_any_job(self):
        missing = str(self.root / 'missing')
        with patch.object(C, 'create_record') as create:
            for invalid in [missing, '.', '', 5]:
                for fn in (lambda: C.create_ask_job('codex', 'q', cwd=invalid),
                           lambda: C.create_debate_job('q', project_dir=invalid)):
                    with self.subTest(path=invalid), self.assertRaises(C.CouncilError):
                        fn()
            create.assert_not_called()
        self.assertFalse(Path(missing).exists())

    def test_panel_cli_defaults_to_http_and_preserves_explicit_file_mode(self):
        with patch.object(C, 'open_panel') as start:
            C.main(['panel', '--no-open'])
            start.assert_called_once_with(False, True, False, goto=None)
            C.main(['panel', '--file', '--no-open'])
            start.assert_called_with(False, False, False, goto=None)

    def test_mcp_origin_records_actual_directory(self):
        import mcp_server
        with patch.object(mcp_server.os, 'getcwd', return_value=str(self.root)), patch.object(C, 'desktop_session_title', return_value=None):
            origin = mcp_server.origin({})
            self.assertEqual(origin['cwd'], str(self.root))
            self.assertIsNone(C.project_root({'origin': origin}, {}))
            self.assertEqual(C.project_root({'origin': origin, 'project_dir': str(self.root)}, {}), str(self.root))

    def test_antigravity_uses_folder_uri_not_project_display_name(self):
        first, second = (str(self.root / name / 'repo') for name in ('one', 'two'))
        projects = {'first-id': {'id': 'first-id', 'name': 'repo', 'projectResources': {
            'resources': [{'folderUri': C.file_uri(first)}]}}}
        def rpc(method, body, hub, timeout):
            self.assertTrue(0 < timeout <= 5)
            if method == 'ListProjects':
                return {'projectIds': list(projects)}
            if method == 'ReadProjects':
                return {'projects': list(projects.values())}
            if method == 'CreateProject':
                data = body['project']
                projects[data['id']] = data
                return {}
            self.assertEqual(method, 'ReadProject')
            return {'project': projects[body['id']]}
        with patch.object(C, 'ag_rpc', side_effect=rpc), patch.object(C, '_AG_PROJECT', {}):
            hub = {'pid': 1}
            self.assertEqual(C.ag_project_id(hub, root=first), 'first-id')
            other = C.ag_project_id(hub, root=second)
            self.assertNotEqual(other, 'first-id')
            self.assertEqual(projects[other]['projectResources']['resources'], [{'folderUri': C.file_uri(second)}])
            self.assertEqual(C.ag_project_id(hub, root=second), other)

    def test_ask_passes_project_and_records_before_and_after(self):
        repo = self.root / 'project'
        (repo / '.git').mkdir(parents=True)
        head = 'aabbccdd'
        def snapshot(root, *args, **kw):
            self.assertEqual(root, str(repo))
            dirty = 2 if (sub / 'concurrent-user-edit.md').exists() else 1
            return dict(root=root, branch='field', head=head, dirty=dirty), '【项目现场】\n'
        self.enterContext(patch.object(C, 'project_context', side_effect=snapshot))
        self.enterContext(patch.object(C, 'choice_context', side_effect=lambda job, cfg: (job, {})))
        self.enterContext(patch.object(C, 'ensure_taskbar'))
        sub = repo / 'docs'
        sub.mkdir()
        def reply(prompt, **kw):
            self.assertTrue(prompt.startswith('【项目现场】'))
            self.assertIn('Review changes', prompt)
            self.assertEqual(kw['cwd'], str(repo))
            self.assertIn(str(repo), kw['dirs'])
            self.assertEqual(kw['sandbox'], 'read-only')
            (sub / 'concurrent-user-edit.md').touch()
            return {'text': 'Done'}

        with patch.multiple(C, REC_DIR=str(self.root / 'records'), PANEL_ON=False, DEPTH=0), \
                patch.object(C, 'load_cfg', return_value=C.DEFAULTS), patch.object(C.Participant, 'ask', side_effect=reply):
            job_dir = Path(C.create_ask_job('claude', 'Review changes', cwd=str(sub)))
            C.run_job(str(job_dir))
        status = C.rjson(job_dir / 'status.json')
        self.assertEqual(status['project'], dict(root=str(repo), branch='field', head=head[:8], dirty=1))
        self.assertEqual(status['project_after'], dict(status['project'], dirty=2))
        self.assertEqual(status['cwd'], str(repo))
        with patch.multiple(C, REC_DIR=str(job_dir.parent), PANEL_ON=True):
            C.write_view(str(job_dir))
        detail = json.loads((job_dir / 'view.js').read_text(encoding='utf-8').split('] = ', 1)[1].rstrip(';\n'))
        for key in ('flow', 'project', 'project_after'):
            self.assertEqual(detail[key], status[key])
        self.assertEqual(detail['project_dir'], str(sub))

    @integration
    def test_parallel_config_writes_merge_and_allow_nested_lock(self):
        config = str(self.root / 'config.json')
        with patch.object(C, 'CFG_PATH', config):
            C.write_cfg({'_note': 'kept', 'panel': {'lang': 'en'}})
            code = ('import sys,council as c; c.CFG_PATH=sys.argv[1]; '
                    'c.write_cfg({"panel":{sys.argv[2]:1}})')
            procs = []
            with C.cfg_lock():
                for key in ['position', 'gap']:
                    procs.append(subprocess.Popen([sys.executable, '-B', '-c', code, config, key], creationflags=C.NO_WINDOW))
                C.write_cfg({'codex': {'model': 'test'}})
            for proc in procs:
                self.assertEqual(proc.wait(timeout=15), 0)
        self.assertEqual(json.loads(Path(config).read_text(encoding='utf-8')),
                         {'_model_defaults': 'auto', '_note': 'kept', 'panel': {'lang': 'en', 'auto_open': False, 'position': 1, 'gap': 1},
                          'codex': {'model': 'test'}})

    def test_readonly_model_options_returns_fresh_models_without_writing(self):
        state = self.root / 'state.json'
        state.write_bytes(b'{"ag_models_ts":0}')
        rpc = {'clientModelConfigs': [{'label': 'Gemini Test (Medium)'}]}
        with patch.object(C, 'PANEL_STATE', str(state)), patch.object(C, 'ag_rpc', return_value=rpc), \
                patch.object(os.path, 'expanduser', return_value=str(self.root)):
            models = C.model_options(C.DEFAULTS, persist=False)['options']['antigravity']
        self.assertIn('gemini-test', [m['id'] for m in models])
        self.assertEqual(state.read_bytes(), b'{"ag_models_ts":0}')
        self.assertEqual(list(self.root.iterdir()), [state])
