/* 白宫 v4.1 · 成员表（谁在会商）——所有页面共用：面板、工作室、数据图、对话气泡；小窗有一份同样内容的 Python 版。
   以后接入新的 AI，只要在 KNOWN 里加一行（或面板数据里带上 agents 列表），其余地方都会自动跟着变：
   工作室多一张桌子和一只新的毛绒小动物，数据图多一种颜色，小窗多一行。
   ─────────────────────────────────────────────────────────────────────────────
   字段：
     id       引擎编号（和 council.py 里一致）           name   显示名
     vendor   来自哪家公司                               slot   配色槽位（0 起，见 配色.js；超过 7 用"其他"灰）
     species  毛绒小动物的种类（工作室和头像用）            sprite 头像图文件名前缀（面板素材/任务栏/小家伙-<sprite>-<表情>.png）
     icon     官方品牌图标（面板素材/vendor/icons/ 里的 SVG；没有就用小动物头像）
     aliases  别名（例如 gemini → antigravity）
   不认识的新成员（和 任务栏小窗.py 的 roster() 完全同一套规则）：
     颜色槽位 = 这次名单里已知成员没占用的第一个；小动物 = agents 里带的 species，
     没带就取 SPARE_SPECIES 里这次名单没在用的第一个。
   用法：Members.get('gemini').id === 'antigravity'；Members.list()；Members.avatar('codex', 'happy')；Members.sync(D.agents) */
(function () {
  'use strict';
  // 已知成员：前三位是现在的三位；后面几位是"以后可能接入"的预设（还没接入时不会出现在任何界面上）
  const KNOWN = [
    { id: 'claude', name: 'Claude', vendor: 'Anthropic', slot: 0, species: 'crab', sprite: 'claude', icon: 'claude-color.svg', aliases: ['anthropic', 'claude-code', 'claudecode', 'claude code'] },
    { id: 'codex', name: 'Codex', vendor: 'OpenAI', slot: 1, species: 'jellyfish', sprite: 'codex', icon: 'codex-color.svg', aliases: ['openai', 'gpt', 'chatgpt', 'codex-cli', 'openai-codex'] },
    { id: 'antigravity', name: 'Antigravity', vendor: 'Google', slot: 2, species: 'rabbit', sprite: 'antigravity', icon: 'antigravity-color.svg', aliases: ['gemini', 'google', 'gemini-cli', 'gemini cli', 'antigravity-cli'] },
    // 预设（接入后才显示）：小动物和颜色都已经准备好
    { id: 'deepseek', name: 'DeepSeek', vendor: 'DeepSeek', slot: 3, species: 'whale', sprite: 'whale', icon: null, aliases: ['deepseek-v4', 'deepseek-coder', '深度求索'], preset: true },
    { id: 'qwen', name: 'Qwen', vendor: 'Alibaba', slot: 4, species: 'meerkat', sprite: 'meerkat', icon: null, aliases: ['tongyi', 'qwen-code', 'qwencode', 'qianwen', '通义', '千问'], preset: true },   // 狐獴：站岗放哨、一直望着前方
    { id: 'kimi', name: 'Kimi', vendor: 'Moonshot', slot: 5, species: 'owl', sprite: 'owl', icon: null, aliases: ['moonshot', 'kimi-cli', 'kimicode', 'kimi-code', '月之暗面'], preset: true },
    { id: 'grok', name: 'Grok', vendor: 'xAI', slot: 6, species: 'fox', sprite: 'fox', icon: null, aliases: ['xai', 'grok-cli', 'grokcode', 'grok-code'], preset: true },
    { id: 'mistral', name: 'Mistral', vendor: 'Mistral AI', slot: 7, species: 'cat', sprite: 'cat', icon: null, aliases: ['mistral-vibe', 'codestral', 'devstral', 'le-chat'], preset: true },   // 猫：Le Chat 的那只猫
    // 2026 年的其他主流智能体：身份色在 配色.js 的 EXTRA（槽位 8–16，亮 / 暗各一套）。
    // 17 位成员各用一种小动物，互不重复（和 面板素材/场景/小家伙.js 的 SPECIES 一一对应）。
    // sprite = 预渲染的毛绒头像图前缀（17 套都有）；自定义成员撞了物种、顺延到别的小动物后没有对得上的图，改用身份色首字母圆片。
    { id: 'cursor', name: 'Cursor', vendor: 'Anysphere', slot: 8, species: 'mouse', sprite: 'mouse', icon: null, aliases: ['cursor-agent', 'cursor-cli', 'anysphere'], preset: true },            // 小老鼠：光标就是那只鼠标
    { id: 'copilot', name: 'Copilot', vendor: 'GitHub', slot: 9, species: 'octopus', sprite: 'octopus', icon: null, aliases: ['github-copilot', 'copilot-cli', 'gh-copilot', 'github copilot', 'octocat'], preset: true },   // 小章鱼：GitHub 的章鱼猫（Octocat）
    { id: 'glm', name: 'GLM', vendor: 'Zhipu AI (Z.ai)', slot: 10, species: 'elephant', sprite: 'elephant', icon: null, aliases: ['zhipu', 'chatglm', 'z.ai', 'glm-4', 'glm-5', '智谱', '智谱清言'], preset: true },   // 小象：智谱，记性好
    { id: 'doubao', name: 'Doubao', vendor: 'ByteDance', slot: 11, species: 'hamster', sprite: 'hamster', icon: null, aliases: ['trae', 'trae-agent', 'bytedance', 'volcengine', 'doubao-seed', '豆包'], preset: true },   // 仓鼠：圆滚滚、爱囤豆子的豆包
    { id: 'minimax', name: 'MiniMax', vendor: 'MiniMax', slot: 12, species: 'snail', sprite: 'snail', icon: null, aliases: ['minimax-m2', 'minimax-agent', 'hailuo', '海螺'], preset: true },   // 小海螺：名字里的海螺
    { id: 'hunyuan', name: 'Hunyuan', vendor: 'Tencent', slot: 13, species: 'penguin', sprite: 'penguin', icon: null, aliases: ['codebuddy', 'tencent', 'yuanbao', '混元', '元宝'], preset: true },   // 企鹅：腾讯的 QQ 企鹅
    { id: 'ernie', name: 'ERNIE', vendor: 'Baidu', slot: 14, species: 'bear', sprite: 'bear', icon: null, aliases: ['wenxin', 'ernie-bot', 'comate', 'baidu', '文心', '文心一言'], preset: true },   // 熊：百度熊掌
    { id: 'llama', name: 'Llama', vendor: 'Meta', slot: 15, species: 'alpaca', sprite: 'alpaca', icon: null, aliases: ['meta-ai', 'llama-cli', 'meta llama', 'llama-4'], preset: true },   // 羊驼：Llama 就是羊驼（别名里不放 meta：会误认 metadata）
    { id: 'opencode', name: 'OpenCode', vendor: 'SST', slot: 16, species: 'beaver', sprite: 'beaver', icon: null, aliases: ['open-code', 'sst-opencode'], preset: true },   // 河狸：一根一根啃代码、搭水坝的开源工具
  ];
  // 访客：只出现在交接 / 带回里（Muse 是桌面应用，没有接口，不能被提问）。认得名字、有头像和颜色，
  // 但不进成员名单：不坐工作室的桌子，不出现在提问、辩论、模型设置里，sync 也不会把它排进名单。头像是自己画的矢量图，颜色见 配色.js 的 GUESTS。
  const GUESTS = [
    { id: 'muse', name: 'Muse', vendor: 'Meta', slot: -1, species: 'alpaca', sprite: null, icon: null, image: '面板素材/标志/muse.svg', aliases: [], guest: true },
  ];
  // 不认识的新成员：依次分到这些小动物（17 种里已经有头像图的六种排在前面）和空着的颜色槽位
  const SPARE_SPECIES = ['whale', 'bear', 'owl', 'fox', 'penguin', 'cat'];
  // 工作室里一共 17 种小家伙；同一份名单里两位撞了物种时，后来的那位按这个顺序顺延到没人用的
  const ALL_SPECIES = [...SPARE_SPECIES, 'crab', 'jellyfish', 'rabbit', 'meerkat', 'mouse', 'octopus', 'elephant', 'hamster', 'snail', 'alpaca', 'beaver'];
  const SLOT_COUNT = 17;   // 身份色一共 17 个：配色方案的 8 个 + 配色.js EXTRA 的 9 个
  // 已经渲染好毛绒头像图的 sprite（面板素材/任务栏/小家伙-<sprite>-<表情>.png）：17 位成员各一套；其余（顺延过的自定义成员）用身份色首字母圆片
  const SPRITES = new Set(['claude', 'codex', 'antigravity', 'whale', 'meerkat', 'owl', 'fox', 'cat', 'mouse', 'octopus', 'elephant', 'hamster', 'snail', 'penguin', 'bear', 'alpaca', 'beaver']);
  const MAX = 8, ID_RE = /^[a-z0-9][a-z0-9_.-]{0,31}$/;
  const byId = new Map(), alias = new Map();
  const BASE = new Map();   // 成员表里写的原始 slot / species / sprite；同一份名单里撞了就顺延（sync），换名单时先还原
  let active = ['claude', 'codex', 'antigravity'];   // 现在真正接入的成员（顺序 = 界面上的顺序）
  const listeners = new Set();
  function index(m) { byId.set(m.id, m); alias.set(m.id, m.id); for (const a of m.aliases || []) alias.set(a.toLowerCase(), m.id); }
  KNOWN.forEach((m) => { index(Object.assign({}, m)); BASE.set(m.id, { slot: m.slot, species: m.species, sprite: m.sprite }); });
  GUESTS.forEach((m) => index(Object.assign({}, m)));
  const xml = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  /** 没有毛绒头像图时：身份色圆片 + 首字母（data: SVG，CSP 的 img-src 已放行 data:） */
  function initialAvatar(name, color) {
    const ch = xml((Array.from(String(name || '?').trim())[0] || '?').toUpperCase());
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><defs><radialGradient id="g" cx=".34" cy=".28" r=".95"><stop offset="0" stop-color="#fff" stop-opacity=".32"/><stop offset="1" stop-color="#000" stop-opacity=".14"/></radialGradient></defs><circle cx="32" cy="32" r="31" fill="${xml(color)}"/><circle cx="32" cy="32" r="31" fill="url(#g)"/><text x="32" y="41.5" text-anchor="middle" font-family="Segoe UI Variable Display,Segoe UI,sans-serif" font-size="27" font-weight="650" fill="#fff">${ch}</text></svg>`;
    return 'data:image/svg+xml,' + encodeURIComponent(svg);
  }

  const api = {
    /** 认得别名：get('gemini') → antigravity；认不出返回 null */
    get(id) { if (!id) return null; const k = alias.get(String(id).toLowerCase()); return k ? byId.get(k) : null; },
    /** 现在接入的成员（按界面顺序） */
    list() { return active.map((id) => byId.get(id)).filter(Boolean); },
    ids() { return active.slice(); },
    has(id) { const m = api.get(id); return !!(m && active.includes(m.id)); },
    name(id) { const m = api.get(id); return m ? m.name : String(id || ''); },
    color(id) { return window.Palette ? window.Palette.agent(api.get(id)?.id || id) : '#888'; },
    /** 这位有没有渲染好的毛绒头像图 */
    hasAvatar(id) { const m = api.get(id); return !!(m && (m.image || SPRITES.has(m.sprite))); },
    /** 头像（3D 渲染的毛绒小动物）：normal / happy / closed / x / eyeless；没有图时返回首字母圆片 */
    avatar(id, face = 'normal') {
      const m = api.get(id);
      if (m && m.image) return m.image;
      if (m && SPRITES.has(m.sprite)) return `面板素材/任务栏/小家伙-${m.sprite}-${face}.png`;
      return initialAvatar(m ? m.name : id, api.color(id));
    },
    icon(id) { const m = api.get(id); return m && m.icon ? `面板素材/vendor/icons/${m.icon}` : api.avatar(id); },
    /** 识别文字里提到的是谁（"Claude · claude-opus-5-5"、"codex"、"Gemini 4 Argon" 都能认） */
    match(text) {
      const s = String(text || '').toLowerCase();
      // 4 个字符以内的别名（gpt、xai、trae、glm）要独立成词才算，免得 "betrae"、"xaim" 这种误认
      for (const [k, id] of alias) { if (k.length > 4 ? s.includes(k) : new RegExp('(^|[^a-z0-9])' + k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '($|[^a-z0-9])').test(s)) return id; }
      return null;
    },
    /** 和面板数据同步：agents 可以是 ['claude','codex',…] 或 [{id,name,vendor,species,…}]。
        新成员自动分配小动物和颜色，规则与 任务栏小窗.py roster() 一致（见文件头） */
    sync(agents) {
      if (!Array.isArray(agents) || !agents.length) return;
      const specs = [], seen = new Set();
      for (const a of agents) {
        const spec = typeof a === 'string' ? { id: a } : a || {};
        const known = api.get(spec.id);
        if (known && known.guest) continue;
        const id = known ? known.id : String(spec.id || '').trim().toLowerCase();
        if (!id || seen.has(id) || (!known && !ID_RE.test(id))) continue;
        seen.add(id); specs.push([id, spec]);
        if (specs.length >= MAX) break;
      }
      if (!specs.length) return;
      const usedSlots = new Set(), usedSprites = new Set();
      // 认得的成员：先还原成表里写的，再按名单顺序占位；颜色或物种已经被前面的人占了，后来的这位顺延到没被占用的。
      // 顺延过的成员没有对得上的预渲染头像图，改用身份色首字母圆片（sprite = null）。名单最多 8 位，17 种小动物、17 个颜色，总有空位。
      for (const [, m] of byId) { const b = BASE.get(m.id); if (b) { m.slot = b.slot; m.species = b.species; m.sprite = b.sprite; } }
      for (const [id] of specs) {
        const m = byId.get(id); if (!m || m.dynamic) continue;
        if (usedSlots.has(m.slot)) { let s = 0; while (usedSlots.has(s) && s < SLOT_COUNT) s++; m.slot = s < SLOT_COUNT ? s : -1; m.sprite = null; }
        if (usedSprites.has(m.species)) { const sp = ALL_SPECIES.find((x) => !usedSprites.has(x)); if (sp) m.species = sp; m.sprite = null; }
        usedSlots.add(m.slot); usedSprites.add(m.species);
      }
      const next = [];
      for (const [id, spec] of specs) {
        let m = byId.get(id);
        if (!m || m.dynamic) {   // 不认得的成员：每次同步都按这一份名单重新分（以前的名单里分过的不算数）
          let slot = 0; while (usedSlots.has(slot) && slot < SLOT_COUNT) slot++;
          if (slot >= SLOT_COUNT) slot = -1;
          usedSlots.add(slot);
          let species = String(spec.species || '').trim().toLowerCase();
          if (!ID_RE.test(species) || usedSprites.has(species)) species = ALL_SPECIES.find((s) => !usedSprites.has(s)) || ALL_SPECIES[next.length % ALL_SPECIES.length];
          usedSprites.add(species);
          const name = typeof spec.name === 'string' && spec.name.trim() ? spec.name.trim().slice(0, 24) : id.charAt(0).toUpperCase() + id.slice(1);
          if (m) Object.assign(m, { slot, species, sprite: species, name: m.name || name }); else { m = { id, name, vendor: spec.vendor || '', slot, species, sprite: species, icon: spec.icon || null, aliases: [], dynamic: true }; index(m); }
          if (typeof spec.name === 'string' && spec.name.trim()) m.name = name;
        } else if (typeof spec.name === 'string' && spec.name.trim()) m.name = spec.name.trim().slice(0, 24);
        next.push(m.id);
      }
      if (next.join() !== active.join()) { active = next; listeners.forEach((fn) => { try { fn(); } catch (e) {} }); }
    },
    onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); },
    /** 演示用：临时假装多了几位成员（工作室"演示：五位成员"） */
    demoExtra(n = 2) { return KNOWN.filter((m) => m.preset).slice(0, n).map((m) => m.id); },
    /** 所有认得的成员（含没接入的预设和动态加入的）——给 配色.js 写 CSS 变量用 */
    all() { return [...byId.keys()]; },
    KNOWN, GUESTS, SPARE_SPECIES, ALL_SPECIES, SLOT_COUNT, MAX,
  };
  window.Members = api;
})();
