/* 白宫 v4.1 · 配色（所有页面共用：面板、工作室、数据图；小窗另有一份 Python 版，数值与这里一致）
   ─────────────────────────────────────────────────────────────────────────────
   规则（来自 dataviz 方法，每套都用 validate_palette.js 跑过：亮/暗两种模式的相邻对色盲分离 ≥ 8、正常视觉 ≥ 15，
   前 3 位在"任意两两相邻"（星图那类散点）下也通过）：
   - 颜色只表示"是谁"（成员身份），按固定顺序分配：1 Claude · 2 Codex · 3 Antigravity · 4–8 留给以后加入的 AI；
     第 9 位起不再生成新颜色，归入"其他"（灰），或者用形状区分。
   - 多方一起（辩论）用中性墨色 group，不占身份色（以前用紫色，和 Codex 蓝在色盲下分不开）。
   - 数量（日历、热度）用单色顺序色阶 seq（墨色，浅→深），不用身份色。
   - 状态（好/警告/严重/出错）固定，不随配色方案变化，而且永远配图标或文字。
   主题（mode）：light 白瓷 · dark 夜航 · glass 琉璃 · obsidian 黑曜（近黑、沉浸）。
   身份色只有亮 / 暗两套：dark 与 obsidian 共用暗色那套（都在暗底上验证过），中性色每个主题各一套。
   用法：
     Palette.agent('codex')            → '#4c7dd9'（当前方案、当前主题下的颜色）
     Palette.agentSoft('codex', .14)   → 带透明度的浅色底（对话气泡、卡片底色）
     Palette.group() / Palette.other() → 多方 / 其他
     Palette.seq(t)                    → 0..1 的顺序色阶（中性墨色）
     Palette.seqHue('codex', t)        → 0..1 按某位成员身份色做的单色色阶
     Palette.set({scheme:'mist'}) / Palette.set({override:{codex:'#3366ff'}}) / Palette.overrides()
     Palette.onChange(fn)              → 方案或主题变化时回调（数据图、工作室据此重画）
   方案与覆盖保存在本机（localStorage）并同步到 config.json 的 panel.palette / panel.colors（面板的设置页负责保存）。 */
(function () {
  'use strict';
  const SLOTS = 8;
  const SCHEMES = {
    clay: {
      name: { zh: '陶冻玉', en: 'Clay', ko: '도자' },
      light: ['#c55c43', '#4c7dd9', '#2faf96', '#835cbe', '#819f47', '#2594b3', '#c6952c', '#d06091'],
      dark: ['#d3694d', '#5483dd', '#28aa91', '#9470cd', '#76923f', '#1794b5', '#ba8b25', '#cc6490'],
    },
    mist: {
      name: { zh: '晨雾', en: 'Mist', ko: '안개' },
      light: ['#c3755c', '#5d87c5', '#50b39b', '#9077bc', '#89a458', '#3a99ba', '#c99d4e', '#c77596'],
      dark: ['#c6725b', '#577fc9', '#2baa94', '#9176bf', '#779241', '#098db2', '#b68c39', '#c06e93'],
    },
    vivid: {
      name: { zh: '高对比', en: 'Vivid', ko: '선명' },
      light: ['#d54d1d', '#0e6ee6', '#14aa8e', '#8347cf', '#719502', '#0187ab', '#cc9311', '#d43b86'],
      dark: ['#e6653c', '#3783f0', '#0bac8f', '#9867e1', '#719502', '#0e94ba', '#bf8804', '#db5392'],
    },
    okabe: {
      name: { zh: '色盲友好', en: 'Colorblind-safe', ko: '색각 친화' },
      light: ['#D55E00', '#0072B2', '#009E73', '#CC79A7', '#E69F00', '#56B4E9', '#8C8C2B', '#A35F9A'],
      dark: ['#d55e00', '#0072b2', '#009e73', '#c673a1', '#c0850d', '#3c9cd0', '#8c8c2b', '#a35f9a'],
    },
  };
  const NEUTRAL = {
    light: { group: '#3d4458', other: '#a1a6b4', seq: ['#ecebe6', '#d3d4d6', '#adb2bf', '#7d869d', '#566079', '#353c52'] },
    dark: { group: '#c9d0e6', other: '#69708a', seq: ['#252c46', '#323c5c', '#4a5779', '#6c7ca3', '#97a6ca', '#c9d3ee'] },
    glass: { group: '#2D3B56', other: '#8896AE', seq: ['#E4ECF5', '#C7D5E7', '#9BB1CE', '#6D89B0', '#45618A', '#233858'] },
    // 黑曜：不带蓝调的石墨灰阶（近黑底 #0B0B0D 上由暗到亮）
    obsidian: { group: '#d7d9de', other: '#5f636c', seq: ['#1b1c20', '#2a2c31', '#3e4148', '#5d616b', '#8b909b', '#c9ccd3'] },
  };
  // 槽位 8–16：2026 年其他主流智能体的身份色（成员表里 Cursor、Copilot、GLM、豆包、MiniMax、混元、文心、Llama、OpenCode）。
  // 不随配色方案变化，亮（白瓷、琉璃）/ 暗（夜航、黑曜）各一套；和前 8 个身份色在色相、明度上拉开，
  // 亮色在 #F4F3F0 / #E9EAF0 上对比度 ≥ 3.1，暗色在 #0B0B0D / #141922 上 ≥ 5.1。和前 8 色同台时最小 CIEDE2000 色差：亮 9、暗 8。
  const EXTRA = [
    { id: 'cursor', light: '#c658c3', dark: '#de72da' },
    { id: 'copilot', light: '#7f74eb', dark: '#9486fc' },
    { id: 'glm', light: '#3f8f00', dark: '#79c93f' },
    { id: 'doubao', light: '#21884f', dark: '#42a066' },
    { id: 'minimax', light: '#eb475f', dark: '#fe5f71' },
    { id: 'hunyuan', light: '#d0661c', dark: '#ea7e38' },
    { id: 'ernie', light: '#8a8000', dark: '#a8a02e' },
    { id: 'llama', light: '#a8602e', dark: '#c4784a' },
    { id: 'opencode', light: '#178581', dark: '#3e9c98' },
  ];
  // 访客（成员.js 的 GUESTS，目前只有 Muse）：不占槽位，颜色固定、亮 / 暗各一套。梅紫色和前三位（橙、蓝、青绿）拉开：
  // 四种配色方案、四种色觉模拟下与它们的最小 CIEDE2000 色差 ≥ 9.7；亮色在 #F4F3F0 / #E9EAF0 上对比度 ≥ 6，暗色在 #0B0B0D / #141922 上 ≥ 7.4。
  const GUESTS = { muse: { light: '#8f3470', dark: '#d98fd3' } };
  const TOTAL = SLOTS + EXTRA.length;
  // 状态色：固定（好 / 警告 / 严重 / 出错），永远配图标或文字
  const STATUS = { good: '#22a06b', warning: '#d99a1e', serious: '#e0763c', critical: '#d8432f' };
  const MODES = ['light', 'dark', 'glass', 'obsidian'];

  let scheme = 'clay', override = {}, mode = 'light';
  const listeners = new Set();
  try { const s = JSON.parse(localStorage.getItem('council.palette') || '{}'); if (SCHEMES[s.scheme]) scheme = s.scheme; if (s.override && typeof s.override === 'object') override = s.override; } catch (e) {}

  const isDark = () => mode === 'dark' || mode === 'obsidian';
  // 成员淡色（聊天气泡底、芯片底）的不透明度：黑曜要尽量黑，气泡几乎是中性近黑，身份靠边框和头像；夜航是深蓝底，需要更浓才看得出
  const SOFT = { light: 0.12, glass: 0.13, dark: 0.22, obsidian: 0.07 };
  const modeKey = () => (isDark() ? 'dark' : 'light');
  const neutral = () => NEUTRAL[mode] || NEUTRAL.light;
  function hexToRgb(h) { h = String(h || '').replace('#', ''); if (h.length === 3) h = h.split('').map((c) => c + c).join(''); const n = parseInt(h, 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
  function rgba(h, a) { const [r, g, b] = hexToRgb(h); return `rgba(${r},${g},${b},${a})`; }
  function mix(a, b, t) { const A = hexToRgb(a), B = hexToRgb(b); return '#' + A.map((v, i) => Math.round(v + (B[i] - v) * t).toString(16).padStart(2, '0')).join(''); }
  const emit = () => listeners.forEach((fn) => { try { fn(); } catch (e) {} });

  const api = {
    SLOTS, TOTAL, EXTRA, SCHEMES, STATUS, MODES,
    get scheme() { return scheme; },
    get mode() { return mode; },
    /** 当前主题是不是暗底（夜航、黑曜） */
    get dark() { return isDark(); },
    /** 第 i 个身份色（0 起）：0–7 跟配色方案，8–16 是 EXTRA；再往后返回"其他" */
    slot(i) { return i >= 0 && i < SLOTS ? SCHEMES[scheme][modeKey()][i] : i >= SLOTS && i < TOTAL ? EXTRA[i - SLOTS][modeKey()] : neutral().other; },
    /** 某位成员的颜色：先看用户覆盖，再看成员表里的槽位 */
    agent(id) {
      if (override[id] && /^#[0-9a-f]{6}$/i.test(override[id])) return isDark() ? mix(override[id], '#ffffff', 0.08) : override[id];
      const m = window.Members && window.Members.get(id);
      if (m && GUESTS[m.id]) return GUESTS[m.id][modeKey()];
      return api.slot(m ? m.slot : -1);
    },
    agentSoft(id, a = 0.14) { return rgba(api.agent(id), a); },
    agentInk(id) { return isDark() ? mix(api.agent(id), '#ffffff', 0.35) : mix(api.agent(id), '#000000', 0.28); },
    group() { return neutral().group; },
    other() { return neutral().other; },
    seq(t) { const s = neutral().seq, x = Math.max(0, Math.min(1, t)) * (s.length - 1), i = Math.floor(x); return i >= s.length - 1 ? s[s.length - 1] : mix(s[i], s[i + 1], x - i); },
    seqSteps() { return neutral().seq.slice(); },
    /** 按某位成员身份色做的单色色阶：t=0 贴近底色，t=1 最浓（亮主题往深走，暗主题往亮走） */
    seqHue(id, t) {
      const c = api.agent(id), x = Math.max(0, Math.min(1, t));
      if (isDark()) return x < 0.6 ? mix(mix(c, '#000000', 0.72), c, x / 0.6) : mix(c, '#ffffff', ((x - 0.6) / 0.4) * 0.3);
      return x < 0.6 ? mix(mix(c, '#ffffff', 0.86), c, x / 0.6) : mix(c, '#000000', ((x - 0.6) / 0.4) * 0.28);
    },
    status(k) { return STATUS[k] || STATUS.warning; },
    rgba, mix,
    /** 用户改过颜色的成员（只读副本）：{id: '#rrggbb'} */
    overrides() { return Object.assign({}, override); },
    /** 设置方案 / 覆盖；主题由面板在切换时调用 setMode */
    set({ scheme: s, override: o } = {}) {
      if (s && SCHEMES[s]) scheme = s;
      if (o && typeof o === 'object') { override = Object.assign({}, override, o); for (const k in override) if (!override[k]) delete override[k]; }
      try { localStorage.setItem('council.palette', JSON.stringify({ scheme, override })); } catch (e) {}
      api.apply(); emit();
    },
    reset() { override = {}; scheme = 'clay'; api.set({}); },
    setMode(m) { const next = MODES.includes(m) ? m : 'light'; if (next === mode) return; mode = next; api.apply(); emit(); },
    onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); },
    /** 把当前颜色写成 CSS 变量：--agent-<id>、--agent-<id>-soft、--agent-<id>-ink（所有认得的成员，含预设和改过色的），
        以及兼容旧名 --cl/--cx/--ag、--group、--other */
    apply() {
      const root = document.documentElement, M = window.Members;
      const ids = new Set([...(M && M.all ? M.all() : []), ...(M ? M.ids() : ['claude', 'codex', 'antigravity']), ...Object.keys(override)]);
      for (const id of ids) { root.style.setProperty(`--agent-${id}`, api.agent(id)); root.style.setProperty(`--agent-${id}-soft`, api.agentSoft(id, SOFT[mode] || 0.12)); root.style.setProperty(`--agent-${id}-ink`, api.agentInk(id)); }
      root.style.setProperty('--cl', api.agent('claude')); root.style.setProperty('--cx', api.agent('codex')); root.style.setProperty('--ag', api.agent('antigravity'));
      root.style.setProperty('--group', api.group()); root.style.setProperty('--other', api.other());
    },
    /** 给设置页：所有方案的名字和前 4 位颜色（预览色块用） */
    list(lang = 'zh') { return Object.entries(SCHEMES).map(([k, v]) => ({ key: k, name: v.name[lang] || v.name.zh, colors: v[modeKey()].slice(0, 4) })); },
  };
  window.Palette = api;
})();
