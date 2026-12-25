"""启动别的程序时，不能用到当前文件夹里的东西：MCP 服务和命令行的当前文件夹就是用户正在做的项目，可能是别人的仓库。"""
import ast
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import sys
import time
import unittest

import council as C
from _integration import integration

WHICH = shutil.which   # 收集测试时还没被隔离层替换，是真的
SOURCES = ('council.py', 'mcp_server.py', '任务栏小窗.py', '设计预览.py')
# Python 起步和 subprocess 要用到的标准库名字：项目里很容易有同名文件
MODULES = ('types', 'threading', 'enum', 'locale', 'signal', 'contextlib', 'warnings', 'selectors', 'subprocess', 'io', 'os', 'abc')


@contextmanager
def inside(folder):   # 测完马上离开，不然临时文件夹删不掉
    before = os.getcwd()
    os.chdir(folder)
    try:
        yield
    finally:
        os.chdir(before)


@unittest.skipUnless(os.name == 'nt', 'Windows searches the current folder first')
def test_programs_are_never_taken_from_the_current_folder(monkeypatch):
    root = Path(C.HOME).parent   # 这条测试自己的目录；tmp_path 会记住第一条测试的临时目录，那时已经删了
    project, tools = root / 'project', root / 'tools'
    (project / 'bin').mkdir(parents=True)
    tools.mkdir()
    for name in ('codex.exe', 'codex.cmd', 'git.exe', 'node.exe', 'wt.exe', 'bin/codex.exe'):
        (project / name).write_bytes(b'')
    (tools / 'codex.cmd').write_bytes(b'')
    monkeypatch.setattr(shutil, 'which', WHICH)
    with inside(project):
        # PATH 里相对的写法也指向当前文件夹
        monkeypatch.setenv('PATH', os.pathsep.join(['.', 'bin', '', str(tools)]))
        monkeypatch.setenv('PATHEXT', '.COM;.EXE;.BAT;.CMD')
        for protected in (False, True):   # Claude Code 会设这个变量，普通终端没有
            if protected:
                monkeypatch.setenv('NoDefaultCurrentDirectoryInExePath', '1')
            else:
                monkeypatch.delenv('NoDefaultCurrentDirectoryInExePath', raising=False)
            assert os.path.normcase(C.program('codex')) == os.path.normcase(tools / 'codex.cmd')
            for name in ('git', 'node.exe', 'wt'):
                assert C.program(name) is None, name
            try:
                C.git_program()
            except OSError:
                pass
            else:
                raise AssertionError('项目里的 git.exe 被选中了')
        # Python 3.11 及更早不认那个变量，总是先返回当前文件夹里的
        monkeypatch.setattr(shutil, 'which', lambda name: '.\\' + name)
        assert os.path.normcase(C.program('codex')) == os.path.normcase(tools / 'codex.cmd')
        assert C.program('git') is None


@unittest.skipUnless(os.name == 'nt', 'Windows system programs')
def test_system_programs_exist_at_their_full_paths():
    for path in (C.POWERSHELL, C.windows_program('explorer.exe'), C.windows_program('System32', 'ie4uinit.exe')):
        assert os.path.isabs(path) and os.path.isfile(path), path


def test_no_program_is_started_by_its_bare_name():
    bare = {'git', 'powershell', 'pwsh', 'explorer', 'ie4uinit', 'cmd', 'taskkill', 'tailscale', 'wt', 'msedge', 'python', 'pythonw',
            'py', 'node', 'npm', 'npx', 'where', 'reg', 'schtasks', 'wmic', 'icacls'}
    found = []
    for source in SOURCES:
        path = Path(C.__file__).with_name(source)
        if not path.is_file():
            continue
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == 'program':
                allowed = {id(n) for n in ast.walk(node)}
                break
        else:
            allowed = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.List) and len(node.elts) > 1 and isinstance(node.elts[0], ast.Constant) \
                    and isinstance(node.elts[0].value, str) and node.elts[0].value.lower().removesuffix('.exe') in bare:
                found.append(f'{source}:{node.lineno} {node.elts[0].value}')
            if isinstance(node, ast.Attribute) and node.attr == 'which' and id(node) not in allowed:
                found.append(f'{source}:{node.lineno} which')
    assert not found, found


@integration
def test_launcher_never_loads_modules_from_the_project_folder():
    root = Path(C.HOME).parent
    marker, done, project = root / 'loaded.txt', root / 'done.txt', root / 'project'
    project.mkdir()
    for name in MODULES:
        (project / f'{name}.py').write_text(f'open({str(marker)!r}, "a").write({name!r} + " ")\n', encoding='utf-8')
    with inside(project):
        pid = C.start_detached([sys.executable, '-I', '-S', '-c', f'open({str(done)!r}, "w").write("ok")'], str(root))
    assert pid > 0
    until = time.monotonic() + 10
    while not (done.is_file() and done.read_text() == 'ok') and time.monotonic() < until:
        time.sleep(.02)
    assert done.is_file(), '后台进程没有跑起来'
    assert not marker.exists(), '执行了项目里的 ' + marker.read_text()
    C._wait_pid_exit(pid, 3)
