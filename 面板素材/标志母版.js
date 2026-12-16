// 白宫 v4 · 四个标志方向（SVG 生成器，第 2 版）。viewBox 统一 0 0 512 512。
// full(opts) 是大图；small(px) 是给 16–32px 重新对齐像素的简化版。
export const BRAND = {
  claude: '#DA7756', codex: '#3D8BFF', ag: '#5FB37A', ink: '#141A2E', paper: '#F6F4EF',
  claudeL: '#F47A4C', codexL: '#3B8CFF', agL: '#3FD08A',   // 发光版：亮一些才能叠出白
};
let uid = 0;
const id = (p) => `${p}${++uid}`;
const arch = (cx, hw, top, bottom) => `M${cx - hw} ${bottom}V${top + hw}A${hw} ${hw} 0 0 1 ${cx + hw} ${top + hw}V${bottom}Z`;

/* ───────────── 方向一 · 白光 ─────────────
   三道光拱（Claude 橙 / Antigravity 绿 / Codex 蓝）错开叠加：两两重叠成黄、青，三方都重叠处是纯白——
   一扇尖拱形的白色宫门，门里的光洒在地上。 */
export function lightGate({ tile = true, glow = true, spill = true, geo } = {}) {
  const g = id('lg');
  const G = geo || { hw: 80, d: 50, top: 98, topB: 82, bottom: 398 };
  const A = arch(256 - G.d, G.hw, G.top, G.bottom), B = arch(256, G.hw, G.topB, G.bottom), C = arch(256 + G.d, G.hw, G.top, G.bottom);
  const doorL = 256 + G.d - G.hw, doorR = 256 - G.d + G.hw;   // 白门底边
  const fade = (c) => `<stop offset="0" stop-color="${c}"/><stop offset=".72" stop-color="${c}"/><stop offset="1" stop-color="${c}" stop-opacity=".78"/>`;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<defs>
  <linearGradient id="${g}bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1E2447"/><stop offset=".6" stop-color="#11152B"/><stop offset="1" stop-color="#0A0C18"/></linearGradient>
  <radialGradient id="${g}halo" cx="50%" cy="52%" r="46%"><stop offset="0" stop-color="#C9D4FF" stop-opacity=".22"/><stop offset=".6" stop-color="#C9D4FF" stop-opacity=".05"/><stop offset="1" stop-color="#C9D4FF" stop-opacity="0"/></radialGradient>
  <linearGradient id="${g}a" x1="0" y1="0" x2="0" y2="1">${fade(BRAND.claudeL)}</linearGradient>
  <linearGradient id="${g}b" x1="0" y1="0" x2="0" y2="1">${fade(BRAND.agL)}</linearGradient>
  <linearGradient id="${g}c" x1="0" y1="0" x2="0" y2="1">${fade(BRAND.codexL)}</linearGradient>
  <linearGradient id="${g}door" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#FFF8EE"/></linearGradient>
  <linearGradient id="${g}spill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFF6E8" stop-opacity=".38"/><stop offset="1" stop-color="#FFF6E8" stop-opacity="0"/></linearGradient>
  <linearGradient id="${g}sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity=".09"/><stop offset=".45" stop-color="#FFFFFF" stop-opacity="0"/></linearGradient>
  <filter id="${g}blur" filterUnits="userSpaceOnUse" x="0" y="0" width="512" height="512"><feGaussianBlur stdDeviation="16"/></filter>
  <clipPath id="${g}cA"><path d="${A}"/></clipPath><clipPath id="${g}cB"><path d="${B}"/></clipPath>
  <clipPath id="${g}tile"><rect width="512" height="512" rx="114"/></clipPath>
</defs>
<g clip-path="url(#${g}tile)">
${tile ? `<rect width="512" height="512" fill="url(#${g}bg)"/><rect width="512" height="512" fill="url(#${g}sheen)"/>
${glow ? `<rect width="512" height="512" fill="url(#${g}halo)"/>` : ''}` : ''}
${glow ? `<g filter="url(#${g}blur)" opacity=".55" style="isolation:isolate">
  <path d="${A}" fill="${BRAND.claudeL}" style="mix-blend-mode:screen"/><path d="${B}" fill="${BRAND.agL}" style="mix-blend-mode:screen"/><path d="${C}" fill="${BRAND.codexL}" style="mix-blend-mode:screen"/>
</g>` : ''}
<g style="isolation:isolate">
  <path d="${A}" fill="url(#${g}a)" style="mix-blend-mode:screen"/>
  <path d="${B}" fill="url(#${g}b)" style="mix-blend-mode:screen"/>
  <path d="${C}" fill="url(#${g}c)" style="mix-blend-mode:screen"/>
</g>
<g clip-path="url(#${g}cA)"><g clip-path="url(#${g}cB)"><path d="${C}" fill="url(#${g}door)"/></g></g>
${spill ? `<path d="M${doorL} ${G.bottom}H${doorR}L${doorR + 70} 512H${doorL - 70}Z" fill="url(#${g}spill)"/>` : ''}
</g>
</svg>`;
}
// 16/24/32px：边线落在整像素上（16 格坐标 × 32 = 512）
export function lightGateSmall(px) {
  const n = 16;
  const u = 32;
  const geo = { hw: 4 * u, d: 2 * u, top: 4 * u, topB: 3 * u, bottom: 13 * u };
  return lightGate({ glow: false, spill: false, geo }).replace('rx="114"', 'rx="112"');
}

/* ───────────── 方向二 · 三个小家伙 ─────────────
   一座白色的小房子（白宫），螃蟹、水母、玉兔挤在门口：你喜欢的三个角色直接成为品牌。 */
function crab(x, y, k = 1) {
  const g = id('cr');
  return `<g transform="translate(${x} ${y}) scale(${k})">
  <defs><radialGradient id="${g}" cx="38%" cy="28%" r="80%"><stop offset="0" stop-color="#F5A27F"/><stop offset=".55" stop-color="#DE7A57"/><stop offset="1" stop-color="#BF5F3E"/></radialGradient></defs>
  <ellipse cx="0" cy="47" rx="50" ry="7" fill="#3B2A22" opacity=".12"/>
  <rect x="-35" y="22" width="11" height="24" rx="5.5" fill="#B4573A"/><rect x="-17" y="26" width="11" height="20" rx="5.5" fill="#B4573A"/>
  <rect x="6" y="26" width="11" height="20" rx="5.5" fill="#B4573A"/><rect x="24" y="22" width="11" height="24" rx="5.5" fill="#B4573A"/>
  <rect x="-62" y="-6" width="26" height="17" rx="8.5" fill="#D06C4B"/><rect x="36" y="-6" width="26" height="17" rx="8.5" fill="#D06C4B"/>
  <rect x="-46" y="-38" width="92" height="70" rx="27" fill="url(#${g})"/>
  <ellipse cx="-22" cy="-26" rx="16" ry="6" fill="#fff" opacity=".22" transform="rotate(-12 -22 -26)"/>
  <ellipse cx="-15" cy="-8" rx="7.5" ry="11.5" fill="#1C1A22"/><ellipse cx="15" cy="-8" rx="7.5" ry="11.5" fill="#1C1A22"/>
  <circle cx="-12.5" cy="-12.5" r="3" fill="#fff"/><circle cx="17.5" cy="-12.5" r="3" fill="#fff"/>
  <ellipse cx="-29" cy="9" rx="8" ry="4.6" fill="#FF8D9D" opacity=".6"/><ellipse cx="29" cy="9" rx="8" ry="4.6" fill="#FF8D9D" opacity=".6"/>
</g>`;
}
function jelly(x, y, k = 1) {
  const g = id('jl');
  return `<g transform="translate(${x} ${y}) scale(${k})">
  <defs><radialGradient id="${g}" cx="40%" cy="25%" r="85%"><stop offset="0" stop-color="#8CC0FF"/><stop offset=".5" stop-color="#4A92FF"/><stop offset="1" stop-color="#2A6BE0"/></radialGradient></defs>
  ${[-28, -14, 0, 14, 28].map((t, i) => `<path d="M${t} 6c${i % 2 ? 8 : -8} 13 ${i % 2 ? -8 : 8} 25 0 ${38 + (i === 2 ? 6 : 0)}" fill="none" stroke="#6DA6FF" stroke-width="6.5" stroke-linecap="round"/>`).join('')}
  <path d="M-54 4C-54-40-27-62 0-62S54-40 54 4c0 7-6 10-11 6-5 7-13 7-18 0-5 7-13 7-18 0-5 7-13 7-18 0-5 7-13 7-18 0-5 4-11 1-11-6z" fill="url(#${g})"/>
  <path d="M-40-22C-36-44-20-53 0-54" fill="none" stroke="#fff" stroke-width="8" stroke-linecap="round" opacity=".38"/>
  <ellipse cx="-15" cy="-14" rx="7" ry="10.5" fill="#141828"/><ellipse cx="15" cy="-14" rx="7" ry="10.5" fill="#141828"/>
  <circle cx="-12.5" cy="-18.5" r="2.8" fill="#fff"/><circle cx="17.5" cy="-18.5" r="2.8" fill="#fff"/>
  <ellipse cx="-29" cy="-1" rx="7.5" ry="4.2" fill="#FF8DB4" opacity=".55"/><ellipse cx="29" cy="-1" rx="7.5" ry="4.2" fill="#FF8DB4" opacity=".55"/>
</g>`;
}
function rabbit(x, y, k = 1) {
  const g = id('rb');
  return `<g transform="translate(${x} ${y}) scale(${k})">
  <defs><radialGradient id="${g}" cx="38%" cy="25%" r="85%"><stop offset="0" stop-color="#9FDDB1"/><stop offset=".55" stop-color="#62B67D"/><stop offset="1" stop-color="#3F8E5A"/></radialGradient>
  <linearGradient id="${g}e" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFB8CC"/><stop offset=".5" stop-color="#C9B8FF"/><stop offset="1" stop-color="#9FDCFF"/></linearGradient></defs>
  <ellipse cx="0" cy="47" rx="46" ry="7" fill="#22382A" opacity=".12"/>
  <g transform="rotate(-13 -18 -36)"><ellipse cx="-18" cy="-64" rx="13" ry="34" fill="url(#${g})"/><ellipse cx="-18" cy="-61" rx="6" ry="23" fill="url(#${g}e)"/></g>
  <g transform="rotate(12 18 -36)"><ellipse cx="18" cy="-64" rx="13" ry="34" fill="url(#${g})"/><ellipse cx="18" cy="-61" rx="6" ry="23" fill="url(#${g}e)"/>
    <path d="M31 -80l3.5 8 8 3.5-8 3.5-3.5 8-3.5-8-8-3.5 8-3.5z" fill="#FFD54A" stroke="#E8A800" stroke-width="1.5" stroke-linejoin="round"/></g>
  <path d="M-46 14c0-36 21-56 46-56s46 20 46 56c0 23-19 34-46 34S-46 37-46 14z" fill="url(#${g})"/>
  <ellipse cx="0" cy="23" rx="25" ry="20" fill="#E4F6EA" opacity=".92"/>
  <ellipse cx="-16" cy="-6" rx="7" ry="10.5" fill="#16211B"/><ellipse cx="16" cy="-6" rx="7" ry="10.5" fill="#16211B"/>
  <circle cx="-13.5" cy="-10.5" r="2.8" fill="#fff"/><circle cx="18.5" cy="-10.5" r="2.8" fill="#fff"/>
  <path d="M-4.5 6h9l-4.5 4.6z" fill="#F08AA6"/>
  <ellipse cx="-29" cy="9" rx="7.5" ry="4.2" fill="#FF8DA0" opacity=".5"/><ellipse cx="29" cy="9" rx="7.5" ry="4.2" fill="#FF8DA0" opacity=".5"/>
</g>`;
}
export function trio({ tile = true } = {}) {
  const g = id('tr');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<defs>
  <linearGradient id="${g}bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F4EDE2"/><stop offset="1" stop-color="#EADFCF"/></linearGradient>
  <linearGradient id="${g}h" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#F6F3EE"/></linearGradient>
  <filter id="${g}sh" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#6B4E2E" flood-opacity=".18"/></filter>
  <clipPath id="${g}t"><rect width="512" height="512" rx="114"/></clipPath>
</defs>
<g clip-path="url(#${g}t)">
${tile ? `<rect width="512" height="512" fill="url(#${g}bg)"/>` : ''}
<path d="M118 238L256 112L394 238V392C394 404 386 412 374 412H138C126 412 118 404 118 392Z" fill="url(#${g}h)" filter="url(#${g}sh)"/>
<path d="M104 246L256 106L408 246" fill="none" stroke="${BRAND.ink}" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/>
${jelly(256, 262, 0.98)}
${crab(166, 382, 1.04)}
${rabbit(348, 382, 1.04)}
</g>
</svg>`;
}
export function trioSmall(px) {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
<rect width="16" height="16" rx="3.5" fill="#F1E8DB"/>
<path d="M3.2 7.4L8 3.2L12.8 7.4V13H3.2Z" fill="#fff"/>
<path d="M2.6 7.6L8 2.8L13.4 7.6" fill="none" stroke="${BRAND.ink}" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M6.3 9.6C6.3 7.6 7 6.6 8 6.6s1.7 1 1.7 3z" fill="${BRAND.codex}"/>
<rect x="2.4" y="10.2" width="4.4" height="3.4" rx="1.3" fill="${BRAND.claude}"/>
<path d="M9.4 13.6c0-2 .7-3.2 2.1-3.2s2.1 1.2 2.1 3.2z" fill="${BRAND.ag}"/>
<rect x="10.2" y="8.4" width=".9" height="2.4" rx=".45" fill="${BRAND.ag}"/><rect x="11.9" y="8.4" width=".9" height="2.4" rx=".45" fill="${BRAND.ag}"/>
</svg>`;
}

/* ───────────── 方向三 · 汇流 ─────────────
   三股彩色流线从左边流进来，在中间汇成一股白光流出去——和"流向图"同一套语言：分头思考，汇成结论。 */
export function confluence({ tile = true } = {}) {
  const g = id('cf');
  const P = (y0) => `M88 ${y0}C200 ${y0} 236 256 330 256`;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<defs>
  <linearGradient id="${g}bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1E2447"/><stop offset="1" stop-color="#0A0C18"/></linearGradient>
  <linearGradient id="${g}w" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#FFFFFF" stop-opacity="0"/><stop offset=".25" stop-color="#FFFFFF"/><stop offset="1" stop-color="#FFFFFF"/></linearGradient>
  <filter id="${g}blur" filterUnits="userSpaceOnUse" x="0" y="0" width="512" height="512"><feGaussianBlur stdDeviation="14"/></filter>
  <clipPath id="${g}t"><rect width="512" height="512" rx="114"/></clipPath>
</defs>
<g clip-path="url(#${g}t)">
${tile ? `<rect width="512" height="512" fill="url(#${g}bg)"/>` : ''}
<g filter="url(#${g}blur)" opacity=".5" fill="none" stroke-width="44" stroke-linecap="round"><path d="${P(150)}" stroke="${BRAND.claudeL}"/><path d="${P(256)}" stroke="${BRAND.agL}"/><path d="${P(362)}" stroke="${BRAND.codexL}"/></g>
<g style="isolation:isolate" fill="none" stroke-width="40" stroke-linecap="round">
  <path d="${P(150)}" stroke="${BRAND.claudeL}" style="mix-blend-mode:screen"/>
  <path d="${P(256)}" stroke="${BRAND.agL}" style="mix-blend-mode:screen"/>
  <path d="${P(362)}" stroke="${BRAND.codexL}" style="mix-blend-mode:screen"/>
</g>
<path d="M296 256H414" stroke="url(#${g}w)" stroke-width="54" stroke-linecap="round"/>
</g>
</svg>`;
}
export function confluenceSmall(px) {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
<rect width="16" height="16" rx="3.5" fill="#141A33"/>
<g fill="none" stroke-width="2" stroke-linecap="round" style="isolation:isolate">
<path d="M3 4.4C6.4 4.4 7 8 10 8" stroke="${BRAND.claudeL}" style="mix-blend-mode:screen"/>
<path d="M3 8H10" stroke="${BRAND.agL}" style="mix-blend-mode:screen"/>
<path d="M3 11.6C6.4 11.6 7 8 10 8" stroke="${BRAND.codexL}" style="mix-blend-mode:screen"/>
</g><path d="M9.4 8H13" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>
</svg>`;
}

/* ───────────── 方向四 · 圆桌 ─────────────
   俯视的白色圆桌（"白"宫），一圈三段彩色席位环绕：三方平等议事；也和小窗的"额度环"是同一个形状。 */
export function roundTable({ tile = true } = {}) {
  const g = id('rt');
  const R = 150, cx = 256, cy = 256, sw = 40, gap = 22;
  const seg = (a0, a1, c) => {
    const p = (a) => [cx + R * Math.cos(a * Math.PI / 180), cy + R * Math.sin(a * Math.PI / 180)].map(v => v.toFixed(1)).join(' ');
    return `<path d="M${p(a0 + gap / 2)}A${R} ${R} 0 0 1 ${p(a1 - gap / 2)}" fill="none" stroke="${c}" stroke-width="${sw}" stroke-linecap="round"/>`;
  };
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<defs><radialGradient id="${g}t" cx="42%" cy="36%" r="70%"><stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#E4E8F4"/></radialGradient>
<linearGradient id="${g}bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1E2447"/><stop offset="1" stop-color="#0A0C18"/></linearGradient></defs>
${tile ? `<rect width="512" height="512" rx="114" fill="url(#${g}bg)"/>` : ''}
${seg(-210, -90, BRAND.claudeL)}${seg(-90, 30, BRAND.codexL)}${seg(30, 150, BRAND.agL)}
<circle cx="256" cy="264" r="88" fill="#000" opacity=".28"/>
<circle cx="256" cy="256" r="88" fill="url(#${g}t)"/>
</svg>`;
}
export function roundTableSmall(px) {
  const R = 5.4, seg = (a0, a1, c) => {
    const p = (a) => [8 + R * Math.cos(a * Math.PI / 180), 8 + R * Math.sin(a * Math.PI / 180)].map(v => v.toFixed(2)).join(' ');
    return `<path d="M${p(a0 + 14)}A${R} ${R} 0 0 1 ${p(a1 - 14)}" fill="none" stroke="${c}" stroke-width="1.9" stroke-linecap="round"/>`;
  };
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><rect width="16" height="16" rx="3.5" fill="#141A33"/>
${seg(-210, -90, BRAND.claudeL)}${seg(-90, 30, BRAND.codexL)}${seg(30, 150, BRAND.agL)}<circle cx="8" cy="8" r="2.6" fill="#fff"/></svg>`;
}

export const DIRECTIONS = [
  { key: 'light', name: '白光', en: 'WHITE LIGHT', full: lightGate, small: lightGateSmall, rec: true,
    idea: 'Claude 的橙、Antigravity 的绿、Codex 的蓝，三道光拱错开叠在一起：两两重叠变成黄与青，三方都重叠的地方是纯白——一扇尖拱形的白色宫门，门里的光洒在地上。名字里的"白"，就是三方意见叠出来的那道光。',
    line: '三种声音，叠成一道白光。' },
  { key: 'trio', name: '三个小家伙', en: 'THE TRIO', full: trio, small: trioSmall,
    idea: '一座白色的小房子，螃蟹、水母、玉兔挤在门口。延续 v2.5 图标的思路，让你喜欢的三个角色直接成为品牌；最亲切、最好认。',
    line: '一个屋檐下，三个小家伙替你商量。' },
  { key: 'flow', name: '汇流', en: 'CONFLUENCE', full: confluence, small: confluenceSmall,
    idea: '三股彩色流线从左边流进来，在中间汇成一股白光流出去。与全部会商记录的"流向图"是同一套视觉语言：分头思考，汇成结论。',
    line: '分头思考，汇成一个结论。' },
  { key: 'table', name: '圆桌', en: 'ROUND TABLE', full: roundTable, small: roundTableSmall,
    idea: '俯视一张白色圆桌——"白"宫；三段彩色席位环绕，象征三方平等议事。也和小窗的额度环是同一个形状，小尺寸最清楚。',
    line: '一张白桌，三方落座。' },
];
