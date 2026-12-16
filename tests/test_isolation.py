import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import Mock, patch

import pytest

import council as C

real_ensure_taskbar = C.ensure_taskbar


def test_default_test_environment_is_private():
    tmp_path = Path(C.HOME).parent
    assert Path(C.HOME) != Path(C.__file__).parent
    for path in (C.HOME, C.REC_DIR, C.PANEL_STATE, C.AG_DIR, C.CLAUDE_PROJECTS,
                 C.codex_home(), C.SERVER_FILE, C.WIN_DIR, os.path.expanduser('~')):
        assert Path(path).is_relative_to(tmp_path)
    assert isinstance(C.ag_rpc, Mock)
    assert isinstance(C.subprocess.Popen, Mock)
    assert isinstance(C._WindowsModelProcess, Mock)
    if C.IS_WIN:
        import ctypes
        assert isinstance(os.startfile, Mock)
        assert isinstance(ctypes.windll.shell32.ShellExecuteW, Mock)


def test_unmocked_adapters_cannot_dispatch(isolated_council):
    for name in ('call_codex', 'call_claude', 'call_antigravity',
                 'launch_codex', 'launch_antigravity', 'handoff_to'):
        fn = getattr(C, name)
        assert isinstance(fn, Mock)
        with pytest.raises(AssertionError, match=name):
            fn()
        assert isolated_council.pop() == name


def test_temp_installation_and_known_folders_are_private():
    base = Path(C.HOME).parent
    assert Path(tempfile.gettempdir()).is_relative_to(base)
    assert not Path(tempfile.gettempdir()).is_relative_to(C.HOME)
    for key in ('TEMP', 'TMP', 'TMPDIR', 'ProgramFiles', 'ProgramFiles(x86)', 'ProgramData'):
        assert Path(os.environ[key]).is_relative_to(base)
    assert isinstance(C.windows_app_paths, Mock) and not list(C.windows_app_paths('fixture.exe'))
    assert isinstance(C.shortcut_dirs, Mock)
    assert all(Path(d).is_relative_to(base) for d in C.shortcut_dirs())
    assert C.shutil.which('codex') is None


def test_integration_is_not_a_blanket_permission():
    for name in ('call_codex', 'call_claude', 'call_antigravity',
                 'launch_codex', 'launch_antigravity', 'handoff_to', '_WindowsModelProcess'):
        assert isinstance(getattr(C, name), Mock)
    assert isinstance(C.subprocess.Popen, Mock)
    assert hasattr(socket.socket.connect, '__code__')


test_integration_is_not_a_blanket_permission.integration = True


def test_swallowed_launch_attempt_is_still_a_failure(isolated_council):
    assert isinstance(C.subprocess.Popen, Mock)
    with patch.multiple(C, TASKBAR_PY=__file__, IS_WIN=True, DEPTH=0, PANEL_ON=True):
        assert real_ensure_taskbar() is False
    assert C.subprocess.Popen.call_count == 1
    assert isolated_council.pop() == 'Popen'


def test_preview_flag_alone_cannot_authorize_handoff(isolated_council):
    with patch.object(C, 'is_preview', return_value=True), patch.object(C, 'codex_has_council', return_value=False), \
            pytest.raises(AssertionError, match='handoff_to'):
        C.handoff_to('codex', 'preview only')
    assert isolated_council.pop() == 'handoff_to'


@pytest.mark.skipif(os.name != 'nt', reason='Windows argv')
def test_multilingual_paths_survive_argv_and_uri():
    from urllib.parse import unquote
    from ctypes import byref, c_int, c_wchar_p, POINTER, WinDLL
    root = Path(C.HOME)
    for folder in (root, Path(os.environ['USERPROFILE'])):
        assert all(part in str(folder) for part in ('中文', '한글', ' '))
    script = root / 'council.py'
    with patch.object(C, '__file__', str(script)):
        exe, args = C.launcher_command()
    assert args == f'-X utf8 "{script}" panel --app'
    parse = WinDLL('shell32').CommandLineToArgvW
    parse.restype = POINTER(c_wchar_p)
    count = c_int()
    argv = parse(f'"{exe}" {args}', byref(count))
    try:
        assert argv[:count.value] == [exe, '-X', 'utf8', str(script), 'panel', '--app']
    finally:
        WinDLL('kernel32').LocalFree(argv)
    assert unquote(C.file_uri(root)) == 'file:///' + str(root)[0].lower() + root.as_posix()[1:]


@pytest.mark.skipif(os.name != 'nt', reason='Windows shortcut')
@pytest.mark.parametrize('pywin32', [True, False])
def test_shortcut_apis_preserve_multilingual_paths(pywin32):
    root = Path(C.HOME)
    assert '中文 한글' in str(root)
    target = root / '应用 프로그램.lnk'
    with patch.object(C, '__file__', str(root / 'council.py')):
        exe, args = C.launcher_command()

    def powershell(argv, **kw):
        assert kw['creationflags'] & C.NO_WINDOW
        if '-File' in argv:
            script = Path(argv[-1]).read_text(encoding='utf-8-sig')
            for value in (exe, args, str(root)):
                assert "'" + value.replace("'", "''") + "'" in script
            path = script.split("$ws.CreateShortcut('", 1)[1].split("')", 1)[0]
            Path(path.replace("''", "'")).touch()
        else:
            assert kw['env']['COUNCIL_LINK'] == str(target)
            return Mock(stdout=json.dumps([exe, args]).encode())

    com, shell, props = Mock(), Mock(), Mock()
    link = com.CoCreateInstance.return_value
    link.GetPath.return_value = (exe, 0)
    link.GetArguments.return_value = args
    link.QueryInterface.return_value.Save.side_effect = lambda path, flags: Path(path).touch()
    modules = {'pythoncom': com if pywin32 else None, 'win32com.shell': shell, 'win32com.propsys': props}
    with patch.dict(sys.modules, modules), patch.object(C, '_set_lnk_app_id') as app_id, \
            patch.object(C.subprocess, 'run', side_effect=powershell) as runner:
        C.write_lnk(str(target), exe, args, 'fixture', C.APP_ID)
        assert C.owns_shortcut(target, args)
    if pywin32:
        link.SetPath.assert_called_once_with(exe)
        link.SetArguments.assert_called_once_with(args)
        link.SetWorkingDirectory.assert_called_once_with(str(root))
        runner.assert_not_called()
    else:
        assert runner.call_count == 2
        app_id.assert_called_once()
        com.CoCreateInstance.assert_not_called()


def test_worker_permission_excludes_other_dispatch_and_desktop_refresh():
    from _integration import allowed_command
    case = 'test_cli_loads_the_http_client_on_its_first_network_operation'
    root = Path(C.HOME).parent
    assert allowed_command(case, [sys.executable, '-c', 'pass'], {}, root)
    for argv in (['ie4uinit.exe', '-show'], [sys.executable, '任务栏小窗.py'], ['tailscale', 'status'],
                 ['codex', 'exec'], ['claude', '-p'], ['Antigravity.exe'], ['msedge.exe', 'about:blank']):
        assert not allowed_command(case, argv, {}, root)
        assert not allowed_command('test_powershell_shortcut_failure_keeps_the_old_entry_and_startup_uses_current_home',
                                   argv, {}, root)


def test_network_guard_blocks_before_resolving_or_connecting(monkeypatch):
    from _sandbox import private_network
    connect, resolve = Mock(), Mock()
    monkeypatch.setattr(socket.socket, 'connect', connect)
    monkeypatch.setattr(socket, 'getaddrinfo', resolve)
    def reject(name):
        raise AssertionError(name)
    private_network(monkeypatch.setattr, reject)
    with pytest.raises(AssertionError, match='getaddrinfo'):
        socket.getaddrinfo('outside.invalid', 443)
    for target in (('127.0.0.1', 8765), ('127.0.0.1', 1), ('192.0.2.5', 443)):
        with pytest.raises(AssertionError, match='connect'):
            socket.socket.connect(Mock(), target)
    connect.assert_not_called()
    resolve.assert_not_called()
