// 白宫 v4.1 · 毛绒小家伙（three.js 程序化建模）
// 十七种高级毛绒玩具，每位成员一种：小螃蟹（Claude）、小水母（Codex）、玉兔（Antigravity），以及鲸鱼、小熊、猫头鹰、小狐狸、企鹅、小猫；
// v4.5 新增八种（新物种的类在 p5-*.js 里登记）：小老鼠、小章鱼、小象、仓鼠、小海螺、狐獴、羊驼、河狸。
// 造型照设定图（workspace/小家伙设定/采用）：每个部件都按"两片布缝起来再塞棉花"的做法生成——充棉片（耳朵、鳍、翅膀、钳子）、
//   扫掠条（触手丝带、腿、尾巴）、超椭球团子（身子、头），轮廓光滑没有棱角。
// 质感：短绒布——曲面本身光滑，只在近处显出很细很匀的绒粒，掠射角才有一圈柔和的绒面光泽（sheen），完全不反光；
//       拼布分区、缝线（含经线缝）在着色器里逐像素算；脸是刺绣贴花（缎面针脚 + 凸起），腮红是毡布圆片；道具是毡布和木头。
// 用法：const c = createCritter('claude', { color: Palette.agent('claude') }); scene.add(c.root); 每帧 c.update(t, dt)；
//       c.setState('run')、c.walkPath([[x,z],…])、c.celebrate()、c.emote('heart')、c.setColor('#c55c43')。
//       c.radius / c.height / c.topY 都是世界单位（米），工作室用来避障和摆位置。
import * as THREE from 'three';
// 面板和角色卡已加载共享令牌；独立头像页和开发预览也使用同一份。
if (!window.Motion) await import('/面板素材/动效.js');
const Motion = window.Motion;

/* ───────── 物种与成员 ───────── */
export const SPECIES = ['crab', 'jellyfish', 'rabbit', 'whale', 'bear', 'owl', 'fox', 'penguin', 'cat', 'mouse', 'octopus', 'elephant', 'hamster', 'snail', 'meerkat', 'alpaca', 'beaver'];
// v4.5：每位成员一种小动物，尽量贴品牌：DeepSeek 鲸、Mistral（Le Chat）猫、混元（腾讯）企鹅、文心（百度熊掌）熊、Llama 羊驼、MiniMax（海螺 AI）海螺、
//       Cursor（光标靠鼠标）小老鼠、Copilot（章鱼猫的触手 + 飞行护目镜）章鱼、千问（好奇）狐獴、GLM 小象、豆包仓鼠、OpenCode 河狸
const SPECIES_OF = { claude: 'crab', codex: 'jellyfish', antigravity: 'rabbit', deepseek: 'whale', qwen: 'meerkat', kimi: 'owl', grok: 'fox', mistral: 'cat',
  cursor: 'mouse', copilot: 'octopus', glm: 'elephant', doubao: 'hamster', minimax: 'snail', hunyuan: 'penguin', ernie: 'bear', llama: 'alpaca', opencode: 'beaver' };
// 物种默认色（不传 opts.color 时用）：和它那位成员在默认配色方案（陶冻玉 · 浅色）里的身份色一致
const SPECIES_COLOR = { crab: '#C55C43', jellyfish: '#4C7DD9', rabbit: '#2FAF96', whale: '#835CBE', bear: '#8A8000', owl: '#2594B3', fox: '#C6952C', penguin: '#D0661C', cat: '#D06091',
  mouse: '#C658C3', octopus: '#7F74EB', elephant: '#3F8F00', hamster: '#21884F', snail: '#EB475F', meerkat: '#819F47', alpaca: '#A8602E', beaver: '#178581' };
const SPECIES_NAME = {
  crab: ['小螃蟹', 'Little Crab', '꼬마 게'], jellyfish: ['小水母', 'Jellyfish', '해파리'], rabbit: ['玉兔', 'Jade Rabbit', '옥토끼'],
  whale: ['小鲸鱼', 'Little Whale', '아기 고래'], bear: ['小熊', 'Teddy Bear', '꼬마 곰'], owl: ['猫头鹰', 'Owl', '부엉이'],
  fox: ['小狐狸', 'Little Fox', '꼬마 여우'], penguin: ['企鹅', 'Penguin', '펭귄'], cat: ['小猫', 'Kitten', '아기 고양이'],
  mouse: ['小老鼠', 'Little Mouse', '생쥐'], octopus: ['小章鱼', 'Little Octopus', '꼬마 문어'], elephant: ['小象', 'Little Elephant', '아기 코끼리'],
  hamster: ['仓鼠', 'Hamster', '햄스터'], snail: ['小海螺', 'Sea Snail', '소라'], meerkat: ['狐獴', 'Meerkat', '미어캣'],
  alpaca: ['羊驼', 'Alpaca', '알파카'], beaver: ['河狸', 'Beaver', '비버'],
};
export const STATES = ['idle', 'run', 'think', 'mod', 'speak', 'wait', 'review', 'done', 'error', 'sleep', 'off', 'walk', 'wave', 'poke', 'reach'];
export const FACES = ['normal', 'blink', 'happy', 'laugh', 'surprised', 'focus', 'sleepy', 'sad', 'error', 'wink', 'love', 'x', 'line', 'star'];
export const EMOTES = ['heart', 'star', 'question', 'exclaim', 'sweat', 'music', 'idea', 'zzz', 'dots', 'check'];
export const FX_LAYER = 1;

/* 界面文字（中 / 英 / 韩）：注册到 window.I18N，键名 studio.critter.* */
const WORDS = (() => {
  const zh = {}, en = {}, ko = {};
  for (const s of SPECIES) { const [a, b, c] = SPECIES_NAME[s]; zh['studio.critter.species.' + s] = a; en['studio.critter.species.' + s] = b; ko['studio.critter.species.' + s] = c; }
  const put = (k, a, b, c) => { zh[k] = a; en[k] = b; ko[k] = c; };
  const ST = { idle: ['空闲', 'Idle', '쉬는 중'], run: ['作答中', 'Working', '작업 중'], think: ['思考', 'Thinking', '생각 중'], speak: ['发言', 'Speaking', '발언 중'],
    mod: ['主持', 'Moderating', '진행 중'], wait: ['等待', 'Waiting', '기다리는 중'], review: ['审阅', 'Reviewing', '검토 중'], done: ['完成', 'Done', '완료'],
    error: ['出错', 'Error', '오류'], sleep: ['睡觉', 'Sleeping', '자는 중'], off: ['离线', 'Offline', '오프라인'], walk: ['走路', 'Walking', '걷는 중'],
    wave: ['招手', 'Waving', '손 흔들기'], poke: ['被戳', 'Poked', '콕 찔림'], celebrate: ['庆祝', 'Celebrate', '축하'], reach: ['伸手', 'Reaching', '손 뻗기'] };
  for (const k in ST) put('studio.critter.state.' + k, ...ST[k]);
  const FC = { normal: ['平常', 'Normal', '기본'], blink: ['眨眼', 'Blink', '깜빡'], happy: ['开心', 'Happy', '기쁨'], laugh: ['大笑', 'Laugh', '활짝 웃음'],
    surprised: ['惊讶', 'Surprised', '놀람'], focus: ['专注', 'Focused', '집중'], sleepy: ['困', 'Sleepy', '졸림'], sad: ['难过', 'Sad', '슬픔'],
    error: ['出错', 'Oops', '앗'], wink: ['眨眼示意', 'Wink', '윙크'], love: ['爱心眼', 'Love', '하트'], x: ['晕', 'Dizzy', '어질'], line: ['无语', 'Meh', '멍'], star: ['星星眼', 'Starry', '반짝'] };
  for (const k in FC) put('studio.critter.face.' + k, ...FC[k]);
  const EM = { heart: ['爱心', 'Heart', '하트'], star: ['星星', 'Star', '별'], question: ['疑问', 'Question', '물음표'], exclaim: ['惊叹', 'Wow', '느낌표'],
    sweat: ['流汗', 'Sweat', '땀'], music: ['音符', 'Music', '음표'], idea: ['灵感', 'Idea', '아이디어'], zzz: ['打呼', 'Zzz', '쿨쿨'], dots: ['省略', 'Dots', '말줄임'], check: ['已核实', 'Verified', '확인 완료'] };
  for (const k in EM) put('studio.critter.emote.' + k, ...EM[k]);
  put('studio.critter.material', '毛绒', 'Plush', '봉제 인형');
  put('studio.critter.do.celebrate', '庆祝', 'Celebrate', '축하하기'); put('studio.critter.do.wave', '招手', 'Wave', '손 흔들기'); put('studio.critter.do.poke', '戳一下', 'Poke', '콕 찌르기');
  return { zh, en, ko };
})();
try { if (window.I18N) window.I18N.add(WORDS); } catch (e) { /* 没有语言模块时用中文 */ }
const say = (key, fallbackZh) => { try { if (window.I18N && window.I18N.has(key)) return window.I18N.t(key); } catch (e) {} return WORDS.zh[key] || fallbackZh || key; };

function speciesOf(key) {
  const k = String(key || '').toLowerCase();
  if (SPECIES.includes(k)) return k;
  try { const m = window.Members && window.Members.get(k); if (m && SPECIES.includes(m.species)) return m.species; } catch (e) {}
  return SPECIES_OF[k] || 'cat';
}
function memberOf(key) { try { return (window.Members && window.Members.get(key)) || null; } catch (e) { return null; } }
export const KINDS = (() => { try { const ids = window.Members && window.Members.ids(); if (ids && ids.length) return ids; } catch (e) {} return ['claude', 'codex', 'antigravity']; })();
// INFO：成员编号和物种名都能查；颜色、名字随配色方案 / 语言实时变化
function infoFor(key) {
  const species = speciesOf(key);
  return {
    get id() { const m = memberOf(key); return m ? m.id : key; },
    species,
    get name() { const m = memberOf(key); return m ? m.name : say('studio.critter.species.' + species); },
    get zh() { return say('studio.critter.species.' + species); },
    get color() { const m = memberOf(key); try { if (m && window.Palette) return window.Palette.agent(m.id); } catch (e) {} return SPECIES_COLOR[species]; },
    get material() { return say('studio.critter.material'); },
    role: '', verb: '',
  };
}
export const INFO = {};
for (const k of [...Object.keys(SPECIES_OF), ...SPECIES]) INFO[k] = infoFor(k);

/* ───────── 小工具 ───────── */
const TAU = Math.PI * 2;
const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
const lerp = (a, b, t) => a + (b - a) * t;
const sat = (x) => clamp(x, 0, 1);
const smooth = (k) => { k = sat(k); return k * k * (3 - 2 * k); };
const damp = (cur, to, lambda, dt) => cur + (to - cur) * (1 - Math.exp(-lambda * dt));
const dampAngle = (cur, to, lambda, dt) => { const d = ((to - cur + Math.PI) % TAU + TAU) % TAU - Math.PI; return cur + d * (1 - Math.exp(-lambda * dt)); };
const bump = (k) => (k <= 0 || k >= 1 ? 0 : Math.sin(Math.PI * k));             // 0→1→0
const pulse = (x, w) => Math.exp(-(x * x) / (w * w));
const backOut = (k) => { k = sat(k); const c = 1.9; return 1 + (c + 1) * Math.pow(k - 1, 3) + c * Math.pow(k - 1, 2); };
function makeRng(seed) { let s = (seed >>> 0) || 0x9e3779b9; return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; }; }
let SEED = 1;

// 弹簧（二阶，带子步，大 dt 也稳定）：耳朵、尾巴、皇冠这类有跟随感的部位
class Spring {
  constructor(x = 0) { this.x = x; this.v = 0; }
  step(target, dt, hz = 4, zeta = 0.45, snap = false) {
    if (snap) { this.x = target; this.v = 0; return target; }
    const w = TAU * hz; const n = Math.max(1, Math.ceil(dt / (1 / 240))); const h = dt / n;
    for (let i = 0; i < n; i++) { this.v += (w * w * (target - this.x) - 2 * zeta * w * this.v) * h; this.x += this.v * h; }
    return this.x;
  }
  kick(v) { this.v += v; }
}


/* ───────── 颜色（sRGB 空间里调和，再交给 three.js） ───────── */
function rgbOf(h) { h = String(h || '#888').replace('#', ''); if (h.length === 3) h = h.split('').map((c) => c + c).join(''); const n = parseInt(h, 16) || 0; return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function hexOf(r, g, b) { return '#' + [r, g, b].map((v) => Math.round(clamp(v, 0, 255)).toString(16).padStart(2, '0')).join(''); }
function mixS(a, b, t) { const A = rgbOf(a), B = rgbOf(b); return hexOf(A[0] + (B[0] - A[0]) * t, A[1] + (B[1] - A[1]) * t, A[2] + (B[2] - A[2]) * t); }
const _hsl = { h: 0, s: 0, l: 0 }, _c = new THREE.Color();
// 从主色调出一套布料色（设定图的配色关系）：
//   cream 肚皮奶油色（带一点主色的暖米色）· coral 钳子 / 内侧的浅一号同色 · pale 水母浅色丝带 / 裙边 · frill 近白的裙边
//   deep 深一号（腿、爪背）· dark 很深（耳尖）· seam 缝线 · stripe 虎斑绣线
// 布料色 ≠ 身份色：设定图里的毛绒比界面上的身份色更灰、更沉（绒布吸光）。身份色只给界面用，布料按物种在 sRGB 里校一次
// （h 色相偏移、s 饱和度倍数、l 亮度增减；以设定图在同样灯光下的主色为目标量出来的）。换配色时照样按这个关系走。
const FABRIC_GRADE = {
  crab: { s: 0.95, l: -0.075 }, jellyfish: { s: 0.62, l: -0.03 }, rabbit: { h: -0.018, s: 0.53, l: -0.06 },
  whale: { h: 0.012, s: 0.6, l: -0.125 }, bear: { h: -0.07, s: 0.88, l: -0.09 }, owl: { s: 1.45, l: -0.13 },
  fox: { s: 1.12, l: -0.055 }, penguin: { h: 0.025, s: 0.76, l: 0.03 }, cat: { s: 0.62, l: -0.09 },
};
function gradeS(hex, g) {
  if (!g) return hex;
  _c.set(hex).getHSL(_hsl, THREE.SRGBColorSpace);
  _c.setHSL((((_hsl.h + (g.h || 0)) % 1) + 1) % 1, sat(_hsl.s * (g.s ?? 1)), sat(_hsl.l + (g.l || 0)), THREE.SRGBColorSpace);
  return '#' + _c.getHexString();
}
function tones(base, species) {
  const F = gradeS(base, FABRIC_GRADE[species]);
  _c.set(F).getHSL(_hsl, THREE.SRGBColorSpace);
  const l = _hsl.l;
  return {
    base: F, ident: base,
    light: mixS(F, '#FFF9F0', 0.85),
    cream: mixS(mixS('#F1E2C8', F, 0.07), '#FFFFFF', 0.1),
    // 钳子 / 内侧：同色系浅一号的柔和珊瑚色（不要亮橙）
    coral: gradeS(mixS(F, '#F2AE92', 0.38), { s: 0.96, l: 0.005 }),
    pale: mixS(F, '#E8EEF5', 0.5),
    frill: mixS(F, '#F1F4F8', 0.72),
    soft: mixS(F, '#FFF3E6', 0.3),
    deep: gradeS(F, { s: 1.05, l: -Math.min(0.08, l * 0.16) }),
    dark: mixS(gradeS(F, { l: -0.26 }), '#2A2430', 0.25),
    stripe: mixS(gradeS(F, { h: 0.01, s: 1.25, l: -Math.min(0.24, l * 0.45) }), '#1E2440', 0.2),
    seam: mixS(F, '#231C26', 0.5),
    sheen: mixS(F, '#FFFFFF', 0.58),
  };
}
const GRAY = '#A3A7B1';

/* ───────── 几何：闭合曲面（u 方向首尾共用顶点，法线没有接缝） ───────── */
const _P = new THREE.Vector3();
function surface(fn, nu, nv) {
  const pos = new Float32Array((2 + (nv - 1) * nu) * 3);
  let o = 0;
  const put = (u, v) => { fn(u, v, _P); pos[o++] = _P.x; pos[o++] = _P.y; pos[o++] = _P.z; };
  put(0, 0);
  for (let j = 1; j < nv; j++) for (let i = 0; i < nu; i++) put(i / nu, j / nv);
  put(0, 1);
  const ring = (j, i) => 1 + (j - 1) * nu + (((i % nu) + nu) % nu);
  const top = 1 + (nv - 1) * nu, idx = [];
  for (let i = 0; i < nu; i++) idx.push(0, ring(1, i + 1), ring(1, i));
  for (let j = 1; j < nv - 1; j++) for (let i = 0; i < nu; i++) { const a = ring(j, i), b = ring(j, i + 1), c = ring(j + 1, i), d = ring(j + 1, i + 1); idx.push(a, b, d, a, d, c); }
  for (let i = 0; i < nu; i++) idx.push(ring(nv - 1, i), ring(nv - 1, i + 1), top);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setIndex(idx);
  g.computeVertexNormals();
  g.computeBoundingSphere();
  return g;
}
// 法线朝向检查：大多数法线应该背离几何中心（扫掠条、充棉片的走向可能让绕序反过来）
function fixWinding(g) {
  const P = g.attributes.position, N = g.attributes.normal, c = new THREE.Vector3(), v = new THREE.Vector3(), n = new THREE.Vector3();
  for (let i = 0; i < P.count; i++) c.add(v.fromBufferAttribute(P, i)); c.multiplyScalar(1 / P.count);
  let s = 0; for (let i = 0; i < P.count; i++) { v.fromBufferAttribute(P, i).sub(c); n.fromBufferAttribute(N, i); s += Math.sign(v.dot(n)); }
  if (s < 0) { const I = g.index.array; for (let k = 0; k < I.length; k += 3) { const t = I[k + 1]; I[k + 1] = I[k + 2]; I[k + 2] = t; } g.index.needsUpdate = true; g.computeVertexNormals(); }
  return g;
}
// 圆滚滚的团子：方向 d 上的半径由超椭球决定（上下、前后可以不一样大），再交给 deform 微调
// o: {a, aL, b, bBot, c, cBack, p, center:[x,y,z], deform(P, d)}
function blob(o, nu = 64, nv = 44) {
  const g = blobRaw(o, nu, nv); g.userData.regen = (a, b) => blobRaw(o, a, b); return g;
}
function blobRaw(o, nu, nv) {
  const a = o.a, aL = o.aL ?? a, b = o.b, bb = o.bBot ?? b, c = o.c, cb = o.cBack ?? c, p = o.p ?? 2, C = o.center || [0, 0, 0];
  const d = new THREE.Vector3();
  return surface((u, v, P) => {
    const th = u * TAU, ph = v * Math.PI - Math.PI / 2;
    d.set(Math.cos(ph) * Math.sin(th), Math.sin(ph), Math.cos(ph) * Math.cos(th));
    const ax = d.x >= 0 ? a : aL, by = d.y >= 0 ? b : bb, cz = d.z >= 0 ? c : cb;
    const r = Math.pow(Math.pow(Math.abs(d.x / ax), p) + Math.pow(Math.abs(d.y / by), p) + Math.pow(Math.abs(d.z / cz), p), -1 / p);
    P.copy(d).multiplyScalar(r);
    if (o.deform) o.deform(P, d, u, v);
    P.x += C[0]; P.y += C[1]; P.z += C[2];
  }, nu, nv);
}
// 软地板：y 低于 floor 的部分柔和地压平（毛绒玩具坐着时底部是平的）
const softFloor = (y, floor, k = 0.03) => floor + k * Math.log(1 + Math.exp((y - floor) / k));
// 车削体：轮廓点 [r, y]（从下极点到上极点），用平滑样条重采样；mod(θ, k) 可以给裙边加波浪
function revolve(pts, nu = 96, nv = 48, o = {}) {
  const g = revolveRaw(pts, nu, nv, o); g.userData.regen = (a, b) => revolveRaw(pts, a, b, o); return g;
}
function revolveRaw(pts, nu, nv, o) {
  const curve = new THREE.SplineCurve(pts.map(([r, y]) => new THREE.Vector2(r, y)));
  const prof = curve.getSpacedPoints(nv);
  prof[0].x = 0; prof[nv].x = 0;
  const zs = o.zScale ?? 1, zb = o.zBack ?? zs;
  return surface((u, v, P) => {
    const j = Math.round(v * nv), q = prof[j], th = u * TAU;
    let r = Math.max(0, q.x);
    if (o.mod) r *= o.mod(th, v, q);
    const cz = Math.cos(th);
    P.set(r * Math.sin(th), q.y, r * cz * (cz >= 0 ? zs : zb));
    if (o.deform) o.deform(P, th, v);
  }, nu, nv);
}
// 放样体：剖面行 [y, 半宽, 前深, 后深]（从下到上，首尾半宽为 0 = 极点），截面是超椭圆（指数 p）。
// 正面看到的轮廓就是"半宽"那一列，侧面看到的就是前深 / 后深——直接照设定图的正面、侧面剪影量出来。
function loft(rows, o = {}, nu = 72, nv = 48) {
  const g = loftRaw(rows, o, nu, nv); g.userData.regen = (a, b) => loftRaw(rows, o, a, b); return g;
}
function loftRaw(rows, o, nu, nv) {
  // 四个通道各自做 Catmull-Rom，再按 (半宽, y) 的弧长重采样，顶点分布均匀
  const n = rows.length, M = 400, dense = [];
  const cr = (a, b, c, d, f) => 0.5 * ((2 * b) + (-a + c) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (-a + 3 * b - 3 * c + d) * f * f * f);
  for (let s = 0; s <= M; s++) {
    const x = s / M * (n - 1), i = Math.min(n - 2, Math.floor(x)), f = x - i;
    const R = (k) => rows[clamp(k, 0, n - 1)];
    dense.push([0, 1, 2, 3].map((ch) => cr(R(i - 1)[ch], R(i)[ch], R(i + 1)[ch], R(i + 2)[ch], f)));
  }
  const acc = [0];
  for (let s = 1; s <= M; s++) acc.push(acc[s - 1] + Math.hypot(dense[s][0] - dense[s - 1][0], (dense[s][1] - dense[s - 1][1]) * 0.8));
  const L = acc[M], prof = [];
  for (let j = 0, s = 0; j <= nv; j++) { const want = j / nv * L; while (s < M - 1 && acc[s + 1] < want) s++; const f = clamp((want - acc[s]) / Math.max(1e-9, acc[s + 1] - acc[s]), 0, 1); prof.push(dense[s].map((v, ch) => v + (dense[s + 1][ch] - v) * f)); }
  prof[0][1] = 0; prof[nv][1] = 0;
  const p = o.p ?? 2.2, e = 2 / p, C = o.center || [0, 0, 0];
  return surface((u, v, P) => {
    const q = prof[Math.round(v * nv)], th = u * TAU, sn = Math.sin(th), cs = Math.cos(th);
    const X = Math.max(0, q[1]), Z = cs >= 0 ? Math.max(0, q[2]) : Math.max(0, q[3]);
    P.set(X * Math.sign(sn) * Math.pow(Math.abs(sn), e), q[0], Z * Math.sign(cs) * Math.pow(Math.abs(cs), e));
    if (o.deform) o.deform(P, th, v);
    P.x += C[0]; P.y += C[1]; P.z += C[2];
  }, nu, nv);
}
// 圈（两个方向都首尾相接，像发圈）：fn(u, v, out)
function ringSurface(fn, nu, nv) {
  const pos = new Float32Array(nu * nv * 3), idx = [];
  let o = 0;
  for (let i = 0; i < nu; i++) for (let j = 0; j < nv; j++) { fn(i / nu, j / nv, _P); pos[o++] = _P.x; pos[o++] = _P.y; pos[o++] = _P.z; }
  for (let i = 0; i < nu; i++) for (let j = 0; j < nv; j++) {
    const a = i * nv + j, b = ((i + 1) % nu) * nv + j, c = i * nv + (j + 1) % nv, d = ((i + 1) % nu) * nv + (j + 1) % nv;
    idx.push(a, b, d, a, d, c);
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setIndex(idx); g.computeVertexNormals(); g.computeBoundingSphere();
  return g;
}
// 管子：沿 k∈[0,1] 的中心线 center(k, out)，半径 radius(k)，两头半球形圆头
function tube(center, radius, nu = 18, nv = 40) {
  return sweep(center, { w: (k) => radius(k) * 2, t: (k) => radius(k) * 2 }, nu, nv);
}
/** 扫掠条：中心线 center(k, out)（k∈[0,1]，0 = 根部），截面是超椭圆：宽 w(k)、厚 t(k)、指数 p（2 = 椭圆，3~4 = 圆角扁条）；
 *  side(k, out) 给"宽"的方向（不给就用平行移动的框架）；两头是圆头（帽长约等于截面半径）。o.rootCap=false 时根部不收口（埋进身体里的那头） */
function sweep(center, o = {}, nu = 20, nv = 40) {
  const W = typeof o.w === 'function' ? o.w : () => o.w, Tk = typeof o.t === 'function' ? o.t : (o.t != null ? () => o.t : W);
  const p = o.p ?? 2, e = 2 / p, K = 96;
  const pts = [], T = [], S = [], B = [];
  for (let j = 0; j <= K; j++) { const v = new THREE.Vector3(); center(j / K, v); pts.push(v); }
  let len = 0; for (let j = 1; j <= K; j++) len += pts[j].distanceTo(pts[j - 1]);
  for (let j = 0; j <= K; j++) T.push(new THREE.Vector3().subVectors(pts[Math.min(K, j + 1)], pts[Math.max(0, j - 1)]).normalize());
  const side = new THREE.Vector3(), tmp = new THREE.Vector3();
  for (let j = 0; j <= K; j++) {
    if (o.side) o.side(j / K, side);
    else if (j === 0) { side.set(1, 0, 0); if (Math.abs(side.dot(T[0])) > 0.9) side.set(0, 0, 1); }
    else side.copy(S[j - 1]);
    tmp.copy(side).addScaledVector(T[j], -side.dot(T[j])).normalize();
    S.push(tmp.clone()); B.push(new THREE.Vector3().crossVectors(T[j], tmp).normalize());
  }
  const r0 = Math.max(W(0), Tk(0)) * 0.5, r1 = Math.max(W(1), Tk(1)) * 0.5;
  const eRoot = o.rootCap === false ? 0 : Math.min(0.35, r0 / len) * (o.capRoot ?? 1), eTip = Math.min(0.35, r1 / len) * (o.capTip ?? 1);
  const at = (k, out, arr) => { const x = clamp(k, 0, 1) * K, i = Math.min(K - 1, Math.floor(x)), f = x - i; return out.copy(arr[i]).lerp(arr[i + 1], f); };
  const c0 = new THREE.Vector3(), s0 = new THREE.Vector3(), b0 = new THREE.Vector3();
  const g = surface((u, v, P) => {
    const k = 1 - v;                                  // v=0 是尖端（下极点），v=1 是根部
    at(k, c0, pts); at(k, s0, S).normalize(); at(k, b0, B).normalize();
    const sT = eTip > 0 ? sat(v / eTip) : 1, sR = eRoot > 0 ? sat((1 - v) / eRoot) : 1;
    const ends = Math.min(Math.sqrt(sT * (2 - sT)), Math.sqrt(sR * (2 - sR)));
    const th = u * TAU, cs = Math.cos(th), sn = Math.sin(th);
    const hw = W(k) * 0.5 * ends, ht = Tk(k) * 0.5 * ends;
    P.copy(c0).addScaledVector(s0, hw * Math.sign(cs) * Math.pow(Math.abs(cs), e)).addScaledVector(b0, -ht * Math.sign(sn) * Math.pow(Math.abs(sn), e));
    if (o.deform) o.deform(P, k, th);
  }, nu, nv);
  // 绕序：截面点相对中心线的方向应该和法线同向
  { const Pp = g.attributes.position, Nn = g.attributes.normal, v = new THREE.Vector3(), n = new THREE.Vector3(); let sgn = 0;
    for (let j = 1; j < nv; j++) { at(1 - j / nv, c0, pts); for (let i = 0; i < nu; i += 3) { const id = 1 + (j - 1) * nu + i; v.fromBufferAttribute(Pp, id).sub(c0); n.fromBufferAttribute(Nn, id); sgn += Math.sign(v.dot(n)); } }
    if (sgn < 0) { const I = g.index.array; for (let q = 0; q < I.length; q += 3) { const t = I[q + 1]; I[q + 1] = I[q + 2]; I[q + 2] = t; } g.index.needsUpdate = true; g.computeVertexNormals(); } }
  return g;
}
/** 充棉片：两片布按轮廓缝起来、塞满棉花（耳朵、鳍、翅膀、脚、钳子……）。
 *  outline：闭合轮廓的控制点 [[x, y], …]（在 xy 平面上，相对 o.center 是"星形"——从中心看得到整圈），
 *  厚度 o.t（中心最厚处的半厚），o.tFront / o.tBack 可以前后不一样；边缘是一道圆润的缝。o.deform(P, s, u) 再弯一弯。 */
function pillow(outline, o = {}, nu = 64, nv = 26) {
  const g = pillowRaw(outline, o, nu, nv); g.userData.regen = (a, b) => pillowRaw(outline, o, a, b); return g;
}
function pillowRaw(outline, o, nu, nv) {
  // 轮廓：闭合 Catmull-Rom → 按弧长等距取 nu 个点
  const n = outline.length, M = nu * 8, dense = [];
  const cr = (a, b, c, d, f) => 0.5 * ((2 * b) + (-a + c) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (-a + 3 * b - 3 * c + d) * f * f * f);
  for (let s = 0; s < M; s++) { const x = s / M * n, i = Math.floor(x), f = x - i; const R = (k) => outline[((k % n) + n) % n]; dense.push([cr(R(i - 1)[0], R(i)[0], R(i + 1)[0], R(i + 2)[0], f), cr(R(i - 1)[1], R(i)[1], R(i + 1)[1], R(i + 2)[1], f)]); }
  const acc = [0]; for (let s = 1; s <= M; s++) acc.push(acc[s - 1] + Math.hypot(dense[s % M][0] - dense[s - 1][0], dense[s % M][1] - dense[s - 1][1]));
  const L = acc[M], bd = [];
  for (let i = 0, s = 0; i < nu; i++) { const want = i / nu * L; while (s < M - 1 && acc[s + 1] < want) s++; const f = (want - acc[s]) / Math.max(1e-9, acc[s + 1] - acc[s]), A = dense[s], Bp = dense[(s + 1) % M]; bd.push([A[0] + (Bp[0] - A[0]) * f, A[1] + (Bp[1] - A[1]) * f]); }
  let cx = 0, cy = 0; if (o.center) { cx = o.center[0]; cy = o.center[1]; } else { for (const q of bd) { cx += q[0]; cy += q[1]; } cx /= nu; cy /= nu; }
  // 到轮廓的距离（决定鼓起多高）
  const dist = (x, y) => { let m = 1e9; for (let i = 0; i < nu; i++) { const A = bd[i], Bp = bd[(i + 1) % nu], ex = Bp[0] - A[0], ey = Bp[1] - A[1], l2 = ex * ex + ey * ey || 1e-12; const t = clamp(((x - A[0]) * ex + (y - A[1]) * ey) / l2, 0, 1); m = Math.min(m, Math.hypot(x - A[0] - ex * t, y - A[1] - ey * t)); } return m; };
  const dmax = Math.max(1e-4, dist(cx, cy)), tF = o.tFront ?? o.t ?? 0.03, tB = o.tBack ?? o.t ?? 0.03, gam = o.full ?? 0.75, q = o.q ?? 0.85;
  // 极点在前后两面的中心；v 从背面中心 → 边缘缝线 → 正面中心
  const g = surface((u, v, P) => {
    const ph = v * Math.PI - Math.PI / 2, s = Math.pow(Math.cos(ph), q), front = ph > 0;
    const i = Math.round(u * nu) % nu, bx = bd[i][0], by = bd[i][1];
    const x = cx + (bx - cx) * s, y = cy + (by - cy) * s;
    const dn = clamp(dist(x, y) / dmax, 0, 1), xx = Math.pow(dn, gam), h = Math.sqrt(xx * (2 - xx));
    P.set(x, y, (front ? tF : -tB) * h);
    if (o.deform) o.deform(P, s, u, front);
  }, nu, nv);
  return fixWinding(g);
}
// 贴花：从宿主网格表面切下一块（只要正面、在窗口里的三角形），沿法线抬起一点，按局部切平面投影出 uv
const _ray = new THREE.Raycaster();
function surfacePoint(geo, x, y, dir = new THREE.Vector3(0, 0, -1), from = null) {
  const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
  mesh.updateMatrixWorld(true);
  const o = from ? from.clone() : new THREE.Vector3(x, y, 10);
  _ray.set(o, dir.clone().normalize());
  const hit = _ray.intersectObject(mesh, false)[0];
  if (!hit) return null;
  // 用顶点法线插值（比面法线平滑）
  const n = new THREE.Vector3();
  if (hit.face) {
    const nr = geo.attributes.normal, ia = hit.face.a, ib = hit.face.b, ic = hit.face.c, bc = new THREE.Vector3();
    THREE.Triangle.getBarycoord(hit.point, new THREE.Vector3().fromBufferAttribute(geo.attributes.position, ia), new THREE.Vector3().fromBufferAttribute(geo.attributes.position, ib), new THREE.Vector3().fromBufferAttribute(geo.attributes.position, ic), bc);
    n.set(0, 0, 0).addScaledVector(new THREE.Vector3().fromBufferAttribute(nr, ia), bc.x).addScaledVector(new THREE.Vector3().fromBufferAttribute(nr, ib), bc.y).addScaledVector(new THREE.Vector3().fromBufferAttribute(nr, ic), bc.z).normalize();
  }
  return { p: hit.point.clone(), n };
}
function cutDecal(geo, C, N, w, h, eps = 0.0035, roll = 0) {
  const up = Math.abs(N.y) > 0.95 ? new THREE.Vector3(0, 0, -1) : new THREE.Vector3(0, 1, 0);
  const T = new THREE.Vector3().crossVectors(up, N).normalize(), B = new THREE.Vector3().crossVectors(N, T);
  if (roll) { const q = new THREE.Quaternion().setFromAxisAngle(N, roll); T.applyQuaternion(q); B.applyQuaternion(q); }
  const P = geo.attributes.position, NR = geo.attributes.normal, I = geo.index;
  const out = [], nrm = [], uv = [], v = new THREE.Vector3(), n = new THREE.Vector3(), d = new THREE.Vector3();
  const inside = (i) => { v.fromBufferAttribute(P, i); d.subVectors(v, C); const x = d.dot(T) / w, y = d.dot(B) / h, z = d.dot(N); return Math.abs(x) < 0.62 && Math.abs(y) < 0.62 && z > -Math.max(w, h) * 0.7; };
  const cnt = I ? I.count : P.count;
  for (let t = 0; t < cnt; t += 3) {
    const ia = I ? I.getX(t) : t, ib = I ? I.getX(t + 1) : t + 1, ic = I ? I.getX(t + 2) : t + 2;
    if (!(inside(ia) || inside(ib) || inside(ic))) continue;
    // 背面的不要（薄的部位不会把另一面也切进来）
    n.fromBufferAttribute(NR, ia).add(d.fromBufferAttribute(NR, ib)).add(d.fromBufferAttribute(NR, ic)).normalize();
    if (n.dot(N) < 0.15) continue;
    for (const i of [ia, ib, ic]) {
      v.fromBufferAttribute(P, i); n.fromBufferAttribute(NR, i);
      d.subVectors(v, C);
      uv.push(d.dot(T) / w + 0.5, d.dot(B) / h + 0.5);
      v.addScaledVector(n, eps);
      out.push(v.x, v.y, v.z); nrm.push(n.x, n.y, n.z);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(out, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nrm, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.computeBoundingSphere();
  return g;
}

/* ───────── 材质：短绒布（光滑曲面 + 很细的绒粒 + 拼布 + 缝线），整个程序只编译一次，各自的颜色走 uniform ───────── */
const PANEL_N = 8;
const PLUSH_FRAG_PARS = /* glsl */`
varying vec3 vFurP;
uniform mat3 normalMatrix;
uniform vec4 uFur;          // x 绒粒凹凸 y 绒粒基础频率 z 颜色起伏 w 缝线深浅（1 = 正常，0.5 = 只有一半深、一半暗）
uniform vec4 uFuzz;         // x 绒毛壳抬起距离 y 浓度 z 阈值 w 频率（只在绒毛壳上用）
uniform int uPanelN;
uniform vec4 uPC[${PANEL_N}];   // 中心 xyz，w 类型：0 只换色 1 换色+缝线 2 水平缝线(y=c) 3 只有缝线 4 平面缝线（经线缝）
uniform vec4 uPR[${PANEL_N}];   // 半径 xyz（类型 4：平面法线），w 缝线宽
uniform vec3 uPA[${PANEL_N}];   // 拼布颜色
uniform vec4 uPB[${PANEL_N}];   // 渐变终色 rgb + 跨度（沿 y）；类型 4：(yMin, yMax, 过渡, 只画哪一面 0 两面 / 1 前 / -1 后)
uniform vec3 uSeamCol;
// 梯度噪声（带解析导数），不用 sin，没有格子感
vec3 fHash3(vec3 p3) { p3 = fract(p3 * vec3(0.1031, 0.1030, 0.0973)); p3 += dot(p3, p3.yxz + 33.33); return fract((p3.xxy + p3.yxx) * p3.zyx) * 2.0 - 1.0; }
vec4 fNoise(vec3 x) {
  vec3 i = floor(x), f = fract(x);
  vec3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  vec3 du = 30.0 * f * f * (f * (f - 2.0) + 1.0);
  vec3 ga = fHash3(i), gb = fHash3(i + vec3(1, 0, 0)), gc = fHash3(i + vec3(0, 1, 0)), gd = fHash3(i + vec3(1, 1, 0));
  vec3 ge = fHash3(i + vec3(0, 0, 1)), gf = fHash3(i + vec3(1, 0, 1)), gg = fHash3(i + vec3(0, 1, 1)), gh = fHash3(i + vec3(1, 1, 1));
  float va = dot(ga, f), vb = dot(gb, f - vec3(1, 0, 0)), vc = dot(gc, f - vec3(0, 1, 0)), vd = dot(gd, f - vec3(1, 1, 0));
  float ve = dot(ge, f - vec3(0, 0, 1)), vf = dot(gf, f - vec3(1, 0, 1)), vg = dot(gg, f - vec3(0, 1, 1)), vh = dot(gh, f - vec3(1, 1, 1));
  return vec4(va + u.x * (vb - va) + u.y * (vc - va) + u.z * (ve - va) + u.x * u.y * (va - vb - vc + vd) + u.y * u.z * (va - vc - ve + vg) + u.z * u.x * (va - vb - ve + vf) + (-va + vb + vc - vd + ve - vf - vg + vh) * u.x * u.y * u.z,
    ga + u.x * (gb - ga) + u.y * (gc - ga) + u.z * (ge - ga) + u.x * u.y * (ga - gb - gc + gd) + u.y * u.z * (ga - gc - ge + gg) + u.z * u.x * (ga - gb - ge + gf) + (-ga + gb + gc - gd + ge - gf - gg + gh) * u.x * u.y * u.z
    + du * (vec3(vb, vc, ve) - va + u.yzx * vec3(va - vb - vc + vd, va - vc - ve + vg, va - vb - ve + vf) + u.zxy * vec3(va - vb - ve + vf, va - vb - vc + vd, va - vc - ve + vg) + u.yzx * u.zxy * (-va + vb + vc - vd + ve - vf - vg + vh)));
}
const mat3 FUR_R2 = mat3(0.6, 0.0, -0.8, 0.48, 0.6, 0.36, 0.64, -0.8, 0.48);
const mat3 FUR_R3 = mat3(0.0, 0.8, 0.6, -0.6, 0.48, -0.64, -0.8, -0.36, 0.48);
`;
const PLUSH_FRAG_COLOR = /* glsl */`
  // ── 短绒：曲面不起伏（不要"橘子皮"），只有两层很细的绒粒：细绒（约 7 毫米一个起伏）和纤维（约 3 毫米），幅度很小；
  //    按屏幕上一个像素多大提前淡出，远看就是光滑的布面
  float furFw = length(fwidth(vFurP)) + 1e-6;
  float furF2 = uFur.y * 2.0, furF3 = uFur.y * 4.6;
  vec3 furS = vec3(1.0, 0.6, 1.0);                       // 顺毛：沿 y 拉长一点
  vec4 furN2 = fNoise(FUR_R2 * (vFurP * furS) * furF2 + 7.3);
  vec4 furN3 = fNoise(FUR_R3 * (vFurP * furS) * furF3 + 19.1);
  float furA2 = 1.0 - smoothstep(0.14, 0.5, furFw * furF2);
  float furA3 = 1.0 - smoothstep(0.14, 0.5, furFw * furF3);
  vec3 furG = (transpose(FUR_R2) * furN2.yzw) * furS * (0.016 * furA2) + (transpose(FUR_R3) * furN3.yzw) * furS * (0.026 * furA3);
  furG *= uFur.x;
  // ── 拼布分区和缝线（逐像素，边缘清晰；重叠的拼布之间不画缝）
  float pIns[${PANEL_N}]; float pD[${PANEL_N}]; vec3 pG[${PANEL_N}]; float pM[${PANEL_N}];
  for (int i = 0; i < ${PANEL_N}; i++) {
    pIns[i] = 0.0; pD[i] = 1e3; pG[i] = vec3(0.0, 1.0, 0.0); pM[i] = 1.0;
    if (i < uPanelN) {
      vec4 C = uPC[i]; vec4 R = uPR[i];
      if (C.w > 1.5 && C.w < 2.5) {
        pD[i] = vFurP.y - C.y;
      } else if (C.w > 3.5) {
        // 经线缝：过 C、法线 R.xyz 的平面和布面的交线；只画 y 在 [yMin, yMax] 的一段，可以只画前面或后面
        vec4 Bv = uPB[i];
        pD[i] = dot(vFurP - C.xyz, R.xyz); pG[i] = R.xyz;
        float m = smoothstep(Bv.x - Bv.z, Bv.x + Bv.z, vFurP.y) * (1.0 - smoothstep(Bv.y - Bv.z, Bv.y + Bv.z, vFurP.y));
        if (Bv.w > 0.5) m *= smoothstep(-0.015, 0.015, vFurP.z - C.z);
        else if (Bv.w < -0.5) m *= smoothstep(-0.015, 0.015, C.z - vFurP.z);
        pM[i] = m;
      } else {
        vec3 q = (vFurP - C.xyz) / R.xyz;
        float lq = max(length(q), 1e-4);
        vec3 gr = q / (lq * R.xyz);
        float gl = max(length(gr), 1e-4);
        pD[i] = (lq - 1.0) / gl; pG[i] = gr / gl;
        if (C.w < 1.5) {
          float aa = fwidth(pD[i]) * 0.75 + 1e-5;
          pIns[i] = 1.0 - smoothstep(-aa, aa, pD[i]);
          vec3 col = uPA[i];
          if (uPB[i].w > 0.0) col = mix(uPA[i], uPB[i].rgb, smoothstep(-uPB[i].w, uPB[i].w, vFurP.y - C.y));
          diffuseColor.rgb = mix(diffuseColor.rgb, col, pIns[i]);
        }
      }
    }
  }
  float seamK = 0.0; vec3 seamDir = vec3(0.0); float seamDd = 0.0, seamSw = 1.0;
  for (int i = 0; i < ${PANEL_N}; i++) {
    if (i < uPanelN && uPC[i].w > 0.5 && uPR[i].w > 0.0) {
      float other = 0.0;
      for (int j = 0; j < ${PANEL_N}; j++) if (j != i) other = max(other, pIns[j]);
      float sw = max(uPR[i].w, furFw * 0.9);
      float k = exp(-(pD[i] * pD[i]) / (sw * sw)) * (1.0 - other) * clamp(uPR[i].w / sw, 0.25, 1.0) * pM[i];
      if (k > seamK) { seamK = k; seamDir = pG[i]; seamDd = pD[i]; seamSw = sw; }
    }
  }
  if (seamK > 0.0) {
    // 缝进去的一道浅沟：颜色压暗一点 + 法线往沟里偏（两边的布微微鼓起）；uFur.w 控制深浅（水母伞盖只要一半）
    seamK *= uFur.w;
    diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * uSeamCol * 1.6, seamK * 0.36);
    furG += seamDir * (seamDd / seamSw) * seamK * 0.7;
  }
  // ── 颜色起伏：很淡的大块深浅（顺毛方向不同）+ 细绒明暗（均值为零，远近亮度一致）
  float furN1 = fNoise(vFurP * uFur.y * 0.2 + 3.1).x;
  // 绒面纹路：顺毛方向不同造成的柔和深浅（只改颜色，不改法线，所以不会像橘子皮那样起坑）
  float furNm = fNoise(FUR_R2 * (vFurP * furS) * uFur.y * 0.85 + 11.7).x;
  float furAm = 1.0 - smoothstep(0.3, 0.7, furFw * uFur.y * 0.85);
  // 最细的一层绒（约 2 毫米）：只改亮度 ±3%，近看才有，远处按像素大小淡出
  float furF4 = uFur.y * 9.5;
  float furN4 = fNoise(FUR_R3 * (vFurP * furS) * furF4 + 41.3).x;
  float furA4 = 1.0 - smoothstep(0.12, 0.42, furFw * furF4);
  diffuseColor.rgb *= 1.0 + uFur.z * (furN1 * 0.4 + furNm * 0.6 * furAm + furN2.x * 0.32 * furA2 + furN3.x * 0.5 * furA3) + furN4 * 0.06 * furA4;
`;
const PLUSH_FRAG_NORMAL = /* glsl */`
  {
    vec3 furV = isOrthographic ? vec3(0.0, 0.0, 1.0) : normalize(vViewPosition);
#ifdef FUZZ_SHELL
    // 绒毛壳：纤维噪声取自布面上的同一点，往外越来越稀，只在轮廓上显出一圈很短的细绒；正对着看完全透明
    float fzNv = abs(dot(normal, furV));
    float fzFib = 0.5 + 0.75 * fNoise(vFurP * uFuzz.w).x + 0.35 * fNoise(vFurP * uFuzz.w * 2.3 + 3.7).x;
    float fzFade = 1.0 - smoothstep(0.35, 0.8, furFw * uFuzz.w);
    // 只在掠射角（N·V 小于约 0.4）才显出来：轮廓边上一圈很淡的绒边，正面不会蒙一层雾
    float fzA = uFuzz.y * fzFade * smoothstep(0.55, 0.88, 1.0 - fzNv) * smoothstep(uFuzz.z - 0.06, uFuzz.z + 0.06, fzFib);
    if (fzA < 0.01) discard;
    diffuseColor.a *= fzA;
#endif
    vec3 furGv = normalMatrix * furG;
    normal = normalize(normal - (furGv - dot(furGv, normal) * normal));
  }
`;
const DEFORM_VERT_PARS = /* glsl */`
#ifdef USE_REST
attribute vec3 aRest;
#endif
uniform vec4 uFuzz;
varying vec3 vFurP;
`;
function plushOnBeforeCompile(m) {
  return (sh) => {
    Object.assign(sh.uniforms, m.userData.u);
    sh.vertexShader = sh.vertexShader
      .replace('#include <common>', '#include <common>\n' + DEFORM_VERT_PARS)
      .replace('#include <begin_vertex>', '#include <begin_vertex>\n#ifdef USE_REST\n  vFurP = aRest;\n#else\n  vFurP = position;\n#endif\n#ifdef FUZZ_SHELL\n  transformed += normalize(objectNormal) * uFuzz.x;\n#endif');
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', '#include <common>\n' + PLUSH_FRAG_PARS)
      .replace('#include <color_fragment>', '#include <color_fragment>\n' + PLUSH_FRAG_COLOR)
      .replace('#include <normal_fragment_maps>', '#include <normal_fragment_maps>\n' + PLUSH_FRAG_NORMAL);
  };
}
const PROG_KEY = 'plush-v41a2';
/** 毛绒布料（完全哑光：粗糙度 1、没有镜面高光，只有掠射角的绒面光泽 sheen）。
 *  o: {fur, freq, cvar, sheen, sheenRough, rough, panels:[{c:[x,y,z], r:[x,y,z], type, seam, color, color2, grad, tone, tone2}], rest} */
function plush(color, o = {}) {
  const m = new THREE.MeshPhysicalMaterial({
    color, roughness: o.rough ?? 1, metalness: 0, sheen: o.sheen ?? 1, sheenRoughness: o.sheenRough ?? 0.5,
    specularIntensity: o.spec ?? 0, envMapIntensity: o.env ?? 1,
  });
  m.userData.sheenMix = o.sheenMix ?? 0.5;
  m.userData.sheenGain = o.sheenGain ?? 0.75;
  m.sheenColor.set(o.sheenColor ?? mixS(color, '#FFFFFF', m.userData.sheenMix)).multiplyScalar(m.userData.sheenGain);
  const V4 = () => new THREE.Vector4(0, 0, 0, 0), panels = o.panels || [];
  const u = {
    uFur: { value: new THREE.Vector4(o.fur ?? 1, o.freq ?? 40, o.cvar ?? 0.12, o.seamK ?? 1) },
    uFuzz: { value: new THREE.Vector4(0, 0, 0, 0) },
    uPanelN: { value: Math.min(PANEL_N, panels.length) },
    uPC: { value: Array.from({ length: PANEL_N }, V4) }, uPR: { value: Array.from({ length: PANEL_N }, V4) },
    uPA: { value: Array.from({ length: PANEL_N }, () => new THREE.Color()) }, uPB: { value: Array.from({ length: PANEL_N }, V4) },
    uSeamCol: { value: new THREE.Color(o.seamColor ?? '#5a4a52') },
  };
  panels.slice(0, PANEL_N).forEach((p, i) => {
    const type = p.type ?? 1;
    u.uPC.value[i].set(p.c[0], p.c[1], p.c[2], type);
    if (type === 4) { const n = new THREE.Vector3(...(p.n || [1, 0, 0])).normalize(); u.uPR.value[i].set(n.x, n.y, n.z, p.seam ?? 0.005); u.uPB.value[i].set(p.y0 ?? -9, p.y1 ?? 9, p.fade ?? 0.03, p.side ?? 0); }
    else {
      u.uPR.value[i].set(p.r ? p.r[0] : 1, p.r ? p.r[1] : 1, p.r ? p.r[2] : 1, p.seam ?? 0.006);
      u.uPA.value[i].set(p.color || '#ffffff');
      if (p.color2) { const c2 = new THREE.Color(p.color2); u.uPB.value[i].set(c2.r, c2.g, c2.b, p.grad ?? 0.1); }
    }
  });
  m.userData.u = u;
  m.userData.panels = panels;
  m.userData.tone = o.tone || null;            // 换色时按哪种色调重算（base/cream/coral/…）
  m.userData.opts = o;
  if (o.rest) m.defines = { USE_REST: '' };
  m.onBeforeCompile = plushOnBeforeCompile(m);
  m.customProgramCacheKey = () => PROG_KEY + (o.rest ? '-rest' : '');
  return m;
}
// 绒毛壳：同一份几何沿法线抬起一点、半透明，只在轮廓上显出一圈细绒（颜色、拼布和本体共用 uniform）
function fuzzShell(base, len = 0.008, alpha = 0.6, thr = 0.5, freq = 260) {
  const m = new THREE.MeshPhysicalMaterial({
    color: base.color.clone(), roughness: base.roughness, metalness: 0, sheen: base.sheen, sheenRoughness: base.sheenRoughness,
    specularIntensity: 0, transparent: true, depthWrite: false,
  });
  m.sheenColor.copy(base.sheenColor);
  m.userData = Object.assign({}, base.userData, { u: Object.assign({}, base.userData.u, { uFuzz: { value: new THREE.Vector4(len, alpha, thr, freq) } }), shell: true });
  m.defines = Object.assign({}, base.defines || {}, { FUZZ_SHELL: '' });
  m.onBeforeCompile = plushOnBeforeCompile(m);
  m.customProgramCacheKey = () => PROG_KEY + '-shell' + (base.defines && base.defines.USE_REST !== undefined ? '-rest' : '');
  return m;
}
// 毡布（喙、脚、皇冠、星星发夹）：更密更平的细绒、光泽弱一些
const felt = (color, o = {}) => plush(color, Object.assign({ fur: 0.55, freq: 80, cvar: 0.05, sheen: 0.55, sheenRough: 0.7, rough: 1, sheenGain: 0.7 }, o));

/* ───────── 贴图：画在 canvas 上，转成颜色往透明区"渗出去"的 DataTexture（避免缩小时透明边发黑） ───────── */
function bakeTexture(canvas, { mip = true } = {}) {
  const w = canvas.width, h = canvas.height;
  const src = canvas.getContext('2d').getImageData(0, 0, w, h).data;
  const n = w * h, col = new Float32Array(n * 3), has = new Uint8Array(n);
  for (let i = 0; i < n; i++) { if (src[i * 4 + 3] > 40) { col[i * 3] = src[i * 4]; col[i * 3 + 1] = src[i * 4 + 1]; col[i * 3 + 2] = src[i * 4 + 2]; has[i] = 1; } }
  // 颜色往外渗 4 圈（边缘附近要准），再远的透明像素直接用整张图有色部分的平均色（给小级别的 mipmap 用）
  let cur = has, sr = 0, sg = 0, sb = 0, sn = 0;
  for (let i = 0; i < n; i++) if (has[i]) { sr += col[i * 3]; sg += col[i * 3 + 1]; sb += col[i * 3 + 2]; sn++; }
  for (let pass = 0; pass < 4; pass++) {
    const nx = cur.slice(); let any = false;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const i = y * w + x; if (cur[i]) continue;
      let r = 0, g = 0, b = 0, c = 0;
      for (let dy = -1; dy <= 1; dy++) { const yy = y + dy; if (yy < 0 || yy >= h) continue; for (let dx = -1; dx <= 1; dx++) { const xx = x + dx; if (xx < 0 || xx >= w) continue; const j = yy * w + xx; if (cur[j]) { r += col[j * 3]; g += col[j * 3 + 1]; b += col[j * 3 + 2]; c++; } } }
      if (c) { col[i * 3] = r / c; col[i * 3 + 1] = g / c; col[i * 3 + 2] = b / c; nx[i] = 1; any = true; }
    }
    cur = nx; if (!any) break;
  }
  if (sn) { const ar = sr / sn, ag = sg / sn, ab = sb / sn; for (let i = 0; i < n; i++) if (!cur[i]) { col[i * 3] = ar; col[i * 3 + 1] = ag; col[i * 3 + 2] = ab; } }
  const out = new Uint8Array(n * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = y * w + x, o = ((h - 1 - y) * w + x) * 4, a = src[i * 4 + 3];   // 上下翻转：贴图 v=0 在底部
    const solid = a > 40;
    out[o] = solid ? src[i * 4] : col[i * 3]; out[o + 1] = solid ? src[i * 4 + 1] : col[i * 3 + 1]; out[o + 2] = solid ? src[i * 4 + 2] : col[i * 3 + 2]; out[o + 3] = a;
  }
  const t = new THREE.DataTexture(out, w, h, THREE.RGBAFormat);
  t.colorSpace = THREE.SRGBColorSpace;
  t.generateMipmaps = mip; t.minFilter = mip ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter; t.magFilter = THREE.LinearFilter;
  t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.anisotropy = 4;
  t.needsUpdate = true;
  return t;
}
function bumpTexture(canvas) {
  const t = new THREE.CanvasTexture(canvas);
  t.colorSpace = THREE.NoColorSpace; t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.anisotropy = 4;
  return t;
}
const newCanvas = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; };

/* ── 刺绣：缎面针脚（斜向细线 + 边缘压暗），凸起图同时画 ── */
const INK = { base: '#231e28', hi: '#4c4456', lo: '#100d13' };
const WHITE = { base: '#f6f2ea', hi: '#ffffff', lo: '#d9d2c6' };
function stitchRand(seed) { const r = makeRng(seed); return r; }
// 画一块缎面绣：path(g) 定义形状；也在凸起图上画同样的形状
// o.k：针脚明暗对比（黑色缎面只要一半，近看才不像拉丝金属）；o.edge：边缘压暗的强度（小高光几乎不压，不然只剩针尖大）
function satin(g, b, path, th = INK, angle = 1.1, spacing = 2.6, seed = 7, o = {}) {
  const r = stitchRand(seed), W = g.canvas.width, H = g.canvas.height, L = Math.hypot(W, H);
  const kc = o.k ?? (th === INK || th === EI ? 0.5 : 1), ke = o.edge ?? 1;
  g.save(); path(g); g.fillStyle = th.base; g.fill(); g.clip();
  g.translate(W / 2, H / 2); g.rotate(angle);
  for (let x = -L; x < L; x += spacing) {
    const k = r();
    g.strokeStyle = k < 0.5 ? th.hi : th.lo; g.globalAlpha = (0.28 + r() * 0.32) * kc; g.lineWidth = spacing * (0.42 + r() * 0.2);
    g.beginPath(); g.moveTo(x, -L); g.lineTo(x + (r() - 0.5) * 2, L); g.stroke();
  }
  g.restore();
  // 边缘内侧压暗：缎面绣在边上往下压，中间鼓起来
  if (ke > 0) { g.save(); path(g); g.clip(); path(g); g.strokeStyle = `rgba(0,0,0,${0.32 * ke})`; g.lineWidth = 7 * Math.min(1, ke * 1.5); g.stroke(); path(g); g.strokeStyle = `rgba(0,0,0,${0.18 * ke})`; g.lineWidth = 14 * Math.min(1, ke * 1.5); g.stroke(); g.restore(); }
  if (b) {
    b.save(); b.filter = 'blur(2.2px)'; path(b); b.fillStyle = '#d8d8d8'; b.fill(); b.restore();
    b.save(); path(b); b.clip(); b.translate(W / 2, H / 2); b.rotate(angle); b.globalAlpha = 0.35;
    for (let x = -L; x < L; x += spacing) { b.strokeStyle = '#ffffff'; b.lineWidth = spacing * 0.4; b.beginPath(); b.moveTo(x, -L); b.lineTo(x, L); b.stroke(); }
    b.restore();
  }
}
// 画一道绣线（回针绣）：粗线 + 一节一节的高光（画眼睛时默认用当前的眼睛绣线色 EI）
function cord(g, b, path, width, th = EI) {
  g.save(); g.lineCap = 'round'; g.lineJoin = 'round';
  path(g); g.strokeStyle = th.base; g.lineWidth = width; g.stroke();
  path(g); g.setLineDash([width * 0.55, width * 0.35]); g.strokeStyle = th.hi; g.globalAlpha = 0.55; g.lineWidth = width * 0.38; g.stroke();
  g.setLineDash([]); g.globalAlpha = 1;
  g.restore();
  if (b) { b.save(); b.lineCap = 'round'; b.lineJoin = 'round'; b.filter = 'blur(1.6px)'; path(b); b.strokeStyle = '#e0e0e0'; b.lineWidth = width * 0.95; b.stroke(); b.restore(); }
}
const ell = (cx, cy, rx, ry, rot = 0) => (g) => { g.beginPath(); g.ellipse(cx, cy, rx, ry, rot, 0, TAU); };
function heartPath(cx, cy, s) {
  return (g) => { g.beginPath(); g.moveTo(cx, cy + s * 0.95); g.bezierCurveTo(cx - s * 1.45, cy + s * 0.05, cx - s * 0.95, cy - s * 1.15, cx, cy - s * 0.42); g.bezierCurveTo(cx + s * 0.95, cy - s * 1.15, cx + s * 1.45, cy + s * 0.05, cx, cy + s * 0.95); g.closePath(); };
}
function starPath(cx, cy, R, r, n = 5, rot = -Math.PI / 2) {
  return (g) => { g.beginPath(); for (let i = 0; i < n * 2; i++) { const a = rot + i * Math.PI / n, rr = i % 2 ? r : R; const x = cx + rr * Math.cos(a), y = cy + rr * Math.sin(a); i ? g.lineTo(x, y) : g.moveTo(x, y); } g.closePath(); };
}
// 小高光（白线绣的一个点）：边缘几乎不压暗
function glint(g, b, cx, cy, r, seed = 3) { satin(g, b, ell(cx, cy, r, r * 0.92), WHITE, 0.4, 1.8, seed, { edge: 0.15 }); }

/* 眼睛：每种画法一张 256×256（眼睛居中；U = 参考椭圆眼的半宽，贴花宽度 = 眼宽 × 256/(2U)）
   照设定图：黑色缎面竖椭圆，右上方一针白色绣线高光；表情眼（^^、><、X、爱心、星星）都是同样粗细的绣线 */
const EYE_S = 256, EYE_U0 = 42;
let EYE_U = EYE_U0, EYE_B = false;   // EYE_U：画眼睛时的单位（'g' 标记把表情线条放大）；EYE_B：画眉毛 / 大泪珠 / 半睁的无语眼（'b' 标记）
const EYE_GK = 1.5, EYE_GS = 1.85;
const EYE_GLYPH = new Set(['happy', 'closed', 'errL', 'errR', 'x', 'heart', 'star']);
const TEAR = { base: '#8cc7f0', hi: '#d4ecff', lo: '#5d9fd1' };
const LOVE = { base: '#d8343f', hi: '#f2737b', lo: '#a91f2b' };
const GOLD = { base: '#e9b53a', hi: '#ffe08a', lo: '#b98316' };
// 眼睛绣线色：默认近黑；小狐狸是深棕（设定图）。画眼睛贴图时临时切换 EI
const EYE_INKS = { ink: INK, brown: { base: '#3b2519', hi: '#6a4a39', lo: '#22140c' } };
let EI = INK;
// 一针高光：一小块白色缎面（略斜），约占眼宽的四分之一；边缘几乎不压暗，远看才是清楚的一个白点
function hiStitch(g, b, cx, cy, U, s = 1) { satin(g, b, ell(cx, cy, U * 0.21 * s, U * 0.25 * s, -0.35), WHITE, 0.4, 1.6, 3, { edge: 0.12 }); }
const EYE_DRAW = {
  oval(g, b) { const U = EYE_U; satin(g, b, ell(128, 128, U * 0.92, U * 1.24), EI, 1.15, 2.4, 11); hiStitch(g, b, 128 + U * 0.3, 128 - U * 0.54, U); },
  round(g, b) { const U = EYE_U; satin(g, b, ell(128, 128, U * 0.98, U * 1.14), EI, 1.15, 2.4, 13); hiStitch(g, b, 128 + U * 0.32, 128 - U * 0.46, U); },
  // 带睫毛的椭圆眼（企鹅）：外眼角上方一小撇
  lash(g, b) { EYE_DRAW.oval(g, b); },
  lashL(g, b) { EYE_DRAW.oval(g, b); const U = EYE_U; cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - U * 0.78, 128 - U * 0.78); c.quadraticCurveTo(128 - U * 1.1, 128 - U * 1.0, 128 - U * 1.32, 128 - U * 0.92); }, U * 0.2); },
  lashR(g, b) { EYE_DRAW.oval(g, b); const U = EYE_U; cord(g, b, (c) => { c.beginPath(); c.moveTo(128 + U * 0.78, 128 - U * 0.78); c.quadraticCurveTo(128 + U * 1.1, 128 - U * 1.0, 128 + U * 1.32, 128 - U * 0.92); }, U * 0.2); },
  // 惊讶：眼睛照常、略大一圈
  wide(g, b) { const U = EYE_U; satin(g, b, ell(128, 128, U * 1.04, U * 1.34), EI, 1.15, 2.4, 17); hiStitch(g, b, 128 + U * 0.34, 128 - U * 0.62, U, 1.1); },
  focusL(g, b) { EYE_DRAW._focus(g, b, 1); }, focusR(g, b) { EYE_DRAW._focus(g, b, -1); },
  _focus(g, b, side) {
    // 专注：上眼皮斜斜地压下来（眉头那侧低），一道绣线压边——认真、有点小倔强
    const U = EYE_U, yIn = 128 - U * 0.18, yOut = 128 - U * 0.62;
    const y0 = side > 0 ? yOut : yIn, y1 = side > 0 ? yIn : yOut;
    g.save(); b && b.save();
    const clip = (c) => { c.beginPath(); c.moveTo(0, 256); c.lineTo(0, y0 + (y0 - y1) * (128 / (U * 2.1))); c.lineTo(256, y1 - (y0 - y1) * (128 / (U * 2.1))); c.lineTo(256, 256); c.closePath(); c.clip(); };
    clip(g); b && clip(b);
    satin(g, b, ell(128, 132, U * 0.95, U * 1.2), EI, 1.15, 2.4, 19);
    g.restore(); b && b.restore();
    cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - U * 1.08, y0 - (y1 - y0) * 0.06); c.lineTo(128 + U * 1.08, y1 + (y1 - y0) * 0.06); }, U * 0.2);
    hiStitch(g, b, 128 + U * 0.28, 128 + U * 0.02, U, 0.85);
  },
  // 困：眼皮耷拉下来，只露出下半个眼珠
  half(g, b) {
    const U = EYE_U, lid = 128 + U * 0.12;
    g.save(); b && b.save();
    const clip = (c) => { c.beginPath(); c.rect(0, lid, 256, 256); c.clip(); };
    clip(g); b && clip(b);
    satin(g, b, ell(128, 132, U * 0.95, U * 1.16), EI, 1.15, 2.4, 21);
    g.restore(); b && b.restore();
    cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - U * 1.1, lid + 4); c.quadraticCurveTo(128, lid - U * 0.12, 128 + U * 1.1, lid + 4); }, U * 0.2);
  },
  happy(g, b) { const U = EYE_U; cord(g, b, (c) => { c.beginPath(); c.arc(128, 128 + U * 0.5, U * 0.92, Math.PI + 0.38, TAU - 0.38); }, U * 0.34); },
  closed(g, b) { const U = EYE_U; cord(g, b, (c) => { c.beginPath(); c.arc(128, 128 - U * 0.55, U * 0.92, 0.42, Math.PI - 0.42); }, U * 0.3); },
  line(g, b) {
    const U = EYE_U;
    if (EYE_B) {   // 无语：上眼皮压下来，只露出下半个眼珠，一道粗眼皮线压边（设定图）
      const lid = 128 - U * 0.1;
      g.save(); b && b.save();
      const clip = (c) => { c.beginPath(); c.rect(0, lid, 256, 256); c.clip(); };
      clip(g); b && clip(b);
      satin(g, b, ell(128, 128, U * 0.95, U * 1.2), EI, 1.15, 2.4, 25);
      g.restore(); b && b.restore();
      hiStitch(g, b, 128 + U * 0.3, 128 + U * 0.16, U, 0.7);
      cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - U * 1.12, lid + 2); c.lineTo(128 + U * 1.12, lid + 2); }, U * 0.3);
      return;
    }
    cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - U * 0.85, 132); c.lineTo(128 + U * 0.85, 132); }, U * 0.3);
  },
  // 担心：眼睛照常，上面一道内高外低的细眉（左眼 side=1，眉头在右）
  worriedL(g, b) { EYE_DRAW.oval(g, b); EYE_DRAW._brow(g, b, 1, 0.9); }, worriedR(g, b) { EYE_DRAW.oval(g, b); EYE_DRAW._brow(g, b, -1, 0.9); },
  _brow(g, b, side, k = 1) {
    const U = EYE_U, y = 128 - U * 1.95;
    cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - side * U * 1.0, y + U * 0.3 * k); c.quadraticCurveTo(128 + side * U * 0.1, y - U * 0.12 * k, 128 + side * U * 0.95, y - U * 0.42 * k); }, U * 0.42);
  },
  errL(g, b) { const U = EYE_U; cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - U * 0.7, 128 - U * 0.72); c.lineTo(128 + U * 0.6, 128); c.lineTo(128 - U * 0.7, 128 + U * 0.72); }, U * 0.32); },
  errR(g, b) { const U = EYE_U; cord(g, b, (c) => { c.beginPath(); c.moveTo(128 + U * 0.7, 128 - U * 0.72); c.lineTo(128 - U * 0.6, 128); c.lineTo(128 + U * 0.7, 128 + U * 0.72); }, U * 0.32); },
  x(g, b) { const U = EYE_U; cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - U * 0.68, 128 - U * 0.68); c.lineTo(128 + U * 0.68, 128 + U * 0.68); c.moveTo(128 + U * 0.68, 128 - U * 0.68); c.lineTo(128 - U * 0.68, 128 + U * 0.68); }, U * 0.3); },
  sadL(g, b) { EYE_DRAW._sad(g, b, 1); }, sadR(g, b) { EYE_DRAW._sad(g, b, -1); },
  _sad(g, b, side) {
    // 难过：眼睛照常（眉头那侧上沿略斜），右眼下面挂一滴浅蓝色的泪珠
    const U = EYE_U;
    g.save(); b && b.save();
    const clip = (c) => { c.beginPath(); c.moveTo(0, 256); c.lineTo(0, 128 - U * 1.05 - side * U * 0.3); c.lineTo(256, 128 - U * 1.05 + side * U * 0.3); c.lineTo(256, 256); c.closePath(); c.clip(); };
    clip(g); b && clip(b);
    satin(g, b, ell(128, 130, U * 0.92, U * 1.2), EI, 1.15, 2.4, 23);
    g.restore(); b && b.restore();
    hiStitch(g, b, 128 + U * 0.3, 128 - U * 0.5, U);
    if (EYE_B) EYE_DRAW._brow(g, b, side, 1);
    if (side < 0) {
      const T = U * (EYE_B ? 1.9 : 1), tx = 128 + U * 0.15, ty = 128 + U * (EYE_B ? 2.15 : 1.95);
      satin(g, b, (c) => { c.beginPath(); c.moveTo(tx, ty - T * 0.62); c.bezierCurveTo(tx + T * 0.44, ty - T * 0.08, tx + T * 0.4, ty + T * 0.4, tx, ty + T * 0.42); c.bezierCurveTo(tx - T * 0.4, ty + T * 0.4, tx - T * 0.44, ty - T * 0.08, tx, ty - T * 0.62); c.closePath(); }, TEAR, 0.3, 2.0, 29);
      hiStitch(g, b, tx - U * 0.12, ty + U * 0.04, U, 0.5);
    }
  },
  heart(g, b) { const U = EYE_U; satin(g, b, heartPath(128, 132, U * 1.12), LOVE, 0.9, 2.3, 37); },
  star(g, b) { const U = EYE_U; g.save(); g.lineJoin = 'round'; satin(g, b, starPath(128, 132, U * 1.32, U * 0.6, 5), GOLD, 0.7, 2.2, 41); g.restore(); },
};
/* 嘴巴：256×128（中心 128,52；M = 参考微笑的半宽）：都是细细的黑色回针绣；张嘴的里面是深红缎面加粉色舌头 */
const MOUTH_W = 256, MOUTH_H = 128, MOUTH_M = 40;
const MOUTH_IN = { base: '#a3343a', hi: '#c4505a', lo: '#7c2028' };
const TONGUE = { base: '#f08f98', hi: '#ffbcc3', lo: '#d66c78' };
const MW = 8;   // 嘴线粗细
let MOUTH_K = 1; const MOUTH_BIG = { laugh: 1.6, open: 1.5, o: 1.9, talk: 1.3, tongue: 1.15 };   // 'g' 标记：张嘴的嘴型放大（设定图的大笑 / 惊讶嘴比较大）
const MOUTH_DRAW = {
  smile(g, b) { const M = MOUTH_M * MOUTH_K; cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - M, 40); c.quadraticCurveTo(128, 84, 128 + M, 40); }, MW); },
  w(g, b) { const M = MOUTH_M * MOUTH_K; cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - M, 42); c.quadraticCurveTo(128 - M * 0.5, 76, 128, 46); c.quadraticCurveTo(128 + M * 0.5, 76, 128 + M, 42); }, MW * 0.95); },
  cat(g, b) { const M = MOUTH_M * MOUTH_K; cord(g, b, (c) => { c.beginPath(); c.moveTo(128, 20); c.lineTo(128, 46); c.moveTo(128 - M, 42); c.quadraticCurveTo(128 - M * 0.5, 76, 128, 46); c.quadraticCurveTo(128 + M * 0.5, 76, 128 + M, 42); }, MW * 0.9); },
  open(g, b) { MOUTH_DRAW._open(g, b, 0.8, 84); },
  laugh(g, b) { MOUTH_DRAW._open(g, b, 1.0, 100); },
  _open(g, b, wk, depth) {
    const M = MOUTH_M * MOUTH_K * wk;
    const path = (c) => { c.beginPath(); c.moveTo(128 - M, 34); c.quadraticCurveTo(128, 40, 128 + M, 34); c.bezierCurveTo(128 + M * 0.95, depth - 10, 128 + M * 0.35, depth + 2, 128, depth + 2); c.bezierCurveTo(128 - M * 0.35, depth + 2, 128 - M * 0.95, depth - 10, 128 - M, 34); c.closePath(); };
    satin(g, b, path, MOUTH_IN, 1.3, 2.2, 43);
    g.save(); path(g); g.clip(); satin(g, null, ell(128, depth + 4, M * 0.6, (depth - 34) * 0.42), TONGUE, 0.2, 2.0, 47); g.restore();
    cord(g, b, path, 6);
  },
  o(g, b) { const M = MOUTH_M * MOUTH_K; const path = ell(128, 56, M * 0.3, M * 0.36); satin(g, b, path, MOUTH_IN, 1.3, 2.1, 51); g.save(); path(g); g.clip(); satin(g, null, ell(128, 68, M * 0.24, M * 0.16), TONGUE, 0.2, 2.0, 52); g.restore(); cord(g, b, path, 5.5); },
  talk(g, b) { const M = MOUTH_M * MOUTH_K; const path = (c) => { c.beginPath(); c.moveTo(128 - M * 0.55, 40); c.quadraticCurveTo(128, 46, 128 + M * 0.55, 40); c.bezierCurveTo(128 + M * 0.5, 70, 128 + M * 0.2, 78, 128, 78); c.bezierCurveTo(128 - M * 0.2, 78, 128 - M * 0.5, 70, 128 - M * 0.55, 40); c.closePath(); }; satin(g, b, path, MOUTH_IN, 1.3, 2.1, 53); g.save(); path(g); g.clip(); satin(g, null, ell(128, 76, M * 0.36, M * 0.2), TONGUE, 0.2, 2.0, 55); g.restore(); cord(g, b, path, 5.5); },
  flat(g, b) { const M = MOUTH_M * MOUTH_K; cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - M * 0.5, 54); c.lineTo(128 + M * 0.5, 54); }, MW); },
  wavy(g, b) { const M = MOUTH_M * MOUTH_K; cord(g, b, (c) => { c.beginPath(); for (let i = 0; i <= 40; i++) { const x = 128 - M * 0.82 + (i / 40) * M * 1.64, y = 56 + Math.sin(i / 40 * TAU * 2) * 7; i ? c.lineTo(x, y) : c.moveTo(x, y); } }, MW * 0.9); },
  frown(g, b) { const M = MOUTH_M * MOUTH_K; cord(g, b, (c) => { c.beginPath(); c.moveTo(128 - M * 0.66, 68); c.quadraticCurveTo(128, 34, 128 + M * 0.66, 68); }, MW); },
  // 吓一跳：张开的"倒 U"小嘴
  shock(g, b) { const M = MOUTH_M * MOUTH_K; const path = (c) => { c.beginPath(); c.moveTo(128 - M * 0.5, 74); c.bezierCurveTo(128 - M * 0.5, 36, 128 + M * 0.5, 36, 128 + M * 0.5, 74); c.quadraticCurveTo(128, 66, 128 - M * 0.5, 74); c.closePath(); }; satin(g, b, path, MOUTH_IN, 1.3, 2.1, 61); cord(g, b, path, 5.5); },
  tongue(g, b) { const M = MOUTH_M * MOUTH_K; MOUTH_DRAW.smile(g, b); satin(g, b, (c) => { c.beginPath(); c.moveTo(128 - 14, 60); c.bezierCurveTo(128 - 16, 96, 128 + 16, 96, 128 + 14, 60); c.closePath(); }, TONGUE, 0.2, 2.0, 57); cord(g, null, (c) => { c.beginPath(); c.moveTo(128 - M, 40); c.quadraticCurveTo(128, 84, 128 + M, 40); }, MW); },
  tiny(g, b) { const path = ell(128, 54, 9, 7); satin(g, b, path, MOUTH_IN, 1.3, 2, 59); cord(g, b, path, 5); },
  none() {},
};
const TEX = new Map();
function faceTex(kind, key) {
  const id = kind + ':' + key;
  if (TEX.has(id)) return TEX.get(id);
  // 眼睛的键可以带绣线色：'oval|brown'
  const kp = String(key).split('|'), k0 = kp[0], ink = kp.find((x, i) => i && EYE_INKS[x]), kg = kp.includes('g'), kb = kp.includes('b');
  let W = EYE_S, H = EYE_S, draw = EYE_DRAW[k0] || EYE_DRAW.oval;
  if (kind === 'mouth') { W = MOUTH_W; H = MOUTH_H; draw = MOUTH_DRAW[kp[0]] || MOUTH_DRAW.smile; }
  if (kind === 'static') { const s = STATIC_DRAW[key]; W = s.w; H = s.h; draw = s.draw; }
  const c = newCanvas(W, H), b = newCanvas(W, H), g = c.getContext('2d'), bg = b.getContext('2d');
  bg.fillStyle = '#000'; bg.fillRect(0, 0, W, H);
  if (kind === 'eye') { EI = EYE_INKS[ink] || INK; if (kg) EYE_U = EYE_U0 / EYE_GK * (EYE_GLYPH.has(k0) ? EYE_GS : 1);  EYE_B = kb; }
  if (kind === 'mouth' && kp[1] === 'g') MOUTH_K = MOUTH_BIG[kp[0]] || 1;
  try { draw(g, bg); } finally { EI = INK; EYE_U = EYE_U0; EYE_B = false; MOUTH_K = 1; }
  const r = { map: bakeTexture(c), bump: bumpTexture(b) };
  TEX.set(id, r);
  return r;
}
/* 脸上不变的部分：腮红（毡片）、鼻子、胡须、额头条纹…… */
const BLUSH = '#ff8a9e';
// 腮红圆片只占贴图中间（半径 44/128），四周留 20 像素以上的透明边：缩到很小的 mipmap 时，边缘中点也不会带上粉色被拉成"＋"字
const BLUSH_R = 44, BLUSH_K = 58 / BLUSH_R;
const BROWN = { base: '#5a3a2a', hi: '#7c5642', lo: '#3b2418' };
const STATIC_DRAW = {
  blush: { w: 128, h: 128, draw(g, b) {
    // 毡布圆片：实心、边缘清楚、边上一圈剪裁压痕略深，表面有细细的毡毛（颜色由材质 tint 决定）
    const r = makeRng(61), R = BLUSH_R;
    g.save(); g.beginPath(); g.ellipse(64, 64, R, R, 0, 0, TAU); g.fillStyle = '#ffffff'; g.fill(); g.clip();
    for (let i = 0; i < 700; i++) { const a = r() * TAU, d = Math.sqrt(r()) * R; g.fillStyle = r() < 0.5 ? `rgba(255,255,255,${0.12 + r() * 0.18})` : `rgba(150,120,125,${0.03 + r() * 0.05})`; g.fillRect(64 + Math.cos(a) * d, 64 + Math.sin(a) * d, 1.3, 1.3); }
    const rim = g.createRadialGradient(64, 64, R * 0.76, 64, 64, R); rim.addColorStop(0, 'rgba(120,80,90,0)'); rim.addColorStop(1, 'rgba(120,80,90,0.14)'); g.fillStyle = rim; g.beginPath(); g.ellipse(64, 64, R, R, 0, 0, TAU); g.fill();
    g.restore();
    if (b) { b.save(); b.filter = 'blur(2px)'; b.beginPath(); b.ellipse(64, 64, R - 3, R - 3, 0, 0, TAU); b.fillStyle = '#9a9a9a'; b.fill(); b.restore(); }
  } },
  // 小熊鼻头：深棕色圆角倒三角（设定图），缎面绣 + 一针高光
  noseBear: { w: 128, h: 128, draw(g, b) { satin(g, b, (c) => { c.beginPath(); c.moveTo(22, 44); c.bezierCurveTo(24, 22, 104, 22, 106, 44); c.bezierCurveTo(106, 66, 78, 96, 64, 96); c.bezierCurveTo(50, 96, 22, 66, 22, 44); c.closePath(); }, BROWN, 0.25, 2.4, 71, { k: 0.6 }); glint(g, b, 46, 42, 10, 73); } },
  noseCat: { w: 128, h: 128, draw(g, b) { satin(g, b, (c) => { c.beginPath(); c.moveTo(34, 48); c.bezierCurveTo(36, 36, 92, 36, 94, 48); c.bezierCurveTo(92, 62, 72, 82, 64, 82); c.bezierCurveTo(56, 82, 36, 62, 34, 48); c.closePath(); }, { base: '#f08fa2', hi: '#ffc2cd', lo: '#d46a80' }, 0.25, 2.2, 75); } },
  noseFox: { w: 128, h: 128, draw(g, b) { satin(g, b, (c) => { c.beginPath(); c.moveTo(30, 50); c.bezierCurveTo(30, 30, 98, 30, 98, 50); c.bezierCurveTo(98, 70, 74, 90, 64, 90); c.bezierCurveTo(54, 90, 30, 70, 30, 50); c.closePath(); }, INK, 0.25, 2.4, 77); glint(g, b, 50, 46, 8, 79); } },
  whiskL: { w: 128, h: 128, draw(g, b) { for (const [y0, y1] of [[44, 34], [62, 60], [80, 88]]) cord(g, b, (c) => { c.beginPath(); c.moveTo(116, y0 + 4); c.quadraticCurveTo(70, (y0 + y1) / 2 - 2, 14, y1); }, 4.2); } },
  whiskR: { w: 128, h: 128, draw(g, b) { for (const [y0, y1] of [[44, 34], [62, 60], [80, 88]]) cord(g, b, (c) => { c.beginPath(); c.moveTo(12, y0 + 4); c.quadraticCurveTo(58, (y0 + y1) / 2 - 2, 114, y1); }, 4.2); } },
  dotsL: { w: 128, h: 128, draw(g, b) { for (const [x, y] of [[44, 50], [70, 44], [58, 70]]) satin(g, b, ell(x, y, 5, 5), INK, 0.4, 1.8, x + y); } },
  dotsR: { w: 128, h: 128, draw(g, b) { for (const [x, y] of [[84, 50], [58, 44], [70, 70]]) satin(g, b, ell(x, y, 5, 5), INK, 0.4, 1.8, x * y); } },
  stripes: { w: 256, h: 128, draw(g, b) {
    // 额头三道虎斑：粗粗的深色绣线块（上宽下尖），中间那道最长；实心填色再压几道顺向的针脚
    for (const [x, h, w] of [[128, 104, 50], [68, 82, 42], [188, 82, 42]]) {
      const y0 = 10, path = (c) => { c.beginPath(); c.moveTo(x - w / 2, y0 + 3); c.quadraticCurveTo(x, y0 - 4, x + w / 2, y0 + 3); c.quadraticCurveTo(x + w * 0.34, y0 + h * 0.6, x + w * 0.1, y0 + h); c.quadraticCurveTo(x, y0 + h + 7, x - w * 0.1, y0 + h); c.quadraticCurveTo(x - w * 0.34, y0 + h * 0.6, x - w / 2, y0 + 3); c.closePath(); };
      g.save(); path(g); g.fillStyle = '#ffffff'; g.fill(); g.clip(); g.strokeStyle = 'rgba(0,0,0,0.1)'; g.lineWidth = 1.5; for (let i = -7; i <= 7; i++) { g.beginPath(); g.moveTo(x + i * 3.6, 0); g.lineTo(x + i * 1.3, y0 + h); g.stroke(); } g.restore();
      if (b) { b.save(); b.filter = 'blur(1.5px)'; path(b); b.fillStyle = '#c8c8c8'; b.fill(); b.restore(); }
    }
  } },
  // 脸颊两道粗条纹：外侧粗、往里收尖（设定图），不是细细的胡须线
  cheekL: { w: 128, h: 128, draw(g, b) { STATIC_DRAW._cheek(g, b, 1); } },
  cheekR: { w: 128, h: 128, draw(g, b) { STATIC_DRAW._cheek(g, b, -1); } },
  _cheek(g, b, dir) {
    for (const [y, l, w] of [[46, 74, 24], [82, 62, 21]]) {
      const x0 = dir > 0 ? 14 : 114, x1 = x0 + dir * l;
      const path = (c) => { c.beginPath(); c.moveTo(x0, y - w / 2); c.quadraticCurveTo(x0 + dir * l * 0.55, y - w * 0.42, x1, y + 2); c.quadraticCurveTo(x0 + dir * l * 0.55, y + w * 0.42, x0, y + w / 2); c.quadraticCurveTo(x0 - dir * 5, y, x0, y - w / 2); c.closePath(); };
      g.save(); path(g); g.fillStyle = '#ffffff'; g.fill(); g.clip(); g.strokeStyle = 'rgba(0,0,0,0.1)'; g.lineWidth = 1.4; for (let i = -4; i <= 4; i++) { g.beginPath(); g.moveTo(x0, y + i * 3); g.lineTo(x1, y + i * 1.2); g.stroke(); } g.restore();
      if (b) { b.save(); b.filter = 'blur(1.4px)'; path(b); b.fillStyle = '#c4c4c4'; b.fill(); b.restore(); }
    }
  },
  // 鲸鱼肚皮的竖沟纹：上面散开、往肚子底下收拢
  vgrooves: { w: 256, h: 256, draw(g, b) { const th = { base: '#ffffff', hi: '#ffffff', lo: '#ffffff' }; for (let i = -3; i <= 3; i++) cord(g, b, (c) => { c.beginPath(); const x = 128 + i * 31; c.moveTo(x, 20); c.quadraticCurveTo(128 + i * 27, 132, 128 + i * 15, 236); }, 4.4, th); } },
  grooves: { w: 256, h: 128, draw(g, b) { for (let i = 0; i < 4; i++) cord(g, b, (c) => { c.beginPath(); const y = 30 + i * 22; c.moveTo(60 + i * 6, y); c.quadraticCurveTo(128, y + 16, 196 - i * 6, y); }, 4, { base: '#ffffff', hi: '#ffffff', lo: '#ffffff' }); } },
  scallops: { w: 256, h: 256, draw(g, b) { const th = { base: '#ffffff', hi: '#ffffff', lo: '#ffffff' }; for (let row = 0; row < 4; row++) for (let i = -2; i <= 2; i++) { const x = 128 + i * 40 + (row % 2) * 20, y = 50 + row * 42; if (Math.abs(x - 128) > 92 - row * 6) continue; cord(g, b, (c) => { c.beginPath(); c.moveTo(x - 14, y - 6); c.lineTo(x, y + 6); c.lineTo(x + 14, y - 6); }, 5, th); } } },
  tagLogo: { w: 128, h: 256, draw(g) { const r = makeRng(83); g.fillStyle = '#f4eee3'; g.fillRect(0, 0, 128, 256); for (let i = 0; i < 1400; i++) { g.fillStyle = r() < 0.5 ? 'rgba(255,255,255,.35)' : 'rgba(150,135,115,.10)'; g.fillRect(r() * 128, r() * 256, 1.4, 3); } g.strokeStyle = 'rgba(150,132,112,.42)'; g.setLineDash([7, 5]); g.lineWidth = 3; g.strokeRect(12, 12, 104, 232); g.setLineDash([]); g.fillStyle = 'rgba(197,92,67,.55)'; heartPath(64, 120, 12)(g); g.fill(); } },
};
// 贴花只在自己的贴图范围里显示：贴花网格切得比贴图大一圈（uv 约 −0.12～1.12），超出 [0,1] 的部分如果交给 ClampToEdge，
// 缩小到很小的 mipmap 时会把边上的颜色拉成一道道线（腮红的"＋"字就是这么来的）。这里按采样坐标直接淡出、丢掉。
const EMB_OBC = (sh) => {
  sh.fragmentShader = sh.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>
#ifdef USE_MAP
  { vec2 eq = min(vMapUv, 1.0 - vMapUv); diffuseColor.a *= smoothstep(0.0, 0.012, min(eq.x, eq.y)); if (diffuseColor.a < 0.004) discard; }
#endif`);
};
function embroideryMat(tex, o = {}) {
  const m = new THREE.MeshPhysicalMaterial({
    map: tex.map, bumpMap: tex.bump || null, bumpScale: o.bump ?? 2.2, roughness: o.rough ?? 0.85, metalness: 0, specularIntensity: 0.06,
    sheen: 0.35, sheenRoughness: 0.5, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -4,
    color: o.color || '#ffffff',
  });
  m.sheenColor.set(o.sheenColor || '#9a93a8');
  m.onBeforeCompile = EMB_OBC;
  m.customProgramCacheKey = () => 'emb-uvmask-1';
  return m;
}

/* ── 头顶的小图标（精灵，画在 FX 层，最后叠上去） ── */
const ICON = new Map();
function bubbleShape(g, kind = 'speech') {
  g.save();
  g.shadowColor = 'rgba(30,26,46,0.22)'; g.shadowBlur = 14; g.shadowOffsetY = 5;
  g.fillStyle = '#ffffff';
  if (kind === 'think') {
    g.beginPath(); for (const [x, y, r] of [[128, 104, 70], [78, 112, 46], [178, 112, 46], [104, 74, 44], [156, 76, 42]]) { g.moveTo(x + r, y); g.arc(x, y, r, 0, TAU); } g.fill();
    g.beginPath(); g.arc(70, 186, 15, 0, TAU); g.moveTo(54, 222); g.arc(46, 222, 9, 0, TAU); g.fill();
  } else {
    g.beginPath(); g.moveTo(60, 40); g.arcTo(212, 40, 212, 170, 56); g.arcTo(212, 170, 60, 170, 56); g.lineTo(104, 170); g.lineTo(78, 214); g.lineTo(84, 170); g.arcTo(44, 170, 44, 40, 56); g.arcTo(44, 40, 212, 40, 56); g.closePath(); g.fill();
  }
  g.restore();
}
const ICON_DRAW = {
  think1(g) { ICON_DRAW._think(g, 1); }, think2(g) { ICON_DRAW._think(g, 2); }, think3(g) { ICON_DRAW._think(g, 3); },
  _think(g, n) {
    // 奶油色毡布思考云（车线压边）+ 两个小圆点往下拖；云里的三个小点轮流亮
    const blobs = [[128, 100, 58], [84, 108, 40], [172, 108, 40], [108, 72, 38], [152, 74, 36], [128, 124, 46]];
    const shape = (c) => { c.beginPath(); for (const [x, y, r] of blobs) { c.moveTo(x + r, y); c.arc(x, y, r, 0, TAU); } c.moveTo(78 + 15, 182); c.arc(78, 182, 15, 0, TAU); c.moveTo(58 + 9, 214); c.arc(58, 214, 9, 0, TAU); };
    g.save(); g.shadowColor = 'rgba(40,32,24,0.2)'; g.shadowBlur = 12; g.shadowOffsetY = 5; shape(g); g.fillStyle = '#f6efe2'; g.fill(); g.restore();
    const r = makeRng(5); g.save(); shape(g); g.clip(); for (let i = 0; i < 900; i++) { g.fillStyle = r() < 0.5 ? 'rgba(255,255,255,.4)' : 'rgba(160,140,110,.12)'; g.fillRect(r() * 256, r() * 256, 1.6, 1.6); }
    g.lineWidth = 3; g.strokeStyle = 'rgba(165,145,115,.5)'; g.setLineDash([6, 5]);
    for (const [x, y, rr] of blobs) { g.beginPath(); g.arc(x, y, rr - 7, 0, TAU); g.stroke(); }
    g.restore();
    // 盖掉内部的车线：再铺一层云的内部
    g.save(); g.beginPath(); for (const [x, y, rr] of blobs) { g.moveTo(x + rr - 10, y); g.arc(x, y, rr - 10, 0, TAU); } g.fillStyle = '#f6efe2'; g.fill(); g.restore();
    for (let i = 0; i < 3; i++) { g.fillStyle = i < n ? '#8a8fa6' : '#dcd6ca'; g.beginPath(); g.arc(98 + i * 30, 104, 9, 0, TAU); g.fill(); }
  },
  dots(g) { bubbleShape(g); for (let i = 0; i < 3; i++) { g.fillStyle = '#7b829c'; g.beginPath(); g.arc(90 + i * 38, 106, 13, 0, TAU); g.fill(); } },
  idea(g) {
    bubbleShape(g);
    g.fillStyle = '#ffc93c'; g.beginPath(); g.arc(128, 92, 34, 0, TAU); g.fill();
    g.fillStyle = '#fff3c4'; g.beginPath(); g.arc(116, 82, 11, 0, TAU); g.fill();
    g.fillStyle = '#8a93ad'; g.beginPath(); g.roundRect(110, 122, 36, 12, 5); g.fill(); g.beginPath(); g.roundRect(114, 138, 28, 10, 5); g.fill();
    g.strokeStyle = '#ffc93c'; g.lineWidth = 7; g.lineCap = 'round'; for (const a of [-2.5, -1.57, -0.64]) { g.beginPath(); g.moveTo(128 + Math.cos(a) * 46, 92 + Math.sin(a) * 46); g.lineTo(128 + Math.cos(a) * 58, 92 + Math.sin(a) * 58); g.stroke(); }
  },
  question(g) { bubbleShape(g); g.fillStyle = '#5b63e6'; g.font = '900 104px "Segoe UI Variable Display","Segoe UI",system-ui,sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('?', 128, 110); },
  exclaim(g) { bubbleShape(g); g.fillStyle = '#f0a020'; g.beginPath(); g.roundRect(114, 54, 28, 70, 14); g.fill(); g.beginPath(); g.arc(128, 146, 15, 0, TAU); g.fill(); },
  alert(g) { bubbleShape(g); g.fillStyle = '#e5484d'; g.beginPath(); g.roundRect(114, 54, 28, 70, 14); g.fill(); g.beginPath(); g.arc(128, 146, 15, 0, TAU); g.fill(); },
  check(g) {
    g.save(); g.shadowColor = 'rgba(24,105,75,0.28)'; g.shadowBlur = 14; g.shadowOffsetY = 5;
    g.beginPath(); g.arc(128, 126, 88, 0, TAU); g.fillStyle = '#15996c'; g.fill(); g.restore();
    g.strokeStyle = '#ffffff'; g.lineWidth = 19; g.lineCap = g.lineJoin = 'round';
    g.beginPath(); g.moveTo(82, 126); g.lineTo(115, 158); g.lineTo(176, 94); g.stroke();
  },
  heart(g) {
    g.save(); g.shadowColor = 'rgba(180,40,70,0.3)'; g.shadowBlur = 16; g.shadowOffsetY = 6;
    heartPath(128, 134, 74)(g); const gr = g.createLinearGradient(0, 60, 0, 210); gr.addColorStop(0, '#ff7d93'); gr.addColorStop(1, '#e8405d'); g.fillStyle = gr; g.fill(); g.restore();
    g.fillStyle = 'rgba(255,255,255,0.85)'; g.beginPath(); g.ellipse(94, 98, 15, 10, -0.6, 0, TAU); g.fill();
  },
  star(g) {
    g.save(); g.shadowColor = 'rgba(200,130,0,0.32)'; g.shadowBlur = 14; g.shadowOffsetY = 5;
    g.lineJoin = 'round'; starPath(128, 132, 92, 44, 5)(g); g.fillStyle = '#ffc93c'; g.fill(); g.lineWidth = 18; g.strokeStyle = '#ffc93c'; g.stroke(); g.restore();
    g.fillStyle = 'rgba(255,255,255,0.8)'; g.beginPath(); g.ellipse(108, 104, 13, 8, -0.7, 0, TAU); g.fill();
  },
  sparkle(g) { g.fillStyle = '#ffd45a'; g.beginPath(); for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4 - Math.PI / 2, r = i % 2 ? 22 : 100; g.lineTo(128 + r * Math.cos(a), 128 + r * Math.sin(a)); } g.closePath(); g.fill(); },
  sweat(g) {
    g.save(); g.shadowColor = 'rgba(40,110,180,0.25)'; g.shadowBlur = 12; g.shadowOffsetY = 4;
    g.beginPath(); g.moveTo(128, 30); g.bezierCurveTo(186, 104, 196, 140, 194, 160); g.arc(128, 160, 66, 0, Math.PI); g.bezierCurveTo(60, 140, 70, 104, 128, 30); g.closePath();
    const gr = g.createLinearGradient(0, 30, 0, 226); gr.addColorStop(0, '#bfe6ff'); gr.addColorStop(1, '#6db8f2'); g.fillStyle = gr; g.fill(); g.restore();
    g.fillStyle = 'rgba(255,255,255,0.85)'; g.beginPath(); g.ellipse(104, 160, 13, 22, -0.35, 0, TAU); g.fill();
  },
  music(g) {
    g.fillStyle = '#5d6aa8'; g.save(); g.translate(128, 128);
    g.beginPath(); g.ellipse(-30, 52, 30, 22, -0.4, 0, TAU); g.fill(); g.beginPath(); g.ellipse(58, 34, 30, 22, -0.4, 0, TAU); g.fill();
    g.fillRect(-6, -78, 14, 132); g.fillRect(82, -96, 14, 132);
    g.beginPath(); g.moveTo(-6, -78); g.lineTo(96, -96); g.lineTo(96, -64); g.lineTo(-6, -46); g.closePath(); g.fill(); g.restore();
  },
  zzz(g) { g.fillStyle = '#9aa0b8'; g.font = '800 150px "Segoe UI Variable Display","Segoe UI",system-ui,sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('z', 128, 124); },
  // Zz 布标：奶油色小方枕，车线压边，深灰蓝的"Zz"绣字
  zztag(g) {
    g.save(); g.shadowColor = 'rgba(40,32,24,0.22)'; g.shadowBlur = 12; g.shadowOffsetY = 6; g.beginPath(); g.roundRect(40, 52, 176, 152, 30); g.fillStyle = '#f5eee1'; g.fill(); g.restore();
    const r = makeRng(9); g.save(); g.beginPath(); g.roundRect(40, 52, 176, 152, 30); g.clip(); for (let i = 0; i < 700; i++) { g.fillStyle = r() < 0.5 ? 'rgba(255,255,255,.4)' : 'rgba(160,140,110,.12)'; g.fillRect(40 + r() * 176, 52 + r() * 152, 1.6, 1.6); } g.restore();
    g.lineWidth = 3; g.strokeStyle = 'rgba(165,145,115,.55)'; g.setLineDash([6, 5]); g.beginPath(); g.roundRect(52, 64, 152, 128, 22); g.stroke(); g.setLineDash([]);
    g.fillStyle = '#5d6178'; g.font = '700 86px "Segoe UI Variable Display","Segoe UI",system-ui,sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('Zz', 128, 132);
  },
  bubble(g) { g.strokeStyle = 'rgba(160,200,240,0.95)'; g.lineWidth = 12; g.fillStyle = 'rgba(214,236,255,0.35)'; g.beginPath(); g.arc(128, 128, 96, 0, TAU); g.fill(); g.stroke(); g.fillStyle = 'rgba(255,255,255,0.9)'; g.beginPath(); g.ellipse(90, 88, 22, 13, -0.7, 0, TAU); g.fill(); },
  drop(g) { g.beginPath(); g.moveTo(128, 20); g.bezierCurveTo(196, 110, 204, 150, 200, 168); g.arc(128, 168, 72, 0, Math.PI); g.bezierCurveTo(52, 150, 60, 110, 128, 20); const gr = g.createLinearGradient(0, 20, 0, 240); gr.addColorStop(0, '#d3efff'); gr.addColorStop(1, '#79c3f5'); g.fillStyle = gr; g.fill(); g.fillStyle = 'rgba(255,255,255,0.8)'; g.beginPath(); g.ellipse(100, 170, 14, 24, -0.3, 0, TAU); g.fill(); },
  conf0(g) { ICON_DRAW._felt(g, '#f5a3b5'); }, conf1(g) { ICON_DRAW._felt(g, '#f6cf5a'); }, conf2(g) { ICON_DRAW._felt(g, '#8fc4f0'); }, conf3(g) { ICON_DRAW._felt(g, '#9ad7a8'); }, conf4(g) { ICON_DRAW._felt(g, '#c3a8ec'); },
  // 毡布彩纸：小长方片，边缘略毛
  _felt(g, col) { const r = makeRng(col.length * 7 + col.charCodeAt(2)); g.save(); g.translate(128, 128); g.rotate(0.3); g.beginPath(); g.roundRect(-62, -34, 124, 68, 10); g.fillStyle = col; g.fill(); g.clip(); for (let i = 0; i < 300; i++) { g.fillStyle = r() < 0.5 ? 'rgba(255,255,255,.3)' : 'rgba(0,0,0,.07)'; g.fillRect(-62 + r() * 124, -34 + r() * 68, 1.8, 1.8); } g.restore(); },
};
function iconTex(key) {
  if (ICON.has(key)) return ICON.get(key);
  const c = newCanvas(256, 256), g = c.getContext('2d');
  (ICON_DRAW[key] || ICON_DRAW.dots)(g);
  const t = bakeTexture(c);
  ICON.set(key, t);
  return t;
}
// 旧的图标名也认：'…' '💡' '!' '?' 'note' 'drop' 'star' 'z'
const ICON_ALIAS = { '…': 'dots', '💡': 'idea', '!': 'exclaim', '?': 'question', note: 'music', drop: 'sweat', z: 'zzz', think: 'think1', error: 'alert' };
// 精灵的贴图等第一次要显示时才画（省掉建角色时的卡顿）
function spriteOf(key, size) {
  const m = new THREE.Sprite(new THREE.SpriteMaterial({ map: null, transparent: true, depthWrite: false, depthTest: false, toneMapped: false }));
  m.scale.set(size, size, 1); m.layers.set(FX_LAYER); m.renderOrder = 10; m.visible = false; m.userData.key = key;
  m.onBeforeRender = () => { if (!m.material.map) { m.material.map = iconTex(m.userData.key); m.material.needsUpdate = true; } };
  return m;
}
function setSpriteKey(sp, key) { if (sp.userData.key !== key) { sp.userData.key = key; sp.material.map = iconTex(key); sp.material.needsUpdate = true; } }
// Zz 小枕头的布面：奶油色起毛的布、一圈虚线车缝、深灰蓝的"Zz"绣字
let PILLOW_TEX = null;
function pillowTex() {
  if (PILLOW_TEX) return PILLOW_TEX;
  const c = newCanvas(512, 384), g = c.getContext('2d'), r = makeRng(31);
  g.fillStyle = '#f4eee3'; g.fillRect(0, 0, 512, 384);
  for (let i = 0; i < 5200; i++) { g.fillStyle = r() < 0.5 ? 'rgba(255,255,255,.4)' : 'rgba(150,135,115,.11)'; g.fillRect(r() * 512, r() * 384, 2.2, 2.2); }
  g.lineWidth = 4; g.strokeStyle = 'rgba(160,140,112,.55)'; g.setLineDash([12, 9]); g.beginPath(); g.roundRect(34, 30, 444, 324, 44); g.stroke(); g.setLineDash([]);
  g.fillStyle = '#5d6178'; g.font = '700 190px "Segoe UI Variable Display","Segoe UI",system-ui,sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('Zz', 256, 196);
  PILLOW_TEX = bakeTexture(c); PILLOW_TEX.colorSpace = THREE.SRGBColorSpace;
  return PILLOW_TEX;
}
// 地面上的软影子（两层：贴地的深色核心 + 外圈柔和的过渡）
let SHADOW_TEX = null;
function shadowTex() {
  if (SHADOW_TEX) return SHADOW_TEX;
  const c = newCanvas(256, 256), g = c.getContext('2d');
  let gr = g.createRadialGradient(128, 128, 0, 128, 128, 126); gr.addColorStop(0, 'rgba(36,28,30,0.42)'); gr.addColorStop(0.5, 'rgba(36,28,30,0.2)'); gr.addColorStop(1, 'rgba(36,28,30,0)');
  g.fillStyle = gr; g.fillRect(0, 0, 256, 256);
  gr = g.createRadialGradient(128, 128, 0, 128, 128, 70); gr.addColorStop(0, 'rgba(30,22,26,0.5)'); gr.addColorStop(1, 'rgba(30,22,26,0)');
  g.fillStyle = gr; g.fillRect(0, 0, 256, 256);
  SHADOW_TEX = bakeTexture(c);
  return SHADOW_TEX;
}

/* ───────── 道具（毡布 / 木头，哑光） ───────── */
const PROP_GEO = {};
function crownGeo() {
  if (PROP_GEO.crown) return PROP_GEO.crown;
  // 一圈"跑道形"截面（圆头矩形）绕一周，高度随角度起伏出 5 个尖：整体是闭合、带厚度、边缘圆润的毡布皇冠
  const R = 0.15, h0 = 0.065, h1 = 0.065, t = 0.024, n = 5, NU = 180, NS = 28;
  const pos = [], idx = [];
  for (let i = 0; i < NU; i++) {
    const th = i / NU * TAU, H = h0 + h1 * Math.pow(0.5 + 0.5 * Math.cos(n * th), 3.4), rr = t / 2;
    const L1 = H - t, L2 = Math.PI * rr, Lp = 2 * L1 + 2 * L2;
    for (let j = 0; j < NS; j++) {
      let s = j / NS * Lp, r, y;
      if (s < L1) { r = R + rr; y = H - rr - s; }
      else if ((s -= L1) < L2) { const a = s / rr; r = R + rr * Math.cos(a); y = rr - rr * Math.sin(a); }
      else if ((s -= L2) < L1) { r = R - rr; y = rr + s; }
      else { s -= L1; const a = Math.PI + s / rr; r = R + rr * Math.cos(a); y = H - rr - rr * Math.sin(a); }
      pos.push(r * Math.sin(th), y, r * Math.cos(th));
    }
  }
  for (let i = 0; i < NU; i++) for (let j = 0; j < NS; j++) {
    const a = i * NS + j, b = ((i + 1) % NU) * NS + j, c = i * NS + (j + 1) % NS, d = ((i + 1) % NU) * NS + (j + 1) % NS;
    idx.push(a, c, d, a, d, b);
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx); g.computeVertexNormals();
  // 朝向检查：外侧法线应该朝外
  const nr = g.attributes.normal; if (nr.getZ(0) < 0) { for (let k = 0; k < idx.length; k += 3) { const tmp = idx[k + 1]; idx[k + 1] = idx[k + 2]; idx[k + 2] = tmp; } g.setIndex(idx); g.computeVertexNormals(); }
  g.userData = { R, h0, h1, n };
  PROP_GEO.crown = g;
  return g;
}
let PROP_MAT = null;
function propMats() {
  if (PROP_MAT) return PROP_MAT;
  PROP_MAT = {
    gold: felt('#E9B53E', { sheenColor: '#FFE3A0' }), birch: felt('#DDBE92', { fur: 0.2, freq: 140 }), pom: plush('#FFF6EC', { freq: 90, fuzz: 0.35 }), rose: felt('#E8677E'), sky: felt('#6FB4F0'),
    stick: felt('#F6F2EA', { fur: 0.25 }), cork: felt('#C9A06F', { fur: 0.4 }), wood: felt('#9B6B47', { fur: 0.35 }), rim: felt('#E3A14A'),
    cover: felt('#5F7FD6'), pages: felt('#FBF8F1', { fur: 0.15 }), keyBase: felt('#E3D7C1', { fur: 0.35 }), key: felt('#F3ECDF', { fur: 0.3, cvar: 0.03 }),
    glass: new THREE.MeshBasicMaterial({ color: '#E6F4FF', transparent: true, opacity: 0.22, depthWrite: false }),
  };
  return PROP_MAT;
}
function makeProp(name) {
  const M = propMats(), g = new THREE.Group(); g.name = 'prop-' + name;
  const add = (geo, mat, x = 0, y = 0, z = 0) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.castShadow = true; g.add(m); return m; };
  if (name === 'crown') {
    add(crownGeo(), M.gold);
  } else if (name === 'baton') {
    add(PROP_GEO.batonStick || (PROP_GEO.batonStick = revolve([[0, -0.05], [0.011, -0.046], [0.012, 0.0], [0.0095, 0.2], [0.0068, 0.36], [0.0055, 0.368], [0, 0.372]], 20, 30)), M.birch);
  } else if (name === 'paper') {
    const c = newCanvas(192, 256), x = c.getContext('2d');
    x.fillStyle = '#FBF6EC'; x.fillRect(0, 0, 192, 256);
    x.strokeStyle = '#9A958C'; x.lineWidth = 3.2; x.lineCap = 'round';
    for (let i = 0; i < 9; i++) { const y = 34 + i * 23, w = i === 8 ? 80 : 148 - ((i * 37) % 30); x.beginPath(); for (let k = 0; k <= 24; k++) { const xx = 22 + k / 24 * w, yy = y + Math.sin(k / 24 * w / 9) * 2.6; k ? x.lineTo(xx, yy) : x.moveTo(xx, yy); } x.stroke(); }
    const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
    const geo = PROP_GEO.paper || (() => { const p = new THREE.PlaneGeometry(0.24, 0.31, 10, 10), P = p.attributes.position; for (let i = 0; i < P.count; i++) { const xx = P.getX(i) / 0.12; P.setZ(i, 0.02 * xx * xx); } p.computeVertexNormals(); return (PROP_GEO.paper = p); })();
    const m = add(geo, new THREE.MeshStandardMaterial({ map: tex, roughness: 0.95, side: THREE.DoubleSide }));
    m.userData.paperTexture = tex;
    m.position.y = 0.13;
  } else if (name === 'lens') {
    const ring = PROP_GEO.lensRing || (PROP_GEO.lensRing = new THREE.TorusGeometry(0.085, 0.016, 18, 72));
    add(ring, M.rim, 0, 0.2, 0);
    const gl = add(new THREE.CircleGeometry(0.08, 48), M.glass, 0, 0.2, 0); gl.castShadow = false;
    add(PROP_GEO.lensHandle || (PROP_GEO.lensHandle = revolve([[0, -0.0], [0.02, 0.005], [0.022, 0.06], [0.016, 0.1], [0.012, 0.115], [0, 0.118]], 20, 16)), M.wood);
  } else if (name === 'book') {
    const cover = PROP_GEO.cover || (PROP_GEO.cover = blob({ a: 0.11, b: 0.14, c: 0.012, p: 6 }, 32, 20));
    const pages = PROP_GEO.pages || (PROP_GEO.pages = blob({ a: 0.1, b: 0.13, c: 0.022, p: 7 }, 32, 20));
    add(pages, M.pages, 0, 0.14, 0); add(cover, M.cover, 0, 0.14, -0.03); add(cover, M.cover, 0, 0.14, 0.03);
  } else if (name === 'keyboard') {
    // 设定图那种奶油色小键盘：圆角底座 + 四排方形键帽（毡布软边），最下面一排是长空格键
    add(PROP_GEO.kbBase || (PROP_GEO.kbBase = blob({ a: 0.25, b: 0.026, c: 0.106, p: 6, center: [0, 0, 0] }, 32, 12)), M.keyBase);
    const key = PROP_GEO.kbKey || (PROP_GEO.kbKey = blob({ a: 0.0175, b: 0.011, c: 0.0165, p: 4.6, center: [0, 0, 0] }, 10, 6));
    const KX = 0.0425, keys = [];
    for (let r = 0; r < 3; r++) for (let c = 0; c < 11; c++) keys.push([-0.2125 + c * KX + (r === 1 ? 0.008 : r === 2 ? 0.016 : 0), -0.066 + r * 0.042, 1]);
    for (const c of [0, 1, 9, 10]) keys.push([-0.2125 + c * KX, 0.06, 1]);
    keys.push([0, 0.06, 7.6]);
    const inst = new THREE.InstancedMesh(key, M.key, keys.length), m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), v = new THREE.Vector3(), sc = new THREE.Vector3();
    keys.forEach(([x, z, w], k) => { m4.compose(v.set(x, 0.03, z), q, sc.set(w, 1, 1)); inst.setMatrixAt(k, m4); });
    inst.castShadow = true; g.add(inst); g.userData.keys = inst;
  }
  return g;
}

/* ───────── 表情表 ───────── */
// eyes: 左右眼的画法（'open' = 物种默认眼形）；mouth：嘴型（物种可以替换）；blush：腮红浓淡
const FACE_SPEC = {
  normal: { eyes: ['open', 'open'], mouth: 'smile', blush: 1 },
  blink: { eyes: ['closed', 'closed'], mouth: 'smile', blush: 1 },
  happy: { eyes: ['happy', 'happy'], mouth: 'smile', blush: 1.25 },
  laugh: { eyes: ['happy', 'happy'], mouth: 'laugh', blush: 1.35 },
  surprised: { eyes: ['wide', 'wide'], mouth: 'o', blush: 0.9 },
  worried: { eyes: ['worriedL', 'worriedR'], mouth: 'smile', blush: 0.95 },
  focus: { eyes: ['focusL', 'focusR'], mouth: 'smile', blush: 0.9 },
  sleepy: { eyes: ['half', 'half'], mouth: 'o', blush: 0.9 },
  sad: { eyes: ['sadL', 'sadR'], mouth: 'frown', blush: 0.8 },
  error: { eyes: ['errL', 'errR'], mouth: 'wavy', blush: 1 },
  wink: { eyes: ['open', 'happy'], mouth: 'tongue', blush: 1.2 },
  love: { eyes: ['heart', 'heart'], mouth: 'smile', blush: 1.45 },
  x: { eyes: ['x', 'x'], mouth: 'smile', blush: 0.9 },
  line: { eyes: ['line', 'line'], mouth: 'flat', blush: 0.7 },
  star: { eyes: ['star', 'star'], mouth: 'smile', blush: 1.3 },
};
const BLINKABLE = new Set(['worriedL', 'worriedR', 'oval', 'round', 'wide', 'focusL', 'focusR', 'sadL', 'sadR', 'heart', 'star', 'half', 'lash', 'lashL', 'lashR']);
const TYPING = { beat: Motion.dur.base / 1000, phrase: 3.8, pause: 1.1, stagger: 0.618 };
const ERROR_SETTLE = 1.4;     // 出错只在入场时抖动，之后保持落定姿态
const LENS_GRIP = new THREE.Quaternion().setFromEuler(new THREE.Euler(0.25, 0, -0.6, 'ZXY'));
const lensTorsoQ = new THREE.Quaternion();

// 4/4 拍指挥图形（一小节：1 下、2 左、3 右、4 上，每拍之间有回弹）
const CONDUCT = [[0, -1], [-0.25, -0.42], [-0.78, -0.6], [-0.1, -0.18], [0.82, -0.62], [0.55, -0.08], [0.15, 0.28], [0.04, 0.5]];
function conductAt(beats) {
  const n = CONDUCT.length, x = ((beats * 2) % n + n) % n, i = Math.floor(x), f = x - i;
  const p0 = CONDUCT[(i - 1 + n) % n], p1 = CONDUCT[i], p2 = CONDUCT[(i + 1) % n], p3 = CONDUCT[(i + 2) % n];
  const cr = (a, b, c, d) => 0.5 * ((2 * b) + (-a + c) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (-a + 3 * b - 3 * c + d) * f * f * f);
  return [cr(p0[0], p1[0], p2[0], p3[0]), cr(p0[1], p1[1], p2[1], p3[1])];
}
const tap = (t, hz, ph) => Math.pow(Math.max(0, Math.sin(TAU * hz * t + ph)), 2);
const WAVE_ARM = { x: 0.75, z: 2.1 };   // 招手时手臂抬多少（物种可以用 this.waveArm 改）

function newPose() {
  return { y: 0, sq: 0, lx: 0, lz: 0, ry: 0, bx: 0, hx: 0, hy: 0, hz: 0,
    aL: new THREE.Vector3(), aR: new THREE.Vector3(), aLf: new THREE.Vector3(), aRf: new THREE.Vector3(),
    gait: 0, eL: new THREE.Vector2(), eR: new THREE.Vector2(), droop: 0, bend: 0, tail: new THREE.Vector3(), tailAmp: 0,
    claw: 0, beak: 0, face: 'normal', mouth: null, look: new THREE.Vector2(), lookFast: false, prop: null, prop2: null, crown: false,
    icon: null, breath: 1, swim: 0, flap: 0, x: {} };
}
function resetPose(P) {
  P.y = 0; P.sq = 0; P.lx = 0; P.lz = 0; P.ry = 0; P.bx = 0; P.hx = 0; P.hy = 0; P.hz = 0;
  P.aL.set(0, 0, 0); P.aR.set(0, 0, 0); P.aLf.set(0, 0, 0); P.aRf.set(0, 0, 0);
  P.gait = 0; P.eL.set(0, 0); P.eR.set(0, 0); P.droop = 0; P.bend = 0; P.tail.set(0, 0, 0); P.tailAmp = 0;
  P.claw = 0; P.beak = 0; P.face = 'normal'; P.mouth = null; P.look.set(0, 0); P.lookFast = false; P.prop = null; P.prop2 = null; P.crown = false;
  P.icon = null; P.breath = 1; P.swim = 0; P.flap = 0;
  const X = P.x; X.legs = 0; X.footTap = 0; X.air = 0; X.lev = 0; X.beat = null; X.cx = null; X.cy = null;
  X.hitL = 0; X.hitR = 0; X.motionScale = 1; X.lieK = 0; X.shL = null; X.shR = null;
}

/* ───────── 角色基类 ───────── */
class Critter {
  constructor(species, opts = {}) {
    this.species = species;
    this.kind = opts.kind || species;
    this.id = opts.id || null;
    this.typingOffset = (SEED - 1) * TYPING.stagger;
    this.seed = (SEED++ * 7919 + Math.floor(Math.random() * 100000)) >>> 0;
    this.rand = makeRng(this.seed);
    this.ph = this.rand() * 100;                       // 每只的相位不同，几只一起时动作不会整齐划一
    this.s = 0.7 * (opts.scale ?? 1);
    this.root = new THREE.Group(); this.root.name = 'critter-' + this.kind;
    this.turn = new THREE.Group(); this.root.add(this.turn);
    this.scaler = new THREE.Group(); this.scaler.scale.setScalar(this.s); this.turn.add(this.scaler);
    this.body = new THREE.Group(); this.scaler.add(this.body);
    this.torso = new THREE.Group(); this.body.add(this.torso);
    this.head = this.torso; this.headless = true;
    this.arms = []; this.legs = []; this.ears = []; this.tail = null;
    this.armRest = []; this.legRest = []; this.earRest = [];
    this.plushMats = [];                               // 要跟着主色换的布料
    this.decalMats = [];
    this.anchors = {};                                 // 道具挂点：hat、handR、handL、front
    this.props = {}; this.propK = {};
    this.state = 'idle'; this.prev = 'idle'; this.stateT = 0; this.t = 0;
    this.target = null; this.dest = null; this.path = null; this.onArrive = null;
    this.facing = 0; this.faceTo = 0; this.walkFace = 0;
    this.speed = 1.2; this.stride = 0.34; this.gaitKind = 'walk';
    this.vel = 0; this.walkK = 0; this.walkPhase = 0; this.moveDir = new THREE.Vector2();
    this.look = new THREE.Vector2(); this.lookTo = new THREE.Vector2(); this.lookExtT = -9; this.sacc = new THREE.Vector2(); this.saccT = 0;
    this.blinkAt = 1 + this.rand() * 3; this.blinkT = -9; this.eyeOpen = 1;
    this.faceOverride = null; this.faceNow = null; this.faceSwapT = -9; this.pendingEyes = null; this.eyeStyles = ['', '']; this.mouthStyle = '';
    this.shot = null;                                   // 一次性动作：celebrate / wave / poke / shock
    this.idleAct = null; this.idleNext = 2 + this.rand() * 3;
    this.levitate = false; this.forceIcon = null; this.forceProp = null; this.still = false;
    this.lean = { x: 0, z: 0 }; this.leanNow = { x: 0, z: 0 };
    this.forceCrown = false; this.reachUp = false;
    this.typingHit = 0; this.typingPause = false;
    this.offK = 0; this.offManual = 0;
    this.P = newPose();
    this.cur = { y: 0, lx: 0, lz: 0, ry: 0, bx: 0, hx: 0, hy: 0, hz: 0, aL: new THREE.Vector3(), aR: new THREE.Vector3() };
    this.sq = new Spring(0); this.earS = [new Spring(0), new Spring(0)]; this.earX = [new Spring(0), new Spring(0)]; this.bendS = new Spring(0); this.tailS = new Spring(0); this.tailS2 = new Spring(0);
    this.crownS = new Spring(0); this.lastBodyY = 0; this.bodyVy = 0;
    this.collide = null;                               // 工作室可以设：collide(position, radius) 把位置推出家具
    this.dims = { radius: 0.5, height: 1, top: 1 };    // 设计单位，子类填
    this.color = opts.color || SPECIES_COLOR[species];
    this.T = tones(this.color, species);
    // 地面软影子
    this.shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: shadowTex(), transparent: true, depthWrite: false, opacity: 0.9, toneMapped: false }));
    this.shadow.rotation.x = -Math.PI / 2; this.shadow.position.y = 0.004; this.shadow.renderOrder = 1; this.shadow.castShadow = false;
    this.scaler.add(this.shadow);
    this.shadowSize = [1, 1];
    // 头顶特效（世界尺寸，画在 FX 层）
    this.fx = new THREE.Group(); this.fx.name = 'fx'; this.root.add(this.fx);
    this.icon = spriteOf('dots', 0.3); this.fx.add(this.icon); this.iconShow = 0; this.iconKey = null;
    this.zs = [0, 1, 2].map((i) => { const z = spriteOf(i ? 'zzz' : 'zztag', 0.13); this.fx.add(z); return z; });
    this.stars = [0, 1, 2, 3, 4, 5].map(() => { const s = spriteOf('star', 0.11); this.fx.add(s); return s; });
    this.drop = spriteOf('sweat', 0.11); this.fx.add(this.drop);
    this.emoteSp = [spriteOf('heart', 0.24), spriteOf('heart', 0.24)]; this.emoteSp.forEach((e) => this.fx.add(e)); this.emotes = [];
    this.confetti = Array.from({ length: 14 }, (_, i) => { const c = spriteOf('conf' + (i % 5), 0.06); this.fx.add(c); return c; }); this.burstT = -9;
    this.notes = [0, 1, 2].map(() => { const n = spriteOf('music', 0.12); this.fx.add(n); return n; }); this.noteT = [-9, -9, -9];
    this.bubbles = []; this.bubblePool = Array.from({ length: 6 }, () => { const b = spriteOf('bubble', 0.06); this.fx.add(b); return b; });
    this.sprays = Array.from({ length: 10 }, () => { const d = spriteOf('drop', 0.05); this.fx.add(d); return d; }); this.sprayT = -9;
  }
  /* ── 接口（工作室依赖） ── */
  get topY() { return this.dims.top * this.s; }
  set topY(v) { this.dims.top = v / this.s; }
  get radius() { return this.dims.radius * this.s; }
  set radius(v) { this.dims.radius = v / this.s; }
  get height() { return this.dims.height * this.s; }
  set height(v) { this.dims.height = v / this.s; }
  get walking() { return !!this.target; }
  setState(s) {
    if (!STATES.includes(s)) s = 'idle';
    if (s === this.state) return this;
    this.prev = this.state; this.state = s; this.stateT = this.t || 0;
    this.typingHit = 0; this.typingPause = false;
    // 进入状态时的一次性反应：完成 → 庆祝；出错 → 吓一跳
    if (s === 'done') this.celebrate();
    else if (s === 'error') { this.shot = { kind: 'shock', t0: this.t, dur: 0.75 }; }
    else if (s === 'wave') this.shot = null;
    return this;
  }
  walkTo(x, z, then) { return this.walkPath([[x, z]], then); }
  walkPath(pts, then) {
    const list = (pts || []).map((p) => (Array.isArray(p) ? new THREE.Vector3(p[0], 0, p[1]) : new THREE.Vector3(p.x, 0, p.z != null ? p.z : p.y)));
    while (list.length > 1 && Math.hypot(list[0].x - this.root.position.x, list[0].z - this.root.position.z) < 0.02) list.shift();
    if (!list.length) { this.target = this.path = this.dest = null; if (then) then(this); return this; }
    this.dest = list[list.length - 1].clone();
    this.target = list.shift(); this.path = list; this.onArrive = then || null;
    return this;
  }
  stop() { this.target = this.path = this.dest = null; this.onArrive = null; return this; }
  faceAngle(a) { this.faceTo = a; return this; }
  lookAt2(x, y) { this.lookTo.set(clamp(x, -1, 1), clamp(y, -1, 1)); this.lookExtT = this.t || 0; if (Math.abs(x) + Math.abs(y) < 1e-4) this.lookExtT = -9; return this; }
  poke() { this.shot = { kind: 'poke', t0: this.t || 0, dur: 1.15 }; this.sq.kick(-2.6); if (this.rand() < 0.5) this.emote(this.rand() < 0.5 ? 'heart' : 'music'); return this; }
  wave() { this.shot = { kind: 'wave', t0: this.t || 0, dur: 1.9, wink: this.rand() < 0.35 }; return this; }
  celebrate() { this.shot = { kind: 'celebrate', t0: this.t || 0, dur: 2.6 }; this.burstT = this.t || 0; this.emote('star'); this.onCelebrate && this.onCelebrate(); return this; }
  emote(kind) {
    const k = ICON_ALIAS[kind] || kind;
    if (!ICON_DRAW[k]) return this;
    const sp = this.emoteSp[this.emotes.length % 2];
    setSpriteKey(sp, k);
    this.emotes = this.emotes.filter((e) => e.sp !== sp);
    this.emotes.push({ sp, t0: this.t || 0, x: (this.emotes.length ? -0.12 : 0.1) });
    return this;
  }
  setFace(f) { this.faceOverride = f && FACE_SPEC[f] ? f : null; return this; }
  setOff(k) { this.offManual = clamp(+k || 0, 0, 1); return this; }
  setColor(hex) { if (!hex) return this; this.color = hex; this.T = tones(hex, this.species); this.recolor(); return this; }
  hideFx() { for (const s of [this.icon, this.drop, ...this.zs, ...this.stars, ...this.emoteSp, ...this.confetti, ...this.notes, ...this.bubblePool, ...this.sprays]) s.visible = false; this.emotes = []; this.burstT = -9; this.sprayT = -9; this.bubbles = []; return this; }
  dispose() {
    const shared = new Set([...Object.values(PROP_GEO), ...Object.values(PROP_MAT || {})]);
    const owned = new Set([...this.plushMats, ...this.decalMats]);
    const collect = (o) => {
      if (o.isMesh) owned.add(o.geometry);
      if (o.isInstancedMesh) owned.add(o);
      if (o.material) owned.add(o.material);
      if (o.userData.paperTexture) owned.add(o.userData.paperTexture);
      for (const pair of Object.values(o.userData.texCache || {})) { owned.add(pair.map); owned.add(pair.bump); }
    };
    this.root.traverse(collect);
    for (const prop of Object.values(this.props)) if (!prop.parent) prop.traverse(collect);
    for (const resource of owned) if (!shared.has(resource)) resource.dispose();
  }

  /* ── 搭建用的小工具 ── */
  mat(tone, o = {}) {
    const m = plush(this.T[tone] || tone, Object.assign({ tone }, o));
    this.plushMats.push(m);
    return m;
  }
  part(geo, mat, parent, x = 0, y = 0, z = 0) { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.castShadow = true; m.receiveShadow = false; parent.add(m); return m; }
  // 给主要部位加一层绒毛壳（轮廓毛茸茸）
  fuzz(mesh, len = 0.011, alpha = 0.9, layers = 2) {
    const g0 = mesh.geometry, geo = g0.userData.regen ? (g0.userData.lowres || (g0.userData.lowres = g0.userData.regen(44, 30))) : g0;
    this.fuzzMeshes = this.fuzzMeshes || [];
    for (let i = 1; i <= layers; i++) {
      const k = i / layers, sm = fuzzShell(mesh.material, len * k, alpha * (1 - 0.3 * k), 0.4 + 0.25 * k, 230);
      sm.userData.tone = mesh.material.userData.tone;
      this.plushMats.push(sm);
      const s = new THREE.Mesh(geo, sm); s.castShadow = false; s.renderOrder = 5 + i; s.userData.fuzz = true; mesh.add(s);
      this.fuzzMeshes.push(s);
    }
    return mesh;
  }
  /** 细节档：'high'（近景，带轮廓绒毛）或 'low'（远景，省掉绒毛壳） */
  setDetail(level) { const on = level !== 'low'; for (const s of this.fuzzMeshes || []) s.visible = on; return this; }
  pivot(parent, x, y, z) { const g = new THREE.Group(); g.position.set(x, y, z); parent.add(g); return g; }
  recolor() {
    const T = this.T, off = this.offK;
    for (const m of this.plushMats) {
      const tone = m.userData.tone;
      const base = tone && T[tone] ? T[tone] : (m.userData.fixed || null);
      if (base) { const c = off > 0 ? mixS(base, GRAY, off * 0.82) : base; m.color.set(c); m.sheenColor.set(mixS(c, '#FFFFFF', m.userData.sheenMix ?? 0.62)).multiplyScalar(m.userData.sheenGain ?? 1.15); }
      const u = m.userData.u, ps = m.userData.panels || [];
      ps.forEach((p, i) => { if (i < PANEL_N && (p.type ?? 1) !== 4) { const pc = p.tone ? T[p.tone] : p.color; if (pc) u.uPA.value[i].set(off > 0 ? mixS(pc, GRAY, off * 0.85) : pc); if (p.tone2 || p.color2) { const c2 = new THREE.Color(p.tone2 ? T[p.tone2] : p.color2); u.uPB.value[i].x = c2.r; u.uPB.value[i].y = c2.g; u.uPB.value[i].z = c2.b; } } });
      u.uSeamCol.value.set(off > 0 ? mixS(T.seam, GRAY, off * 0.6) : T.seam);
    }
    // 贴花先取自己的颜色（腮红、绣花纹各不相同）再往灰里调
    for (const m of this.decalMats) { const own = m.userData.tint ? (T[m.userData.tint] || m.userData.tint) : '#ffffff'; m.color.set(off > 0 ? mixS(own, '#9a9ca6', off * 0.8) : own); }
  }
  // 脸：在宿主网格上切出眼睛、嘴巴、腮红等贴花
  buildFace(spec) {
    this.faceSpec = spec;
    const host = spec.host, geo = host.geometry;
    const at = (x, y) => surfacePoint(geo, x, y) || { p: new THREE.Vector3(x, y, 0.4), n: new THREE.Vector3(0, 0, 1) };
    const E = spec.eyes, pw = E.w * EYE_S / (2 * EYE_U) * (E.fx && E.fx.includes('g') ? EYE_GK : 1);
    this.eyeShape = E.shape || 'oval'; this.eyeShapeLR = E.lr || null; this.inkSfx = (E.ink ? '|' + E.ink : '') + (E.fx ? '|' + E.fx.split(',').join('|') : ''); this.mouthFx = spec.mouth && spec.mouth.fx ? '|' + spec.mouth.fx : '';
    this.eyeMeshes = [-1, 1].map((sx, i) => {
      const hit = at(sx * E.x, E.y);
      const g = cutDecal(geo, hit.p, hit.n, pw, pw, spec.eps ?? 0.004);
      g.userData.eye = { p: hit.p.clone(), n: hit.n.clone() };
      const m = embroideryMat(faceTex('eye', (E.lr ? E.lr[i] : this.eyeShape) + this.inkSfx), { bump: 2.4 });
      m.map = m.map.clone(); m.bumpMap = m.bumpMap.clone();
      const mesh = new THREE.Mesh(g, m); mesh.renderOrder = 4; mesh.castShadow = false; host.add(mesh);
      this.decalMats.push(m);
      mesh.userData.texCache = { [E.lr ? E.lr[i] : this.eyeShape]: { map: m.map, bump: m.bumpMap } };
      return mesh;
    });
    const EK = { round: [0.98, 1.14], oval: [0.92, 1.24], lash: [0.92, 1.24] }[this.eyeShape] || [0.92, 1.24];
    this.eyeInfo = { pw, x: E.x, y: E.y, w: E.w * EK[0], h: E.w * EK[1] };
    if (spec.mouth && spec.mouth.w) {
      const M = spec.mouth, mh = (spec.mouthHost || host), mg = mh.geometry, hit = surfacePoint(mg, M.x || 0, M.y) || { p: new THREE.Vector3(0, M.y, 0.4), n: new THREE.Vector3(0, 0, 1) };
      const w = M.w * MOUTH_W / (2 * MOUTH_M), h = w * MOUTH_H / MOUTH_W;
      // 嘴巴贴图中心在 (128, 52)：把窗口往下挪，让嘴巴落在指定的点上
      const C = hit.p.clone().addScaledVector(new THREE.Vector3(0, -1, 0), (64 - 52) / MOUTH_H * h);
      const g = cutDecal(mg, C, hit.n, w, h, spec.eps ?? 0.004);
      const m = embroideryMat(faceTex('mouth', 'smile'), { bump: 2.0 });
      const mesh = new THREE.Mesh(g, m); mesh.renderOrder = 3; mesh.castShadow = false; mh.add(mesh);
      this.decalMats.push(m); this.mouthMesh = mesh; this.mouthMap = M.map || {};
    }
    this.statics = [];
    for (const s of spec.statics || []) {
      const sh = s.host || host, sg = sh.geometry, hit = surfacePoint(sg, s.x, s.y, s.dir, s.from) || { p: new THREE.Vector3(s.x, s.y, 0.4), n: new THREE.Vector3(0, 0, 1) };
      // 腮红贴图里的圆片只占中间一部分（四周留透明边），贴花按比例放大，看到的圆片大小不变
      const def = STATIC_DRAW[s.key], bk = s.key === 'blush' ? BLUSH_K : 1, w = s.w * bk, h = (s.h ? s.h * bk : w * def.h / def.w);
      const g = cutDecal(sg, hit.p, hit.n, w, h, (spec.eps ?? 0.004) * 0.7, s.roll || 0);
      const m = embroideryMat(faceTex('static', s.key), { bump: 1.6, rough: s.key === 'blush' ? 1 : 0.8 });
      // 腮红不做凹凸：缩得很小时（工作室远景）凹凸会把边缘照成一圈锯齿；毡片的边由贴图里那圈压痕表现
      if (s.key === 'blush') { m.bumpMap = null; m.bumpScale = 0; m.sheen = 0.25; m.roughness = 1; m.specularIntensity = 0; m.opacity = 1; m.userData.tint = s.tint || spec.blushColor || '#F3A1A6'; m.color.set(m.userData.tint); }
      if (s.tint) { m.userData.tint = s.tint; m.color.set(this.T[s.tint] || s.tint); }
      const mesh = new THREE.Mesh(g, m); mesh.renderOrder = s.key === 'blush' ? 1 : 2; mesh.castShadow = false; sh.add(mesh);
      this.decalMats.push(m); this.statics.push(mesh);
      if (s.key === 'blush') (this.blushMats || (this.blushMats = [])).push(m);
    }
  }
  /** 两只眼睛的世界坐标中心和半宽 / 半高（米），头像页用 */
  eyeAnchors() {
    if (!this.eyeMeshes) return [];
    this.root.updateMatrixWorld(true);
    const E = this.eyeInfo;
    return this.eyeMeshes.map((m) => {
      const e = m.geometry.userData.eye, host = m.parent;
      const up = Math.abs(e.n.y) > 0.95 ? new THREE.Vector3(0, 0, -1) : new THREE.Vector3(0, 1, 0);
      const T = new THREE.Vector3().crossVectors(up, e.n).normalize(), B = new THREE.Vector3().crossVectors(e.n, T);
      const c = host.localToWorld(e.p.clone()), tx = host.localToWorld(e.p.clone().addScaledVector(T, E.w / 2)), by = host.localToWorld(e.p.clone().addScaledVector(B, E.h / 2));
      return { c, tx, by };
    });
  }
  eyeTex(i, style) {
    const mesh = this.eyeMeshes[i], cache = mesh.userData.texCache;
    if (!cache[style]) { const base = faceTex('eye', style + (this.inkSfx || '')); cache[style] = { map: base.map.clone(), bump: base.bump.clone() }; }
    return cache[style];
  }
  setEyes(styles) {
    for (let i = 0; i < 2; i++) {
      if (this.eyeStyles[i] === styles[i]) continue;
      const tx = this.eyeTex(i, styles[i]), m = this.eyeMeshes[i].material;
      m.map = tx.map; m.bumpMap = tx.bump; this.eyeStyles[i] = styles[i];
    }
  }
  setMouth(style) {
    if (!this.mouthMesh) { this.beakMouth = style; return; }   // 有喙的物种（猫头鹰、企鹅）：嘴型交给喙去张合
    const st = this.mouthMap[style] ?? style;
    if (st === this.mouthStyle) return;
    this.mouthStyle = st;
    this.mouthMesh.visible = st !== 'none';
    if (st !== 'none') { const tx = faceTex('mouth', st + (this.mouthFx || '')); this.mouthMesh.material.map = tx.map; this.mouthMesh.material.bumpMap = tx.bump; }
  }
  // 小布标：对折的一条奶油色布环（两层布、折边朝外、边上一圈车线），缝在侧面的接缝里，从缝里探出来、微微往下垂。
  // p / n：缝线上的点和那里的表面法线；大小约为身高的十分之一（设定图）
  addTag(parent, p, n, droop = 0.15, size = 1) {
    const tex = faceTex('static', 'tagLogo').map;
    const m = PROP_GEO.tagMat || (PROP_GEO.tagMat = (() => { const mm = new THREE.MeshPhysicalMaterial({ map: tex, color: '#F1E9DA', roughness: 1, metalness: 0, specularIntensity: 0, sheen: 0.45, sheenRoughness: 0.6 }); mm.sheenColor.set('#6f6a62'); return mm; })());
    const g = PROP_GEO.tag || (PROP_GEO.tag = (() => {
      const W = 0.06, H = 0.106, r = 0.012, pts = [];
      // 圆角长方形轮廓（x 从缝线 0 往外到折边 W）
      for (const [cx, cy, a0] of [[W - r, H / 2 - r, 0], [r, H / 2 - r, 90], [r, -H / 2 + r, 180], [W - r, -H / 2 + r, 270]]) for (let i = 0; i <= 3; i++) { const a = (a0 + i * 30) * (Math.PI / 180); pts.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]); }
      const q = pillow(pts, { t: 0.0042, full: 0.35, center: [W / 2, 0] }, 40, 10);
      const P = q.attributes.position, uv = new Float32Array(P.count * 2);
      for (let i = 0; i < P.count; i++) { uv[i * 2] = P.getX(i) / W; uv[i * 2 + 1] = P.getY(i) / H + 0.5; }
      q.setAttribute('uv', new THREE.BufferAttribute(uv, 2)); q.userData.shared = true; return q;
    })());
    const tag = new THREE.Mesh(g, m); tag.position.copy(p).addScaledVector(n, -0.007);
    const yaw = Math.atan2(-n.z, n.x);
    tag.rotation.set(0, yaw, -droop, 'YXZ'); tag.scale.setScalar(size); tag.castShadow = true; parent.add(tag);
    this.tag = tag;
    return tag;
  }
  /* ── 每帧 ── */
  update(t, dt) {
    if (!(dt > 0)) dt = 1 / 60;
    dt = Math.min(dt, 0.1);
    this.t = t;
    const age = t - this.stateT;
    const reduce = this.still || Motion.reduced;
    this.fixedPose = (this.state === 'reach' && reduce) || (this.state === 'error' && (reduce || age >= ERROR_SETTLE));
    if (this.shot && (this.fixedPose || t - this.shot.t0 > this.shot.dur)) this.shot = null;
    this.locomote(dt);
    // 朝向：转整个 root（和旧版一致，工作室走路时也会直接写 facing / root.rotation.y）
    const want = this.walkK > 0.25 ? this.walkFace : this.faceTo;
    this.facing = dampAngle(this.facing, want, this.walkK > 0.25 ? 9 : 6, dt);
    this.root.rotation.y = this.facing;
    // 螃蟹横着走：在里面再偏一个角度（不影响外面看到的 facing）
    this.turnOff = damp(this.turnOff || 0, (this.sideOff || 0) * smooth(this.walkK * 1.4), 7, dt);
    this.turn.rotation.y = this.turnOff;
    // 姿态
    const P = this.P; resetPose(P);
    this.posePass(P, t, dt, age);
    this.applyPose(P, t, dt);
    this.updateFace(P, t, dt);
    this.updateProps(P, t, dt);
    this.updateFx(P, t, dt, age);
    this.updateShadow(dt);
    // 离线变灰（state=off 自动，或工作室 setOff）
    const offTo = Math.max(this.offManual, this.state === 'off' ? 1 : 0);
    if (Math.abs(offTo - this.offK) > 0.002) { this.offK = damp(this.offK, offTo, 5, dt); if (Math.abs(offTo - this.offK) < 0.003) this.offK = offTo; this.recolor(); }
  }
  locomote(dt) {
    const p = this.root.position;
    if (this.target) {
      let dx = this.target.x - p.x, dz = this.target.z - p.z, dist = Math.hypot(dx, dz);
      const last = !this.path || !this.path.length;
      // 中途点提前转向，路线更圆滑
      if (!last && dist < Math.min(0.3, 0.4 * this.radius + 0.12)) { this.target = this.path.shift(); dx = this.target.x - p.x; dz = this.target.z - p.z; dist = Math.hypot(dx, dz); }
      const goal = last ? dist : dist + 1;
      const vmax = this.speed * (this.state === 'error' ? 0.6 : 1);
      const want = Math.min(vmax, Math.sqrt(2 * 2.2 * goal) + 0.05);        // 终点前按 2.2 m/s² 减速
      this.vel = damp(this.vel, want, 7, dt);
      if (dist < 0.004 || (last && dist <= this.vel * dt + 0.002)) {
        p.x = this.target.x; p.z = this.target.z;
        if (!last) this.target = this.path.shift();
        else { this.target = null; this.path = null; this.dest = null; const cb = this.onArrive; this.onArrive = null; this.vel = 0; if (cb) cb(this); }
      } else {
        const step = Math.min(dist, this.vel * dt);
        this.moveDir.set(dx / dist, dz / dist);
        p.x += this.moveDir.x * step; p.z += this.moveDir.y * step;
        if (this.collide) this.collide(p, this.radius);
        this.walkPhase += step / (this.stride * this.s) * TAU;
        const head = Math.atan2(this.moveDir.x, this.moveDir.y);
        this.walkFace = head; this.sideOff = this.walkFaceOffset(head);
      }
    } else this.vel = damp(this.vel, 0, 10, dt);
    if (this.state === 'walk' && !this.target) { this.walkPhase += dt * this.speed / (this.stride * this.s) * TAU * 0.8; }
    const k = this.state === 'walk' && !this.target ? 1 : clamp(this.vel / Math.max(0.2, this.speed * 0.5), 0, 1);
    this.walkK = damp(this.walkK, k, 8, dt);
  }
  walkFaceOffset() { return 0; }

  posePass(P, t, dt, age) {
    const st = this.state;
    const fn = this['pose_' + st] || this.pose_idle;
    fn.call(this, P, t, age, dt);
    if (this.still || this.fixedPose) P.breath = 0;
    if (this.avatar && this.avatarPose) this.avatarPose(P);
    // 呼吸
    P.sq += Math.sin(t * 2.1 + this.ph) * 0.011 * P.breath;
    if (this.walkK > 0.002) this.poseWalk(P, t, dt, this.walkK);
    if (this.levitate && !this.target) { const k = this.fixedPose ? 1 : smooth(age * 1.5); P.y += (0.26 + (this.fixedPose ? 0 : Math.sin(t * 1.4 + this.ph) * 0.045)) * k; P.droop -= 0.3 * k; P.lz += this.fixedPose ? 0 : Math.sin(t * 0.8) * 0.04 * k; P.x.lev = k; }
    if (this.shot) this.poseShot(P, t, dt, (t - this.shot.t0) / this.shot.dur);
    this.poseSpecies(P, t, dt, age);
  }
  /* 各状态的通用姿态（物种可以覆盖 pose_xxx） */
  pose_idle(P, t, age) {
    P.face = 'normal';
    P.tailAmp = 0.5;
    // 眼神游走
    if (t > this.saccT) { this.saccT = t + 0.8 + this.rand() * 2.4; this.sacc.set((this.rand() - 0.5) * 1.1, (this.rand() - 0.4) * 0.6); if (this.rand() < 0.35) this.sacc.set(0, 0); }
    P.look.copy(this.sacc); P.lookFast = true;
    if (this.still) P.look.set(0, 0);
    // 小动作：隔几秒挑一个
    if (!this.still) {
      if (!this.idleAct && t > this.idleNext) { const acts = this.idleActs || ['look']; this.idleAct = { name: acts[Math.floor(this.rand() * acts.length)], t0: t, dur: 1.6 }; this.idleAct.dur = (this.actDur && this.actDur[this.idleAct.name]) || 1.6; }
      if (this.idleAct) { const k = (t - this.idleAct.t0) / this.idleAct.dur; if (k >= 1) { this.idleAct = null; this.idleNext = t + 2.5 + this.rand() * 4; } else this.idleMove(P, this.idleAct.name, k, t); }
    }
  }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'look') { P.hy += Math.sin(k * TAU) * 0.35 * b * 1.4; P.look.x = Math.sin(k * TAU) * 0.8; }
    else if (name === 'hop') { P.y += Math.max(0, Math.sin(k * Math.PI * 2)) * 0.09; P.sq += (k < 0.12 ? -0.08 : k < 0.5 ? 0.05 : 0) * b; }
    else if (name === 'stretch') { P.sq += 0.07 * b; P.aL.z += 1.6 * b; P.aR.z += 1.6 * b; P.face = 'sleepy'; P.mouth = 'o'; }
    else if (name === 'happy') { P.face = 'happy'; P.lz += Math.sin(k * TAU * 2) * 0.06 * b; }
    else if (name === 'wiggle') { P.lz += Math.sin(k * TAU * 3) * 0.08 * b; P.face = 'happy'; }
    else if (name === 'tilt') { P.hz += 0.25 * b; P.look.set(0.3, 0.3); }
    else if (name === 'wave') { P.aR.z += 2.3 * b; P.aRf.z += Math.sin(k * TAU * 4) * 0.35 * b; P.face = 'happy'; }
  }
  pose_walk(P, t) { P.face = 'normal'; P.look.set(0, 0); }
  pose_run(P, t, age) {
    P.face = ((t + this.ph) % 7) > 5.6 ? 'focus' : 'normal'; P.lx += 0.1; P.hx += 0.1;
    const phase = (t + this.typingOffset) % (TYPING.phrase + TYPING.pause);
    const beat = phase / TYPING.beat, index = Math.floor(beat), moving = !(Motion.reduced || this.still);
    this.typingPause = moving && phase >= TYPING.phrase;
    this.typingHit = moving && !this.typingPause ? 1 - Motion.ease.standard(beat - index) : 0;
    if (index % 2) P.x.hitR = this.typingHit; else P.x.hitL = this.typingHit;
    // 悬空一段手长对应的角度；落指峰值恰好回到原来的键面。
    P.aL.x += 1.05 + this.typingAngle; P.aR.x += 1.05 + this.typingAngle; P.aL.z -= 0.2; P.aR.z -= 0.2;
    P.aLf.x -= P.x.hitL * this.typingAngle; P.aRf.x -= P.x.hitR * this.typingAngle;
    P.y += this.typingHit * 0.003; P.look.set(moving ? Math.sin(t * 0.9) * 0.35 : 0, -0.35);
    if (this.typingPause) { P.aL.x += 0.10; P.aR.x += 0.10; P.look.set(0.1, 0.25); P.hx -= 0.14; }
    P.mouth = this.typingPause ? 'o' : 'smile';
    P.prop = this.forceProp === 'keyboard' ? 'keyboard' : null;
    P.tailAmp = 0.3;
  }
  pose_think(P, t, age) {
    if (this.rig?.think) return this.poseThink(P, t, age);
    P.face = ((t + this.ph) % 7) > 6.2 ? 'focus' : 'normal';
    P.hz += 0.2 + Math.sin(t * 0.7) * 0.05; P.lz += 0.04;
    P.aR.x += 1.55; P.aR.z -= 0.55; P.aRf.x += Math.sin(t * 6) * 0.04;        // 托着下巴，指头点点
    P.aL.x += 0.25;
    P.look.set(-0.45 + Math.sin(t * 0.5) * 0.15, 0.55);
    P.icon = 'think';
    // 偶尔"有了！"
    const c = (t + this.ph * 3) % 9.5;
    if (c > 8.6) { P.face = 'happy'; P.y += bump((c - 8.6) / 0.9) * 0.05; if (!this._ideaShown || t - this._ideaShown > 5) { this._ideaShown = t; this.emote('idea'); } }
    P.tailAmp = 0.35;
  }
  pose_speak(P, t, age) {
    if (this.rig?.talk) return this.poseTalk(P, t, age);
    const ph = (t + this.ph) % 2.7, on = ph < 2.15;
    const syl = on ? Math.abs(Math.sin(t * 7.6 + Math.sin(t * 2.3) * 1.5)) : 0;
    P.face = ((t + this.ph) % 6) > 5.2 ? 'happy' : 'normal';
    P.mouth = on ? (syl > 0.45 ? 'talk' : 'smile') : 'smile';
    P.y += syl * 0.008; P.hx += -0.05 + syl * 0.05; P.hz += Math.sin(t * 1.3) * 0.06;
    const g = Math.floor((t + this.ph) / 2.7) % 3;
    if (g === 0) { P.aR.x += 1.0; P.aR.z += 0.5 + Math.sin(t * 2.6) * 0.25; P.aL.x += 0.2; }
    else if (g === 1) { P.aR.x += 0.9; P.aL.x += 0.9; P.aR.z += 0.7; P.aL.z += 0.7; P.aRf.z += Math.sin(t * 5.2) * 0.12; P.aLf.z += Math.sin(t * 5.2 + 1) * 0.12; }
    else { P.aR.x += 1.6; P.aR.z += 0.15; P.aRf.x += Math.sin(t * 6.5) * 0.12; P.aL.x += 0.15; }
    P.look.set(Math.sin(t * 0.6) * 0.25, 0.05);
    P.tailAmp = 0.6;
  }
  pose_mod(P, t, age) {
    const beats = (t + this.ph) * (100 / 60);
    const [cx, cy] = conductAt(beats);
    const bf = beats % 1, onBeat = Math.exp(-bf * 7);
    P.crown = true; P.prop = 'baton';
    P.aR.x += 1.45 + cy * 0.5; P.aR.z += 0.35 + cx * 0.42; P.aR.y += cx * 0.3;
    P.aL.x += 1.0 + Math.sin(beats * Math.PI * 0.5) * 0.12; P.aL.z += 0.55;
    P.lz += Math.sin(beats * Math.PI) * 0.035; P.y += onBeat * 0.012; P.hx += onBeat * 0.05 - 0.02;
    P.face = Math.floor(beats / 8) % 2 ? 'happy' : 'normal'; P.mouth = 'smile';
    P.look.set(cx * 0.3, 0.1);
    P.x.beat = bf; P.x.cx = cx; P.x.cy = cy;
    P.tailAmp = 0.7;
  }
  pose_wait(P, t, age) {
    P.face = 'normal';
    P.hy += Math.sin(t * 0.55 + this.ph) * 0.3; P.look.set(Math.sin(t * 0.55 + this.ph + 0.4) * 0.75, 0.05);
    P.aL.x -= 0.35; P.aR.x -= 0.35; P.aL.z -= 0.25; P.aR.z -= 0.25;
    P.x.footTap = tap(t, 1.8, 0);
    P.y += P.x.footTap * 0.004;
    const s = (t + this.ph) % 6.5;
    if (s > 5.6) { const k = (s - 5.6) / 0.9; P.sq -= bump(k) * 0.05; P.face = 'line'; P.lx += bump(k) * 0.05; }
    P.icon = 'dots';
    P.tailAmp = 0.4;
  }
  pose_review(P, t, age) {
    P.face = 'focus'; P.lx += 0.05;
    if (this.forceProp === 'lensOnly' || this.forceProp === 'lens' || !this.forceProp) {
      P.prop = 'lens'; P.prop2 = this.forceProp === 'lensOnly' ? null : 'paper';
      P.aR.x += 1.25; P.aR.z -= P.prop2 ? 0.3 : 0.05;
      if (P.prop2) { P.aL.x += 1.1; P.aL.z -= 0.35; }
      P.lx += 0.08; P.hx += 0.06;
      const line = ((t + this.ph) % 1.6) / 1.6;
      P.look.set(lerp(-0.25, 0.35, smooth(line)), -0.15); P.face = ((t + this.ph) % 6) > 5.2 ? 'surprised' : 'normal';
    } else {
      P.prop = this.forceProp === 'book' ? 'book' : 'paper';
      P.aR.x += 1.3; P.aL.x += 1.3; P.aR.z -= 0.32; P.aL.z -= 0.32; P.hx += 0.1;
      const line = ((t + this.ph) % 1.4) / 1.4, row = Math.floor((t + this.ph) / 1.4) % 5;
      P.look.set(line < 0.85 ? lerp(-0.5, 0.5, line / 0.85) : lerp(0.5, -0.5, (line - 0.85) / 0.15), 0.1 - row * 0.1);
      const nod = (t + this.ph) % 6; if (nod > 5.3) { P.hx += bump((nod - 5.3) / 0.7) * 0.12; P.face = 'normal'; }
    }
    P.tailAmp = 0.3;
  }
  pose_reach(P) {
    const up = this.reachUp;
    P.aL.set(up ? 2.65 : 1.42, 0, up ? 0.12 : 0.05); P.aR.copy(P.aL);
    P.hx = up ? -0.16 : 0; P.look.set(0, up ? 0.5 : 0);
    if (this.fixedPose) P.x.motionScale = 0;
  }
  pose_done(P, t, age) {
    P.face = 'happy'; P.mouth = 'smile';
    P.lz += Math.sin(t * 2.2) * 0.04;
    const c = (t + this.ph) % 3.4; if (c < 0.5) { P.y += Math.sin(c / 0.5 * Math.PI) * 0.05; }
    P.tailAmp = 1;
  }
  pose_error(P, t, age) {
    if (this.rig?.panic) return this.posePanic(P, t, age);
    const k = this.fixedPose ? 1 : smooth(age / 0.8);
    P.sq -= 0.06 * k; P.lx += 0.2 * k; P.hx += 0.1 * k; P.droop += 1 * k;
    P.aL.x -= 0.15; P.aR.x -= 0.15; P.aL.z -= 0.3 * k; P.aR.z -= 0.3 * k;
    const envelope = this.fixedPose ? 0 : 1 - Motion.damp(2.2, age);
    P.x.motionScale = envelope; P.breath = envelope;
    P.lz += Math.sin(age * 43) * envelope * 0.022; P.bx += Math.sin(age * 37) * envelope * 0.011;
    P.face = this.fixedPose ? 'error' : 'surprised'; if (!this.fixedPose) P.mouth = 'shock';
    P.icon = this.fixedPose ? null : 'alert';
    P.look.set(0, -0.3);
    P.tailAmp = 0.1 * envelope;
  }
  pose_sleep(P, t, age) {
    if (this.rig?.lie) return this.poseLie(P, t, age);
    const k = smooth(age / 1.2), br = Math.sin(t * 1.55 + this.ph);
    P.breath = 0; P.sq += (-0.1 + br * 0.03) * k; P.lx += 0.12 * k; P.hx += 0.1 * k; P.hz += 0.12 * k;
    P.aL.x += 0.2; P.aR.x += 0.2; P.aL.z -= 0.3; P.aR.z -= 0.3; P.droop += 0.7 * k;
    P.face = 'blink'; P.mouth = br > 0.6 ? 'o' : 'tiny';
    P.tailAmp = 0.05;
  }
  pose_off(P, t, age) {
    P.breath = 0.2; P.sq -= 0.05; P.lx += 0.08; P.droop += 0.8; P.face = 'line'; P.aL.z -= 0.25; P.aR.z -= 0.25; P.tailAmp = 0;
  }
  pose_wave(P, t, age) { const W = this.waveArm || WAVE_ARM; P.face = 'happy'; P.aR.z += W.z; P.aR.x += W.x; P.aRf.z += Math.sin(t * TAU * 2.2) * 0.38; P.lz -= 0.05; P.y += Math.abs(Math.sin(t * TAU * 1.1)) * 0.012; P.tailAmp = 1; }
  pose_poke(P, t, age) { const k = (age % 1.6) / 1.6; if (k < 0.05 && (!this._lastPoke || t - this._lastPoke > 1)) { this._lastPoke = t; this.sq.kick(-2.4); } P.face = 'laugh'; P.lz += Math.sin(t * 16) * 0.03 * Math.exp(-k * 3); P.tailAmp = 1; }
  // 走路：按步态叠加（物种设置 gaitKind）
  poseWalk(P, t, dt, k) {
    const ph = this.walkPhase, s = Math.sin(ph), c = Math.cos(ph);
    P.gait = k;
    const g = this.gaitKind;
    if (g === 'hop') {
      const hp = (ph / 2) % TAU, air = Math.max(0, Math.sin(hp));
      P.y += air * 0.13 * k; P.sq += (air > 0.05 ? 0.06 * air : -0.1 * Math.abs(Math.cos(hp))) * k; P.lx += 0.08 * k;
      P.droop -= 0.2 * k * air; P.x.air = air;
    } else if (g === 'waddle') {
      P.lz += s * 0.13 * k; P.y += Math.abs(s) * 0.02 * k; P.aL.z += (0.5 + c * 0.1) * k; P.aR.z += (0.5 - c * 0.1) * k; P.hz -= s * 0.06 * k;
    } else if (g === 'glide' || g === 'swim') {
      P.lx += 0.15 * k; P.swim = k;
    } else if (g === 'scuttle') {
      P.y += Math.abs(Math.sin(ph * 2)) * 0.012 * k; P.lz += Math.sin(ph * 2) * 0.03 * k; P.claw = 0.3;
      P.aL.z += 0.3 * k; P.aR.z += 0.3 * k;
    } else {   // walk / trot
      P.y += Math.abs(s) * 0.022 * k; P.lz += s * 0.035 * k; P.lx += 0.05 * k;
      P.aL.x += c * 0.45 * k; P.aR.x -= c * 0.45 * k;
    }
    P.tailAmp = Math.max(P.tailAmp, 0.6 * k);
    if (this.state === 'idle' || this.state === 'walk') P.look.set(0, 0);
  }
  poseShot(P, t, dt, k) {
    const kind = this.shot.kind;
    if (kind === 'celebrate') return this.celebratePose(P, k, t);
    if (kind === 'wave') { const b = smooth(k / 0.15) * smooth((1 - k) / 0.2), W = this.waveArm || WAVE_ARM; P.aR.z += W.z * b; P.aR.x += W.x * b; P.aRf.z += Math.sin(t * TAU * 2.4) * 0.38 * b; P.lz -= 0.06 * b; P.face = this.shot.wink ? 'wink' : 'happy'; P.hz -= 0.1 * b; return; }
    if (kind === 'poke') { P.face = 'laugh'; P.lz += Math.sin(k * 30) * 0.045 * (1 - k); P.hz += Math.sin(k * 18) * 0.05 * (1 - k); return; }
    if (kind === 'shock') { const b = bump(k); P.y += b * 0.07; P.lx -= b * 0.18; P.face = 'surprised'; P.aL.z += b * 0.9; P.aR.z += b * 0.9; P.droop -= b * 0.6; }
  }
  // 通用庆祝（物种覆盖成专属动作）
  celebratePose(P, k, t) {
    const j = Math.abs(Math.sin(k * Math.PI * 3)) * (1 - k * 0.4);
    P.y += j * 0.16; P.sq += (j > 0.1 ? 0.05 : -0.08); P.aL.z += 2.2; P.aR.z += 2.2; P.aLf.z += Math.sin(t * 20) * 0.2; P.aRf.z -= Math.sin(t * 20) * 0.2;
    P.ry += k < 0.6 ? smooth(k / 0.6) * TAU : TAU; P.face = k < 0.5 ? 'laugh' : 'star';
  }

  /* ───────── 六位新成员的四个动作（侧躺睡觉 / 双手捂脸 / 托腮 / 讲解挥手） ───────── */
  // 各物种在构造函数末尾调用 this.initRich(rig)：rig 里是四个动作的手臂角度等参数
  initRich(rig) {
    this.rig = rig;
    const L = rig.lie || {}, W = L.pw ?? 0.4, D = L.pd ?? 0.3, r = 0.05;
    const pts = []; for (const [cx, cy, a0] of [[W / 2 - r, D / 2 - r, 0], [-W / 2 + r, D / 2 - r, 90], [-W / 2 + r, -D / 2 + r, 180], [W / 2 - r, -D / 2 + r, 270]]) for (let i = 0; i <= 3; i++) { const a = (a0 + i * 30) * (Math.PI / 180); pts.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]); }
    const g = pillow(pts, { t: 0.04, full: 0.42, center: [0, 0] }, 56, 14);
    const P = g.attributes.position, uv = new Float32Array(P.count * 2);
    for (let i = 0; i < P.count; i++) { uv[i * 2] = P.getX(i) / W + 0.5; uv[i * 2 + 1] = P.getY(i) / D + 0.5; }
    g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    const m = PROP_GEO.pillowMat || (PROP_GEO.pillowMat = (() => { const mm = new THREE.MeshPhysicalMaterial({ map: pillowTex(), color: '#F6EFE2', roughness: 1, metalness: 0, specularIntensity: 0, sheen: 0.5, sheenRoughness: 0.6 }); mm.sheenColor.set('#7a7468'); return mm; })());
    const pg = new THREE.Group(); pg.visible = false; pg.name = 'zz-pillow';
    const mesh = new THREE.Mesh(g, m); mesh.castShadow = true; mesh.receiveShadow = false; pg.add(mesh);
    this.pillowMesh = mesh; this.pillowRoot = pg; this.scaler.add(pg);
    this.lieTab = null; this.lieK = 0; this.armBase = this.arms.map((a) => a.position.clone());
  }
  // 肩膀关节整体抬高 / 前移（短手臂够不着脸时用）：[x 向外, y 向上, z 向前]
  setSh(P, L, R, k = 1) { if (L) P.x.shL = L.map((v) => v * k); if (R) P.x.shR = R.map((v) => v * k); }
  rigAmt() { return this.still || Motion.reduced ? 0 : 1; }
  setArms(P, L, R) { if (L) { P.aL.x += L[0]; P.aL.y += L[1]; P.aL.z += L[2]; } if (R) { P.aR.x += R[0]; P.aR.y += R[1]; P.aR.z += R[2]; } }
  // 侧躺：身体倒向 −x（头在画面左边、脸朝镜头），头枕在 Zz 小枕头上；睡着时只有呼吸起伏
  poseLie(P, t, age) {
    const R = this.rig.lie, mv = this.rigAmt(), k = mv ? smooth(age / 1.1) : 1, br = mv ? Math.sin(t * 1.55 + this.ph) : 0;
    P.breath = 0; P.lz += R.th * k; P.lx += (R.lx || 0) * k; P.hz += (R.hz || 0) * k; P.hx += (R.hx || 0) * k; P.hy += (R.hy || 0) * k;
    this.setArms(P, R.armL && R.armL.map((v) => v * k), R.armR && R.armR.map((v) => v * k)); this.setSh(P, R.shL, R.shR, k);
    P.droop += (R.droop ?? 0.6) * k; P.face = 'blink'; P.mouth = br > 0.55 ? 'o' : 'tiny'; P.tailAmp = 0.05; P.x.lieK = k; P.x.br = br;
    if (R.extra) R.extra.call(this, P, k, t);
  }
  // 慌张：两只手捂在脸颊上，入场时小幅发抖，之后停住
  posePanic(P, t, age) {
    const R = this.rig.panic, k = this.fixedPose ? 1 : smooth(age / 0.45);
    const envelope = this.fixedPose ? 0 : 1 - Motion.damp(2.2, age);
    P.x.motionScale = envelope; P.breath = envelope; P.sq -= 0.02 * k;
    this.setArms(P, R.L.map((v) => v * k), R.R.map((v) => v * k)); this.setSh(P, R.shL, R.shR, k);
    P.hx += (R.hx || 0) * k; P.hz += (R.hz || 0) * k; P.lx += (R.lx || 0) * k; P.droop += (R.droop ?? 0.5) * k; P.y += (R.y || 0) * k;
    P.lz += Math.sin(age * 43) * envelope * 0.02; P.bx += Math.sin(age * 37) * envelope * 0.008;
    P.aLf.z += Math.sin(age * 51) * envelope * 0.05; P.aRf.z -= Math.sin(age * 47) * envelope * 0.05;
    P.face = this.fixedPose ? 'error' : 'surprised'; if (!this.fixedPose) P.mouth = 'shock';
    P.icon = this.fixedPose ? null : 'alert'; P.look.set(0, -0.15); P.tailAmp = 0.1 * envelope;
    if (R.extra) R.extra.call(this, P, k, t);
  }
  // 思考：一只手托腮，头微歪，眼神往上飘，偶尔眨眼
  poseThink(P, t, age) {
    const R = this.rig.think, mv = this.rigAmt(), k = mv ? smooth(age / 0.5) : 1;
    P.face = ((t + this.ph) % 7) > 6.2 && mv ? 'focus' : 'normal';
    P.hz += (R.hz ?? 0.2) * k + Math.sin(t * 0.7) * 0.03 * mv; P.hx += (R.hx || 0) * k; P.lz += 0.03 * k; P.lx += (R.lx || 0) * k;
    this.setArms(P, R.L.map((v) => v * k), R.R.map((v) => v * k)); this.setSh(P, R.shL, R.shR, k);
    P.aRf.x += Math.sin(t * 6) * 0.03 * mv;
    P.look.set(-0.45 + Math.sin(t * 0.5) * 0.12 * mv, 0.55); P.icon = 'think'; P.tailAmp = 0.35;
    const c = (t + this.ph * 3) % 9.5;
    if (mv && c > 8.6) { P.face = 'happy'; P.y += bump((c - 8.6) / 0.9) * 0.04; if (!this._ideaShown || t - this._ideaShown > 5) { this._ideaShown = t; this.emote('idea'); } }
    if (R.extra) R.extra.call(this, P, k, t);
  }
  // 讲解：嘴一开一合，一只手挥动
  poseTalk(P, t, age) {
    const R = this.rig.talk, mv = this.rigAmt(), k = mv ? smooth(age / 0.4) : 1;
    const on = mv ? ((t + this.ph) % 2.7) < 2.15 : true, syl = mv ? (on ? Math.abs(Math.sin(t * 7.6 + Math.sin(t * 2.3) * 1.5)) : 0) : 1;
    P.face = mv && ((t + this.ph) % 6) > 5.2 ? 'happy' : 'normal';
    P.mouth = on ? (syl > 0.45 ? 'talk' : 'smile') : 'smile';
    P.y += syl * 0.006 * mv; P.hx += (-0.04 + syl * 0.05 * mv) * k; P.hz += (R.hz ?? 0.04) * k + Math.sin(t * 1.3) * 0.04 * mv;
    this.setArms(P, R.L.map((v) => v * k), R.R.map((v) => v * k)); this.setSh(P, R.shL, R.shR, k);
    P.aRf.z += Math.sin(t * TAU * 1.5) * (R.swing ?? 0.3) * mv; P.aRf.x += Math.sin(t * TAU * 1.5 + 1.2) * (R.swingX ?? 0.1) * mv;
    P.look.set(Math.sin(t * 0.6) * 0.25 * mv, 0.05); P.tailAmp = 0.6;
    if (R.extra) R.extra.call(this, P, k, t);
  }
  // 躺倒时的落地：按当前躯干倾角查表（身体最低点刚好贴地，头压在枕头上，左右居中）
  buildLieTab() {
    const R = this.rig.lie, N = 10, tab = [], v = new THREE.Vector3(), eT = new THREE.Euler(), eH = new THREE.Euler(), mT = new THREE.Matrix4(), mH = new THREE.Matrix4(), mm = new THREE.Matrix4();
    const sepHead = this.head !== this.torso, hy = R.headY ?? 99;
    // 每个网格到"躯干 / 头"坐标系的静态矩阵（不含当前动画的旋转）
    const chain = (mesh) => { const M = new THREE.Matrix4(); let under = false; for (let o = mesh; o && o !== this.torso; o = o.parent) { if (o === this.head) { under = true; break; } o.updateMatrix(); M.premultiply(o.matrix); } return { M, under }; };
    const parts = [this.bodyMesh, this.headMesh && this.headMesh !== this.bodyMesh ? this.headMesh : null].filter(Boolean).map((mesh) => Object.assign(chain(mesh), { mesh, isHead: mesh === this.headMesh }));
    const headPos = sepHead ? this.head.position.clone() : new THREE.Vector3();
    for (let i = 0; i <= N; i++) {
      const k = i / N;
      eT.set((R.lx || 0) * k, 0, R.th * k + (sepHead ? 0 : (R.hz || 0) * k)); mT.makeRotationFromEuler(eT);
      if (R.tsc) mT.scale(v.set(lerp(1, R.tsc[0], k), lerp(1, R.tsc[1], k), lerp(1, R.tsc[2], k)));   // 躯干压扁 / 拉长（螃蟹侧躺时压成一块）
      eH.set((R.hx || 0) * k, (R.hy || 0) * k, (R.hz || 0) * k); mH.makeRotationFromEuler(eH).setPosition(headPos);
      let minAll = 1e9, minHead = 1e9, xmin = 1e9, xmax = -1e9, hxs = 0, hn = 0;
      for (const pt of parts) {
        mm.copy(mT); if (sepHead && pt.under) mm.multiply(mH); mm.multiply(pt.M);
        const pos = pt.mesh.geometry.attributes.position;
        for (let j = 0; j < pos.count; j += 2) {
          v.fromBufferAttribute(pos, j); const ly = v.y + pt.M.elements[13]; v.applyMatrix4(mm);
          minAll = Math.min(minAll, v.y); xmin = Math.min(xmin, v.x); xmax = Math.max(xmax, v.x);
          if (pt.isHead || ly > hy) { minHead = Math.min(minHead, v.y); hxs += v.x; hn++; }
        }
      }
      if (hn === 0) { minHead = minAll; hxs = xmin; hn = 1; }
      tab.push({ min: minAll, hmin: minHead, xc: (xmin + xmax) / 2, hx: hxs / hn, x0: xmin, x1: xmax });
    }
    this.lieTab = tab;
  }
  lieAt(k) {
    if (!this.lieTab) this.buildLieTab();
    const T = this.lieTab, x = clamp(k, 0, 1) * (T.length - 1), i = Math.min(T.length - 2, Math.floor(x)), f = x - i, a = T[i], b = T[i + 1], L = (p) => lerp(a[p], b[p], f);
    return { min: L('min'), hmin: L('hmin'), xc: L('xc'), hx: L('hx'), x0: L('x0'), x1: L('x1') };
  }
  applyRich(P, t, dt) {
    // 肩膀关节偏移（叠加在物种自己的肩位上；平滑过渡）
    const so = this.shOff || (this.shOff = [new THREE.Vector3(), new THREE.Vector3()]), fast = this.fixedPose || this.still || Motion.reduced;
    for (let i = 0; i < 2; i++) {
      const w = i ? P.x.shR : P.x.shL, sx = i ? 1 : -1, tx = w ? w[0] * sx : 0, ty = w ? w[1] : 0, tz = w ? w[2] : 0;
      if (fast) so[i].set(tx, ty, tz); else { const q = Motion.damp(11, dt); so[i].x = lerp(so[i].x, tx, q); so[i].y = lerp(so[i].y, ty, q); so[i].z = lerp(so[i].z, tz, q); }
      if (!this.shoulderRest) this.arms[i].position.copy(this.armBase[i]);
      this.arms[i].position.add(so[i]);
      if (i && this.shoulderRest) (this._sa1 || (this._sa1 = new THREE.Vector3())).copy(so[1]);
    }
    const R = this.rig.lie; if (!R) { this.pillowRoot.visible = false; this.lieK = 0; this.shadowLie = 0; return; }
    const C = this.cur, kk = this.state === 'sleep' || this.lieK > 0 ? sat(C.lz / R.th) : 0;   // 醒着歪一下身子不算躺
    if (kk < 0.003) { this.pillowRoot.visible = false; this.lieK = 0; this.shadowLie = 0; return; }
    // 呼吸：胸口（先于量低点，躯干压扁也要算进去）（躺下后朝上的那一侧）轻轻起伏
    const br = (P.x.br || 0) * kk * (this.fixedPose || this.still || Motion.reduced ? 0 : 1), sc = this.torso.scale;
    sc.set(sc.x * (1 + 0.022 * br), sc.y * (1 - 0.006 * br), sc.z * (1 + 0.016 * br));
    if (R.tsc) sc.set(sc.x * lerp(1, R.tsc[0], kk), sc.y * lerp(1, R.tsc[1], kk), sc.z * lerp(1, R.tsc[2], kk));
    const f = this.lieAt(kk), ph = R.ph ?? 0.075, y0 = Math.max(-f.min, ph - f.hmin) + 0.006, x0 = -f.xc;
    this.lieK = kk; this.lieFit = { y0, x0, f };
    // 躺稳以后量一次真实最低点（手臂、尾巴、耳朵有可能比身体还低），再整体抬高一点点，保证不穿地
    // 慢速时躺下后一小段时间内（手脚还在收拢）隔一会儿重量一次，免得把过渡中的低点当成最终姿态；静态截图两帧就量完
    const quick = this.fixedPose || this.still || Motion.reduced;
    if (kk < 0.5) { this._lieCal = 0; this._lieT0 = null; this._lieExS = 0; }
    else if (kk > 0.98) {
      if (quick) { if (this._lieCal !== 2) { if (this._lieCal === 1) { this.lieExtra = this.measureLow(); this._lieCal = 2; } else this._lieCal = 1; } }
      else {
        if (this._lieT0 == null) this._lieT0 = t;
        const a = t - this._lieT0;
        if (a > 0.9 && (this._lieCal !== 2 || (a < 3 && (this._lieN = (this._lieN || 0) + 1) % 10 === 0))) { this.lieExtra = this.measureLow(); this._lieCal = 2; }
      }
    }
    const ex = (this._lieCal === 2 ? Math.max(0, -(this.lieExtra + y0) + 0.012) : 0);
    const extra = this._lieExS = quick ? ex : lerp(this._lieExS || 0, ex, 0.15);
    this.body.position.y += (y0 + extra) * kk; this.torso.position.x += x0 * kk;
    // 枕头：垫在头下面（头最低点以下），宽面朝上朝前，印着 Zz
    const pr = this.pillowRoot, Hm = f.hmin + y0 + extra, tilt = R.ptilt ?? 0.25, Dh = (R.pd ?? 0.3) / 2, ct = Math.cos(tilt), st = Math.sin(tilt);
    const hh = clamp((Hm - Dh * st - 0.002) / (2 * ct), 0.02, extra > 0.01 ? 0.12 : 0.07), yc = Math.max(Hm - hh * ct, Dh * st + hh * ct + 0.002);
    pr.visible = kk > 0.15; pr.scale.setScalar(sat((kk - 0.15) / 0.5) + 0.0001);
    this.pillowMesh.scale.z = hh / 0.04;
    pr.position.set(f.hx + x0 + (R.px || 0), yc, R.pz ?? 0.1);
    this.pillowMesh.rotation.set(-Math.PI / 2 + tilt, 0, R.pr || 0);
    this.pillowMesh.position.set(0, 0, 0);
    this.shadowLie = kk;
  }
  // 当前姿态下所有可见网格（不含枕头、阴影、绒毛壳）的最低点（设计单位，相对地面）
  measureLow() {
    this.root.updateMatrixWorld(true);
    const v = new THREE.Vector3(); let m = 1e9;
    this.root.traverse((o) => {
      if (!o.isMesh || o === this.shadow || o.userData.fuzz || !o.geometry.attributes.position) return;
      for (let q = o; q; q = q.parent) if (!q.visible || q === this.pillowRoot || q === this.fx) return;
      const p = o.geometry.attributes.position;
      for (let j = 0; j < p.count; j += 3) { v.fromBufferAttribute(p, j).applyMatrix4(o.matrixWorld); if (v.y < m) m = v.y; }
    });
    return (m - this.root.position.y) / this.s - this.body.position.y * 0 + 0;
  }
  richFx(P, t, dt, top) {
    const kk = this.lieK || 0;
    if (kk > 0.02 && this.state === 'sleep') {
      const z0 = this.zs[0]; z0.visible = false;
      // 飘出来的 z：从躺着的头顶上方往上飘（换算到工作室里没有随朝向转的 fx 坐标）
      const F = this.lieFit, hx = (F.f.hx + F.x0) * this.s, hy = (F.f.hmin + F.y0 + 0.3) * this.s, fa = this.root.rotation.y;
      this.zs.forEach((z, i) => {
        if (!i || !z.visible) return;
        const ph = (t * 0.34 + i / 2) % 1;
        z.position.set(hx * Math.cos(fa) + 0.02 + ph * 0.1, hy + ph * 0.3, -hx * Math.sin(fa));
      });
    }
  }
  poseSpecies() {}
  applySpecies() {}

  applyPose(P, t, dt) {
    const C = this.cur;
    const follow = this.fixedPose ? (_, target) => target : damp;
    C.y = follow(C.y, P.y, 28, dt);
    C.lx = follow(C.lx, P.lx, 9, dt); C.lz = follow(C.lz, P.lz, 9, dt); C.bx = follow(C.bx, P.bx, 14, dt);
    // 转圈（庆祝）不走最短角
    C.ry = follow(C.ry, P.ry, Math.abs(P.ry - C.ry) > 1 ? 10 : 9, dt);
    if (!this.shot || this.shot.kind !== 'celebrate') { if (C.ry > Math.PI * 1.5) C.ry -= TAU; }
    C.hx = follow(C.hx, P.hx, 8, dt); C.hy = follow(C.hy, P.hy, 6, dt); C.hz = follow(C.hz, P.hz, 8, dt);
    C.aL.x = follow(C.aL.x, P.aL.x, 11, dt); C.aL.y = follow(C.aL.y, P.aL.y, 11, dt); C.aL.z = follow(C.aL.z, P.aL.z, 11, dt);
    C.aR.x = follow(C.aR.x, P.aR.x, 11, dt); C.aR.y = follow(C.aR.y, P.aR.y, 11, dt); C.aR.z = follow(C.aR.z, P.aR.z, 11, dt);
    const sq = this.sq.step(P.sq, dt, 4.2, 0.32, this.fixedPose);
    this.body.position.y = C.y;
    this.bodyVy = this.fixedPose ? 0 : (C.y - this.lastBodyY) / dt; this.lastBodyY = C.y;
    const k = 1 / Math.sqrt(Math.max(0.5, 1 + sq));
    this.torso.scale.set(k, 1 + sq, k);
    this.torso.rotation.set(C.lx + (this.headless ? C.hx * 0.6 : 0), C.ry + (this.headless ? C.hy : 0), C.lz + (this.headless ? C.hz : 0));
    this.torso.position.x = C.bx;
    if (!this.headless) this.head.rotation.set(C.hx, C.hy, C.hz);
    // 手臂：静止姿态 + 慢的姿态 + 快的叠加
    this.arms.forEach((a, i) => {
      const r = this.armRest[i], A = i ? C.aR : C.aL, F = i ? P.aRf : P.aLf, sx = i ? 1 : -1;
      // 'side'：静止时手臂朝两边伸（螃蟹、鲸鱼），往前伸要绕 y 轴转
      if (this.armMode === 'side') a.rotation.set(r.x + (A.y + F.y) * 0.5, r.y - sx * (A.x + F.x), r.z + sx * (A.z + F.z));
      else a.rotation.set(r.x - (A.x + F.x), r.y + sx * (A.y + F.y), r.z + sx * (A.z + F.z));
    });
    // 耳朵：弹簧（身体上下动时会甩一下）
    const vy = clamp(this.bodyVy, -3, 3);
    this.ears.forEach((e, i) => {
      const r = this.earRest[i], sx = i ? 1 : -1, E = i ? P.eR : P.eL;
      // 耷拉：往外撇（负 = 外）、往后倒（earDroopX 为负），不会往里折成一团
      const z = this.earS[i].step(-P.droop * (this.earDroopZ ?? 0.6) + E.x - vy * 0.08, dt, 3.6, 0.28, this.fixedPose);
      const x = this.earX[i].step(E.y + P.droop * (this.earDroopX ?? -0.25), dt, 3.2, 0.3, this.fixedPose);
      e.rotation.set(r.x + x, r.y, r.z + sx * z);
    });
    this.bendNow = this.bendS.step(P.bend + P.droop * (this.droopBend ?? 0) - vy * 0.12, dt, 3.2, 0.3, this.fixedPose);
    if (this.tail) {
      const amp = P.tailAmp;
      const w = this.tailS.step(Math.sin(t * (2.2 + amp * 2.5) + this.ph) * 0.35 * amp + P.tail.y, dt, 3, 0.35, this.fixedPose);
      const lift = this.tailS2.step(P.tail.x + (amp - 0.5) * 0.25, dt, 2.5, 0.4, this.fixedPose);
      this.tail.rotation.set((this.tailRest?.x || 0) - lift, (this.tailRest?.y || 0) + w, (this.tailRest?.z || 0) + P.tail.z);
    }
    this.applySpecies(P, t, dt);
    if (this.rig) this.applyRich(P, t, dt);
    // 上半身最后叠加工作室给的倾角，脚下位置和物种本身的姿态不参与这个过渡。
    const kLean = this.fixedPose || this.still || Motion.reduced ? 1 : Motion.damp(9, dt);
    this.leanNow.x = lerp(this.leanNow.x, this.lean.x, kLean); this.leanNow.z = lerp(this.leanNow.z, this.lean.z, kLean);
    this.torso.rotation.x += this.leanNow.x; this.torso.rotation.z += this.leanNow.z;
  }
  updateFace(P, t, dt) {
    if (!this.eyeMeshes) return;
    let face = this.faceOverride || P.face || 'normal';
    if (!FACE_SPEC[face]) face = 'normal';
    const spec = FACE_SPEC[face];
    const want = this._eyesWant || (this._eyesWant = ['', '']);
    const LR = this.eyeShapeLR;
    want[0] = spec.eyes[0] === 'open' ? (LR ? LR[0] : this.eyeShape) : spec.eyes[0]; want[1] = spec.eyes[1] === 'open' ? (LR ? LR[1] : this.eyeShape) : spec.eyes[1];
    // 换表情：先闭一下眼，闭到最紧时换
    const changed = want[0] !== this.eyeStyles[0] || want[1] !== this.eyeStyles[1];
    if (this.fixedPose || this.still || Motion.reduced) { this.pendingEyes = null; if (changed) this.setEyes(want); }
    else if (changed && !this.pendingEyes) {
      if (this.faceNow === null) this.setEyes(want);
      else { this.pendingEyes = [want[0], want[1]]; this.faceSwapT = t; }
    } else if (!changed) this.pendingEyes = null;
    this.faceNow = face;
    let open = 1;
    if (this.pendingEyes) {
      const k = (t - this.faceSwapT) / 0.16;
      if (k >= 0.5 && this.pendingEyes) { this.setEyes(this.pendingEyes); this.pendingEyes = null; }
      open = Math.abs(1 - 2 * Math.min(1, k));
    }
    // 自然眨眼
    if (!this.still && !this.fixedPose && t > this.blinkAt) { this.blinkT = t; this.blinkAt = t + (this.rand() < 0.22 ? 0.28 : 2.2 + this.rand() * 3.6); }
    const bk = (t - this.blinkT) / 0.15;
    if (!this.fixedPose && bk >= 0 && bk < 1 && BLINKABLE.has(this.eyeStyles[0])) open = Math.min(open, Math.abs(1 - 2 * bk) * 0.95 + 0.05);
    if (spec.squint && !this.pendingEyes) open = Math.min(open, spec.squint);
    this.squintK = this.fixedPose ? spec.squint || 1 : damp(this.squintK ?? 1, spec.squint || 1, 12, dt);
    open = Math.min(open, this.pendingEyes ? 1 : this.squintK);
    this.eyeOpen = open;
    // 眼神：工作室给的（鼠标、看讲话的人）优先，1.5 秒没人给就自己看
    const ext = t - this.lookExtT < 1.5;
    const jit = ext && (this.state === 'idle' || this.state === 'wait') ? 0.3 : 0;
    const Lx = ext ? this.lookTo.x + P.look.x * jit : P.look.x, Ly = ext ? this.lookTo.y + P.look.y * jit : P.look.y;
    const lam = ext ? 10 : P.lookFast ? 14 : 6;
    if (this.fixedPose) this.look.set(clamp(Lx, -1, 1), clamp(Ly, -1, 1));
    else { this.look.x = damp(this.look.x, clamp(Lx, -1, 1), lam, dt); this.look.y = damp(this.look.y, clamp(Ly, -1, 1), lam, dt); }
    const lx = this.look.x * 0.1, ly = this.look.y * 0.085;
    for (let i = 0; i < 2; i++) {
      const m = this.eyeMeshes[i].material, s = Math.max(0.04, open);
      for (const tx of [m.map, m.bumpMap]) { if (!tx) continue; tx.center.set(0.5, 0.5); tx.repeat.set(1, 1 / s); tx.offset.set(-lx, -ly / s); }
    }
    this.setMouth(P.mouth || spec.mouth);
    if (this.blushMats) { const b = clamp(spec.blush, 0, 1.5); for (const m of this.blushMats) m.opacity = clamp(0.62 + 0.3 * b, 0, 1) * (1 - this.offK * 0.45); }
  }
  updateProps(P, t, dt) {
    const hostProp = this.prop && this.prop.isObject3D, none = this.forceProp === 'none';
    const want = this._want || (this._want = {});
    const has = (k) => P.prop === k || P.prop2 === k;
    want.crown = P.crown || this.forceCrown; want.baton = has('baton') && !none; want.paper = has('paper') && !hostProp && !none; want.lens = has('lens') && !none; want.book = has('book') && !hostProp && !none; want.keyboard = has('keyboard') && !none;
    for (const name in want) {
      const on = want[name] ? 1 : 0;
      const k0 = this.propK[name] || 0, k = this.fixedPose ? on : damp(k0, on, on ? 10 : 14, dt);
      this.propK[name] = k < 0.002 ? 0 : k;
      if (k < 0.002) { if (this.props[name] && this.props[name].parent) this.props[name].parent.remove(this.props[name]); continue; }
      let p = this.props[name];
      if (!p) p = this.props[name] = makeProp(name);
      const anchor = this.propAnchor(name);
      if (!anchor) continue;
      if (p.parent !== anchor) { anchor.add(p); this.placeProp(name, p); }
      const s = on ? backOut(k) : k;
      p.scale.setScalar(Math.max(0.0001, s) * (p.userData.base || 1));
    }
    // 皇冠跟着拍子晃一晃
    if (this.props.crown && this.props.crown.parent) {
      const w = this.crownS.step((P.x.beat != null ? Math.exp(-P.x.beat * 6) * 0.12 : 0) - this.cur.hz * 0.4, dt, 4, 0.25, this.fixedPose);
      this.props.crown.rotation.z = w; this.props.crown.rotation.x = -0.12 + this.cur.hx * -0.3;
    }
    if (this.props.baton && this.props.baton.parent && P.x.cy != null) this.props.baton.rotation.x = (this.batonRest || 0) - P.x.cy * 0.35;
    // 单手审阅：镜柄留在掌心，镜圈随上身朝向书页，避免随手腕翻入脸颊。
    const lens = this.props.lens;
    if (lens?.parent && this.forceProp === 'lensOnly' && P.prop === 'lens') {
      lens.position.set(0, 0, 0);
      this.torso.getWorldQuaternion(lensTorsoQ);
      lens.parent.getWorldQuaternion(lens.quaternion).invert().multiply(lensTorsoQ).multiply(LENS_GRIP);
      lens.userData.singleGrip = true;
    } else if (lens?.userData.singleGrip && want.lens) {
      this.placeProp('lens', lens); lens.userData.singleGrip = false;
    }
  }
  propAnchor(name) { if (name === 'crown') return this.anchors.hat; if (name === 'keyboard') return this.anchors.front || this.torso; if (name === 'paper' || name === 'book') return this.anchors.handL || this.anchors.handR || this.torso; return this.anchors.handR || this.torso; }
  placeProp(name, p) {
    const o = (this.propPlace && this.propPlace[name]) || {};
    p.position.set(...(o.pos || [0, 0, 0])); p.rotation.set(...(o.rot || [0, 0, 0])); p.userData.base = o.scale || 1;
    if (name === 'baton') this.batonRest = (o.rot || [0])[0];
  }
  updateFx(P, t, dt, age) {
    this.fx.rotation.y = -this.root.rotation.y;
    const top = this.topY + this.cur.y * this.s, st = this.state;
    // 状态图标：工作室指定的优先
    let key = this.forceIcon ? (ICON_ALIAS[this.forceIcon] || this.forceIcon) : P.icon;
    if (this.still || this.forceIcon === 'none') key = null;   // 'none'：工作室不要默认图标
    if (key === 'think') key = 'think' + (1 + Math.floor((t * 2.6) % 3));
    if (key && !ICON_DRAW[key]) key = 'dots';
    this.iconShow = this.fixedPose ? (key ? 1 : 0) : damp(this.iconShow, key ? 1 : 0, key ? 9 : 14, dt);
    if (key) setSpriteKey(this.icon, key);
    this.icon.visible = this.iconShow > 0.02;
    if (this.icon.visible) { const s = 0.3 * backOut(this.iconShow); this.icon.scale.set(s, s, 1); this.icon.position.set(0.17, top + 0.2 + (this.fixedPose ? 0 : Math.sin(t * 2.6) * 0.012), 0); this.icon.material.opacity = sat(this.iconShow * 1.4); }
    // 打呼
    this.zs.forEach((z, i) => {
      z.visible = st === 'sleep' && !this.still; if (!z.visible) return;
      if (i === 0) { const k = smooth((t - this.stateT - 0.6) / 0.7); z.position.set(-(this.radius * 0.9 + 0.06), top * 0.42 + Math.sin(t * 1.5 + this.ph) * 0.008, 0.06); z.material.opacity = k; const s = 0.16 * backOut(k) + 0.0001; z.scale.set(s, s, 1); return; }
      const ph = (t * 0.34 + i / 2) % 1;
      z.position.set(0.08 + ph * 0.14 + Math.sin(ph * 6 + i) * 0.02, top - 0.03 + ph * 0.28, 0);
      z.material.opacity = Math.sin(ph * Math.PI) * 0.75; const s = 0.045 + ph * 0.05; z.scale.set(s, s, 1);
    });
    // 完成 / 庆祝：星星绕着飞、彩纸往外撒
    const bAge = t - this.burstT;
    this.stars.forEach((s, i) => {
      s.visible = bAge < 3.2 && !this.still; if (!s.visible) return;
      const ph = (bAge * 0.55 + i / this.stars.length) % 1, a = i / this.stars.length * TAU + bAge * 1.6;
      const r = this.radius * 1.05 + ph * 0.12;
      s.position.set(Math.cos(a) * r, top * 0.55 + ph * 0.4, Math.sin(a) * r * 0.6);
      s.material.opacity = Math.sin(ph * Math.PI) * sat((3.2 - bAge) * 1.5); s.material.rotation = bAge * 2 + i; const sc = 0.07 + Math.sin(ph * Math.PI) * 0.06; s.scale.set(sc, sc, 1);
    });
    this.confetti.forEach((c, i) => {
      c.visible = bAge < 1.8 && !this.still; if (!c.visible) return;
      const a = i / this.confetti.length * TAU + (i % 3) * 0.4, sp = 0.55 + (i % 5) * 0.12, k = bAge;
      c.position.set(Math.cos(a) * sp * k, top * 0.7 + (1.4 + (i % 4) * 0.25) * k - 2.4 * k * k, Math.sin(a) * sp * k * 0.6);
      c.material.rotation = k * (4 + i % 3) + i; c.material.opacity = sat((1.8 - k) * 2); const sc = 0.05 + (i % 3) * 0.012; c.scale.set(sc, sc, 1);
    });
    // 汗滴
    this.drop.visible = st === 'error' && !this.fixedPose;
    if (this.drop.visible) { const ph = sat(age / ERROR_SETTLE); this.drop.position.set(-0.6 * this.radius, top * 0.85 - ph * 0.16, 0.12); this.drop.material.opacity = 1 - ph; }
    // 冒出来的小图标（emote）
    for (let i = this.emotes.length - 1; i >= 0; i--) {
      const e = this.emotes[i], k = (t - e.t0) / 1.7, sp = e.sp;
      const staticCheck = sp.userData.key === 'check' && (this.still || Motion.reduced);
      if (k >= 1 || k < 0 || (this.still && !staticCheck)) { sp.visible = false; this.emotes.splice(i, 1); continue; }
      if (staticCheck) { sp.visible = true; sp.scale.set(0.22, 0.22, 1); sp.position.set(e.x, top + 0.19, 0.02); sp.material.opacity = 1; continue; }
      sp.visible = true; const s = 0.22 * (k < 0.18 ? backOut(k / 0.18) : 1);
      sp.scale.set(s, s, 1); sp.position.set(e.x, top + 0.12 + k * 0.14, 0.02); sp.material.opacity = k > 0.72 ? (1 - k) / 0.28 : 1;
    }
    // 主持时偶尔飘出音符
    if (st === 'mod' && !this.still) { for (let i = 0; i < 3; i++) if (t - this.noteT[i] > 2.4 && this.rand() < dt * 0.35) { this.noteT[i] = t; break; } }
    this.notes.forEach((n, i) => {
      const k = (t - this.noteT[i]) / 2.2; n.visible = k >= 0 && k < 1 && !this.still; if (!n.visible) return;
      n.position.set(0.28 + Math.sin(k * 5 + i) * 0.05, top * 0.75 + k * 0.4, 0.05); n.material.opacity = Math.sin(k * Math.PI); const s = 0.09 + k * 0.03; n.scale.set(s, s, 1);
    });
    if (this.rig) this.richFx(P, t, dt, top);
    this.updateFxSpecies(P, t, dt, top);
  }
  updateFxSpecies() {}
  updateShadow(dt) {
    const h = Math.max(0, this.cur.y + (this.floatY || 0));
    const k = clamp(1 - h * 1.1, 0.35, 1);
    const lk = this.shadowLie || 0, lw = lk ? 1 + lk * (this.rig?.lie?.shw ?? 0.5) : 1, ld = lk ? 1 - lk * 0.1 : 1;
    this.shadow.scale.set(this.shadowSize[0] * (0.75 + 0.25 * k) * lw, this.shadowSize[1] * (0.75 + 0.25 * k) * ld, 1);
    this.shadow.material.opacity = (this.shadowAlpha ?? 0.9) * k;
  }
}

/* ───────── 会弯的部件：耳朵、尾巴（CPU 原地变形，阴影 / 拾取都一致；绒毛跟着布料走） ───────── */
class Bender {
  // geo 沿 +y 从 0 到 L
  constructor(geo, L) {
    this.geo = geo; this.L = L;
    this.rest = geo.attributes.position.array.slice(); this.nrm = geo.attributes.normal.array.slice();
    geo.setAttribute('aRest', new THREE.BufferAttribute(this.rest, 3));
    geo.attributes.position.setUsage(THREE.DynamicDrawUsage); geo.attributes.normal.setUsage(THREE.DynamicDrawUsage);
    geo.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, L * 0.5, 0), L * 1.2);
    const n = this.rest.length / 3, Q = 128;
    this.kq = new Float32Array(n); this.ki = new Uint8Array(n); this.kf = new Float32Array(n);
    for (let v = 0; v < n; v++) { const k = clamp(this.rest[v * 3 + 1] / L, 0, 1), x = k * (Q - 1), i = Math.min(Q - 2, Math.floor(x)); this.kq[v] = k; this.ki[v] = i; this.kf[v] = x - i; }
    this.S = new Float32Array(Q); this.C = new Float32Array(Q); this.Q = Q;
    this.b = 0; this.w = 0; this.dirty = true;
  }
  // B：绕 x 轴的总弯曲角（正 = 往前弯）；W：侧向摆动（x 方向，沿长度平方增加）
  set(B, W = 0) {
    if (!this.dirty && Math.abs(B - this.b) < 4e-3 && Math.abs(W - this.w) < 1.5e-3) return;
    this.b = B; this.w = W; this.dirty = false;
    const P = this.geo.attributes.position.array, N = this.geo.attributes.normal.array, R0 = this.rest, N0 = this.nrm, L = this.L, Q = this.Q, S = this.S, C = this.C;
    const straight = Math.abs(B) < 1e-4, R = straight ? 0 : L / B;
    for (let i = 0; i < Q; i++) { const a = B * i / (Q - 1); S[i] = Math.sin(a); C[i] = Math.cos(a); }
    for (let v = 0, n = this.kq.length; v < n; v++) {
      const i3 = v * 3, x = R0[i3], y = R0[i3 + 1], z = R0[i3 + 2], k = this.kq[v];
      let nx = N0[i3], ny = N0[i3 + 1], nz = N0[i3 + 2];
      const dx = W * k * k; ny -= (2 * W * k / L) * nx;
      let X = x + dx, Y = y, Z = z;
      if (!straight && y > 0) {
        const qi = this.ki[v], f = this.kf[v], s = S[qi] + (S[qi + 1] - S[qi]) * f, c = C[qi] + (C[qi + 1] - C[qi]) * f;
        const extra = y > L ? y - L : 0;
        Y = R * s - z * s + extra * c; Z = R * (1 - c) + z * c + extra * s;
        const ny2 = ny * c - nz * s, nz2 = ny * s + nz * c; ny = ny2; nz = nz2;
      }
      const l = 1 / (Math.sqrt(nx * nx + ny * ny + nz * nz) || 1);
      P[i3] = X; P[i3 + 1] = Y; P[i3 + 2] = Z; N[i3] = nx * l; N[i3 + 1] = ny * l; N[i3 + 2] = nz * l;
    }
    this.geo.attributes.position.needsUpdate = true; this.geo.attributes.normal.needsUpdate = true;
  }
}
// 水母丝带：几根合成一个几何；同一圈截面的 k 相同，摆动按"圈"算一次，再逐顶点加上（省掉十几倍的三角函数）
class Tentacles {
  // list: [{geo, ph, top, L, w, sd:[x,z], rd:[x,z]}]，geo 已经放在伞盖坐标里；w = 这根的摆动幅度系数；
  // sd = 丝带宽面的方向（主要在这个方向里摆，"在丝带自己的平面里"），rd = 朝外的方向（只轻轻带一点）
  constructor(list) {
    const pos = [], nrm = [], ring = [], idx = [], rk = [], rph = [], rinv = [], rw = [], rsd = [], rrd = []; let base = 0;
    for (const t of list) {
      const P = t.geo.attributes.position, N = t.geo.attributes.normal, I = t.geo.index, map = new Map();
      for (let i = 0; i < P.count; i++) {
        pos.push(P.getX(i), P.getY(i), P.getZ(i)); nrm.push(N.getX(i), N.getY(i), N.getZ(i));
        // 扫掠条的顶点按截面一圈一圈排（surface 的顺序），同一圈共用一个 k；没给 nu 就按高度分组
        let k, key;
        if (t.nu) { const j = i === 0 ? t.nv : i === P.count - 1 ? 0 : t.nv - (1 + Math.floor((i - 1) / t.nu)); k = j / t.nv; key = j; }
        else { k = clamp((t.top - P.getY(i)) / t.L, 0, 1); key = Math.round(k * 120); k = key / 120; }
        if (!map.has(key)) { map.set(key, rk.length); rk.push(k); rph.push(t.ph); rinv.push(1 / t.L); rw.push(t.w ?? 1); rsd.push(...(t.sd || [1, 0])); rrd.push(...(t.rd || [0, 1])); }
        ring.push(map.get(key));
      }
      for (let i = 0; i < I.count; i++) idx.push(I.getX(i) + base);
      base += P.count;
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.Float32BufferAttribute(nrm, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('aRest', new THREE.Float32BufferAttribute(pos.slice(), 3));
    g.setIndex(idx); g.computeBoundingSphere(); g.boundingSphere.radius *= 1.4;
    this.geo = g; this.rest = new Float32Array(pos); this.nrm = new Float32Array(nrm); this.ring = new Uint16Array(ring);
    this.k = new Float32Array(rk); this.ph = new Float32Array(rph); this.invL = new Float32Array(rinv); this.wt = new Float32Array(rw); this.sd = new Float32Array(rsd); this.rd = new Float32Array(rrd);
    this.kw = this.k.map((k) => Math.pow(k, 1.5)); this.dkw = this.k.map((k) => 1.5 * Math.pow(Math.max(k, 1e-3), 0.5));
    const R = this.k.length; this.ox = new Float32Array(R); this.oz = new Float32Array(R); this.oy = new Float32Array(R); this.dx = new Float32Array(R); this.dz = new Float32Array(R);
  }
  // amp：摆动幅度；tx / tz：整体往某个方向飘（游动、身体倾斜）；lift：往上收（睡觉时丝带铺开）
  update(t, amp, tx, tz, speed = 1, lift = 0, spread = 0) {
    const w1 = 1.7 * speed, w2 = 1.3 * speed, K = this.k, KW = this.kw, DK = this.dkw;
    const SD = this.sd, RD = this.rd;
    for (let r = 0, n = K.length; r < n; r++) {
      const k = K[r], ph = this.ph[r], il = this.invL[r], kw = KW[r], dkw = DK[r], a = amp * this.wt[r];
      const a1 = t * w1 + ph - k * 3.4, a2 = t * w2 + ph * 1.3 - k * 2.6, s1 = Math.sin(a1), c1 = Math.cos(a1), s2 = Math.sin(a2), c2 = Math.cos(a2);
      // 主要在丝带平面里摆（sd），朝外只带一点（rd × 0.25），整只的飘移另加
      const ds = s1 * a * kw, dr = c2 * a * 0.25 * kw, dds = (-c1 * 3.4 * a * kw + s1 * a * dkw) * -il, ddr = (s2 * 2.6 * a * 0.25 * kw + c2 * a * 0.25 * dkw) * -il;
      const sx = SD[r * 2], sz = SD[r * 2 + 1], rx = RD[r * 2], rz = RD[r * 2 + 1];
      this.ox[r] = sx * ds + rx * (dr + spread * k * k) + tx * k * k;
      this.oz[r] = sz * ds + rz * (dr + spread * k * k) + tz * k * k;
      this.oy[r] = lift * k * k;
      this.dx[r] = sx * dds + rx * ddr - 2 * tx * k * il;
      this.dz[r] = sz * dds + rz * ddr - 2 * tz * k * il;
    }
    const P = this.geo.attributes.position.array, N = this.geo.attributes.normal.array, R0 = this.rest, N0 = this.nrm, RG = this.ring;
    for (let v = 0, n = RG.length; v < n; v++) {
      const i = v * 3, r = RG[v];
      P[i] = R0[i] + this.ox[r]; P[i + 1] = R0[i + 1] + this.oy[r]; P[i + 2] = R0[i + 2] + this.oz[r];
      const nx = N0[i], nz = N0[i + 2], ny = N0[i + 1] - this.dx[r] * nx - this.dz[r] * nz, l = 1 / (Math.sqrt(nx * nx + ny * ny + nz * nz) || 1);
      N[i] = nx * l; N[i + 1] = ny * l; N[i + 2] = nz * l;
    }
    this.geo.attributes.position.needsUpdate = true; this.geo.attributes.normal.needsUpdate = true;
  }
}
// 一块"拼布"描述：tone 指向布料色调（换色时跟着变）
const panel = (c, r, tone, o = {}) => Object.assign({ c, r, tone, type: o.seam === 0 ? 0 : 1, seam: o.seam ?? 0.0055 }, o);
// 经线缝：过 (x, ·, z)、法线 n 的平面和布面的交线，只画 y∈[y0, y1]；side 1 只画前面 / -1 只画后面
const seamV = (o = {}) => ({ type: 4, c: [o.x ?? 0, 0, o.z ?? 0], n: o.n || [1, 0, 0], y0: o.y0 ?? -9, y1: o.y1 ?? 9, fade: o.fade ?? 0.03, side: o.side ?? 0, seam: o.w ?? 0.005 });
function resolvePanels(T, panels) { for (const p of panels || []) { if (p.tone) p.color = T[p.tone]; if (p.tone2) p.color2 = T[p.tone2]; } return panels; }
const DEG = Math.PI / 180;
const gauss = (x, c, w) => Math.exp(-(((x - c) / w) ** 2));
const angDiff = (a, b) => ((a - b) % 360 + 540) % 360 - 180;
const gA = (th, c, w) => gauss(angDiff(th, c), 0, w);
// 极坐标轮廓：r(θ°) → 控制点
function polar(rf, n = 56, cx = 0, cy = 0) { const out = []; for (let i = 0; i < n; i++) { const th = i / n * 360, r = rf(th); out.push([cx + r * Math.cos(th * DEG), cy + r * Math.sin(th * DEG)]); } return out; }
// 鼓鼓的毡布星星（n 个角，角尖圆润）
function puffyStar(R0, R1, T0, n = 5, rot = Math.PI / 2, nu = 80, nv = 14) {
  return surface((u, v, P) => {
    const th = u * TAU, ph = v * Math.PI - Math.PI / 2;
    const R = R0 + (R1 - R0) * Math.pow(0.5 + 0.5 * Math.cos(n * (th - rot)), 2.2);
    const thick = T0 * (0.6 + 0.4 * (R0 / R));
    P.set(R * Math.cos(ph) * Math.cos(th), R * Math.cos(ph) * Math.sin(th), thick * Math.sin(ph));
  }, nu, nv);
}
// 把一个几何"摆"到某个位置：先绕 z、再绕 y、再绕 x 转，最后平移（只在建模时用，不是每帧）
function place(geo, { rx = 0, ry = 0, rz = 0, x = 0, y = 0, z = 0, sx = 1 } = {}) {
  const m = new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), new THREE.Quaternion().setFromEuler(new THREE.Euler(rx, ry, rz, 'YXZ')), new THREE.Vector3(sx, 1, 1));
  geo.applyMatrix4(m);
  if (sx < 0) { const I = geo.index.array; for (let k = 0; k < I.length; k += 3) { const t = I[k + 1]; I[k + 1] = I[k + 2]; I[k + 2] = t; } geo.index.needsUpdate = true; }
  geo.computeVertexNormals(); geo.computeBoundingSphere();
  return geo;
}
// 从远处往几何中心方向打一条射线，找表面上的点（布标、鼻子这类贴在侧面的东西用）
function hitFrom(geo, from, to) { return surfacePoint(geo, 0, 0, new THREE.Vector3(...to).sub(new THREE.Vector3(...from)), new THREE.Vector3(...from)); }

// 几何左右镜像（绕序跟着翻）
function mirrorGeoX(g) { g.scale(-1, 1, 1); const I = g.index.array; for (let k = 0; k < I.length; k += 3) { const t = I[k + 1]; I[k + 1] = I[k + 2]; I[k + 2] = t; } g.index.needsUpdate = true; g.computeVertexNormals(); return g; }

/* ───────── ① 小螃蟹（Claude）：宽而低的圆顶包子身子、前下方奶油色肚皮、一对高举的浅珊瑚色大钳子、身前一对小钳子、六条短胖的腿 ───────── */
// 钳子（画在"开口朝左"的平面里，原点 = 掌心）：上钳指是绕着圆孔弯过去、指尖往下勾的粗弯钩，下钳指短而圆（挂在 jaw 上可以开合），
// 两指之间是一个深而圆的 C 形开口（约占钳高的三分之一）。k = 大小，lo = 低精度（小钳子）
function crabClaw(parent, sx, mat, k = 1, lo = false) {
  const q = lo ? 0.62 : 1, N = (n) => Math.max(8, Math.round(n * q));
  const g = new THREE.Group(); g.scale.setScalar(k); parent.add(g);
  const off = new THREE.Group(); off.position.set(-0.062 * sx, 0.052, 0); g.add(off);       // 让掌心落在原点
  const flip = (geo) => (sx < 0 ? mirrorGeoX(geo) : geo);
  // 掌心：圆鼓鼓的充棉片，在开口的右下方
  const palm = flip(pillow(polar((th) => 0.078 * (1 + 0.06 * gA(th, 315, 60)), 40, 0.064, -0.056), { t: 0.066, full: 0.66, center: [0.064, -0.056] }, N(40), N(16)));
  off.add(new THREE.Mesh(palm, mat));
  // 上钳指：绕开口（圆心 0,0，半径约 0.034）弯过去，根部埋在掌心里，指尖收尖、往下勾
  const Rf = 0.07;
  const up = flip(sweep((t, out) => { const a = (-52 + t * 210) * DEG, r = Rf * (1 - 0.05 * t * t); out.set(Math.cos(a) * r, Math.sin(a) * r * 1.05 - t * t * t * 0.01, 0); },
    { w: (t) => lerp(0.1, 0.036, Math.pow(t, 1.6)) * (1 + 0.08 * Math.sin(t * Math.PI)), t: (t) => lerp(0.124, 0.06, Math.pow(t, 1.3)), p: 2.3, rootCap: false, capTip: 0.85 }, N(18), N(34)));
  off.add(new THREE.Mesh(up, mat));
  // 下钳指：从掌心往左伸出的短圆指，挂在 jaw 上（转 jaw 就张开）
  const jaw = new THREE.Group(); jaw.position.set(0.05 * sx, -0.066, 0); off.add(jaw);
  const lowF = flip(sweep((t, out) => out.set(-0.01 - t * 0.09, 0.0 + t * 0.03 + Math.sin(t * Math.PI) * 0.008, 0),
    { w: (t) => lerp(0.084, 0.05, t), t: (t) => lerp(0.106, 0.068, t), p: 2.2, rootCap: false, capTip: 1 }, N(16), N(18)));
  jaw.add(new THREE.Mesh(lowF, mat));
  g.traverse((o) => { if (o.isMesh) o.castShadow = true; });
  return { group: g, jaw };
}
const CRAB_TUCK = { l: 0.3, y: 0.78, o: -0.42 };
class Crab extends Critter {
  constructor(o) {
    super('crab', o);
    const T = this.T;
    this.gaitKind = 'scuttle'; this.speed = 1.15; this.stride = 0.15; this.armMode = 'crab'; this.waveArm = { x: 0.15, z: 0.55 };
    this.dims = { radius: 0.615, height: 0.82, top: 0.82 };
    this.shadowSize = [1.25, 1.0];
    this.idleActs = ['look', 'clack', 'scuttle', 'happy', 'clack', 'tilt', 'wave'];
    this.actDur = { clack: 1.3, scuttle: 2.2, wave: 1.6 };
    // 身子：圆顶包子（最宽处在下三分之一，底部压平）
    const body = blob({ a: 0.4, b: 0.43, bBot: 0.3, c: 0.338, cBack: 0.332, p: 2.15, center: [0, 0.265, 0],
      deform: (P) => { P.y = softFloor(P.y, -0.238, 0.02); } }, 72, 52);
    this.shell = this.part(body, this.mat('base', { panels: resolvePanels(T, [
      panel([0, 0.02, 0.31], [0.3, 0.255, 0.26], 'cream', { seam: 0.0045 }),
      seamV({ y0: 0.58, side: 1 }), seamV({ side: -1, y0: 0.06 }), seamV({ n: [0, 0, 1], z: -0.03, y0: 0.5 }),
    ]) }), this.torso);
    this.fuzz(this.shell, 0.012, 0.75, 1);
    this.bodyMesh = this.shell;     // 侧躺落地用：整个壳当身体，壳上半（脸那一头）枕在枕头上
    // 腿：每边三条短胖的圆头小墩，从身体下侧伸出来、往下弯；前面那条朝前外、后面那条朝后外（正面看是叠起来的三根小指头）
    const legMat = this.mat('base', {});
    this.legs = []; this.legRest = [];
    const LEG = [[0.14, 0.11, 0.165, 0.085, -0.5], [0.0, 0.155, 0.17, 0.07, 0.0], [-0.13, 0.205, 0.155, 0.05, 0.5]];
    for (const sx of [-1, 1]) for (const [z, y0, L, drop, yaw] of LEG) {
      const pv = this.pivot(this.torso, sx * 0.3, y0, z); pv.rotation.y = sx * yaw;
      const geo = sweep((k, out) => out.set(sx * k * L, -k * k * drop + Math.sin(k * Math.PI) * 0.018, 0), { w: (k) => lerp(0.124, 0.112, k), t: (k) => lerp(0.12, 0.104, k), rootCap: false }, 16, 16);
      this.part(geo, legMat, pv); this.legs.push(pv); this.legRest.push(pv.rotation.clone());
    }
    // 大钳子：短粗的柄（大半藏在钳子后面）+ 钳子，一直高举，开口朝里上方
    this.claws = []; this.arms = []; this.armRest = [];
    const armMat = this.mat('base', {}), clawMat = this.mat('coral', {});
    for (const sx of [-1, 1]) {
      const sh = this.pivot(this.torso, sx * 0.29, 0.45, 0.05);
      const stalk = sweep((k, out) => out.set(sx * k * 0.085, k * 0.115, k * 0.012), { w: (k) => lerp(0.12, 0.1, k), t: (k) => lerp(0.11, 0.092, k), rootCap: false }, 16, 12);
      this.part(stalk, armMat, sh);
      const claw = this.pivot(sh, sx * 0.095, 0.19, 0.035);
      claw.rotation.set(-0.12, sx * 0.26, -sx * 0.62);
      const cc = crabClaw(claw, sx, clawMat, 1.22);
      this.arms.push(sh); this.armRest.push(sh.rotation.clone()); this.claws.push({ claw, jaw: cc.jaw, sx });
    }
    // 小钳子：挂在身前下方，平时搁在肚皮两边；打字、托腮、拿放大镜和稿纸都用它（设定图）
    this.minis = [];
    const miniArm = this.mat('base', {});
    for (const sx of [-1, 1]) {
      const sh = this.pivot(this.torso, sx * 0.19, 0.2, 0.2);
      const stalk = sweep((k, out) => out.set(sx * k * 0.018, -k * 0.012, k * 0.15), { w: (k) => lerp(0.078, 0.066, k), t: (k) => lerp(0.074, 0.064, k), rootCap: false }, 12, 10);
      this.part(stalk, miniArm, sh);
      const claw = this.pivot(sh, sx * 0.02, -0.014, 0.17);
      claw.rotation.set(-0.35, sx * 0.25, -sx * 0.5);
      const cc = crabClaw(claw, sx, clawMat, 0.62, true);
      this.minis.push({ sh, claw, jaw: cc.jaw, sx, rx: 0.55, ry: 0, open: 0 });
    }
    this.anchors.handR = this.minis[1].claw; this.anchors.handL = this.minis[0].claw;
    this.anchors.hat = this.pivot(this.torso, 0, 0.675, 0.02);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [-0.03, 0.04, 0.04], rot: [0.1, 0, 0.9] }, paper: { pos: [0.02, -0.07, 0.03], rot: [-1.15, 0.1, 0.12], scale: 0.8 },
      lens: { pos: [0.0, -0.02, 0.05], rot: [0.08, 0, 0.12] }, book: { pos: [0.02, -0.06, 0.04], rot: [-0.9, 0.1, 0.1], scale: 0.8 },
      keyboard: { pos: [0, 0.087, 0.42], rot: [0.1, 0, 0] }, crown: { scale: 0.86 },
    };
    this.buildFace({
      host: this.shell,
      eyes: { x: 0.13, y: 0.455, w: 0.054, shape: 'oval' },
      mouth: { x: 0, y: 0.418, w: 0.068 },
      statics: [{ key: 'blush', x: -0.212, y: 0.395, w: 0.082 }, { key: 'blush', x: 0.212, y: 0.395, w: 0.082 }],
      blushColor: '#F29A8E',
    });
    const th = hitFrom(body, [1.3, 0.22, -0.55], [0, 0.22, -0.05]);
    this.addTag(this.shell, th.p, th.n, 0.15, 1.05);
    this.initRich(RIGS.crab);
  }
  walkFaceOffset(head) { return Math.sin(head) < 0 ? Math.PI / 2 : -Math.PI / 2; }   // 横着走，脸朝镜头那边
  avatarPose(P) { P.claw = 0.15; }
  propAnchor(name) {
    if (name === 'crown') return this.anchors.hat;
    if (name === 'keyboard') return this.torso;
    if (name === 'baton') return this.claws[1].claw;           // 指挥棒在高举的大钳子里（设定图）
    if (name === 'paper' || name === 'book') return this.minis[0].claw;
    return this.minis[1].claw;
  }
  idleMove(P, name, k, t) {
    if (name === 'clack') { P.claw = Math.abs(Math.sin(k * Math.PI * 7)) * bump(k) * 1.1; P.aL.z += 0.4 * bump(k); P.aR.z += 0.4 * bump(k); P.face = k > 0.3 ? 'happy' : 'normal'; return; }
    if (name === 'scuttle') { const s = Math.sin(k * TAU); P.bx += s * 0.12; P.x.legs = Math.cos(k * TAU) * 1; P.look.set(s * 0.6, 0); return; }
    super.idleMove(P, name, k, t);
  }
  poseSpecies(P, t, dt, age) {
    const st = this.state;
    // 小钳子的目标：rx 往下垂多少（正 = 往下，负 = 抬起）、ry 往里收、open 张开
    let L0 = CRAB_TUCK.l, L1 = CRAB_TUCK.l, Y0 = CRAB_TUCK.y, Y1 = CRAB_TUCK.y, O0 = CRAB_TUCK.o, O1 = CRAB_TUCK.o;   // 空闲：两只小钳子合拢、并拢贴在肚皮前
    if (st === 'run') {
      L0 = L1 = -0.24 - this.typingAngle * 0.5 - (this.typingPause ? 0.1 : 0); Y0 = Y1 = 0.12; O0 = O1 = 0.3;
      P.claw = 0.12;
    } else if (st === 'reach') {
      L0 = L1 = this.reachUp ? -1.16 : -0.08; Y0 = Y1 = 0.12; O0 = O1 = 0.4;
    } else if (st === 'think') { L1 = -1.08 + Math.sin(t * 6) * 0.03; Y1 = 0.18; O1 = 0.15; L0 = 0.42; P.claw = 0.1; }
    else if (st === 'review') {
      if (this.forceProp === 'book' || this.forceProp === 'paper') { L0 = L1 = 0.05; Y0 = Y1 = 0.2; O0 = O1 = 0.45; }
      else {
        L1 = -0.32 + Math.sin(t * 1.1) * 0.04; Y1 = 0.12; O1 = 0.45;
        if (this.forceProp !== 'lensOnly') { L0 = 0.18; Y0 = 0.15; O0 = 0.5; }
      }
    } else if (st === 'error') {
      const s = Math.sin(age * 9) * 0.06 * P.x.motionScale;
      L0 = -0.42 + s; L1 = -0.42 - s; Y0 = Y1 = 0.28; O0 = O1 = 0.5 + Math.sin(age * 11) * 0.25 * P.x.motionScale; P.claw = 0.7;
    }
    else if (st === 'speak') { Y0 = Y1 = 0.16; const g = Math.floor((t + this.ph) / 2.7) % 3, w = Math.sin(t * 2.6); L1 = g === 1 ? 0.55 : 0.05 + w * 0.18; L0 = g === 0 ? 0.5 : 0.15 - w * 0.12; O0 = O1 = 0.25 + Math.abs(Math.sin(t * 5)) * 0.2; P.claw = Math.max(P.claw, 0.3 + Math.sin(t * 5) * 0.25); }
    else if (st === 'sleep') { const R = this.rig.lie; L0 = L1 = R.miniL; Y0 = Y1 = R.miniY; O0 = O1 = R.miniO; }   // 侧躺：两只小钳子往枕头那边抱过去
    else if (st === 'off') { L0 = L1 = 0.72; }
    else if (st === 'wait') { L1 = 0.5 - P.x.footTap * 0.25; }
    if (this.shot && this.shot.kind === 'celebrate') { const w = Math.sin(t * 14); L0 = -0.25 + w * 0.2; L1 = -0.25 - w * 0.2; O0 = O1 = 0.6; }
    if (this.shot && this.shot.kind === 'shock') { L0 = L1 = -0.3; O0 = O1 = 0.8; }
    this.miniT = [L0, Y0, O0, L1, Y1, O1];
  }
  celebratePose(P, k, t) {
    const hop = Math.abs(Math.sin(k * Math.PI * 4)) * (1 - k * 0.5);
    P.y += hop * 0.12; P.sq += hop > 0.15 ? 0.05 : -0.07;
    P.bx += Math.sin(k * TAU * 2) * 0.08; P.lz += Math.sin(k * TAU * 2) * 0.1;
    P.aL.z += 0.8; P.aR.z += 0.8;
    P.aLf.z += Math.sin(t * 18) * 0.2; P.aRf.z += Math.sin(t * 18 + Math.PI) * 0.2;
    P.claw = Math.abs(Math.sin(t * 16)) * 1.1; P.face = k < 0.55 ? 'laugh' : 'star';
  }
  applySpecies(P, t, dt) {
    // 大钳子：一直高举（设定图）；往前伸的量只取一小部分（打字、托腮、拿道具交给小钳子），aZ = 再举高 / 放低；主持时跟着拍子摆
    const fk = this.state === 'mod' ? 0.3 : 0.18;
    this.arms.forEach((a, i) => {
      const sx = i ? 1 : -1, A = i ? this.cur.aR : this.cur.aL, F = i ? P.aRf : P.aLf;
      const fwd = clamp(A.x + F.x, -0.6, 2.4) * fk, lift = A.z + F.z;
      a.rotation.set(fwd * 0.5, -sx * fwd * 0.5, -sx * (fwd * 0.95 - lift * 0.5), 'YXZ');
      // 侧躺：大钳子垂下来（朝上那只往身前收，朝下那只贴着地），不再高举
      const lk = this.lieK || 0, LC = this.rig.lie.claw;
      if (lk > 0.001 && LC) a.rotation.set(lerp(a.rotation.x, LC[0], lk), lerp(a.rotation.y, -sx * LC[1], lk), lerp(a.rotation.z, -sx * LC[2], lk), 'YXZ');
    });
    const MT = this.miniT || [0.55, 0, 0.08, 0.55, 0, 0.08];
    this.minis.forEach((m, i) => {
      const rx = MT[i * 3], ry = MT[i * 3 + 1], open = MT[i * 3 + 2];
      const snap = this.fixedPose || Motion.reduced;   // 减少动态：直接显示收或张的静止姿态，不走过渡
      m.rx = snap ? rx : damp(m.rx, rx, 12, dt);
      m.ry = snap ? ry : damp(m.ry, ry, 10, dt);
      m.open = snap ? open : damp(m.open, open, 18, dt);
      // 快的落指跟键盘同帧，叠在慢的抬手上。
      const press = i ? P.x.hitR : P.x.hitL;
      m.sh.rotation.set(m.rx + this.typingAngle * press, -m.sx * m.ry, 0, 'YXZ');
      m.jaw.rotation.z = m.sx * m.open * 0.5;       // 正 = 下指往外转，张开
    });
    const walk = this.walkK, ph = this.walkPhase;
    this.legs.forEach((l, i) => {
      const r = this.legRest[i];
      const sc = Math.sin(ph * 2 + i * Math.PI * 0.5) * 0.4 * walk + (P.x.legs ? Math.sin(t * 16 + i * 1.6) * 0.28 * Math.abs(P.x.legs) : 0);
      const tapK = this.state === 'wait' && i === 3 ? P.x.footTap * 0.35 : 0;
      const lk = this.lieK || 0, tuck = this.rig.lie.tuck || [0, 0], sxl = i < 3 ? -1 : 1;   // 侧躺：腿往肚子那边收拢
      l.rotation.set(r.x - tapK, r.y + sc * 0.5 + sxl * tuck[0] * lk, r.z + sc * 0.4 + sxl * tuck[1] * lk);
      const flat = this.state === 'sleep' || this.state === 'off' ? 0.25 : 0;
      l.scale.y = 1 - flat;
    });
    const open = clamp(P.claw, 0, 1.3);
    this.clawOpen = this.fixedPose ? open : damp(this.clawOpen || 0, open, 40, dt);
    for (const c of this.claws) c.jaw.rotation.z = c.sx * (this.clawOpen * 0.45);
  }
}

/* ───────── ② 小水母（Codex）：微微压扁的绒布伞盖 + 浅色扇贝裙边，主色和浅色交替的扁丝带触手，两根浅色丝带当手 ───────── */
const JELLY_DOME_P = 2.14;
class Jelly extends Critter {
  constructor(o) {
    super('jellyfish', o);
    const T = this.T;
    this.gaitKind = 'glide'; this.speed = 1.0; this.stride = 0.5; this.floatY = 0.71;
    this.dims = { radius: 0.5, height: 1.1, top: 1.1 };
    this.shadowSize = [0.85, 0.85]; this.shadowAlpha = 0.5;
    this.idleActs = ['look', 'bubbles', 'twirl', 'happy', 'bubbles', 'wave', 'tilt'];
    this.actDur = { bubbles: 2.2, twirl: 2.0, wave: 1.6 };
    this.bell = this.pivot(this.torso, 0, 0, 0);
    // 伞盖：两侧近乎竖直、顶上圆圆的穹顶，平面上略扁（左右宽、前后窄一点）；比上一版小 8%，丝带更长，总高不变
    const bellGeo = blob({ a: 0.317, b: 0.386, bBot: 0.055, c: 0.281, cBack: 0.276, p: 2.35, center: [0, 0, 0],
      // 伞顶往更圆的穹顶收：上半球的方次从 2.35 渐变到 2.0（赤道和伞沿不动）
      deform: (P, d) => { if (d.y <= 0) return; const k = smooth(d.y / 0.6), pp = 2.35 + (JELLY_DOME_P - 2.35) * k; if (k <= 0) return;
        const r = Math.pow(Math.pow(Math.abs(d.x / 0.317), pp) + Math.pow(Math.abs(d.y / 0.386), pp) + Math.pow(Math.abs(d.z / (d.z >= 0 ? 0.281 : 0.276)), pp), -1 / pp); P.copy(d).multiplyScalar(r); } }, 76, 50);
    // 伞盖上的缝只在背面和两侧（脸上没有缝），深浅只要一半：远看几乎看不出来（设定图）
    this.bellMesh = this.part(bellGeo, this.mat('base', { seamK: 0.5, panels: resolvePanels(T, [
      seamV({ n: [0, 0, 1], y0: 0.17 }), seamV({ n: [0.7071, 0, 0.7071], y0: 0.1, side: -1 }), seamV({ n: [-0.7071, 0, 0.7071], y0: 0.1, side: -1 }),
    ]) }), this.bell);
    this.fuzz(this.bellMesh, 0.012, 0.75, 1);
    // 裙边：伞盖下沿一圈浅色布边；上沿是一道均匀的圆边，下沿是 12 瓣往下凸的圆弧扇贝，瓣与瓣之间才是小尖口
    const NS = 12;
    const frillGeo = ringSurface((u, v, P) => {
      const th = u * TAU, ph = v * TAU, x = 2 * (((u * NS + 0.5) % 1 + 1) % 1) - 1;
      const lobe = Math.sqrt(Math.max(0, 1 - x * x));
      const sn = Math.sin(ph), cs = Math.cos(ph);
      const R = 0.304, rt = 0.03, cyc = -0.03, hUp = 0.03, hDn = 0.02 + 0.046 * Math.pow(lobe, 0.85);
      const rr = R + rt * cs + (sn < 0 ? 0.008 * lobe * -sn : 0), y = cyc + (sn > 0 ? hUp : hDn) * sn;
      P.set(rr * Math.sin(th), y, rr * Math.cos(th) * 0.885);
    }, 168, 14);
    if (frillGeo.attributes.normal.getZ(0) < 0) { const I = frillGeo.index.array; for (let k = 0; k < I.length; k += 3) { const t2 = I[k + 1]; I[k + 1] = I[k + 2]; I[k + 2] = t2; } frillGeo.index.needsUpdate = true; frillGeo.computeVertexNormals(); }
    this.frill = this.part(frillGeo, this.mat('frill', { fur: 0.8 }), this.bell);
    // 触手：扁扁的毛绒丝带（宽面朝外），几乎竖直地垂下来，只在丝带自己的平面里轻轻波浪（约 1.2 个周期）；
    // 两圈：外圈浅色、内圈主色，从正面看一浅一深交替；长短不一，约为伞高的 1.2 倍
    const list = [[], []];
    const SPEC = [[0, 0.6, 1, 0.205], [60, 0.62, 1, 0.205], [-60, 0.6, 1, 0.205], [120, 0.5, 1, 0.2], [-120, 0.52, 1, 0.2], [180, 0.55, 1, 0.2],
      [30, 0.64, 0, 0.13], [-30, 0.63, 0, 0.13], [90, 0.56, 0, 0.13], [-90, 0.58, 0, 0.13], [150, 0.57, 0, 0.13], [-150, 0.55, 0, 0.13]];
    SPEC.forEach(([deg, L, pale, ra], i) => {
      const a = deg * DEG, rx = Math.sin(a), rz = Math.cos(a) * 0.88, top = -0.04;
      const tx = Math.cos(a), tz = -Math.sin(a), lam = L / 1.2, wav = 0.034 + 0.008 * ((i * 7) % 3) / 2, ph0 = i * 1.9;
      const geo = sweep((k, out) => {
        const d = k * L, wv = Math.sin(d / lam * TAU + ph0) * wav * smooth(k * 2.5), fl = 0.085 * d;
        out.set(rx * (ra + fl) + tx * wv, top - d, rz * (ra + fl) + tz * wv);
      }, { w: (k) => 0.094 * (1 - 0.12 * k), t: 0.034, p: 3.6, side: (k, out) => out.set(tx, 0, tz), rootCap: false }, 14, 40);
      list[pale].push({ geo, ph: i * 1.7 + this.rand(), top, L, w: 0.8 + 0.4 * ((i * 5) % 3) / 2, nu: 14, nv: 40, sd: [tx, tz], rd: [Math.sin(a), Math.cos(a)] });
    });
    this.tents = list.map((l, i) => { const tt = new Tentacles(l); this.part(tt.geo, this.mat(i ? 'pale' : 'base', { rest: true, fur: 0.8 }), this.bell); return tt; });
    // 两根浅色丝带当手（打字、挥手、拿道具）：从伞盖下前侧垂下来，末端微微往前卷
    const armMat = this.mat('pale', { fur: 0.8 });
    for (const sx of [-1, 1]) {
      const sh = this.pivot(this.bell, sx * 0.19, -0.055, 0.16); sh.rotation.set(-0.1, 0, sx * 0.12);
      const geo = sweep((k, out) => out.set(sx * Math.sin(k * 3.2) * 0.018, -k * 0.36, Math.sin(k * Math.PI * 0.9) * 0.028 + k * k * 0.03), { w: (k) => 0.094 * (1 - 0.12 * k), t: 0.034, p: 3.6, side: (k, out) => out.set(1, 0, 0), rootCap: false }, 16, 32);
      this.part(geo, armMat, sh);
      const hand = this.pivot(sh, 0, -0.35, 0.05);
      this.arms.push(sh); this.armRest.push(sh.rotation.clone());
      if (sx > 0) this.anchors.handR = hand; else this.anchors.handL = hand;
    }
    this.anchors.hat = this.pivot(this.bell, 0, 0.374, 0);
    this.anchors.front = this.bell;
    this.propPlace = {
      baton: { pos: [0, 0.0, 0.02], rot: [0.5, 0, -0.4] }, paper: { pos: [0.0, 0.0, 0.05], rot: [0.15, 0, 0] },
      lens: { pos: [0, 0.0, 0.03], rot: [0, 0, 0.1] }, book: { pos: [0.0, -0.02, 0.06], rot: [0.15, 0, 0] },
      keyboard: { pos: [0, -0.227, 0.54], rot: [0.12, 0, 0] }, crown: { scale: 0.78 },
    };
    this.buildFace({
      host: this.bellMesh,
      eyes: { x: 0.104, y: 0.14, w: 0.048, shape: 'oval' },
      mouth: { x: 0, y: 0.11, w: 0.068 },
      statics: [{ key: 'blush', x: -0.155, y: 0.093, w: 0.074 }, { key: 'blush', x: 0.155, y: 0.093, w: 0.074 }],
      blushColor: '#F3A3AC',
    });
    // 布标：伞盖侧面中段（对折的小布环）
    const th = hitFrom(bellGeo, [1.2, 0.16, -0.32], [0, 0.16, -0.06]);
    this.addTag(this.bellMesh, th.p, th.n, 0.15, 0.95);
    this.bubbleNext = 1;
    this.bodyMesh = this.bellMesh;     // 侧躺落地用：伞盖当身体
    this.initRich(RIGS.jellyfish);
  }
  idleMove(P, name, k, t) {
    if (name === 'bubbles') { P.face = 'happy'; P.mouth = 'o'; if (k > 0.2 && t > this.bubbleNext) { this.bubbleNext = t + 0.35; this.blow(); } return; }
    if (name === 'twirl') { P.ry += Math.sin(k * Math.PI) * 0.9; P.y += bump(k) * 0.05; P.face = 'happy'; P.swim = Math.max(P.swim, bump(k)); return; }
    super.idleMove(P, name, k, t);
  }
  blow() {
    const b = this.bubblePool.find((s) => !s.visible); if (!b) return;
    b.visible = true; this.bubbles.push({ sp: b, t0: this.t, x: (this.rand() - 0.5) * 0.12, ph: this.rand() * 6, s: 0.04 + this.rand() * 0.035 });
  }
  onCelebrate() { for (let i = 0; i < 5; i++) this.blow(); }
  poseSpecies(P, t, dt, age) {
    if (this.state === 'off') { const k = smooth(age / 1.5); P.y -= 0.36 * k; P.lx -= 0.22 * k; }   // 睡觉走侧躺（poseLie），只有关机才沉下去
  }
  celebratePose(P, k, t) {
    P.ry += smooth(k / 0.8) * TAU * 2; P.y += bump(Math.min(1, k * 1.2)) * 0.2; P.swim = 1; P.face = k < 0.5 ? 'laugh' : 'star';
    P.aL.z += 1.5; P.aR.z += 1.5; P.aLf.z += Math.sin(t * 14) * 0.2; P.aRf.z -= Math.sin(t * 14) * 0.2;
    if (k > 0.5 && !this._burst2) { this._burst2 = true; for (let i = 0; i < 5; i++) this.blow(); }
    if (k < 0.1) this._burst2 = false;
  }
  applySpecies(P, t, dt) {
    // 漂浮 + 伞盖一张一缩（游起来更快更用力）
    const swim = Math.max(P.swim, this.walkK);
    this.swimK = damp(this.swimK || 0, swim, 4, dt);
    const sp = 1 + this.swimK * 1.2;
    this.pulseP = (this.pulseP || 0) + dt * (1.3 + this.swimK * 2.0);
    const pk = Math.pow(0.5 + 0.5 * Math.sin(this.pulseP * TAU * 0.5), 2.2);
    const amp = (0.025 + this.swimK * 0.025) * P.x.motionScale;
    this.bell.scale.set(1 + pk * amp, 1 - pk * amp * 1.2, 1 + pk * amp);
    const lieK = this.lieK || 0;   // 侧躺时不再飘：落到枕头和垫子上
    this.body.position.y += (this.floatY + Math.sin(t * 1.4 + this.ph) * 0.03 * P.x.motionScale) * (1 - lieK);
    this.floatNow = this.body.position.y;
    const st = this.state, calm = st === 'sleep' || st === 'off';
    const tamp = calm ? 0.008 : st === 'run' ? 0.04 : st === 'error' ? 0.022 : 0.028 + this.swimK * 0.02;
    const tz = -0.1 * this.walkK + (calm ? -0.06 : 0), tx = Math.sin(this.cur.lz) * 0.06;
    const ck = calm ? smooth((t - this.stateT) / 1.5) : 0;
    // 侧躺：丝带顺着地面往一边铺开（重力方向换算到伞盖坐标里），不再往外炸开
    const lk = this.lieK || 0, TL = this.rig.lie.tent || [0, 0, 0, 0];
    for (const tt of this.tents) tt.update(t, tamp * P.x.motionScale, tx + lk * TL[0], tz + lk * TL[1], sp, lerp(0.28 * ck, TL[2], lk), lerp(0.2 * ck, TL[3], lk));
  }
  updateFxSpecies(P, t, dt, top) {
    for (let i = this.bubbles.length - 1; i >= 0; i--) {
      const b = this.bubbles[i], a = t - b.t0;
      if (a > 2.4 || a < 0 || this.still || this.fixedPose) { b.sp.visible = false; this.bubbles.splice(i, 1); continue; }
      const y0 = (this.floatNow || 0.6) * this.s + 0.12 * this.s;
      b.sp.position.set(0.08 * this.s + b.x + Math.sin(a * 3 + b.ph) * 0.02, y0 + a * 0.22, 0.22 * this.s);
      const s = b.s * (a < 0.2 ? a / 0.2 : 1); b.sp.scale.set(s, s, 1); b.sp.material.opacity = sat((2.4 - a) * 1.2) * 0.9;
    }
  }
  updateShadow(dt) {
    const h = (this.floatNow || 0.6) - 0.5;
    this.shadow.scale.set(this.shadowSize[0] * (1 - h * 0.3), this.shadowSize[1] * (1 - h * 0.3), 1);
    this.shadow.material.opacity = 0.5 * clamp(1.15 - h, 0.3, 1);
  }
}

/* ───────── 有头的物种共用：身子 + 头 + 小短手短脚 ───────── */
// 大脸短爪沿身体表面提肩：取书时爪尖露在脸颊前，打字时能碰到键帽。坐标为右肩，左肩镜像。
const PAW_SHOULDERS = {
  rabbit: { up: new THREE.Vector3(0.14, 0.39, 0.12), forward: new THREE.Vector3(0.14, 0.33, 0.105), typing: new THREE.Vector3(0.145, 0.305, 0.13) },
  fox: { up: new THREE.Vector3(0.295, 0.46, 0.165), forward: new THREE.Vector3(0.265, 0.34, 0.15), typing: new THREE.Vector3(0.19, 0.295, 0.181) },
};
// 扁片手臂（翅膀 / 鳍）的肩膀：关节点按身体表面往里缩 ins，肩上垫一团圆鼓鼓的软包把片根部包住
function bodyEdgeX(geo, y, z) { const h = surfacePoint(geo, 0, 0, new THREE.Vector3(-1, 0, 0), new THREE.Vector3(1.5, y, z)); return h ? h.p.x : null; }
function paddleShoulder(c, sx, o) {
  const xs = bodyEdgeX(c.bodyMesh.geometry, o.y, o.z ?? 0) ?? o.x, x = xs + (o.out ?? 0);
  const sh = c.pivot(c.torso, sx * x, o.y, o.z ?? 0);
  if (o.ball) { const g = c.shoulderBall || (c.shoulderBall = blob({ a: o.ball[0], b: o.ball[1], c: o.ball[2], center: [0, o.ball[3] ?? 0, 0] }, 28, 20)); c.part(g, o.mat, sh); }
  return sh;
}

class Headed extends Critter {
  buildHead(y, z, geo, tone = 'base', panels = [], extra = {}) {
    this.head = this.pivot(this.torso, 0, y, z); this.headless = false;
    this.headMesh = this.part(geo, this.mat(tone, Object.assign({ panels: resolvePanels(this.T, panels) }, extra)), this.head);
    this.fuzz(this.headMesh, 0.012, 0.75, 1);
    return this.headMesh;
  }
  // 小短手：充棉的圆头小条。肩膀是身体里长出来的一团圆鼓鼓的软包（肩球），关节点埋在身子里；
  // 手臂从肩球里伸出来，转到哪里肩球都不会露缝、也没有台阶。
  buildArms(o) {
    const L = o.len ?? 0.17, W = o.w ?? 0.11, Tk = o.t ?? 0.09, R = Math.max(W, Tk) * 0.5 * 1.1;
    const mat = this.mat(o.tone || 'base', o.palm ? { panels: resolvePanels(this.T, [panel([0, -L * 0.9, 0.03], [W * 0.38, W * 0.38, 0.05], o.palm, { seam: 0.0035 })]) } : {});
    const sf = surfacePoint(this.bodyMesh.geometry, 0, 0, new THREE.Vector3(-1, 0, 0), new THREE.Vector3(1.5, o.y, o.z ?? 0));
    const xin = Math.min(o.x - 0.012, (sf ? sf.p.x : o.x) - R * 0.5), d = o.x - xin;     // 关节点往身体里退 d
    this.shoulderInset = d;
    const ballGeo = blob({ a: R, b: R * 1.06, c: R * 0.96 }, 28, 20);
    for (const sx of [-1, 1]) {
      const sh = this.pivot(this.torso, sx * xin, o.y, o.z ?? 0); sh.rotation.set(o.rx ?? -0.1, 0, sx * (o.spread ?? 0.3));
      const tot = d + L, kj = d / tot;
      const geo = sweep((k, out) => { if (k <= kj) return out.set(sx * d * (k / kj), 0, 0); const q = (k - kj) / (1 - kj); out.set(sx * (d + Math.sin(q * 1.2) * 0.012), -q * L, Math.sin(q * Math.PI) * 0.012); },
        { w: (k) => W * (1 - 0.1 * Math.max(0, (k - kj) / (1 - kj))), t: (k) => Tk * (1 - 0.1 * Math.max(0, (k - kj) / (1 - kj))), rootCap: false }, 18, 22);
      this.part(geo, mat, sh);
      this.part(ballGeo, mat, sh);
      const hand = this.pivot(sh, sx * d, -L, 0.03);
      this.arms.push(sh); this.armRest.push(sh.rotation.clone());
      if (sx > 0) this.anchors.handR = hand; else this.anchors.handL = hand;
    }
    if (PAW_SHOULDERS[this.species]) this.shoulderRest = new THREE.Vector3(o.x, o.y, o.z ?? 0);
  }
  // 短腿：圆柱一样的小墩子，脚底一块圆片
  buildLegs(o) {
    const geo = blob({ a: o.a, b: o.b, c: o.c ?? o.a, p: 2.4, center: [0, o.b * 0.92, o.dz ?? 0], deform: (P) => { P.y = softFloor(P.y, -o.b * 0.86, 0.012); } }, 30, 22);
    const mat = this.mat(o.tone || 'base', o.sole ? { panels: resolvePanels(this.T, [panel([0, 0.0, 0], [o.a * 0.7, 0.03, o.a * 0.7], o.sole, { seam: 0.003 })]) } : {});
    for (const sx of [-1, 1]) { const pv = this.pivot(this.torso, sx * o.x, o.y ?? 0, o.z ?? 0); this.part(geo, mat, pv); this.legs.push(pv); this.legRest.push(pv.rotation.clone()); }
  }
  // 敲键盘：两只手往中间收，按在身前的小键盘上
  pose_run(P, t, age) { super.pose_run(P, t, age); P.aL.z -= 0.28; P.aR.z -= 0.28; }
  pose_reach(P) {
    super.pose_reach(P);
    if (!this.shoulderRest) return;
    P.aL.set(this.reachUp ? 2.70 : 1.34, 0.16, this.reachUp ? 0.36 : 0.14); P.aR.copy(P.aL);
    if (this.reachUp) P.hx = this.species === 'fox' ? -0.1 : -0.25;
  }
  applySpecies(P, t, dt) {
    if (this.shoulderRest) {
      const poses = PAW_SHOULDERS[this.species], right = this.arms[1].position;
      if (this._sa1) right.sub(this._sa1);     // 撤掉上一帧叠加的肩膀偏移（偏移由 applyRich 统一叠加）
      let target = this.shoulderRest;
      if (this.state === 'reach') target = this.reachUp ? poses.up : poses.forward;
      else if (this.state === 'run') target = poses.typing;
      const tg = this._shTg || (this._shTg = new THREE.Vector3()); tg.copy(target); tg.x -= this.shoulderInset;
      if (this.fixedPose || this.still || Motion.reduced || right.distanceToSquared(tg) < 1e-10) right.copy(tg);
      else right.lerp(tg, Motion.damp(11, dt));
      this.arms[0].position.set(-right.x, right.y, right.z);
    }
    const ph = this.walkPhase, k = this.walkK;
    if (this.legY0 == null) this.legY0 = this.legs[0] ? this.legs[0].position.y : 0;
    this.legs.forEach((l, i) => {
      const r = this.legRest[i], s = Math.sin(ph + i * Math.PI);
      const tapK = this.state === 'wait' && i === 1 ? P.x.footTap * 0.3 : 0;
      l.rotation.set(r.x + s * 0.45 * k - tapK, r.y, r.z);
      l.position.y = this.legY0 + Math.max(0, s) * 0.035 * k;
    });
    if (P.x.lev) this.legs.forEach((l) => { l.rotation.x += 0.35 * P.x.lev; });
  }
}

/* ───────── ③ 玉兔（Antigravity）：胖乎乎的大头、长长的竖耳（内耳粉到淡紫渐变）、右耳根别一颗金色毡布星星、奶油色肚皮、圆球尾巴 ───────── */
class Rabbit extends Headed {
  constructor(o) {
    super('rabbit', o);
    const T = this.T;
    this.gaitKind = 'hop'; this.speed = 1.25; this.stride = 0.34;
    this.dims = { radius: 0.49, height: 1.24, top: 1.24 };
    this.shadowSize = [0.95, 0.9];
    this.idleActs = ['look', 'hop', 'ear', 'wash', 'happy', 'tilt', 'ear', 'wave'];
    this.actDur = { hop: 1.0, ear: 0.9, wash: 2.4, wave: 1.6 };
    // 耷拉时耳朵往后倒、往外撇，软软地往后弯（不往前折）
    this.droopBend = -0.45; this.earDroopZ = 0.35; this.earDroopX = -0.9;
    this.waveArm = { x: 0.35, z: 1.55 };   // 头太大、手太短：往旁边抬到脸颊下面招（往前抬会藏进头里）
    // 身子：圆圆的小肚子（比头小得多）
    const body = blob({ a: 0.205, b: 0.215, bBot: 0.205, c: 0.18, cBack: 0.175, p: 2.1, center: [0, 0.225, 0], deform: (P) => { P.y = softFloor(P.y, -0.19, 0.02); } }, 64, 44);
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [panel([0, 0.215, 0.175], [0.118, 0.145, 0.1], 'cream', { seam: 0.0045 }), seamV({ side: -1 })]) }), this.torso);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    // 头：横着的椭圆大团子（宽 : 高 ≈ 1.48），头顶圆拱、下巴往里收，最宽处在脸颊；头压进身子一点
    const head = this.buildHead(0.36, 0.0, blob({ a: 0.31, b: 0.24, bBot: 0.22, c: 0.25, cBack: 0.245, p: 2.0, center: [0, 0.2, 0.0],
      deform: (P, d) => { const ch = Math.exp(-(((d.y + 0.2) / 0.4) ** 2)) * (0.45 + 0.55 * Math.max(0, d.z)); P.x *= 1 + 0.06 * ch - 0.05 * Math.max(0, d.y) ** 2; } }, 72, 52),
    'base', [seamV({ side: 1, y0: 0.33 }), seamV({ side: -1 })]);
    // 鼻子：粉色毡布小倒三角（会一抽一抽）
    const nh = surfacePoint(head.geometry, 0, 0.19);
    const noseGeo = pillow([[-0.022, 0.012], [0.022, 0.012], [0.006, -0.014], [-0.006, -0.014]], { t: 0.009, full: 0.5 }, 28, 12);
    this.nose = this.part(noseGeo, felt('#EE9AAA'), this.head, nh.p.x, nh.p.y, nh.p.z - 0.002);
    this.nose.lookAt(this.nose.position.clone().add(nh.n)); this.nose.rotateZ(0);
    // 耳朵：长长的叶子形充棉片，根部埋进头顶；内耳一块渐变拼布（下淡紫 → 上粉）
    this.earBend = [];
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.128, 0.335, -0.02); pv.rotation.set(-0.08, sx * 0.18, -sx * 0.07);
      const geo = pillow([[0, -0.03], [0.07, -0.005], [0.105, 0.09], [0.115, 0.21], [0.104, 0.33], [0.074, 0.43], [0.036, 0.488], [0, 0.498], [-0.036, 0.488], [-0.074, 0.43], [-0.104, 0.33], [-0.115, 0.21], [-0.105, 0.09], [-0.07, -0.005]],
        { t: 0.027, tBack: 0.033, full: 0.7, center: [0, 0.22], deform: (P) => { const k = sat(P.y / 0.498); P.z += 0.026 * Math.sin(k * Math.PI) - 0.012 * k; P.z -= 0.04 * (P.x / 0.115) ** 2 * (0.3 + k); } }, 56, 18);
      const mat = this.mat('base', { rest: true, panels: [{ c: [0, 0.255, 0.06], r: [0.082, 0.205, 0.06], type: 1, seam: 0.0035, color: '#CBBDE4', color2: '#EFB9C2', grad: 0.13, fixed: true }] });
      this.part(geo, mat, pv);
      this.earBend.push(new Bender(geo, 0.49));
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    // 金色毡布五角星发夹：别在右耳（画面右边那只）耳根正面，鼓鼓的，跟着耳朵动
    const star = new THREE.Mesh(puffyStar(0.046, 0.09, 0.033, 5), felt('#F1BE45', { sheenColor: '#FFF0B8' }));
    star.position.set(0.012, 0.115, 0.064); star.rotation.set(-0.26, 0.12, 0.28);
    star.castShadow = true; this.ears[1].add(star); this.star = star;
    // 小短手（往下垂、圆胖）、脚、圆球尾巴
    this.buildArms({ x: 0.155, y: 0.335, z: 0.035, len: 0.15, w: 0.108, t: 0.098, spread: 0.2, rx: -0.16 });
    this.buildLegs({ x: 0.1, a: 0.082, b: 0.06, c: 0.1, dz: 0.03, y: 0 });
    this.tail = this.pivot(this.torso, 0, 0.13, -0.165); this.tailRest = new THREE.Euler();
    this.part(blob({ a: 0.068, b: 0.066, c: 0.062 }, 30, 20), this.mat('base', { fur: 1.3 }), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.41, -0.01);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.03], rot: [0.6, 0, -0.4] }, paper: { pos: [0.02, 0.0, 0.05], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0.0, 0.04], rot: [0, 0, 0.2] }, book: { pos: [0.02, -0.02, 0.05], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.232, 0.29], rot: [0.1, 0, 0], scale: 0.85 }, crown: { scale: 0.72 },
    };
    this.anchors.hat.position.y = 0.43;
    this.buildFace({
      host: head,
      eyes: { x: 0.118, y: 0.215, w: 0.05, shape: 'oval' },
      mouth: { x: 0, y: 0.163, w: 0.062, map: { smile: 'w' } },
      statics: [{ key: 'blush', x: -0.18, y: 0.152, w: 0.078 }, { key: 'blush', x: 0.18, y: 0.152, w: 0.078 }],
      blushColor: '#F4A5AE',
    });
    const th = hitFrom(body, [1.0, 0.13, -0.5], [0, 0.13, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.rabbit);
  }
  idleMove(P, name, k, t) {
    if (name === 'ear') { P.eR.x -= bump(k) * 0.8; P.bend += Math.sin(k * Math.PI * 3) * 0.35; return; }
    if (name === 'wash') { const b = bump(k); P.aL.x += 1.6 * b; P.aR.x += 1.6 * b; P.aL.z -= 0.35 * b; P.aR.z -= 0.35 * b; P.aLf.x += Math.sin(t * 9) * 0.15 * b; P.aRf.x += Math.sin(t * 9 + 1.5) * 0.15 * b; P.face = 'happy'; P.mouth = 'w'; P.hx += 0.1 * b; return; }
    super.idleMove(P, name, k, t);
  }
  poseSpecies(P, t, dt, age) {
    const waving = this.state === 'wave' || (this.shot && this.shot.kind === 'wave');
    if (waving) { P.eR.x -= 0.12 + Math.sin(t * 11) * 0.12; P.bend += Math.sin(t * 7) * 0.12; P.hz -= 0.06; }
    // 出错：耳朵只半耷拉（设定图里耳朵基本立着，只加汗滴）；睡觉：耳朵往后软软地搭着
    if (this.state === 'error') P.droop *= 0.4;
    if (this.state === 'sleep') { P.bend -= 0.25; P.hz += 0.1; }
  }
  celebratePose(P, k, t) {
    const k1 = clamp(k / 0.5, 0, 1), k2 = clamp((k - 0.52) / 0.36, 0, 1);
    const j = Math.sin(k1 * Math.PI) * 0.3 + Math.sin(k2 * Math.PI) * 0.14;
    P.y += j; P.sq += j > 0.03 ? 0.07 : -0.09;
    P.ry += Math.sin(k1 * Math.PI) * 0.7 - Math.sin(k2 * Math.PI) * 0.35; P.lz += Math.sin(k1 * TAU) * 0.2;
    P.bend -= Math.sin(k1 * TAU * 1.5) * 0.8; P.eL.x -= 0.4 * bump(k1); P.eR.x -= 0.4 * bump(k1);
    P.aL.z += 1.9; P.aR.z += 1.9; P.face = k < 0.6 ? 'laugh' : 'star';
  }
  applySpecies(P, t, dt) {
    super.applySpecies(P, t, dt);
    for (let i = 0; i < 2; i++) this.earBend[i].set(-0.06 + this.bendNow * (i ? 1 : 0.92), 0);
    const tw = ((t + this.ph) % 2.6) < 0.5 ? Math.sin(t * 38) * 0.1 * P.x.motionScale : 0;
    this.nose.scale.set(1 + tw * 0.5, 1 - tw, 1);
    const air = P.x.air || 0;
    this.legs.forEach((l, i) => { l.rotation.x -= air * 0.5 * this.walkK; });
  }
}

/* ───────── ④ 小鲸鱼（DeepSeek 预设）：圆滚滚的紫色身子、奶油色带沟纹的肚皮、头顶毡布喷水、两片胸鳍、往上翘的尾巴 ───────── */
class Whale extends Critter {
  constructor(o) {
    super('whale', o);
    const T = this.T;
    this.gaitKind = 'swim'; this.speed = 1.05; this.stride = 0.6; this.floatY = 0.04;
    this.dims = { radius: 0.55, height: 0.95, top: 0.95 };
    this.shadowSize = [1.0, 1.2]; this.shadowAlpha = 0.7;
    this.idleActs = ['look', 'spout', 'roll', 'happy', 'wave', 'tilt', 'spout'];
    this.actDur = { spout: 1.8, roll: 2.0, wave: 1.6 };
    // 身子：水滴形——前面圆、往后拉长收窄，收进尾柄里（侧面看前圆后收）
    const body = blob({ a: 0.36, b: 0.36, bBot: 0.34, c: 0.345, cBack: 0.47, p: 2.1, center: [0, 0.375, 0.06], deform: (P) => {
      if (P.z < 0) { const k = smooth(-P.z / 0.47); P.x *= 1 - 0.36 * k * k; P.y = P.y * (1 - 0.32 * k * k) + 0.05 * k * k; }
      P.y = softFloor(P.y, -0.33, 0.02);
    } }, 80, 56);
    // 奶油色肚皮：分界前高后低，侧面看是一弯月牙
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [panel([0, 0.02, 0.22], [0.56, 0.34, 0.6], 'cream', { seam: 0.005 }), seamV({ side: 1, y0: 0.52 }), seamV({ side: -1, y0: 0.3 })]) }), this.torso);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    // 尾柄：又粗又弯，从身后下方往后上方翘（根部粗约为身宽的 0.3）
    const stalk = sweep((k, out) => out.set(0, 0.3 + 0.21 * Math.pow(k, 1.5), -0.25 - 0.3 * k + 0.02 * k * k), { w: (k) => lerp(0.25, 0.1, Math.pow(k, 0.75)), t: (k) => lerp(0.22, 0.085, Math.pow(k, 0.75)), rootCap: false }, 22, 22);
    this.part(stalk, this.mat('base', {}), this.torso);
    // 尾鳍：两瓣大的充棉片，立着（宽面朝后），展开约为身宽的一半，中间有凹口，往后倾，尖端略低于背顶
    this.fluke = this.pivot(this.torso, 0, 0.5, -0.53); this.fluke.rotation.x = -0.35;
    const flukeGeo = pillow(polar((th) => 0.104 * (1 + 1.05 * gA(th, 28, 26) + 1.05 * gA(th, 152, 26) - 0.36 * gA(th, 90, 13) - 0.22 * gA(th, 270, 40)), 64, 0, 0.07),
      { t: 0.03, full: 0.6, center: [0, 0.05] }, 64, 18);
    place(flukeGeo, { rx: 0.12, y: 0.02 });
    this.part(flukeGeo, this.mat('base', {}), this.fluke);
    // 头顶喷水：浅蓝毡布的三瓣水花（很薄），中间一瓣高一点、颜色浅一点，两边的往外 45° 再往下卷；底下一小段短柄
    this.spout = this.pivot(this.torso, 0, 0.712, 0.05); this.spout.rotation.x = -0.1;
    const petal = (len, wid, curl, sx) => pillow([[0, 0], [wid * 0.32, len * 0.22], [wid * 0.5, len * 0.6], [wid * 0.36, len * 0.9], [0, len], [-wid * 0.36, len * 0.9], [-wid * 0.5, len * 0.6], [-wid * 0.32, len * 0.22]],
      { t: 0.0095, full: 0.5, center: [0, len * 0.5], deform: (P) => { const k = sat(P.y / len), a = -sx * curl * k * k, c = Math.cos(a), sn = Math.sin(a), x = P.x, y = P.y; P.x = x * c - y * sn; P.y = x * sn + y * c; } }, 32, 10);
    const spMat = felt('#CFE2F0', { sheenColor: '#F2F8FF' }), spMat2 = felt('#E1EDF6', { sheenColor: '#FFFFFF' }); this.feltMats = [spMat, spMat2]; this.feltCols = ['#CFE2F0', '#E1EDF6'];
    this.part(tube((k, out) => out.set(0, -0.02 + k * 0.05, 0), () => 0.017, 12, 6), spMat, this.spout);
    this.part(place(petal(0.12, 0.074, 0, 1), { rx: -0.12, y: 0.025 }), spMat2, this.spout);
    for (const sx of [-1, 1]) this.part(place(petal(0.108, 0.078, 0.55, sx), { rz: -sx * 0.8, x: sx * 0.01, y: 0.022 }), spMat, this.spout);
    // 胸鳍（当手臂用）：大的圆桨，根部插进身子里，往下后方斜
    const finMat = this.mat('base', {});
    for (const sx of [-1, 1]) {
      const sh = paddleShoulder(this, sx, { y: 0.21, z: 0.13, out: -0.012, mat: finMat, ball: [0.065, 0.07, 0.085, -0.03] }); sh.rotation.set(-0.3, sx * 0.3, sx * 1.0);
      // 短而扁的布桨：宽厚比约 2.2:1，鳍尖略宽、圆头，根部收窄
      const fin = pillow(polar((th) => { const a = 0.09, b = 0.14; return 1 / Math.sqrt((Math.cos(th * DEG) / a) ** 2 + (Math.sin(th * DEG) / b) ** 2) * (1 + 0.16 * gA(th, 270, 60)); }, 44, 0, -0.14), { t: 0.04, full: 0.6, center: [0, -0.14] }, 48, 20);
      place(fin, { ry: 0 });
      this.part(fin, finMat, sh);
      const hand = this.pivot(sh, 0, -0.25, 0);
      this.arms.push(sh); this.armRest.push(sh.rotation.clone());
      if (sx > 0) this.anchors.handR = hand; else this.anchors.handL = hand;
    }
    // 皇冠戴在喷泉外面一圈（主持时喷泉缩小，从皇冠中间冒出来，不会和花瓣互相穿插）
    this.anchors.hat = this.pivot(this.torso, 0, 0.705, 0.05);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.2, 0, -1.2] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, -0.6] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, -0.8] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, -0.6] },
      keyboard: { pos: [0, 0.06, 0.43], rot: [0.1, 0, 0] }, crown: { scale: 0.82 },
    };
    this.T.grooveC = mixS(this.T.cream, '#7a6a58', 0.32);
    this.buildFace({
      host: this.bodyMesh,
      eyes: { x: 0.125, y: 0.43, w: 0.05, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.385, w: 0.07, fx: 'g' },
      statics: [{ key: 'blush', x: -0.2, y: 0.36, w: 0.08 }, { key: 'blush', x: 0.2, y: 0.36, w: 0.08 }, { key: 'vgrooves', x: 0, y: 0.16, w: 0.38, h: 0.26, tint: 'grooveC' }],
      blushColor: '#F2A3B4',
    });
    const th = hitFrom(body, [1.0, 0.22, -0.55], [0, 0.22, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.whale);
  }
  recolor() { if (this.T) this.T.grooveC = mixS(this.T.cream, '#7a6a58', 0.32); super.recolor(); (this.feltMats || []).forEach((m, i) => m.color.set(this.offK > 0 ? mixS(this.feltCols[i], GRAY, this.offK * 0.8) : this.feltCols[i])); }
  idleMove(P, name, k, t) {
    if (name === 'spout') { P.face = 'happy'; P.sq += bump(k) * 0.05; if (k > 0.25 && this.sprayT < this.t - 1.2) this.sprayT = this.t; return; }
    if (name === 'roll') { P.lz += Math.sin(k * Math.PI) * 0.4; P.face = 'happy'; P.swim = bump(k); return; }
    super.idleMove(P, name, k, t);
  }
  onCelebrate() { this.sprayT = this.t; }
  pose_run(P, t, age) { super.pose_run(P, t, age); P.aL.z -= 0.62; P.aR.z -= 0.62; P.aL.x -= 0.15; P.aR.x -= 0.15; }
  pose_reach(P) {
    super.pose_reach(P);
    // 胸鳍的静止姿态朝外后方，取递时先收向身前。
    P.aL.x -= 0.30; P.aL.y -= 0.35; P.aL.z -= 0.70; P.aR.copy(P.aL);
  }
  poseSpecies(P, t, dt, age) { if (this.walkK > 0.05) P.y += 0.1 * this.walkK; }
  celebratePose(P, k, t) { P.lz += smooth(k / 0.7) * TAU; P.y += bump(k) * 0.22; P.swim = 1; P.face = k < 0.5 ? 'laugh' : 'star'; P.aL.z += 0.7; P.aR.z += 0.7; P.aLf.z += Math.sin(t * 12) * 0.3; P.aRf.z -= Math.sin(t * 12) * 0.3; }
  applySpecies(P, t, dt) {
    const swim = Math.max(P.swim, this.walkK);
    this.swimK = damp(this.swimK || 0, swim, 4, dt);
    this.finP = (this.finP || 0) + dt * (1.0 + this.swimK * 3.0);
    this.fluke.rotation.x = -0.35 + Math.sin(this.finP * TAU * 0.5) * (0.12 + this.swimK * 0.3) * P.x.motionScale;
    this.torso.rotation.x += Math.sin(this.finP * TAU * 0.5 + 1.2) * 0.035 * this.swimK * P.x.motionScale;
    this.body.position.y += this.floatY + (Math.sin(t * 1.25 + this.ph) * 0.5 + 0.5) * 0.025 * P.x.motionScale;
    this.floatNow = this.body.position.y;
    if (this.state !== 'run') this.arms.forEach((a, i) => { a.rotation.x += Math.sin(this.finP * TAU * 0.5 + i) * 0.12 * (0.3 + this.swimK) * P.x.motionScale; });
    // 戴皇冠时喷泉缩到 0.58 倍，从皇冠中间冒出来
    const ck = this.fixedPose ? Number(P.crown || !!this.forceCrown) : this.propK.crown || 0;
    this.spout.scale.setScalar((1 - 0.42 * Math.min(1, ck)) * (1 + Math.max(0, Math.sin((t - this.sprayT) * 9)) * 0.12 * sat(1.6 - (t - this.sprayT)) * P.x.motionScale));
  }
  updateFxSpecies(P, t, dt, top) {
    const a = t - this.sprayT;
    this.sprays.forEach((d, i) => {
      d.visible = a >= 0 && a < 1.6 && !this.still && !this.fixedPose; if (!d.visible) return;
      const ang = i / this.sprays.length * TAU, k = clamp(a - (i % 3) * 0.06, 0, 2);
      d.position.set(Math.cos(ang) * 0.16 * k, top - 0.04 + 1.1 * k - 1.3 * k * k, 0.08 * this.s + Math.sin(ang) * 0.1 * k);
      const s = 0.035 + (i % 3) * 0.01; d.scale.set(s, s, 1); d.material.opacity = sat((1.6 - a) * 2);
    });
  }
  updateShadow(dt) { const h = (this.floatNow || 0.04); const k = clamp(1.15 - h * 1.2, 0.4, 1); this.shadow.scale.set(this.shadowSize[0] * k, this.shadowSize[1] * k, 1); this.shadow.material.opacity = 0.7 * k; }
}

/* ───────── ⑤ 小熊（Qwen 预设）：橄榄绿、扁圆大头、圆耳朵（奶油色内耳）、奶油色口鼻、刺绣棕色鼻头、圆肚皮 ───────── */
class Bear extends Headed {
  constructor(o) {
    super('bear', o);
    this.gaitKind = 'waddle'; this.speed = 1.0; this.stride = 0.26;
    this.dims = { radius: 0.42, height: 1.04, top: 1.04 };
    this.shadowSize = [0.95, 0.85];
    this.idleActs = ['look', 'scratch', 'happy', 'tummy', 'wave', 'tilt', 'stretch'];
    this.actDur = { scratch: 1.8, tummy: 2.0, wave: 1.6, stretch: 1.8 };
    const T = this.T;
    this.buildLegs({ x: 0.13, a: 0.092, b: 0.09, c: 0.095, y: 0, z: 0.0 });
    const body = blob({ a: 0.245, b: 0.25, bBot: 0.19, c: 0.18, cBack: 0.172, p: 2.2, center: [0, 0.3, 0] }, 64, 46);
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [panel([0, 0.3, 0.17], [0.118, 0.12, 0.1], 'cream', { seam: 0.0045 }), seamV({ side: 1, y0: 0.43 }), seamV({ side: -1 })]) }), this.torso);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    // 头：圆圆的（宽 : 高 ≈ 1.25，头宽约为两臂张开的 0.77），头顶是圆的，往下压进身子一点
    const head = this.buildHead(0.485, 0.0, blob({ a: 0.29, b: 0.26, bBot: 0.22, c: 0.245, cBack: 0.238, p: 2.05, center: [0, 0.225, 0] }, 72, 52),
      'base', [seamV({ side: 1, y0: 0.32 }), seamV({ side: -1 }), seamV({ n: [0, 0, 1], y0: 0.3 })]);
    this.muzzle = this.part(blob({ a: 0.102, b: 0.08, c: 0.075, p: 2.2, center: [0, 0.158, 0.2] }, 40, 28), this.mat('cream', { fur: 0.8 }), this.head);
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.2, 0.402, -0.02); pv.rotation.set(-0.12, sx * 0.25, -sx * 0.3);
      const geo = pillow(polar((th) => 0.078 * (1 - 0.08 * gA(th, 270, 50)), 48), { t: 0.032, full: 0.6, center: [0, 0] }, 52, 20);
      this.part(geo, this.mat('base', { panels: resolvePanels(T, [panel([0, -0.006, 0.03], [0.047, 0.047, 0.04], 'cream', { seam: 0.0035 })]) }), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.3;
    this.buildArms({ x: 0.205, y: 0.455, z: 0.0, len: 0.22, w: 0.108, t: 0.1, spread: 0.5 });
    this.tail = this.pivot(this.torso, 0, 0.19, -0.165); this.tailRest = new THREE.Euler();
    this.part(blob({ a: 0.052, b: 0.05, c: 0.048 }, 24, 16), this.mat('base', {}), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.465, 0.0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.31, 0.3], rot: [0.1, 0, 0], scale: 0.9 }, crown: { scale: 0.82 },
    };
    this.buildFace({
      host: head, mouthHost: this.muzzle,
      eyes: { x: 0.128, y: 0.258, w: 0.05, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.13, w: 0.058, fx: 'g', map: { smile: 'cat', laugh: 'laugh', open: 'open' } },
      statics: [{ key: 'noseBear', host: this.muzzle, x: 0, y: 0.186, w: 0.094 }, { key: 'blush', x: -0.175, y: 0.192, w: 0.072, h: 0.056 }, { key: 'blush', x: 0.175, y: 0.192, w: 0.072, h: 0.056 }],
      blushColor: '#EE8A68',
    });
    const th = hitFrom(body, [1.0, 0.18, -0.5], [0, 0.18, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.bear);
  }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'scratch') { P.aR.x += 2.3 * b; P.aR.z += 0.2 * b; P.aRf.x += Math.sin(t * 14) * 0.1 * b; P.hz -= 0.15 * b; P.face = 'happy'; return; }
    if (name === 'tummy') { P.aL.x += 0.9 * b; P.aR.x += 0.9 * b; P.aL.z -= 0.5 * b; P.aR.z -= 0.5 * b; P.aLf.x += Math.sin(t * 7) * 0.08 * b; P.face = 'happy'; P.lx -= 0.05 * b; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 2.5)) * (1 - k * 0.5); P.y += j * 0.16; P.sq += j > 0.1 ? 0.06 : -0.08; P.aL.z += 2.2; P.aR.z += 2.2; P.aL.x += 0.3; P.aR.x += 0.3; P.aLf.z += Math.sin(t * 15) * 0.15; P.aRf.z -= Math.sin(t * 15) * 0.15; P.hz += Math.sin(k * TAU * 2) * 0.12; P.face = k < 0.55 ? 'laugh' : 'star'; }
}

/* 毡布喙（两片）：上喙是圆鼓鼓的圆角三角，下喙小一号挂在 jaw 上——大笑、说话、惊讶时张开，露出里面深红的一小块；吐舌时伸出一点粉色舌头。
   kind 'down'（猫头鹰：尖朝下、略朝前）或 'fwd'（企鹅：平着往前伸的三角楔） */
const BEAK_OPEN = { laugh: 0.5, talk: 0.34, o: 0.36, open: 0.36, shock: 0.44, tongue: 0.24, smile: 0.06, w: 0.06, cat: 0.06, tiny: 0.12, wavy: 0.05, frown: 0, flat: 0, none: 0 };
function feltBeak(c, parent, at, kind, mat, s = 1) {
  const root = new THREE.Group(); root.position.copy(at); parent.add(root);
  const tri = (w, h, r) => { const pts = []; for (const [cx, cy, a0, a1] of [[-w / 2 + r, h / 2 - r, 90, 210], [0, -h / 2 + r, 210, 330], [w / 2 - r, h / 2 - r, 330, 450]]) for (let i = 0; i <= 4; i++) { const a = (a0 + (a1 - a0) * i / 4) * DEG; pts.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]); } return pts; };
  const inner = felt('#9a3b42', { fur: 0.3 }), tongueM = felt('#EE8E9A', { fur: 0.3 });
  c.feltMats = (c.feltMats || []); c.feltFixed = (c.feltFixed || []); c.feltFixed.push([inner, '#9a3b42'], [tongueM, '#EE8E9A']);
  const jaw = new THREE.Group(); root.add(jaw);
  let tongue;
  if (kind === 'down') {
    // 上喙：圆角三角（上边宽、尖朝下），往前鼓
    const up = pillow(tri(0.1 * s, 0.084 * s, 0.026 * s), { tFront: 0.036 * s, tBack: 0.012 * s, full: 0.78, center: [0, 0.006 * s] }, 40, 14);
    const um = new THREE.Mesh(place(up, { rx: 0.32 }), mat); um.castShadow = true; root.add(um);
    jaw.position.set(0, -0.016 * s, 0.004 * s);
    const lo = pillow(tri(0.066 * s, 0.05 * s, 0.018 * s), { tFront: 0.022 * s, tBack: 0.008 * s, full: 0.7, center: [0, 0] }, 30, 10);
    const lm = new THREE.Mesh(place(lo, { rx: 0.18, y: -0.012 * s, z: -0.004 * s }), mat); lm.castShadow = true; jaw.add(lm);
    root.add(new THREE.Mesh(place(blob({ a: 0.03 * s, b: 0.03 * s, c: 0.01 * s }, 16, 10), { y: -0.034 * s, z: 0.0 }), inner));
    tongue = new THREE.Mesh(place(blob({ a: 0.016 * s, b: 0.012 * s, c: 0.008 * s }, 14, 8), { y: -0.04 * s, z: 0.014 * s }), tongueM); jaw.add(tongue);
    c.beakSign = -1;
  } else {
    // 企鹅：平着往前伸的圆鼓三角楔，上喙顶上鼓、下面平
    const up = pillow(tri(0.096 * s, 0.084 * s, 0.024 * s).map(([x, y]) => [x, -y]), { tFront: 0.012 * s, tBack: 0.03 * s, full: 0.75, center: [0, 0] }, 40, 14);
    const um = new THREE.Mesh(place(up, { rx: Math.PI / 2, y: 0.008 * s, z: 0.03 * s }), mat); um.castShadow = true; root.add(um);
    jaw.position.set(0, -0.004 * s, -0.008 * s);
    const lo = pillow(tri(0.074 * s, 0.064 * s, 0.02 * s).map(([x, y]) => [x, -y]), { tFront: 0.02 * s, tBack: 0.008 * s, full: 0.7, center: [0, 0] }, 30, 10);
    const lm = new THREE.Mesh(place(lo, { rx: Math.PI / 2, y: -0.004 * s, z: 0.032 * s }), mat); lm.castShadow = true; jaw.add(lm);
    root.add(new THREE.Mesh(place(blob({ a: 0.032 * s, b: 0.01 * s, c: 0.03 * s }, 16, 10), { y: -0.002 * s, z: 0.026 * s }), inner));
    tongue = new THREE.Mesh(place(blob({ a: 0.016 * s, b: 0.006 * s, c: 0.014 * s }, 14, 8), { y: 0.002 * s, z: 0.05 * s }), tongueM); jaw.add(tongue);
    c.beakSign = 1;
  }
  tongue.visible = false;
  c.beakJaw = jaw; c.beakTongue = tongue; c.beakOpen = 0; c.beakKind = kind; c.beakS = s; c.beakJaw0 = jaw.position.clone();
  return root;
}
// 每帧：按当前嘴型张合下喙
function beakUpdate(c, dt) {
  if (!c.beakJaw) return;
  const st = (c.fixedPose ? c.P.mouth || FACE_SPEC[c.faceOverride || c.P.face].mouth : c.beakMouth) || 'smile';
  let want = BEAK_OPEN[st] ?? 0.06;
  if (st === 'wavy') want += Math.sin(c.t * 18) * 0.04 * c.P.x.motionScale;
  c.beakOpen = c.fixedPose ? want : damp(c.beakOpen, want, 16, dt);
  // 猫头鹰：下喙往下掉一点再往前翻，露出里面深红的一小块；企鹅：下喙往下张开
  if (c.beakKind === 'down') { c.beakJaw.rotation.x = -c.beakOpen * 0.55; c.beakJaw.position.y = c.beakJaw0.y - c.beakOpen * 0.05 * c.beakS; }
  else c.beakJaw.rotation.x = c.beakOpen * 1.0;
  c.beakTongue.visible = st === 'tongue';
}

/* ───────── ⑥ 猫头鹰（Kimi 预设）：海蓝蛋形身子、心形的奶油色大脸盘（一直到肚子）、两个圆耳簇、翅膀、黄色毡布喙和三趾脚 ───────── */
class Owl extends Critter {
  constructor(o) {
    super('owl', o);
    const T = this.T;
    this.gaitKind = 'hop'; this.speed = 0.95; this.stride = 0.24;
    this.dims = { radius: 0.5, height: 0.92, top: 0.92 };
    this.shadowSize = [1.0, 0.85];
    this.idleActs = ['look', 'swivel', 'flap', 'happy', 'tilt', 'swivel', 'wave'];
    this.actDur = { swivel: 2.4, flap: 1.2, wave: 1.6 };
    this.head = this.pivot(this.torso, 0, 0, 0); this.headless = false;
    // 身子：圆滚滚的球（不算耳簇和脚，高 : 宽 ≈ 1.1），头顶也宽（约为底部的 0.79），不是上窄下宽的企鹅身形
    const body = loft([[0.03, 0, 0, 0], [0.034, 0.19, 0.15, 0.145], [0.09, 0.305, 0.232, 0.224], [0.2, 0.355, 0.268, 0.258], [0.34, 0.365, 0.274, 0.264], [0.5, 0.356, 0.268, 0.258], [0.63, 0.33, 0.25, 0.24], [0.73, 0.284, 0.216, 0.208], [0.795, 0.2, 0.155, 0.15], [0.826, 0.1, 0.08, 0.077], [0.835, 0, 0, 0]], { p: 2.05 }, 76, 54);
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [
      panel([0, 0.43, 0.25], [0.27, 0.33, 0.21], 'cream', { seam: 0.0045 }), panel([-0.104, 0.636, 0.23], [0.162, 0.152, 0.17], 'cream', { seam: 0.0045 }), panel([0.104, 0.636, 0.23], [0.162, 0.152, 0.17], 'cream', { seam: 0.0045 }),
      seamV({ side: -1 }), seamV({ side: 1, y0: 0.79 }),
    ]) }), this.head);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    const yel = felt('#E9A23B', { sheenColor: '#FFE1A0' }); this.feltMats = [yel];
    // 喙：圆鼓鼓的黄色毡布三角（两片，能张嘴）
    const bp = surfacePoint(body, 0, 0.552);
    this.beak = feltBeak(this, this.head, new THREE.Vector3(0, bp.p.y, bp.p.z - 0.008), 'down', yel, 1.05);
    // 耳簇：两个圆圆的小鼓包
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.218, 0.77, -0.02); pv.rotation.set(-0.1, 0, -sx * 0.38);
      this.part(blob({ a: 0.064, b: 0.072, c: 0.052, center: [0, 0.035, 0] }, 28, 20), this.mat('base', {}), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.4;
    // 翅膀：宽而鼓的圆翅膀（宽 : 长 ≈ 0.55），根部插在肩侧，下端往外翘
    const wingMat = this.mat('base', {});
    for (const sx of [-1, 1]) {
      const sh = paddleShoulder(this, sx, { y: 0.56, z: -0.01, out: 0.006, mat: wingMat, ball: [0.05, 0.07, 0.075, -0.035] }); sh.rotation.set(0.05, 0, sx * 0.3);
      const wing = pillow(polar((th) => { const a = 0.088, b = 0.158; return 1 / Math.sqrt((Math.cos(th * DEG) / a) ** 2 + (Math.sin(th * DEG) / b) ** 2) * (1 + 0.14 * gA(th, 270, 46)); }, 48, 0, -0.14),
        { t: 0.036, full: 0.62, center: [0, -0.14], deform: (P) => { P.z += 0.05 * smooth((-P.y - 0.12) / 0.17); } }, 52, 18);
      place(wing, { ry: sx * 1.12 });
      this.part(wing, wingMat, sh);
      const hand = this.pivot(sh, 0, -0.27, 0.045);
      this.arms.push(sh); this.armRest.push(sh.rotation.clone());
      if (sx > 0) this.anchors.handR = hand; else this.anchors.handL = hand;
    }
    // 脚：大的黄色毡布三趾脚，三个圆瓣朝前，露在身体前面
    for (const sx of [-1, 1]) {
      const ft = this.pivot(this.torso, sx * 0.125, 0.018, 0.185); ft.rotation.y = sx * 0.12;
      const foot = pillow(polar((th) => 0.062 * (0.78 + 0.42 * Math.max(gA(th, 238, 15), gA(th, 270, 15), gA(th, 302, 15)) + 0.06 * gA(th, 90, 60)), 72, 0, 0), { t: 0.022, full: 0.5, center: [0, 0] }, 72, 14);
      place(foot, { rx: -Math.PI / 2 });
      this.part(foot, yel, ft);
      this.legs.push(ft); this.legRest.push(ft.rotation.clone());
    }
    this.tail = this.pivot(this.torso, 0, 0.12, -0.235); this.tailRest = new THREE.Euler();
    this.part(blob({ a: 0.052, b: 0.046, c: 0.05 }, 20, 14), this.mat('base', {}), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.83, 0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.03], rot: [0.5, 0, -0.4] }, paper: { pos: [0.02, 0.02, 0.08], rot: [0.2, 0, -0.2] },
      lens: { pos: [0, 0, 0.04], rot: [0, 0, 0.1] }, book: { pos: [0.02, 0, 0.08], rot: [0.2, 0, -0.2] },
      keyboard: { pos: [0, 0.378, 0.38], rot: [0.1, 0, 0], scale: 0.9 }, crown: { scale: 0.86 },
    };
    this.buildFace({
      host: this.bodyMesh,
      eyes: { x: 0.112, y: 0.605, w: 0.052, shape: 'oval', fx: 'g,b' },
      mouth: { w: 0 },
      statics: [{ key: 'blush', x: -0.188, y: 0.535, w: 0.068, h: 0.05 }, { key: 'blush', x: 0.188, y: 0.535, w: 0.068, h: 0.05 }],
      blushColor: '#F2A9B0',
    });
    const th = hitFrom(body, [1.0, 0.18, -0.5], [0, 0.18, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.owl);
  }
  recolor() { super.recolor(); for (const m of this.feltMats || []) { m.color.set(this.offK > 0 ? mixS('#E9A23B', GRAY, this.offK * 0.8) : '#E9A23B'); } for (const [m, c0] of this.feltFixed || []) m.color.set(this.offK > 0 ? mixS(c0, GRAY, this.offK * 0.8) : c0); }
  idleMove(P, name, k, t) {
    if (name === 'swivel') { const s = Math.sin(k * TAU); P.hy += s * 0.7 * bump(k) * 1.3; P.look.x = s * 0.4; return; }
    if (name === 'flap') { const b = bump(k); P.aL.z += (0.8 + Math.sin(t * 22) * 0.4) * b; P.aR.z += (0.8 + Math.sin(t * 22) * 0.4) * b; P.y += b * 0.04; P.face = 'happy'; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 3)) * (1 - k * 0.5); P.y += j * 0.15; P.aL.z += 1.3 + Math.sin(t * 24) * 0.6; P.aR.z += 1.3 + Math.sin(t * 24) * 0.6; P.hy += Math.sin(k * TAU * 2) * 0.3; P.face = k < 0.55 ? 'laugh' : 'star'; }
  pose_run(P, t, age) { super.pose_run(P, t, age); P.aL.z -= 0.3; P.aR.z -= 0.3; }
  applySpecies(P, t, dt) {
    const air = P.x.air || 0;
    this.legs.forEach((l, i) => { const r = this.legRest[i]; l.rotation.set(r.x + air * 0.5, r.y, r.z); });
    beakUpdate(this, dt);
  }
}

/* ───────── ⑦ 小狐狸（Grok 预设）：赭黄圆球身子、大尖耳（奶油内耳）、横过脸颊的奶油色面罩、小口鼻、奶油色胸口、大蓬尾巴（奶油尾尖） ───────── */
class Fox extends Headed {
  constructor(o) {
    super('fox', o);
    const T = this.T;
    this.gaitKind = 'walk'; this.speed = 1.2; this.stride = 0.28;
    this.dims = { radius: 0.49, height: 1.12, top: 1.12 };
    this.shadowSize = [1.0, 0.95];
    this.idleActs = ['look', 'swish', 'ear', 'happy', 'tilt', 'wave', 'swish'];
    this.actDur = { swish: 1.8, ear: 0.8, wave: 1.6 };
    this.buildLegs({ x: 0.115, a: 0.07, b: 0.085, c: 0.075, y: 0, z: 0.03 });
    this.head = this.pivot(this.torso, 0, 0, 0); this.headless = false;
    const body = blob({ a: 0.4, b: 0.41, bBot: 0.4, c: 0.285, cBack: 0.27, p: 2.15, center: [0, 0.535, 0] }, 80, 58);
    // 奶油色：两团圆鼓的腮帮在眼睛下方、口鼻上方连起来（中间额头的赭黄往下收成一个尖），眼睛在奶油色的上边缘；
    // 胸口的奶油色上沿是三连扇贝
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [
      panel([-0.168, 0.505, 0.24], [0.168, 0.124, 0.2], 'cream', { seam: 0.0045 }), panel([0.168, 0.505, 0.24], [0.168, 0.124, 0.2], 'cream', { seam: 0.0045 }), panel([0, 0.498, 0.28], [0.1, 0.056, 0.12], 'cream', { seam: 0.0045 }),
      panel([0, 0.238, 0.25], [0.15, 0.15, 0.13], 'cream', { seam: 0.0045 }), panel([-0.108, 0.215, 0.24], [0.1, 0.13, 0.13], 'cream', { seam: 0.0045 }), panel([0.108, 0.215, 0.24], [0.1, 0.13, 0.13], 'cream', { seam: 0.0045 }),
      seamV({ side: 1, y0: 0.66 }), seamV({ side: -1 }),
    ]) }), this.head);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    // 口鼻：奶油色小鼓包 + 深棕色毡布鼻头（口鼻的中心直接放进几何里，嘴的贴花和头用同一套坐标）
    const mp = surfacePoint(body, 0, 0.5);
    this.muzzle = this.part(blob({ a: 0.085, b: 0.058, c: 0.052, p: 2.1, center: [0, mp.p.y, mp.p.z - 0.012] }, 32, 22), this.mat('cream', { fur: 0.8 }), this.head);
    this.nose = this.part(blob({ a: 0.03, b: 0.022, c: 0.022 }, 22, 14), felt('#4E3326'), this.head, 0, mp.p.y + 0.028, mp.p.z + 0.03);
    // 耳朵：大三角充棉片（圆圆的尖），奶油色内耳
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.215, 0.84, -0.03); pv.rotation.set(-0.08, sx * 0.12, -sx * 0.3);
      const geo = pillow([[-0.12, -0.03], [-0.07, 0.1], [-0.018, 0.24], [0.018, 0.24], [0.07, 0.1], [0.12, -0.03], [0, -0.05]], { t: 0.034, full: 0.65, center: [0, 0.06] }, 56, 20);
      this.part(geo, this.mat('base', { panels: resolvePanels(T, [panel([0, 0.07, 0.035], [0.07, 0.11, 0.05], 'cream', { seam: 0.0035 })]) }), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.5;
    // 小短手：肩膀埋进身子里（转起来根部不会露出来、爪子不会悬空）
    this.buildArms({ x: 0.3, y: 0.34, z: 0.05, len: 0.15, w: 0.09, t: 0.08, spread: 0.3 });
    // 大蓬尾巴：从屁股后面往身侧甩出去再往上翘，又粗又蓬；尾尖一块奶油色，分界是火苗一样的几个尖
    this.tail = this.pivot(this.torso, -0.14, 0.2, -0.18); this.tailRest = new THREE.Euler();
    const tailC = (k, out) => out.set(-0.06 - k * 0.32 - Math.sin(k * Math.PI) * 0.06, 0.02 + k * k * 0.42 + Math.sin(k * Math.PI) * 0.04, -0.05 - Math.sin(k * Math.PI) * 0.1 + k * 0.14);
    const tailW = (k) => 0.15 + 0.15 * Math.sin(Math.min(1, k * 1.25) * Math.PI * 0.62);
    const tailGeo = sweep(tailC, { w: tailW, t: (k) => 0.92 * tailW(k), capTip: 1.4, rootCap: false }, 26, 40);
    // 尾尖：一个大圆罩住尾巴尖，再在分界上撒三个小圆往下伸，像火苗
    const c1 = tailC(1, new THREE.Vector3()), c0 = tailC(0.97, new THREE.Vector3()), Tt = c1.clone().sub(c0).normalize();
    const tipC = c1.clone().addScaledVector(Tt, 0.04), Nn = new THREE.Vector3(0, 0, 1).cross(Tt).normalize(), Bb = Tt.clone().cross(Nn);
    const flames = [0, 1, 2].map((i) => { const a = i / 3 * TAU + 0.4, cK = tailC(0.85, new THREE.Vector3()), r = tailW(0.85) * 0.5; return panel(cK.addScaledVector(Nn, Math.cos(a) * r).addScaledVector(Bb, Math.sin(a) * r).toArray(), [0.075, 0.075, 0.075], 'cream', { seam: 0.004 }); });
    this.part(tailGeo, this.mat('base', { panels: resolvePanels(T, [panel(tipC.toArray(), [0.185, 0.185, 0.185], 'cream', { seam: 0.0045 }), ...flames]), fur: 1.2 }), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.93, 0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.227, 0.29], rot: [0.1, 0, 0], scale: 0.85 }, crown: { scale: 0.86 },
    };
    this.buildFace({
      host: this.bodyMesh, mouthHost: this.muzzle,
      eyes: { x: 0.13, y: 0.605, w: 0.056, shape: 'oval', ink: 'brown', fx: 'g,b' },
      mouth: { x: 0, y: mp.p.y - 0.024, w: 0.058, fx: 'g', map: { smile: 'w' } },
      statics: [{ key: 'blush', x: -0.215, y: 0.52, w: 0.07 }, { key: 'blush', x: 0.215, y: 0.52, w: 0.07 }],
      blushColor: '#F39A82',
    });
    const th = hitFrom(body, [1.0, 0.45, -0.5], [0, 0.45, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.fox);
  }
  idleMove(P, name, k, t) {
    if (name === 'swish') { P.tail.y += Math.sin(k * TAU * 2) * 0.5 * bump(k); P.tailAmp = 1; P.face = 'happy'; return; }
    if (name === 'ear') { P.eL.x -= bump(k) * 0.6; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { P.ry += smooth(k / 0.75) * TAU * 2; P.y += Math.abs(Math.sin(k * Math.PI * 2)) * 0.12; P.tail.y += Math.sin(t * 14) * 0.4; P.aL.z += 1.6; P.aR.z += 1.6; P.face = k < 0.5 ? 'laugh' : 'star'; }
}

/* ───────── ⑧ 企鹅（Mistral 预设）：玫瑰色保龄球身子、白色心形脸和大白肚皮、黄色毡布喙和脚丫、带睫毛的眼睛 ───────── */
class Penguin extends Critter {
  constructor(o) {
    super('penguin', o);
    const T = this.T;
    this.gaitKind = 'waddle'; this.speed = 0.85; this.stride = 0.2;
    this.dims = { radius: 0.4, height: 0.86, top: 0.86 };
    this.shadowSize = [0.85, 0.8];
    this.idleActs = ['look', 'flap', 'happy', 'tilt', 'wave', 'flap', 'stretch'];
    this.actDur = { flap: 1.2, wave: 1.6, stretch: 1.6 };
    this.head = this.pivot(this.torso, 0, 0, 0); this.headless = false;
    // 身子：保龄球形，头顶是圆的（不是平顶方肩）
    const body = loft([[0.025, 0, 0, 0], [0.032, 0.18, 0.135, 0.13], [0.1, 0.272, 0.2, 0.192], [0.22, 0.29, 0.212, 0.203], [0.36, 0.272, 0.198, 0.19], [0.48, 0.236, 0.172, 0.166], [0.57, 0.207, 0.155, 0.15], [0.64, 0.198, 0.151, 0.147], [0.71, 0.19, 0.147, 0.143], [0.77, 0.168, 0.132, 0.128], [0.818, 0.128, 0.102, 0.098], [0.847, 0.07, 0.056, 0.054], [0.862, 0, 0, 0]], { p: 2.0 }, 76, 54);
    // 白色心形脸（顶上一个 V 口）直接连到大白肚皮，中间只有一道横缝（不是隔着一圈粉色的连帽衫）
    const W = '#FAF7F1';
    this.bodyMesh = this.part(body, this.mat('base', { panels: [
      { c: [0, 0.33, 0.15], r: [0.21, 0.3, 0.125], type: 1, seam: 0.0045, color: W, fixed: true },
      { c: [-0.058, 0.698, 0.13], r: [0.112, 0.106, 0.1], type: 1, seam: 0.004, color: W, fixed: true },
      { c: [0.058, 0.698, 0.13], r: [0.112, 0.106, 0.1], type: 1, seam: 0.004, color: W, fixed: true },
      { c: [0, 0.632, 0.14], r: [0.152, 0.09, 0.1], type: 1, seam: 0.004, color: W, fixed: true },
      { type: 4, c: [0, 0.612, 0.09], n: [0, 1, 0], y0: 0.4, y1: 0.8, fade: 0.03, side: 1, seam: 0.0042 },
      seamV({ side: -1 }), seamV({ side: 1, y0: 0.79 }),
    ] }), this.head);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    const yel = felt('#F2B544', { sheenColor: '#FFE2A6' }); this.feltMats = [yel];
    // 喙：圆鼓鼓的黄色三角楔（两片，能张嘴）
    const bp = surfacePoint(body, 0, 0.655);
    this.beak = feltBeak(this, this.head, new THREE.Vector3(0, bp.p.y, bp.p.z - 0.012), 'fwd', yel, 1.0);
    // 鳍：根部埋进身子里，平时自然往下垂约 25°（抬起来也不会和身子之间露缝）
    const finMat = this.mat('base', {});
    for (const sx of [-1, 1]) {
      const sh = paddleShoulder(this, sx, { y: 0.565, z: 0, out: 0.004, mat: finMat, ball: [0.04, 0.06, 0.06, -0.03] }); sh.rotation.set(0, 0, sx * 0.5);
      const fl = pillow(polar((th) => { const a = 0.068, b = 0.15; return 1 / Math.sqrt((Math.cos(th * DEG) / a) ** 2 + (Math.sin(th * DEG) / b) ** 2) * (1 + 0.15 * gA(th, 270, 40)); }, 44, 0, -0.125), { t: 0.027, full: 0.6, center: [0, -0.125] }, 48, 16);
      place(fl, { ry: sx * 1.0 });
      this.part(fl, finMat, sh);
      const hand = this.pivot(sh, 0, -0.25, 0.03);
      this.arms.push(sh); this.armRest.push(sh.rotation.clone());
      if (sx > 0) this.anchors.handR = hand; else this.anchors.handL = hand;
    }
    // 脚：大一号的黄色毡布脚丫，三个圆趾朝前
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.torso, sx * 0.1, 0.013, 0.14); pv.rotation.y = sx * 0.2;
      const ft = pillow(polar((th) => 0.064 * (0.8 + 0.32 * Math.max(gA(th, 245, 17), gA(th, 270, 17), gA(th, 295, 17)) + 0.08 * gA(th, 90, 60)), 64, 0, 0), { t: 0.019, full: 0.5, center: [0, 0] }, 64, 14);
      place(ft, { rx: -Math.PI / 2 });
      this.part(ft, yel, pv); this.legs.push(pv); this.legRest.push(pv.rotation.clone());
    }
    this.tail = this.pivot(this.torso, 0, 0.09, -0.17); this.tailRest = new THREE.Euler();
    this.part(blob({ a: 0.052, b: 0.045, c: 0.055 }, 20, 14), this.mat('base', {}), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.84, 0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.03], rot: [0.5, 0, -0.4] }, paper: { pos: [0.02, 0.02, 0.08], rot: [0.2, 0, -0.2] },
      lens: { pos: [0, 0, 0.04], rot: [0, 0, 0.1] }, book: { pos: [0.02, 0, 0.08], rot: [0.2, 0, -0.2] },
      keyboard: { pos: [0, 0.387, 0.31], rot: [0.1, 0, 0], scale: 0.85 }, crown: { scale: 0.7 },
    };
    this.buildFace({
      host: this.bodyMesh,
      eyes: { x: 0.074, y: 0.722, w: 0.042, shape: 'lash', lr: ['lashL', 'lashR'], fx: 'g,b' },
      mouth: { w: 0 },
      statics: [{ key: 'blush', x: -0.118, y: 0.685, w: 0.052, h: 0.04 }, { key: 'blush', x: 0.118, y: 0.685, w: 0.052, h: 0.04 }],
      blushColor: '#F5B4C2',
    });
    const th = hitFrom(body, [1.0, 0.18, -0.4], [0, 0.18, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.penguin);
  }
  recolor() { super.recolor(); for (const m of this.feltMats || []) { m.color.set(this.offK > 0 ? mixS('#F2B544', GRAY, this.offK * 0.8) : '#F2B544'); } for (const [m, c0] of this.feltFixed || []) m.color.set(this.offK > 0 ? mixS(c0, GRAY, this.offK * 0.8) : c0); }
  idleMove(P, name, k, t) {
    if (name === 'flap') { const b = bump(k); P.aL.z += (0.7 + Math.sin(t * 20) * 0.35) * b; P.aR.z += (0.7 + Math.sin(t * 20) * 0.35) * b; P.y += b * 0.03; P.face = 'happy'; P.mouth = 'laugh'; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 3)) * (1 - k * 0.5); P.y += j * 0.13; P.lz += Math.sin(t * 12) * 0.1; P.aL.z += 1.2 + Math.sin(t * 22) * 0.5; P.aR.z += 1.2 + Math.sin(t * 22) * 0.5; P.face = k < 0.55 ? 'laugh' : 'star'; }
  pose_run(P, t, age) { super.pose_run(P, t, age); P.aL.z -= 0.3; P.aR.z -= 0.3; }
  applySpecies(P, t, dt) {
    const ph = this.walkPhase, k = this.walkK;
    this.legs.forEach((l, i) => { const r = this.legRest[i], s = Math.sin(ph + i * Math.PI); l.rotation.set(r.x - Math.max(0, s) * 0.3 * k, r.y, r.z); l.position.y = 0.013 + Math.max(0, s) * 0.03 * k; });
    beakUpdate(this, dt);
  }
}

/* ───────── ⑨ 小猫：蓝灰色、三角耳、额头三道深色虎斑绣线、脸颊两道条纹、奶油色口鼻、粉鼻子、ω 嘴、长长的卷尾巴 ───────── */
class Cat extends Headed {
  constructor(o) {
    super('cat', o);
    const T = this.T;
    this.gaitKind = 'walk'; this.speed = 1.12; this.stride = 0.27;
    this.dims = { radius: 0.45, height: 1.1, top: 1.1 };
    this.shadowSize = [0.9, 0.85];
    this.idleActs = ['look', 'lick', 'ear', 'happy', 'stretch', 'tilt', 'wave'];
    this.actDur = { lick: 2.2, ear: 0.8, wave: 1.6, stretch: 1.8 };
    this.buildLegs({ x: 0.1, a: 0.072, b: 0.08, c: 0.075, y: 0, z: 0.01 });
    const body = blob({ a: 0.21, b: 0.225, bBot: 0.175, c: 0.158, cBack: 0.152, p: 2.55, center: [0, 0.29, 0] }, 60, 44);
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [panel([0, 0.28, 0.15], [0.122, 0.12, 0.09], 'cream', { seam: 0.0045 }), seamV({ side: 1, y0: 0.4 }), seamV({ side: -1 })]) }), this.torso);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    // 头：头顶圆、下巴收进身子里一点
    const head = this.buildHead(0.47, 0.0, blob({ a: 0.31, b: 0.255, bBot: 0.22, c: 0.22, cBack: 0.215, p: 2.1, center: [0, 0.245, 0] }, 72, 52),
      'base', [seamV({ side: 1, y0: 0.4 }), seamV({ side: -1 })]);
    this.muzzle = this.part(blob({ a: 0.085, b: 0.064, c: 0.05, p: 2.2, center: [0, 0.165, 0.185] }, 36, 24), this.mat('cream', { fur: 0.8 }), this.head);
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.2, 0.43, -0.02); pv.rotation.set(-0.06, sx * 0.12, -sx * 0.3);
      const geo = pillow([[-0.085, -0.02], [-0.04, 0.07], [-0.01, 0.15], [0.01, 0.15], [0.04, 0.07], [0.085, -0.02], [0, -0.035]], { t: 0.028, full: 0.65, center: [0, 0.04] }, 52, 18);
      this.part(geo, this.mat('base', {}), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.6;
    // 胖短手：往下垂（不是往外平伸的把手）
    this.buildArms({ x: 0.18, y: 0.44, z: 0.01, len: 0.15, w: 0.096, t: 0.086, spread: 0.24 });
    // 长尾巴：和手臂差不多粗，从屁股后面往后伸、在身后呈 S 形往上翘，尾尖卷起来
    this.tail = this.pivot(this.torso, -0.05, 0.13, -0.14); this.tailRest = new THREE.Euler();
    const tailCurve = new THREE.CatmullRomCurve3([[0, 0, 0], [-0.04, -0.04, -0.06], [-0.1, -0.04, -0.12], [-0.15, 0.02, -0.165], [-0.17, 0.12, -0.18], [-0.15, 0.22, -0.16], [-0.1, 0.285, -0.13], [-0.045, 0.3, -0.105], [-0.02, 0.26, -0.1]].map((p) => new THREE.Vector3(...p)));
    const tg = sweep((k, out) => out.copy(tailCurve.getPoint(k)), { w: (k) => 0.088 * (1 - 0.18 * k), rootCap: false }, 18, 56);
    this.part(tg, this.mat('base', {}), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.5, 0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.328, 0.27], rot: [0.1, 0, 0], scale: 0.85 }, crown: { scale: 0.82 },
    };
    this.buildFace({
      host: head, mouthHost: this.muzzle,
      eyes: { x: 0.122, y: 0.27, w: 0.05, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.15, w: 0.056, fx: 'g', map: { smile: 'cat' } },
      statics: [{ key: 'noseCat', host: this.muzzle, x: 0, y: 0.193, w: 0.042 }, { key: 'stripes', x: 0, y: 0.425, w: 0.27, tint: 'stripe' },
        { key: 'cheekL', x: -0.255, y: 0.255, w: 0.11, tint: 'stripe' }, { key: 'cheekR', x: 0.255, y: 0.255, w: 0.11, tint: 'stripe' },
        { key: 'blush', x: -0.19, y: 0.2, w: 0.064, h: 0.05 }, { key: 'blush', x: 0.19, y: 0.2, w: 0.064, h: 0.05 }],
      blushColor: '#F1A9AE',
    });
    const th = hitFrom(body, [1.0, 0.18, -0.5], [0, 0.18, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.cat);
  }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'lick') { P.aR.x += 1.9 * b; P.aR.z -= 0.45 * b; P.aRf.x += Math.sin(t * 10) * 0.08 * b; P.hx += 0.12 * b; P.hz -= 0.1 * b; P.face = 'happy'; P.mouth = 'tongue'; return; }
    if (name === 'ear') { P.eR.x -= bump(k) * 0.6; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 2)) * (1 - k * 0.4); P.y += j * 0.15; P.ry += smooth(k / 0.6) * TAU; P.aR.z += 2.2; P.aRf.z += Math.sin(t * 16) * 0.3; P.face = k < 0.5 ? 'laugh' : 'star'; P.tailAmp = 1; }
}


/* ───────── 六位新成员四个动作的手臂参数（角度单位：弧度；aL / aR 是 [往前抬, 绕竖轴, 往外抬]） ───────── */
const RIGS = {
  // 螃蟹：身子宽而扁，侧过来时壳顶（脸那头）枕着枕头；腿收拢，大钳子垂下，两只小钳子往枕头那边抱
  crab: { lie: { th: 1.5, tsc: [0.62, 1.12, 1], headY: -0.1, pw: 0.9, pd: 0.55, px: -0.15, ptilt: 0.15, pz: 0.28, shw: 0.1, droop: 0, armL: [0, 0, 0], armR: [0, 0, 0],
    claw: [0.4, 1.0, 0], tuck: [0.3, 0.9], miniL: -0.35, miniY: 0.5, miniO: 0.1 } },
  // 水母：伞盖斜靠在枕头上，触须顺着一边铺开
  jellyfish: { lie: { th: 1.5, headY: -9, pw: 0.8, pd: 0.55, ptilt: 0.15, pz: 0.2, shw: 0.1, droop: 0, armL: [0, 0, 0], armR: [0, 0, 0], tent: [-0.1, 0, 0, 0] } },
  // 兔子：耳朵顺着枕头往后贴
  rabbit: { lie: { th: 1.4, pw: 0.46, pd: 0.34, ptilt: 0.35, hz: -0.25, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 1.6 } },
  bear: { lie: { th: 1.4, pw: 0.46, pd: 0.34, ptilt: 0.35, hz: -0.25, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.5 },
    panic: { L: [1.9, 0, -0.35], R: [1.9, 0, -0.35], shL: [0, 0.08, 0.08], shR: [0, 0.08, 0.08] }, think: { L: [0.25, 0, 0], R: [1.9, 0, -0.5], shR: [0, 0.08, 0.08] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.45], shR: [0.06, 0.12, 0.08] } },
  cat: { lie: { th: 1.4, pw: 0.46, pd: 0.34, ptilt: 0.35, hz: -0.25, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.5 },
    panic: { L: [1.9, 0, -0.35], R: [1.9, 0, -0.35], shL: [0, 0.1, 0.1], shR: [0, 0.1, 0.1] }, think: { L: [0.25, 0, 0], R: [1.9, 0, -0.5], shR: [0, 0.1, 0.1] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.45], shR: [0.06, 0.12, 0.08] } },
  fox: { lie: { th: 1.1, pw: 0.46, pd: 0.34, ptilt: 0.35, pz: 0.2, headY: 0.4, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.5 },
    panic: { L: [2.1, 0, -0.3], R: [2.1, 0, -0.3], shL: [0, 0.1, 0.14], shR: [0, 0.1, 0.14] }, think: { L: [0.25, 0, 0], R: [1.9, 0, -0.45], shR: [0, 0.1, 0.14] }, talk: { L: [0.2, 0, 0], R: [0.5, 0, 1.5], shR: [0.06, 0.1, 0.05] } },
  owl: { lie: { th: 1.1, pw: 0.46, pd: 0.34, ptilt: 0.35, pz: 0.2, headY: 0.5, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.5 },
    panic: { L: [1.45, 0, -0.5], R: [1.45, 0, -0.5] }, think: { L: [0.25, 0, 0], R: [1.45, 0, -0.5] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.4] } },
  penguin: { lie: { th: 1.1, pw: 0.46, pd: 0.34, ptilt: 0.35, pz: 0.2, headY: 0.55, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.5 },
    panic: { L: [1.8, 0, -0.4], R: [1.8, 0, -0.4] }, think: { L: [0.25, 0, 0], R: [1.5, 0, -0.75] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.4] } },
  whale: { lie: { th: 1.1, headY: 0.35, pw: 0.5, pd: 0.36, ptilt: 0.35, pz: 0.25, armL: [0, 0, 1.4], armR: [0.3, 0, 0.2], droop: 0.3 },
    panic: { L: [-0.2, 0, 1.3], R: [-0.2, 0, 1.3], shL: [-0.03, 0.12, 0.12], shR: [-0.03, 0.12, 0.12] }, think: { L: [0, 0, 0], R: [0.2, 0, 1.0], shR: [-0.08, 0.12, 0.2] }, talk: { L: [0, 0, 0], R: [0, 0, 1.5] } },
};

const CLASSES = { crab: Crab, jellyfish: Jelly, rabbit: Rabbit, whale: Whale, bear: Bear, owl: Owl, fox: Fox, penguin: Penguin, cat: Cat };

/** 造一只小家伙：idOrSpecies 可以是成员编号（claude / codex / antigravity / 以后接入的）或物种名；opts: {color, scale, species} */
export function createCritter(idOrSpecies = 'claude', opts = {}) {
  const species = SPECIES.includes(opts.species) ? opts.species : speciesOf(idOrSpecies);
  const m = memberOf(idOrSpecies);
  const C = CLASSES[species] || Cat;
  const c = new C({ kind: idOrSpecies, id: m ? m.id : (SPECIES.includes(idOrSpecies) ? null : idOrSpecies), color: opts.color, scale: opts.scale });
  // 按手长换算击键角度，让短手和长触手在全景里都有约 5–6px 的行程。
  c.typingAngle = 0.09 / c.anchors.handR.position.length();
  c.recolor();
  return c;
}

/* ───────── 渲染器与灯光（概念稿、头像用；工作室有自己的灯） ───────── */
export function setupRenderer(canvas, { alpha = true, antialias = true } = {}) {
  const r = new THREE.WebGLRenderer({ canvas, alpha, antialias, powerPreference: 'high-performance', preserveDrawingBuffer: true });
  r.outputColorSpace = THREE.SRGBColorSpace;
  // 线性映射：颜色和身份色一致（中性映射会把最暗的通道再压一截，毛绒显得又艳又亮）；灯光本身控制在不过曝的范围
  r.toneMapping = THREE.LinearToneMapping;
  r.toneMappingExposure = 0.84;
  r.shadowMap.enabled = true;
  r.shadowMap.type = THREE.PCFShadowMap;
  r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  return r;
}
let ENV_CACHE = new WeakMap();
// 摄影棚一样的柔光：大面积的天光 + 前上方一盏柔和的主光 + 后上方轮廓光（毛绒边缘亮一圈），影子很软
export async function setupLights(scene, renderer, { env = 0.42, key = 1.2, warm = '#FFFAF4', rim = 0.85, shadowBox = 3, shadows = true } = {}) {
  const { RoomEnvironment } = await import('three/addons/environments/RoomEnvironment.js');
  let tex = ENV_CACHE.get(renderer);
  if (!tex) { const pm = new THREE.PMREMGenerator(renderer); tex = pm.fromScene(new RoomEnvironment(), 0.04).texture; ENV_CACHE.set(renderer, tex); }
  scene.environment = tex;
  scene.environmentIntensity = env;
  const hemi = new THREE.HemisphereLight('#FBFCFF', '#EEE8E0', 0.5); scene.add(hemi);
  const sun = new THREE.DirectionalLight(warm, key);
  sun.position.set(-2.4, 4.6, 6.0);
  sun.castShadow = shadows;
  sun.shadow.mapSize.set(2048, 2048);
  const b = shadowBox; Object.assign(sun.shadow.camera, { left: -b, right: b, top: b, bottom: -b, near: 0.5, far: 24 });
  sun.shadow.radius = 9; sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.02;
  scene.add(sun, sun.target);
  const back = new THREE.DirectionalLight('#EEF2FF', rim); back.position.set(2.6, 3.8, -5.2); scene.add(back);
  const fill = new THREE.DirectionalLight('#FFF8F0', 0.45); fill.position.set(3.5, 1.6, 6.0); scene.add(fill);
  // 地面反光：浅色桌面把光从下往上反一点，肚皮、下巴不会发灰
  const bounce = new THREE.DirectionalLight('#FFF6EC', 0.45); bounce.position.set(0.6, -2.2, 4.0); scene.add(bounce);
  return { hemi, sun, rim: back, fill, bounce };
}

/* ═════════ v4.5 · 新物种 A 组：小老鼠（Cursor）、仓鼠（豆包）、河狸（OpenCode）、狐獴（千问） ═════════
   接在 p4 后面，共用 p1–p4 的全部函数；做法和现有九种一样：两片布缝起来塞棉花、短绒布、刺绣脸、毡布腮红。 */

// 布料色校准（身份色 → 绒布色，比界面色更灰更沉）
Object.assign(FABRIC_GRADE, {
  mouse: { s: 0.5, l: -0.05 }, hamster: { s: 0.7, l: 0.0 }, beaver: { s: 0.72, l: -0.04 }, meerkat: { s: 0.74, l: -0.02 },
});
// 河狸尾巴的交叉鳞纹：斜向两组细线（白色，贴花时由材质染成深色）
STATIC_DRAW.hatch = { w: 128, h: 256, draw(g) {
  g.save(); g.strokeStyle = '#ffffff'; g.lineWidth = 5; g.lineCap = 'round';
  for (let i = -16; i <= 16; i++) { g.beginPath(); g.moveTo(64 + i * 22 - 200, 128 - 200 * 1.0 * 1); g.lineTo(64 + i * 22 + 200, 128 + 200); g.stroke(); g.beginPath(); g.moveTo(64 + i * 22 + 200, 128 - 200); g.lineTo(64 + i * 22 - 200, 128 + 200); g.stroke(); }
  g.restore();
} };
// 固定色的毡布件（鼻头、牙齿、粉耳朵……）：不跟主色走，但离线时跟着变灰
function p5aFelt(c, col, o = {}) { const m = felt(col, o); m.userData.fixed = col; c.plushMats.push(m); return m; }
// 一块"固定色"的拼布（不跟主色换色）
const p5aPatch = (c, r, color, o = {}) => panel(c, r, null, Object.assign({ color, seam: 0.004 }, o));

// 圆角小方片（门牙）：w × h，中心在原点，朝 +z 鼓起
function p5aTooth(w, h, t, r = 0.35) {
  const R = Math.min(w, h) * r, pts = [];
  for (const [cx, cy, a0] of [[w / 2 - R, h / 2 - R, 0], [-w / 2 + R, h / 2 - R, 90], [-w / 2 + R, -h / 2 + R, 180], [w / 2 - R, -h / 2 + R, 270]]) for (let i = 0; i <= 3; i++) { const a = (a0 + i * 30) * DEG; pts.push([cx + Math.cos(a) * R, cy + Math.sin(a) * R]); }
  return pillow(pts, { t, full: 0.4, center: [0, 0] }, 32, 12);
}

/* ───────── ⑩ 小老鼠（Cursor）：大圆耳朵（里面浅粉）、尖尖的小鼻子、胡须、细长的粉色尾巴、梨形小身子 ───────── */
class Mouse extends Headed {
  constructor(o) {
    super('mouse', o);
    const T = this.T;
    this.gaitKind = 'walk'; this.speed = 1.15; this.stride = 0.25;
    this.dims = { radius: 0.4, height: 0.99, top: 0.99 };
    this.shadowSize = [0.85, 0.8];
    this.idleActs = ['look', 'sniff', 'ear', 'happy', 'tilt', 'wave', 'wash'];
    this.actDur = { sniff: 1.5, ear: 0.8, wave: 1.6, wash: 2.2 };
    this.buildLegs({ x: 0.09, a: 0.068, b: 0.07, c: 0.095, y: 0, z: 0.03 });
    // 梨形身子：下面宽、上面窄
    const body = blob({ a: 0.205, b: 0.215, bBot: 0.17, c: 0.16, cBack: 0.155, p: 2.2, center: [0, 0.285, 0],
      deform: (P, d) => { const k = Math.max(0, d.y); P.x *= 1 - 0.1 * k; } }, 60, 44);
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [panel([0, 0.27, 0.15], [0.118, 0.13, 0.09], 'cream', { seam: 0.0045 }), seamV({ side: 1, y0: 0.4 }), seamV({ side: -1 })]) }), this.torso);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    // 头：圆圆的，前面收成一个尖小的口鼻
    const head = this.buildHead(0.45, 0.0, blob({ a: 0.265, b: 0.225, bBot: 0.2, c: 0.235, cBack: 0.23, p: 2.05, center: [0, 0.22, 0] }, 72, 52),
      'base', [seamV({ side: 1, y0: 0.32 }), seamV({ side: -1 }), seamV({ n: [0, 0, 1], y0: 0.3 })]);
    this.muzzle = this.part(blob({ a: 0.085, b: 0.07, c: 0.1, p: 2.1, center: [0, 0.155, 0.2],
      deform: (P, d) => { const f = Math.max(0, d.z); P.x *= 1 - 0.38 * f; P.y *= 1 - 0.22 * f; } }, 40, 28), this.mat('cream', { fur: 0.8 }), this.head);
    // 鼻头：粉色毡布小圆球（会一抽一抽）
    this.nose = this.part(blob({ a: 0.03, b: 0.027, c: 0.027 }, 22, 14), p5aFelt(this, '#E98FA0'), this.head, 0, 0.165, 0.303);
    // 大圆耳朵：薄薄的圆充棉片，里面一块浅粉
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.205, 0.35, -0.03); pv.rotation.set(-0.12, sx * 0.4, -sx * 0.5);
      const geo = pillow(polar(() => 0.13, 56, 0, 0.06), { t: 0.027, full: 0.6, center: [0, 0.06] }, 56, 20);
      this.part(geo, this.mat('base', { panels: resolvePanels(T, [p5aPatch([0, 0.06, 0.03], [0.088, 0.088, 0.05], '#F2B6BF', { seam: 0.0035 })]) }), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.45;
    this.buildArms({ x: 0.18, y: 0.37, z: 0.03, len: 0.15, w: 0.088, t: 0.08, spread: 0.3 });
    // 细长的粉色尾巴：从屁股后面往外拐一个小 S，尾尖往上翘
    this.tail = this.pivot(this.torso, 0, 0.15, -0.1); this.tailRest = new THREE.Euler();
    const tc = new THREE.CatmullRomCurve3([[0, 0, 0], [0, -0.02, -0.1], [0.03, -0.045, -0.22], [0.12, -0.05, -0.32], [0.22, -0.02, -0.38], [0.29, 0.06, -0.37], [0.31, 0.14, -0.33]].map((p) => new THREE.Vector3(...p)));
    this.part(sweep((k, out) => out.copy(tc.getPoint(k)), { w: (k) => 0.05 * (1 - 0.58 * k), rootCap: false }, 14, 52), p5aFelt(this, '#E9AEA9', { fur: 0.5 }), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.45, 0.0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.3, 0.27], rot: [0.1, 0, 0], scale: 0.85 }, crown: { scale: 0.78 },
    };
    this.buildFace({
      host: head, mouthHost: this.muzzle,
      eyes: { x: 0.118, y: 0.255, w: 0.047, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.125, w: 0.046, fx: 'g', map: { smile: 'w' } },
      statics: [{ key: 'whiskL', x: -0.2, y: 0.17, w: 0.13, tint: '#6A5560' }, { key: 'whiskR', x: 0.2, y: 0.17, w: 0.13, tint: '#6A5560' },
        { key: 'blush', x: -0.185, y: 0.185, w: 0.066, h: 0.052 }, { key: 'blush', x: 0.185, y: 0.185, w: 0.066, h: 0.052 }],
      blushColor: '#F29AA8',
    });
    const th = hitFrom(body, [1.0, 0.18, -0.5], [0, 0.18, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.mouse);
  }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'sniff') { P.hx += 0.1 * b + Math.sin(t * 24) * 0.025 * b; P.sq += Math.sin(t * 24) * 0.01 * b; P.look.set(0, 0.3 * b); P.face = 'happy'; this._sniff = b; return; }
    if (name === 'wash') { P.aL.x += 1.7 * b; P.aR.x += 1.7 * b; P.aL.z -= 0.4 * b; P.aR.z -= 0.4 * b; P.aLf.x += Math.sin(t * 10) * 0.13 * b; P.aRf.x += Math.sin(t * 10 + 1.4) * 0.13 * b; P.face = 'happy'; P.hx += 0.1 * b; return; }
    if (name === 'ear') { P.eR.x -= bump(k) * 0.5; P.eR.y += Math.sin(k * Math.PI * 4) * 0.2 * b; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 2.5)) * (1 - k * 0.5); P.y += j * 0.15; P.sq += j > 0.1 ? 0.06 : -0.08; P.ry += smooth(k / 0.6) * TAU; P.aL.z += 2.1; P.aR.z += 2.1; P.aLf.z += Math.sin(t * 16) * 0.2; P.aRf.z -= Math.sin(t * 16) * 0.2; P.tail.y += Math.sin(t * 14) * 0.3; P.face = k < 0.55 ? 'laugh' : 'star'; }
  applySpecies(P, t, dt) {
    super.applySpecies(P, t, dt);
    const tw = (((t + this.ph) % 2.4) < 0.6 ? Math.sin(t * 40) * 0.1 : 0) * P.x.motionScale + (this.idleAct && this.idleAct.name === 'sniff' ? Math.sin(t * 34) * 0.14 : 0);
    this.nose.scale.set(1 + tw * 0.5, 1 - tw * 0.7, 1 + tw * 0.4);
  }
}

/* ───────── ⑪ 仓鼠（豆包）：几乎是个球的包子身子、鼓鼓的奶油色腮帮、小圆耳朵、豆豆眼、看不见尾巴 ───────── */
class Hamster extends Headed {
  constructor(o) {
    super('hamster', o);
    const T = this.T;
    this.gaitKind = 'waddle'; this.speed = 0.95; this.stride = 0.22;
    this.dims = { radius: 0.42, height: 0.78, top: 0.78 };
    this.shadowSize = [1.0, 0.9];
    this.idleActs = ['look', 'munch', 'happy', 'wiggle', 'tilt', 'wave', 'stretch'];
    this.actDur = { munch: 2.4, wave: 1.6, stretch: 1.8 };
    this.buildLegs({ x: 0.115, a: 0.07, b: 0.055, c: 0.09, y: 0, z: 0.07 });
    this.head = this.pivot(this.torso, 0, 0, 0); this.headless = false;
    // 一个大球：头和身子是一体的，下面压平；下半部分（脸的下半截和肚皮）是奶油色，上半截是主色
    const body = blob({ a: 0.335, b: 0.31, bBot: 0.28, c: 0.3, cBack: 0.29, p: 2.08, center: [0, 0.33, 0], deform: (P) => { P.y = softFloor(P.y, -0.25, 0.02); } }, 80, 58);
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [
      panel([0, 0.0, 0.2], [0.3, 0.27, 0.25], 'cream', { seam: 0.0045 }),
      seamV({ side: 1, y0: 0.5 }), seamV({ side: -1 }),
    ]) }), this.head);
    this.fuzz(this.bodyMesh, 0.013, 0.75, 1);
    // 腮帮：两团圆鼓鼓的奶油色软包，在眼睛下面、鼻子两边
    const cheekGeo = blob({ a: 0.105, b: 0.09, c: 0.1, p: 2.1 }, 36, 26);
    this.cheeks = [-1, 1].map((sx) => this.part(cheekGeo, this.mat('cream', { fur: 0.9 }), this.head, sx * 0.145, 0.245, 0.225));
    const tp = surfacePoint(body, 0, 0.31), toothG = p5aTooth(0.021, 0.03, 0.007), toothM = p5aFelt(this, '#FFFBF2', { fur: 0.2 });
    for (const sx of [-1, 1]) { const m = this.part(toothG, toothM, this.head, sx * 0.0115, 0.307, (tp ? tp.p.z : 0.3) - 0.002); m.castShadow = false; }
    const np = surfacePoint(body, 0, 0.345);
    this.nose = this.part(blob({ a: 0.027, b: 0.022, c: 0.022 }, 22, 14), p5aFelt(this, '#EE9AA8'), this.head, 0, 0.343, (np ? np.p.z : 0.3) - 0.004);
    // 小圆耳朵：圆圆的充棉片，里面浅粉，缝在头顶两边
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.2, 0.545, -0.02); pv.rotation.set(-0.15, sx * 0.4, -sx * 0.45);
      const geo = pillow(polar(() => 0.085, 48, 0, 0.035), { t: 0.028, full: 0.6, center: [0, 0.035] }, 48, 18);
      this.part(geo, this.mat('base', { panels: resolvePanels(T, [p5aPatch([0, 0.035, 0.028], [0.054, 0.054, 0.04], '#F2B8BF', { seam: 0.003 })]) }), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.4;
    // 小短手：藏在肚皮两边的小圆爪子，抱在胸前
    this.buildArms({ x: 0.29, y: 0.37, z: 0.11, len: 0.16, w: 0.098, t: 0.092, spread: 0.4, rx: -0.3 });
    this.tail = null;
    this.anchors.hat = this.pivot(this.head, 0, 0.64, 0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.27, 0.34], rot: [0.1, 0, 0], scale: 0.85 }, crown: { scale: 0.74 },
    };
    this.buildFace({
      host: this.bodyMesh,
      eyes: { x: 0.112, y: 0.41, w: 0.056, shape: 'round', fx: 'g,b' },
      mouth: { x: 0, y: 0.285, w: 0.05, fx: 'g', map: { smile: 'w' } },
      statics: [{ key: 'blush', host: this.cheeks[0], x: -0.01, y: 0.0, w: 0.074, h: 0.058 }, { key: 'blush', host: this.cheeks[1], x: 0.01, y: 0.0, w: 0.074, h: 0.058 }],
      blushColor: '#F4A0A6',
    });
    const th = hitFrom(body, [1.0, 0.3, -0.5], [0, 0.3, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.hamster);
  }
  pose_idle(P, t, age) { super.pose_idle(P, t, age); P.aL.x += 0.75; P.aR.x += 0.75; P.aL.z -= 0.25; P.aR.z -= 0.25; }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'munch') { P.aL.x += 1.35 * b; P.aR.x += 1.35 * b; P.aL.z -= 0.45 * b; P.aR.z -= 0.45 * b; const m = Math.sin(t * 15) * 0.5 + 0.5; P.sq += m * 0.02 * b; P.mouth = m > 0.5 ? 'talk' : 'smile'; P.face = 'happy'; P.hx += 0.1 * b; this._munch = b * m; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 2.5)) * (1 - k * 0.5); P.y += j * 0.17; P.sq += j > 0.1 ? 0.07 : -0.1; P.ry += smooth(k / 0.7) * TAU; P.aL.z += 2.0; P.aR.z += 2.0; P.aLf.z += Math.sin(t * 16) * 0.2; P.aRf.z -= Math.sin(t * 16) * 0.2; P.face = k < 0.55 ? 'laugh' : 'star'; }
  applySpecies(P, t, dt) {
    super.applySpecies(P, t, dt);
    const tw = ((t + this.ph) % 2.8) < 0.5 ? Math.sin(t * 40) * 0.1 * P.x.motionScale : 0;
    this.nose.scale.set(1 + tw * 0.5, 1 - tw * 0.7, 1);
    // 腮帮随呼吸 / 嚼东西轻轻鼓一下
    const pf = 1 + Math.max(0, (this._munch || 0)) * 0.1 + Math.sin(t * 2.1 + this.ph) * 0.012;
    this._munch = 0;
    for (const c of this.cheeks) c.scale.set(pf, pf, pf);
  }
}

/* ───────── ⑫ 河狸（OpenCode）：敦实的小身子、圆耳朵、两颗大门牙、宽宽的口鼻、扁平的桨状大尾巴（交叉纹理） ───────── */
class Beaver extends Headed {
  constructor(o) {
    super('beaver', o);
    const T = this.T;
    this.gaitKind = 'waddle'; this.speed = 1.0; this.stride = 0.25;
    this.dims = { radius: 0.5, height: 1.0, top: 1.0 };
    this.shadowSize = [1.0, 1.05];
    this.idleActs = ['look', 'gnaw', 'slap', 'happy', 'tilt', 'wave', 'stretch'];
    this.actDur = { gnaw: 2.2, slap: 1.6, wave: 1.6, stretch: 1.8 };
    this.buildLegs({ x: 0.125, a: 0.088, b: 0.085, c: 0.105, y: 0, z: 0.02 });
    const body = blob({ a: 0.26, b: 0.255, bBot: 0.2, c: 0.2, cBack: 0.195, p: 2.2, center: [0, 0.31, 0] }, 64, 46);
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [panel([0, 0.29, 0.19], [0.15, 0.15, 0.1], 'cream', { seam: 0.0045 }), seamV({ side: 1, y0: 0.44 }), seamV({ side: -1 })]) }), this.torso);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    const head = this.buildHead(0.49, 0.0, blob({ a: 0.3, b: 0.225, bBot: 0.2, c: 0.245, cBack: 0.235, p: 2.05, center: [0, 0.215, 0] }, 72, 52),
      'base', [seamV({ side: 1, y0: 0.32 }), seamV({ side: -1 }), seamV({ n: [0, 0, 1], y0: 0.3 })]);
    // 宽宽的奶油色口鼻：上面一个深色大鼻头，下面两颗大门牙
    this.muzzle = this.part(blob({ a: 0.14, b: 0.092, c: 0.1, p: 2.1, center: [0, 0.14, 0.2] }, 40, 28), this.mat('cream', { fur: 0.8 }), this.head);
    this.nose = this.part(blob({ a: 0.046, b: 0.03, c: 0.03 }, 24, 16), p5aFelt(this, '#5B4034'), this.head, 0, 0.198, 0.285);
    const toothG = p5aTooth(0.052, 0.088, 0.016, 0.4), toothM = p5aFelt(this, '#FFFBF0', { fur: 0.2 });
    this.teeth = [-1, 1].map((sx) => { const m = this.part(toothG, toothM, this.head, sx * 0.0275, 0.098, 0.283); m.castShadow = false; return m; });
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.205, 0.385, -0.02); pv.rotation.set(-0.1, sx * 0.3, -sx * 0.4);
      const geo = pillow(polar(() => 0.066, 48, 0, 0.02), { t: 0.03, full: 0.6, center: [0, 0.02] }, 48, 18);
      this.part(geo, this.mat('base', { panels: resolvePanels(T, [panel([0, 0.02, 0.03], [0.04, 0.04, 0.04], 'deep', { seam: 0.003 })]) }), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.35;
    this.buildArms({ x: 0.225, y: 0.4, z: 0.04, len: 0.17, w: 0.104, t: 0.096, spread: 0.4 });
    // 桨状大尾巴：平平的一片，从屁股后面往后伸、末端微微翘起；表面是交叉的鳞纹
    this.tail = this.pivot(this.torso, 0, 0.19, -0.11); this.tailRest = new THREE.Euler(0.42, 0, 0);
    const tgeo = pillow([[-0.04, -0.02], [0.04, -0.02], [0.09, 0.08], [0.125, 0.2], [0.125, 0.33], [0.085, 0.43], [0, 0.465], [-0.085, 0.43], [-0.125, 0.33], [-0.125, 0.2], [-0.09, 0.08]],
      { t: 0.036, full: 0.55, center: [0, 0.25] }, 60, 20);
    const tmat = this.mat('deep', { fur: 0.7 });
    const tmesh = this.part(tgeo, tmat, this.tail); tmesh.rotation.x = -Math.PI / 2; tmesh.position.set(0, 0.0, 0.0);
    const ht = surfacePoint(tgeo, 0, 0.25);
    if (ht) {
      const dg = cutDecal(tgeo, ht.p, ht.n, 0.26, 0.52, 0.003);
      const dm = embroideryMat(faceTex('static', 'hatch'), { bump: 1.2, rough: 1 }); dm.bumpMap = null; dm.bumpScale = 0; dm.userData.tint = 'dark'; dm.color.set(T.dark); dm.opacity = 0.5;
      const dmesh = new THREE.Mesh(dg, dm); dmesh.renderOrder = 2; dmesh.castShadow = false; tmesh.add(dmesh); this.decalMats.push(dm);
      const hb = surfacePoint(tgeo, 0, 0.25, new THREE.Vector3(0, 0, 1), new THREE.Vector3(0, 0.25, -10));
      if (hb) { const db = cutDecal(tgeo, hb.p, hb.n, 0.26, 0.52, 0.003); const dmb = dm.clone(); dmb.map = dm.map; dmb.userData = { tint: 'dark' }; dmb.onBeforeCompile = dm.onBeforeCompile; dmb.customProgramCacheKey = dm.customProgramCacheKey; const dmeshB = new THREE.Mesh(db, dmb); dmeshB.renderOrder = 2; dmeshB.castShadow = false; tmesh.add(dmeshB); this.decalMats.push(dmb); }
    }
    this.tailMesh = tmesh;
    this.anchors.hat = this.pivot(this.head, 0, 0.47, 0.0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.32, 0.3], rot: [0.1, 0, 0], scale: 0.9 }, crown: { scale: 0.8 },
    };
    this.buildFace({
      host: head, mouthHost: this.muzzle,
      eyes: { x: 0.135, y: 0.265, w: 0.05, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.115, w: 0.056, fx: 'g', map: { smile: 'w' } },
      statics: [{ key: 'dotsL', host: this.muzzle, x: -0.075, y: 0.15, w: 0.05 }, { key: 'dotsR', host: this.muzzle, x: 0.075, y: 0.15, w: 0.05 },
        { key: 'blush', x: -0.2, y: 0.185, w: 0.07, h: 0.054 }, { key: 'blush', x: 0.2, y: 0.185, w: 0.07, h: 0.054 }],
      blushColor: '#F0967E',
    });
    const th = hitFrom(body, [1.0, 0.2, -0.5], [0, 0.2, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.beaver);
  }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'gnaw') { P.aL.x += 1.75 * b; P.aR.x += 1.75 * b; P.aL.z -= 0.5 * b; P.aR.z -= 0.5 * b; P.hx += 0.1 * b; P.face = 'happy'; P.mouth = Math.sin(t * 16) > 0 ? 'talk' : 'smile'; this._gnaw = b; return; }
    if (name === 'slap') { const q = Math.sin(k * Math.PI * 3); P.tail.x -= (q > 0 ? q : q * 0.3) * 1.1 * b; P.tailAmp = 0.5; P.face = 'happy'; P.lx -= 0.04 * b; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 2)) * (1 - k * 0.45); P.y += j * 0.15; P.sq += j > 0.1 ? 0.06 : -0.08; P.ry += smooth(k / 0.65) * TAU; P.aL.z += 2.1; P.aR.z += 2.1; P.aLf.z += Math.sin(t * 16) * 0.18; P.aRf.z -= Math.sin(t * 16) * 0.18; P.tail.x -= Math.abs(Math.sin(k * Math.PI * 3)) * 0.8; P.face = k < 0.55 ? 'laugh' : 'star'; }
  applySpecies(P, t, dt) {
    super.applySpecies(P, t, dt);
    const g = this._gnaw || 0; this._gnaw = 0;
    const gn = g * (Math.sin(t * 22) * 0.5 + 0.5) * 0.006;
    for (const m of this.teeth) m.position.y = 0.098 - gn;
  }
}

/* ───────── ⑬ 狐獴（千问）：细长直立的身子、小脑袋、眼周深色眼罩、小深色圆耳、背上几道深色横纹、细尾巴 ───────── */
class Meerkat extends Headed {
  constructor(o) {
    super('meerkat', o);
    const T = this.T;
    this.gaitKind = 'walk'; this.speed = 1.15; this.stride = 0.26;
    this.dims = { radius: 0.4, height: 1.1, top: 1.1 };
    this.shadowSize = [0.85, 1.0];
    this.idleActs = ['look', 'scan', 'periscope', 'tilt', 'happy', 'wave', 'scan'];
    this.actDur = { scan: 3.2, periscope: 2.2, wave: 1.6 };
    this.buildLegs({ x: 0.088, a: 0.056, b: 0.062, c: 0.165, y: 0, z: 0, dz: 0.075 });
    { const thigh = blob({ a: 0.066, b: 0.1, c: 0.078, p: 2.2 }, 28, 20), tm = this.mat('base', {}); for (const pv of this.legs) this.part(thigh, tm, pv, 0, 0.12, -0.015); }
    // 细长的身子：背上三道深色横纹，肚皮奶油色
    const body = blob({ a: 0.2, b: 0.36, bBot: 0.3, c: 0.152, cBack: 0.145, p: 2.3, center: [0, 0.46, 0] }, 64, 52);
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [
      panel([0, 0.44, 0.15], [0.125, 0.25, 0.09], 'cream', { seam: 0.0045 }),
      p5aPatch([0, 0.66, -0.13], [0.3, 0.026, 0.1], '#6E5849', { seam: 0 }), p5aPatch([0, 0.56, -0.14], [0.3, 0.026, 0.1], '#6E5849', { seam: 0 }), p5aPatch([0, 0.46, -0.14], [0.3, 0.026, 0.1], '#6E5849', { seam: 0 }),
      seamV({ side: 1, y0: 0.64 }), seamV({ side: -1 }),
    ]) }), this.torso);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    // 头：不大，鼻子往前尖出去
    const head = this.buildHead(0.78, 0.01, blob({ a: 0.21, b: 0.172, bBot: 0.14, c: 0.18, cBack: 0.17, p: 2.05, center: [0, 0.155, 0.0] }, 72, 52),
      'base', [
        p5aPatch([-0.092, 0.17, 0.13], [0.074, 0.09, 0.1], '#6E5849', { seam: 0.0035 }), p5aPatch([0.092, 0.17, 0.13], [0.074, 0.09, 0.1], '#6E5849', { seam: 0.0035 }),
        panel([0, 0.07, 0.14], [0.17, 0.095, 0.12], 'cream', { seam: 0.0045 }),
        seamV({ side: 1, y0: 0.24 }), seamV({ side: -1 }),
      ]);
    this.muzzle = this.part(blob({ a: 0.075, b: 0.058, c: 0.12, p: 2.1, center: [0, 0.095, 0.15],
      deform: (P, d) => { const f = Math.max(0, d.z); P.x *= 1 - 0.42 * f; P.y *= 1 - 0.22 * f; } }, 40, 28), this.mat('cream', { fur: 0.8 }), this.head);
    this.nose = this.part(blob({ a: 0.027, b: 0.022, c: 0.024 }, 22, 14), p5aFelt(this, '#3F322E'), this.head, 0, 0.1, 0.268);
    // 小圆耳：深色，贴在头的两侧、眼罩后面
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.19, 0.17, -0.04); pv.rotation.set(0, sx * 1.05, -sx * 0.25);
      const geo = pillow(polar(() => 0.052, 40, 0, 0.0), { t: 0.022, full: 0.6, center: [0, 0] }, 40, 16);
      this.part(geo, p5aFelt(this, '#6E5849', { fur: 0.7 }), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.2;
    this.buildArms({ x: 0.2, y: 0.64, z: 0.07, len: 0.22, w: 0.078, t: 0.072, spread: 0.2, rx: -0.12 });
    // 细尾巴：往后拖、尾尖落在地上（撑地），尾尖深色
    this.tail = this.pivot(this.torso, 0, 0.25, -0.07); this.tailRest = new THREE.Euler();
    const tc = new THREE.CatmullRomCurve3([[0, 0, 0], [0, -0.03, -0.09], [0, -0.09, -0.17], [0.045, -0.15, -0.22], [0.11, -0.18, -0.2], [0.16, -0.17, -0.13]].map((q) => new THREE.Vector3(...q)));
    const tipP = tc.getPoint(1);
    this.part(sweep((k, out) => out.copy(tc.getPoint(k)), { w: (k) => 0.078 * (1 - 0.5 * k), rootCap: false }, 16, 52),
      this.mat('base', { fur: 0.9, panels: resolvePanels(T, [p5aPatch(tipP.toArray(), [0.1, 0.1, 0.1], '#6E5849', { seam: 0.004 })]) }), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.33, 0.0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.51, 0.3], rot: [0.1, 0, 0], scale: 0.85 }, crown: { scale: 0.66 },
    };
    this.buildFace({
      host: head, mouthHost: this.muzzle,
      eyes: { x: 0.092, y: 0.172, w: 0.046, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.058, w: 0.04, fx: 'g', map: { smile: 'w' } },
      statics: [{ key: 'blush', x: -0.165, y: 0.095, w: 0.054, h: 0.044 }, { key: 'blush', x: 0.165, y: 0.095, w: 0.054, h: 0.044 }],
      blushColor: '#F0A48C',
    });
    const th = hitFrom(body, [1.0, 0.4, -0.5], [0, 0.4, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.meerkat);
  }
  // 平时双爪收在胸前，像站岗的哨兵
  pose_idle(P, t, age) { super.pose_idle(P, t, age); P.aL.x += 0.55; P.aR.x += 0.55; P.aL.z -= 0.15; P.aR.z -= 0.15; }
  pose_wait(P, t, age) { super.pose_wait(P, t, age); P.aL.x += 0.9; P.aR.x += 0.9; }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'scan') { P.hy += Math.sin(k * TAU * 1.5) * 0.7 * b; P.look.x = Math.sin(k * TAU * 1.5) * 0.9; P.hx -= 0.08 * b; P.eL.x -= Math.abs(Math.sin(k * TAU * 1.5)) * 0.12 * b; return; }
    if (name === 'periscope') { P.sq += 0.12 * b; P.hx -= 0.22 * b; P.look.set(0, 0.7 * b); P.y += 0.02 * b; P.aL.x += 0.2 * b; P.aR.x += 0.2 * b; P.face = 'surprised'; P.mouth = 'o'; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 2.5)) * (1 - k * 0.5); P.y += j * 0.17; P.sq += j > 0.1 ? 0.07 : -0.08; P.ry += smooth(k / 0.7) * TAU; P.aL.z += 2.3; P.aR.z += 2.3; P.aLf.z += Math.sin(t * 16) * 0.2; P.aRf.z -= Math.sin(t * 16) * 0.2; P.face = k < 0.55 ? 'laugh' : 'star'; }
}

/* ═════════ 登记 ═════════ */
// 四个动作的手臂参数：[往前抬, 绕竖轴, 往外抬]；先用小熊 / 小猫那套，再按每种的手长微调
Object.assign(RIGS, {
  mouse: { lie: { th: 1.4, pw: 0.46, pd: 0.34, ptilt: 0.35, hz: -0.25, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.5 },
    panic: { L: [1.9, 0, -0.35], R: [1.9, 0, -0.35], shL: [0, 0.1, 0.1], shR: [0, 0.1, 0.1] }, think: { L: [0.25, 0, 0], R: [1.9, 0, -0.5], shR: [0, 0.1, 0.1] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.45], shR: [0.06, 0.12, 0.08] } },
  beaver: { lie: { th: 1.4, pw: 0.48, pd: 0.35, ptilt: 0.35, hz: -0.25, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.5 },
    panic: { L: [1.9, 0, -0.35], R: [1.9, 0, -0.35], shL: [0, 0.08, 0.08], shR: [0, 0.08, 0.08] }, think: { L: [0.25, 0, 0], R: [1.9, 0, -0.5], shR: [0, 0.08, 0.08] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.45], shR: [0.06, 0.12, 0.08] } },
  meerkat: { lie: { th: 1.35, pw: 0.5, pd: 0.34, ptilt: 0.35, hz: -0.2, headY: 0.7, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.4 },
    panic: { L: [2.2, 0, -0.3], R: [2.2, 0, -0.3], shL: [0, 0.08, 0.1], shR: [0, 0.08, 0.1] }, think: { L: [0.4, 0, 0], R: [2.0, 0, -0.45], shR: [0, 0.08, 0.1] }, talk: { L: [0.4, 0, 0], R: [0.5, 0, 1.5], shR: [0.06, 0.1, 0.08] } },
  hamster: { lie: { th: 1.3, pw: 0.62, pd: 0.46, ptilt: 0.12, px: 0.3, pz: 0.04, hz: -0.1, armL: [1.0, 0, -0.3], armR: [0.8, 0, -0.5], droop: 0.4 },
    panic: { L: [1.5, 0, -0.35], R: [1.5, 0, -0.35] }, think: { L: [0.2, 0, 0], R: [1.5, 0, -0.5] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.4] } },
});
Object.assign(CLASSES, { mouse: Mouse, hamster: Hamster, beaver: Beaver, meerkat: Meerkat });

/* ───────── v4.5 · C3：四种新的毛绒小动物 ─────────
   小章鱼（GitHub Copilot）· 小海螺（MiniMax）· 小象（智谱 GLM）· 羊驼（Meta Llama）
   整份放在一个块里：类、辅助函数都是块级的，不会和别的 p5 文件重名；最后往 CLASSES / RIGS / FABRIC_GRADE 里登记。 */
{
// 把几个几何拼成一个（各自的法线保留，重叠的团子之间自然有一道凹缝）
function b5Merge(list) {
  const pos = [], nrm = [], idx = []; let base = 0;
  for (const g of list) {
    const P = g.attributes.position, N = g.attributes.normal, I = g.index;
    for (let i = 0; i < P.count; i++) { pos.push(P.getX(i), P.getY(i), P.getZ(i)); nrm.push(N.getX(i), N.getY(i), N.getZ(i)); }
    for (let i = 0; i < I.count; i++) idx.push(I.getX(i) + base);
    base += P.count;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(nrm, 3));
  g.setIndex(idx); g.computeBoundingSphere();
  return g;
}
const b5Ring = (y, w = 0.0036) => ({ c: [0, y, 0], r: [1, 1, 1], type: 2, seam: w });
const b5Rec = (c) => { c.feltFixed = c.feltFixed || []; };
// 毡布配件的"离线变灰"：和猫头鹰 / 企鹅一样，固定色的毡布单独处理
function b5Recolor(c) { for (const [m, c0] of c.feltFixed || []) m.color.set(c.offK > 0 ? mixS(c0, GRAY, c.offK * 0.8) : c0); }
function b5Felt(c, color, o = {}) { const m = felt(color, o); b5Rec(c); c.feltFixed.push([m, color]); return m; }


/* ───────── ② 小海螺（MiniMax）：圆圆的脑袋长在一条软软的脚上、背上一个珍珠奶油色的螺旋壳、头顶两根带小圆球的眼柄 ───────── */
class Snail extends Headed {
  constructor(o) {
    super('snail', o);
    const T = this.T;
    this.gaitKind = 'glide'; this.speed = 0.62; this.stride = 0.2;
    this.dims = { radius: 0.5, height: 0.84, top: 0.84 };
    this.shadowSize = [0.95, 1.3];
    this.idleActs = ['look', 'stalk', 'shell', 'happy', 'tilt', 'wave'];
    this.actDur = { stalk: 2.0, shell: 1.8, wave: 1.6 };
    this.waveArm = { x: 0.5, z: 1.9 };
    // 脚：从脑袋下面伸出来，贴着地往后拖，越往后越细；底部压平
    const fc = new THREE.CatmullRomCurve3([[0, 0.28, 0.2], [0, 0.2, 0.17], [0, 0.16, 0.04], [0, 0.135, -0.15], [0, 0.1, -0.34], [0, 0.06, -0.52]].map((q) => new THREE.Vector3(...q)));
    const fw = (k) => (k < 0.4 ? lerp(0.2, 0.31, smooth(k / 0.4)) : lerp(0.31, 0.07, Math.pow((k - 0.4) / 0.6, 0.85))), ft = (k) => (k < 0.4 ? lerp(0.25, 0.26, k / 0.4) : lerp(0.26, 0.07, Math.pow((k - 0.4) / 0.6, 0.8)));
    const foot = sweep((k, out) => out.copy(fc.getPoint(k)), { w: fw, t: ft, p: 2.4, side: (k, out) => out.set(1, 0, 0), rootCap: false, capTip: 1.1,
      deform: (P) => { P.y = softFloor(P.y, 0.004, 0.012); } }, 30, 44);
    this.bodyMesh = this.part(foot, this.mat('base', { panels: resolvePanels(T, [panel([0, -0.1, -0.05], [0.5, 0.2, 0.62], 'soft', { seam: 0.0045 }), seamV({ side: -1, y0: 0.1, y1: 0.25, n: [1, 0, 0] })]) }), this.torso);
    this.fuzz(this.bodyMesh, 0.011, 0.7, 1);
    // 螺旋壳：一根越卷越粗的珍珠色"香肠"卷成两圈（对数螺线，相邻两圈刚好挨着），外端埋进脚背里
    this.shellP = this.pivot(this.torso, 0, 0.335, -0.255); this.shellP.rotation.y = -0.4;
    const TH = 4.2 * Math.PI, R0 = 0.03 * 1.55, cg = Math.log(4.3) / (4 * Math.PI), q = 0.348;
    const spR = (k) => R0 * Math.exp(cg * TH * k);
    const shell = sweep((k, out) => { const R = spR(k), a = -Math.PI * 0.5 - TH * (1 - k); out.set(0, R * Math.sin(a), R * Math.cos(a)); },
      { w: (k) => 2 * q * 1.4 * spR(k), t: (k) => 2 * q * 1.04 * spR(k), p: 2.2, side: (k, out) => out.set(1, 0, 0), capTip: 1, capRoot: 1 }, 26, 150);
    this.shellMesh = this.part(shell, this.mat('cream', { fur: 0.7 }), this.shellP);
    // 头：圆圆的大脑袋
    const head = this.buildHead(0.27, 0.2, blob({ a: 0.205, b: 0.2, bBot: 0.17, c: 0.2, cBack: 0.18, p: 2.05, center: [0, 0.155, 0] }, 64, 46), 'base', [seamV({ side: -1 }), seamV({ side: 1, y0: 0.3 })]);
    // 眼柄：软软的细柄，顶上一颗圆球
    this.stalkBend = [];
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.082, 0.3, 0.01); pv.rotation.set(-0.06, 0, -sx * 0.2);
      const sg = sweep((k, out) => out.set(sx * 0.018 * Math.sin(k * 2.2), 0.215 * k, 0.014 * Math.sin(k * Math.PI)), { w: (k) => lerp(0.052, 0.04, k), t: (k) => lerp(0.052, 0.04, k), rootCap: false }, 14, 20);
      this.part(sg, this.mat('base', {}), pv);
      this.part(blob({ a: 0.044, b: 0.044, c: 0.044, center: [sx * 0.012, 0.236, 0.006] }, 24, 16), this.mat('soft', {}), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.6; this.earDroopX = -0.5;
    this.buildArms({ x: 0.2, y: 0.35, z: 0.2, len: 0.14, w: 0.092, t: 0.088, spread: 0.32 });
    this.anchors.hat = this.pivot(this.head, 0, 0.35, 0.0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.25, 0.4], rot: [0.1, 0, 0], scale: 0.85 }, crown: { scale: 0.78 },
    };
    this.buildFace({
      host: head,
      eyes: { x: 0.098, y: 0.2, w: 0.06, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.1, w: 0.062, fx: 'g', map: { smile: 'smile' } },
      statics: [{ key: 'blush', x: -0.165, y: 0.11, w: 0.072, h: 0.056 }, { key: 'blush', x: 0.165, y: 0.11, w: 0.072, h: 0.056 }],
      blushColor: '#F4A3B0',
    });
    const th = hitFrom(foot, [1.0, 0.14, -0.2], [0, 0.14, -0.2]);
    if (th) this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.snail);
  }
  poseWalk(P, t, dt, k) {
    const ph = this.walkPhase; P.gait = k;
    P.sq += Math.sin(ph * 0.5) * 0.05 * k; P.lx += 0.1 * k; P.hx += Math.sin(ph * 0.5 + 1.2) * 0.05 * k; P.tailAmp = 0;
    if (this.state === 'idle' || this.state === 'walk') P.look.set(0, 0);
  }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'stalk') { P.eL.x += Math.sin(k * TAU * 3) * 0.5 * b; P.eR.x -= Math.sin(k * TAU * 3) * 0.5 * b; P.eL.y += Math.cos(k * TAU * 3) * 0.3 * b; P.eR.y += Math.cos(k * TAU * 3) * 0.3 * b; P.face = 'happy'; return; }
    if (name === 'shell') { P.x.shell = Math.sin(k * TAU * 2) * b; P.face = 'happy'; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 2.5)) * (1 - k * 0.5); P.y += j * 0.13; P.sq += j > 0.1 ? 0.07 : -0.08; P.aL.z += 2.1; P.aR.z += 2.1; P.eL.x -= 0.5 * bump(k); P.eR.x -= 0.5 * bump(k); P.x.shell = Math.sin(k * TAU * 4); P.hz += Math.sin(k * TAU * 2) * 0.12; P.face = k < 0.55 ? 'laugh' : 'star'; }
  poseSpecies(P, t, dt, age) {
    const mv = this.rigAmt(), st = this.state;
    // 眼柄一直软软地晃（两根不同步）
    P.eL.x += Math.sin(t * 1.3 + this.ph) * 0.1 * mv; P.eR.x += Math.sin(t * 1.1 + this.ph + 1.7) * 0.1 * mv;
    P.eL.y += Math.sin(t * 0.9 + this.ph + 0.6) * 0.07 * mv; P.eR.y += Math.sin(t * 0.8 + this.ph + 2.2) * 0.07 * mv;
    if (st === 'think') { P.eR.y -= 0.55; P.eR.x += 0.3; }
    if (st === 'speak') { const g = Math.abs(Math.sin(t * 3.4 + this.ph)); P.eL.y -= g * 0.2 * mv; P.eR.y -= g * 0.2 * mv; }
    if (st === 'sleep' || st === 'off') P.droop += 0.7;
    if (st === 'error') P.droop += 0.5;
  }
  applySpecies(P, t, dt) {
    super.applySpecies(P, t, dt);
    const mv = P.x.motionScale;
    this.shellP.rotation.set(Math.sin(t * 1.6 + this.ph) * 0.012 * mv + (P.x.shell || 0) * 0.06 * mv, -0.4, Math.sin(this.walkPhase * 0.5) * 0.04 * this.walkK * mv);
    P.x.shell = 0;
  }
}

/* ───────── ③ 小象（智谱 GLM）：圆滚滚的身子、一对大圆耳（浅色内耳）、短短的鼻子（几道皱纹）、圆圆的大头，没有獠牙 ───────── */
class Elephant extends Headed {
  constructor(o) {
    super('elephant', o);
    const T = this.T;
    this.gaitKind = 'waddle'; this.speed = 0.95; this.stride = 0.26;
    this.dims = { radius: 0.5, height: 1.0, top: 1.0 };
    this.shadowSize = [1.0, 0.9];
    this.idleActs = ['look', 'flap', 'trunk', 'happy', 'tilt', 'flap', 'wave'];
    this.actDur = { flap: 1.5, trunk: 1.8, wave: 1.6 };
    this.waveArm = { x: 0.5, z: 1.9 };
    this.buildLegs({ x: 0.13, a: 0.102, b: 0.096, c: 0.105, y: 0, z: 0.0 });
    const body = blob({ a: 0.265, b: 0.26, bBot: 0.2, c: 0.2, cBack: 0.19, p: 2.15, center: [0, 0.3, 0] }, 64, 46);
    this.bodyMesh = this.part(body, this.mat('base', { panels: resolvePanels(T, [panel([0, 0.29, 0.185], [0.12, 0.13, 0.1], 'cream', { seam: 0.0045 }), seamV({ side: 1, y0: 0.44 }), seamV({ side: -1 })]) }), this.torso);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    // 头：圆圆的大脑袋（宽 : 高 ≈ 1.2）
    const head = this.buildHead(0.47, 0.0, blob({ a: 0.31, b: 0.27, bBot: 0.23, c: 0.27, cBack: 0.26, p: 2.05, center: [0, 0.24, 0] }, 72, 52),
      'base', [seamV({ side: 1, y0: 0.4 }), seamV({ side: -1 }), seamV({ n: [0, 0, 1], y0: 0.34 })]);
    // 鼻子：短短的一根，从两眼之间垂下来，末端微微翘起；几道横皱纹；鼻尖一块深一点的圆
    const trunkC = new THREE.CatmullRomCurve3([[0, 0.25, 0.16], [0, 0.18, 0.265], [0, 0.1, 0.325], [0, 0.04, 0.347], [0, -0.005, 0.352], [0, -0.03, 0.352]].map((p) => new THREE.Vector3(...p)));
    const tw = (k) => lerp(0.15, 0.084, Math.pow(k, 0.7)), tt = (k) => lerp(0.14, 0.088, Math.pow(k, 0.7));
    const tg = sweep((k, out) => out.copy(trunkC.getPoint(k)), { w: tw, t: tt, p: 2.2, side: (k, out) => out.set(1, 0, 0), rootCap: false, capTip: 1.2 }, 22, 44);
    const tip = trunkC.getPoint(1), tipT = trunkC.getTangent(1);
    this.trunk = this.pivot(this.head, 0, 0.25, 0.16);
    const tgl = tg.clone(); tgl.translate(0, -0.25, -0.16);
    this.part(tgl, this.mat('base', { panels: resolvePanels(T, [b5Ring(-0.115), b5Ring(-0.16), b5Ring(-0.205),
      panel([tip.x + tipT.x * 0.045, tip.y - 0.25 + tipT.y * 0.045, tip.z - 0.16 + tipT.z * 0.045], [0.052, 0.052, 0.052], 'deep', { seam: 0.0035 })]) }), this.trunk);
    // 耳朵：大圆片，朝外斜着张开，里面一块浅色内耳
    this.earBend = [];
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.23, 0.315, -0.03); pv.rotation.set(-0.04, sx * 0.68, -sx * 0.12);
      const outline = polar((th) => { const a = 0.17, b = 0.215; return 1 / Math.sqrt((Math.cos(th * DEG) / a) ** 2 + (Math.sin(th * DEG) / b) ** 2) * (1 + 0.1 * gA(th, 255, 40) - 0.05 * gA(th, 90, 40)); }, 56, 0.17 * sx, -0.09);
      const geo = pillow(outline, { t: 0.03, tBack: 0.032, full: 0.62, center: [0.17 * sx, -0.09], deform: (P) => { P.z += 0.05 * Math.pow(Math.max(0, P.x * sx) / 0.34, 2) - 0.012; } }, 56, 20);
      this.part(geo, this.mat('base', { panels: resolvePanels(T, [panel([0.185 * sx, -0.1, 0.05], [0.115, 0.15, 0.06], 'cream', { seam: 0.0038 })]) }), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.5; this.earDroopX = -0.2;
    this.buildArms({ x: 0.215, y: 0.42, z: 0.0, len: 0.2, w: 0.112, t: 0.104, spread: 0.36 });
    // 尾巴：细细一根，末端一小撮毛
    this.tail = this.pivot(this.torso, 0, 0.2, -0.17); this.tailRest = new THREE.Euler();
    this.part(sweep((k, out) => out.set(0, -k * 0.1 + Math.sin(k * 3) * 0.01, -k * 0.07), { w: (k) => lerp(0.05, 0.036, k), rootCap: false }, 12, 14), this.mat('base', {}), this.tail);
    this.part(blob({ a: 0.036, b: 0.05, c: 0.036, center: [0, -0.125, -0.085] }, 16, 12), this.mat('deep', {}), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.5, 0.0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.31, 0.3], rot: [0.1, 0, 0], scale: 0.9 }, crown: { scale: 0.84 },
    };
    this.buildFace({
      host: head,
      eyes: { x: 0.14, y: 0.3, w: 0.064, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.065, w: 0.14, fx: 'g', map: { smile: 'smile' } },
      statics: [{ key: 'blush', x: -0.215, y: 0.2, w: 0.074, h: 0.058 }, { key: 'blush', x: 0.215, y: 0.2, w: 0.074, h: 0.058 }],
      blushColor: '#F3A2A2',
    });
    const th = hitFrom(body, [1.0, 0.18, -0.5], [0, 0.18, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.trunkS = new Spring(0); this.trunkSw = new Spring(0);
    this.initRich(RIGS.elephant);
  }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'flap') { P.x.eflap = b; P.face = 'happy'; return; }
    if (name === 'trunk') { P.x.trunk = b * 0.6; P.face = 'happy'; P.mouth = 'laugh'; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 2.5)) * (1 - k * 0.5); P.y += j * 0.15; P.sq += j > 0.1 ? 0.06 : -0.08; P.aL.z += 2.1; P.aR.z += 2.1; P.hz += Math.sin(k * TAU * 2) * 0.1; P.x.eflap = 1; P.x.trunk = 0.95; P.face = k < 0.55 ? 'laugh' : 'star'; }
  poseSpecies(P, t, dt, age) {
    const st = this.state;
    if (st === 'wave' || (this.shot && this.shot.kind === 'wave')) P.x.eflap = Math.max(P.x.eflap || 0, 0.5);
    if (st === 'done') P.x.trunk = Math.max(P.x.trunk || 0, 0.3 + Math.sin(t * 3) * 0.08);
    if (st === 'speak') P.x.trunk = Math.max(P.x.trunk || 0, 0.06 + Math.abs(Math.sin(t * 2.2 + this.ph)) * 0.14);
    if (st === 'error') P.x.trunk = -0.45;
    if (st === 'sleep') P.x.trunk = -0.2;
    if (st === 'poke') P.x.trunk = 0.35;
  }
  applySpecies(P, t, dt) {
    super.applySpecies(P, t, dt);
    const mv = P.x.motionScale, X = P.x;
    // 耳朵：慢慢扇一扇（空闲、走路、庆祝时幅度不同）
    const flap = (Math.sin(t * 1.4 + this.ph) * 0.03 + (X.eflap || 0) * Math.sin(t * TAU * 3.0) * 0.5 + Math.sin(this.walkPhase) * 0.12 * this.walkK) * mv;
    this.ears.forEach((e, i) => { e.rotation.y += (i ? 1 : -1) * flap; });
    X.eflap = 0;
    // 鼻子：挂在眉心，往上卷 = 小喇叭，往下 = 夹紧
    const open = ['talk', 'laugh', 'open', 'o', 'shock'].includes(P.mouth) ? 1 : 0;
    this.trunkOpen = this.fixedPose ? open : damp(this.trunkOpen || 0, open, 8, dt);
    const lift = (X.trunk || 0) + 0.12 * this.trunkOpen, sw = Math.sin(t * 1.3 + this.ph) * 0.05 * mv + this.trunkOpen * 0.3 * Math.sin(t * 2.4 + this.ph) + Math.sin(t * 5.2) * 0.04 * Math.max(0, lift) * mv;
    const a = this.trunkS.step(-lift * 1.25 + Math.sin(t * 0.9 + this.ph) * 0.03 * mv, dt, 3.4, 0.42, this.fixedPose);
    this.trunk.rotation.set(a, 0, this.trunkSw.step(sw, dt, 3, 0.5, this.fixedPose));
    X.trunk = 0;
  }
}


/* ───────── ④ 羊驼（Meta Llama）：蓬松的羊毛球身子、细长的脖子、小脑袋、头顶一撮蓬松的刘海、香蕉形的耳朵、两条细腿 ───────── */
const B5_WOOL = { fur: 1.5, freq: 34, cvar: 0.16 };
class Alpaca extends Headed {
  constructor(o) {
    super('alpaca', o);
    const T = this.T;
    this.gaitKind = 'walk'; this.speed = 1.05; this.stride = 0.28;
    this.dims = { radius: 0.44, height: 1.24, top: 1.24 };
    this.shadowSize = [0.95, 0.85];
    this.idleActs = ['look', 'ear', 'chew', 'sway', 'happy', 'tilt', 'wave'];
    this.actDur = { ear: 0.8, chew: 2.2, sway: 2.4, wave: 1.6 };
    this.waveArm = { x: 0.5, z: 1.9 };
    // 两条细腿（上端埋在毛球里）、深色小蹄
    const hoofM = this.mat('dark', {}), legM = this.mat('deep', {});
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.torso, sx * 0.1, 0.24, 0.03);
      this.part(sweep((k, out) => out.set(0, -k * 0.225, 0), { w: (k) => lerp(0.092, 0.07, k), t: (k) => lerp(0.092, 0.07, k), rootCap: false, capTip: 0.6 }, 14, 14), legM, pv);
      this.part(blob({ a: 0.05, b: 0.03, c: 0.062, center: [0, -0.222, 0.012] }, 16, 10), hoofM, pv);
      this.legs.push(pv); this.legRest.push(pv.rotation.clone());
    }
    // 毛球身子：表面微微起伏，像一团云
    const lump = (P, d) => { const l = Math.sin(d.x * 11 + 1.7) * Math.sin(d.y * 9 + 0.5) + Math.sin(d.z * 10 - 0.8) * Math.sin(d.x * 8 + 2.2) + Math.sin(d.y * 12 + d.z * 7); P.multiplyScalar(1 + 0.02 * l); };
    const body = blob({ a: 0.265, b: 0.215, bBot: 0.185, c: 0.225, cBack: 0.235, p: 2.1, center: [0, 0.35, 0], deform: lump }, 64, 46);
    this.bodyMesh = this.part(body, this.mat('base', Object.assign({ panels: resolvePanels(T, [panel([0, 0.3, 0.2], [0.13, 0.12, 0.1], 'cream', { seam: 0.0045 }), seamV({ side: -1 })]) }, B5_WOOL)), this.torso);
    this.fuzz(this.bodyMesh, 0.022, 0.85, 2);
    // 脖子：一串叠起来的羊毛团子，根部粗、往上变细，微微前倾
    const nz = (k) => 0.025 + 0.08 * k + 0.015 * Math.sin(k * Math.PI);
    const neckG = sweep((k, out) => out.set(0, 0.46 + 0.32 * k, nz(k)), { w: (k) => lerp(0.3, 0.17, Math.pow(k, 0.7)), t: (k) => lerp(0.28, 0.165, Math.pow(k, 0.7)), p: 2.1, side: (k, out) => out.set(1, 0, 0), rootCap: false, capTip: 1,
      deform: (P, k, th) => { const w = 1 + 0.05 * (Math.sin(P.y * 40 + th * 2.0) * Math.sin(th * 3 + P.y * 23) + 0.6 * Math.sin(P.y * 61 - th)); const zc = nz(k); P.x *= w; P.z = zc + (P.z - zc) * w; } }, 30, 44);
    this.neckMesh = this.part(neckG, this.mat('base', B5_WOOL), this.torso);
    this.fuzz(this.neckMesh, 0.018, 0.85, 2);
    // 头：小小的蛋形，口鼻往前
    const head = this.buildHead(0.76, 0.12, blob({ a: 0.172, b: 0.178, bBot: 0.15, c: 0.184, cBack: 0.168, p: 2.05, center: [0, 0.14, 0.02] }, 60, 44),
      'base', [seamV({ side: -1 })], { fur: 1.1 });
    this.muzzle = this.part(blob({ a: 0.08, b: 0.062, c: 0.078, p: 2.2, center: [0, 0.077, 0.15] }, 36, 24), this.mat('cream', { fur: 0.9 }), this.head);
    // 耳朵：香蕉形的叶子，往外斜、尖端往里弯，内耳奶油色
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.head, sx * 0.095, 0.26, -0.015); pv.rotation.set(-0.06, sx * 0.14, -sx * 0.42);
      const geo = pillow([[0, -0.03], [0.044, 0], [0.06, 0.06], [0.054, 0.12], [0.03, 0.168], [0, 0.188], [-0.03, 0.168], [-0.054, 0.12], [-0.06, 0.06], [-0.044, 0]],
        { t: 0.025, tBack: 0.027, full: 0.65, center: [0, 0.085], deform: (P) => { const k = sat(P.y / 0.188); P.x -= sx * 0.042 * k * k; P.z += 0.012 * Math.sin(k * Math.PI); } }, 44, 18);
      this.part(geo, this.mat('base', { panels: resolvePanels(T, [panel([-sx * 0.006, 0.08, 0.03], [0.029, 0.075, 0.04], 'cream', { seam: 0.0032 })]) }), pv);
      this.ears.push(pv); this.earRest.push(pv.rotation.clone());
    }
    this.earDroopZ = 0.5; this.earDroopX = -0.4;
    // 头顶那一撮蓬松的刘海：几团毛球叠在一起，往前额垂一点
    const tuft = b5Merge([
      blob({ a: 0.11, b: 0.08, c: 0.1, center: [0, 0.31, 0.035] }, 28, 20), blob({ a: 0.075, b: 0.066, c: 0.08, center: [-0.09, 0.28, 0.06] }, 24, 18),
      blob({ a: 0.075, b: 0.066, c: 0.08, center: [0.09, 0.28, 0.06] }, 24, 18), blob({ a: 0.088, b: 0.062, c: 0.066, center: [0, 0.285, 0.14] }, 24, 18),
      blob({ a: 0.1, b: 0.065, c: 0.07, center: [0, 0.275, -0.055] }, 24, 18)]);
    this.tuftMesh = this.part(tuft, this.mat('soft', Object.assign({}, B5_WOOL, { fur: 1.8 })), this.head);
    this.fuzz(this.tuftMesh, 0.02, 0.85, 2);
    this.buildArms({ x: 0.25, y: 0.4, z: 0.04, len: 0.16, w: 0.1, t: 0.094, spread: 0.3 });
    this.tail = this.pivot(this.torso, 0, 0.3, -0.225); this.tailRest = new THREE.Euler();
    this.part(blob({ a: 0.065, b: 0.07, c: 0.065, center: [0, 0.01, -0.03] }, 24, 16), this.mat('soft', B5_WOOL), this.tail);
    this.anchors.hat = this.pivot(this.head, 0, 0.37, 0.03);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.5, 0, -0.3] }, paper: { pos: [0.02, 0.02, 0.06], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.2] }, book: { pos: [0.02, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.3, 0.31], rot: [0.1, 0, 0], scale: 0.85 }, crown: { scale: 0.66 },
    };
    this.buildFace({
      host: head, mouthHost: this.muzzle,
      eyes: { x: 0.082, y: 0.18, w: 0.052, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.05, w: 0.054, fx: 'g', map: { smile: 'w' } },
      statics: [{ key: 'noseFox', host: this.muzzle, x: 0, y: 0.105, w: 0.044 }, { key: 'blush', x: -0.14, y: 0.112, w: 0.062, h: 0.05 }, { key: 'blush', x: 0.14, y: 0.112, w: 0.062, h: 0.05 }],
      blushColor: '#F2A890',
    });
    const th = hitFrom(body, [1.0, 0.2, -0.5], [0, 0.2, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.alpaca);
  }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'chew') { P.mouth = Math.sin(k * TAU * 5) > 0 ? 'o' : 'smile'; P.hx += Math.sin(k * TAU * 5) * 0.04 * b; P.face = 'happy'; return; }
    if (name === 'sway') { P.hz += Math.sin(k * TAU * 2) * 0.2 * b; P.lz += Math.sin(k * TAU * 2 + 0.6) * 0.035 * b; P.face = 'happy'; return; }
    if (name === 'ear') { P.eR.x -= b * 0.7; P.eL.x -= b * 0.3; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 2.5)) * (1 - k * 0.45); P.y += j * 0.15; P.sq += j > 0.1 ? 0.05 : -0.07; P.aL.z += 2.1; P.aR.z += 2.1; P.hz += Math.sin(k * TAU * 2.5) * 0.18; P.hx += Math.sin(k * TAU * 2.5 + 1) * 0.1; P.eL.x -= 0.5 * bump(k); P.eR.x -= 0.5 * bump(k); P.face = k < 0.55 ? 'laugh' : 'star'; }
  poseSpecies(P, t, dt, age) { if (this.state === 'sleep') P.droop += 0.4; }
}


/* ───────── ① 小章鱼（GitHub Copilot）：不透明的圆顶大脑袋、大眼睛、额头上一副飞行护目镜、四条粗短的卷曲触手（吸盘是奶油色小圆点） ───────── */
// 触手中心线：从肩膀出发，先往下（略朝外），弯度越往末端越大，卷成一个小圈。返回 {pts, len}（xy 平面里，sx 决定朝哪边卷）
function b5Tentacle(sx, o = {}) {
  const N = 120, L = o.len ?? 0.3, a0 = o.a0 ?? 0.15, c0 = o.c0 ?? 1.2, c1 = o.c1 ?? 32, pw = o.pw ?? 2.2, ds = L / N;
  const pts = [new THREE.Vector3(0, 0, 0)]; let a = a0, x = 0, y = 0;
  for (let i = 0; i < N; i++) { const u = (i + 0.5) / N; x += sx * Math.sin(a) * ds; y -= Math.cos(a) * ds; a += (c0 + c1 * Math.pow(u, pw)) * ds; pts.push(new THREE.Vector3(x, y, 0)); }
  return { pts, len: L, at(k, out) { const q = clamp(k, 0, 1) * N, i = Math.min(N - 1, Math.floor(q)); return out.copy(pts[i]).lerp(pts[i + 1], q - i); } };
}
class Octopus extends Critter {
  constructor(o) {
    super('octopus', o);
    const T = this.T;
    this.gaitKind = 'walk'; this.speed = 1.0; this.stride = 0.27;
    this.dims = { radius: 0.5, height: 0.8, top: 0.8 };
    this.shadowSize = [1.05, 0.95];
    this.idleActs = ['look', 'wiggle', 'tilt', 'happy', 'wave', 'sway'];
    this.actDur = { wiggle: 1.8, sway: 2.2, wave: 1.6 };
    this.waveArm = { x: 0.5, z: 1.9 };
    this.head = this.pivot(this.torso, 0, 0.13, 0); this.headless = false;
    // 脑袋：不透明的圆顶，下沿收进触手里
    const dome = blob({ a: 0.3, b: 0.38, bBot: 0.2, c: 0.285, cBack: 0.275, p: 2.08, center: [0, 0.15, 0] }, 72, 52);
    const spots = [[-0.11, 0.37, -0.2, 0.03], [0.07, 0.43, -0.18, 0.026], [-0.02, 0.28, -0.27, 0.023], [0.17, 0.3, -0.19, 0.021], [-0.2, 0.26, -0.15, 0.018]].map(([x, y, z, r]) => panel([x, y, z], [r, r, r], 'soft', { seam: 0.003 }));
    this.bodyMesh = this.part(dome, this.mat('base', { panels: resolvePanels(T, [...spots, seamV({ side: 1, y0: 0.48 }), seamV({ side: -1 })]) }), this.head);
    this.fuzz(this.bodyMesh, 0.012, 0.75, 1);
    // 触手：两条在前面当手臂（打字、挥手、拿东西），两条在后面当腿；都是粗短的、末端卷成小圈，卷圈的这一面排着奶油色小吸盘
    const tentMat = () => this.mat('base', { rest: true, fur: 0.9 });
    this.tents = [];
    const makeTent = (parent, sx, spec) => {
      const C = b5Tentacle(sx, spec), tmp = new THREE.Vector3();
      const W = (k) => lerp(0.18, 0.06, Math.pow(k, 0.8));
      const geo = sweep((k, out) => C.at(k, out), { w: W, t: W, p: 2.0, side: (k, out) => out.set(0, 0, 1), rootCap: false, capTip: 1 }, 16, 44);
      const dots = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8].map((k, i) => { const c = C.at(k, new THREE.Vector3()), r = (0.021 - i * 0.0018); return panel([c.x, c.y, c.z + W(k) * 0.5 * 0.9], [r, r, r], 'light', { seam: 0.0028 }); });
      const mat = this.mat('base', { rest: true, fur: 0.9, panels: resolvePanels(T, dots) });
      const tt = new Tentacles([{ geo, ph: this.rand() * 6, top: 0, L: C.len, w: 1, nu: 16, nv: 44, sd: [1, 0], rd: [0, 1] }]);
      this.part(tt.geo, mat, parent);
      this.tents.push(tt);
      return C;
    };
    for (const sx of [-1, 1]) {
      const sh = this.pivot(this.torso, sx * 0.16, 0.245, 0.11); sh.rotation.set(-0.1, 0, sx * 0.12);
      const C = makeTent(sh, sx, { len: 0.37, a0: 0.1, c0: 1.0, c1: 36 });
      const hp = C.at(0.86, new THREE.Vector3()), hand = this.pivot(sh, hp.x, hp.y, hp.z);
      this.arms.push(sh); this.armRest.push(sh.rotation.clone());
      if (sx > 0) this.anchors.handR = hand; else this.anchors.handL = hand;
    }
    for (const sx of [-1, 1]) {
      const pv = this.pivot(this.torso, sx * 0.15, 0.245, -0.1); pv.rotation.set(0.08, sx * 0.5, sx * 0.2);
      makeTent(pv, sx, { len: 0.36, a0: 0.16, c0: 1.0, c1: 36 });
      this.legs.push(pv); this.legRest.push(pv.rotation.clone());
    }
    this.anchors.hat = this.pivot(this.head, 0, 0.52, 0.0);
    this.anchors.front = this.torso;
    this.propPlace = {
      baton: { pos: [0, 0, 0.02], rot: [0.3, 0, -0.3] }, paper: { pos: [0.0, 0.0, 0.05], rot: [0.2, 0, 0] },
      lens: { pos: [0, 0, 0.03], rot: [0, 0, 0.1] }, book: { pos: [0.0, 0, 0.06], rot: [0.2, 0, 0] },
      keyboard: { pos: [0, 0.13, 0.33], rot: [0.1, 0, 0], scale: 0.9 }, crown: { scale: 0.86 },
    };
    this.buildFace({
      host: this.bodyMesh,
      eyes: { x: 0.12, y: 0.2, w: 0.07, shape: 'oval', fx: 'g,b' },
      mouth: { x: 0, y: 0.105, w: 0.062, fx: 'g' },
      statics: [{ key: 'blush', x: -0.205, y: 0.115, w: 0.078, h: 0.06 }, { key: 'blush', x: 0.205, y: 0.115, w: 0.078, h: 0.06 }],
      blushColor: '#F3A6B6',
    });
    this.buildGoggles(dome);
    const th = hitFrom(dome, [1.0, 0.1, -0.5], [0, 0.1, 0]);
    this.addTag(this.bodyMesh, th.p, th.n);
    this.initRich(RIGS.octopus);
  }
  // 飞行护目镜：一圈皮带绕着额头（贴着脑袋表面），两个黄铜圈玻璃镜片推在额头上
  buildGoggles(geo) {
    const leather = b5Felt(this, '#7C5238', { fur: 0.4 }), brass = b5Felt(this, '#D2A24C', { fur: 0.3, sheenColor: '#FFE7A6' });
    const yb = 0.355, NU = 72, NV = 14, hw = 0.027, ht = 0.0085;
    const samp = [], A = 0.3, Bt = 0.38, CZ = 0.285, CB = 0.275, PP = 2.08, CY = 0.15;
    for (let i = 0; i < NU; i++) {
      const th = i / NU * TAU, sn = Math.sin(th), cs = Math.cos(th), yy = yb + 0.012 * (1 - cs) * 0.5, yr = yy - CY, cz = cs >= 0 ? CZ : CB;
      const rho = Math.pow(Math.max(1e-6, 1 - Math.pow(Math.abs(yr / Bt), PP)) / (Math.pow(Math.abs(sn / A), PP) + Math.pow(Math.abs(cs / cz), PP)), 1 / PP);
      const p = new THREE.Vector3(rho * sn, yy, rho * cs);
      const n = new THREE.Vector3(Math.sign(p.x) * Math.pow(Math.abs(p.x / A), PP - 1) / A, Math.sign(yr) * Math.pow(Math.abs(yr / Bt), PP - 1) / Bt, Math.sign(p.z) * Math.pow(Math.abs(p.z / cz), PP - 1) / cz).normalize();
      samp.push({ p, n });
    }
    const band = ringSurface((u, v, P) => {
      const q = samp[Math.round(u * NU) % NU], a = v * TAU, ca = Math.cos(a), sa = Math.sin(a);
      P.copy(q.p).addScaledVector(q.n, 0.0035 + ht * Math.sign(sa) * Math.pow(Math.abs(sa), 0.5)); P.y += hw * Math.sign(ca) * Math.pow(Math.abs(ca), 0.5);
    }, NU, NV);
    { const Pp = band.attributes.position, Nn = band.attributes.normal, v = new THREE.Vector3(), n = new THREE.Vector3(); let sg = 0;
      for (let i = 0; i < NU; i += 6) { const id = i * NV + 3; v.fromBufferAttribute(Pp, id).sub(samp[i].p); n.fromBufferAttribute(Nn, id); sg += Math.sign(v.dot(n)); }
      if (sg < 0) { const I = band.index.array; for (let k = 0; k < I.length; k += 3) { const t = I[k + 1]; I[k + 1] = I[k + 2]; I[k + 2] = t; } band.index.needsUpdate = true; band.computeVertexNormals(); } }
    const bm = this.part(band, leather, this.head); bm.castShadow = false;
    // 镜片：黄铜圈 + 淡蓝玻璃 + 一点高光，推在额头上（朝前上方）
    const rim = new THREE.TorusGeometry(0.064, 0.0165, 14, 44), glass = new THREE.CircleGeometry(0.062, 36), shine = blob({ a: 0.016, b: 0.009, c: 0.004 }, 12, 8);
    const gm = new THREE.MeshBasicMaterial({ color: '#CDE9F7', transparent: true, opacity: 0.34, depthWrite: false });
    this.gogMats = [gm];
    const shineM = new THREE.MeshBasicMaterial({ color: '#FFFFFF', transparent: true, opacity: 0.8, depthWrite: false });
    for (const sx of [-1, 1]) {
      const h = surfacePoint(geo, sx * 0.085, 0.395) || { p: new THREE.Vector3(sx * 0.085, 0.395, 0.22), n: new THREE.Vector3(0, 0.4, 0.9).normalize() };
      const g = new THREE.Group(); g.position.copy(h.p).addScaledVector(h.n, 0.012); this.head.add(g); g.lookAt(g.position.clone().add(h.n));
      const r = new THREE.Mesh(rim, brass); r.castShadow = true; g.add(r);
      const gl = new THREE.Mesh(glass, gm); gl.position.z = 0.002; gl.renderOrder = 6; g.add(gl);
      const sh = new THREE.Mesh(shine, shineM); sh.position.set(-0.024, 0.03, 0.006); sh.rotation.z = 0.6; sh.renderOrder = 7; g.add(sh);
    }
    const bridge = b5Felt(this, '#D2A24C', { fur: 0.3 });
    const hb = surfacePoint(geo, 0, 0.395) || { p: new THREE.Vector3(0, 0.395, 0.24), n: new THREE.Vector3(0, 0.4, 0.9).normalize() };
    const bg = this.part(blob({ a: 0.03, b: 0.011, c: 0.011 }, 14, 10), brass, this.head); bg.position.copy(hb.p).addScaledVector(hb.n, 0.016);
  }
  recolor() { super.recolor(); b5Recolor(this); }
  idleMove(P, name, k, t) {
    const b = bump(k);
    if (name === 'wiggle') { P.aL.z += Math.sin(k * TAU * 3) * 0.35 * b; P.aR.z -= Math.sin(k * TAU * 3) * 0.35 * b; P.lz += Math.sin(k * TAU * 3 + 1) * 0.05 * b; P.face = 'happy'; return; }
    if (name === 'sway') { P.lz += Math.sin(k * TAU * 2) * 0.1 * b; P.hz += Math.sin(k * TAU * 2 + 0.7) * 0.1 * b; P.face = 'happy'; P.aL.x += 0.3 * b; P.aR.x += 0.3 * b; return; }
    super.idleMove(P, name, k, t);
  }
  celebratePose(P, k, t) { const j = Math.abs(Math.sin(k * Math.PI * 3)) * (1 - k * 0.45); P.y += j * 0.15; P.sq += j > 0.1 ? 0.06 : -0.08; P.aL.z += 2.2; P.aR.z += 2.2; P.aL.x += 0.5; P.aR.x += 0.5; P.aLf.z += Math.sin(t * 18) * 0.25; P.aRf.z -= Math.sin(t * 18) * 0.25; P.ry += k < 0.6 ? smooth(k / 0.6) * TAU : TAU; P.face = k < 0.5 ? 'laugh' : 'star'; }
  pose_run(P, t, age) { super.pose_run(P, t, age); P.aL.z -= 0.2; P.aR.z -= 0.2; }
  applySpecies(P, t, dt) {
    const ph = this.walkPhase, k = this.walkK;
    this.legs.forEach((l, i) => { const r = this.legRest[i], s = Math.sin(ph + i * Math.PI); l.rotation.set(r.x + s * 0.4 * k, r.y, r.z + Math.max(0, -s) * 0.15 * k); l.position.y = 0.245 + Math.max(0, s) * 0.03 * k; });
    // 触手轻轻摆（走起来、说话时摆得大一点，睡着时几乎不动）
    const st = this.state, calm = st === 'sleep' || st === 'off', amp = (calm ? 0.008 : st === 'error' ? 0.05 : 0.03 + k * 0.025) * P.x.motionScale;
    this.tents.forEach((tt, i) => tt.update(t, amp, 0, 0, 1 + k * 0.8));
  }
}

/* ───────── 四种的手臂参数 ───────── */
const B5_RIGS = {
  snail: { lie: { th: 1.4, pw: 0.5, pd: 0.36, ptilt: 0.35, pz: 0.15, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.6, hz: -0.25 },
    panic: { L: [1.9, 0, -0.3], R: [1.9, 0, -0.3], shL: [0, 0.08, 0.08], shR: [0, 0.08, 0.08] }, think: { L: [0.25, 0, 0], R: [1.9, 0, -0.5], shR: [0, 0.08, 0.08] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.45], shR: [0.06, 0.1, 0.06] } },
  elephant: { lie: { th: 1.4, pw: 0.5, pd: 0.36, ptilt: 0.35, hz: -0.25, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.5 },
    panic: { L: [1.9, 0, -0.35], R: [1.9, 0, -0.35], shL: [0, 0.08, 0.1], shR: [0, 0.08, 0.1] }, think: { L: [0.25, 0, 0], R: [1.9, 0, -0.5], shR: [0, 0.08, 0.1] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.45], shR: [0.06, 0.12, 0.08] } },
  octopus: { lie: { th: 1.25, pw: 0.56, pd: 0.4, ptilt: 0.35, pz: 0.12, armL: [0.9, 0, -0.2], armR: [0.5, 0, -0.5], droop: 0.4, hz: -0.2 },
    panic: { L: [2.6, 0, 0.3], R: [2.6, 0, 0.3], shL: [0, 0.06, 0.02], shR: [0, 0.06, 0.02] }, think: { L: [0.25, 0, 0], R: [2.1, 0, 0.1], shR: [0, 0.06, 0.02] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.5] } },
  alpaca: { lie: { th: 1.25, pw: 0.56, pd: 0.38, ptilt: 0.35, pz: 0.12, armL: [1.2, 0, -0.3], armR: [0.9, 0, -0.7], droop: 0.6, hz: -0.3 },
    panic: { L: [1.9, 0, -0.35], R: [1.9, 0, -0.35], shL: [0, 0.1, 0.06], shR: [0, 0.1, 0.06], hx: 0.1 }, think: { L: [0.25, 0, 0], R: [1.9, 0, -0.5], shR: [0, 0.1, 0.06] }, talk: { L: [0.2, 0, 0], R: [0.4, 0, 1.45], shR: [0.06, 0.12, 0.05] } },
};
Object.assign(RIGS, B5_RIGS);
Object.assign(CLASSES, { octopus: Octopus, snail: Snail, elephant: Elephant, alpaca: Alpaca });
Object.assign(FABRIC_GRADE, { octopus: { s: 0.78, l: -0.02 }, snail: { s: 0.68, l: -0.02 }, elephant: { s: 0.82, l: -0.03 }, alpaca: { h: -0.02, s: 0.78, l: -0.02 } });
}
