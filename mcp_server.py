# -*- coding: utf-8 -*-
"""
Roundbench · MCP 服务（stdio）
让 Claude Code、Claude 桌面端（聊天）、Codex 桌面端 / 命令行都能直接调用 Roundbench（Codex、Claude、Antigravity 三方）。只用 Python 标准库。
每个工具最多等待约 50 秒就返回；更久的任务在后台独立进程里继续，用 council_result 取结果。
"""
import copy
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import council as C  # noqa: E402

HOME = C.HOME
ENTRY_STAMP = C.file_stamp(__file__)
PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
CLIENT = {'name': ''}
_OUT = threading.Lock()
MAX_WAIT = 50
_CALLS = {}
_CALLS_LOCK = threading.Lock()
_CALL = threading.local()

SHARED_TOPIC = (
    '同一话题里各家都能看到之前的问答。想取得独立意见，请省略话题名，或使用不同的话题名。'
    ' / Members see earlier questions and answers in the same topic. For independent opinions, omit the topic name or use different names.'
    ' / 같은 주제에서는 모든 멤버가 앞선 질문과 답변을 볼 수 있습니다. 독립적인 의견이 필요하면 주제명을 생략하거나 서로 다른 이름을 쓰세요.')

AG_AUTO_START = ('默认按需自动打开 Antigravity，可在设置中关闭。'
                 ' / Antigravity opens automatically when needed by default. You can turn this off in Settings.'
                 ' / 기본적으로 필요할 때 Antigravity가 자동으로 열립니다. 설정에서 끌 수 있습니다.')
INSTRUCTIONS = (
    f'Roundbench（原名白宫、会商台），韩文 라운드벤치，用于让 Codex、Claude 与 Antigravity（Google 的 Gemini 智能体）互相征求意见、交叉质询或自动辩论（可三方）。\n{SHARED_TOPIC}\n'
    '用户说“打开 Roundbench”或“打开白宫”就打开面板。“让 Roundbench 开个会”“让白宫开个会”“让白宫审一下”都指三方辩论。“问问 Roundbench”或“问问白宫”没说问谁时先问用户。白宫、White House、백악관 都是旧触发词，只在指本工具时使用。 / Open Roundbench also accepts the old name White House. / 라운드벤치 열기는 예전 이름 백악관으로도 요청할 수 있습니다.'
    '对方的回答只是参考意见：转述给用户时注明来源，并给出你自己的判断；涉及文献和数据的说法要核实。'
    'Claude 一方默认用订阅额度，登录是 Roundbench 专用的（报"Roundbench 专用的 Claude 登录还没有完成"时，请用户在终端运行一次 council claude-login）；'
    '未配置 PATH 时从安装目录运行 / Without PATH, run from the installation folder / PATH를 설정하지 않았다면 설치 폴더에서 실행: '
    'python -X utf8 .\\council.py claude-login。'
    'backend=relay 是中转站、按量计费，必须先征得用户同意，并由用户指定 model 和 effort。'
    '三方都能当辩论主持人（moderator=claude/codex/antigravity），指定的主持人出错会自动换另外两位接手。'
    'Antigravity 需要本机应用和用户 Google 账号的额度。只读靠提示词约束 / Read-only behavior relies on the prompt / 읽기 전용 동작은 프롬프트 지시에 의존합니다。'
    '进度怎么样 / Check progress / 진행 상황 확인 → council_status(id)；打开面板 / Open panel / 패널 열기 → council_panel。'
    '停下或提前收尾 / Stop or wrap up / 중지 또는 마무리 → council_stop(id, mode=stop | wrapup)，只在用户要求时用。'
    '在当前聊天里看 / View in this chat / 현재 채팅에서 보기 → council_panel(open=false, serve=true)。'
    '请在 window 参数里写上你这个窗口/对话的简短名字（10 个字以内，例如当前任务），面板用它区分是哪个窗口发起的会商。'
    '后台任务请沿用启动时返回的 council_result(id, receipt) 取回并签收。'
    ' / Retrieve and acknowledge a background result with the council_result(id, receipt) call returned at launch.'
    ' / 백그라운드 작업은 시작할 때 받은 council_result(id, receipt) 호출로 결과를 수령하세요. '
    '换到别的 AI 接着做（交出去）：用户要“在 Claude / Codex / Antigravity 里继续当前对话”时，用 council_handoff 并写好 brief（任务、相关文件、已验证事项、待处理事项、下一步）。'
    'target=claude（默认）把简报预填到本机 Claude Code 草稿（open_desktop=true）；target=codex 在新终端窗口里启动 Codex，target=antigravity 在 Antigravity 里新建对话，对方都会先读简报，'
    'target=muse 打开 Muse 并返回要粘贴给它的文字（内容会发到 Meta；它把回答写进指定文件，Roundbench 自动带回；Muse 不能被提问或辩论）。 / target=muse opens Muse and returns the text to paste; its reply file is brought back automatically. / target=muse는 Muse를 열고 붙여 넣을 글을 반환하며, 답변 파일은 자동으로 가져옵니다。'
    '正式交接会绑定回程话题，省略 topic 则新建。 / A handoff uses a return topic and creates one if omitted. / 인계할 때 가져올 주제를 연결하며, topic을 생략하면 새로 만듭니다。'
    '交接已有话题时，请传原话题名。有工具的接手方先读时间线，其他接手方从简报文件读取前情。'
    ' / Pass the existing topic name to carry its timeline or an excerpt into the handoff.'
    ' / 기존 주제명을 전달하면 타임라인이나 이전 대화 발췌문을 인계할 수 있습니다.\n'
    '要复制 Claude 简报，用 mode="copy" 获取带回程话题的全文。 / To copy a Claude brief with its return topic, use mode="copy". / Claude 인계문을 복사하려면 mode="copy"로 돌아올 주제가 포함된 전문을 받으세요.'
    f'后三者需要用户本机装了对方。{AG_AUTO_START}\n'
    '在别处接着做完之后（带回）：用 council_handoff（mode=return，topic 填话题名，brief 写新结论、还没决定的问题，files 写改过的文件）把进展写回 Roundbench；'
    'Roundbench 会记下是谁带回的，面板话题里显示来源头像，下次在这个话题里提问时对方会先看到。没有 Roundbench 工具的 AI，用户会在面板话题里点“带回”粘贴它的总结。'
    '接回来：用户说“接回来 / 看看话题里别的 AI 做了什么”时，用 council_topic（topic=话题名）读话题时间线，里面的提问、回答、带回都标了来源（谁、什么时候），读完再接着做。'
)

STR_LIST = {'type': 'array', 'items': {'type': 'string'}}
PROJECT_DIR = {'type': 'string', 'description': '项目绝对目录。Antigravity 只读靠提示词约束。 / Absolute project directory. Antigravity relies on the prompt for read-only behavior. / 프로젝트 절대 경로. Antigravity의 읽기 전용 동작은 프롬프트 지시에 의존합니다.'}
WINDOW = {'type': 'string', 'description': '你这个窗口/对话的简短名字（10 个字以内，例如当前任务"JEP 修改稿"）。'
                                           '面板按它给不同窗口的会商标上不同颜色；Claude 桌面端会自动用侧栏里的会话标题，可以不填。'}
JOB_ID = {'type': 'string', 'description': '完整记录编号。latest 查看全局最近一条。 / Full record ID. Use latest to view the newest record. / 전체 기록 ID. latest는 가장 최근 기록을 조회합니다.'}
TOOLS = [
    {
        'name': 'council_handoff',
        'description': ('换到别的 AI 接着做，再带回来。mode=brief（默认）交出去：target=claude 准备交接简报，open_desktop=true 时打开 Claude Code 新会话草稿（用户自行发送）；'
                        'target=codex 在新终端窗口里启动 Codex，target=antigravity 在 Antigravity 里新建对话并发出简报，对方先读简报；target=muse 打开 Muse 并返回要粘贴的文字；简报存成文件并绑定话题。'
                        'mode=return 带回：把你在别处做出的进展写回 Roundbench 里已有的话题（topic），记下是谁做的；下次在该话题里提问时对方会先看到它；不打开任何窗口。'
                        'mode="copy" 仅供 Claude：绑定话题并返回可复制的全文，无需打开客户端。 / For Claude, mode="copy" binds a return topic and returns the full text for copying without opening a client. / Claude의 mode="copy"는 클라이언트를 열지 않고 돌아올 주제가 연결된 인계문 전문을 반환합니다.'),
        'inputSchema': {'type': 'object', 'properties': {
            'brief': {'type': 'string', 'description': '根据当前对话整理的简报，包含任务、相关文件、已验证事项、待处理事项及下一步。mode=return 时是要带回话题的进展：新结论、还没决定的问题。'},
            'mode': {'type': 'string', 'enum': ['brief', 'copy', 'return'], 'default': 'brief',
                     'description': 'brief 预览或交接，copy 取 Claude 简报全文，return 带回进展。 / brief previews or hands off, copy returns the full Claude brief, return brings back progress. / brief는 미리보기 또는 인계, copy는 Claude 인계문 전문 받기, return은 진행 내용 가져오기입니다.'},
            'target': {'type': 'string', 'enum': ['claude', 'codex', 'antigravity', 'muse'], 'default': 'claude',
                       'description': 'mode=brief 时交给谁：claude（默认，预填草稿）、codex（新终端里启动 Codex）、antigravity（Antigravity 里新建对话）、muse（打开 Muse，返回要粘贴的文字）。'},
            'topic': {'type': 'string', 'description': '带回时必填已有话题名。交接时传原名可带上前情，省略则新建。 / Required for returns. Pass the original topic to include its history, or omit it to start a new topic. / 가져올 때는 필수입니다. 인계할 때 기존 주제명을 주면 이전 대화를 전달하고, 생략하면 새 주제를 만듭니다.'},
            'files': dict(STR_LIST, description='mode=return 时：改过的文件（路径列表），带回卡片里会列出。'),
            'by': {'type': 'string', 'description': 'mode=return 时：谁做的（例如 Codex、Antigravity、Muse）。一般不填，Roundbench 按调用方自动识别。'},
            'project_dir': {'type': 'string', 'description': '当前任务所属项目的绝对目录；没有项目时省略。target=codex 时是 Codex 的工作目录。'},
            'open_desktop': {'type': 'boolean', 'default': False, 'description': '仅 target=claude：用户要求打开 Claude 继续时设为 true。默认仅预览。'}
        }, 'required': ['brief']},
    },
    {
        'name': 'council_topic',
        'description': ('只读：返回一个话题的时间线——提问、回答、带回，每条都标明来源（谁、什么时候），还有交出去过几次。'
                        '用户说“接回来”、想知道话题里别的 AI（Codex、Antigravity）做了什么时用它，读完再接着做。'),
        'inputSchema': {'type': 'object', 'properties': {
            'topic': {'type': 'string', 'description': '话题名（council_list 能看到）'},
            'full': {'type': 'boolean', 'default': False, 'description': '默认长回答会截短；true 返回每条的全文'},
        }, 'required': ['topic']},
    },
    {
        'name': 'council_ask',
        'description': ('向另一个 AI 模型（codex、claude 或 antigravity）提问、请它给第二意见或审阅材料。'
                        f'{AG_AUTO_START} '
                        '先自己独立形成判断，再盲问对方（不要附上你的结论，避免锚定）。'
                        + SHARED_TOPIC + '\n' +
                        '最多等待 wait_seconds 秒；没答完会返回编号，稍后用 council_result 取。'),
        'inputSchema': {'type': 'object', 'properties': {
            'target': {'type': 'string', 'enum': ['codex', 'claude', 'antigravity'],
                       'description': 'codex / claude / antigravity (Gemini)。Antigravity 只读靠提示词约束 / Read-only behavior relies on the prompt / 읽기 전용 동작은 프롬프트 지시에 의존합니다。'},
            'prompt': {'type': 'string', 'description': '问题或请求，写清背景与要求'},
            'ref': dict(JOB_ID, description='摘录的来源记录 / Source record of the quote / 발췌의 원본 기록'),
            'quote': {'type': 'object', 'description': '当前 Git 差异摘录，须填 ref / Current Git diff excerpt, requires ref / 현재 Git 변경 발췌, ref 필수',
                      'properties': {'path': {'type': 'string'}, 'side': {'type': 'string', 'enum': ['old', 'new']},
                                     'start': {'type': 'integer', 'minimum': 1}, 'end': {'type': 'integer', 'minimum': 1},
                                     'text': {'type': 'string'}, 'staged': {'type': 'boolean'}},
                      'required': ['path', 'side', 'start', 'end', 'text', 'staged']},
            'files': dict(STR_LIST, description='一并发给对方的文本文件绝对路径（md/txt/csv/py/tex/docx 等）'),
            'dirs': dict(STR_LIST, description='允许查阅的目录 / Directories available for reference / 참조를 허용한 디렉터리'),
            'project_dir': PROJECT_DIR,
            'thread': {'type': 'string', 'description': '共享问答的话题名。省略即为一次性提问。 / Shared topic name. Omit for a one-off question. / 주제명을 생략하면 일회성 질문을 보냅니다.'},
            'strong': {'type': 'boolean', 'description': '使用加强预设 / Use the strong preset / 강화 설정 사용'},
            'model': {'type': 'string', 'description': '模型或 auto / Model ID or auto / 모델 ID 또는 auto'},
            'effort': {'type': 'string', 'description': '思考强度或 auto / Reasoning effort or auto / 추론 강도 또는 auto'},
            'backend': {'type': 'string', 'enum': ['sub', 'relay'],
                        'description': '仅 Claude：sub=订阅额度（默认）；relay=中转站，按量计费，必须先征得用户同意并由用户指定 model 和 effort'},
            'web': {'type': 'boolean', 'description': '允许 Claude 上网检索（核查文献新颖性时有用）'},
            'out_dir': {'type': 'string', 'description': '把回答另存一份到这个目录（例如当前项目的文件夹）'},
            'wait_seconds': {'type': 'integer', 'description': f'最多等待秒数（默认 45，上限 {MAX_WAIT}）'},
            'window': WINDOW,
        }, 'required': ['target', 'prompt']},
    },
    {
        'name': 'council_debate',
        'description': ('让两个（或三个）模型围绕同一问题：独立作答 → 交叉质询（默认 2 轮，各方一致会提前结束）→ 匿名的中立主持人总结共识、分歧、'
                        '待核实文献，并自动用 OpenAlex 核验讨论中提到的文献。适合找研究选题、比较方案、审阅稿件。'
                        '参与者可以是 codex、claude、antigravity；填了 c 就是三方辩论（例如 a=codex、b=claude、c=antigravity）。'
                        '后台运行，通常 5–20 分钟。立即返回编号。 / Runs in the background, usually for 5–20 minutes. Returns an ID immediately. / 백그라운드에서 보통 5–20분 동안 실행되며 작업 번호를 바로 반환합니다.'),
        'inputSchema': {'type': 'object', 'properties': {
            'question': {'type': 'string', 'description': '要讨论的问题，写清背景、约束和期望的产出'},
            'template': {'type': 'string', 'enum': ['通用', '选题', '审阅', '决策'], 'description': '讨论模板（默认 通用）'},
            'rounds': {'type': 'integer', 'minimum': 0, 'maximum': 4, 'description': '交叉质询轮数 0–4（默认 2）'},
            'files': dict(STR_LIST, description='讨论材料（文本文件绝对路径）'),
            'dirs': dict(STR_LIST, description='允许查阅的目录 / Directories available for reference / 참조를 허용한 디렉터리'),
            'project_dir': PROJECT_DIR,
            'a': {'type': 'string', 'description': '甲方 / First seat / 첫 번째 참가자 · engine[:model[:effort]]'},
            'b': {'type': 'string', 'description': '乙方 / Second seat / 두 번째 참가자 · engine[:model[:effort]]'},
            'c': {'type': 'string', 'description': '丙方（可选）/ Optional third seat / 세 번째 참가자(선택) · engine[:model[:effort]]'},
            'moderator': {'type': 'string', 'description': '主持人 / Moderator / 진행자 · engine[:model[:effort]] / none'},
            'stances': {'type': 'object', 'description': ('立场，可以只给一部分，例如 {"a": "pro", "b": "con", "c": "neutral"}：pro 正方尽力论证，con 反方尽力反驳，neutral 不站边。'
                                                          '都要诚实，证据不支持时会承认。不填就各说各的看法。'
                                                          ' / Optional stances per seat: pro, con, or neutral. / 자리별 입장(선택): pro 찬성, con 반대, neutral 중립'),
                        'properties': {k: {'type': 'string', 'enum': ['pro', 'con', 'neutral']} for k in ('a', 'b', 'c')}},
            'strong': {'type': 'boolean', 'description': '使用加强预设 / Use the strong preset / 강화 설정 사용'},
            'claude_backend': {'type': 'string', 'enum': ['sub', 'relay'], 'description': 'Claude 一方用订阅（默认）还是中转站（须用户同意）'},
            'web': {'type': 'boolean', 'description': '允许 Claude 一方上网检索'},
            'out_dir': {'type': 'string', 'description': '把结论与记录另存一份到这个目录'},
            'show_window': {'type': 'boolean', 'description': '另外弹出命令行实时窗口（默认不弹）。 / Open an additional live terminal window (default off). / 실시간 터미널 창을 추가로 엽니다(기본값 꺼짐).'},
            'window': WINDOW,
        }, 'required': ['question']},
    },
    {
        'name': 'council_status',
        'description': '进度怎么样 / Check progress / 진행 상황 확인 → council_status(id)',
        'inputSchema': {'type': 'object', 'properties': {'id': JOB_ID}},
    },
    {
        'name': 'council_result',
        'description': '取会商结果：单问返回对方的回答，辩论返回主持人结论和文献核验表。没完成时返回进度。',
        'inputSchema': {'type': 'object', 'properties': {
            'id': JOB_ID,
            'receipt': {'type': 'string', 'description': '使用启动回执中的签收码签收结果。 / Use the receipt returned at launch to acknowledge delivery. / 실행할 때 받은 수령 코드로 결과를 수령합니다.'},
            'wait_seconds': {'type': 'integer', 'description': f'没完成时最多再等多少秒（默认 0，上限 {MAX_WAIT}）'},
        }},
    },
    {
        'name': 'council_stop',
        'description': ('停下一场会商，或让辩论提前收尾。只在用户要求时用。mode=stop（默认）立刻停下，已经交的发言保留，辩论以后还能接着跑；'
                        'mode=wrapup 让辩论在这一轮结束后就总结，不再开新一轮。'
                        ' / Stop a session or wrap up a debate, only when the user asks. mode=stop ends it now and keeps finished statements; mode=wrapup summarizes after the current round.'
                        ' / 사용자가 요청할 때만 회의를 중지하거나 토론을 마무리합니다. mode=stop은 즉시 중지하고 작성된 발언을 유지하며, mode=wrapup은 이번 라운드가 끝나면 요약합니다.'),
        'inputSchema': {'type': 'object', 'properties': {
            'id': {'type': 'string', 'description': '完整记录编号 / Full record ID / 전체 기록 ID'},
            'mode': {'type': 'string', 'enum': ['stop', 'wrapup'], 'default': 'stop',
                     'description': 'stop 停下，wrapup 到此收尾 / stop ends it now, wrapup finishes after this round / stop은 중지, wrapup은 마무리입니다'},
        }, 'required': ['id']},
    },
    {
        'name': 'council_list',
        'description': '列出最近的会商记录和话题。',
        'inputSchema': {'type': 'object', 'properties': {'limit': {'type': 'integer', 'description': '条数（默认 10）'}}},
    },
    {
        'name': 'council_panel',
        'description': ('在用户的默认浏览器里打开 Roundbench 面板：实时显示所有窗口发起的会商（谁问谁、进度、讨论过程、结论）、话题和 Codex / Claude / Antigravity 的额度。'
                        '打开面板 / Open panel / 패널 열기 → council_panel。'
                        '在当前聊天里看 / View in this chat / 현재 채팅에서 보기 → council_panel(open=false, serve=true)。'),
        'inputSchema': {'type': 'object', 'properties': {
            'open': {'type': 'boolean', 'description': '是否打开浏览器（默认 true；false 只返回面板路径或网址）'},
            'serve': {'type': 'boolean', 'default': True, 'description': '默认打开本机 HTTP 实时面板 / Open the local HTTP live panel by default / 기본으로 로컬 HTTP 실시간 패널 열기'},
            'app': {'type': 'boolean', 'description': '用独立的应用窗口打开（Edge 应用模式，没有地址栏；可以在里面删除记录、改默认模型）'}}},
    },
]


def send(obj):
    data = (json.dumps(obj, ensure_ascii=False) + '\n').encode('utf-8')
    with _OUT:
        stream = sys.stdout.buffer
        remaining = memoryview(data)
        while remaining:
            count = stream.write(remaining)
            if not count:
                raise BrokenPipeError()
            remaining = remaining[count:]
        stream.flush()


def log(*a):
    print('[ai-council]', *a, file=sys.stderr, flush=True)


def source_name():
    n = (CLIENT['name'] or '').lower()
    if 'codex' in n:
        return 'Codex'
    if n == 'claude-ai':
        return 'Claude 桌面端（聊天）'
    if 'claude' in n:
        return 'Claude Code'
    return CLIENT['name'] or 'MCP'


def origin(a):
    """发起会商的窗口：Claude 桌面端用侧栏里的会话标题；其他客户端用调用方报的 window，或所在文件夹名。"""
    return dict(C.make_origin(source_name(), a.get('window'), os.environ.get('CLAUDE_CODE_HOST_SESSION_ID'), os.getcwd()),
                cwd_source='mcp_host')


def show_panel(d):
    """在后台把面板显示出来（不耽误工具返回）。"""
    def job():
        try:
            C.ensure_panel(os.path.basename(d))
        except Exception:
            log(traceback.format_exc())
    threading.Thread(target=job, daemon=True).start()


def start_job(d):
    receipt = secrets.token_urlsafe(24)
    try:
        C.save_json(C.record_file(d, 'mcp-receipt.json'), {'sha256': hashlib.sha256(receipt.encode()).hexdigest()})
    except (C.CouncilError, OSError) as exc:
        message = C.ui_text('签收码保存失败', 'Could not save the result receipt', '수령 코드 저장 실패') + f' · {os.path.basename(d)} · {exc}'
        try:
            C.set_status(d, state='error', progress=message, error=message, finished=C.now())
        except (C.CouncilError, OSError) as status_error:
            raise C.CouncilError(f'{message} · {status_error}') from exc
        raise C.CouncilError(message) from exc
    C.spawn_runner(d)
    show_panel(d)
    return receipt


def session_record(idarg, tool):
    if idarg not in (None, ''):
        return C.resolve(idarg, record_only=True)
    names = C._record_names(contained=True)
    rows = [C.ui_text('选择会商，请指定完整编号。', 'Choose a session by its full ID.', '회의의 전체 ID를 지정하세요.')]
    for rid in names[:10]:
        d = C.record_file(C.REC_DIR, rid)
        job = C.rjson(C.record_file(d, 'job.json'))
        if not isinstance(job, dict):
            continue
        title = C.short_label(job.get('prompt') or job.get('question'), 80)
        origin = job.get('origin') if isinstance(job.get('origin'), dict) else {}
        window = origin.get('title') or origin.get('app') or job.get('source') or '—'
        rows.append(f'{tool}(id={json.dumps(rid, ensure_ascii=False)}) · {title} · {window}')
    raise C.CouncilError('\n'.join(rows))


def clamp(v, default):
    try:
        return max(0, min(MAX_WAIT, int(v)))
    except (TypeError, ValueError):
        return default


def mark_delivered(d, st):
    """结束的结果已经交给发起提问的 AI：标成已读（by=ai），面板和小窗上不再算未读。出错不影响会商。"""
    try:
        if st.get('state') in ('done', 'error', 'stopped') or st.get('stale_reason') == 'exited':
            if st.get('state') == 'done':
                C.record_fetched(d, 'ai', source_name(), version=C.result_version(st))
            rid = os.path.basename(d)
            C.mark_seen([rid], 'ai', {rid: C.result_version(st)})
            C.write_panel()
    except Exception:
        log(traceback.format_exc())


def result_call(d, receipt=None):
    rid = json.dumps(os.path.basename(d), ensure_ascii=False)
    claim = f', receipt={json.dumps(receipt)}' if receipt is not None else ''
    return f'council_result(id={rid}{claim})'


def wait_done(d, seconds, receipts=None, receipt=None):
    end = time.monotonic() + seconds
    while True:
        st = C.read_job_status(d)
        for _ in range(3):   # 另一个进程正在替换状态文件的一瞬间读不出来：再读两三次，不要马上报「状态待核实」
            if st.get('stale_reason') != 'unreadable':
                break
            threading.Event().wait(0.03)   # 只停一瞬（最多约 0.1 秒），不是「继续等任务」
            st = C.read_job_status(d)
        failed = st.get('state') in ('error', 'interrupted') or st.get('stale_reason') == 'exited'
        remaining = end - time.monotonic()
        if failed or st.get('stale_reason') or st.get('state') in ('done', 'stopped') or remaining <= 0:
            if receipt is not None:
                saved = C.rjson_strict(C.record_file(d, 'mcp-receipt.json'), 'mcp-receipt.json ')
                if not (isinstance(receipt, str) and receipt.isascii() and
                        hashlib.sha256(receipt.encode()).hexdigest() == saved.get('sha256')):
                    raise C.CouncilError(C.ui_text('签收码与这条记录不符', 'Receipt does not match this record',
                                                   '수령 코드가 이 기록과 일치하지 않습니다'))
            text = C.result_text(d, st)
            if receipt is not None or not failed and st.get('state') not in ('done', 'stopped'):
                text += '\n' + result_call(d, receipt)
            if receipts is not None and receipt is not None and C.result_version(st):
                receipts.append((d, st))
            return text, failed
        cancelled = getattr(_CALL, 'cancelled', None)
        if cancelled is None:
            time.sleep(min(1.5, remaining))
        elif cancelled.wait(min(1.5, remaining)):
            raise C.CouncilError('cancelled')


def open_claude_link(url):
    if C.IS_WIN:
        os.startfile(url)
    else:
        opener = 'open' if sys.platform == 'darwin' else 'xdg-open'
        subprocess.run([opener, url], check=True, timeout=12, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def handoff(a):
    C.guard()
    brief = a.get('brief')
    if not isinstance(brief, str) or not brief.strip():
        raise C.CouncilError('请提供当前聊天的交接简报。')
    mode = a.get('mode', 'brief')
    if mode not in ('brief', 'copy', 'return'):
        raise C.CouncilError(C.ui_text('mode 必须是 brief、copy 或 return。', 'Use brief, copy, or return for mode.',
                                       'mode에는 brief, copy, return 중 하나를 사용하세요.'))
    if mode == 'return':
        topic = a.get('topic')
        if not isinstance(topic, str) or not topic.strip():
            raise C.CouncilError('带回进展要用 topic 写明是哪个话题。')
        by = a.get('by')
        src = by.strip() if isinstance(by, str) and by.strip() else source_name()
        name = C.add_topic_note(topic, brief, src, a.get('files'), client=source_name())
        return f'已把进展带回话题「{name}」。下次在这个话题里提问时，对方会先看到它。', False
    target = a.get('target') or 'claude'
    if not isinstance(target, str) or C.norm_engine(target) not in C.HANDOFF_TARGETS:
        raise C.CouncilError('target 只能是 claude、codex、antigravity 或 muse。')
    if mode == 'copy':
        if C.norm_engine(target) != 'claude':
            raise C.CouncilError(C.ui_text('mode="copy" 仅适用于 Claude。', 'mode="copy" is available only for Claude.',
                                           'mode="copy"는 Claude에만 사용할 수 있습니다.'))
        _, draft = C.claude_handoff_draft(brief, a.get('topic'), source=source_name(), create=True)
        return draft, False
    if C.norm_engine(target) != 'claude':
        r = C.handoff_to(target, brief, a.get('project_dir'), a.get('topic'), source=source_name(),
                         cancelled=getattr(_CALL, 'cancelled', None))
        return C.handoff_result_text(r), False
    open_desktop = a.get('open_desktop', False)
    if type(open_desktop) is not bool:
        raise C.CouncilError('open_desktop 只能是 true 或 false。')
    folder = a.get('project_dir')
    invalid_folder = open_desktop and folder is not None and not (
        isinstance(folder, str) and os.path.isabs(folder) and os.path.isdir(folder))
    topic, brief = C.claude_handoff_draft(brief, a.get('topic'), source=source_name(), create=open_desktop and not invalid_folder)
    preview = '\n\n' + C.ui_text('交接简报', 'Handoff brief', '인계문') + '\n\n' + brief
    if topic and brief.split('\n', 1)[0] == C.handoff_read_line(topic):
        preview = '\n' + C.handoff_context_text('read') + preview
    if not open_desktop:
        return C.ui_text('预览。要复制带回程话题的全文，请用 mode="copy"。',
                         'Preview. To copy the full brief with its return topic, use mode="copy".',
                         '미리보기입니다. 돌아올 주제를 포함한 전문을 복사하려면 mode="copy"를 사용하세요.') + preview, False
    if invalid_folder:
        return C.ui_text('项目目录无效。请核对绝对路径。',
                         'Invalid project folder. Check the absolute path.',
                         '프로젝트 폴더가 올바르지 않습니다. 절대 경로를 확인하세요.') + preview, True
    params = {'folder': os.path.normpath(folder)} if folder else {}
    base = 'claude://code/new'
    query = urllib.parse.urlencode(dict(params, q=brief), quote_via=urllib.parse.quote)
    # 桌面端的 q 约限 14,000 字符；Windows 程序启动参数另有 32K 上限，中文 URL 编码会变长。
    prefill = len(brief.encode('utf-16-le')) // 2 <= 13000 and len(base) + 1 + len(query) < 30000
    if not prefill:
        query = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    if len(base) + 1 + len(query) >= 30000:
        return C.ui_text('项目目录链接过长，请手动打开 Claude 并复制简报。', 'The folder link is too long. Open Claude and copy the brief.',
                         '폴더 링크가 너무 깁니다. Claude를 열고 인계문을 복사하세요.') + preview, True
    try:
        open_claude_link(base + ('?' + query if query else ''))
    except (OSError, subprocess.SubprocessError):
        return C.ui_text('系统未确认调用成功。可手动打开 Claude Code，复制下方简报。', 'Open Claude Code manually and copy the brief below.',
                         'Claude Code를 직접 열고 아래 인계문을 복사해 주세요.') + preview, True
    status = (C.ui_text('已请求 Claude Code 预填草稿，请在 Claude 中核对后发送。', 'Requested a Claude Code draft. Review it in Claude before sending.',
                        'Claude Code에 초안을 요청했습니다. Claude에서 확인한 뒤 보내세요.') if prefill else
              C.ui_text('已请求打开 Claude Code。简报较长，请复制下方全文到输入框。', 'Requested Claude Code. Copy the full brief below into the input box.',
                        'Claude Code 열기를 요청했습니다. 아래 인계문 전문을 입력란에 복사하세요.'))
    if folder:
        status += C.ui_text('Claude 会请你确认项目目录。', ' Confirm the project folder in Claude.', ' Claude에서 프로젝트 폴더를 확인하세요.')
    return status + preview, False


def list_limit(value):
    """council_list 的 limit：缺省 10；给了就必须是 ≥ 1 的整数（字符串形式的整数也收）。"""
    if value is None:
        return 10
    if type(value) is str and value.strip().lstrip('+').isdigit():
        value = int(value.strip())
    if type(value) is not int or value < 1:
        raise C.CouncilError('limit · ' + C.ui_text('必须是 ≥ 1 的整数', 'Must be an integer ≥ 1', '1 이상의 정수여야 합니다'))
    return value


def _validated_args(name, args):
    if not isinstance(args, dict):
        raise C.CouncilError(C.ui_text('工具参数必须是对象', 'Tool arguments must be an object', '도구 인자는 객체여야 합니다'))
    schema = next((tool['inputSchema'] for tool in TOOLS if tool['name'] == name), {})
    required = schema.get('required', ())
    a = {k: v for k, v in args.items() if v is not None or k in required}
    for key in required:
        if key not in a:
            raise C.CouncilError(key + ' · ' + C.ui_text('必须填写', 'Required', '필수입니다'))
    for key, prop in schema.get('properties', {}).items():
        if key not in a:
            continue
        value, kind = a[key], prop['type']
        if kind == 'boolean' and type(value) is not bool:
            raise C.CouncilError(key + ' · ' + C.ui_text('只能是 true 或 false', 'Expected true or false', 'true 또는 false가 필요합니다'))
        if kind == 'array':
            if isinstance(value, str):
                a[key] = value = [value]
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                raise C.CouncilError(key + ' · ' + C.ui_text('必须是字符串数组', 'Expected an array of strings', '문자열 배열이 필요합니다'))
        if kind == 'object' and not isinstance(value, dict):
            raise C.CouncilError(key + ' · ' + C.ui_text('必须是对象', 'Expected an object', '객체여야 합니다'))
        if kind == 'string' and not isinstance(value, str):
            raise C.CouncilError(key + ' · ' + C.ui_text('必须是字符串', 'Expected a string', '문자열이 필요합니다'))
        if kind == 'integer' and key != 'limit':  # list_limit 还接受旧客户端发来的数字字符串。
            if key == 'wait_seconds' and isinstance(value, (str, float)):
                continue  # 旧客户端的数字字符串和小数仍由 clamp 处理。
            if key == 'rounds' and (type(value) is not int or not prop['minimum'] <= value <= prop['maximum']):
                raise C.CouncilError('rounds · ' + C.ui_text('必须是 0–4 的整数', 'Expected an integer from 0 to 4', '0~4 사이의 정수여야 합니다'))
            if type(value) is not int:
                raise C.CouncilError(key + ' · ' + C.ui_text('必须是整数', 'Expected an integer', '정수가 필요합니다'))
        if key == 'target' and isinstance(value, str) and value not in prop.get('enum', [value]) \
                and C.norm_engine(value) in prop['enum']:      # 旧代码收「gemini」「Claude」这类别名：照旧换成正式名字
            a[key] = value = C.norm_engine(value)
        if key == 'template':
            a[key] = value = C.ALIASES.get(value, value)
        if 'enum' in prop and value not in prop['enum']:
            raise C.CouncilError(key + ' · ' + C.ui_text('可选值', 'Allowed values', '허용 값') + ' · ' + ' / '.join(prop['enum']))
    return a


def tool_call(name, a, receipts=None):
    a = _validated_args(name, a)
    try:
        C.collect_muse_opportunistic()   # 面板服务没开时，Muse 写好的回答在任何一次调用开头顺手带回
    except Exception:
        pass
    if name == 'council_handoff':
        return handoff(a)
    if name == 'council_topic':
        return C.topic_timeline(a.get('topic'), bool(a.get('full'))), False
    if name == 'council_ask':
        quote_args = {}
        if 'quote' in a:
            if a['quote'] is None or not a.get('ref'):
                raise C.CouncilError(C.ui_text('摘录和来源编号必填', 'Quote and source record ID required', '발췌와 원본 기록 ID가 필요합니다'))
            if C.norm_engine(a['target']) == 'antigravity':
                _, excerpt = C.checked_quote(a['ref'], a['quote'])
                return {'ok': True, 'copy_only': True, 'text': excerpt}, False
            quote_args = {'quote': a['quote'], 'ref': a['ref']}
        d = C.create_ask_job(a['target'], a.get('prompt', ''), a.get('files') or [], a.get('dirs') or [], a.get('thread'),
                             a.get('model'), a.get('effort'), a.get('backend'), bool(a.get('strong')),
                             cwd=a.get('project_dir'), out_dir=a.get('out_dir'), web=bool(a.get('web')),
                             source=source_name(), origin=origin(a), **quote_args)
        receipt = start_job(d)
        return wait_done(d, clamp(a.get('wait_seconds'), 45), receipts, receipt)
    if name == 'council_debate':
        if not isinstance(a.get('question'), str) or not a['question'].strip():
            raise C.CouncilError('question · ' + C.ui_text('必须填写', 'Required', '필수입니다'))
        d = C.create_debate_job(a['question'], a.get('template') or '通用', a.get('rounds'), a.get('a'), a.get('b'),
                                a.get('moderator'), a.get('files') or [], a.get('dirs') or [], bool(a.get('strong')),
                                a.get('claude_backend'), a.get('out_dir'), None, bool(a.get('web')), source_name(),
                                c=a.get('c'), origin=origin(a), project_dir=a.get('project_dir'), stances=a.get('stances'))
        receipt = start_job(d)
        win = bool(a.get('show_window')) and C.open_window(d)   # 明确要求就照办，不再被默认关着的旧设置吞掉
        text = C.ui_text('辩论已在后台开始，通常需要 5–20 分钟。', 'The debate is running in the background. It usually takes 5–20 minutes.',
                         '토론이 백그라운드에서 시작되었습니다. 보통 5–20분 걸립니다.')
        choices = C.rjson(os.path.join(d, 'status.json'), {}) or {}
        if choices.get('choice_lines'):
            text += '\n' + '\n'.join(choices['choice_lines'])
        if win:
            text += ' ' + C.ui_text('已打开实时终端。', 'The live terminal is open.', '실시간 터미널을 열었습니다.')
        return (f'{text}\n{os.path.join(d, "transcript.md")}\n'
                f'{result_call(d, receipt)}'), False
    if name == 'council_status':
        return C.status_text(session_record(a.get('id'), name)), False
    if name == 'council_stop':
        d = C.resolve(a['id'], record_only=True)
        if os.path.basename(d) != a['id']:   # latest 可能是别的窗口的会商
            raise C.CouncilError(C.ui_text('请提供完整的记录编号', 'Provide the full record ID', '전체 기록 ID를 입력하세요'))
        return C.control_text(C.wrapup_job(d) if a.get('mode') == 'wrapup' else C.stop_job(d, 'ai')), False
    if name == 'council_result':
        d = session_record(a.get('id'), name)
        return wait_done(d, clamp(a.get('wait_seconds'), 0), receipts, a.get('receipt'))
    if name == 'council_list':
        n = list_limit(a.get('limit'))
        return (C.ui_text('【最近的会商】', '[Recent sessions]', '[최근 회의]') + f'\n{C.list_text(n)}\n\n'
                + C.ui_text('【话题】', '[Topics]', '[주제]') + f'\n{C.threads_text()}'), False
    if name == 'council_panel':
        path = C.open_panel(a.get('open', True), bool(a.get('serve', True)), bool(a.get('app')))
        target, _, warnings = str(path).partition('\n')
        message = C.ui_text(f'Roundbench 面板：{target}（{"已在默认浏览器打开，" if a.get("open", True) else ""}每 2 秒自动刷新）',
                            f'Roundbench panel · {target}', f'라운드벤치 패널 · {target}')
        return '\n'.join(filter(None, (message, warnings))), False
    raise C.CouncilError(f'没有这个工具：{name}')


def handle_call(mid, params, cancelled=None):
    _CALL.cancelled = cancelled
    try:
        if not isinstance(params, dict) or not isinstance(params.get('name'), str) or not isinstance(params.get('arguments', {}), dict):
            send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32602, 'message': C.ui_text(
                '工具调用需要对象参数和工具名', 'Expected object parameters and a tool name', '도구 이름과 객체 형식의 인자가 필요합니다')}})
            return
        _send_call_result(mid, params['name'], params.get('arguments', {}), cancelled)
    finally:
        with _CALLS_LOCK:
            _CALLS.pop(mid, None)
        _CALL.cancelled = None


_ACKS = threading.Condition()
_ACKING = [0]   # 已经把结果交出去、正在写「已签收」的调用数


def _acking(delta):
    with _ACKS:
        _ACKING[0] += delta
        _ACKS.notify_all()


def wait_acks(seconds=2.0):
    """客户端拿到结果就断开时，输入关闭后别马上退出：等正在写的签收做完（最多几秒），不然这条结果一直算未读。"""
    end = time.monotonic() + seconds
    with _ACKS:
        while _ACKING[0] > 0 and end - time.monotonic() > 0:
            _ACKS.wait(end - time.monotonic())


def _send_call_result(mid, name, args, cancelled):
    receipts = []
    try:
        text, is_err = tool_call(name, args, receipts)
    except C.QuoteChanged:
        text, is_err = {'ok': False, 'error': 'changed'}, True
    except C.CouncilError as e:
        text, is_err = f'[{C.app_name()}] {e}', True
    except Exception as e:  # 不让服务崩溃
        log(traceback.format_exc())
        text, is_err = f'[{C.app_name()}] 内部错误：{type(e).__name__}：{e}', True
    if receipts:
        _acking(1)   # 先登记再发送：客户端收到结果后立刻断开，主线程也会等这里写完
    try:
        with _CALLS_LOCK:
            if cancelled is not None and cancelled.is_set():
                return
            result = {'isError': is_err}
            if isinstance(text, dict):
                result['structuredContent'] = text
                text = json.dumps(text, ensure_ascii=False)
            result['content'] = [{'type': 'text', 'text': text}]
            send({'jsonrpc': '2.0', 'id': mid, 'result': result})
        for d, st in receipts:
            mark_delivered(d, st)
    finally:
        if receipts:
            _acking(-1)


def tools_with_models():
    tools = copy.deepcopy(TOOLS)
    models = C.model_help(cached=True)
    for tool in tools:
        name = tool['name']
        if name in ('council_ask', 'council_debate'):
            keys = ('model', 'effort') if name == 'council_ask' else ('a', 'b', 'c', 'moderator')
            for key in keys:
                tool['inputSchema']['properties'][key]['description'] += '\n' + models
    return tools


def handle(msg):
    mid, method = msg.get('id'), msg.get('method')
    params = msg.get('params')
    if method == 'tools/call' and params is not None and not isinstance(params, dict):
        if mid is not None:
            send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32602, 'message': C.ui_text(
                'params 必须是对象', 'params must be an object', 'params는 객체여야 합니다')}})
        return
    if not isinstance(params, dict):
        params = {}
    if method == 'initialize':
        CLIENT['name'] = (params.get('clientInfo') or {}).get('name', '')
        ver = params.get('protocolVersion') if params.get('protocolVersion') in PROTOCOLS else PROTOCOLS[0]
        send({'jsonrpc': '2.0', 'id': mid, 'result': {
            'protocolVersion': ver, 'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': {'name': 'ai-council', 'title': C.app_name(), 'version': C.VERSION}, 'instructions': INSTRUCTIONS}})
    elif method == 'ping':
        send({'jsonrpc': '2.0', 'id': mid, 'result': {}})
    elif method == 'tools/list':
        send({'jsonrpc': '2.0', 'id': mid, 'result': {'tools': tools_with_models()}})
    elif method == 'tools/call':
        cancelled = threading.Event()
        with _CALLS_LOCK:
            _CALLS[mid] = cancelled
        threading.Thread(target=handle_call, args=(mid, params, cancelled), daemon=True).start()
    elif method == 'notifications/cancelled':
        with _CALLS_LOCK:
            event = _CALLS.get(params.get('requestId'))
            if event is not None:
                event.set()
    elif mid is not None:   # 其余请求：方法不存在；通知（没有 id）一律忽略
        send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': f'不支持的方法：{method}'}})


def keep_panel_for_phone():
    """开着手机远程查看时，任何一个 Claude / Codex 窗口打开，都顺手把面板服务启动起来（电脑重启后手机也能接着看）。"""
    try:
        if C.remote_cfg(fresh=True).get('enabled'):
            C.panel_url(start=True)
    except Exception:
        log(traceback.format_exc())


def main():
    log(C.ui_text('Roundbench MCP 服务已启动', 'Roundbench MCP server started', '라운드벤치 MCP 서버 시작'), C.VERSION)
    threading.Thread(target=keep_panel_for_phone, daemon=True).start()
    for raw in sys.stdin.buffer:
        line = raw.decode('utf-8', 'replace').strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            send({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'JSON 解析失败'}})
            continue
        for m in (msg if isinstance(msg, list) else [msg]):
            try:
                handle(m)
                if m.get('method') == 'initialize':
                    C.register_mcp_client(source_name(), ENTRY_STAMP)
            except Exception:
                log(traceback.format_exc())
    wait_acks()


if __name__ == '__main__':
    main()
