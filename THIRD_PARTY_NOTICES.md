# 第三方声明 / Third-party notices

本文件说明随 Roundbench v4.11.2 公开包分发的第三方组件。各组件保留原许可；本文件不授予 Roundbench 自身的开源许可。
This file covers third-party components bundled with Roundbench v4.11.2. Their licenses remain in force. It does not grant a license to Roundbench itself.

| 组件 / Component | 包内位置 / Location | 版本 / Version | 许可 / License |
| --- | --- | --- | --- |
| three.js 及附加模块 / and addons | `面板素材/vendor/three/` | r185.1（源码素材说明所记 / recorded by source asset notes） | MIT |
| D3 | `面板素材/vendor/d3/` | 7.9.2（素材说明所记 / recorded by source asset notes） | ISC |
| LobeHub Icons | `面板素材/vendor/icons/`，`面板素材/任务栏/品牌-*.png` | `@lobehub/icons-static-svg` 1.106.0 | MIT；商标权另计 / trademarks remain separate |

版本按标签内的素材说明与许可文件记录，未联网核对。许可原件同时保留在各 vendor 目录，下文逐字附录。
Versions follow the archived source notes and license files, without an online lookup. Original license files are retained in the vendor directories and reproduced below.

## 字体 / Fonts

公开仓库和用户 ZIP 不附带字体文件。原始标签的三份 KoPub World Dotum WOFF 没有附完整再分发许可，已从公开分发中移除。界面仅使用本机已安装的 Segoe UI、Noto / Source Han、KoPub、Malgun Gothic 等字体及系统回退；Roundbench 不下载或再分发这些字体。本机字体仍受各自许可约束。

No font binaries are included in the public repository or user ZIP. Three KoPub World Dotum WOFF files from the original tag lacked a complete redistribution license and were removed. The interface uses locally installed fonts and system fallbacks; Roundbench does not download or redistribute them. Their respective licenses apply to fonts on your system.

## 自有素材与参考 / Project artwork and references

标志、程序化 3D 工作室、小家伙模型及其 PNG 渲染，由项目制作；原始素材说明记录了生成式 AI 参与设计参考。LobeHub 品牌图标单独按上表说明。没有打包第三方音乐或影片素材。任务栏小窗的交互参考 Agent HUD 的简洁模式；未随包分发 Agent HUD 代码。详细来源见 [素材说明](面板素材/来源与授权.txt)。

The project supplies its logo, procedural studio, character models and rendered PNGs. Source notes describe generative AI assistance for design references. LobeHub brand icons are listed separately above. No third-party music or footage is bundled. The widget's interaction takes inspiration from Agent HUD's compact mode; Agent HUD code is not bundled. See the [asset notes](面板素材/来源与授权.txt).

## 商标 / Trademarks

Claude、Claude Code 及其标志归 Anthropic 所有；Codex、OpenAI 及其标志归 OpenAI 所有；Gemini、Antigravity、Google 及其标志归 Google 所有。其它产品名称和标志归各自权利人所有。这里仅用于说明兼容对象与成员身份，不表示相关公司认可、赞助或与 Roundbench 有关联。

Claude, Claude Code and their marks belong to Anthropic; Codex, OpenAI and their marks belong to OpenAI; Gemini, Antigravity, Google and their marks belong to Google. Other names and marks belong to their respective owners. Use identifies compatible tools and participants and does not imply endorsement, sponsorship or affiliation.

## three.js — MIT

```text
The MIT License

Copyright © 2010-2026 three.js authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## D3 — ISC

```text
Copyright 2010-2026 Mike Bostock

Permission to use, copy, modify, and/or distribute this software for any purpose
with or without fee is hereby granted, provided that the above copyright notice
and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND
FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS
OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER
TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF
THIS SOFTWARE.
```

## LobeHub Icons — MIT

```text
These SVG icons come from @lobehub/icons-static-svg 1.106.0
https://github.com/lobehub/lobe-icons — license: MIT (as declared in the package's package.json), author: LobeHub.

MIT License

Copyright (c) LobeHub

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

The brand marks themselves (Claude, OpenAI/Codex, Antigravity, Gemini) are trademarks of their respective owners;
白宫 only uses them to label whose quota is shown.
```
