<div align="center">

<img src="docs/images/banner-ko.png" alt="Roundbench에서 Claude, Codex, Gemini가 함께 토론합니다" width="100%">

<p>
<a href="https://github.com/Francis-Zxp/Roundbench/releases/latest"><img src="docs/images/btn-download-ko.png" height="46" alt="Windows용 다운로드"></a>&nbsp;&nbsp;<a href="#세-단계로-시작하기"><img src="docs/images/btn-start-ko.png" height="46" alt="세 단계로 시작하기"></a>
</p>

[简体中文](README.md) · [English](README.en.md) · **한국어** · [변경 기록](更新日志.md)

[![최신 버전](https://img.shields.io/github/v/release/Francis-Zxp/Roundbench?color=ff7a45&label=release&style=flat-square)](https://github.com/Francis-Zxp/Roundbench/releases/latest)
[![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%2F%2011-3478c8?labelColor=454550&style=flat-square)](#시스템-요구-사항)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-39856b?labelColor=454550&style=flat-square)](#시스템-요구-사항)
[![Free](https://img.shields.io/badge/price-free-ff7a45?style=flat-square)](#시스템-요구-사항)
[![Works with Claude Code, Codex, Antigravity](https://img.shields.io/badge/works%20with-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Antigravity-8b7cf6?style=flat-square)](#시스템-요구-사항)

</div>

여러 AI 창을 오가며 답변을 복사할 필요가 없습니다. Roundbench에서는 Claude, Codex, Antigravity(Gemini)가 내 PC에서 서로 묻고 토론합니다. 과정과 결론은 한 주제에 남고, 인계 대상과 검증할 내용은 직접 정합니다.

## 주요 기능

<table>
<tr>
<td width="50%" valign="top">
<a href="docs/images/ask.png"><img src="docs/images/thumbs/ask.jpg" width="100%" alt="Claude에서 Codex에 질문하고 받은 답변"></a><br>
<strong>다른 AI에게 질문하기</strong><br>
Claude에서 Codex에게 묻거나 반대로 질문할 수 있고, 같은 주제에 Antigravity도 참여할 수 있습니다.
</td>
<td width="50%" valign="top">
<a href="docs/images/debate.png"><img src="docs/images/thumbs/debate.jpg" width="100%" alt="세 참가자의 합의점과 이견, 다음 단계"></a><br>
<strong>자동 토론</strong><br>
두세 명이 각자 답하고 여러 차례 토론하면 지정한 진행자가 합의점과 이견, 다음 단계를 정리하며, 인용은 문헌 검증 기능으로 확인할 수 있습니다.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/start.png"><img src="docs/images/thumbs/start.jpg" width="100%" alt="개요 화면에서 참가자와 진행자, 질의 횟수를 고르는 모습"></a><br>
<strong>패널에서 바로 시작</strong><br>
개요 화면에 질문을 적고 답할 멤버와 진행자, 질의 횟수를 고르면 바로 시작합니다. 자리마다 찬성, 반대, 중립 입장도 정할 수 있습니다.
</td>
<td width="50%" valign="top">
<a href="docs/images/live.png"><img src="docs/images/thumbs/live.jpg" width="100%" alt="진행 중인 토론에서 답변을 마친 멤버와 작성 중인 멤버"></a><br>
<strong>지켜보고, 멈추고, 이어서</strong><br>
기록 화면에서 누가 답변을 마쳤고 누가 작성 중인지 바로 보이고, 같은 차례의 답변을 나란히 놓고 볼 수 있습니다. 진행 중에 다음 라운드로 한마디를 전하고, 언제든 중지하거나 이번 차례까지만 마치고 정리할 수 있으며, 멈춘 토론은 끊긴 곳부터 이어집니다.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/topic-handoff.png"><img src="docs/images/thumbs/topic-handoff.jpg" width="100%" alt="주제 타임라인과 작업 인계 메뉴"></a><br>
<strong>주제별 인계와 결과 가져오기</strong><br>
주제에서 바로 이어서 물을 수 있습니다. 저장한 토론을 인계 문서로 편집해 넘기고, 결론과 변경된 파일, 미결 사항을 원래 주제로 가져옵니다.
</td>
<td width="50%" valign="top">
<a href="docs/images/hero-studio.png"><img src="docs/images/thumbs/hero-studio.jpg" width="100%" alt="원탁에 둘러앉은 봉제 인형 세 마리"></a><br>
<strong>3D 스튜디오</strong><br>
세 캐릭터가 실제 진행 상황에 맞춰 움직이며, 기록을 열면 대화 원문을 읽을 수 있습니다.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/views.png"><img src="docs/images/thumbs/views.jpg" width="100%" alt="개요, 흐름, 별자리, 타임라인"></a><br>
<strong>네 가지 데이터 보기</strong><br>
개요에서 활동이 많았던 날을 확인하고, ‘흐름’에서 질문의 경로를 따라가거나 ‘별자리’와 타임라인에서 토론을 찾습니다.
</td>
<td width="50%" valign="top">
<a href="docs/images/rhythm.png"><img src="docs/images/thumbs/rhythm.jpg" width="100%" alt="읽기 경로를 잇는 선과 진행자 표시, 결론 지점"></a><br>
<strong>리듬 트랙 재생</strong><br>
발언과 질의, 요약을 순서대로 재생하며 누가 누구의 답변을 몇 글자 읽었는지 확인합니다.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/widget.png"><img src="docs/images/thumbs/widget.jpg" width="100%" alt="상태와 사용 한도, 새 답변을 보여 주는 위젯"></a><br>
<strong>Windows 작업 표시줄 위젯</strong><br>
작업 표시줄이나 화면 가장자리에서 상태와 사용 한도, 새 답변을 보고 표시 방식과 위치, 자동 숨김을 설정합니다.
</td>
<td width="50%" valign="top">
<a href="docs/images/phone.png"><img src="docs/images/thumbs/phone.jpg" width="100%" alt="휴대폰에서 보는 진행 상황과 기록"></a><br>
<strong>휴대폰에서 읽기 전용으로 보기</strong><br>
직접 구성한 Tailscale 네트워크로 휴대폰에서 토론 진행 상황과 기록, 결론을 읽을 수 있습니다.
</td>
</tr>
</table>

## 스튜디오 시연

![원탁에서 종이를 주고받는 세 캐릭터](docs/images/demo.gif)

캐릭터의 움직임과 종이를 주고받는 동작은 실제 토론 진행 상황을 반영합니다. 화면에 나온 주제와 데이터는 시연용으로 만든 가상 사례입니다.

## 세 단계로 시작하기

1. **다운로드** · [Releases](https://github.com/Francis-Zxp/Roundbench/releases/latest)에서 `Roundbench-v4.13.0-windows.zip`을 받으세요. GitHub가 자동으로 만든 Source code 압축 파일은 건너뛰세요. 별도 제공되는 `.sha256.txt`로 무결성을 확인할 수 있습니다.
2. **설치** · 계속 사용할 쓰기 가능한 폴더에 압축을 모두 풀고 `安装.cmd`를 두 번 클릭하세요. 변경 목록을 확인하고 진행하세요. Claude 데스크톱 채팅을 사용하려면 **5/7**단계에서 **Y**를 선택하세요. 설치 후 안내에 나온 앱을 완전히 종료한 뒤 다시 여세요.
3. **첫 질문** · Codex CLI를 설치하고 로그인한 뒤 단독으로 답할 수 있는지 확인하세요. Claude에서 “이 방법에서 놓친 점이 있는지 Codex에 물어봐 줘.”라고 요청하세요.

압축을 푼 폴더에서 `pwsh -File .\安装.ps1`로 설치해도 됩니다. Claude가 답변할 때만 별도의 구독 계정 로그인이 필요합니다. 나중에 같은 폴더에서 `python -X utf8 .\council.py claude-login`을 실행하면 브라우저가 열리고 로그인 정보는 `.claude-council`에 따로 저장됩니다.

## 시스템 요구 사항

- **Windows 10 / 11**과 최신 브라우저가 필요합니다. 앱 창은 Edge를 우선 사용하고 없으면 기본 브라우저를 사용합니다. 3D 스튜디오에는 WebGL이 필요합니다.
- **Python 3.9 이상**을 설치하고 PATH에서 `python`을 실행할 수 있게 하세요. 3.11 이상을 권장합니다. 핵심 기능, MCP 서버, Windows 네이티브 위젯은 표준 라이브러리로 작동하므로 별도 pip 패키지나 Qt, Node가 필요 없습니다.
- **PowerShell**은 설치에 사용합니다. PowerShell 7(`pwsh`)을 우선 사용하고 없으면 Windows PowerShell 5.1을 사용합니다. 둘 다 없으면 안내에 따라 `winget install Microsoft.PowerShell`을 실행한 뒤 다시 시도하세요.
- **Claude**에서 질문하려면 Claude Code를 설치하거나 Claude Desktop을 설치하고 5단계에서 채팅 기능을 켜세요. Claude의 답변을 받으려면 Claude CLI와 전용 로그인이 필요합니다.
- **Codex**의 답변을 받거나 터미널로 작업을 넘기려면 로그인된 Codex CLI가 필요합니다. MCP 호스트에서 `codex` 명령을 찾을 수 있어야 합니다. Codex가 감지되면 설치 프로그램은 `tomllib`(Python 3.11 이상 내장), 기존 `tomli` 또는 pip 내장 TOML 파서를 사용합니다. 자동 다운로드는 하지 않습니다.
- **선택 사항** · Gemini 기능에는 Antigravity 데스크톱 앱과 본인의 Google 로그인이 필요합니다. 휴대폰에서 원격으로 볼 때만 컴퓨터와 휴대폰 양쪽에 Tailscale을 직접 설치하고 로그인한 뒤 활성화하세요.

## 데이터와 개인정보

- **로컬 저장** · 토론 기록은 기본적으로 설치 폴더의 `会商记录/`과 `话题/`에 저장됩니다. 사용 한도 조회, 세션 소속 확인, 작업 인계에는 각 클라이언트의 로컬 상태나 기록을 사용합니다. Claude 전용 로그인은 평소 쓰는 설정과 분리됩니다.
- **공유 범위** · 기존 구독을 사용하며 질문과 첨부 자료는 선택한 서비스로 전송됩니다. 같은 주제의 참가자들은 앞선 문답을 공유하므로 보내기 전에 내용을 확인하세요. 기본으로 포함되는 브랜치와 변경 요약 등 프로젝트 정보를 빼려면 `config.json`에서 `project_context`를 `false`로 설정하세요.
- **외부 연결** · 중계 서비스(relay)는 직접 켠 경우에만 사용량에 따라 과금되며 모델과 추론 강도를 지정해야 합니다. 문헌 검증 시 OpenAlex에 요청을 보내고, 거기에 없는 DOI는 doi.org에서 한 번 더 확인합니다. 휴대폰 조회는 직접 설정하고 켠 뒤에만 가능합니다. 실행 데이터, 설정, 원격 접속 암호는 공개하지 마세요.

## 사용 전 주의 사항

> [!WARNING]
> **Antigravity를 사용하기 전에 계정 정지 위험을 확인하세요.**
>
> Antigravity는 데스크톱 앱의 내부 로컬 인터페이스를 사용합니다. Agent HUD README는 Google 지원팀이 제3자 앱의 사용을 허용하지 않는다고 안내했으며 약관 위반 시 이용이 정지될 수 있다고 전합니다. [해당 issue 댓글](https://github.com/google-antigravity/antigravity-cli/issues/2053#issuecomment-7276575602)과 [Google 약관](https://antigravity.google/terms)을 읽고 사용 여부를 결정하세요. 이 내용은 해당 문서를 인용한 것으로, 인터페이스와 정책은 바뀔 수 있습니다.

Antigravity 없이도 Claude와 Codex 기능을 사용할 수 있습니다. 자동 토론은 모델을 여러 번 호출해 각 서비스의 사용 한도를 소모합니다. 결론이 틀릴 수 있으므로 사실과 인용은 직접 확인하세요.

<details>
<summary><strong>Muse에 작업 넘기기</strong></summary>

Muse 데스크톱 앱에는 다른 프로그램이 호출할 수 있는 인터페이스가 없어 질문이나 토론에는 참여할 수 없습니다. 작업을 넘기고 결과를 가져올 수만 있습니다.

1. 주제에서 다른 AI로 계속하기를 선택하고 Muse를 고릅니다. 라운드벤치가 작업과 이전 내용을 복사하고 Muse를 엽니다.
2. Muse에 붙여 넣고 보냅니다.
3. Muse가 정해진 파일에 답변을 쓰면 라운드벤치가 원래 주제로 가져옵니다. 파일을 쓸 수 없으면 답변을 주제에 직접 붙여 넣으세요.

기다리는 동안 작업실, 리듬 트랙, 타임라인, 작업 표시줄 위젯에 Muse가 표시되며, 한 시간이 지나도 결과가 없으면 아직 가져오지 못했다고 표시합니다. Meta의 Muse 데스크톱 앱이 필요합니다. 넘긴 내용은 Meta로 전송되며 Meta 약관에 따라 처리됩니다.

</details>

<details>
<summary><strong>자주 묻는 질문</strong></summary>

**세 가지 AI를 모두 설치해야 하나요?** 필요한 AI만 각 클라이언트에서 정상 작동하는지 확인하세요. 양자 토론에서는 참가자와 진행자를 지정할 수 있습니다.

**독립적인 의견을 들으려면 어떻게 하나요?** 주제 이름을 생략하거나 주제를 따로 만드세요. 저장한 토론은 Claude, Codex, Antigravity로 넘길 수 있습니다. Claude로 넘기면 새 대화에 초안이 열리므로 확인한 후 직접 보내세요.

**설치 후 Claude에서 도구가 보이지 않아요.** 등록한 앱을 완전히 종료한 뒤 다시 여세요. Claude Desktop 채팅은 Claude Code와 별도로 등록하므로 설치 5단계에서 **Y**를 선택해야 합니다.

**Claude 로그인 확인이 보류 중이어도 Codex에 물어볼 수 있나요?** 네. Codex CLI가 정상 작동하면 Claude Desktop 채팅에서 질문할 수 있습니다. 전용 로그인은 Claude가 답할 때만 필요합니다.

**Antigravity는 언제 시작되나요?** 질문, 토론, 진행, 인계에 필요할 때 자동으로 실행하고 기본적으로 최대 90초까지 기다립니다. 설정에서 자동 실행을 끌 수 있습니다. 상태나 사용 한도만 새로 고칠 때는 실행되지 않습니다. 열리지 않으면 설치와 로그인, 자동 실행 설정을 확인하세요.

**진행 중인 회의는 어떻게 멈추나요?** 개요나 기록 화면에서 **중지**를 누르세요. 이미 끝난 답변은 그대로 남습니다. **여기서 마무리**를 누르면 이번 차례를 마친 뒤 정리합니다. Antigravity에는 도중에 멈추는 기능이 없어 자체 창에서 해당 답변을 끝까지 작성하며, 그 결과는 가져오지 않습니다.

**위젯이 보이지 않아요.** 기본값은 토론 중에만 표시하는 방식입니다. 설정에서 항상 표시하도록 바꿀 수 있습니다.

**언어를 바꿀 수 있나요?** 패널과 스튜디오, 위젯은 중국어, 영어, 한국어를 지원합니다. 배포판은 로컬 글꼴을 사용하며 한국어는 Windows의 맑은 고딕(Malgun Gothic)으로 대체할 수 있습니다.

<a href="docs/images/languages.png"><img src="docs/images/thumbs/languages.jpg" width="100%" alt="중국어, 영어, 한국어 설정 화면"></a>

**설치 프로그램은 무엇을 변경하나요?** 총 7단계로 Claude와 Codex 스킬을 각각 설치하고 두 클라이언트(Claude Code와 Codex)에 MCP를 등록합니다. 이어서 선택에 따라 Claude Desktop을 연결하고 사용자 PATH를 설정한 뒤 Claude 전용 로그인을 확인합니다. 변경 전 백업은 `%LOCALAPPDATA%\AI-Council-Backups`에 보관합니다. Claude나 Codex 명령이 없으면 경고 후 해당 MCP 등록을 건너뜁니다. 클라이언트를 대신 설치하지 않으므로 설치를 마친 뒤에도 각 앱이 직접 답할 수 있는지 확인하세요.

**폴더를 옮기거나 업그레이드하려면 어떻게 하나요?** 폴더 이름은 `Roundbench`로 해도 됩니다. 폴더를 옮기거나 컴퓨터를 바꾸면 설치 프로그램을 다시 실행하세요. 업그레이드 전에는 토론이 끝날 때까지 기다린 뒤 위젯과 등록한 앱을 종료하고 데이터를 백업하세요.

**어떻게 제거하나요?** 먼저 설치 폴더에서 아래 명령을 실행한 뒤 폴더를 삭제하세요.

```powershell
claude mcp remove ai-council -s user
codex mcp remove ai-council
python -X utf8 council.py shortcut --remove
python -X utf8 council.py taskbar --mode off
```

나머지는 직접 정리하세요. 스킬 폴더 `~\.claude\skills\ai-council`과 `~\.codex\skills\ai-council`, Claude Desktop 설정의 `ai-council` 항목, 사용자 PATH에 추가한 설치 폴더, 설정 백업 `%LOCALAPPDATA%\AI-Council-Backups`, Claude 전용 로그인 `~\.claude-council`입니다. 회의 기록은 설치 폴더에 저장되므로 보관하려면 먼저 복사해 두세요.

</details>

<details>
<summary><strong>명령줄과 기록</strong></summary>

```powershell
council ask codex "장난감 자동차 조립 목록을 검토해 줘" --thread toy-demo
council ask gemini "앞선 답변을 보고 더 확인할 점을 알려 줘" --thread toy-demo
council debate "장난감 자동차 설계 두 가지 비교" --a codex --b claude --moderator codex --stances a=pro,b=con
# 번호는 시작할 때와 기록 화면에 표시됩니다
council note <번호> "예산은 한 대만 만들 수 있습니다"
council stop <번호>
council wrapup <번호>
council resume <번호>
council panel --file --no-open
```

같은 주제의 질문은 제출 순서대로 처리합니다. 새 주제의 파일명에는 식별용 지문이 들어갑니다. 문답은 Markdown에, 세션과 각 대화 차례는 JSON에 저장합니다. `call.log`에는 호출 상태와 제공되는 사용량 수치가 기록됩니다. 실행 로그는 공개하지 마세요.

저장소 설정에서 개별 기록을 삭제하기 전에 대상을 미리 볼 수 있습니다. 기본적으로 휴지통으로 이동합니다. 선택 사항인 PATH 등록을 하면 설치 폴더가 사용자 PATH 맨 앞에 추가되고 새로 연 터미널부터 적용됩니다.

</details>

<details>
<summary><strong>다른 도구와의 차이점</strong></summary>

두 프로젝트의 README를 기준으로 정리했습니다. 최신 기능은 [Agent HUD 문서](https://github.com/jazzenchen/agent-hud-open#readme)를 참고하세요.

| 용도 | Roundbench | Agent HUD |
| --- | --- | --- |
| 일상 업무 | 상호 질문, 자동 토론, 진행자 요약 | 여러 에이전트의 세션, 활동, 사용 한도 확인 |
| 작업 이어가기 | 주제 타임라인, 인계 문서 편집, 결과 가져오기 | 세션 확인, 작업 창 복귀, 지원하는 에이전트에 메시지 보내기 |
| 시각화 | 3D 스튜디오, 리듬 트랙, 토론 기록, Windows 위젯 | HUD 상태 패널, 토큰 통계, 세션 상세 정보 |
| 휴대폰 | 직접 설정한 Tailscale로 토론을 읽기 전용으로 확인 | Agent HUD Remote로 iPhone과 Apple Watch에서 상태 확인 및 요금제에 따른 원격 상호 작용 |

여러 AI가 한 문제를 토론하고 작업을 이어가게 하려면 Roundbench를, 여러 도구의 활동과 사용량을 한곳에서 살펴보려면 Agent HUD를 검토할 수 있습니다. 두 도구를 함께 사용해도 됩니다.

</details>

<details>
<summary><strong>개발과 테스트</strong></summary>

위젯은 Win32와 GDI+로 그립니다. Windows 11의 둥근 모서리와 투명 효과는 시스템 지원 여부에 따라 적용합니다. Windows 10 이전 버전은 검증하지 않았습니다. `pywin32`는 바로 가기의 작업 표시줄 식별 속성 설정에, `psutil`은 프로세스 검색에 도움이 됩니다. 둘 다 없어도 시스템 기능으로 대체합니다.

저장소 폴더에서 Python 3.11 이상과 pytest, 최신 Node로 다음 명령을 실행하세요. 이 릴리스에서는 Node 24를 사용했습니다.

```powershell
python -X utf8 -m pytest -q -p no:cacheprovider tests
node tests/panel_sync.cjs
```

기본 테스트는 임시 데이터, 모의 어댑터, 테스트가 직접 시작한 루프백 서비스를 사용합니다. 실제 클라이언트와 창을 사용하는 통합 테스트는 기본적으로 건너뜁니다. 공개 테스트용 문답과 프로젝트 이름, 재생 기록은 모두 가상 사례입니다. 개발 도구는 사용자용 ZIP에서 제외하지만 기존 진행 창이 호출하는 `watch.ps1`은 포함합니다.

개발용 미리 보기 `设计预览.py`는 기본적으로 같은 폴더의 `_测试记录/`에서 샘플을 읽습니다. `COUNCIL_LIVE_HOME`으로 별도 샘플 폴더를 지정할 수 있습니다. 과거 기록 재생 비교에는 저장소에 존재하는 기준 커밋이 필요합니다. 기본값인 `HEAD`는 같은 버전끼리 비교하므로 성능 향상의 근거로 쓸 수 없습니다.

</details>

## 감사의 말과 제3자 고지

three.js, D3, LobeHub Icons와 로컬 AI 클라이언트를 만든 팀에 감사드립니다. 작업 표시줄 위젯은 Agent HUD의 간결한 표시 모드를 참고했습니다. 라이브러리 라이선스 전문, 자료 출처와 상표 안내는 [제3자 고지](THIRD_PARTY_NOTICES.md)와 [자료 출처 및 사용 허가](面板素材/来源与授权.txt)를 참고하세요. 프로젝트 자체의 오픈소스 라이선스는 제공하지 않습니다. 포함된 제3자 구성 요소에는 각각의 라이선스가 적용됩니다.
