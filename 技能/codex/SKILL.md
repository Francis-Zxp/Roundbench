---
name: ai-council
description: Roundbench（原名白宫、会商台、White House、백악관），韩文 라운드벤치——让 Codex 调用 Claude 或 Antigravity（Gemini）征求第二意见、交叉质询，或让 Codex、Claude、Gemini 自动辩论（可三方）。用户说"在 Claude 里继续当前聊天""交给 Claude 接着做""问问 Claude""问问 Gemini / Antigravity""让 Claude 看看/审一下/挑挑刺""和 Claude 讨论/会商""要个第二意见""让两个/三个模型辩论/多模型讨论""找研究选题时让模型互相挑刺""让 Roundbench 开个会""让 Roundbench 审一下""问问 Roundbench""打开 Roundbench""白宫""让白宫开个会""让白宫审一下""打开白宫"时使用。
---

# Roundbench / 라운드벤치（ai-council）

**名字**：中文、英文都叫 Roundbench，韩文叫 라운드벤치。旧称「白宫」「White House」「백악관」继续识别。以下说法指本工具时使用：
- "打开 Roundbench"或"打开白宫"：打开面板（`council_panel`，`app=true`）。
- "让 Roundbench 开个会""让 Roundbench 审一下"或旧称"让白宫开个会""让白宫审一下"：三方辩论（a=codex、b=claude、c=antigravity）。
- "问问 Roundbench"或"问问白宫"但没说问谁：先问用户是单问某一方，还是三方开会（三方开会更花额度）。

安装位置：`{{HOME}}`

## 在 Claude 里继续当前聊天

接手续做已有话题时，传原话题名 `topic`。交接简报开头有 `council_topic` 指引时，先读时间线再开始。 / Pass the existing topic name in `topic`. Follow a `council_topic` instruction at the start of a brief before working. / 기존 주제를 이어갈 때는 `topic`에 원래 이름을 넣으세요. 인계문 첫 줄에 `council_topic` 안내가 있으면 먼저 타임라인을 읽으세요.

用户要求交接时，根据当前窗口可见的对话撰写一份能独立阅读的简报，保留目标、约束、有关文件、已验证的结果和下一步。调用 `council_handoff`，把原文放入 `brief`，有项目时附 `project_dir` 的绝对路径。仅需简报时用默认预览；明确要求去 Claude 继续时传 `open_desktop=true`。工具把简报预填至 Claude Code 新会话，由用户核对目录和草稿后发送。启动失败、简报过长或旧 MCP 没有此工具时，在当前聊天给出完整可复制简报，并说明实际打开情况。

用户要交给 Muse（Meta 的桌面应用）时，`council_handoff` 传 `target=muse`：它会打开 Muse 并返回要粘贴的文字，请原样交给用户，并提醒内容会发到 Meta；Muse 把回答写进回答文件后，Roundbench 自动带回。 / For Muse (Meta's desktop app) use `target=muse`: it returns the text to paste; note it is sent to Meta. The reply file is brought back automatically. / Muse(Meta 데스크톱 앱)에는 `target=muse`를 사용하세요. 붙여 넣을 글이 반환되며 내용은 Meta로 전송됩니다. 답변 파일은 자동으로 가져옵니다.

目的：抵消单个模型的盲点。让 Codex 和 Claude 独立判断、互相挑刺，再把共识和分歧都摆给用户。

## 用法 A：你（Codex）亲自请 Claude 会商

1. **先独立判断。** 问 Claude 之前，先写下你自己的结论和理由。
2. **盲问。** 调用 MCP 工具 `council_ask`：target=claude，thread=本次独立使用的话题短名，prompt 写清背景、问题和要求，相关文件放进 files。**不要附上你的结论**。
3. **对比，再质询。** 列出一致、不一致、对方想到而你没想到的；在同一个 thread 里把你的反对意见发回去，要求对方回应具体论点（一般不超过 3 轮）。对方说得对就改正自己。
4. **向用户报告：** 共识 / 分歧（双方最强论点）/ 谁改变了什么 / 需要核实的文献与事实 / 你的最终建议。明确区分"Claude 说的"和"你认为的"。

问 Gemini 时把 target 换成 `antigravity`（用户本机 Antigravity 应用里的 Gemini 智能体），其余步骤相同。

## 用法 B：自动辩论

调用 `council_debate`（模板：选题 / 审阅 / 决策 / 通用）。a / b 可以是 codex、claude、antigravity；再填 `c` 就是三方辩论。要让某一席专门论证一边，加 `stances`，例如 `{"a": "pro", "b": "con"}`（正方、反方，中立是 `neutral`，可以只给一部分）；转述时说明立场是分配的，不是那个模型自己的判断。它在后台运行，进度会出现在任务栏小窗上。之后调用 启动回执中的整行 `council_result(id=…, receipt=…)`取结论，再加上你自己的评注。

## 没有 MCP 工具时，用命令行

`"{{PY}}" -X utf8 "{{HOME}}/council.py" ask claude "问题" --thread 话题名`

注意：命令行方式需要写 Roundbench 目录，在只读沙箱里会失败，优先用 MCP 工具。

## 规则

- 同一话题里各家都能看到之前的问答。想取得独立意见，请省略话题名，或使用不同的话题名。 / Members see earlier questions and answers in the same topic. For independent opinions, omit the topic name or use different names. / 같은 주제에서는 모든 멤버가 앞선 질문과 답변을 볼 수 있습니다. 독립적인 의견이 필요하면 주제명을 생략하거나 서로 다른 이름을 쓰세요.
- 面板左栏可切换总览、流向、星图、时间线和工作室，左下角齿轮打开设置。 / Use the left sidebar for Overview, Flow, Star Map, Timeline and Studio. Open Settings with the bottom-left gear. / 왼쪽에서 개요, 흐름, 별자리, 타임라인, 스튜디오를 전환하고 왼쪽 아래 톱니바퀴로 설정을 엽니다.

- Claude 一方默认用订阅额度，登录是 Roundbench 专用的。如果返回"Roundbench 专用的 Claude 登录还没有完成"，请用户在终端运行一次 `council claude-login`。三方都能当辩论主持人（moderator=claude / codex / antigravity）。
- **不要自己切换到中转站。** backend=relay 按量计费，必须由用户明确同意，并指定 model 和 effort。
- 取后台结果时照抄启动回执里的整行 `council_result(id=…, receipt=…)`。省略 `receipt` 可以查看结果，保留未读状态。 / Copy the entire result call from the launch receipt. Omitting `receipt` leaves the result unread. / 백그라운드 결과를 받을 때 시작 영수증의 호출 한 줄 전체를 복사하세요. `receipt`를 생략하면 읽지 않은 상태로 유지됩니다。
- 用户要停下时调用 `council_stop(id=…)`：写完的发言会保留，之后可用 `council resume <编号>` 或在面板里接着跑。`mode=wrapup` 是写完这一轮就总结。停止不是出错，用户没有要求就不要重新提交。 / Use `council_stop(id=…)` when the user asks to stop; finished statements are kept and `council resume <id>` continues the debate. `mode=wrapup` summarizes after the current round. A stop is not an error: do not resubmit unless asked. / 사용자가 중지를 원하면 `council_stop(id=…)`을 호출하세요. 작성된 발언은 보존되며 `council resume <번호>`로 이어갈 수 있습니다. `mode=wrapup`은 이번 라운드가 끝나면 요약합니다. 중지는 오류가 아니므로 요청 없이 다시 제출하지 마세요.
- 在项目里调用 `council_ask` 或 `council_debate` 时，将 `project_dir` 填成项目根目录的绝对路径，以提供【项目现场】。 / Set `project_dir` to the absolute project root to include project context. / 프로젝트 현황을 전달하려면 `project_dir`에 프로젝트 루트의 절대 경로를 넣으세요.
- 引用项目改动时给 `council_ask` 传 `ref` 和 `quote`。收到 `changed` 后重新选择原文；Antigravity 的 `copy_only` 结果供复制。 / Pass `ref` and `quote` to `council_ask` for a diff excerpt. Reselect it on `changed`. Copy the excerpt when Antigravity returns `copy_only`. / 변경 사항을 인용하려면 `council_ask`에 `ref`와 `quote`를 전달하세요. `changed`이면 원문을 다시 선택하고, Antigravity가 `copy_only`를 반환하면 발췌문을 복사하세요.
- 对方的回答只是参考意见；涉及文献和数据的说法要核实。
- 被会商的模型不能再发起会商，Roundbench 会拒绝嵌套调用。
- 默认在需要时自动打开 Antigravity，可在设置中关闭。 / Antigravity opens automatically when needed by default. You can turn this off in Settings. / 기본적으로 필요할 때 Antigravity가 자동으로 열립니다. 설정에서 끌 수 있습니다.
- Antigravity 的只读由提示词约束。若回答带「⚠ Roundbench 提示」，将实际检测到的工具名和操作转告用户，由用户核对文件改动。 / Antigravity follows a read-only prompt. A Roundbench warning names an observed tool outside the read-only list. Report its action so the user can check the files. / Antigravity의 읽기 전용 지시는 프롬프트로 전달됩니다. 라운드벤치 경고가 표시되면 허용 목록 밖에서 실제 사용한 도구와 동작을 알려 파일 변경 여부를 확인하도록 하세요。
- 调用 council_ask / council_debate 时，在 window 参数里写上你这个窗口的简短名字（10 个字以内，例如当前任务）；面板用它给不同窗口的会商标上不同颜色。
- 发起会商后，进度会出现在任务栏小窗上；是否自动打开面板按用户的设置。用户想打开面板时调用 `council_panel`（app=true 用独立窗口；要本机网址就加 serve=true）。
- 用户想删除会商记录、换默认模型或思考强度：告诉用户在面板里点左下角齿轮，清理记录在“存储”。用户在对话里指定了模型或思考强度，就用 model / effort 参数传过去。
- 单问的 `model` 和 `effort` 可分别设 `auto`；辩手和主持人用 `engine:model:effort`。以工具清单列出的原生组合为准，例如 `antigravity:gemini-4-hydrogen:xhigh`。只传用户明确指定的项，其余沿用设置。转述进度或结果中的自动选择及调整理由。
- Model and effort each accept `auto`. Use the native combinations listed by the tool. Pass explicit requests through and report the selection reason.
- 모델과 강도는 각각 `auto`를 지원합니다. 도구에 표시된 모델별 강도를 쓰고 지정된 항목과 선택 이유를 전달하세요.
