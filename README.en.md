<div align="center">

<img src="docs/images/banner-en.png" alt="Roundbench brings Claude, Codex and Gemini to the same table" width="100%">

<p>
<a href="https://github.com/Francis-Zxp/Roundbench/releases/latest"><img src="docs/images/btn-download-en.png" height="46" alt="Download for Windows"></a>&nbsp;&nbsp;<a href="#get-started-in-three-steps"><img src="docs/images/btn-start-en.png" height="46" alt="Get started in three steps"></a>
</p>

[简体中文](README.md) · **English** · [한국어](README.ko.md) · [Changelog](更新日志.md)

[![Latest release](https://img.shields.io/github/v/release/Francis-Zxp/Roundbench?color=ff7a45&label=release&style=flat-square)](https://github.com/Francis-Zxp/Roundbench/releases/latest)
[![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%2F%2011-3478c8?labelColor=454550&style=flat-square)](#requirements)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-39856b?labelColor=454550&style=flat-square)](#requirements)
[![Free](https://img.shields.io/badge/price-free-ff7a45?style=flat-square)](#requirements)
[![Works with Claude Code, Codex, Antigravity](https://img.shields.io/badge/works%20with-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Antigravity-8b7cf6?style=flat-square)](#requirements)

</div>

Copying replies between AI windows makes you the messenger. Roundbench lets Claude, Codex and Antigravity (Gemini) debate on your PC. Each topic keeps the exchange and the outcome together. You decide what to ask, who takes over and what to verify.

## Features

<table>
<tr>
<td width="50%" valign="top">
<a href="docs/images/ask.png"><img src="docs/images/thumbs/ask.jpg" width="100%" alt="A question from Claude and a reply from Codex"></a><br>
<strong>Ask another member</strong><br>
Ask Codex from Claude, try the reverse, or bring Antigravity into the same topic.
</td>
<td width="50%" valign="top">
<a href="docs/images/debate.png"><img src="docs/images/thumbs/debate.jpg" width="100%" alt="Agreements, disagreements and next steps from a three-member debate"></a><br>
<strong>Run a debate</strong><br>
Choose a moderator to sum up agreements, differences and next steps after two or three members answer independently and debate over several rounds, with optional citation checks.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/start.png"><img src="docs/images/thumbs/start.jpg" width="100%" alt="Choosing members, a moderator and the number of rounds in the overview"></a><br>
<strong>Start one from the panel</strong><br>
Type a question in the overview, choose who answers, who moderates and how many rounds, then start. You can also give each seat a side: for, against or neutral.
</td>
<td width="50%" valign="top">
<a href="docs/images/live.png"><img src="docs/images/thumbs/live.jpg" width="100%" alt="A debate in progress, showing who has finished and who is writing"></a><br>
<strong>Watch it, stop it, continue it</strong><br>
The record shows who has finished and who is still writing, and puts the answers of a round side by side. Send a note to the next round while the debate runs, stop at any time, or wrap up after the current round. A stopped or interrupted debate continues from where it broke off.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/topic-handoff.png"><img src="docs/images/thumbs/topic-handoff.jpg" width="100%" alt="Topic timeline with the handoff control"></a><br>
<strong>Hand off a topic</strong><br>
Ask a follow-up right in the topic. Or edit a brief from a saved discussion, hand it over and bring conclusions, changed files and open questions back to the timeline.
</td>
<td width="50%" valign="top">
<a href="docs/images/hero-studio.png"><img src="docs/images/thumbs/hero-studio.jpg" width="100%" alt="Three plush characters at the round table"></a><br>
<strong>3D studio</strong><br>
Watch the three characters follow real progress and open the record to read the original exchange.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/views.png"><img src="docs/images/thumbs/views.jpg" width="100%" alt="Overview, flow diagram, star map and timeline"></a><br>
<strong>Explore four views</strong><br>
Spot busy days in the overview, trace questions through the flow diagram and find discussions on the star map or timeline.
</td>
<td width="50%" valign="top">
<a href="docs/images/rhythm.png"><img src="docs/images/thumbs/rhythm.jpg" width="100%" alt="Reading links, moderator marker and conclusion node"></a><br>
<strong>Replay the rhythm track</strong><br>
Follow statements, challenges and the summary to see who read whose reply and how many characters they read.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="docs/images/widget.png"><img src="docs/images/thumbs/widget.jpg" width="100%" alt="Compact views of status, quotas and replies"></a><br>
<strong>Windows widget</strong><br>
See activity, quotas and new replies on the taskbar or screen edge, with adjustable placement, visibility and auto-hide.
</td>
<td width="50%" valign="top">
<a href="docs/images/phone.png"><img src="docs/images/thumbs/phone.jpg" width="100%" alt="Mobile views of progress and saved discussions"></a><br>
<strong>Read-only phone view</strong><br>
Check progress, records and conclusions from your phone over your own Tailscale network.
</td>
</tr>
</table>

## The studio in action

![The three members pass papers around the table](docs/images/demo.gif)

The characters move and pass papers in response to actual discussion progress. The example topics and data are fictional.

## Get started in three steps

1. **Download** `Roundbench-v4.13.0-windows.zip` from [Releases](https://github.com/Francis-Zxp/Roundbench/releases/latest). Skip GitHub’s automatic Source code archives. Use the separate `.sha256.txt` file to verify the download.
2. **Extract** everything to a permanent writable folder and double-click `安装.cmd`. Review the proposed changes before confirming. For Claude Desktop chat, choose **Y** at step **5/7** (“Enable for desktop chat”). Fully quit and reopen the listed clients.
3. **Ask a question.** Check that Codex CLI is installed, signed in and able to answer on its own. In Claude, say “Ask Codex what this method might miss.”

You can also install from the extracted folder with `pwsh -File .\安装.ps1`. Only replies from Claude require a separate subscription sign-in. Run `python -X utf8 .\council.py claude-login` there when needed. It opens a browser and stores the login in `.claude-council`.

## Requirements

- **Windows 10 / 11** and a modern browser for the panel. App windows use Edge when available, then the default browser. The 3D studio needs WebGL.
- **Python 3.9+** with `python` on PATH, preferably 3.11+. The core, MCP server and native widget use the standard library. No additional pip packages, Qt or Node are required at runtime.
- **PowerShell** for installation. The launcher tries PowerShell 7 (`pwsh`), then Windows PowerShell 5.1. If neither is available, follow the prompt to run `winget install Microsoft.PowerShell` and retry.
- **Claude.** Start from Claude Code with that client installed, or enable step 5 for Claude Desktop chat. Replies from Claude also need Claude CLI and the separate login.
- **Codex.** Replies and terminal handoffs need a signed-in Codex CLI. As an MCP host, Codex must be able to find `codex`. When it detects Codex, the installer needs `tomllib` (included in Python 3.11+), an existing `tomli` or pip’s bundled TOML parser. It downloads no dependencies.
- **Optional connections.** Gemini features need the Antigravity desktop app and your Google sign-in. Only remote phone access requires you to install, sign in to and enable Tailscale on both devices.

## Data and privacy

- **Local storage.** Records default to `会商记录/` and `话题/` in the installation folder. Quotas, session attribution and handoffs rely on local client state or records. Your regular Claude setup stays separate.
- **What gets shared.** Roundbench uses your existing subscriptions. The selected services receive questions and attachments. Members share earlier exchanges in a topic. Check the content before sending. To omit project context such as branch and change summaries, set `project_context` to `false` in `config.json`.
- **Other connections.** Relay access is metered and requires explicit opt-in, a model and a reasoning effort level. Reference checks query OpenAlex, then doi.org when a DOI is not found there. Phone access requires your own setup and activation. Keep runtime data, configuration and remote access credentials private.

## Notes before use

> [!WARNING]
> **Review the account risk before using Antigravity.**
>
> Roundbench communicates with Antigravity through the desktop app's internal local interface. Agent HUD's README reports that Google support said third-party applications should not call this interface, and that Google's terms allow suspension of Antigravity access for violations. See the [referenced Google issue comment](https://github.com/google-antigravity/antigravity-cli/issues/2053#issuecomment-7276575602) and [terms](https://antigravity.google/terms). This is an attribution to the reference document used for this release; interfaces and policies can change.

You decide whether to use Antigravity. Claude and Codex work without it. Debates make multiple calls and consume provider quotas. Conclusions can be wrong, so check the facts and references yourself.

<details>
<summary><strong>Hand work to Muse</strong></summary>

The Muse desktop app has no interface for other programs, so it cannot be asked questions or join debates. You can hand work to it and bring the result back.

1. In a topic, choose to continue with another AI and pick Muse. Roundbench copies the task and its context, then opens Muse.
2. Paste and send it in Muse.
3. Muse writes its answer to an agreed file, and Roundbench brings it back to the topic. If Muse cannot write files, paste its answer into the topic yourself.

While you wait, Muse appears in the studio, the rhythm track, the timeline and the taskbar widget. After an hour without a result it is marked as not returned yet. This needs Meta's Muse desktop app. What you hand over is sent to Meta under Meta's terms.

</details>

<details>
<summary><strong>FAQ</strong></summary>

**Do I need all three providers?** No. Set up the members you need and confirm they work in their own clients. Select participants and a moderator for two-member debates.

**How do I get independent opinions?** Omit the topic or use separate topics. You can hand saved work to Claude, Codex or Antigravity. A Claude handoff opens a new chat draft for you to review and send.

**The tools do not appear after installation.** Quit and reopen the registered clients. Claude Desktop chat needs **Y** at step 5. Its registration is separate from Claude Code.

**Can I ask Codex with Claude sign-in unverified?** Yes, from Claude Desktop chat with a working Codex CLI. The separate Claude login is for replies from Claude.

**When does Antigravity start?** Questions, debates, moderation and handoffs can launch it and wait up to 90 seconds by default. You can disable automatic startup. Status and quota refreshes never launch it. If it fails to start, check installation, sign-in and the startup setting.

**How do I stop a session?** Choose **Stop** in the overview or the record. Finished answers are kept. **Wrap up** finishes the current round and then sums up. Antigravity has no way to stop midway, so it finishes that message in its own window and the result is not collected.

**Where is the widget?** By default it appears during active discussions. Choose always visible in Settings to keep it on screen.

**Can I switch languages?** The panel, studio and widget support Chinese, English and Korean. Release packages use local fonts, with Malgun Gothic as a Windows fallback for Korean.

<a href="docs/images/languages.png"><img src="docs/images/thumbs/languages.jpg" width="100%" alt="Settings in Chinese, English and Korean"></a>

**What does the installer change?** The seven steps install skills for Claude and Codex, register MCP for Claude Code and Codex, offer Claude Desktop integration and a user PATH update, then check the separate Claude login. Backups go to `%LOCALAPPDATA%\AI-Council-Backups`. Missing Claude or Codex commands cause a warning and skip that MCP registration. The installer does not install the clients. Completing the script does not verify that a provider can answer.

**Can I move the folder or upgrade?** The folder can be named `Roundbench`. Run the installer again after moving it or changing computers. Before upgrading, finish active discussions, quit the widget and registered clients, and back up your data.

**How do I uninstall?** Run these in the installation folder first, then delete the folder:

```powershell
claude mcp remove ai-council -s user
codex mcp remove ai-council
python -X utf8 council.py shortcut --remove
python -X utf8 council.py taskbar --mode off
```

Clear the rest yourself: the skill folders `~\.claude\skills\ai-council` and `~\.codex\skills\ai-council`, the `ai-council` entry in the Claude Desktop configuration, the installation folder in your user PATH, the configuration backups in `%LOCALAPPDATA%\AI-Council-Backups`, and the separate Claude login in `~\.claude-council`. Your discussions are stored in the installation folder, so copy them first if you want to keep them.

</details>

<details>
<summary><strong>Command line and records</strong></summary>

```powershell
council ask codex "Review a toy car assembly checklist" --thread toy-demo
council ask gemini "What should we check after the previous answer?" --thread toy-demo
council debate "Compare two toy car designs" --a codex --b claude --moderator codex --stances a=pro,b=con
# The id is shown when a session starts and in its record
council note <id> "The budget covers one car"
council stop <id>
council wrapup <id>
council resume <id>
council panel --file --no-open
```

Questions in a topic run in submission order. New topic filenames include a fingerprint, with Markdown for the discussion and JSON for sessions and turns. `call.log` records call status and available numeric usage. Do not publish runtime logs.

Preview individual deletions in Storage settings. Deleted records go to the Recycle Bin by default. The optional PATH step puts the folder first in the user PATH for new terminals.

</details>

<details>
<summary><strong>How it compares</strong></summary>

This comparison follows the two projects' READMEs. See [Agent HUD's documentation](https://github.com/jazzenchen/agent-hud-open#readme) for its current behavior.

| Focus | Roundbench | Agent HUD |
| --- | --- | --- |
| Daily work | Questions between members, automatic debates and moderator summaries | An overview of multiple agents' sessions, activity and quotas |
| Continuing work | Topic timelines, editable handoff briefs and returning progress | Session inspection, jumping back to work and messages to supported agents |
| Visualization | A 3D studio, rhythm tracks, discussion records and a Windows widget | A HUD, token statistics and session details |
| Phone | Read-only discussions through self-configured Tailscale | Agent HUD Remote on iPhone / Apple Watch, with remote interactions under its plans |

Choose Roundbench when you want several AI tools to discuss a specific question and hand work over. Look at Agent HUD when you want a central view of activity and usage across tools. They can be used together.

</details>

<details>
<summary><strong>Development and tests</strong></summary>

The widget uses Win32 and GDI+. Windows 11 rounding and transparency depend on system support. Earlier Windows versions have not been verified. Optional `pywin32` helps set shortcut taskbar identity. Optional `psutil` helps process discovery. System fallbacks exist for both.

Run these commands from the repository with Python 3.11+, pytest and a modern Node installation. This release was tested with Node 24.

```powershell
python -X utf8 -m pytest -q -p no:cacheprovider tests
node tests/panel_sync.cjs
```

Default tests use temporary data, fake adapters and their own loopback services. Real-client and window integration tests are skipped by default. Public fixtures contain fictional questions, answers, project names and replay traces. Developer tools are excluded from the user ZIP. `watch.ps1` remains because the product's legacy progress window invokes it.

The developer preview `设计预览.py` reads `_测试记录/` under its own folder by default. `COUNCIL_LIVE_HOME` can point to separate sample data. Replay comparisons need a baseline revision present in this repository. The default `HEAD` is a same-version comparison and cannot establish a performance gain.

</details>

## Credits and third-party notices

Thanks to three.js, D3, LobeHub Icons and the teams building the local AI clients. The widget takes inspiration from Agent HUD's compact mode. Full bundled library licenses, asset provenance and trademark notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and the [asset notes](面板素材/来源与授权.txt). No project-level open-source license is supplied. Bundled third-party components retain their own licenses.
