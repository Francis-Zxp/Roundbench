"""独立 Node 测试服务使用与 pytest 相同的临时目录和启动保护。"""
import os
from pathlib import Path
import sys


def isolate(council, root):
    sys.path.insert(0, str(Path(council.__file__).parent / 'tests'))
    from _sandbox import child_guard, private_data, private_environment

    profile = private_environment(root, os.environ.__setitem__, os.environ.pop, setattr)
    os.environ['COUNCIL_LIVE_HOME'] = str(root)
    private_data(council, root, profile, setattr)
    child_guard(root, council)
