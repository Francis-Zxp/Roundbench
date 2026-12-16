"""仅显式集成用例设置 PYTHONPATH，子进程导入业务代码之前先隔离。"""
import os
from pathlib import Path
import sys


if os.environ.get('ROUNDBENCH_TEST_ROOT'):
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from _sandbox import child_guard, private_data
        root = Path(os.environ['ROUNDBENCH_TEST_ROOT'])
        # 预览身份取决于真实源码路径，不能把其 HOME 改为临时数据目录。
        source = Path.cwd()
        module = None
        if (source / 'council.py').is_file():
            sys.path.insert(0, str(source))
            import council
            if hasattr(council, '_WindowsModelProcess'):
                module = council
                if not source.resolve().is_relative_to(root) and 'preview' not in os.environ['ROUNDBENCH_TEST_CASE']:
                    private_data(module, root / 'app', Path(os.environ['USERPROFILE']), setattr)
        child_guard(root, module)
    except Exception as exc:
        # sitecustomize 普通异常会被解释器忽略。隔离失败必须在执行测试程序前退出。
        raise SystemExit(f'worker isolation: {exc}') from exc
