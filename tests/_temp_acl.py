"""Windows 受限令牌有时无法进入 tempfile 创建的仅属主可读目录。"""
import os
import tempfile
from types import SimpleNamespace


def inherit_temp_acl():
    if os.name == 'nt' and os.environ.get('ROUNDBENCH_TEST_INHERIT_ACL') == '1':
        # 只让测试临时目录沿用父目录 ACL，不改系统 os.mkdir 或已有目录的权限。
        tempfile._os = SimpleNamespace(**vars(os))
        tempfile._os.mkdir = lambda path, mode: os.mkdir(path)
