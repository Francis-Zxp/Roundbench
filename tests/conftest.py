"""默认只使用测试目录、假适配器及同一测试创建的回环服务。"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import Mock

import pytest
from _integration import allowed_command
from _sandbox import private_data, private_desktop, private_discovery, private_environment, private_network
from _temp_acl import inherit_temp_acl


# 中断后留下的 CouncilEnv 临时数据不可作为测试源码递归收集。
collect_ignore_glob = ['council-env-*']


def pytest_configure(config):
    inherit_temp_acl()
    # 设计预览在收集测试、导入模块时就会解析正式版路径。
    preview = tempfile.TemporaryDirectory(prefix='roundbench-preview-')
    config.add_cleanup(preview.cleanup)
    env = pytest.MonkeyPatch()
    private_environment(Path(preview.name), env.setenv, env.delenv, env.setattr)
    config.add_cleanup(env.undo)
    # 它还在导入时按 council.HOME 找文件：趁 HOME 还没被每条测试换成临时目录，先导入一次。
    # 不然只跑某一个测试文件时，谁先用到它谁就失败，整套一起跑又看不出来。
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import 设计预览  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_council(request, monkeypatch):
    import council as C

    tmp = tempfile.TemporaryDirectory(prefix='rb-')
    request.addfinalizer(tmp.cleanup)
    root = Path(tmp.name)
    name = request.function.__name__
    if name in ('test_multilingual_paths_survive_argv_and_uri', 'test_trial_batch_resolves_the_script_from_its_own_directory',
                'test_shortcut_apis_preserve_multilingual_paths'):
        root = root / '中文 한글'
        root.mkdir()
    profile = private_environment(root, monkeypatch.setenv, monkeypatch.delenv, monkeypatch.setattr)
    # 项目样本位于独立临时区，避免被 project_root 当成本安装的内部目录。
    app = root / 'app'
    app.mkdir()
    private_data(C, app, profile, monkeypatch.setattr)
    private_discovery(C, profile, monkeypatch.setattr)
    # A workspace-local TEMP must not discover this checkout or its enclosing repositories.
    checkout = Path(__file__).resolve().parents[1]
    if root.resolve().is_relative_to(checkout):
        hidden = {os.path.normcase(str(p / '.git')) for p in (checkout, *checkout.parents)}
        isdir, isfile = os.path.isdir, os.path.isfile
        monkeypatch.setattr(os.path, 'isdir', lambda p: False if isinstance(p, (str, os.PathLike)) and
                            os.path.normcase(os.path.abspath(p)) in hidden else isdir(p))
        monkeypatch.setattr(os.path, 'isfile', lambda p: False if isinstance(p, (str, os.PathLike)) and
                            os.path.normcase(os.path.abspath(p)) in hidden else isfile(p))
    widget = sys.modules.get('任务栏小窗')
    if widget:
        for item in ('DATA_FILE', 'CFG_FILE', 'REC_DIR', 'STATE_FILE'):
            monkeypatch.setattr(widget, item, str(app / Path(getattr(widget, item)).name))
        monkeypatch.setattr(widget, 'LIVE', str(app))

    case = None
    if os.environ.get('ROUNDBENCH_TEST_INTEGRATION') == '1' and (
            getattr(request.function, 'integration', False) or getattr(request.cls, 'integration', False)):
        case = ('InstallerSafetyTests.' if getattr(request.cls, '__name__', '') == 'InstallerSafetyTests' else '') + name
        monkeypatch.setenv('ROUNDBENCH_TEST_ROOT', str(root))
        monkeypatch.setenv('ROUNDBENCH_TEST_CASE', case)
        monkeypatch.setenv('PYTHONPATH', str(Path(__file__).parent / 'fixtures/python-worker'))

    denied = []
    def reject(entry):
        denied.append(entry)
        raise AssertionError(entry)

    private_desktop(monkeypatch.setattr, reject, allow_icon=case == 'test_native_small_and_large_icons_on_hidden_window')
    private_network(monkeypatch.setattr, reject, shared=root if case and 'preview' in case else None)
    popen = subprocess.Popen
    model = C._WindowsModelProcess

    def launch(args, *pos, **kw):
        if kw.get('shell') or kw.get('executable') or not allowed_command(case, args, kw.get('env') or os.environ, root):
            reject('Popen')
        kw['creationflags'] = C.NO_WINDOW
        return popen(args, *pos, **kw)

    def native(args, cwd, env, *rest):
        if not allowed_command(case, args, env, root, native=True):
            reject('_WindowsModelProcess')
        return model(args, cwd, env, *rest)

    monkeypatch.setattr(subprocess, 'Popen', Mock(side_effect=launch))
    monkeypatch.setattr(C, '_WindowsModelProcess', Mock(side_effect=native))
    monkeypatch.setattr(C, 'copy_to_clipboard', Mock(return_value=False))   # 测试绝不改用户的剪贴板
    monkeypatch.setattr(C, 'focus_antigravity', Mock(side_effect=lambda *a, **kw: reject('focus_antigravity')))

    # 仅可在本次调用实际选择的派发路径上替换下层入口。预览标志不是派发入口。
    dispatch = {'call_codex': ('run_proc',), 'call_claude': ('run_proc',),
                'call_antigravity': ('ag_cli', 'run_proc'), 'launch_codex': ('spawn_window',), 'launch_muse': ('spawn_window',),
                'launch_antigravity': ('ag_cli', 'run_proc')}

    def guard(entry, dependencies):
        adapter = getattr(C, entry)
        original = {dep: getattr(C, dep) for dep in dependencies}

        def checked(*args, **kwargs):
            path = dependencies
            if entry == 'handoff_to':
                target = C.norm_engine(args[0] if args else kwargs.get('target'))
                launcher = {'antigravity': 'launch_antigravity', 'muse': 'launch_muse'}.get(target, 'launch_codex')
                path = (launcher, *dispatch[launcher])
            if all(getattr(C, dep) is original[dep] for dep in path):
                reject(entry)
            return adapter(*args, **kwargs)
        monkeypatch.setattr(C, entry, Mock(side_effect=checked))

    for entry, dependencies in dispatch.items():
        guard(entry, dependencies)
    guard('handoff_to', ('launch_codex', 'launch_antigravity', 'launch_muse', 'spawn_window', 'ag_cli', 'run_proc'))
    yield denied
    # 即使产品代码捕获了异常，未登记的启动或联网尝试仍会使测试失败。
    if (root / 'rejected').is_file():
        denied += (root / 'rejected').read_text(encoding='utf-8').splitlines()
    assert not denied, f'Unexpected fixture calls: {denied}'
