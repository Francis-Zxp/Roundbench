# Roundbench

让 Claude、Codex、Antigravity（Gemini）在你的电脑上互相提问、讨论、交接。

**v4.10.8** · [下载 Windows 安装包](https://github.com/Francis-Zxp/Roundbench/releases/latest) · [更新日志](更新日志.md) · [English](#english) · [한국어](#한국어)

![Roundbench 3D 工作室](docs/images/hero-studio.png)

## 为什么做它

在几个 AI 之间来回复制粘贴，人反而成了给 AI 跑腿的。Roundbench 让 AI 直接互相问、自己讨论，把过程和结论留在同一个话题里。你决定要问什么、交给谁，以及哪些结论需要自己核实。

## 能做什么

### 问对方

在 Claude 里问 Codex，也可以在 Codex 里问 Claude，或让 Antigravity 参与。同一话题会共享之前的问答；想听独立意见时，省略话题名或分别建话题。

![问对方](docs/images/ask.png)

### 两方或三方自动辩论

先各自作答，再交叉质询，最后由可指定的主持人整理共识、分歧和下一步。文献核验可辅助检查引用，结果仍需人工判断。

![自动辩论](docs/images/debate.png)

### 节奏轨道回放

按阶段看谁读了谁、各读了多少字，沿着发言、质询和总结回放讨论。v4.10.7 重新整理了连线、主持人标记和结论节点。

![节奏轨道](docs/images/rhythm.png)

### 话题时间线与交接、带回

把已保存的讨论整理成可编辑简报，交给 Claude、Codex 或 Antigravity 继续；完成后将新结论、文件和待决问题带回原话题。Claude 的交接打开新会话草稿，由你核对后发送。

![话题与交接](docs/images/topic-handoff.png)

### 3D 工作室

三个毛绒小家伙对应三位成员，用动作和纸张往来显示工作进展；打开记录可以回到讨论原文。主图展示工作室。

### 任务栏小窗

在任务栏或屏幕边缘查看状态、额度读数和新回复。小窗由 Windows 原生绘制，显示方式、位置和自动隐藏可以设置。

![任务栏小窗](docs/images/widget.png)

### 手机只读查看

通过自己配置的 Tailscale 网络查看会商进展、记录和结论。手机入口只读；远程查看需要你自行安装、登录并开启 Tailscale。

![手机只读界面](docs/images/phone.png)

### 需要时自动打开 Antigravity

提问、辩论、主持或交接需要它时，默认先尝试打开并等待就绪，默认最长 90 秒。可以在设置中关闭；查看状态和刷新额度不会启动它。

### 中 / 英 / 韩三语

面板、工作室和小窗支持中文、English、한국어。公开包使用本机字体，韩文显示可回退到 Windows 的 Malgun Gothic。

![语言切换](docs/images/languages.png)

![操作演示](docs/images/demo.gif)

## 第一次使用：三步开始

1. 在 [Releases](https://github.com/Francis-Zxp/Roundbench/releases/latest) 下载 `Roundbench-v4.10.8-windows.zip`，不要选 GitHub 自动生成的 Source code 压缩包。另附的 `.sha256.txt` 可用于核对下载文件。
2. 完整解压到准备长期使用的可写目录，双击 `安装.cmd`。安装器会先列出修改并询问是否继续；使用 Claude 桌面聊天时，第 **5/7** 步选 **Y**。安装后只需完全退出并重开安装器列出的客户端。
3. 在 Claude 里说：「问问 Codex，这个方法漏掉了什么？」前提是 Codex CLI 已安装并登录，能够自行回答问题。

终端入口也可运行 `pwsh -File .\安装.ps1`。只在需要 Claude 回答时，才需要 Roundbench 专用 Claude 登录；可稍后在解压目录运行 `python -X utf8 .\council.py claude-login`。它会打开浏览器，登录保存在独立的 `.claude-council` 目录。

Quick start: download the release ZIP, extract it, and double-click `安装.cmd`. Choose **Y** at step **5/7** for Claude Desktop chat. Quit and reopen the listed clients, then say “Ask Codex what this method might miss.”

빠른 시작: ZIP을 압축 해제하고 `安装.cmd`를 실행하세요. Claude 데스크톱 채팅은 **5/7**단계에서 **Y**를 선택하고 해당 앱을 완전히 종료한 뒤 다시 여세요. “이 방법에서 놓친 점이 있는지 Codex에 물어봐 줘.”라고 요청하세요.

安装目录可以叫 `Roundbench`，不要求叫「会商台」。换电脑或移动文件夹后，重新运行安装器。升级前等会商结束，退出小窗和已注册的客户端；先备份自己的数据，再更新程序。

### 命令行与记录

```powershell
council ask codex "检查积木小车装配清单是否完整" --thread 小车演示
council ask gemini "结合前一位的回答，还需要检查什么？" --thread 小车演示
council debate "比较两种积木小车方案" --a codex --b claude --moderator codex
council panel --file --no-open
```

同一话题按提交顺序排队；新话题的文件名带指纹，Markdown 保存问答，JSON 保存会话和轮次。`call.log` 保存调用状态及可用的数值用量；不要公开运行日志。单条删除前可先在存储设置里预览，默认进回收站。可选安装步骤将目录放在用户 PATH 的第一项，新开的终端才会生效。

## 和其它工具有什么不同

下面按各自 README 描述比较侧重点：[Agent HUD](https://github.com/jazzenchen/agent-hud-open#readme)。外部项目会变化，以对方文档为准。

| 侧重点 | Roundbench | Agent HUD |
| --- | --- | --- |
| 日常工作 | 围绕一个问题互相提问、自动辩论、主持总结 | 集中查看多个智能体的会话、活动和额度 |
| 接续任务 | 用话题时间线组织交接简报，把进展带回 | 查看会话、跳回工作窗口，并向支持的智能体发送消息 |
| 可视化 | 3D 工作室、节奏轨道、会商记录和任务栏小窗 | HUD 状态面板、token 统计及会话详情 |
| 手机端 | 自配 Tailscale 后只读查看会商 | Agent HUD Remote 在 iPhone / Apple Watch 查看状态，并按其方案提供远程交互 |

想围绕具体问题请几个 AI 讨论、再交接执行，可以选 Roundbench。想集中观察不同工具的工作状态与用量，可以看 Agent HUD。两者也可以一起用。

## 需要什么

| 项目 | 条件 |
| --- | --- |
| 系统 | 面向 Windows 10 / 11；小窗调用 Win32 / GDI+，Windows 11 的系统圆角与透明效果按系统能力启用。未验证更早系统。 |
| Python | Python 3.9+，`python` 在 PATH 中；建议 3.11+。核心、MCP 与原生小窗使用标准库，不要求安装 pip 包、Qt 或 Node。 |
| PowerShell | 优先用 PowerShell 7（`pwsh`）；没有时使用系统的 Windows PowerShell 5.1。两者都找不到时显示 `winget install Microsoft.PowerShell`，由你安装后重试。 |
| TOML 解析 | 安装器检测到 Codex 时需要 `tomllib`（Python 3.11 自带），或已有的 `tomli` / pip 内置 TOML 解析器。安装器不会自动下载。 |
| Claude | 从 Claude Code 发起调用需要 Claude Code；从 Claude Desktop 聊天发起需要桌面端并启用第 5 步。让 Claude 作为回答者还需要 Claude CLI 和专用订阅登录。 |
| Codex | 让 Codex 回答或接收终端交接，需要已安装并登录的 Codex CLI；Codex 作为 MCP 宿主时也要能发现 `codex` 命令。 |
| Antigravity | 仅 Gemini / Antigravity 功能需要桌面应用及自己的 Google 登录。无需它也可使用 Claude 与 Codex。 |
| 浏览器 | 面板在现代浏览器显示，3D 工作室需要 WebGL；应用窗口优先使用 Edge，未找到时使用默认浏览器。 |
| 手机查看 | 仅远程查看需要 Tailscale，并由你在电脑和手机上配置。 |

`pywin32` 可改善快捷方式的任务栏身份属性，`psutil` 可用于进程发现；未安装时代码有系统接口回退，二者都不是必需包。运行开发测试另需 pytest 和 Node，见下文。

安装器的七步是：安装 Claude / Codex 技能、注册 Claude Code MCP、注册 Codex MCP、可选接入 Claude Desktop、可选配置用户 PATH、检查专用 Claude 登录。修改前备份放在 `%LOCALAPPDATA%\AI-Council-Backups`。缺少 Claude 或 Codex 命令时提示并跳过相应 MCP 注册；不会替你安装这些客户端。成功运行安装脚本不代表回答者已可用，应先确认其客户端能够独立工作。

## 数据与隐私

会商记录默认只保存在本机安装目录的 `会商记录/` 与 `话题/`。Roundbench 使用你已有的 Claude / Codex / Antigravity 订阅，问题和你附上的材料会交给相应服务处理；同一话题内的前文会在参与成员之间共享。请在提交前确认内容适合发送。

额度、会话归属和交接能力会读取相应客户端的本机状态或记录。Roundbench 的 Claude 登录与日常 Claude 配置分开。项目现场默认提供分支、改动摘要等上下文，可将 `config.json` 的 `project_context` 设为 `false` 关闭。

中转站（relay）按量计费，只有你自己明确开启才会使用；必须指定模型和思考强度。文献核验会请求 OpenAlex；手机查看只在你配置并开启后提供。请勿把运行时数据、配置或远程访问口令提交到仓库。

## 注意事项

Roundbench 通过 Antigravity 桌面应用的本机内部接口通信。Agent HUD README 转述过 Google 支持人员关于第三方应用不应调用该接口的说法，并指出 Google 的条款允许暂停违规账号的 Antigravity 访问；参见其引用的 [Google issue 评论](https://github.com/google-antigravity/antigravity-cli/issues/2053#issuecomment-7276575602) 和 [Google 条款](https://antigravity.google/terms)。这是对所用参考文档的转述，接口与政策可能变化。

是否使用 Antigravity 由你自己决定；不用它时，Claude 与 Codex 功能不受影响。自动辩论会多次调用模型并消耗各家额度，结论也可能出错；需要核实的事实和引用仍由你判断。

## 常见问题

**必须装齐三个 AI 吗？** 不必。先让你需要的回答者在它自己的客户端中正常工作。两方辩论可指定参与成员和主持人。

**安装完成后 Claude 里找不到工具？** 完全退出并重开已注册的客户端。Claude Desktop 聊天需要安装器第 5 步选 Y；Claude Code 与聊天入口是分别注册的。

**显示 Claude 登录待确认，还能问 Codex 吗？** 可以。从 Claude Desktop 聊天问 Codex 需要可用的 Codex CLI；专用 Claude 登录只用于让 Claude 回答。

**Antigravity 没启动或小窗没显示？** 检查 Antigravity 是否安装、登录及自动启动开关。小窗默认只在有会商进行时显示；可以在设置里选一直显示。

**怎样卸载？** 移除客户端中的 `ai-council` MCP 注册、对应技能目录及可选的 PATH 项和快捷方式。Claude Desktop 在其 MCP 配置中移除 `ai-council`；自己的会商数据可先备份，再决定是否删除安装目录。

## 开发与测试

在仓库目录运行（Python 测试使用 Python 3.11+，需已有 pytest；Node 测试使用现代 Node，本次验证为 Node 24）：

```powershell
python -X utf8 -m pytest -q -p no:cacheprovider tests
node tests/panel_sync.cjs
```

默认测试用临时数据、假适配器和自己创建的回环服务；真实客户端和窗口的集成测试默认跳过。公开夹具中的问答、项目名和回放记录全部为虚构样本。开发工具不随用户安装包分发；`watch.ps1` 被产品的旧版进度窗口调用，因此保留在安装包中。

开发预览 `设计预览.py` 默认读取本目录 `_测试记录/` 的样本，可用 `COUNCIL_LIVE_HOME` 指向自己准备的独立样本目录。历史回放比较工具接受本仓库中存在的基线提交；默认 `HEAD` 只作同版本比较，不代表性能改进。

## 致谢 / 第三方声明

感谢 three.js、D3、LobeHub Icons，以及提供本机 AI 工具的各团队。任务栏小窗参考了 Agent HUD 的简洁模式。第三方库的许可全文、素材来源与商标说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 和 [素材说明](面板素材/来源与授权.txt)。本仓库未提供项目自身的开源授权文件；第三方组件仍按各自许可分发。

---

## English

Roundbench lets Claude, Codex and Antigravity (Gemini) ask each other questions, discuss a problem and hand work over on your computer. Current version: **v4.10.8**.

![Roundbench studio](docs/images/hero-studio.png)

### Why it exists

Copying messages between AI tools makes the person the messenger. Roundbench lets the tools ask each other directly, keeps the discussion in a topic, and leaves you to decide what to ask, who takes over and what needs verification.

### What it does

- **Ask another member.** Ask Codex from Claude, Claude from Codex, or include Antigravity. Members share earlier exchanges within a topic. Omit the topic or use separate topics for independent opinions.
- **Two- or three-member debates.** Independent opening answers lead to cross-examination and a moderator's consensus, disagreements and next steps. You can choose the moderator. Reference checks help review citations but do not establish that every claim is correct.
- **Rhythm replay.** Follow who read whom and how much, through statements, challenges and the conclusion. Version 4.10.7 revises the connections, moderator mark and conclusion node.
- **Topics, handoff and return.** Edit a brief from a saved discussion, hand it to another tool, then bring conclusions, changed files and open questions back to the topic. A Claude handoff opens a draft for you to review and send.
- **3D studio.** Three plush characters represent the members and show work through movement and paper exchanges. Open the record to read the discussion.
- **Native Windows widget.** View activity, quota readings and new replies at the taskbar or a screen edge. Placement, visibility and automatic hiding are configurable.
- **Read-only phone view.** View progress and saved discussions through your own Tailscale setup. You install, sign in to and enable Tailscale yourself.
- **Antigravity startup when needed.** Questions, debates, moderation and handoffs can open the app and wait for readiness, up to 90 seconds by default. This can be disabled. Status and quota refreshes do not start it.
- **Chinese, English and Korean.** The panel, studio and widget have three interface languages. Public packages use locally installed fonts, with system fallbacks for Korean.

![Ask](docs/images/ask.png)
![Debate](docs/images/debate.png)
![Rhythm replay](docs/images/rhythm.png)
![Topic handoff](docs/images/topic-handoff.png)
![Widget](docs/images/widget.png)
![Phone](docs/images/phone.png)
![Languages](docs/images/languages.png)
![Demo](docs/images/demo.gif)

### Get started in three steps

1. Download `Roundbench-v4.10.8-windows.zip` from [Releases](https://github.com/Francis-Zxp/Roundbench/releases/latest). Use the release asset, rather than GitHub's generated Source code ZIP. A separate SHA-256 file is provided.
2. Extract the whole folder to a permanent writable location and double-click `安装.cmd`. The installer lists changes before asking you to proceed. For Claude Desktop chat, choose **Y** at step **5/7**. Quit and reopen the clients listed by the installer.
3. In Claude, say “Ask Codex what this method might miss.” Codex CLI must already be installed, signed in and able to answer independently.

You can also run `pwsh -File .\安装.ps1`. Only replies from Claude require the separate Roundbench Claude subscription sign-in: run `python -X utf8 .\council.py claude-login` from the extracted folder. It opens a browser and uses a separate `.claude-council` directory.

The folder can be named `Roundbench`. Run the installer again after moving it or changing computers. Before upgrading, finish active discussions, quit the widget and registered clients, and back up your data.

### Command line and records

```powershell
council ask codex "Review a toy car assembly checklist" --thread toy-demo
council ask gemini "What should we check after the previous answer?" --thread toy-demo
council debate "Compare two toy car designs" --a codex --b claude --moderator codex
council panel --file --no-open
```

Questions in a topic run in submission order. New topic filenames include a fingerprint, with Markdown for the discussion and JSON for sessions and turns. `call.log` records call status and available numeric usage; do not publish runtime logs. Preview individual record deletion in Storage settings; the default destination is the Recycle Bin. The optional PATH step puts the folder first in the user PATH for new terminals. The optional Claude Desktop prompt is “Enable for desktop chat”.

### How it compares

This comparison follows the two projects' READMEs. See [Agent HUD's documentation](https://github.com/jazzenchen/agent-hud-open#readme) for its current behavior.

| Focus | Roundbench | Agent HUD |
| --- | --- | --- |
| Daily work | Questions between members, automatic debates and moderator summaries | An overview of multiple agents' sessions, activity and quotas |
| Continuing work | Topic timelines, editable handoff briefs and returning progress | Session inspection, jumping back to work and messages to supported agents |
| Visualization | A 3D studio, rhythm tracks, discussion records and a Windows widget | A HUD, token statistics and session details |
| Phone | Read-only discussions through self-configured Tailscale | Agent HUD Remote on iPhone / Apple Watch, with remote interactions under its plans |

Choose Roundbench when you want several AI tools to discuss a specific question and hand work over. Look at Agent HUD when you want a central view of activity and usage across tools. They can be used together.

### Requirements

- **Windows 10 / 11.** The widget uses Win32 and GDI+. Windows 11 rounding and transparency depend on system support. Earlier Windows versions have not been verified.
- **Python 3.9+ on PATH; 3.11+ recommended.** The core, MCP server and native widget use the standard library. Runtime use does not require pip packages, Qt or Node.
- **PowerShell for installation.** The launcher prefers PowerShell 7 (`pwsh`) and falls back to Windows PowerShell 5.1. If neither is found, it displays `winget install Microsoft.PowerShell` and waits for you to install it and retry.
- **TOML parsing when Codex is detected.** Python 3.11 includes `tomllib`; older Python needs an existing `tomli` or pip's bundled TOML parser. The installer does not download dependencies.
- **Claude.** Claude Code is needed to initiate through that client; Claude Desktop chat needs its optional MCP registration. Getting replies from Claude also requires Claude CLI and the separate subscription sign-in.
- **Codex.** A signed-in Codex CLI is needed for replies and terminal handoffs. MCP registration for Codex requires the `codex` command to be discoverable.
- **Antigravity is optional.** Its desktop app and your Google sign-in are needed only for Antigravity / Gemini features. Claude and Codex work without it.
- **A modern browser; WebGL for the studio.** App windows prefer Edge and fall back to the default browser.
- **Tailscale only for phone access.** Configure it on your computer and phone yourself.

Optional `pywin32` helps set shortcut taskbar identity; optional `psutil` helps process discovery. System fallbacks exist for both. Tests need separate development tools, described below.

The seven installer steps install two skills, register Claude Code and Codex MCP, optionally register Claude Desktop, optionally update the user PATH, and check the separate Claude login. Backups go to `%LOCALAPPDATA%\AI-Council-Backups`. Missing Claude or Codex commands cause a warning and skip that MCP registration. The installer does not install the clients. Completing the script does not verify that a provider can answer.

### Data and privacy

Discussion records are stored locally by default under `会商记录/` and `话题/` in the installation folder. Roundbench uses your existing subscriptions. Questions and attached materials are sent to the chosen providers; members of a topic receive earlier exchanges. Review what you submit.

Quota readings, session attribution and handoffs use the corresponding clients' local state or records. The separate Claude login does not replace your usual Claude setup. Project context includes branch and change summaries by default; set `project_context` to `false` in `config.json` to disable it.

Relay access is metered and used only when you explicitly enable it, specifying a model and effort. Reference verification requests OpenAlex. Phone access is available only after your own setup. Do not publish runtime data, configuration or remote access credentials.

### Notes before use

Roundbench communicates with Antigravity through the desktop app's internal local interface. Agent HUD's README reports that Google support said third-party applications should not call this interface, and that Google's terms allow suspension of Antigravity access for violations. See the [referenced Google issue comment](https://github.com/google-antigravity/antigravity-cli/issues/2053#issuecomment-7276575602) and [terms](https://antigravity.google/terms). This is an attribution to the reference document used for this release; interfaces and policies can change.

You decide whether to use Antigravity. Claude and Codex features remain usable without it. Debates make multiple calls and consume provider quotas; facts, references and conclusions still require your judgment.

### FAQ

**Do I need all three providers?** No. Set up the members you need and confirm they work in their own clients. Select participants and a moderator for two-member debates.

**The tools do not appear after installation.** Quit and reopen the registered clients. Claude Desktop chat needs step 5; its registration is separate from Claude Code.

**Can I ask Codex with Claude sign-in unverified?** Yes, from Claude Desktop chat with a working Codex CLI. The separate Claude login is for replies from Claude.

**Antigravity or the widget is missing.** Check the app's installation, sign-in and startup setting. The widget defaults to appearing during active discussions; choose always visible in Settings if preferred.

**How do I uninstall?** Remove `ai-council` MCP registrations, the corresponding skills, and optional PATH entries and shortcuts. Remove the Claude Desktop entry from its MCP configuration if enabled. Back up your discussion data before deciding whether to delete the installation folder.

### Development and tests

Use Python 3.11+ with pytest and modern Node (Node 24 was used for this release):

```powershell
python -X utf8 -m pytest -q -p no:cacheprovider tests
node tests/panel_sync.cjs
```

Default tests use temporary data, fake adapters and their own loopback services. Real-client and window integration tests are skipped by default. Public fixtures contain fictional topics and replay traces. Developer tools are excluded from the user ZIP. `watch.ps1` remains because the product's legacy progress window invokes it.

The developer preview reads `_测试记录/` under its own folder by default; `COUNCIL_LIVE_HOME` can point to separate sample data. Replay comparisons need a baseline revision present in this repository. The default `HEAD` is a same-version comparison, not evidence of improvement.

### Credits and third-party notices

Thanks to three.js, D3, LobeHub Icons and the teams building the local AI clients. The widget takes inspiration from Agent HUD's compact mode. Full bundled library licenses, asset provenance and trademark notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and the [asset notes](面板素材/来源与授权.txt). No project-level open-source license is supplied; bundled third-party components retain their own licenses.

---

## 한국어

Roundbench는 내 컴퓨터에서 Claude, Codex, Antigravity(Gemini)가 서로 질문하고 토론하며 작업을 인계하도록 돕습니다. 현재 버전은 **v4.10.8**입니다. 여러 AI 사이에서 사람이 내용을 복사해 전달하던 과정을 줄이고, 주제별로 대화와 결론을 보관합니다.

질문, 2~3자 자동 토론과 진행자 요약, 리듬 트랙 재생, 주제 타임라인과 인계·진행 내용 가져오기, 3D 작업실, Windows 위젯을 제공합니다. UI는 중국어·영어·한국어를 지원합니다. 필요할 때 Antigravity를 자동 실행할 수 있으며, 설정에서 끌 수 있습니다. 휴대폰에서는 직접 설정한 Tailscale을 통해 읽기 전용으로 확인합니다.

1. [Releases](https://github.com/Francis-Zxp/Roundbench/releases/latest)에서 `Roundbench-v4.10.8-windows.zip`을 받으세요.
2. 쓰기 가능한 폴더에 모두 압축 해제하고 `安装.cmd`를 실행하세요. Claude 데스크톱 채팅은 5/7단계에서 Y를 선택한 뒤 해당 앱을 완전히 종료하고 다시 여세요.
3. Claude에서 “이 방법에서 놓친 점이 있는지 Codex에 물어봐 줘.”라고 요청하세요. Codex CLI는 미리 설치·로그인되어 독립적으로 답변할 수 있어야 합니다.

Windows 10/11, PATH에 등록된 Python 3.9 이상(3.11 이상 권장), 설치에는 PowerShell 7 또는 Windows PowerShell 5.1이 필요합니다. 실행에는 별도 pip 패키지·Qt·Node가 필요하지 않습니다. Python 3.9/3.10에서 Codex 설정을 등록하려면 기존 TOML 파서가 필요합니다. Claude가 답하려면 Claude CLI와 별도 구독 로그인이 필요하며, `python -X utf8 .\council.py claude-login`으로 로그인합니다. Antigravity는 선택 사항입니다.

기록은 기본적으로 로컬에 저장되지만 질문과 첨부 자료는 선택한 AI 서비스로 전달됩니다. 같은 주제의 앞선 문답은 참가자끼리 공유됩니다. 기존 구독을 사용하며 relay는 직접 켰을 때만 사용량에 따라 과금됩니다. 문헌 확인에는 OpenAlex를 사용합니다.

Antigravity는 데스크톱 앱의 내부 로컬 인터페이스를 사용합니다. Agent HUD README는 Google 지원팀이 제3자 앱의 사용을 허용하지 않는다고 안내했으며 약관 위반 시 이용이 정지될 수 있다고 전합니다. [해당 issue 댓글](https://github.com/google-antigravity/antigravity-cli/issues/2053#issuecomment-7276575602)을 읽고 사용 여부를 결정하세요. Antigravity 없이도 Claude와 Codex 기능을 사용할 수 있습니다.

여러 AI가 한 문제를 토론하고 작업을 이어가게 하려면 Roundbench를, 여러 도구의 활동과 사용량을 한곳에서 살펴보려면 [Agent HUD](https://github.com/jazzenchen/agent-hud-open#readme)를 검토할 수 있습니다. 함께 사용해도 됩니다. 테스트 방법과 FAQ는 위의 English 절을, 구성 요소별 라이선스와 상표 안내는 [제3자 고지](THIRD_PARTY_NOTICES.md)를 참고하세요. 프로젝트 자체의 오픈소스 라이선스는 제공하지 않습니다.
