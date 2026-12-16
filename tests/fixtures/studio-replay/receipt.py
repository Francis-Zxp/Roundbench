"""Obtain the fourth film frame's receipt by delivering a fictional probe result to an in-process MCP client."""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import council as C
import mcp_server as MCP


def receipt():
    probe = Path(__file__).parent / 'probe/codex-ask.jsonl'
    row = json.loads(probe.read_text(encoding='utf-8').splitlines()[-1])
    rid = row['flow'][-1]['id'].rsplit(':', 1)[0]
    with tempfile.TemporaryDirectory() as scratch:
        records = Path(scratch, '会商记录')
        folder = records / rid
        folder.mkdir(parents=True)
        job = dict(id=rid, kind='ask', origin={'app':'Claude Code'}, target={'engine':row['seats']['ask']})
        status = dict(state='done', finished=C.now(), flow=row['flow'])
        C.save_json(folder / 'job.json', job)
        C.save_json(folder / 'status.json', status)
        C.save_json(folder / 'live.json', dict(v=1,id=rid,seats=row['seats'],act={},flow=row['flow']))
        (folder / 'answer.md').write_text('Isolated replay fixture', encoding='utf-8')
        with (patch.multiple(C, REC_DIR=str(records), PANEL_ON=False, SEEN_MEMORY=[None], spawn_runner=lambda _: None),
              patch.object(MCP, 'show_panel'), patch.dict(MCP.CLIENT, name='claude-code'), patch.object(MCP,'send') as send):
            token = MCP.start_job(str(folder))
            MCP.handle_call(1, {'name':'council_result','arguments':{'id':rid,'receipt':token}})
            assert not send.call_args.args[0]['result']['isError']
            assert 'Isolated replay fixture' in send.call_args.args[0]['result']['content'][0]['text']
            event = json.loads((folder / 'live.json').read_text(encoding='utf-8'))['flow'][-1]
            assert (event['k'],event['from'],event['to']) == ('fetched','codex','claude')
            return {k:event[k] for k in ('id','t','k','from','to')}


if __name__ == '__main__':
    Path(sys.argv[1]).write_text(json.dumps(receipt(),ensure_ascii=False),encoding='utf-8')
