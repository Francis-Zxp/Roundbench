"""共用 pytest、Python 工作进程和 Node 面板样本的隔离边界。"""
import ctypes
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from unittest.mock import Mock


def private_environment(root, setenv, unsetenv, replace):
    profile = root / 'profile'
    temp = root / 'tmp'
    profile.mkdir(exist_ok=True)
    temp.mkdir(exist_ok=True)
    for name, value in (('HOME', profile), ('USERPROFILE', profile), ('COUNCIL_LIVE_HOME', root / 'live'),
                        ('LOCALAPPDATA', profile / 'Local'), ('APPDATA', profile / 'Roaming'),
                        ('ProgramData', root / 'ProgramData'), ('ProgramFiles', root / 'Programs'),
                        ('ProgramFiles(x86)', root / 'Programs86'), ('TEMP', temp), ('TMP', temp), ('TMPDIR', temp)):
        setenv(name, str(value))
    for key in list(os.environ):
        if any(part in key.upper() for part in ('TOKEN', 'SECRET', 'PASSWORD', 'API_KEY')):
            unsetenv(key, False)
    for name in ('CODEX_HOME', 'CLAUDE_CONFIG_DIR', 'COUNCIL_WIDGET_LOG', 'ROUNDBENCH_TEST_CASE', 'ROUNDBENCH_TEST_ROOT'):
        unsetenv(name, False)
    replace(tempfile, 'tempdir', str(temp))
    return profile


def private_data(council, root, profile, replace):
    for name in ('REC_DIR', 'TOPIC_DIR', 'WIN_DIR', 'WORK_DIR', 'HANDOFF_DIR', 'CFG_PATH', 'KEEP_FILE',
                 'PANEL_STATE', 'PANEL_DATA', 'PANEL_INDEX', 'PANEL_STATS', 'STATS_CACHE', 'STATS_LOG',
                 'TASKBAR_STATE', 'SERVER_FILE', 'SERVER_LOCK', 'REMOTE_FILE'):
        replace(council, name, str(root / Path(getattr(council, name)).relative_to(council.HOME)))
    replace(council, 'HOME', str(root))
    replace(council, 'AG_DIR', str(profile / '.gemini' / 'antigravity'))
    replace(council, 'CLAUDE_PROJECTS', str(profile / '.claude' / 'projects'))


def private_discovery(council, profile, replace):
    replace(council, '_ag_user32', Mock(return_value=None))
    replace(council, 'windows_app_paths', Mock(return_value=()))
    replace(council, 'muse_aumid', Mock(return_value=''))   # 不读本机注册表里真实装的 Muse
    replace(council, 'shortcut_dirs', Mock(return_value=[str(profile / 'Desktop'), str(profile / 'Programs')]))
    replace(council, 'ag_rpc', Mock(side_effect=council.CouncilError('offline fixture')))
    which = shutil.which
    replace(shutil, 'which', lambda cmd, *a, **kw: which(cmd, *a, **kw) if Path(cmd).stem.lower() in
            ('git', 'pwsh', 'powershell', 'uv') else None)
    if os.name == 'nt':
        try:
            from win32com.shell import shell
        except ImportError:
            return
        replace(shell, 'SHGetFolderPath', Mock(side_effect=OSError('use private folders')))


def private_network(replace, reject, shared=None):
    # 仅跨进程的预览服务需通过临时文件共享实际绑定的端口。
    ports = set()
    bind, resolve = socket.socket.bind, socket.getaddrinfo

    def bind_fixture(sock, address):
        if address[0] != '127.0.0.1' or address[1] == 8765:
            reject('bind')
        bind(sock, address)
        port = sock.getsockname()[1]
        ports.add(port)
        if shared:
            (shared / f'port-{port}').touch()

    def loopback(host, *args, **kwargs):
        if host not in ('127.0.0.1', 'localhost'):
            reject('getaddrinfo')
        return resolve(host, *args, **kwargs)

    def guarded(connect):
        def connect_fixture(sock, address):
            host, port = address[:2]
            if (host != '127.0.0.1' or port == 8765 or
                    not (port in ports or shared and (shared / f'port-{port}').is_file())):
                reject('connect')
            return connect(sock, address)
        return connect_fixture

    replace(socket, 'getaddrinfo', loopback)
    replace(socket.socket, 'bind', bind_fixture)
    for name in ('connect', 'connect_ex'):
        replace(socket.socket, name, guarded(getattr(socket.socket, name)))


def private_desktop(replace, reject, *, allow_icon=False):
    if os.name != 'nt':
        return
    def deny(name):
        return Mock(side_effect=lambda *a, **kw: reject(name))
    replace(os, 'startfile', deny('startfile'))
    replace(ctypes.windll.shell32, 'ShellExecuteW', deny('ShellExecuteW'))
    replace(ctypes.windll.shell32, 'SHChangeNotify', deny('SHChangeNotify'))
    widget = sys.modules.get('任务栏小窗')
    if widget:
        replace(widget.shell32, 'ShellExecuteW', deny('ShellExecuteW'))
        replace(widget.u32, 'CreateWindowExW', deny('CreateWindowExW'))

    def create_icon(*args):
        if not allow_icon or args != (0, 'STATIC', 'icon fixture', 0, 0, 0, 32, 32, None, None, None, None):
            reject('CreateWindowExW')
        create = ctypes.WinDLL('user32').CreateWindowExW
        create.argtypes, create.restype = window.argtypes, window.restype
        return create(*args)

    window = Mock(side_effect=create_icon)
    replace(ctypes.windll.user32, 'CreateWindowExW', window)


def child_guard(root, council=None):
    """独立进程禁止转发启动，在集成进程树测试中只放行固定的休眠子进程。"""
    def reject(name):
        with (root / 'rejected').open('a', encoding='utf-8') as log:
            log.write(name + '\n')
        raise AssertionError(name)

    native = subprocess.Popen
    tree = os.environ.get('ROUNDBENCH_TEST_CASE') in (
        'test_timeout_terminates_model_and_grandchild', 'test_terminating_runner_reaps_its_model_tree',
        'test_stop_ends_the_real_runner_and_its_engine_tree')
    launcher = os.environ.get('ROUNDBENCH_TEST_CASE') == 'test_runner_outlives_a_killed_launcher_tree'

    def popen(argv, *args, **kwargs):
        # 启动器测试：只放行 start_detached 的中间进程（-I -S 的内联程序，由它去起休眠进程）。
        if launcher and argv[:4] == [sys.executable, '-I', '-S', '-c']:
            return native(argv, *args, **kwargs)
        if not tree or argv not in ([sys.executable, '-c', f'import time; time.sleep({n})'] for n in (20, 30)):
            reject('Popen')
        return native(argv, *args, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), **kwargs)

    private_desktop(setattr, reject)
    private_network(setattr, reject, shared=root if 'preview' in os.environ.get('ROUNDBENCH_TEST_CASE', '') else None)
    subprocess.Popen = Mock(side_effect=popen)
    if council:
        private_discovery(council, Path(os.environ['USERPROFILE']), setattr)
        for name in ('launch_codex', 'launch_antigravity', 'launch_muse', 'handoff_to', 'call_codex', 'call_claude',
                     'call_antigravity', 'focus_antigravity', 'tailscale_status', 'ensure_taskbar'):
            setattr(council, name, Mock(side_effect=lambda *a, _name=name, **kw: reject(_name)))
        council.copy_to_clipboard = Mock(return_value=False)   # 测试绝不改用户的剪贴板
        if os.environ.get('ROUNDBENCH_TEST_CASE') == 'test_parallel_processes_keep_all_notes_and_handoffs':
            council.ensure_taskbar = Mock(return_value=False)
        model = council._WindowsModelProcess

        def process(argv, *args, **kwargs):
            if not tree or argv[:2] != [sys.executable, '-c']:
                reject('_WindowsModelProcess')
            return model(argv, *args, **kwargs)

        council._WindowsModelProcess = Mock(side_effect=process)
