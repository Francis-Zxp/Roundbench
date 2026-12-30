<div align="center">

<img src="docs/images/banner-zh.png" alt="Roundbench：让 Claude、Codex 和 Gemini 自己开会" width="100%">

<p>
<a href="https://github.com/Francis-Zxp/Roundbench/releases/latest"><img src="docs/images/btn-download-zh.png" height="46" alt="下载 Windows 版"></a>&nbsp;&nbsp;<a href="#三步开始"><img src="docs/images/btn-start-zh.png" height="46" alt="三步开始"></a>
</p>

**简体中文** · [English](README.en.md) · [한국어](README.ko.md) · [更新日志](更新日志.md)

[![最新版本](https://img.shields.io/github/v/release/Francis-Zxp/Roundbench?color=ff7a45&label=release&style=flat-square)](https://github.com/Francis-Zxp/Roundbench/releases/latest)
[![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%2F%2011-3478c8?labelColor=454550&style=flat-square)](#需要什么)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-39856b?labelColor=454550&style=flat-square)](#需要什么)
[![Free](https://img.shields.io/badge/price-free-ff7a45?style=flat-square)](#需要什么)
[![Works with Claude Code, Codex, Antigravity](https://img.shields.io/badge/works%20with-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Antigravity-8b7cf6?style=flat-square)](#需要什么)

</div>

在几个 AI 窗口间来回复制粘贴，你反倒成了传话人。Roundbench 让 Claude、Codex 和 Antigravity（Gemini）在你的电脑上互问、开会，过程和结论都留在同一话题。问什么、交给谁、核实什么，由你决定。

## 功能一览

<table>
<tr>
<td width="50%" valign="top">
<a href="docs/images/ask.png"><img src="docs/images/thumbs/ask.jpg" width="100%" alt="Claude 向 Codex 提问并收到回复"></a><br>
<strong>问对方</strong><br>
在 Claude 里问 Codex，也能反过来问，或请 Antigravity 加入同一话题。
</td>
<td width="50%" valign="top">
<a href="docs/images/debate.png"><img src="docs/images/thumbs/debate.jpg" width="100%" alt="三方辩论的共识、分歧和下一步"></a><br>
<strong>自动开会</strong><br>
两三位成员独立作答、多轮质询，由你指定的主持人整理共识、分歧和下一步，另有文献核验帮你检查引用。
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/start.png"><img src="docs/images/thumbs/start.jpg" width="100%" alt="在总览里选好谁来答、谁主持、辩几轮"></a><br>
<strong>直接开一场</strong><br>
在总览里写下问题，选好谁来答、谁主持、辩几轮就能开始，还能给每一席指定正方、反方或中立。
</td>
<td width="50%" valign="top">
<a href="docs/images/live.png"><img src="docs/images/thumbs/live.jpg" width="100%" alt="正在进行的辩论：谁写完了，谁还在写"></a><br>
<strong>看得见，也停得下</strong><br>
正文里直接看到谁写完了、谁还在写，同一轮的回答可以左右并排着看。跑到一半能给下一轮带句话，也能停止或到此收尾；停下、中断的辩论能从断开的地方接着跑。
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/topic-handoff.png"><img src="docs/images/thumbs/topic-handoff.jpg" width="100%" alt="话题中的问答和交接入口"></a><br>
<strong>话题时间线与交接</strong><br>
打开话题就能接着问。也可以把讨论整理成可编辑的简报交给下一位，再把结论、改动的文件和待决问题带回原话题。
</td>
<td width="50%" valign="top">
<a href="docs/images/hero-studio.png"><img src="docs/images/thumbs/hero-studio.jpg" width="100%" alt="三位毛绒成员围坐在圆桌旁"></a><br>
<strong>3D 工作室</strong><br>
三个毛绒小家伙的动作反映会商进度，打开记录就能读到讨论原文。
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/views.png"><img src="docs/images/thumbs/views.jpg" width="100%" alt="总览的日历、流向图、星图和按天排列的时间线"></a><br>
<strong>数据图</strong><br>
从总览看活跃日期，沿流向看问题交给了谁，再从星图或时间线找回某次讨论。
</td>
<td width="50%" valign="top">
<a href="docs/images/rhythm.png"><img src="docs/images/thumbs/rhythm.jpg" width="100%" alt="成员间的阅读连线、主持人标记与结论节点"></a><br>
<strong>节奏轨道</strong><br>
沿着发言、质询和总结回放，看谁读了谁的回答、读了多少字。
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/widget.png"><img src="docs/images/thumbs/widget.jpg" width="100%" alt="Windows 小窗的多种显示方式"></a><br>
<strong>任务栏小窗</strong><br>
在任务栏或屏幕边缘查看状态、额度和新回复，可设置显示方式、位置和自动隐藏。
</td>
<td width="50%" valign="top">
<a href="docs/images/phone.png"><img src="docs/images/thumbs/phone.jpg" width="100%" alt="手机上的问答、进展和结论"></a><br>
<strong>手机只读查看</strong><br>
通过自己配置的 Tailscale 网络，在手机上只读查看会商进展、记录和结论。
</td>
</tr>
</table>

## 工作室演示

![三位成员在圆桌旁讨论和传递纸张](docs/images/demo.gif)

小家伙的动作和纸张传递跟着会商的实际进度走，画面中的话题与数据均为虚构示例。

## 三步开始

1. **下载。** 在 [Releases](https://github.com/Francis-Zxp/Roundbench/releases/latest) 选择 `Roundbench-v4.13.0-windows.zip`，跳过 GitHub 自动生成的 Source code 压缩包。可用随附的 `.sha256.txt` 核对文件。
2. **安装。** 完整解压到长期使用的可写目录，双击 `安装.cmd`。安装器会列出修改，等你确认。用 Claude Desktop 聊天时，在第 **5/7** 步选 **Y**。安装后完全退出并重开安装器列出的客户端。
3. **问一句。** 确认 Codex CLI 已安装、已登录且能独立回答，然后在 Claude 里说「问问 Codex，这个方法漏掉了什么？」

也可在解压目录运行 `pwsh -File .\安装.ps1`。只有让 Claude 回答才需要专用订阅登录。可稍后运行 `python -X utf8 .\council.py claude-login`，在浏览器中登录，登录信息单独保存在 `.claude-council`。

## 需要什么

- **Windows 10 / 11**。面板需要现代浏览器，应用窗口优先用 Edge，找不到时用默认浏览器。3D 工作室需要 WebGL。
- **Python 3.9+**。确保 PATH 中能找到 `python`，推荐 3.11+。核心、MCP 和原生小窗只用标准库，无需另装 pip 包、Qt 或 Node。
- **PowerShell**。安装时优先用 7（`pwsh`），其次用 Windows PowerShell 5.1。两者都缺少时，按提示运行 `winget install Microsoft.PowerShell` 后重试。
- **Claude**。从 Claude Code 发问需安装该客户端，桌面聊天需 Claude Desktop 并启用第 5 步。让 Claude 回答还需 Claude CLI 和专用登录。
- **Codex**。回答或接收终端交接需已登录的 Codex CLI。作为 MCP 宿主时须能找到 `codex`。安装器检测到 Codex 时需要 `tomllib`（Python 3.11+ 自带）、已有的 `tomli` 或 pip 内置的 TOML 解析器，不会自动下载。
- **按需启用**。Gemini 功能需要 Antigravity 桌面端和自己的 Google 登录。交给 Muse 需要 Meta 的 Muse 桌面版。仅手机远程查看需要在电脑和手机上自行安装、登录并开启 Tailscale。

## 数据与隐私

- **本机记录**默认保存在安装目录的 `会商记录/` 和 `话题/`。读取额度、判断会话归属和交接时会用到对应客户端的本地状态或记录。专用 Claude 登录与日常配置分开。
- **发送前请检查内容**。Roundbench 使用你已有的订阅，问题和附件会发给所选服务，同一话题的成员会共享前文。项目现场默认包含分支和改动摘要，可在 `config.json` 中将 `project_context` 设为 `false` 关闭。
- **其他连接**。中转站（relay）仅在你明确开启后按量计费，须指定模型和思考强度。文献核验会请求 OpenAlex，查不到某个 DOI 时再问一次 doi.org。手机访问需自行配置并开启。请勿公开运行数据、配置或远程访问口令。

## 注意事项

> [!WARNING]
> **使用 Antigravity 前请了解账号风险。**
>
> Roundbench 通过 Antigravity 桌面应用的本机内部接口通信。Agent HUD README 转述过 Google 支持人员关于第三方应用不应调用该接口的说法，并指出 Google 的条款允许暂停违规账号的 Antigravity 访问；参见其引用的 [Google issue 评论](https://github.com/google-antigravity/antigravity-cli/issues/2053#issuecomment-7276575602) 和 [Google 条款](https://antigravity.google/terms)。这是对所用参考文档的转述，接口与政策可能变化。

是否使用 Antigravity 由你自己决定。不用它时，Claude 与 Codex 功能不受影响。自动辩论会多次调用模型并消耗各家额度，结论也可能出错。需要核实的事实和引用仍由你判断。

<details>
<summary><strong>怎样把任务交给 Muse</strong></summary>

Muse 桌面版没有供其他程序调用的接口，所以它不能被提问，也不参加辩论，只能「交出去、带回来」。

1. 在话题里点「换个 AI 继续」，选 Muse。Roundbench 会复制好任务和前情，并打开 Muse。
2. 在 Muse 里粘贴、发送。
3. Muse 把回答写进约定的文件，Roundbench 自动收回原话题。写不了文件时，在话题里点「带回」粘贴它的回答。

等待期间，工作室、节奏轨道、时间线和任务栏小窗都会显示 Muse，超过一小时没有结果会写「还没带回」。交给它的内容会发送到 Meta，按 Meta 的条款处理。

</details>

<details>
<summary><strong>常见问题</strong></summary>

**必须装齐三个 AI 吗？** 不必。先让你需要的回答者在它自己的客户端中正常工作。两方辩论可指定参与成员和主持人。

**怎样听到独立意见？** 省略话题名，或分别建话题。交接时，可把已保存的讨论交给 Claude、Codex 或 Antigravity。交给 Claude 会打开新会话草稿，由你核对后发送。

**安装完成后 Claude 里找不到工具？** 完全退出并重开已注册的客户端。Claude Desktop 聊天需要安装器第 5 步选 Y。Claude Code 与聊天入口是分别注册的。

**显示 Claude 登录待确认，还能问 Codex 吗？** 可以。从 Claude Desktop 聊天问 Codex 需要可用的 Codex CLI。专用 Claude 登录只用于让 Claude 回答。

**Antigravity 什么时候会启动？** 提问、辩论、主持或交接需要它时，默认会尝试打开并等待就绪，最长 90 秒。可以在设置中关闭。查看状态和刷新额度不会启动它。若未启动，请检查安装、登录和自动启动开关。

**怎样让一场会商停下？** 在总览或记录页点「停止」，写完的发言都会保留。点「到此收尾」会写完这一轮再总结。Antigravity 没有中途停止的接口，它会在自己的窗口里写完那一条，结果不再收回。

**看不到小窗？** 小窗默认只在会商进行时出现，可在设置里选一直显示。

**可以切换语言吗？** 面板、工作室和小窗支持中文、English、한국어。公开包使用本机字体，韩文显示可回退到 Windows 的 Malgun Gothic。

<a href="docs/images/languages.png"><img src="docs/images/thumbs/languages.jpg" width="100%" alt="中文、英文和韩文设置界面对照"></a>

**安装器会改什么？** 安装分七步，前四步分别安装 Claude 和 Codex 技能、注册 Claude Code 和 Codex 的 MCP。接下来可选接入 Claude Desktop 和配置用户 PATH，最后检查专用 Claude 登录。修改前备份放在 `%LOCALAPPDATA%\AI-Council-Backups`。缺少 Claude 或 Codex 命令时提示并跳过相应 MCP 注册。不会替你安装这些客户端。成功运行安装脚本不代表回答者已可用，应先确认其客户端能够独立工作。

**如何移动或升级？** 安装目录可以叫 `Roundbench`，不要求叫「会商台」。换电脑或移动文件夹后，重新运行安装器。升级前等会商结束，退出小窗和已注册的客户端。先备份自己的数据，再更新程序。

**怎样卸载？** 先在安装目录里运行下面几条，再删除文件夹：

```powershell
claude mcp remove ai-council -s user
codex mcp remove ai-council
python -X utf8 council.py shortcut --remove
python -X utf8 council.py taskbar --mode off
```

命令清不掉的，需要自己处理：技能文件夹 `~\.claude\skills\ai-council` 和 `~\.codex\skills\ai-council`、Claude Desktop 配置里的 `ai-council`、用户 PATH 里的安装目录、配置备份 `%LOCALAPPDATA%\AI-Council-Backups`、专用的 Claude 登录 `~\.claude-council`。会商记录都在安装目录里，想留着请先复制走。

</details>

<details>
<summary><strong>命令行与记录</strong></summary>

```powershell
council ask codex "检查积木小车装配清单是否完整" --thread 小车演示
council ask gemini "结合前一位的回答，还需要检查什么？" --thread 小车演示
council debate "比较两种积木小车方案" --a codex --b claude --moderator codex --stances a=pro,b=con
# 编号在发起时会显示，也可以在记录里找到
council note <编号> "预算只够做一辆"
council stop <编号>
council wrapup <编号>
council resume <编号>
council panel --file --no-open
```

同一话题按提交顺序排队。新话题的文件名带指纹，Markdown 保存问答，JSON 保存会话和轮次。`call.log` 保存调用状态及可用的数值用量，不要公开运行日志。

单条删除前可先在存储设置里预览，默认进回收站。如果安装时选择配置 PATH，安装目录会排在用户 PATH 首位，新开的终端才会生效。

</details>

<details>
<summary><strong>和其它工具有什么不同</strong></summary>

以下按双方 README 比较使用场景。功能可能变化，请以 [Agent HUD 的文档](https://github.com/jazzenchen/agent-hud-open#readme) 为准。

| 侧重点 | Roundbench | Agent HUD |
| --- | --- | --- |
| 日常工作 | 围绕一个问题互相提问、自动辩论、主持总结 | 集中查看多个智能体的会话、活动和额度 |
| 接续任务 | 用话题时间线组织交接简报，把进展带回 | 查看会话、跳回工作窗口，并向支持的智能体发送消息 |
| 可视化 | 3D 工作室、节奏轨道、会商记录和任务栏小窗 | HUD 状态面板、token 统计及会话详情 |
| 手机端 | 自配 Tailscale 后只读查看会商 | Agent HUD Remote 在 iPhone / Apple Watch 查看状态，并按其方案提供远程交互 |

想围绕具体问题请几个 AI 讨论、再交接执行，可以选 Roundbench。想集中观察不同工具的工作状态与用量，可以看 Agent HUD。两者也可以一起用。

</details>

<details>
<summary><strong>开发与测试</strong></summary>

原生小窗使用 Win32 / GDI+。Windows 11 的系统圆角与透明效果取决于系统支持，Windows 10 之前的版本未经验证。`pywin32` 可改善快捷方式的任务栏身份属性，`psutil` 可用于进程发现，未安装时代码有系统接口回退，二者都不是必需包。

请在仓库目录运行以下命令。Python 测试需 Python 3.11+ 和 pytest，面板测试需现代版本的 Node，发布时使用 Node 24。

```powershell
python -X utf8 -m pytest -q -p no:cacheprovider tests
node tests/panel_sync.cjs
```

默认测试用临时数据、假适配器和自己创建的回环服务。真实客户端和窗口的集成测试默认跳过。公开夹具中的问答、项目名和回放记录全部为虚构样本。开发工具不随用户安装包分发。`watch.ps1` 被产品的旧版进度窗口调用，因此保留在安装包中。

开发预览 `设计预览.py` 默认读取本目录 `_测试记录/` 的样本，可用 `COUNCIL_LIVE_HOME` 指向自己准备的独立样本目录。历史回放比较工具接受本仓库中存在的基线提交。默认 `HEAD` 只作同版本比较，不代表性能改进。

</details>

## 致谢 / 第三方声明

感谢 three.js、D3、LobeHub Icons，以及提供本机 AI 工具的各团队。任务栏小窗参考了 Agent HUD 的简洁模式。第三方库的许可全文、素材来源与商标说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 和 [素材说明](面板素材/来源与授权.txt)。本仓库未提供项目自身的开源授权文件。第三方组件仍按各自许可分发。
