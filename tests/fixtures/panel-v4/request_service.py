"""Run the isolated HTTP test fixture and publish its actual listening port."""
import json
from pathlib import Path
import shutil
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from test_panel_ask import PanelApiTests, council
from isolate_panel import isolate


def run():
    control = Path(sys.argv[1])
    case = PanelApiTests()
    try:
        # Inherit the control directory's ACL in restricted Windows sessions.
        root = control / 'data'
        root.mkdir()
        isolate(council, root)
        temp = SimpleNamespace(name=str(root), cleanup=lambda: shutil.rmtree(root))
        with patch('test_seen.tempfile.TemporaryDirectory', return_value=temp):
            case.setUp()
        topics = {}
        for name in ('received', 'missing-transfer'):
            council.ensure_topic(name)
            topics[name] = council.thread_paths(name)[0]
        write_flow = council.topic_flow

        def record_flow(topic, *args, **kwargs):
            if topic == 'missing-transfer' and not (control / 'repair').exists():
                raise council.CouncilError('fixture transfer failed')
            return write_flow(topic, *args, **kwargs)

        def fail_to_start(record):
            raise council.CouncilError('fixture runner did not start')

        with patch.object(council, 'topic_flow', record_flow), patch.object(council, 'spawn_runner', fail_to_start):
            ready = control / 'ready.tmp'
            ready.write_text(json.dumps({'port': case.port, 'topics': topics, 'receipts': str(case.work / 'panel-requests')}), encoding='utf-8')
            ready.replace(control / 'ready.json')
            deadline = time.monotonic() + 25
            while not (control / 'stop').exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError('Node test did not finish')
                time.sleep(0.05)
    finally:
        try:
            rejected = control / 'data' / 'rejected'
            if rejected.is_file():
                raise AssertionError('Unexpected fixture calls: ' + rejected.read_text(encoding='utf-8'))
        finally:
            case.doCleanups()


if __name__ == '__main__':
    run()
