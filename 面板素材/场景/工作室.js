// 白宫 v4.2 · 工作室：白陶等轴测小屋（three.js）
// 布局（俯视，单位为米）：后墙 z=-4.5、左墙 x=-6，前面和右边切开；相机从右前上方正交俯视。
//   后墙：时钟 · 议题板 · 软木排队板 · 入口门；两盏乳白壁灯，门侧三根矮柱和布带沿排队站位展开。
//   中央：成员围坐圆桌，观众侧留用户席。键帽和双面笔记本随输入节拍更新，减少动态时保持一枚亮键。
//   正中：圆桌（主持人在自己的座位上被一束暖光点亮）。左墙：窗户、亚麻窗帘、书架、取书梯和三格分拣台。
//   前方：每位成员一块充电垫（额度，夜里在上面睡觉）    右前：档案柜（全部记录）
// 走路：占用网格 + A* + 拉直 + 圆角平滑，小家伙之间互相让路；计划变化并稳定 1.5 秒才出发，到了至少停 6 秒；
//       空闲时每只隔 60–90 秒才有一次看得出目的的走动（去书架拿书、给绿植浇水、看窗外）。
// 渲染：有东西在动时按显示器刷新率画，只剩呼吸时 30 帧，看不见时停；不再跟着鼠标晃动。挂载后先在后台并行编译着色器（compileAsync 的做法，另外防住了编译中途换成员释放材质的情况），编好再淡入，第一帧不卡。
// 主题：porcelain 白瓷 · night 夜航 · glass 琉璃（白蜡木、冰雾白墙）· obsidian 黑曜（石墨墙、暖木地板）。窗景取本地时间和 getState().weather。
// 标签：房间里不再常驻说明标签；鼠标指到议题板、文献库、排队墙、档案柜、充电垫上才浮出一枚小标签（键盘聚焦同样显示）。
//       同样的文字放在画布外一组读屏可见的 .hall3d-tag 里（议题板、档案柜可以直接按），成员各自在做什么也在那里。
// 镜头：全景固定；圆桌特写按画布比例和成员人数现算（frameCams），画框边缘不把议题板、桌子、充电垫、档案柜切成半截。
// 对外接口：window.CouncilHall.mount(host, getState, opts)
//   → {update, setDemo, isDemo, demoGo, demoNext, setCamera, camera, pause, setTheme, settle, setMembers, destroy, renderer, scene, critters}
//   调试 / 智能体用：debugState、debugBoard（议题板画面）、debugFrame、debugCams（两个特写的取景结果）、project（世界坐标 → 舞台像素）、view、navTest、navDebug、fx
//   update() 在演示时不拿真实状态盖掉演示；推进来的状态至少用满一个轮询周期（1 秒）。
//   getState() 里的 finished = [{id, state:'done'|'error', title}] 用来放近期结束反馈（每个结果版本一次）；没有时按 jobs 的变化自己判断。
import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { CSS2DRenderer, CSS2DObject } from 'three/addons/renderers/CSS2DRenderer.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { GTAOPass } from 'three/addons/postprocessing/GTAOPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import * as Critters from './小家伙.js';
import * as RM from './房间-材质.js';
import { createTalkLines, createPaperTransfers, labelPosition } from './对话线.js';
import '../语言/工作室.js';
// 动效令牌：全站共用 面板素材/动效.js（window.Motion），时长和曲线都从那里取。页面没先加载它时这里补加载一次；万一拿不到，用同值保底（只为不崩）
if (!window.Motion) { try { await import('../动效.js'); } catch (e) { /* 用下面的保底 */ } }
const Motion = window.Motion || { dur: { instant: 80, fast: 150, base: 240, slow: 380, deliberate: 560 }, stagger: { cap: 240 }, staggerDelay: (i, s, c = 240) => Math.min(Math.max(0, i) * s, c),
  ease: Object.fromEntries(['standard', 'emphasized', 'decelerate', 'accelerate', 'snappy', 'gentle'].map((k) => [k, (x) => { x = Math.min(1, Math.max(0, x)); return x * x * (3 - 2 * x); }])),
  damp: (rate, dt) => 1 - Math.exp(-rate * Math.max(0, dt)), get reduced() { return matchMedia('(prefers-reduced-motion: reduce)').matches; }, onReducedChange() { return () => {}; } };

const createCritter = Critters.createCritter;
const HAS_WALK = Array.isArray(Critters.STATES) && Critters.STATES.includes('walk');
const FX_LAYER = Critters.FX_LAYER ?? 1;
const TAU = Math.PI * 2;
const lerp = THREE.MathUtils.lerp, clamp = THREE.MathUtils.clamp;
const damp = (a, b, k, dt) => lerp(a, b, 1 - Math.exp(-k * dt));
const smooth01 = (x) => { x = clamp(x, 0, 1); return x * x * (3 - 2 * x); };
const angDiff = (a, b) => ((b - a + Math.PI) % TAU + TAU) % TAU - Math.PI;
function hash(s) { let h = 2166136261; for (const ch of String(s)) { h ^= ch.codePointAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }
function rng(seed) { let s = (seed >>> 0) || 1; return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; }; }
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/* ───────── 共享模块（成员 / 配色 / 语言）：没加载时用内置的同款数值 ───────── */
const KNOWN = { claude: ['Claude', 'crab', 0], codex: ['Codex', 'jellyfish', 1], antigravity: ['Antigravity', 'rabbit', 2], deepseek: ['DeepSeek', 'whale', 3], qwen: ['Qwen', 'meerkat', 4], kimi: ['Kimi', 'owl', 5], grok: ['Grok', 'fox', 6], mistral: ['Mistral', 'cat', 7], cursor: ['Cursor', 'mouse', 8], copilot: ['Copilot', 'octopus', 9], glm: ['GLM', 'elephant', 10], doubao: ['Doubao', 'hamster', 11], minimax: ['MiniMax', 'snail', 12], hunyuan: ['Hunyuan', 'penguin', 13], ernie: ['ERNIE', 'bear', 14], llama: ['Llama', 'alpaca', 15], opencode: ['OpenCode', 'beaver', 16] };
const CLAY = { light: ['#c55c43', '#4c7dd9', '#2faf96', '#835cbe', '#819f47', '#2594b3', '#c6952c', '#d06091'], dark: ['#d3694d', '#5483dd', '#28aa91', '#9470cd', '#76923f', '#1794b5', '#ba8b25', '#cc6490'] };
const STATUS = { good: '#22a06b', warning: '#d99a1e', serious: '#e0763c', critical: '#d8432f' };
const Mem = {
  ids: () => (window.Members ? window.Members.ids() : ['claude', 'codex', 'antigravity']),
  get: (id) => (window.Members && window.Members.get(id)) || null,
  canon: (id) => { const m = Mem.get(id); return m ? m.id : String(id || ''); },
  name: (id) => { const m = Mem.get(id); return m ? m.name : (KNOWN[id] || [id])[0]; },
  species: (id) => { const m = Mem.get(id); return (m && m.species) || (KNOWN[id] || [])[1] || 'cat'; },
  extra: (n) => (window.Members && window.Members.demoExtra ? window.Members.demoExtra(n) : ['deepseek', 'qwen', 'kimi', 'grok', 'mistral'].slice(0, n)),
};
function hexRgb(h) { h = String(h || '').replace('#', ''); if (h.length === 3) h = h.split('').map((c) => c + c).join(''); const n = parseInt(h, 16) || 0; return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
const Pal = {
  agent: (id) => { if (window.Palette) return window.Palette.agent(id); const f = KNOWN[id]; return f ? CLAY[themeDark ? 'dark' : 'light'][f[2]] : '#a1a6b4'; },
  group: () => (window.Palette ? window.Palette.group() : (themeDark ? '#c9d0e6' : '#3d4458')),
  status: (k) => (window.Palette && window.Palette.status ? window.Palette.status(k) : STATUS[k] || STATUS.warning),
  rgba: (h, a) => { const [r, g, b] = hexRgb(h); return `rgba(${r},${g},${b},${a})`; },
  mix: (a, b, t) => { const A = hexRgb(a), B = hexRgb(b); return '#' + A.map((v, i) => Math.round(v + (B[i] - v) * t).toString(16).padStart(2, '0')).join(''); },
};
let themeDark = false;
let dictAdded = false;
function curLang() { if (window.I18N) return window.I18N.lang; try { return localStorage.getItem('council.lang') || 'zh'; } catch (e) { return 'zh'; } }
function tr(key, vars) {
  const I = window.I18N, D = window.__STUDIO_I18N;
  if (I) { if (!dictAdded && D && !I.has(key)) { I.add(D); dictAdded = true; } return I.t(key, vars); }
  const lang = curLang(), s = D ? ((D[lang] && D[lang][key]) ?? (D.zh && D.zh[key])) : null;
  return s == null ? key : String(s).replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] != null ? vars[k] : m));
}
/* 带数量的词条：英文里正好 1 时用 key.one（1 council / 1 record），其余照常 */
function trn(key, n, vars) {
  const v = Object.assign({ n }, vars);
  if (curLang() === 'en' && +n === 1) { const one = tr(key + '.one', v); if (one !== key + '.one') return one; }
  return tr(key, v);
}
/* 快捷键 1 / 2 切镜头：带着 Ctrl / Meta / Alt 的是浏览器和系统的快捷键（Ctrl+2 切标签页），不抢；输入框、对话框、设置抽屉开着（#app 惰性）时也不响应。返回要切到的镜头，否则 null */
function cameraKey(ev, host) {
  if (!host.isConnected || ev.ctrlKey || ev.metaKey || ev.altKey || ev.isComposing) return null;
  const el = ev.target;
  if (el && el.closest && el.closest('input,textarea,select,[contenteditable]')) return null;
  if (host.closest('[inert]')) return null;
  return ev.key === '1' ? 'full' : ev.key === '2' ? 'seats' : null;
}
// 字体：和面板一致——拉丁字母用 Segoe UI Variable；中文 思源黑体 → 阿里巴巴普惠体 → 微软雅黑 UI；
// 韩文 KoPub World 돋움（面板用 @font-face 注册成 "KoPubWorld Dotum Web"，只接管韩文字符；独立工作室也只加载本机字体 StudioKo）
let koFont = 0;
function ensureKoFont(onload) {
  if (koFont || !window.FontFace || !document.fonts) return; koFont = 1;
  const range = 'U+1100-11FF,U+3130-318F,U+AC00-D7A3';
  const faces = [['100 349', 'Light'], ['350 549', 'Medium'], ['550 1000', 'Bold']].map(([w, f]) => new FontFace('StudioKo', `local("KoPubWorldDotum ${f}"), local("KoPubWorldDotum${f}")`, { weight: w, unicodeRange: range }));
  const jobs = faces.map((f) => f.load().then((ff) => { document.fonts.add(ff); }).catch(() => {}));
  // 画布主动检查本机已装的韩文字体
  for (const w of [300, 500, 700]) jobs.push(document.fonts.load(`${w} 24px "KoPubWorld Dotum Web"`, '한글').catch(() => {}));
  Promise.all(jobs).then(() => { koFont = 2; if (onload) onload(); });
}
const LATIN = '"Segoe UI Variable Display","Segoe UI Variable Text","Segoe UI"';
const ZH = '"Noto Sans SC","Source Han Sans SC","Alibaba PuHuiTi 3.0","Alibaba PuHuiTi","Microsoft YaHei UI","Microsoft YaHei"';
const KO = '"KoPubWorld Dotum Web","StudioKo","Noto Sans KR","Malgun Gothic"';
// 画到画布上的文字里有韩文时才加载本机韩文字体（和面板一样按需加载）
const HANGUL = /[ᄀ-ᇿ㄰-㆏가-힣]/;
let koRedraw = null;
function koCheck(text) { if (!koFont && HANGUL.test(String(text || ''))) ensureKoFont(() => koRedraw && koRedraw()); }
function stack() { return curLang() === 'ko' ? `${LATIN},${KO},${ZH},sans-serif` : `${LATIN},"KoPubWorld Dotum Web","StudioKo",${ZH},"Noto Sans KR","Malgun Gothic",sans-serif`; }
const F = (w, px) => `${w} ${px}px ${stack()}`;

/* ───────── 布局常量 ───────── */
const ROOM = { x0: -6, x1: 6, z0: -4.5, z1: 4.5, wallH: 3.0, wallT: 0.3, slab: 0.38 };
const AZ = Math.PI / 5;
const DESK = { x: -0.94, z: -0.72, h: 0.42 };            // v4.5：圆桌居中——书架前沿（-5.56）和排队地毯左沿（3.69）的正中间
const RUG_N = 4.6, RUG_MARGIN = 0.2, RUG_CHAIR_R = 0.43;     // 地毯超椭圆的指数、椅子四周的余量、椅子占地半径（椅壳外径 0.40 + 一点点）
const SLEEP_YAW_TIGHT = 1.25;                              // 垫子间距紧时睡姿的朝向（弧度）：身子基本沿前后方向，脸朝画面右前方
const CHAIR_CUSHION_BASE = 0.0675;                          // 坐垫底面的高度（压扁时的基准）
const RUG_TOP = 0.0285;                                  // 地毯上表面的高度：椅脚、光池、桌脚都以它为准
const SHELF = { x1: ROOM.x0 + 0.44, z0: 0.45, z1: 3.45, h: 2.25 };   // 书架背板紧贴墙面（v4.4 起不再留 5 厘米的缝）
const LADDER = { x: -5.07, z: 1.05, w: 0.46, h: 1.6 };               // 梯顶刚好靠在书架前沿上
// 第 i 级横档（i = 0 是地面）：梯子向书架方向倾斜 16°，和 Room 里画梯子用的是同一组数
const LADDER_TILT = Math.PI * 16 / 180, LADDER_STEPS = 6, LADDER_STOP = 4;   // LADDER_STOP：取书时爬到第几级
function ladderRung(i) { const y = i * LADDER.h / LADDER_STEPS; return { x: LADDER.x - y * Math.tan(LADDER_TILT), y, z: LADDER.z }; }
const SORT = { x: -5.0, z: 3.42, w: 1.08, d: 0.5, h: 0.5 };   // v4.5：文件分拣架，和充电垫、档案柜站在同一条线（z = PADS.z）
const SORT_KEYS = ['verified', 'doubtful', 'missing'];
const WIN = { z0: -3.5, z1: -1.1, y0: 0.95, y1: 2.5 };
const BOARD = { x: DESK.x, y: 1.70, w: 3.84, h: 2.16 };   // 16:9，上沿 2.78 米不变，下沿离地 0.62 米；贴图 1536×864
const CLOCK = { x: -4.85, y: 1.85 };
const SCONCE = { dx: 2.85, y: 2.24 };                      // 两盏壁灯以议题板为中心左右对称
const CORK = { x: 4.12, y: 1.66, w: 1.12, h: 1.02 };      // 排队墙：后墙右侧，紧挨门
const DOOR = { x: 5.34, w: 0.94, h: 2.25 };
const ARCH = { x: 3.5, z: 3.42, w: 1.4, d: 0.6, h: 0.78 };   // v4.5：前排一条线的右端
const PLANT_B = { x: -5.2, z: -4.07 }, PLANT_S = { x: 5.42, z: 1.55 };
const PADS = { z: 3.42, xc: DESK.x, span: 6.4 };
const QUEUE = { x: 4.12, z0: -3.52, step: 0.84, n: 6 };   // 排队：从软木板前往前排成一列
// 全景镜头固定；圆桌特写的目标点和缩放在 mount 里按画布比例和成员人数现算（frameCams），这里只是挂载前的初值
export const CAMS = {
  full: { target: [0.1, 0.7, -0.2], zoom: 1.0 },
  seats: { target: [DESK.x, 0.7, DESK.z], zoom: 2.2 },
};

/* ───────── 房间材质、照明、屏幕与桌牌的主题令牌 ───────── */
const SHARED = {
  rim: '#E6EEFF', rimI: 0, rimPos: [4.5, 6, -10], moon: '#A8B9FF', moonPatchColor: '#9DB6FF', patchSoft: false, sunNight: '#AFC0F2',
  boardDark: false, boardShadow: null, boardCard: '#FFFFFF', boardCardsBg: null, gold: '#C2911A', goldSoft: 'rgba(214,166,46,0.16)',
  lidBg: '#121624', lidTab: '#1C2234', lidTabOn: '#2D3653', lidInk: '#E6EBF9', lidInk2: '#8A93AF', lidCode: '205,214,240', lidMore: '#C9D2EE',
  plateBg: '#FFFFFF', plateInk: '#1D2235', plateEm: 0, awayBg: '#FFFFFF', awayInk: '#8A90A6', noteEm: 0, mailPaper: '#EDE4D5', mailEm: 0,
  clockFace: '#FFFFFF', clockTick: '#2B3042', clockHand: '#1F2436', clockEm: 0.12,
  porthole: '#E8EEF7', padTrack: '#E3E0DA', padTrackO: 0.9, padNone: '#C4BFB6', padGlow: 0, monGlow: 0, floorPool: 0, mat: '#CDBFA9', shade: '#FFFFFF', shine: 0.6,
  // 档案柜顶上那摞文件夹：黄封面 · 白纸 · 蓝封面
  fileA: '#F2C14E', fileB: '#E8E3D8', fileC: '#BFD7F5',
  // v4.4 材质令牌：踢脚线、黄铜（排队立柱和扣件）、天鹅绒绳、灰泥颗粒强度、琉璃专用的微水泥地板、叶面白霜
  shelfColor: '#FFCB8A', shelfStrip: '#FFF1D6', shelfI: 1.0, shelfPool: 0.34,   // 书架的层板灯：书脊上的光 / 灯带本身 / 亮度 / 地上的光斑
  warmColor: '#FFC784', warmI: 0.14,   // v4.5 冷暖光比：吊灯在地毯上的暖光圈（颜色 / 强度）
  skirt: '#F1ECE2', brass: '#C9A24E', brassR: 0.38, brassM: 0.7, rope: '#8C2D3B', plaster: 1, floorSoft: false, frost: 0, hostFabric: '#E9C877',
};
const THEMES = {
  porcelain: { ...SHARED,
    floor: '#E7CFB6', slab: '#D7C4AE', slabSide: '#D7C4AE', wall: '#FAF7F1', wallSide: '#F8F3EB', wallTop: '#FFFFFF', wallOut: '#E6E2DA', rug: '#CFC8B3', rugEdge: '#B5AB92', chair: '#C6BCA4',
    wood: '#D6BC96', woodDark: '#B99A70', white: '#FDFCFA', metal: '#C3C7D0', ink: '#2B3042', curtain: '#EFE6D6', cork: '#D8BC90', kb: '#2B3042',
    leaf: '#7FA77A', leaf2: '#94B98B', pot: '#E9E2D6', pot2: '#D9C4A8', shelfBack: '#E6E2DA',
    sun: '#FFF0DC', sunI: 2.3, fill: '#EAF0FF', fillI: 0.36, hemiSky: '#E8EEFF', hemiGround: '#D9CFC0', hemiI: 0.5, env: 0.42,
    boardOn: '#FFFFFF', boardOff: '#E8E5DF', ink1: '#171C2E', ink2: '#5F667E', ink3: '#9AA0B4', offInk: [23, 28, 46], boardEm: 0.3, boardEmOff: 0.04,
    glow: '#FFF1D8', glowI: 0.2, boardLight: 0.35, spot: '#FFE4B8', spotI: 7, coneI: 0.24, dustI: 0.9, poolI: 0.6, lampPool: 0.55, lampI: 1.0,
    coneColor: '#FFC15C', coneAdd: false, dustColor: '#D9962E', poolColor: '#FFC56A', shelfStrip: '#FFC266', shelfI: 1.15, shelfPool: 0.5,
    patch: 0.42, moonPatch: 0.0, dark: false, sky: 'day',
  },
  night: { ...SHARED,
    floor: '#594A43', slab: '#303241', slabSide: '#383A49', wall: '#2F3D55', wallSide: '#38465E', wallTop: '#556780', wallOut: '#262D3B', rug: '#34445C', rugEdge: '#4C5F7B', chair: '#526074',
    wood: '#A78966', woodDark: '#795F4B', white: '#8892A4', metal: '#9CA9BD', ink: '#1D2338', curtain: '#82899B', cork: '#A48A69', kb: '#252A38',
    leaf: '#67937A', leaf2: '#7AA48B', pot: '#949AB4', pot2: '#93867F', shelfBack: '#3C4658',
    sun: '#DAE3FA', sunI: 1.35, fill: '#C8D4EF', fillI: 0.46, hemiSky: '#CFDAEF', hemiGround: '#918577', hemiI: 0.64, env: 0.46,
    rim: '#C9DEFF', rimI: 0.88, rimPos: [-6, 5, -3],
    boardOn: '#F1F4FB', boardOff: '#222940', ink1: '#141A2E', ink2: '#4D5571', ink3: '#8C93AA', offInk: [214, 222, 248], boardEm: 0.78, boardEmOff: 0.1, boardCardsBg: '#E7EBF5',
    glow: '#D3DEFF', glowI: 0.42, boardLight: 1.8, spot: '#FFE2B4', spotI: 9, coneI: 0.3, dustI: 1.0, poolI: 0.7, lampPool: 1.4, lampI: 1.0,
    coneColor: '#FFE2B4', coneAdd: true, dustColor: '#FFEBCB', poolColor: '#FFE0AE', porthole: '#9FB0E6', padNone: '#5F6884',
    mailPaper: '#E8ECF4', mailEm: 0.06, mat: '#8B8892', skirt: '#262F44', brass: '#B8864B', brassR: 0.45, brassM: 0.6, rope: '#8C3F35', hostFabric: '#E1BE72',
    patch: 0.0, moonPatch: 0.5, dark: true, sky: 'night',
  },
  glass: { ...SHARED,
    floor: '#DAD3C6', slab: '#AAB5C1', slabSide: '#9FAAB7', wall: '#E7ECF1', wallSide: '#E1E7ED', wallTop: '#F3F6F9', wallOut: '#C9D3DE', rug: '#EDF1F4', rugEdge: '#CBD5DE', chair: '#B4C2CF',
    wood: '#CBBCA9', woodDark: '#A99A87', white: '#E7EBEF', metal: '#BDC5CC', ink: '#1B2840', curtain: '#DCE3E9', cork: '#D0BDA2', kb: '#2B3042',
    leaf: '#7D9E8E', leaf2: '#8FAE9F', pot: '#C9D1D8', pot2: '#C9D1D8', shelfBack: '#CCD5DF', mat: '#B9C5D1',
    skirt: '#F6F8FA', brass: '#BDC5CC', brassR: 0.58, brassM: 0.42, rope: '#8D9FAD', plaster: 0.7, floorSoft: true, frost: 0.15, hostFabric: '#D9C08A',
    sun: '#FFF6EA', sunI: 1.5, fill: '#DCEBFF', fillI: 0.28, hemiSky: '#E4EDF8', hemiGround: '#C3CEDB', hemiI: 0.46, env: 0.36,
    rim: '#EBF4FF', rimI: 0.45, rimPos: [-10, 4, -2],
    boardOn: '#FFFFFF', boardOff: '#E5ECF6', ink1: '#0F1726', ink2: '#4A5873', ink3: '#8795AE', offInk: [15, 23, 38], boardEm: 0.28, boardEmOff: 0.05, boardCardsBg: '#EEF3FA', padNone: '#B4C2D6', padTrack: '#D5DFEC', padGlow: 0.10,
    glow: '#EBF4FF', glowI: 0.24, boardLight: 0.3, spot: '#FFEAC8', spotI: 6.5, coneI: 0.24, dustI: 0.7, poolI: 0.55, lampPool: 0.4, lampI: 1.0,
    coneColor: '#9CC0F8', coneAdd: false, dustColor: '#9AB2CE', poolColor: '#FFE2B8', shelfStrip: '#FFC97A', shelfI: 1.15, shelfPool: 0.55,
    mailPaper: '#E2E8F0',
    patch: 0.36, moonPatch: 0.14, dark: false, sky: 'day',
  },
  // 黑曜：用中性漫射光分开石墨灰的大面，暖光集中在壁灯、吊灯和主持人的座位附近。
  obsidian: { ...SHARED,
    floor: '#795B43', slab: '#49413D', slabSide: '#504740', wall: '#32353A', wallSide: '#373A3F', wallTop: '#53565B', wallOut: '#292B30', rug: '#524C46', rugEdge: '#665D54', chair: '#5B4F46',
    wood: '#B68B60', woodDark: '#836345', white: '#79736C', metal: '#928679', ink: '#282726', curtain: '#9D8B78', cork: '#AB8057', kb: '#1A1B20',
    leaf: '#59745E', leaf2: '#78906D', pot: '#928273', pot2: '#887668', shelfBack: '#3A3530',
    sun: '#FFFAF5', sunI: 1.16, fill: '#E4EBF6', fillI: 0.36, hemiSky: '#DCE4F0', warmI: 0.12, hemiGround: '#B3B0AC', hemiI: 0.62, env: 0.34,
    rim: '#F3EFEB', rimI: 1.45, rimPos: [-10, 4, -2], moon: '#DCDDE1', moonPatchColor: '#DADDE4', patchSoft: true, sunNight: '#F5F3EF', shine: 0.16,
    gold: '#E2BC5C', goldSoft: 'rgba(226,188,92,0.14)', padNone: '#5E5E62', fileA: '#5A4A2A', fileB: '#3A3A40', fileC: '#34405A',
    boardDark: true, boardOn: '#16171C', boardOff: '#0F0F12', ink1: '#F2EFE9', ink2: '#B3B2AF', ink3: '#7B7C82', offInk: [214, 215, 220], boardEm: 1.0, boardEmOff: 0.5,
    boardCard: '#202126', boardCardsBg: '#111215', boardShadow: 'rgba(0,0,0,0.55)',
    lidBg: '#131316', lidTab: '#1D1E22', lidTabOn: '#2C2D33', lidInk: '#EDEDEF', lidInk2: '#8C8E96', lidCode: '222,223,228', lidMore: '#D6D7DC',
    plateBg: '#1B1B1F', plateInk: '#ECEAE6', plateEm: 0.6, awayBg: '#232327', awayInk: '#9C9EA5', noteEm: 0.32,
    clockFace: '#1B1B1F', clockTick: '#C9CBD1', clockHand: '#E6E6E9', clockEm: 0.45,
    glow: '#E4E9FF', glowI: 0.16, boardLight: 1.1, spot: '#FFE6C4', spotI: 15, coneI: 0.36, dustI: 1.15, poolI: 0.85, lampPool: 1.6, lampI: 1.0,
    coneColor: '#FFE3BC', coneAdd: true, dustColor: '#FFEBD2', poolColor: '#FFDDB2', porthole: '#7F8796',
    padTrack: '#505157', padTrackO: 1, padGlow: 0.26, monGlow: 0.42, floorPool: 0.17, mat: '#595453', shade: '#98704D',
    mailPaper: '#E9E4DA', mailEm: 0.1, skirt: '#25272B', brass: '#C59B5F', brassR: 0.4, brassM: 0.6, rope: '#9E4B3B', hostFabric: '#D9B36A',
    patch: 0.0, moonPatch: 0.14, dark: true, sky: 'obsidian',
  },
};
export { THEMES };

/* ───────── 画布小工具 ───────── */
function canvasTex(w, h, draw) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d'); if (draw) draw(g, w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  t.userData = { canvas: c, ctx: g };
  return t;
}
function radialTex(stops, size = 128) { return canvasTex(size, size, (g, w) => { const gr = g.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2); for (const [o, c] of stops) gr.addColorStop(o, c); g.fillStyle = gr; g.fillRect(0, 0, w, w); }); }
function roundRect(g, x, y, w, h, r) { if (!(w > 0 && h > 0)) { if (window.__dbgRR) console.warn('roundRect', w, h, new Error().stack); w = Math.max(w, 0.01); h = Math.max(h, 0.01); } r = Math.max(0, Math.min(r, w / 2, h / 2)); g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
function dot(g, x, y, r, c) { g.fillStyle = c; g.beginPath(); g.arc(x, y, r, 0, TAU); g.fill(); }
function fitText(g, text, maxW) { text = String(text ?? ''); if (g.measureText(text).width <= maxW) return text; while (text.length > 1 && g.measureText(text + '…').width > maxW) text = text.slice(0, -1); return text.trimEnd() + '…'; }
// 换行：词由 wordTokens 切出（有词典按词，没有就汉字/假名逐字、英文韩文按词）；超出行数时最后一行加省略号
const WRAP_RE = /[　-〿぀-ヿ㐀-鿿＀-￯]|[^\s　-〿぀-ヿ㐀-鿿＀-￯]+\s*|\s+/g;
// 行首禁则：问号、句号、逗号、右括号这类标点不单独起一行，挂在上一行行尾（允许略微超出一点）
const NO_START = /^[，。、；：？！）」』】》〉”’…—,.;:?!)\]}%]/;
function wrapGreedy(g, toks, maxW, maxLines) {
  const lines = []; let cur = '';
  const last = (rest) => { const fit = fitHang(g, rest, maxW); lines.push(fit); return { lines, cut: fit !== rest }; };
  for (let i = 0; i < toks.length; i++) {
    const tk = toks[i], next = cur + tk, w = g.measureText(next.trimEnd()).width;
    if (!cur.trim() || w <= maxW || (NO_START.test(tk) && w <= maxW + g.measureText('？').width)) { cur = next; continue; }
    lines.push(cur.trimEnd()); cur = tk.trimStart();
    if (lines.length === maxLines - 1) return last((cur + toks.slice(i + 1).join('')).trim());
  }
  return cur.trim() ? last(cur.trim()) : { lines, cut: false };
}
// 平衡换行（同 CSS text-wrap: balance 的意思）：先按最宽排出要几行；要两行以上、又不用截断时，在所有能断开的位置里挑一组
// "各行宽度最接近、而且尽量断在标点和英文词之间"的断点（动态规划），不会出现第二行只挂一个词（「…logic of the / discussion」），
// 也尽量不把一个汉语词拆开（「数 / 字贸易」）；放不下要截断时照常按最宽排
const CJK1 = /[　-〿぀-ヿ㐀-鿿＀-￯]/, PUNCT_END = /[，。、；：？！）」』】》〉”’…—,.;:?!)\]}·]$/;
// 切词：有 Intl.Segmenter（Edge 都有）就按词典切中文（「数字 / 贸易 / 还是」），英文、韩文按空格；空格挂在前一个词后面。没有就退回逐字切
const SEGMENTER = typeof Intl !== 'undefined' && Intl.Segmenter ? new Intl.Segmenter('zh', { granularity: 'word' }) : null;
function wordTokens(text) {
  if (!SEGMENTER) return text.match(WRAP_RE) || [];
  const out = [];
  for (const { segment } of SEGMENTER.segment(text)) { if (/^\s+$/.test(segment) && out.length) out[out.length - 1] += segment; else out.push(segment); }
  return out;
}
// 一个词比整行还宽（长文件名、哈希、网址）：先在 _ - . / 后面断，一段还放不下就在放得下的地方断，字不会画到板子外面
function fitTokens(g, toks, maxW) {
  const wide = (s) => g.measureText(s.trimEnd()).width > maxW;
  return toks.flatMap((tk) => !wide(tk) ? [tk] : (tk.match(/[^_\-./\\]+[_\-./\\]*\s*|[_\-./\\]+/g) || [tk]).flatMap((part) => {
    if (!wide(part)) return [part];
    const out = []; let cur = '';
    for (const ch of part) if (cur && wide(cur + ch)) { out.push(cur); cur = ch; } else cur += ch;
    return cur ? [...out, cur] : out;
  }));
}
// 断点的罚分（乘以 pen）：标点后面 0；词与词之间 0.45；挨着单字（词典不认识的词多半被切成单字，比如「选|题」）或「第 7 周」这种数字连汉字 1
function breakPenalty(prev, next) {
  const a = prev.trimEnd(), b = next.trimStart(), single = (s) => s.length === 1 && CJK1.test(s);
  if (PUNCT_END.test(a)) return 0;
  if ((/\d$/.test(a) && CJK1.test(b.charAt(0))) || (CJK1.test(a.slice(-1)) && /^\d/.test(b))) return 1;
  if (/\s$/.test(prev)) return 0.45;
  if (single(a) || single(b)) return 1;
  return 0.45;
}
const wrapMemo = new Map();
function wrapText(g, text, maxW, maxLines = 2) {
  const key = g.font + '|' + maxW + '|' + maxLines + '|' + text;
  if (wrapMemo.has(key)) return wrapMemo.get(key);
  const toks = fitTokens(g, wordTokens(String(text ?? '')), maxW);
  const first = wrapGreedy(g, toks, maxW, maxLines);
  let lines = first.lines;
  if (!first.cut && lines.length >= 2) {
    const N = toks.length, n = lines.length, wc = new Map();
    const width = (i, j) => { const k = i * 4096 + j; if (!wc.has(k)) { let s = toks.slice(i, j).join('').trim(), w = g.measureText(s).width; while (s && NO_START.test(s.slice(-1)) && w > maxW) { s = s.slice(0, -1); w = g.measureText(s).width; } wc.set(k, w); } return wc.get(k); };
    const target = width(0, N) / n, pen = (0.3 * maxW) ** 2, canStart = (i) => i === 0 || (!/^\s+$/.test(toks[i]) && !NO_START.test(toks[i]));
    // best[j][i]：前 i 个词排成 j 行的最小代价；代价 = 各行宽度离平均宽度的平方和 + 断点罚分（breakPenalty × pen）
    const best = Array.from({ length: n + 1 }, () => new Float64Array(N + 1).fill(Infinity)), from = Array.from({ length: n + 1 }, () => new Int32Array(N + 1).fill(-1));
    best[0][0] = 0;
    for (let j = 1; j <= n; j++) for (let i = 1; i <= N; i++) for (let s = j - 1; s < i; s++) {
      if (best[j - 1][s] === Infinity || !canStart(s)) continue;
      const w = width(s, i); if (w > maxW || !toks.slice(s, i).join('').trim()) continue;
      const c = best[j - 1][s] + (w - target) ** 2 + (s > 0 ? breakPenalty(toks[s - 1], toks[s]) * pen : 0);
      if (c < best[j][i]) { best[j][i] = c; from[j][i] = s; }
    }
    if (best[n][N] < Infinity) { const out = []; for (let j = n, i = N; j > 0; j--) { const s = from[j][i]; out.unshift(toks.slice(s, i).join('').trim()); i = s; } lines = out; }
  }
  if (wrapMemo.size > 200) wrapMemo.delete(wrapMemo.keys().next().value);
  wrapMemo.set(key, lines);
  return lines;
}
// 和 fitText 一样，只是行尾挂着的标点（上面禁则挂上去的）不算超宽，不会因为一个问号就把整行截成省略号
function fitHang(g, text, maxW) { let k = text.length; while (k > 1 && text.length - k < 2 && NO_START.test(text.slice(k - 1, k))) k--; return g.measureText(text.slice(0, k)).width <= maxW ? text : fitText(g, text, maxW); }
function hourOf(st) {
  if (st && st.hourOverride != null) return st.hourOverride;
  const date = new Date(st?.now || Date.now());
  return date.getHours() + date.getMinutes() / 60;
}
function mmss(ms) { const s = Math.max(0, Math.round(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = s % 60; return h ? `${h}:${String(m).padStart(2, '0')}:${String(x).padStart(2, '0')}` : `${m}:${String(x).padStart(2, '0')}`; }

/* ───────── 材质库：同一种材质全屋共用，换主题时一起换色 ───────── */
const FROST_WHITE = new THREE.Color('#E2E7EC');
const WHITE_C = new THREE.Color('#ffffff');
const ZERO_M =new THREE.Matrix4().makeScale(0, 0, 0);
class MatBank {
  constructor(T) { this.m = {}; this.T = T; }
  get(key, token, opts = {}) {
    if (!this.m[key]) {
      const { frost, metal, ...rest } = opts;   // frost：叶面白霜（琉璃）；metal：true 时粗糙度 / 金属度跟主题的黄铜令牌走
      const mat = new THREE.MeshStandardMaterial({ roughness: 0.9, metalness: 0, ...rest });
      mat.userData.token = token; mat.userData.bank = true; mat.userData.frost = !!frost; mat.userData.metal = !!metal;
      this.applyFinish(mat); this.m[key] = mat;
    }
    return this.m[key];
  }
  applyFinish(mat) {
    const token = mat.userData.token;
    if (token) mat.color.set(this.T[token]);
    if (mat.userData.frost && this.T.frost) { mat.color.lerp(FROST_WHITE, this.T.frost); mat.roughness = 0.84; }
    if (mat.userData.metal) { mat.roughness = this.T.brassR; mat.metalness = this.T.brassM; }

  }
  setTheme(T) { this.T = T; for (const mat of Object.values(this.m)) this.applyFinish(mat); }
  dispose() { for (const mat of Object.values(this.m)) mat.dispose(); }
}

/* ───────── 建造工具：同材质的静态网格最后合并 ───────── */
class Builder {
  constructor(bank) { this.bank = bank; this.group = new THREE.Group(); this.owned = []; this.obstacles = []; }
  m(key, token, opts) { return this.bank.get(key, token, opts); }
  own(x) { this.owned.push(x); return x; }
  add(mesh, o = {}) {
    mesh.castShadow = o.cast !== false; mesh.receiveShadow = o.receive !== false;
    if (o.dynamic) mesh.userData.dynamic = true;
    if (!mesh.parent) (o.parent || this.group).add(mesh);
    return mesh;
  }
  box(w, h, d, mat, x, y, z, o = {}) {
    const geo = o.r ? new RoundedBoxGeometry(w, h, d, o.seg || 3, o.r) : new THREE.BoxGeometry(w, h, d);
    const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z);
    if (o.ry) m.rotation.y = o.ry; if (o.rx) m.rotation.x = o.rx; if (o.rz) m.rotation.z = o.rz;
    (o.parent || this.group).add(m);
    return this.add(m, o);
  }
  rect(x, z, w, d) { this.obstacles.push({ x, z, hw: w / 2, hd: d / 2 }); }
  circle(x, z, r) { this.obstacles.push({ x, z, r }); }
  finalize() {
    this.group.updateMatrixWorld(true);
    // 同一种材质、不会动的家具合并成一个网格：一帧的绘制次数从几百降到几十
    const groups = new Map();
    this.group.traverse((o) => {
      if (!o.isMesh || o.isInstancedMesh || o.userData.dynamic) return;
      if (Array.isArray(o.material)) {
        // 墙和地台的六面重复使用同一批材质，把相同面的索引连起来，保留各面的颜色、粗糙度和法线。
        const geo = o.geometry, indices = geo.index?.array, byMaterial = new Map();
        for (const part of geo.groups) {
          const mat = o.material[part.materialIndex];
          if (!byMaterial.has(mat)) byMaterial.set(mat, []);
          const list = byMaterial.get(mat);
          for (let i = part.start; i < part.start + part.count; i++) list.push(indices ? indices[i] : i);
        }
        if (byMaterial.size && byMaterial.size < geo.groups.length) {
          geo.clearGroups(); const sorted = [];
          for (const [mat, list] of byMaterial) { geo.addGroup(sorted.length, list.length, o.material.indexOf(mat)); sorted.push(...list); }
          geo.setIndex(sorted);
        }
        return;
      }
      if (!o.material.userData.bank) return;
      const key = o.material.uuid + (o.castShadow ? 'c' : '') + (o.receiveShadow ? 'r' : '');
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(o);
    });
    for (const list of groups.values()) {
      if (list.length < 2) continue;
      const norm = (o) => { const g = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry.clone(); for (const k of Object.keys(g.attributes)) if (!['position', 'normal', 'uv'].includes(k)) g.deleteAttribute(k); if (!g.attributes.uv || !g.attributes.normal) return null; g.morphAttributes = {}; return g.applyMatrix4(o.matrixWorld); };
      const geos = list.map(norm);
      let merged = null;
      if (geos.every(Boolean)) { try { merged = mergeGeometries(geos, false); } catch (e) { merged = null; } }
      geos.forEach((g) => g && g.dispose());
      if (!merged) continue;
      const m = new THREE.Mesh(merged, list[0].material); m.castShadow = list[0].castShadow; m.receiveShadow = list[0].receiveShadow;
      this.group.add(m);
      for (const o of list) { o.parent.remove(o); o.geometry.dispose(); }
    }
  }
  dispose() {
    const resources = new Set(this.owned);
    this.group.traverse((o) => { if (o.geometry && !o.isSprite) resources.add(o.geometry); if (o.isInstancedMesh) resources.add(o); });
    for (const x of resources) x?.dispose?.();
    if (this.group.parent) this.group.parent.remove(this.group);
  }
}

/* ───────── 圆桌：朝镜头的一席留给用户，成员席沿圆周保持名单顺序 ───────── */
function computeLayout(ids, R) {
  const n = ids.length, r = [0.96, 1.02, 1.08, 1.15, 1.22, 1.29, 1.36][clamp(n - 2, 0, 6)];
  const table = { x: DESK.x, z: DESK.z, r }, seat = {}, pad = {};
  // 座位站点保留导航净空。椅垫的前沿与增高垫按各物种的手臂长度、落指高度配合桌沿键盘。
  const seatFit = { crab: [0.19, 0.23], jellyfish: [0.13, 0.012], rabbit: [0.31, 0.135], whale: [0.19, 0.20],
    bear: [0.28, 0.062], owl: [0.27, 0.015], fox: [0.30, 0.11], penguin: [0.27, 0.015],
    mouse: [0.24, 0.06], hamster: [0.26, 0.16], beaver: [0.27, 0.06], meerkat: [0.24, 0.05],
    octopus: [0.2, 0.1], snail: [0.2, 0.12], elephant: [0.26, 0.06], alpaca: [0.26, 0.2] };
  const seatAt = (slot, id) => {
    const theta = AZ - slot * TAU / (n + 1), radius = r + Math.max(R, 0.43) + 0.07;
    const [inset, lift] = id ? seatFit[Mem.species(id)] || [0.22, 0.06] : [0, 0];
    const sx = table.x + Math.sin(theta) * radius, sz = table.z + Math.cos(theta) * radius;
    return { x: sx, z: sz, face: theta + Math.PI, theta, inset, lift,
      chairX: sx - Math.sin(theta) * (inset - 0.04), chairZ: sz - Math.cos(theta) * (inset - 0.04) };
  };
  const userSeat = seatAt(0);
  ids.forEach((id, i) => { seat[id] = seatAt(i + 1, id); });
  // 充电垫：5 位以内一排；再多就前后两排错开（前排插在后排两块之间），两排间距是垫子直径的 1.15 倍，整体往后收一点，不压地台前沿
  // v4.5：放得下就排一行（6 位起垫子收小一点、间距收紧，垫子之间和垫子到分拣架 / 档案柜都留 ≥ 0.3 米能走的空隙）；实在放不下（pitch < 0.74）才两行，两行整体的中心落在那条线上
  const W = Math.min(DESK.x - (SORT.x + SORT.w / 2), ARCH.x - ARCH.w / 2 - DESK.x) - 0.45, rho = n > 5 ? 0.32 : 0.4, ppFit = 2 * W / (Math.max(0, n - 1) + 2 * rho);
  const padRows = n <= 5 || ppFit >= 0.74 ? 1 : 2, perP = Math.ceil(n / padRows), pp = padRows === 1 ? Math.min(1.25, ppFit) : Math.min(1.25, PADS.span / perP), pr = padRows === 2 ? Math.min(0.4, pp * 0.34) : Math.min(0.48, pp * rho);
  // 两排之间要放得下"侧躺"：躺姿（头朝画面左、脸朝镜头）沿 x 约 0.6 米、沿 z 约 0.45 米，前排躺着的头伸到后排垫子边上就太挤——排距取 1.3 米（两垫边到边 ≈ 0.5 米），整体再往后收 0.1 米，前排垫子外沿离前墙仍有 0.2 米以上
  const rowGap = Math.max(1.15 * 2 * (pr + 0.02), padRows === 2 ? 1.4 : 0), zMid = PADS.z, nBack = Math.min(n, perP), nFront = n - nBack, sh = padRows === 2 && nBack === nFront ? pp / 4 : 0;
  ids.forEach((id, i) => { const row = i < perP ? 0 : 1, k = row ? i - perP : i, cnt = row ? nFront : nBack; pad[id] = { x: PADS.xc + (k - (cnt - 1) / 2) * pp + (row ? sh : -sh), z: padRows === 1 ? PADS.z : zMid + (row ? 0.5 : -0.5) * rowGap, face: 0.25, r: pr }; });
  // 地毯：和墙平行的圆角方形（超椭圆 |x/a|^N + |z/a|^N = 1），边长刚好让每把椅子（连同椅脚）四周都留 RUG_MARGIN 的余量
  let a = r + 0.5;
  for (const s of [userSeat, ...ids.map((id) => seat[id])]) for (let k = 0; k < 24; k++) {
    const t = k / 24 * TAU, px = Math.abs(s.chairX - table.x + Math.cos(t) * RUG_CHAIR_R), pz = Math.abs(s.chairZ - table.z + Math.sin(t) * RUG_CHAIR_R);
    a = Math.max(a, Math.pow(Math.pow(px, RUG_N) + Math.pow(pz, RUG_N), 1 / RUG_N) + RUG_MARGIN);
  }
  return { ids: ids.slice(), seat, userSeat, table, pad, padR: pr, rug: { a, n: RUG_N }, rugR: a * 1.1, padTight: padRows === 1 && pp < 1.0, lapScale: 1 - 0.03 * clamp(n - 2, 0, 6) };
}

/* ───────── 窗帘：上端均匀地收在杆上，中下部用束带收拢，下摆再自然展开 ───────── */
function curtainGeometry(width, height, { folds = 7, depth = 0.045, tieAt = 0.6, pinch = 0.36, seed = 1, dir = 1 } = {}) {
  const segU = folds * 10, segV = 48;
  const geo = new THREE.PlaneGeometry(1, 1, segU, segV);
  const pos = geo.attributes.position, r = rng(seed), jit = Array.from({ length: folds + 2 }, () => 0.75 + r() * 0.5);
  for (let i = 0; i < pos.count; i++) {
    const u = pos.getX(i) + 0.5, v = 0.5 - pos.getY(i);   // u：0 = 外沿（钉住的一侧），1 = 里沿；v：0 = 顶，1 = 底
    const g = v < tieAt ? lerp(1, pinch, Math.pow(smooth01(v / tieAt), 0.9)) : lerp(pinch, pinch + (1 - pinch) * 0.42, smooth01((v - tieAt) / (1 - tieAt)));
    const fk = Math.floor(u * folds), amp = depth * jit[fk] * (0.6 + 0.4 / g) * (v < 0.02 ? 0.7 : 1);
    const ph = u * folds * TAU;
    let off = (Math.sin(ph) * 0.5 + 0.5) * amp * 2 + Math.sin(ph * 2 + 1.3) * amp * 0.16;
    off += Math.exp(-Math.pow((v - tieAt) / 0.07, 2)) * 0.035;       // 束带处鼓起一点
    off += smooth01((v - 0.75) / 0.25) * 0.03 * Math.sin(u * 3.1);  // 下摆微微向外摆
    const z = dir * u * width * g, y = height * (1 - v) + (v > 0.985 ? Math.sin(u * folds * TAU) * 0.006 : 0);
    pos.setXYZ(i, off, y, z);
  }
  // 让正面朝向屋里（+x）：法线平均朝墙的话，把三角形的顶点顺序翻过来
  geo.computeVertexNormals();
  const nrm = geo.attributes.normal; let sx = 0; for (let i = 0; i < nrm.count; i++) sx += nrm.getX(i);
  if (sx < 0) { const idx = geo.index.array; for (let i = 0; i < idx.length; i += 3) { const t = idx[i + 1]; idx[i + 1] = idx[i + 2]; idx[i + 2] = t; } geo.index.needsUpdate = true; geo.computeVertexNormals(); }
  return geo;
}
function linenTex() {
  const t = canvasTex(256, 256, (g) => {
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, 256, 256);
    const r = rng(7);
    for (let y = 0; y < 256; y += 2) { g.fillStyle = `rgba(70,60,50,${0.012 + r() * 0.02})`; g.fillRect(0, y, 256, 1); }
    for (let x = 0; x < 256; x += 2) { g.fillStyle = `rgba(70,60,50,${0.01 + r() * 0.018})`; g.fillRect(x, 0, 1, 256); }
    for (let i = 0; i < 50; i++) { g.fillStyle = `rgba(70,60,50,${0.02 + r() * 0.03})`; g.fillRect(r() * 256, r() * 256, 6 + r() * 18, 1.2); }
  });
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(1.5, 3); t.anisotropy = 4;
  return t;
}

/* ───────── 房间（不随成员变化的部分） ───────── */
class Room extends Builder {
  constructor(bank) { super(bank); this.T = bank.T; this.hot = {}; this.build(); }
  // 鼠标指上去会浮出小标签的物件：命中范围是几个轴对齐的盒子；标签水平对着 anchor，竖直放在"标签横向范围内物件投影的最高点"再往上 8px
  // （tops：每个盒子顶面四条边上的采样点），所以斜着的议题板、高高的书架都不会被标签压住
  hotspot(key, anchor, ...boxes) {
    const bx = boxes.map(([a, b]) => new THREE.Box3(new THREE.Vector3(...a), new THREE.Vector3(...b))), tops = [];
    // 每个盒子顶面的四条边各取 8 个点：标签只要高过自己横向范围里的那一段边就行，不会离物件太远
    for (const b of bx) {
      const y = b.max.y, c = [[b.min.x, b.min.z], [b.max.x, b.min.z], [b.max.x, b.max.z], [b.min.x, b.max.z]];
      for (let e = 0; e < 4; e++) { const [x0, z0] = c[e], [x1, z1] = c[(e + 1) % 4]; for (let i = 0; i < 8; i++) tops.push(new THREE.Vector3(lerp(x0, x1, i / 8), y, lerp(z0, z1, i / 8))); }
    }
    this.hot[key] = { anchor: new THREE.Vector3(...anchor), boxes: bx, tops };
  }
  build() {
    const R = ROOM, T = this.T;
    this.dustPx = { value: 1 };   // 浮尘点的像素比（和 renderer 一致），桌子区的光束共用这个 uniform
    this.tex = {
      glow: this.own(radialTex([[0, 'rgba(255,255,255,1)'], [0.45, 'rgba(255,255,255,0.35)'], [1, 'rgba(255,255,255,0)']])),
      pool: this.own(radialTex([[0, 'rgba(255,255,255,0.95)'], [0.5, 'rgba(255,255,255,0.4)'], [1, 'rgba(255,255,255,0)']])),
      ring: this.own(radialTex([[0, 'rgba(255,255,255,0)'], [0.55, 'rgba(255,255,255,0)'], [0.75, 'rgba(255,255,255,0.9)'], [1, 'rgba(255,255,255,0)']])),
    };
    // 错缝窄板与顺木纤维，只生成一次，各主题通过材质着色。
    this.plankTex = this.own(canvasTex(1024, 512, (g, w, h) => {
      const rand = rng(417), plank = 32;
      g.fillStyle = '#FAF7F2'; g.fillRect(0, 0, w, h);
      for (let y = 0; y < h; y += plank) {
        for (let x = -Math.floor(rand() * 280); x < w;) {
          const len = 260 + Math.floor(rand() * 240);
          g.fillStyle = 'rgba(93,68,47,' + (0.025 + rand() * 0.17) + ')'; g.fillRect(x, y, len, plank);
          g.fillStyle = 'rgba(69,49,36,.39)'; g.fillRect(x, y, len, 1.5); g.fillRect(x, y, 1.6, plank);
          g.fillStyle = 'rgba(255,253,245,.64)'; g.fillRect(x + 2, y + 2, len - 2, 1);
          g.save(); g.beginPath(); g.rect(x + 2, y + 3, len - 2, plank - 3); g.clip();
          for (let line = 0; line < 16; line++) {
            const start = y + rand() * plank, dy = rand() * 5 - 2.5;
            g.strokeStyle = 'rgba(95,68,44,' + (0.035 + rand() * 0.105) + ')'; g.lineWidth = 0.6 + rand();
            g.beginPath(); g.moveTo(x, start); g.bezierCurveTo(x + len * .3, start + dy, x + len * .67, start - dy, x + len, start + dy); g.stroke();
          }
          g.restore(); x += len;
        }
      }
    }));
    this.plankTex.wrapS = this.plankTex.wrapT = THREE.RepeatWrapping; this.plankTex.repeat.set(2, 1.6);
    const slabW = R.x1 - R.x0 + R.wallT + 0.06, slabD = R.z1 - R.z0 + R.wallT + 0.06;
    // 地台：朝右的那一面（+x）单独一个材质——环境光照到侧面比照到正面暗一截，黑曜里靠它把两面调成同一个灰（其他主题两个令牌同值）
    const slabLayers = this.own(RM.slabTex());   // 切面分层：饰面 / 灰泥芯 / 软木垫
    const slabM = this.m('slab', 'slab', { roughness: 0.95, map: slabLayers }), slabX = this.m('slabSide', 'slabSide', { roughness: 0.95, map: slabLayers });
    this.box(slabW, R.slab, slabD, [slabX, slabM, slabM, slabM, slabM, slabM], (R.x0 + R.x1) / 2 - R.wallT / 2, -R.slab / 2 - 0.002, (R.z0 + R.z1) / 2 - R.wallT / 2, { r: 0.1, seg: 4, cast: false });
    this.softFloorTex = this.own(RM.softFloorTex()); this.softFloorTex.repeat.set(3.4, 2.55);
    this.floorMat = this.m('floor', 'floor', { roughness: 0.78, map: T.floorSoft ? this.softFloorTex : this.plankTex });
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(R.x1 - R.x0, R.z1 - R.z0), this.floorMat);
    floor.rotation.x = -Math.PI / 2; floor.position.set((R.x0 + R.x1) / 2, 0.001, (R.z0 + R.z1) / 2);
    this.add(floor, { cast: false });
    // 墙（顶面是切开的白色截面）
    // 墙面：哑光灰泥的细颗粒（后墙、左墙各一份重复数，颗粒大小一致）
    const plasterB = this.own(RM.plasterTex(T.plaster ?? 1)); plasterB.repeat.set(10.25, 2.5);
    const plasterL = plasterB.clone(); plasterL.repeat.set(7.5, 2.5); plasterL.needsUpdate = true; this.own(plasterL);
    const wall = this.m('wall', 'wall', { map: plasterB }), wallSide = this.m('wallSide', 'wallSide', { map: plasterL }), wallOut = this.m('wallOut', 'wallOut'), wallTop = this.m('wallTop', 'wallTop', { roughness: 0.7, map: this.own(RM.wallTopTex('v')) }), wallTopL = this.m('wallTopL', 'wallTop', { roughness: 0.7, map: this.own(RM.wallTopTex('u')) });
    const back = new THREE.Mesh(new THREE.BoxGeometry(R.x1 - R.x0 + R.wallT, R.wallH, R.wallT), [wallOut, wallOut, wallTop, wallOut, wall, wallOut]);
    back.position.set((R.x0 + R.x1) / 2 - R.wallT / 2, R.wallH / 2, R.z0 - R.wallT / 2); this.add(back);
    const left = new THREE.Mesh(new THREE.BoxGeometry(R.wallT, R.wallH, R.z1 - R.z0), [wallSide, wallOut, wallTopL, wallOut, wallOut, wallOut]);
    left.position.set(R.x0 - R.wallT / 2, R.wallH / 2, (R.z0 + R.z1) / 2); this.add(left);
    const skirt = this.m('white', 'white', { roughness: 0.55 });
    // 踢脚线：比墙略深，上沿一道小圆角；左墙那条让出后墙那条的 3 厘米，转角处不重叠
    const baseboard = this.m('skirt', 'skirt', { roughness: 0.62 });
    this.box(R.x1 - R.x0, 0.1, 0.03, baseboard, (R.x0 + R.x1) / 2, 0.05, R.z0 + 0.015, { cast: false, r: 0.008, seg: 2 });
    this.box(0.03, 0.1, R.z1 - R.z0 - 0.03, baseboard, R.x0 + 0.015, 0.05, (R.z0 + R.z1) / 2 + 0.015, { cast: false, r: 0.008, seg: 2 });
    this.buildClock(); this.buildBoard(); this.buildCork(); this.buildDoor(); this.buildWindow(); this.buildShelf(); this.buildArchive(); this.buildPlants();
    // 后墙两端的陶瓷壁座和乳白灯罩。光源略靠前，能在灯座周围和下方照出真实的暖色墙面。
    this.sconceShade = this.own(new THREE.MeshStandardMaterial({ color: '#F5EEE1', roughness: 0.52, emissive: '#FFDBAD' }));
    this.sconceWash = this.own(new THREE.MeshBasicMaterial({ map: this.tex.glow, color: '#FFC887', transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
    this.sconces = [BOARD.x - SCONCE.dx, BOARD.x + SCONCE.dx].map((x) => {
      const y = SCONCE.y, z = R.z0;
      const mount = new THREE.Mesh(new THREE.CylinderGeometry(0.166, 0.174, 0.08, 32), skirt);
      mount.rotation.x = Math.PI / 2; mount.position.set(x, y, z + 0.042); this.add(mount);
      const globe = new THREE.Mesh(new THREE.SphereGeometry(0.14, 24, 16), this.sconceShade);
      globe.scale.set(1, 1.12, 0.9); globe.position.set(x, y, z + 0.15); this.add(globe, { cast: false });
      const wash = new THREE.Mesh(new THREE.PlaneGeometry(1.03, 1.78), this.sconceWash);
      wash.position.set(x, y - .49, z + .009); wash.userData.fx = true; this.group.add(wash);
      const light = new THREE.PointLight('#FFDAAF', 0, 7, 2);
      light.position.set(x, y, z + 0.46); this.group.add(light);
      return light;
    });
    this.finalize();
  }
  buildClock() {
    const x = CLOCK.x, y = CLOCK.y, z = ROOM.z0 + 0.03;
    const rim = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 0.06, 48), this.m('ink', 'ink', { roughness: 0.4 }));
    rim.rotation.x = Math.PI / 2; rim.position.set(x, y, z + 0.03); this.add(rim);
    this.clockTex = this.own(canvasTex(256, 256)); this.drawClockFace(this.T);
    this.clockMat = this.own(new THREE.MeshStandardMaterial({ map: this.clockTex, roughness: 0.6, emissive: '#ffffff', emissiveMap: this.clockTex, emissiveIntensity: this.T.clockEm }));
    const face = new THREE.Mesh(new THREE.CircleGeometry(0.28, 48), this.clockMat);
    face.position.set(x, y, z + 0.062); this.add(face, { cast: false, dynamic: true });
    const handMat = this.handMat = this.own(new THREE.MeshBasicMaterial({ color: this.T.clockHand })), secMat = this.own(new THREE.MeshBasicMaterial({ color: '#D8432F' }));
    const hand = (len, w, mat) => { const g = new THREE.Group(); const m = new THREE.Mesh(new THREE.BoxGeometry(w, len, 0.01), mat); m.position.y = len / 2 - 0.03; g.add(m); g.position.set(x, y, z + 0.07); this.group.add(g); return g; };
    this.hourHand = hand(0.16, 0.026, handMat); this.minHand = hand(0.23, 0.017, handMat); this.secHand = hand(0.25, 0.007, secMat);
    const cap = new THREE.Mesh(new THREE.CircleGeometry(0.02, 16), secMat); cap.position.set(x, y, z + 0.08); this.group.add(cap);
  }
  // 表盘随主题换：亮主题白底深刻度，黑曜是深底浅刻度（指针也跟着换成浅色）
  drawClockFace(T) {
    const g = this.clockTex.userData.ctx; g.clearRect(0, 0, 256, 256);
    g.fillStyle = T.clockFace; g.beginPath(); g.arc(128, 128, 126, 0, TAU); g.fill(); g.fillStyle = T.clockTick;
    for (let i = 0; i < 12; i++) { const a = i / 12 * TAU; g.save(); g.translate(128 + Math.sin(a) * 102, 128 - Math.cos(a) * 102); g.rotate(a); g.fillRect(-3, -10, 6, i % 3 ? 14 : 22); g.restore(); }
    this.clockTex.needsUpdate = true;
  }
  tickClock(date) {
    const h = date.getHours() % 12, m = date.getMinutes(), s = date.getSeconds() + date.getMilliseconds() / 1000;
    this.hourHand.rotation.z = -((h + m / 60) / 12) * TAU; this.minHand.rotation.z = -((m + s / 60) / 60) * TAU; this.secHand.rotation.z = -(s / 60) * TAU;
  }
  buildBoard() {
    const T = this.T, B = BOARD, z = ROOM.z0 + 0.03;
    // 墙面泛光（亮起时）
    this.halo = new THREE.Mesh(new THREE.PlaneGeometry(B.w + 2.0, B.h + 0.9), this.own(new THREE.MeshBasicMaterial({ map: this.tex.glow, color: T.glow, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false })));
    this.halo.position.set(B.x, B.y, z + 0.004); this.halo.scale.set(1, 1, 1); this.halo.userData.fx = true; this.halo.renderOrder = 2; this.group.add(this.halo);
    // 细边框 + 屏幕
    this.box(B.w + 0.12, B.h + 0.12, 0.05, this.m('ink', 'ink', { roughness: 0.45 }), B.x, B.y, z + 0.02, { cast: false, r: 0.02, seg: 2 });
    this.boardTex = this.own(canvasTex(1536, 864));
    this.boardMat = this.own(new THREE.MeshStandardMaterial({ map: this.boardTex, roughness: 0.5, emissive: '#ffffff', emissiveMap: this.boardTex, emissiveIntensity: T.boardEmOff }));
    this.boardMesh = new THREE.Mesh(new THREE.PlaneGeometry(B.w, B.h), this.boardMat);
    this.boardMesh.position.set(B.x, B.y, z + 0.051); this.add(this.boardMesh, { cast: false, dynamic: true });
    // 会商进行中的绿点（独立的小网格，跳动时不用重画整块屏幕）
    // 进行中的状态记号：实心点画在贴图里，外面留一个缺口的圈是一片小网格，只有它在呼吸（形状和尺寸同 状态.js 的 mark('run')）
    this.liveRing = new THREE.Mesh(new THREE.RingGeometry(0.0299, 0.0405, 40, 1, -4.9, 4.9), this.own(new THREE.MeshBasicMaterial({ color: STATUS.good, transparent: true, depthWrite: false, toneMapped: false })));
    this.liveRing.position.set(0, 0, z + 0.054); this.liveRing.visible = false; this.liveRing.userData.fx = true; this.group.add(this.liveRing);
    // 笔槽和三支笔
    this.box(1.3, 0.04, 0.09, this.m('metal', 'metal', { roughness: 0.4, metalness: 0.2 }), B.x + 1.25, B.y - B.h / 2 - 0.09, z + 0.07, { cast: false, r: 0.012, seg: 2 });
    for (const [i, c] of ['#3d4458', '#9aa0b4', '#2B3042'].entries()) this.box(0.17, 0.024, 0.024, this.own(new THREE.MeshStandardMaterial({ color: c, roughness: 0.5 })), B.x + 0.88 + i * 0.25, B.y - B.h / 2 - 0.06, z + 0.07, { cast: false, r: 0.01, seg: 2, dynamic: true });
    this.hotspot('board', [B.x, B.y + B.h / 2 + 0.14, z + 0.1], [[B.x - B.w / 2 - 0.06, B.y - B.h / 2 - 0.06, z], [B.x + B.w / 2 + 0.06, B.y + B.h / 2 + 0.06, z + 0.08]]);
  }
  // 画布坐标 → 屏幕上的世界坐标（放跳动的绿点）
  // 书架的灯：k = 0…1
  setShelf(k) {
    const T = this.T; this.shelfK = k;
    this.shelfLight.set(T.shelfColor).multiplyScalar(k * T.shelfI);
    const back = this.m('shelfBack', 'shelfBack'); back.emissive.set(T.shelfColor); back.emissiveIntensity = k * T.shelfI * 0.14;
    this.shelfStrip.visible = this.shelfSpill.visible = k > 0.003;
    const s = this.shelfStrip.material, p = this.shelfSpill.material;
    s.color.set(T.shelfStrip); s.opacity = Math.min(1, k * 1.4);
    p.color.set(T.poolColor); p.opacity = k * T.shelfPool; p.blending = T.coneAdd ? THREE.AdditiveBlending : THREE.NormalBlending;
  }
  boardPoint(px, py) { const B = BOARD; return [B.x - B.w / 2 + (px / 1536) * B.w, B.y + B.h / 2 - (py / 864) * B.h]; }
  buildCork() {
    const C = CORK, z = ROOM.z0 + 0.03;
    this.box(C.w + 0.08, C.h + 0.08, 0.04, this.m('white', 'white', { roughness: 0.55 }), C.x, C.y, z + 0.01, { cast: false, r: 0.012, seg: 2 });
    const corkTex = this.own(canvasTex(256, 256, (g) => { g.fillStyle = '#ffffff'; g.fillRect(0, 0, 256, 256); const r = rng(3); for (let i = 0; i < 2600; i++) { g.fillStyle = `rgba(${r() < 0.5 ? '90,60,30' : '255,255,255'},${0.05 + r() * 0.12})`; g.fillRect(r() * 256, r() * 256, 1 + r() * 2.5, 1 + r() * 2); } }));
    corkTex.wrapS = corkTex.wrapT = THREE.RepeatWrapping;
    this.box(C.w, C.h, 0.03, this.m('cork', 'cork', { roughness: 1, map: corkTex }), C.x, C.y, z + 0.03, { cast: false });
    // 便签：每一场排队的会商一张（最多 6 张）
    this.notes = [];
    for (let i = 0; i < 6; i++) {
      const tex = this.own(canvasTex(128, 128));
      // 便签自带一点自发光：黑曜里像被屏幕照亮的纸（其他主题为 0，和以前一样）
      const n = new THREE.Mesh(new THREE.PlaneGeometry(0.3, 0.3), this.own(new THREE.MeshStandardMaterial({ map: tex, roughness: 0.9, emissive: '#ffffff', emissiveMap: tex, emissiveIntensity: this.T.noteEm })));
      n.position.set(C.x - 0.33 + (i % 3) * 0.33, C.y + 0.22 - Math.floor(i / 3) * 0.44, z + 0.052); n.rotation.z = ((i * 7) % 5 - 2) * 0.05; n.visible = false;
      const pin = new THREE.Mesh(new THREE.SphereGeometry(0.018, 10, 8), this.m('pin', null, { color: '#D8432F', roughness: 0.4 })); pin.position.set(0, 0.11, 0.015); n.add(pin);
      n.userData.dynamic = true; pin.userData.dynamic = true; n.userData.tex = tex;
      this.group.add(n); this.notes.push(n);
    }
    // 门侧的布带连续占地，桌侧敞开，两端留出进队的通道。
    const railX = QUEUE.x + 0.64, first = QUEUE.z0 + 0.46, last = QUEUE.z0 + (QUEUE.n - 2) * QUEUE.step - 0.25;
    // 黄铜立柱（圆底座带斜面、细柱、中间一道环箍、顶上球头）+ 天鹅绒粗绳（悬链线下垂，两端黄铜扣头套在柱身上）
    const postMat = this.m('queuePost', 'brass', { roughness: 0.4, metalness: 0.7, metal: true });
    const ropeMap = this.own(RM.ropeTex()); ropeMap.repeat.set(26, 1);
    const ropeMat = this.m('queueRope', 'rope', { roughness: 1, map: ropeMap });
    const postProfile = [[0.0001, 0], [0.125, 0], [0.131, 0.006], [0.131, 0.018], [0.119, 0.03], [0.07, 0.042], [0.036, 0.052], [0.027, 0.072], [0.027, 0.30], [0.034, 0.31], [0.034, 0.325], [0.027, 0.335], [0.027, 0.455], [0.04, 0.467], [0.04, 0.481], [0.027, 0.493], [0.027, 0.5007]];
    for (let a = -55; a <= 90; a += 12) postProfile.push([Math.max(0.0001, 0.048 * Math.cos(a * Math.PI / 180)), 0.54 + 0.048 * Math.sin(a * Math.PI / 180)]);
    postProfile.push([0.0001, 0.588]);
    const postGeo = this.own(new THREE.LatheGeometry(postProfile.map(([r, y]) => new THREE.Vector2(r, y)), 36));
    const cuffGeo = this.own(new THREE.CylinderGeometry(0.0175, 0.0175, 0.036, 16)), hookY = 0.40, span = (last - first) / 2;
    for (let i = 0; i <= 2; i++) {
      const pz = first + span * i;
      const post = new THREE.Mesh(postGeo, postMat); post.position.set(railX, 0, pz); this.add(post); this.circle(railX, pz, 0.13);
      // 柱身上的挂环（绳扣套在上面）
      const hook = new THREE.Mesh(new THREE.TorusGeometry(0.029, 0.0055, 8, 20), postMat); hook.rotation.x = Math.PI / 2; hook.position.set(railX, hookY, pz); this.add(hook, { cast: false });
      if (i === 2) break;
      const e = 0.027 + 0.036, a = new THREE.Vector3(railX, hookY, pz + e), b = new THREE.Vector3(railX, hookY, pz + span - e);
      for (const zz of [pz + 0.045, pz + span - 0.045]) {
        const cuff = new THREE.Mesh(cuffGeo, postMat); cuff.rotation.x = Math.PI / 2; cuff.position.set(railX, hookY, zz); this.add(cuff, { cast: false });
      }
      const curve = new THREE.CatmullRomCurve3(RM.catenaryPoints(a, b, 0.115, 28));
      const rope = new THREE.Mesh(new THREE.TubeGeometry(curve, 48, 0.0145, 10, false), ropeMat); this.add(rope);
    }
    this.rect(railX, (first + last) / 2, 0.054, last - first);
    const laneStep = Math.max(QUEUE.step, .94), lane = QUEUE.n * laneStep;
    const runner = this.own(RM.runnerTex()); runner.repeat.set(1, lane / 3.44);
    this.box(.86, .012, lane, this.m('queueRug', 'mat', { roughness: 1, map: runner }), QUEUE.x, .009, QUEUE.z0 + (lane - laneStep) / 2, { cast: false, r: .006, seg: 1 });
    for (let i = 0; i < QUEUE.n; i++) {
      const mark = new THREE.Mesh(new THREE.RingGeometry(.12, .135, 24), this.m('queueMark', 'rugEdge'));
      mark.rotation.x = -Math.PI / 2; mark.position.set(QUEUE.x, .018, QUEUE.z0 + i * laneStep); this.add(mark, { cast: false });
    }
    const reservation = this.own(canvasTex(128, 128, (g) => {
      g.strokeStyle = '#fff'; g.lineWidth = 5; g.setLineDash([13, 8]); g.beginPath(); g.arc(64, 64, 55, 0, TAU); g.stroke();
    }));
    this.reservation = new THREE.Mesh(new THREE.PlaneGeometry(.76, .76), this.own(new THREE.MeshBasicMaterial({ map: reservation, transparent: true, depthWrite: false })));
    this.reservation.rotation.x = -Math.PI / 2; this.reservation.position.set(QUEUE.x, .021, QUEUE.z0);
    this.reservation.visible = false; this.reservation.userData.fx = true; this.group.add(this.reservation);
    this.hotspot('queue', [C.x, C.y + C.h / 2 + 0.12, z + 0.1], [[C.x - C.w / 2 - 0.04, C.y - C.h / 2 - 0.04, z - 0.02], [C.x + C.w / 2 + 0.04, C.y + C.h / 2 + 0.04, z + 0.12]],
      [[QUEUE.x - 0.42, 0, QUEUE.z0 - 0.38], [railX + 0.13, 0.60, QUEUE.z0 + QUEUE.n * QUEUE.step + 0.16]]);
  }
  buildDoor() {
    const D = DOOR, z = ROOM.z0 + 0.02, wh = this.m('white', 'white', { roughness: 0.55 });
    this.box(D.w + 0.16, 0.08, 0.06, wh, D.x, D.h + 0.04, z + 0.03, { cast: false });
    this.box(0.08, D.h, 0.06, wh, D.x - D.w / 2 - 0.04, D.h / 2, z + 0.03, { cast: false });
    this.box(0.08, D.h, 0.06, wh, D.x + D.w / 2 + 0.04, D.h / 2, z + 0.03, { cast: false });
    this.box(D.w, D.h, 0.04, this.m('door', 'wood', { roughness: 0.7 }), D.x, D.h / 2, z + 0.02, { cast: false });
    // 门板上两道浅浅的装饰线
    for (const yy of [0.62, 1.42]) this.box(D.w - 0.22, 0.012, 0.006, this.m('woodDark', 'woodDark', { roughness: 0.8 }), D.x, yy, z + 0.043, { cast: false });
    const knob = new THREE.Mesh(new THREE.SphereGeometry(0.038, 14, 10), this.m('metal', 'metal')); knob.position.set(D.x - D.w / 2 + 0.13, 1.03, z + 0.07); this.add(knob);
    this.porthole = new THREE.Mesh(new THREE.CircleGeometry(0.16, 32), this.own(new THREE.MeshBasicMaterial({ color: '#E8EEF7', toneMapped: false })));
    this.porthole.position.set(D.x, 1.68, z + 0.045); this.add(this.porthole, { cast: false, dynamic: true });
    const rim = new THREE.Mesh(new THREE.TorusGeometry(0.16, 0.02, 8, 32), wh); rim.position.copy(this.porthole.position); this.add(rim);
    this.box(0.98, 0.015, 0.55, this.m('mat', 'mat', { roughness: 1 }), D.x, 0.008, z + 0.45, { cast: false, r: 0.006, seg: 1 });
    // 交出去满一小时还没带回的人不占座位，门把手上挂一块信封牌：指着看是谁、等了多久，点了打开那个话题
    const tag = this.late = new THREE.Group(), kx = knob.position.x; tag.name = 'late'; tag.position.set(kx, 1.03, z + 0.085); tag.visible = false; this.group.add(tag);
    this.lateTex = this.own(canvasTex(260, 300));
    this.lateMat = this.own(new THREE.MeshStandardMaterial({ map: this.lateTex, transparent: true, roughness: 0.85, emissive: '#ffffff', emissiveMap: this.lateTex, emissiveIntensity: this.T.noteEm * 0.5 }));
    const cord = new THREE.Mesh(this.own(new THREE.TorusGeometry(0.05, 0.007, 8, 24)), this.m('rope', 'rope', { roughness: 1 })); cord.scale.y = 1.5; cord.position.y = -0.045;
    const card = new THREE.Mesh(this.own(new RoundedBoxGeometry(0.27, 0.31, 0.012, 2, 0.006)), this.m('wood', 'wood')); card.position.y = -0.27;
    const art = new THREE.Mesh(this.own(new THREE.PlaneGeometry(0.26, 0.3)), this.lateMat); art.position.set(0, -0.27, 0.0075);
    for (const o of [cord, card, art]) { this.add(o, { parent: tag, cast: false, dynamic: true }); tag.add(o); }
    this.hotspot('late', [kx, 1.12, z + 0.1], [[kx - 0.17, 0.58, z], [kx + 0.17, 1.12, z + 0.14]]); this.hot.late.off = true;
  }
  // color：交出去的那位成员（Muse）的颜色，画成封蜡和上沿的一道
  drawLate(color) {
    const g = this.lateTex.userData.ctx, W = 260, H = 300, x = 34, y = 84, w = 192, h = 128;
    g.clearRect(0, 0, W, H); g.fillStyle = this.T.mailPaper; roundRect(g, 4, 4, W - 8, H - 8, 22); g.fill();
    g.save(); g.clip(); g.fillStyle = color; g.fillRect(0, 0, W, 34); g.restore();
    g.fillStyle = '#ffffff'; g.strokeStyle = 'rgba(70,56,40,0.62)'; g.lineWidth = 7; g.lineJoin = g.lineCap = 'round';
    roundRect(g, x, y, w, h, 14); g.fill(); g.stroke();
    g.beginPath(); g.moveTo(x + 8, y + 10); g.lineTo(W / 2, y + h * 0.58); g.lineTo(x + w - 8, y + 10); g.stroke();
    dot(g, W / 2, y + h * 0.58, 21, color);
    for (const k of [-1, 0, 1]) dot(g, W / 2 + k * 34, 254, 8, 'rgba(70,56,40,0.55)');   // 还在等
    this.lateTex.needsUpdate = true;
  }
  buildWindow() {
    const T = this.T, W = WIN, x = ROOM.x0 + 0.005, wh = this.m('white', 'white', { roughness: 0.55 });
    const zc = (W.z0 + W.z1) / 2, yc = (W.y0 + W.y1) / 2, ww = W.z1 - W.z0, hh = W.y1 - W.y0;
    this.skyTex = this.own(canvasTex(256, 256));
    this.glass = new THREE.Mesh(new THREE.PlaneGeometry(ww, hh), this.own(new THREE.MeshBasicMaterial({ map: this.skyTex, toneMapped: false })));
    this.glass.rotation.y = Math.PI / 2; this.glass.position.set(x + 0.012, yc, zc); this.add(this.glass, { cast: false, dynamic: true });
    this.skyPrev = this.own(canvasTex(256, 256));
    this.skyFade = new THREE.Mesh(this.glass.geometry, this.own(new THREE.MeshBasicMaterial({ map: this.skyPrev, transparent: true, depthWrite: false, toneMapped: false })));
    this.skyFade.name = 'skyFade';
    this.skyFade.rotation.copy(this.glass.rotation); this.skyFade.position.copy(this.glass.position); this.skyFade.position.x += .001; this.skyFade.visible = false;
    this.skyFade.renderOrder = 1; this.skyFade.userData.fx = true; this.group.add(this.skyFade);
    // 雨、雪、云、平流雾共用一批窗内实例。裁剪在窗洞坐标里完成，窗框与帘布仍参与深度遮挡。
    const geo = new THREE.PlaneGeometry(1, 1), rand = rng(238), seeds = new Float32Array(48 * 3);
    for (let i = 0; i < seeds.length; i++) seeds[i] = rand();
    geo.setAttribute('seed', new THREE.InstancedBufferAttribute(seeds, 3));
    const weatherMat = this.own(new THREE.ShaderMaterial({
      transparent: true, depthWrite: false,
      uniforms: { uTime: { value: 0 }, uKind: { value: 0 }, uAlpha: { value: 0 }, uNight: { value: 0 }, uFlash: { value: 0 }, uSize: { value: new THREE.Vector2(ww,hh) } },
      vertexShader: `
        attribute vec3 seed;
        uniform float uTime, uKind;
        uniform vec2 uSize;
        varying vec2 vUv, vPane;
        varying float vDepth;
        void main() {
          vUv = uv; vDepth = seed.z;
          vec2 p, size;
          if (uKind < 2.5) {
            p = vec2(fract(seed.x+uTime*(.003+.002*seed.z))*1.6-.3, .48+.40*seed.y);
            size = uKind < 1.5 ? vec2(.45+.26*seed.z,.13+.10*seed.z) : vec2(1.1,.21);
            if (uKind > 1.5) p.y = .21+seed.y*.42;
          } else {
            float speed = uKind < 3.5 ? .58 : uKind < 4.5 ? .14 : .95;
            p.y = fract(seed.y-uTime*speed*(.72+.48*seed.z));
            p.x = fract(seed.x+(uKind > 3.5 && uKind < 4.5 ? .03*sin(uTime*.9+seed.y*22.) : -p.y*(uKind > 4.5 ? .27 : .17)));
            size = uKind < 3.5 ? vec2(.008,.075) : uKind < 4.5 ? vec2(.018,.028)*(.65+seed.z) : vec2(.011,.12);
          }
          vec2 offset = position.xy * size;
          if (uKind > 2.5 && (uKind < 3.5 || uKind > 4.5)) offset.x -= offset.y*(uKind > 4.5 ? .27 : .17);
          vPane = p + offset;
          gl_Position = projectionMatrix*modelViewMatrix*vec4((vPane-.5)*uSize,0.,1.);
        }`,
      fragmentShader: `
        uniform float uKind, uAlpha, uNight, uFlash;
        varying vec2 vUv, vPane;
        varying float vDepth;
        void main() {
          if(any(lessThan(vPane,vec2(0.))) || any(greaterThan(vPane,vec2(1.)))) discard;
          vec2 p=(vUv-.5)*2.;
          float a=1.-smoothstep(.12,1.,dot(p,p));
          vec3 col=mix(vec3(.83,.91,.97),vec3(.89,.94,1.),uNight);
          if(uKind<1.5) {
            float d=min(length((p-vec2(-.39,-.10))*vec2(1.75,1.52)),min(length((p-vec2(.02,.12))*vec2(1.7,1.17)),length((p-vec2(.43,-.12))*vec2(2.25,1.63))));
            a=(1.-smoothstep(.68,1.,d))*(.50+.35*vDepth);
            col=mix(mix(vec3(.73,.78,.83),vec3(.23,.28,.38),uNight),mix(vec3(.95,.96,.97),vec3(.53,.59,.70),uNight),smoothstep(-.8,.7,p.y));
          }
          if(uKind>1.5 && uKind<2.5) a*=.38;
          if(uKind>4.5) col+=vec3(.18)*uFlash;
          gl_FragColor=vec4(col,a*uAlpha);
          #include <colorspace_fragment>
        }`,
    }));
    this.weatherFx = new THREE.InstancedMesh(geo, weatherMat, 48);
    this.weatherFx.name = 'WindowWeather'; this.weatherFx.frustumCulled = false; this.weatherFx.renderOrder = 2;
    this.weatherFx.position.copy(this.glass.position); this.weatherFx.position.x += .003; this.weatherFx.rotation.copy(this.glass.rotation);
    this.weatherFx.visible = false; this.weatherFx.userData.fx = true; this.group.add(this.weatherFx);
    this.snowSills = new THREE.Group(); this.group.add(this.snowSills);
    const snow = this.own(new THREE.MeshStandardMaterial({ color: '#F4F8FF', roughness: 1, emissive: '#9BA7B8', emissiveIntensity: .16 }));
    this.box(.12, .008, ww + .08, snow, x + .072, W.y0 + .002, zc, {parent: this.snowSills, cast: false, r: .003});
    this.box(.052, .006, ww, snow, x + .032, yc + .101, zc, {parent: this.snowSills, cast: false, r: .002});
    this.snowSills.visible = false;
    const flashTex = this.own(canvasTex(128, 128, (g) => {
      const glow = g.createRadialGradient(83,36,2,83,36,61); glow.addColorStop(0,'rgba(225,238,255,.9)'); glow.addColorStop(1,'rgba(225,238,255,0)'); g.fillStyle = glow; g.fillRect(0,0,128,128);
      g.strokeStyle = 'rgba(239,247,255,.83)'; g.lineWidth = 1.5; g.beginPath(); g.moveTo(88,7); g.lineTo(78,23); g.lineTo(82,24); g.lineTo(63,43); g.moveTo(78,23); g.lineTo(71,23); g.lineTo(67,29); g.stroke();
    }));
    this.lightning = new THREE.Mesh(this.glass.geometry, this.own(new THREE.MeshBasicMaterial({map:flashTex, transparent:true, depthWrite:false, toneMapped:false})));
    this.lightning.rotation.copy(this.glass.rotation); this.lightning.position.copy(this.glass.position); this.lightning.position.x += .0015;
    this.lightning.renderOrder = 2; this.lightning.visible = false; this.lightning.userData.fx = true; this.group.add(this.lightning);
    // v4.5 雨天的窗玻璃水痕：几颗水珠带着细痕慢慢往下滑（旧一层小水珠不动）；减少动态时 uTime 固定为 0 = 静止的水珠。只在下雨 / 雷雨时显示
    this.drops = new THREE.Mesh(this.glass.geometry, this.own(new THREE.ShaderMaterial({
      uniforms: { uTime: { value: 0 }, uAlpha: { value: 0 } }, transparent: true, depthWrite: false,
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: `uniform float uTime, uAlpha; varying vec2 vUv;
        float h(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
        float layer(vec2 cells, float slide, float density, float rad){
          vec2 g = vUv * cells, id = floor(g), f = fract(g) - .5;
          float r = h(id); if (r > density) return 0.;
          float u = fract(h(id + 2.) - uTime * slide * (.5 + h(id + 3.))), cx = (h(id + 1.) - .5) * .5, cy = (u - .5) * .8;
          vec2 p = f - vec2(cx, cy);
          float fade = smoothstep(0., .1, u) * (1. - smoothstep(.85, 1., u));
          float rd = rad * (.7 + .6 * h(id + 4.));
          float drop = smoothstep(rd, rd * .55, length(p * vec2(1., .82)));
          float trail = slide > 0. ? smoothstep(.012, 0., abs(p.x)) * step(0., p.y) * smoothstep(.34, 0., p.y) * .3 : 0.;
          return (drop * .7 + trail) * fade;
        }
        void main(){
          float a = max(layer(vec2(9., 6.), .018, .5, .05), max(layer(vec2(23., 15.), .0, .3, .07), layer(vec2(31., 20.), .0, .22, .06) * .8));
          gl_FragColor = vec4(mix(vec3(.80, .88, .98), vec3(1.), a * .6), a * .55 * uAlpha);
        }`,
    })));
    this.drops.rotation.copy(this.glass.rotation); this.drops.position.copy(this.glass.position); this.drops.position.x += .0025;
    this.drops.renderOrder = 2; this.drops.visible = false; this.drops.userData.fx = true; this.group.add(this.drops);
    // 玻璃上一道斜高光
    const shine = new THREE.Mesh(new THREE.PlaneGeometry(ww, hh), this.own(new THREE.MeshBasicMaterial({ map: this.own(canvasTex(128, 128, (g) => { const gr = g.createLinearGradient(0, 0, 128, 128); gr.addColorStop(0.3, 'rgba(255,255,255,0)'); gr.addColorStop(0.42, 'rgba(255,255,255,0.32)'); gr.addColorStop(0.5, 'rgba(255,255,255,0)'); gr.addColorStop(0.58, 'rgba(255,255,255,0.16)'); gr.addColorStop(0.66, 'rgba(255,255,255,0)'); g.fillStyle = gr; g.fillRect(0, 0, 128, 128); })), transparent: true, depthWrite: false, opacity: 0.6, toneMapped: false })));
    shine.rotation.y = Math.PI / 2; shine.position.set(x + 0.016, yc, zc); shine.userData.fx = true; this.group.add(shine); this.shine = shine; shine.material.opacity = T.shine;
    // 窗框、十字窗棂、窗台
    const bar = (w, h, d, px, py, pz) => this.box(w, h, d, wh, px, py, pz, { cast: false, r: 0.012, seg: 2 });
    bar(0.08, hh, 0.07, x + 0.04, yc - 0.005, W.z0 - 0.035); bar(0.08, hh, 0.07, x + 0.04, yc - 0.005, W.z1 + 0.035);
    bar(0.08, 0.07, ww + 0.12, x + 0.04, W.y1 + 0.03, zc); bar(0.16, 0.05, ww + 0.26, x + 0.08, W.y0 - 0.03, zc);
    bar(0.05, hh, 0.035, x + 0.03, yc - 0.005, zc);
    for (const side of [-1, 1]) bar(0.05, 0.035, ww / 2 - 0.0175, x + 0.03, yc + 0.08, zc + side * (ww / 4 + 0.00875));
    // 窗帘杆、吊环、两端的圆头、墙上的托架
    const rodY = W.y1 + 0.3, rodX = ROOM.x0 + 0.25, rz0 = W.z0 - 0.46, rz1 = W.z1 + 0.46;
    const rodMat = this.m('rod', 'woodDark', { roughness: 0.45, metalness: 0.1 });
    const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.016, 0.016, rz1 - rz0, 16), rodMat); rod.rotation.x = Math.PI / 2; rod.position.set(rodX, rodY, (rz0 + rz1) / 2); this.add(rod);
    for (const zz of [rz0, rz1]) { const f = new THREE.Mesh(new THREE.SphereGeometry(0.032, 16, 12), rodMat); f.position.set(rodX, rodY, zz); this.add(f); this.box(rodX - ROOM.x0, 0.022, 0.022, rodMat, (rodX + ROOM.x0) / 2, rodY, zz + (zz < zc ? 0.1 : -0.1)); }
    // 两幅带褶皱的亚麻窗帘（绑在两侧）
    const curtainMat = this.m('curtain', 'curtain', { roughness: 0.96, side: THREE.DoubleSide, map: this.own(linenTex()) });
    const ch = rodY - 0.05, cw = 0.78;
    const tieMat = this.m('tie', 'woodDark', { roughness: 0.6 });
    for (const [side, zEdge] of [[1, rz0 + 0.04], [-1, rz1 - 0.04]]) {
      const geo = curtainGeometry(cw, ch, { folds: 7, depth: 0.04, tieAt: 0.58, pinch: 0.34, seed: side > 0 ? 11 : 23, dir: side });
      const cur = new THREE.Mesh(geo, curtainMat); cur.position.set(rodX - 0.05, 0.02, zEdge); this.add(cur);
      // 吊环（每个褶皱的顶端一个）
      for (let k = 0; k < 7; k++) { const ring = new THREE.Mesh(new THREE.TorusGeometry(0.024, 0.006, 6, 16), rodMat); ring.position.set(rodX, rodY, zEdge + side * ((k + 0.25) / 7) * cw); this.add(ring, { cast: false }); }
      // 束带收在帘布腰部
      const tieY = 0.02 + ch * (1 - 0.58), tw = cw * 0.34;
      const tie = new THREE.Mesh(new THREE.TorusGeometry(1, 0.09, 8, 28), tieMat); tie.scale.set(0.12, tw * 0.65, 0.18); tie.rotation.x = Math.PI / 2;
      tie.position.set(rodX + 0.064, tieY, zEdge + side * tw * 0.5); this.add(tie, { cast: false });
    }
    // 窗光：落在地上的一块光（白天暖、夜里是冷色月光），画成窗格的样子
    const patchTex = this.own(canvasTex(256, 256, (g) => {
      const gr = g.createLinearGradient(0, 0, 256, 0); gr.addColorStop(0, 'rgba(255,255,255,0.95)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = gr; g.fillRect(0, 0, 256, 256); g.globalCompositeOperation = 'destination-out'; g.fillStyle = 'rgba(0,0,0,0.75)'; g.fillRect(0, 122, 256, 12); g.fillRect(0, 0, 256, 6); g.fillRect(0, 250, 256, 6);
      g.save(); g.transform(1, 0, 0.35, 1, 0, 0); g.fillRect(0, 0, 9, 256); g.restore();
    }));
    // 柔和版（黑曜）：从窗根往屋里一路变暗，四边约 15% 羽化，窗棂是虚的暗带——夜里的月光是一片淡淡的光，不是地上铺了一块灰板
    const softTex = this.own(canvasTex(256, 256, (g) => {
      const gr = g.createLinearGradient(0, 0, 256, 0); gr.addColorStop(0, 'rgba(255,255,255,0.85)'); gr.addColorStop(0.5, 'rgba(255,255,255,0.42)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = gr; g.fillRect(0, 0, 256, 256);
      g.globalCompositeOperation = 'destination-in';
      const v = g.createLinearGradient(0, 0, 0, 256); v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(0.15, 'rgba(0,0,0,1)'); v.addColorStop(0.85, 'rgba(0,0,0,1)'); v.addColorStop(1, 'rgba(0,0,0,0)');
      g.fillStyle = v; g.fillRect(0, 0, 256, 256);
      g.globalCompositeOperation = 'destination-out'; g.filter = 'blur(5px)'; g.fillStyle = 'rgba(0,0,0,0.55)'; g.fillRect(-8, 121, 272, 14);
      g.save(); g.transform(1, 0, 0.35, 1, 0, 0); g.fillRect(-4, -8, 12, 272); g.restore(); g.filter = 'none';
    }));
    this.patchTex = patchTex; this.patchSoftTex = softTex;
    this.patch = new THREE.Mesh(new THREE.PlaneGeometry(2.4, ww + 0.1), this.own(new THREE.MeshBasicMaterial({ map: T.patchSoft ? softTex : patchTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0, toneMapped: false })));
    this.patch.rotation.x = -Math.PI / 2; this.patch.position.set(ROOM.x0 + 1.25, 0.004, zc + 0.35); this.patch.userData.fx = true; this.group.add(this.patch);
  }
  buildShelf() {
    const d = 0.44, x = SHELF.x1 - d / 2, z0 = SHELF.z0, z1 = SHELF.z1, h = SHELF.h;
    const g = new THREE.Group(); this.group.add(g);
    const mw = this.m('white', 'white', { roughness: 0.55 });
    const side = (z) => this.box(d, h - 0.02, 0.05, mw, x, (h - 0.02) / 2, z, { parent: g });
    side(z0); side(z1);
    this.box(0.03, h - 0.02, z1 - z0 - 0.05, this.m('shelfBack', 'shelfBack'), x - d / 2 + 0.015, (h - 0.02) / 2, (z0 + z1) / 2, { parent: g });
    this.box(d, 0.04, z1 - z0 + 0.05, mw, x, h, (z0 + z1) / 2, { parent: g });
    const cols = ['#C9775A', '#7F9CC4', '#9DB38C', '#E3B85F', '#8B8FA6', '#D9A7A0', '#6F8F8A', '#B9A27E', '#5F7397', '#E0CDB5'];
    // 书：每层按"一套书"排——同一套高矮相近、厚薄不一；套与套之间偶尔斜靠一本（靠在左边那本上）或平放一小摞；层板（顶面 y0+0.02）托着书底，书顶不碰上一层的底。
    const books = [], rb = rng(2718), pick = (a) => a[Math.floor(rb() * a.length)];
    const zEnd = z1 - 0.07;
    for (let s = 0; s < 4; s++) {
      const y = 0.08 + s * 0.55, base = y + 0.02, roof = s === 3 ? h - 0.02 : y + 0.55 - 0.02;
      this.box(d - 0.03, 0.04, z1 - z0 - 0.05, mw, x + 0.015, y, (z0 + z1) / 2, { parent: g });
      let z = z0 + 0.075;
      while (z < zEnd - 0.1) {
        const roll = rb();
        if (roll < 0.2 && z + 0.4 < zEnd) {
          // 平放的一小摞（书脊朝外，绕 x 转 90°：长边顺着 z）
          const n = 2 + Math.floor(rb() * 2), len = 0.3 + rb() * 0.08; let yy = base;
          for (let k = 0; k < n; k++) { const th = 0.04 + rb() * 0.035; books.push({ x: x + 0.02 + (rb() - 0.5) * 0.015, y: yy + th / 2, z: z + len / 2 + (rb() - 0.5) * 0.015, h: len - k * 0.012, w: th, lean: Math.PI / 2, c: pick(cols), spine: Math.floor(rb() * 32) }); yy += th; }
          z += len + 0.03; continue;
        }
        const bh0 = 0.30 + rb() * 0.15, run = 3 + Math.floor(rb() * 5);
        for (let k = 0; k < run && z < zEnd - 0.1; k++) {
          const bh = Math.min(roof - base - 0.025, bh0 + (rb() - 0.5) * 0.05), bw = 0.04 + rb() * 0.07;
          books.push({ x: x + 0.02, y: base + bh / 2, z: z + bw / 2, h: bh, w: bw, lean: 0, c: pick(cols), spine: Math.floor(rb() * 32) });
          z += bw + 0.004;
        }
        if (rb() < 0.45 && z < zEnd - 0.2) {
          // 斜靠：上沿的左角刚好碰到前一本的侧面（占用宽度 = w·cos + h·sin），负角度 = 上端向 -z（靠向前一本）
          const bh = 0.30 + rb() * 0.12, bw = 0.045 + rb() * 0.04, a = 0.17 + rb() * 0.1, width = bw * Math.cos(a) + bh * Math.sin(a), height = bh * Math.cos(a) + bw * Math.sin(a);
          if (base + height < roof - 0.01) { books.push({ x: x + 0.02, y: base + height / 2, z: z + width / 2, h: bh, w: bw, lean: -a, c: pick(cols), spine: Math.floor(rb() * 32) }); z += width + 0.004; }
        }
        z += 0.012 + (rb() < 0.3 ? 0.07 : 0);
      }
    }
    this.shelfLight = new THREE.Color(0, 0, 0);
    const spineMat = RM.patchSpineMaterial(this.own(new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 0.62, map: this.own(RM.spineAtlas()) })), this.shelfLight, [0.10, 0.55]);
    const bookGeo = this.own(RM.bookGeometry()), spineAttr = new Float32Array(books.length * 4);
    const inst = new THREE.InstancedMesh(bookGeo, spineMat, books.length);
    const M4 = new THREE.Matrix4(), Q = new THREE.Quaternion(), E = new THREE.Euler(), S3 = new THREE.Vector3(), P3 = new THREE.Vector3(), C = new THREE.Color();
    books.forEach((b, k) => {
      E.set(b.lean, 0, 0); Q.setFromEuler(E); P3.set(b.x, b.y, b.z); S3.set(d * 0.78, b.h, b.w); M4.compose(P3, Q, S3); inst.setMatrixAt(k, M4); inst.setColorAt(k, C.set(b.c));
      const col = b.spine % RM.SPINES.cols, row = Math.floor(b.spine / RM.SPINES.cols), sx = 1 / RM.SPINES.cols, sy = 1 / RM.SPINES.rows;
      spineAttr.set([col * sx, 1 - (row + 1) * sy, sx, sy], k * 4);
    });
    bookGeo.setAttribute('aSpine', new THREE.InstancedBufferAttribute(spineAttr, 4));
    inst.castShadow = true; inst.receiveShadow = true; g.add(inst);
    this.books = inst; this.bookColors = cols;
    // 层板灯：核验文献时才亮。四条细灯带嵌在层板前沿（合成一个网格），书脊和背板跟着亮，地上落一片暖光；不增加真正的灯
    const strips = [1, 2, 3, 4].map((s) => new THREE.BoxGeometry(0.008, 0.016, z1 - z0 - 0.07).translate(SHELF.x1 + 0.003, (s < 4 ? 0.06 + s * 0.55 : h - 0.02) + 0.009, (z0 + z1) / 2));
    this.shelfStrip = new THREE.Mesh(this.own(mergeGeometries(strips)), this.own(new THREE.MeshBasicMaterial({ transparent: true, toneMapped: false }))); strips.forEach((q) => q.dispose());
    this.shelfSpill = new THREE.Mesh(this.own(new THREE.PlaneGeometry(1.5, z1 - z0 + 0.7)), this.own(new THREE.MeshBasicMaterial({ map: this.tex.glow, transparent: true, depthWrite: false, toneMapped: false })));
    this.shelfSpill.rotation.x = -Math.PI / 2; this.shelfSpill.position.set(SHELF.x1 + 0.42, 0.012, (z0 + z1) / 2);
    for (const q of [this.shelfStrip, this.shelfSpill]) { q.visible = false; q.userData.fx = q.userData.dynamic = true; g.add(q); }
    this.rect(x, (z0 + z1) / 2, d, z1 - z0 + 0.05);
    const wood = this.m('wood', 'wood', { roughness: 0.76 }), rail = this.m('woodDark', 'woodDark');
    const a = Math.PI * 16 / 180, run = LADDER.h * Math.tan(a);
    for (const side of [-1, 1]) this.box(0.057, LADDER.h / Math.cos(a), 0.064, rail,
      LADDER.x - run / 2, LADDER.h / 2, LADDER.z + side * LADDER.w / 2, { rz: a, r: 0.017, seg: 2 });
    for (let i = 1; i <= 5; i++) {
      const y = i * LADDER.h / 6;
      this.box(0.075, 0.044, LADDER.w, wood, LADDER.x - y * Math.tan(a), y, LADDER.z, { r: 0.012, seg: 2 });
    }
    this.rect(LADDER.x - run / 2, LADDER.z, run + 0.07, LADDER.w + 0.07);
    // v4.5 文件分拣架：木底座上三个斜插的格子（后高前低、隔板是梯形），每格正面一枚珐琅牌（✓ 已核实 / ? 存疑 / ✕ 查无，状态色 + 图案），
    // 格里斜靠着文件夹，放几份代表几条结果（最多 6 份）。材质和书架同一套：白漆板 + 原木底座。
    const s = SORT, pw = s.w - 0.02, pitch = pw / 3, pd = s.d - 0.04, hb = s.h - 0.04, hf = 0.2, y0 = 0.04, zb = s.z - pd / 2, zf = s.z + pd / 2;
    this.box(s.w, 0.04, s.d, wood, s.x, 0.02, s.z, { r: 0.016, seg: 2 });
    this.box(s.w - 0.02, 0.02, pd, mw, s.x, y0 + 0.01, s.z, { r: 0.006, seg: 2 });
    this.box(s.w - 0.02, hb - 0.02, 0.02, mw, s.x, y0 + 0.02 + (hb - 0.02) / 2, zb + 0.01, { r: 0.006, seg: 2 });
    this.box(s.w - 0.02, hf - 0.02, 0.02, mw, s.x, y0 + 0.02 + (hf - 0.02) / 2, zf - 0.01, { r: 0.006, seg: 2 });
    const panelGeo = this.own(RM.sortPanelGeometry(pd, hb, hf, 0.02));
    for (let i = 0; i <= 3; i++) { const p = new THREE.Mesh(panelGeo, mw); p.position.set(s.x + (i - 1.5) * pitch, y0, s.z); this.add(p); }
    const paper = this.m('sortPaper', 'fileB', { roughness: 0.7 });
    const enamel = [['ok', STATUS.good, '#FFFFFF'], ['unsure', STATUS.warning, '#3A2A06'], ['no', STATUS.critical, '#FFFFFF']];
    this.sortBins = enamel.map(([kind, color, ink], i) => {
      const bx = s.x + (i - 1) * pitch, tex = this.own(RM.enamelTex(kind, color, ink));
      const mat = this.own(new THREE.MeshPhysicalMaterial({ map: tex, emissive: '#ffffff', emissiveMap: tex, emissiveIntensity: 0.12, roughness: 0.32, clearcoat: 0.8, clearcoatRoughness: 0.2 }));
      const rim = new THREE.Mesh(new THREE.CylinderGeometry(0.056, 0.056, 0.008, 28), this.m('queuePost', 'brass', { roughness: 0.4, metalness: 0.7, metal: true }));
      rim.rotation.x = Math.PI / 2; rim.position.set(bx, y0 + hf / 2, zf + 0.002); this.add(rim, { cast: false });
      const disc = new THREE.Mesh(new THREE.CircleGeometry(0.05, 32), mat); disc.position.set(bx, y0 + hf / 2, zf + 0.0066); this.add(disc, { cast: false, dynamic: true });
      const tabMat = this.own(new THREE.MeshStandardMaterial({ color, roughness: 0.6 })), books = new THREE.Group(), slabs = []; this.group.add(books);
      for (let k = 0; k < 6; k++) {
        const h = 0.3 - 0.012 * k, lean = 0.2, zbot = zb + 0.02 + 0.3 * Math.sin(lean) + 0.02 + k * 0.05, cz = zbot - h / 2 * Math.sin(lean), cy = y0 + 0.02 + h / 2 * Math.cos(lean);
        const folder = this.box(pitch - 0.07, h, 0.026, paper, bx, cy, cz, { dynamic: true, cast: false, rx: -lean, r: 0.004, seg: 1, parent: books });
        const tab = this.box(0.1, 0.022, 0.028, tabMat, bx + (k % 2 ? -0.07 : 0.07), 0, 0, { dynamic: true, cast: false, r: 0.004, seg: 1, parent: folder }); tab.position.set((k % 2 ? -0.07 : 0.07), h / 2 - 0.004, 0);
        slabs.push(folder);
      }
      books.visible = false;
      return { x: bx, y: s.h + 0.02, z: s.z, books, slabs, mat };
    });
    this.rect(s.x, s.z, s.w, s.d);
    this.hotspot('shelf', [SHELF.x1 - 0.16, h + 0.1, (z0 + z1) / 2],
      [[x - d / 2, 0, z0 - 0.03], [SHELF.x1, h + 0.04, z1 + 0.03]],
      [[LADDER.x - run - 0.04, 0, LADDER.z - LADDER.w / 2], [LADDER.x + 0.04, LADDER.h, LADDER.z + LADDER.w / 2]],
      [[s.x - s.w / 2, 0, s.z - s.d / 2], [s.x + s.w / 2, s.h + 0.08, s.z + s.d / 2]]);
  }
  setSorted(counts, active = -1, glow = 0) {
    this.sortBins.forEach((bin, i) => {
      const n = counts?.[SORT_KEYS[i]];
      const k = Number.isInteger(n) && n > 0 ? Math.min(n, 6) : 0;
      bin.books.visible = k > 0; bin.slabs.forEach((m, j) => { m.visible = j < k; });
      bin.mat.emissiveIntensity = 0.12 + (active === i ? glow : 0);
    });
  }
  buildArchive() {
    const A = ARCH, g = new THREE.Group(); g.position.set(A.x, 0, A.z); this.group.add(g);
    const wh = this.m('white', 'white', { roughness: 0.55 });
    this.box(A.w, A.h, A.d, wh, 0, A.h / 2, 0, { parent: g, r: 0.03, seg: 3 });
    const drawer = this.m('drawer', 'white', { roughness: 0.5 }), metal = this.m('metal', 'metal');
    for (let r = 0; r < 2; r++) for (let c = 0; c < 2; c++) {
      this.box(A.w / 2 - 0.06, A.h / 2 - 0.06, 0.02, drawer, -A.w / 4 + c * A.w / 2, A.h / 4 + r * A.h / 2, A.d / 2 + 0.01, { parent: g, r: 0.01, seg: 2 });
      this.box(0.18, 0.025, 0.025, metal, -A.w / 4 + c * A.w / 2, A.h / 4 + r * A.h / 2 + 0.08, A.d / 2 + 0.03, { parent: g, r: 0.01, seg: 1 });
    }
    // 一摞文件夹：颜色走主题令牌（黑曜里是低明度的封面和石墨灰的纸，不会像自己在发光）
    const fc = ['fileA', 'fileB', 'fileC', 'fileA', 'fileB'];
    for (let i = 0; i < 5; i++) { const f = this.box(0.34, 0.025, 0.25, this.m(fc[i], fc[i], { roughness: 0.6 }), -0.35, A.h + 0.013 + i * 0.026, 0, { parent: g, dynamic: true }); f.rotation.y = (i % 2 ? 1 : -1) * 0.06; }
    this.buildCactus(g, 0.42, A.h, 0);
    this.rect(A.x, A.z, A.w, A.d);
    this.hotspot('archive', [A.x, A.h + 0.46, A.z], [[A.x - A.w / 2, 0, A.z - A.d / 2], [A.x + A.w / 2, A.h + 0.12, A.z + A.d / 2]]);
  }
  // 带壁厚的陶盆（口沿、内壁、土面、碎石）：返回土面高度。potKey / token 决定盆的材质（赤陶砂粒贴图）
  buildPot(parent, rTop, rBot, h, potKey, token) {
    const soilDrop = Math.min(0.045, h * 0.2);
    const potMat = this.m(potKey, token, { roughness: 0.84, map: this.potClay || (this.potClay = this.own(RM.clayTex())), side: THREE.DoubleSide });
    const pot = new THREE.Mesh(RM.potGeometry(rTop, rBot, h, 0.012 + rTop * 0.04, soilDrop), potMat); parent.add(pot); this.add(pot);
    const top = h - soilDrop, soil = new THREE.Mesh(new THREE.CircleGeometry(rTop - 0.0135 - rTop * 0.04, 40), this.m('soil', null, { color: '#4A3A2E', roughness: 1 }));
    soil.rotation.x = -Math.PI / 2; soil.position.y = top + 0.002; parent.add(soil); this.add(soil, { cast: false });
    const rg = rng(Math.round(rTop * 1000)), pm = this.m('pebble', null, { color: '#8F8A82', roughness: 0.9 });
    for (let i = 0; i < 9; i++) {
      const a = rg() * TAU, d = (0.55 + rg() * 0.38) * (rTop - 0.03), pb = new THREE.Mesh(new THREE.IcosahedronGeometry(0.007 + rg() * 0.006, 0), pm);
      pb.scale.y = 0.55; pb.position.set(Math.cos(a) * d, top + 0.004, Math.sin(a) * d); pb.rotation.set(rg() * 3, rg() * 3, 0); parent.add(pb); this.add(pb, { cast: false });
    }
    return top;
  }
  // 真实的仙人掌：赤陶盆 + 一大一小两颗球状仙人掌（带棱、刺座、短刺），大的顶上开一朵粉花
  buildCactus(parent, px, py, pz) {
    const g = new THREE.Group(); g.position.set(px, py, pz); parent.add(g);
    const soil = this.buildPot(g, 0.1, 0.075, 0.15, 'potClay', 'pot2');
    const cm = this.m('cactus', 'leaf', { roughness: 0.78, frost: true });
    const spineMat = this.own(new THREE.MeshStandardMaterial({ color: '#EFE6CC', roughness: 0.6 })), arMat = this.own(new THREE.MeshStandardMaterial({ color: '#E3D49A', roughness: 0.8 }));
    const specs = [{ R: 0.062, H: 0.115, ribs: 12, x: -0.012, z: 0.004 }, { R: 0.03, H: 0.058, ribs: 8, x: 0.062, z: -0.036 }];
    const spines = [], ares = [], up = new THREE.Vector3(0, 1, 0), M4 = new THREE.Matrix4(), Q = new THREE.Quaternion(), D = new THREE.Vector3(), S1 = new THREE.Vector3(1, 1, 1), P = new THREE.Vector3();
    const rr = rng(808);
    for (const c of specs) {
      const body = new THREE.Mesh(RM.cactusGeometry(c.R, c.H, c.ribs, 0.13, 0.5), cm); body.position.set(c.x, soil - 0.004, c.z); g.add(body); this.add(body);
      for (const a of RM.areoles(c.R, c.H, c.ribs, 0.13, 0.5, c.ribs > 9 ? 7 : 5)) {
        const bx = c.x + a.x * 1.004, by = soil - 0.004 + a.y, bz = c.z + a.z * 1.004;
        ares.push([bx, by, bz]);
        for (let k = 0; k < 4; k++) {
          const t = (k - 1.5) * 0.36, tx = -a.nz, tz = a.nx;
          D.set(a.nx + tx * t * 0.9, 0.30 + (k % 2) * 0.35, a.nz + tz * t * 0.9).normalize();
          spines.push([bx, by, bz, D.x, D.y, D.z, 0.8 + rr() * 0.5]);
        }
      }
    }
    const spineIm = new THREE.InstancedMesh(new THREE.ConeGeometry(0.0016, 0.022, 4).translate(0, 0.011, 0), spineMat, spines.length);
    spines.forEach((s, i) => { D.set(s[3], s[4], s[5]); Q.setFromUnitVectors(up, D); P.set(s[0], s[1], s[2]); M4.compose(P, Q, S1.set(1, s[6], 1)); spineIm.setMatrixAt(i, M4); });
    const areIm = new THREE.InstancedMesh(new THREE.SphereGeometry(0.0042, 6, 4), arMat, ares.length);
    ares.forEach((a, i) => { M4.makeTranslation(...a); areIm.setMatrixAt(i, M4); });
    for (const im of [spineIm, areIm]) { im.castShadow = false; im.receiveShadow = false; im.frustumCulled = false; g.add(im); }
    // 粉色小花：五片花瓣围着一粒金黄的蕊，开在大仙人掌的顶上
    const petal = this.m('petal', null, { color: '#E9879F', roughness: 0.7 }), eye = this.m('flowerEye', null, { color: '#F2C14E', roughness: 0.6 });
    const fy = soil - 0.004 + specs[0].H - 0.004;
    for (let i = 0; i < 5; i++) {
      const a = i / 5 * TAU, p = new THREE.Mesh(new THREE.SphereGeometry(1, 10, 8), petal); p.scale.set(0.0105, 0.0035, 0.0055);
      p.position.set(specs[0].x + Math.cos(a) * 0.0105, fy + 0.004, specs[0].z + Math.sin(a) * 0.0105); p.rotation.set(0, -a, 0.35); g.add(p); this.add(p, { cast: false });
    }
    const ey = new THREE.Mesh(new THREE.SphereGeometry(0.0055, 10, 8), eye); ey.position.set(specs[0].x, fy + 0.006, specs[0].z); g.add(ey); this.add(ey, { cast: false });
  }
  leafBall(parent, x, y, z, r) {
    const lm = this.m('leaf', 'leaf', { roughness: 0.8, frost: true }), lm2 = this.m('leaf2', 'leaf2', { roughness: 0.8, frost: true });
    for (let i = 0; i < 7; i++) {
      const a = i / 7 * TAU, s = new THREE.Mesh(new THREE.SphereGeometry(r * (0.55 + (i % 3) * 0.12), 14, 10), i % 2 ? lm : lm2);
      s.position.set(x + Math.cos(a) * r * 0.55, y + ((i * 5) % 3) * r * 0.25, z + Math.sin(a) * r * 0.55); parent.add(s); this.add(s);
    }
  }
  buildPlants() {
    const g = new THREE.Group(); g.position.set(PLANT_B.x, 0, PLANT_B.z); this.group.add(g);
    // 后墙角的盆栽：连盆约 0.9 米（窗台高 0.95 米，不能比窗台还高）
    const soilB = this.buildPot(g, 0.2, 0.15, 0.3, 'potClayA', 'pot');
    const lm = this.m('leaf', 'leaf', { roughness: 0.8, frost: true }), lm2 = this.m('leaf2', 'leaf2', { roughness: 0.8, frost: true });
    for (let i = 0; i < 9; i++) {
      const a = i / 9 * TAU, tilt = 0.30 + (i % 3) * 0.085, len = 0.48 + (i % 4) * 0.065;
      const leaf = new THREE.Mesh(new THREE.SphereGeometry(1, 14, 10), i % 2 ? lm : lm2);
      leaf.scale.set(0.085, len / 2, 0.034);
      const holder = new THREE.Group(); holder.position.y = soilB - 0.01; holder.rotation.set(Math.cos(a) * tilt, 0, Math.sin(a) * tilt); g.add(holder);
      leaf.position.y = len / 2; leaf.rotation.y = a; holder.add(leaf); this.add(leaf);
    }
    this.circle(PLANT_B.x, PLANT_B.z, 0.34);
    const g2 = new THREE.Group(); g2.position.set(PLANT_S.x, 0, PLANT_S.z); this.group.add(g2);
    const soilS = this.buildPot(g2, 0.15, 0.11, 0.22, 'potClay', 'pot2');
    this.leafBall(g2, 0, soilS + 0.13, 0, 0.15);
    this.circle(PLANT_S.x, PLANT_S.z, 0.22);
  }
  setTheme(T) {
    this.T = T;
    const fm = T.floorSoft ? this.softFloorTex : this.plankTex;
    if (this.floorMat.map !== fm) { this.floorMat.map = fm; this.floorMat.needsUpdate = true; }
    // 金属的粗糙度 / 金属度和叶面白霜由材质库（MatBank.applyFinish）按主题统一处理
    this.halo.material.color.set(T.glow);
    this.drawClockFace(T); this.clockMat.emissiveIntensity = T.clockEm; this.handMat.color.set(T.clockHand);
    for (const n of this.notes) n.material.emissiveIntensity = T.noteEm;
    this.shine.material.opacity = T.shine;
    this.patch.material.map = T.patchSoft ? this.patchSoftTex : this.patchTex;
    if (this.shelfK) this.setShelf(this.shelfK);
  }
}

/* ───────── 桌子区（随成员变化重建） ───────── */
class Desks extends Builder {
  constructor(bank, room, layout) { super(bank); this.room = room; this.L = layout; this.items = {}; this.pads = {}; this.bounceM = new THREE.Matrix4(); this.bounceS = new THREE.Matrix4(); this.bounceK = new THREE.Matrix4(); this.bounceT = new THREE.Matrix4(); this.build(); }
  build() {
    const L = this.L, T = this.bank.T;
    const { x, z, r } = L.table, wood = this.m('wood', 'wood'), metal = this.m('metal', 'metal');
    const weave = this.own(canvasTex(512, 512, (g) => {
      g.fillStyle = '#efece7'; g.fillRect(0, 0, 512, 512);
      for (let radius = 2; radius < 258; radius += 4) {
        g.lineWidth = 2; g.strokeStyle = 'rgba(69,52,36,.23)'; g.beginPath(); g.arc(256, 256, radius, 0, TAU); g.stroke();
        g.setLineDash([1, 2.5]); g.strokeStyle = 'rgba(255,255,255,.82)'; g.beginPath(); g.arc(256, 256, radius + 1.4, 0, TAU); g.stroke(); g.setLineDash([]);
      }
    }));
    const grain = this.own(canvasTex(512, 512, (g) => {
      const random = rng(713); g.fillStyle = '#fff7ea'; g.fillRect(0, 0, 512, 512);
      for (let i = 0; i < 175; i++) {
        const y = random() * 512, bend = random() * 15;
        g.strokeStyle = 'rgba(104,75,49,' + (0.025 + random() * 0.07) + ')'; g.lineWidth = random() * 2 + 0.4;
        g.beginPath(); g.moveTo(0, y); g.bezierCurveTo(155, y + bend, 305, y - bend, 512, y + 3); g.stroke();
      }
    }));
    weave.dispose();
    const weaveMap = this.own(RM.weaveTex()); weaveMap.repeat.set(2, 2);
    this.rugFabric = this.own(new THREE.MeshStandardMaterial({ color: T.rug, roughness: 1, map: weaveMap }));
    this.rugCordMat = this.own(new THREE.MeshStandardMaterial({ color: T.rugEdge, roughness: 0.96 }));
    this.tableWood = this.own(new THREE.MeshStandardMaterial({ color: T.wood, roughness: 0.66, map: grain }));
    const meshAt = (geo, mat, px, py, pz, parent = this.group, dynamic = false) => {
      const m = new THREE.Mesh(geo, mat); m.position.set(px, py, pz); return this.add(m, { parent, dynamic });
    };
    // v4.5 地毯：和墙平行的圆角方形，细密平织羊毛，离边 6.5 厘米一圈同色系包边线
    const rugG = RM.rugGeometry(L.rug.a, L.rug.n, RUG_TOP, 0.065);
    this.own(rugG.body); this.own(rugG.cord);
    const rug = meshAt(rugG.body, this.rugFabric, x, 0, z); rug.castShadow = false;
    const cord = meshAt(rugG.cord, this.rugCordMat, x, RUG_TOP - 0.0012, z); cord.castShadow = false;
    const topEdge = [[0.01,-0.055],[r-0.024,-0.055],[r-0.006,-0.047],[r,-0.032],[r,-0.018],[r-0.014,-0.004],[r-0.024,0]];
    meshAt(new THREE.LatheGeometry(topEdge.map(([radius, y]) => new THREE.Vector2(radius, y)), 96), wood, x, DESK.h, z);
    const top = meshAt(new THREE.CircleGeometry(r - 0.023, 96), this.tableWood, x, DESK.h, z); top.rotation.x = -Math.PI / 2;
    for (let i = 0; i < 4; i++) {
      const a = AZ + i * Math.PI / 2;
      meshAt(new THREE.CylinderGeometry(0.074, 0.056, 0.36, 16), wood, x + Math.sin(a) * r * 0.72, 0.203, z + Math.cos(a) * r * 0.72);
    }
    this.circle(x, z, r); this.circle(L.userSeat.chairX, L.userSeat.chairZ, RM.CHAIR.ro);

    // 圆罩的外壳、灯芯和桌面光池独立受光，深色主题仍能看见木纹。
    // v4.10.8 吊灯整体上移 0.6 米（灯线顶端不动），任何人数、站着或戴皇冠时灯罩都不压远端座位的头；点光源随之上移、加强，
    // 光池和暖光圈保持原来的观感。挂高后它的影子会落到地板上一块没来由的位置，所以吊灯不投影。
    const shade = this.m('pendantShade', 'shade', { roughness: 0.48, metalness: 0.16, side: THREE.DoubleSide });
    const profile = [[0.29,0],[0.299,0.022],[0.278,0.066],[0.22,0.143],[0.14,0.196],[0.073,0.217]];
    meshAt(new THREE.LatheGeometry(profile.map(([r, h]) => new THREE.Vector2(r, h)), 40), shade, x, 2.75, z).castShadow = false;
    meshAt(new THREE.CylinderGeometry(0.067, 0.068, 0.12, 20), wood, x, 3, z).castShadow = false;
    meshAt(new THREE.CylinderGeometry(0.009, 0.009, 0.95, 10), metal, x, 3.52, z).castShadow = false;
    this.diffuser = this.own(new THREE.MeshStandardMaterial({ color: '#FFF3D9', emissive: '#FFC97A', roughness: 0.65 }));
    meshAt(new THREE.CylinderGeometry(0.28, 0.253, 0.029, 48), this.diffuser, x, 2.747, z).castShadow = false;
    this.lampLight = new THREE.PointLight('#FFCB8E', 1, 4.8, 2); this.lampLight.position.set(x, 2.54, z); this.group.add(this.lampLight);
    this.poolMat = this.own(new THREE.MeshBasicMaterial({ map: this.room.tex.pool, color: '#FFBD75', transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false }));
    const pool = meshAt(new THREE.CircleGeometry(r * 0.99, 72), this.poolMat, x, DESK.h + 0.002, z);
    pool.rotation.x = -Math.PI / 2; pool.castShadow = false; pool.userData.fx = true;
    // v4.5 冷暖光比：吊灯在地毯上洒一大圈柔和的暖光（亮度跟着吊灯走，夜间熄灯就淡掉），房间四角没有它，相对就偏冷
    this.warmMat = this.own(new THREE.MeshBasicMaterial({ map: this.room.tex.pool, color: T.warmColor, transparent: true, opacity: 0, depthWrite: false, toneMapped: false, blending: T.coneAdd ? THREE.AdditiveBlending : THREE.NormalBlending }));
    const warm = meshAt(new THREE.CircleGeometry(L.rug.a * 1.25, 64), this.warmMat, x, RUG_TOP + 0.003, z);
    warm.rotation.x = -Math.PI / 2; warm.castShadow = false; warm.userData.fx = true; warm.renderOrder = 1;
    const arcGeo = new THREE.RingGeometry(r * 0.51, r * 0.53, 80);
    this.talkArc = meshAt(arcGeo, this.own(new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false, toneMapped: false })), x, DESK.h + 0.006, z);
    this.talkArc.rotation.x = -Math.PI / 2; this.talkArc.castShadow = false; this.talkArc.visible = false; this.talkArc.userData.fx = true;

    // 转椅和合盖各自只更新实例矩阵，九把椅子共用同一套几何。
    const allIds = [null, ...L.ids], batch = (geo, mat) => {
      const m = this.own(new THREE.InstancedMesh(geo, mat, allIds.length));
      m.instanceMatrix.setUsage(THREE.DynamicDrawUsage); m.frustumCulled = false; return this.add(m);
    };
    // 面料：绒面（sheen）+ 极淡的粗纺纹；颜色跟主题的地毯包边色走。主持人那把单独一套（亮一档的金色面料 + 靠背金色滚边），见 setHost
    const fabricMap = this.own(RM.fabricTex()); fabricMap.repeat.set(14, 14);
    const mkFabric = (hex) => this.own(new THREE.MeshPhysicalMaterial({ color: hex, roughness: 1, sheen: 1, sheenRoughness: 0.7, sheenColor: new THREE.Color(hex).lerp(new THREE.Color('#ffffff'), 0.4), map: fabricMap }));
    const fabric = this.chairFabric = mkFabric(T.chair);
    this.hostFabric = mkFabric(T.hostFabric);
    this.hostTrimMat = this.own(new THREE.MeshStandardMaterial({ color: T.gold, roughness: 0.38, metalness: 0.55 }));
    // v4.5 重做的桶椅：靠背到扶手是连续的一整块（两端收成圆头，没有端盖也就没有楔形），坐垫完整坐在椅壳里面（边缘塞进去 3 厘米），椅脚落在地毯面上
    // 椅壳和坐垫分成两批：坐垫要单独压扁再弹回（bounce）
    const shellGeo = this.own(RM.chairShellGeometry()), cushionGeo = this.own(RM.chairCushionGeometry());
    this.chairs = batch(shellGeo, fabric); this.cushions = batch(cushionGeo, fabric); this.squash = {}; this.bounces = [];
    // 主持人椅：同一副几何，换面料 + 靠背和扶手上沿一圈金色滚边（贴着新的上沿走）。平时 count = 0，不画
    const trimGeo = this.own(RM.chairTrimGeometry());
    const one = (geo, mat) => { const m = this.own(new THREE.InstancedMesh(geo, mat, 1)); m.instanceMatrix.setUsage(THREE.DynamicDrawUsage); m.frustumCulled = false; m.count = 0; return this.add(m); };
    this.hostChair = one(shellGeo, this.hostFabric); this.hostCushion = one(cushionGeo, this.hostFabric); this.hostTrim = one(trimGeo, this.hostTrimMat);
    this.hostSlot = -1; this.chairObjs = [];
    const boosterGeo = this.own(new THREE.SphereGeometry(1, 32, 16)); this.boosters = batch(boosterGeo, fabric); this.boosterM = [];
    this.hostBooster = one(boosterGeo, this.hostFabric);   // 主持人的增高垫也用金色面料
    const legs = [];
    for (const dx of [-0.22, 0.22]) for (const dz of [-0.18, 0.18]) legs.push(new THREE.CylinderGeometry(0.035, 0.03, 0.0815, 10).translate(dx, RUG_TOP + 0.04075, dz));   // 脚底正好落在地毯面（RUG_TOP）上，脚顶塞进坐垫里
    this.feet = batch(mergeGeometries(legs), wood); legs.forEach((g) => g.dispose());
    this.lids = batch(new RoundedBoxGeometry(0.58, 0.382, 0.023, 3, 0.011).translate(0, 0.191, 0), metal);
    this.partMatrix = new THREE.Matrix4();
    for (const [slot, id] of allIds.entries()) {
      const s = id ? L.seat[id] : L.userSeat, chair = new THREE.Object3D();
      chair.position.set(s.chairX, 0, s.chairZ); chair.userData.slot = slot; this.chairObjs[slot] = chair; this.turnChair(chair, s.face, true);
      const padMatrix = new THREE.Matrix4().makeScale(0.335, Math.max(0.001, s.lift * 0.53), 0.325);
      padMatrix.setPosition(s.chairX, 0.125 + s.lift * 0.5, s.chairZ);
      this.boosters.setMatrixAt(slot, padMatrix); this.boosterM[slot] = padMatrix;
      const lap = new THREE.Group(); lap.name = 'laptop:' + (id || 'user'); this.group.add(lap); lap.rotation.y = s.face; lap.scale.setScalar(L.lapScale);
      const laptopRadius = id ? r - 0.108 * L.lapScale : r - 0.23;
      lap.position.set(x + Math.sin(s.theta) * laptopRadius, DESK.h + 0.006, z + Math.cos(s.theta) * laptopRadius);
      const keyZ = id ? -0.12 : 0;
      // 键盘靠近手的位置超出圆桌的弧边，用桌沿同材质的薄托板承托。
      if (id) this.box(0.61, 0.034, 0.53, wood, 0, -0.017, -0.055, { parent: lap, r: 0.014 });
      const kbMat = this.m('kb', 'kb'), caps = this.m('keytops', null, { color: '#E9E3D7', roughness: 0.68 });
      this.box(0.58, 0.03, 0.38 - keyZ, metal, 0, 0.015, keyZ / 2, { parent: lap, r: 0.013 });
      this.box(0.53, 0.012, 0.22, kbMat, 0, 0.034, keyZ + 0.002, { parent: lap, r: 0.005 });
      const keycaps = [];
      for (let row = 0; row < 3; row++) for (let col = 0; col < 8; col++) {
        const dx = (col - 3.5) * 0.061, dz = keyZ + (row - 1) * 0.065;
        this.box(0.049, 0.012, 0.05, caps, dx, 0.045, dz, { parent: lap, cast: false }); keycaps.push([dx, dz]);
      }
      const lid = new THREE.Group(); lap.add(lid); lid.position.set(0, 0.034, 0.163); lid.userData.slot = slot;
      lap.updateMatrix(); this.tiltLid(lid, Math.PI / 10, true);
      // 两面共享一张图集和一次绘制。非打字时不上传纹理。
      const lidTex = this.own(canvasTex(512, 168)), lidMat = this.own(new THREE.MeshBasicMaterial({ map: lidTex, transparent: true, toneMapped: false }));
      const sides = [true, false].map((inner) => {
        const g = new THREE.PlaneGeometry(0.55, 0.35), uv = g.attributes.uv;
        for (let i = 0; i < uv.count; i++) uv.setX(i, (Number(!inner) + uv.getX(i)) / 2);
        return g.rotateY(inner ? Math.PI : 0).translate(0, 0.192, inner ? -0.013 : 0.013);
      });
      meshAt(mergeGeometries(sides), lidMat, 0, 0, 0, lid).castShadow = false;
      sides.forEach((g) => g.dispose());
      if (!id) { this.user = { lid, lidTex }; continue; }
      const litKey = this.own(new THREE.MeshBasicMaterial({ toneMapped: false }));
      const strike = this.box(0.051, 0.012, 0.052, litKey, 0, 0.053, 0, { parent: lap, cast: false }); strike.visible = false;
      const ripple = meshAt(new THREE.RingGeometry(0.048, 0.055, 28), this.own(new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false, toneMapped: false })), 0.21, 0.055, keyZ - 0.064, lap);
      ripple.rotation.x = -Math.PI / 2; ripple.visible = false; ripple.castShadow = false;
      const screen = new THREE.Sprite(this.own(new THREE.SpriteMaterial({ map: this.room.tex.glow, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false })));
      screen.scale.set(0.66, 0.54, 1); screen.position.set(0, 0.27, -0.33); screen.userData.fx = true; lap.add(screen);
      const plateTex = this.own(canvasTex(256, 64));
      const plateMat = this.own(new THREE.MeshBasicMaterial({ map: plateTex, toneMapped: false, transparent: true }));
      const plate = meshAt(new THREE.PlaneGeometry(0.34, 0.085), plateMat,
        x + Math.sin(s.theta) * (r + 0.006), DESK.h - 0.031, z + Math.cos(s.theta) * (r + 0.006));
      plate.rotation.y = s.theta; plate.castShadow = false;
      const awayTex = this.own(canvasTex(256, 128));
      const away = meshAt(new THREE.PlaneGeometry(0.46, 0.23), this.own(new THREE.MeshBasicMaterial({ map: awayTex, transparent: true, toneMapped: false })), s.x, 0.43, s.z);
      away.rotation.y = AZ; away.visible = false; away.castShadow = false;
      this.items[id] = { chair, lap, lid, lidTex, lidMat, plateTex, away, awayTex, screen, keycaps, strike, litKey, ripple, tick: 0, line: 0, hit: 0, returnAt: -Infinity };
    }
    // 充电垫
    const disc = this.m('white', 'white', { roughness: 0.55 });
    for (const id of L.ids) {
      const P = L.pad[id], r = P.r;
      const pd = new THREE.Mesh(new THREE.CylinderGeometry(r, r + 0.02, 0.05, 48), disc); pd.position.set(P.x, 0.025, P.z); this.add(pd, { dynamic: true });   // 动态网格：踩上去会下沉（bounce）
      const track = new THREE.Mesh(new THREE.RingGeometry(r * 0.76, r * 0.88, 64), this.own(new THREE.MeshBasicMaterial({ color: T.padTrack, transparent: true, opacity: T.padTrackO, toneMapped: false })));
      track.rotation.x = -Math.PI / 2; track.position.set(P.x, 0.052, P.z); track.userData.fx = true; this.group.add(track);
      // 没有额度数据（还没接入）的垫子：只画一圈细细的中性环，暗主题里不会变成一个黑洞
      const none = new THREE.Mesh(new THREE.RingGeometry(r * 0.8, r * 0.84, 64), this.own(new THREE.MeshBasicMaterial({ color: T.padNone, toneMapped: false })));
      none.rotation.x = -Math.PI / 2; none.position.set(P.x, 0.052, P.z); none.visible = false; none.userData.fx = true; this.group.add(none);
      // 光环：黑曜里额度弧外面晕开一圈成员色的柔光（夜里睡在垫子上时像充电一样慢慢呼吸）
      const halo = new THREE.Mesh(new THREE.PlaneGeometry(r * 2.5, r * 2.5), this.own(new THREE.MeshBasicMaterial({ map: this.room.tex.ring, color: '#ffffff', transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false })));
      halo.rotation.x = -Math.PI / 2; halo.position.set(P.x, 0.056, P.z); halo.visible = false; halo.userData.fx = true; this.group.add(halo);
      const arcMat = this.own(new THREE.MeshBasicMaterial({ color: '#888888', toneMapped: false }));
      const arc = new THREE.Mesh(new THREE.RingGeometry(r * 0.76, r * 0.88, 64, 1, Math.PI / 2, 0.01), arcMat);
      arc.rotation.x = -Math.PI / 2; arc.position.set(P.x, 0.054, P.z); arc.visible = false; arc.userData.fx = true; this.group.add(arc);
      const parts = [pd, track, none, halo, arc]; for (const m of parts) m.userData.y0 = m.position.y;
      this.pads[id] = { arc, track, none, halo, r, k: -1, left: null, parts };
    }
    this.buildMail();
    this.buildHostLight();
    this.finalize();
    this.setHost(this.room.hostId);
  }
  // 待读回信：用户空位（θ0）旁边的桌沿上平放的小信封。最多 5 封向上叠放（每封高 4 毫米），各自绕竖轴错开 ±8°，封蜡是回答者的成员色。
  // 位置在用户笔记本的切线方向外 0.52 米，不挡它的屏幕；信封都是动态网格（不合并），到达和消失的动画由 mount 里的 tickMail 推进。
  buildMail() {
    const T = this.bank.T, { x, z, r } = this.L.table, rm = r - 0.2, ang = AZ + 0.52 / rm;
    const g = new THREE.Group(); g.position.set(x + Math.sin(ang) * rm, DESK.h, z + Math.cos(ang) * rm); g.rotation.y = ang; this.group.add(g);
    g.scale.setScalar(1.65);   // 真实尺寸（11 × 7.5 cm）在全景里只剩几个像素：整组放大到约 18 × 12 cm，叠放间距和落下高度随之放大
    this.mailGroup = g; this.mailTangent = new THREE.Vector3(Math.cos(ang), 0, -Math.sin(ang));
    const flap = this.own(canvasTex(220, 150, (c, w, h) => {
      c.fillStyle = '#ffffff'; c.fillRect(0, 0, w, h);
      c.fillStyle = 'rgba(70,56,40,0.07)'; c.beginPath(); c.moveTo(5, 5); c.lineTo(w / 2, h * 0.6); c.lineTo(w - 5, 5); c.closePath(); c.fill();   // 背面朝上：三角封舌略深一点
      c.strokeStyle = 'rgba(70,56,40,0.22)'; c.lineWidth = 2.5; c.lineJoin = 'round'; c.lineCap = 'round';
      c.beginPath(); c.moveTo(5, 5); c.lineTo(w / 2, h * 0.6); c.lineTo(w - 5, 5); c.moveTo(5, h - 5); c.lineTo(w * 0.4, h * 0.5); c.moveTo(w - 5, h - 5); c.lineTo(w * 0.6, h * 0.5); c.stroke();
      c.strokeStyle = 'rgba(70,56,40,0.12)'; c.lineWidth = 3; c.strokeRect(1.5, 1.5, w - 3, h - 3);
    }));
    flap.anisotropy = 8;
    const body = this.own(new RoundedBoxGeometry(0.11, 0.003, 0.075, 2, 0.0012)), face = this.own(new THREE.PlaneGeometry(0.108, 0.073).rotateX(-Math.PI / 2)), wax = this.own(new THREE.CylinderGeometry(0.018, 0.018, 0.0016, 28));
    const on = (m, ...rest) => { m.castShadow = m.receiveShadow = false; m.userData.dynamic = true; return m; };
    // 底下一块柔和的接触阴影（不透明度 0.22），浅色主题下信封和桌面才分得开
    const blur = this.own(canvasTex(128, 96, (c) => { c.clearRect(0, 0, 128, 96); c.shadowColor = '#000'; c.shadowBlur = 14; c.fillStyle = '#000'; c.fillRect(30, 26, 68, 44); }));
    this.mailShadowMat = this.own(new THREE.MeshBasicMaterial({ map: blur, transparent: true, opacity: 0, depthWrite: false, toneMapped: false, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 }));
    const sh = new THREE.Mesh(this.own(new THREE.PlaneGeometry(0.22, 0.165).rotateX(-Math.PI / 2)), this.mailShadowMat); sh.position.set(0.02, 0.0006, 0.02); sh.castShadow = sh.receiveShadow = false; sh.userData.dynamic = true; g.add(sh);
    this.mailSlots = [];
    for (let i = 0; i < 5; i++) {
      const mk = (o) => this.own(new THREE.MeshStandardMaterial({ roughness: 0.95, metalness: 0, transparent: true, ...o }));
      const paper = mk({ color: T.mailPaper, emissive: T.mailPaper, emissiveIntensity: T.mailEm });
      const top = mk({ color: T.mailPaper, map: flap, emissive: T.mailPaper, emissiveMap: flap, emissiveIntensity: T.mailEm, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
      const seal = mk({ color: '#c55c43', polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 });
      const slot = new THREE.Group(); slot.visible = false;
      const b = on(new THREE.Mesh(body, paper)), f = on(new THREE.Mesh(face, top)), w = on(new THREE.Mesh(wax, seal));
      f.position.y = 0.0016; w.position.set(0, 0.0024, 0.0075);   // 压在封舌尖上
      slot.add(b, f, w); g.add(slot);
      this.mailSlots.push({ g: slot, mats: [paper, top], seal });
    }
  }
  // v4.12 灯只照正在写的人：每位成员各有一束细而柔的暖光（渐变锥 + 脚下一小圈光池），亮度和位置由 setBeam 给，几个人同时写就各亮各的。
  // 真正的聚光灯和光里的浮尘只有一份，只有一束光时跟着它（setSpot）。主持人平时只有皇冠和金色的椅子。
  buildHostLight() {
    const T = this.bank.T, H = 2.7, N = 22, rg = rng(41), g = (this.hostFx = new THREE.Group()); g.visible = false; this.group.add(g);
    this.hl = { level: 0, H, N };
    this.hlCone = this.own(new THREE.ShaderMaterial({
      uniforms: { uI: { value: 0 }, uColor: { value: new THREE.Color(T.coneColor) } },
      vertexShader: 'varying vec2 vUv; varying vec3 vN; void main(){ vUv = uv; vN = normalize(normalMatrix * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'uniform float uI; uniform vec3 uColor; varying vec2 vUv; varying vec3 vN; void main(){ float h = vUv.y; float edge = smoothstep(0.05, 0.7, abs(vN.z)); float fall = smoothstep(0.0, 0.18, h) * (1.0 - smoothstep(0.45, 1.0, h)) * (0.4 + 0.6 * h); gl_FragColor = vec4(uColor, uI * edge * fall); }',
      transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
    }));
    this.hlPoolMat = this.own(new THREE.MeshBasicMaterial({ map: this.room.tex.pool, color: T.poolColor, transparent: true, opacity: 0, depthWrite: false, toneMapped: false }));
    const coneGeo = this.own(new THREE.CylinderGeometry(0.03, 0.36, H, 40, 1, true)), poolGeo = this.own(new THREE.CircleGeometry(0.78, 48).rotateX(-Math.PI / 2));
    this.beams = {};
    for (const [i, id] of this.L.ids.entries()) {
      const b = new THREE.Group(), cone = new THREE.Mesh(coneGeo, i ? this.own(this.hlCone.clone()) : this.hlCone), pool = new THREE.Mesh(poolGeo, i ? this.own(this.hlPoolMat.clone()) : this.hlPoolMat);
      cone.position.y = H / 2; cone.renderOrder = 5; pool.position.y = 0.006; pool.renderOrder = 1; cone.userData.fx = pool.userData.fx = true;
      b.add(cone, pool); b.visible = false; this.group.add(b); this.beams[id] = { g: b, cone: cone.material, pool: pool.material, k: 0 };
    }
    const pos = new Float32Array(N * 3), ph = new Float32Array(N);
    this.hlSeeds = Array.from({ length: N }, () => ({ a: rg() * TAU, rr: Math.sqrt(rg()) * 0.8, y: rg(), sp: 0.03 + rg() * 0.05, w: 0.6 + rg() * 1.2 }));
    for (let i = 0; i < N; i++) ph[i] = rg();
    const dg = this.own(new THREE.BufferGeometry()); dg.setAttribute('position', new THREE.BufferAttribute(pos, 3)); dg.setAttribute('aPh', new THREE.BufferAttribute(ph, 1));
    this.hlDust = this.own(new THREE.ShaderMaterial({
      uniforms: { uI: { value: 0 }, uT: { value: 0 }, uPx: this.room.dustPx, uColor: { value: new THREE.Color(T.dustColor) } },
      vertexShader: 'attribute float aPh; uniform float uT; uniform float uPx; varying float vA; void main(){ gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); vA = 0.35 + 0.65 * (0.5 + 0.5 * sin(uT * (0.8 + aPh) + aPh * 6.283)); gl_PointSize = (1.5 + 2.0 * fract(aPh * 7.31)) * uPx; }',
      fragmentShader: 'uniform float uI; uniform vec3 uColor; varying float vA; void main(){ float d = length(gl_PointCoord - 0.5); float a = smoothstep(0.5, 0.05, d); gl_FragColor = vec4(uColor, a * vA * uI); }',
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    }));
    this.hlDustPts = new THREE.Points(dg, this.hlDust); this.hlDustPts.frustumCulled = false; this.hlDustPts.userData.fx = true; g.add(this.hlDustPts);
    this.hlSpot = new THREE.SpotLight(T.spot, 0, 0, 0.2, 0.95, 1.0); this.hlSpot.position.set(0, 4.4, 0); g.add(this.hlSpot, this.hlSpot.target);
    this.applyHostTheme(T);
  }
  // 暗主题用加法混合（发光），亮主题用正常混合的暖色（白底上加法看不出来）
  applyHostTheme(T) {
    const add = !!T.coneAdd;
    this.hlDust.uniforms.uColor.value.set(T.dustColor); this.hlSpot.color.set(T.spot);
    for (const b of Object.values(this.beams)) { b.cone.uniforms.uColor.value.set(T.coneColor); b.pool.color.set(T.poolColor); if (b.shown > 0) { b.cone.uniforms.uI.value = T.coneI * 0.75 * b.shown; b.pool.opacity = T.poolI * 0.7 * b.shown; } }
    for (const m of [this.hlDust, ...Object.values(this.beams).flatMap((b) => [b.cone, b.pool])]) { m.blending = add ? THREE.AdditiveBlending : THREE.NormalBlending; m.needsUpdate = true; }
    this.hlTheme = T; this.setSpot(this.hl.level);
  }
  // 一位成员的那束光：亮度 0–1（0 不画，1 是站在椅子上总结），照在地面的哪一点
  setBeam(id, k, x, y, z) {
    const b = this.beams[id]; if (!b) return;
    b.k = k; b.g.visible = k > 0.003; if (!b.g.visible) return;
    b.g.position.set(x, y, z);
    if (b.shown !== k) { const T = this.hlTheme; b.shown = k; b.cone.uniforms.uI.value = T.coneI * 0.75 * k; b.pool.opacity = T.poolI * 0.7 * k; }
  }
  setSpot(k, x, z) {
    const T = this.hlTheme; this.hl.level = k; this.hostFx.visible = k > 0.003;
    if (x != null) this.hostFx.position.set(x, 0, z);
    this.hlDust.uniforms.uI.value = T.dustI * 0.8 * k; this.hlSpot.intensity = T.spotI * 0.45 * k;
  }
  // 桌面和地毯上那片暖光跟着吊灯的亮度走
  setWarm() { this.warmMat.opacity = this.bank.T.warmI * clamp(this.lampLight.intensity / (this.bank.T.dark ? 7.36 : 2.64), 0, 1.15); }
  tickHost(dt, t, reduced) {
    if (this.bounces.length) this.tickBounce(dt);
    this.setWarm();
    const h = this.hl;
    this.hlDust.uniforms.uT.value = t;
    this.hlDustPts.visible = this.hostFx.visible && document.hasFocus() && !reduced;
    if (this.hlDustPts.visible) {
      const pos = this.hlDustPts.geometry.attributes.position;
      for (let i = 0; i < h.N; i++) {
        const s = this.hlSeeds[i]; s.y = (s.y + s.sp * dt / h.H * 1.6) % 1;
        const y = RUG_TOP + 0.1 + s.y * (h.H - 0.4), rad = lerp(0.34, 0.04, (y - RUG_TOP) / h.H) * s.rr, a = s.a + Math.sin(t * 0.21 * s.w + i) * 0.35;
        pos.setXYZ(i, Math.cos(a) * rad, y, Math.sin(a) * rad);
      }
      pos.needsUpdate = true;
    }
  }
  turnChair(chair, angle, force = false) {
    if (!force && Math.abs(angle - chair.rotation.y) < 0.00001) return;
    chair.rotation.y = angle; chair.updateMatrix();
    const slot = chair.userData.slot, host = slot === this.hostSlot;
    const bm = this.boosterM[slot];
    if (bm) { this.boosters.setMatrixAt(slot, host ? ZERO_M : bm); this.boosters.instanceMatrix.needsUpdate = true; if (host) { this.hostBooster.setMatrixAt(0, bm); this.hostBooster.instanceMatrix.needsUpdate = true; } }
    const sq = this.squash[slot] || 0, cm =sq ? this.cushionMatrix(chair.matrix, sq) : chair.matrix;
    for (const [batch, mat] of [[this.chairs, chair.matrix], [this.cushions, cm], [this.feet, chair.matrix]]) {
      batch.setMatrixAt(slot, host && batch !== this.feet ? ZERO_M : mat); batch.instanceMatrix.needsUpdate = true;
    }
    if (host) for (const [batch, mat] of [[this.hostChair, chair.matrix], [this.hostCushion, cm], [this.hostTrim, chair.matrix]]) { batch.setMatrixAt(0, mat); batch.instanceMatrix.needsUpdate = true; }
  }
  // 坐垫压扁：以坐垫底面为基准，在高度方向缩到 1 - 0.16·s（s 可以略小于 0 = 回弹时稍微鼓起一点）
  cushionMatrix(m, s) { const y0 = CHAIR_CUSHION_BASE; return this.bounceM.copy(m).multiply(this.bounceS.makeTranslation(0, y0, 0)).multiply(this.bounceK.makeScale(1, 1 - 0.2 * s, 1)).multiply(this.bounceT.makeTranslation(0, -y0, 0)); }
  // v4.5 给 A 的接口：desks.bounce('chair', 槽位号) —— 椅子坐垫被坐下时压扁再弹回；desks.bounce('pad', 成员 id) —— 充电垫被踩上时轻轻下沉再回来。
  // 时长和弹簧曲线取自 Motion（慢速时长 + snappy 弹簧），减少动态时不动。动画由 tickHost 推进；desks.animating() 为真时请保持渲染循环转起来。
  bounce(kind, key) {
    if (Motion.reduced) return;
    if (window.__bounceLog) window.__bounceLog.push(kind + ':' + key + '@' + Math.round(performance.now()));   // 调试：eval 里先建 window.__bounceLog = [] 就能看到真实事件
    const id = kind + ':' + key, old = this.bounces.find((b) => b.id === id);
    if (old) old.age = 0; else this.bounces.push({ id, kind, key, age: 0 });
  }
  animating() { return this.bounces.length > 0; }
  tickBounce(dt) {
    const T = Motion.dur.slow / 1000, down = 0.3;
    for (let i = this.bounces.length - 1; i >= 0; i--) {
      const b = this.bounces[i]; b.age += dt;
      const u = clamp(b.age / T, 0, 1), s = u < down ? Motion.ease.decelerate(u / down) : 1 - Motion.ease.snappy((u - down) / (1 - down));
      const done = u >= 1, v = done ? 0 : s;
      if (b.kind === 'chair') { this.squash[b.key] = v; const c = this.chairObjs[b.key]; if (c) this.turnChair(c, c.rotation.y, true); }
      else { const p = this.pads[b.key]; if (p) for (const m of p.parts) m.position.y = m.userData.y0 - 0.02 * v; }
      if (done) this.bounces.splice(i, 1);
    }
  }
  // 主持人的椅子：换成金色面料 + 靠背金色滚边，和别人明显不同。id 是成员 id，null = 没有主持人（全部恢复）。用户席（slot 0）不参与。
  // 椅子转向（turnChair）照常工作；这里只是把那把椅子从普通批次里摘出来、放进单独的主持人批次。
  setHost(id) {
    this.room.hostId = id || null;   // 桌子区因成员变化重建时，新的一批自动沿用
    const slot = id && this.items[id] ? this.items[id].chair.userData.slot : -1;
    if (slot === this.hostSlot) return;
    const prev = this.hostSlot; this.hostSlot = slot;
    this.hostChair.count = this.hostCushion.count = this.hostTrim.count = this.hostBooster.count = slot < 0 ? 0 : 1;
    for (const s of [prev, slot]) { const c = s >= 0 ? this.chairObjs[s] : null; if (c) this.turnChair(c, c.rotation.y, true); }
  }
  tiltLid(lid, angle, force = false) {
    if (!force && Math.abs(angle - lid.rotation.x) < 0.00001) return;
    lid.rotation.x = angle; lid.position.y = 0.034 + 0.029 * clamp(-angle * 4 / Math.PI - 1, 0, 1); lid.updateMatrix();   // 快合上时抬高一点，盖在键帽上面，不会被键帽顶穿
    this.lids.setMatrixAt(lid.userData.slot, this.partMatrix.multiplyMatrices(lid.parent.matrix, lid.matrix));
    this.lids.instanceMatrix.needsUpdate = true;
  }
  setPad(id, left, color) {
    const p = this.pads[id]; if (!p) return;
    const k = left == null ? 0 : Math.max(0.02, Math.min(1, left / 100));
    if (p.k !== k) { p.k = k; p.arc.geometry.dispose(); p.arc.geometry = new THREE.RingGeometry(p.r * 0.76, p.r * 0.88, 64, 1, Math.PI / 2 - TAU * k, TAU * k); }
    p.arc.visible = p.track.visible = left != null; p.none.visible = left == null; p.left = left;
    const c = left != null && left < 15 ? Pal.status('critical') : color;
    p.arc.material.color.set(c); p.halo.material.color.set(c);
  }
  setTheme(T) {
    this.applyHostTheme(T);
    this.warmMat.color.set(T.warmColor); this.warmMat.blending = T.coneAdd ? THREE.AdditiveBlending : THREE.NormalBlending; this.warmMat.needsUpdate = true;
    for (const id in this.pads) { const p = this.pads[id]; p.track.material.color.set(T.padTrack); p.track.material.opacity = T.padTrackO; p.none.material.color.set(T.padNone); }
    this.tableWood.color.set(T.wood); this.rugFabric.color.set(T.rug); this.rugCordMat.color.set(T.rugEdge);
    for (const [m, hex] of [[this.chairFabric, T.chair], [this.hostFabric, T.hostFabric]]) { m.color.set(hex); m.sheenColor.set(hex).lerp(WHITE_C, 0.4); }
    this.hostTrimMat.color.set(T.gold);
    for (const sl of this.mailSlots || []) for (const m of sl.mats) { m.color.set(T.mailPaper); m.emissive.set(T.mailPaper); m.emissiveIntensity = T.mailEm; }
  }
}

/* ───────── 导航：占用网格（0.1 米一格）+ A* + 拉直 + 圆角平滑 ───────── */
const CELL = 0.1;
const DIRS = [[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [1, 1, Math.SQRT2], [1, -1, Math.SQRT2], [-1, 1, Math.SQRT2], [-1, -1, Math.SQRT2]];
class Nav {
  constructor() {
    this.nx = Math.round((ROOM.x1 - ROOM.x0) / CELL); this.nz = Math.round((ROOM.z1 - ROOM.z0) / CELL);
    const N = this.nx * this.nz;
    this.base = new Uint8Array(N); this.baseStage = new Uint8Array(N); this.work = new Uint8Array(N); this.G = new Float32Array(N); this.came = new Int32Array(N); this.closed = new Uint8Array(N);
    this.hc = new Int32Array(N * 8); this.hf = new Float32Array(N * 8); this.obs = []; this.R = 0.36;
  }
  build(obs, R, seats) {
    this.obs = obs; this.R = R; this.Rp = R + 0.025;
    this.chairs = Object.entries(seats).map(([id, s]) => ({ id, x: s.chairX, z: s.chairZ, r: RM.CHAIR.ro, theta: s.theta }));
    for (let j = 0; j < this.nz; j++) for (let i = 0; i < this.nx; i++) {
      const x = ROOM.x0 + (i + 0.5) * CELL, z = ROOM.z0 + (j + 0.5) * CELL, k = j * this.nx + i;
      this.base[k] = this.clear(x, z) < this.Rp ? 1 : 0;
    }
  }
  // 到最近障碍（家具的真实占地、墙、地台边）的距离
  clear(x, z, extra) {
    let d = Math.min(x - ROOM.x0, ROOM.x1 - x, z - ROOM.z0, ROOM.z1 - z);
    for (const o of this.obs) {
      let e;
      if (o.r != null) e = Math.hypot(x - o.x, z - o.z) - o.r;
      else { const dx = Math.abs(x - o.x) - o.hw, dz = Math.abs(z - o.z) - o.hd; e = dx > 0 || dz > 0 ? Math.hypot(Math.max(dx, 0), Math.max(dz, 0)) : Math.max(dx, dz); }
      if (e < d) d = e;
    }
    if (extra) for (const o of extra) { const e = Math.hypot(x - o.x, z - o.z) - o.r; if (e < d) d = e; }
    return d;
  }
  cell(x, z) { const i = clamp(Math.floor((x - ROOM.x0) / CELL), 0, this.nx - 1), j = clamp(Math.floor((z - ROOM.z0) / CELL), 0, this.nz - 1); return j * this.nx + i; }
  center(c) { return [ROOM.x0 + ((c % this.nx) + 0.5) * CELL, ROOM.z0 + (Math.floor(c / this.nx) + 0.5) * CELL]; }
  nearestFree(w, c) {
    if (!w[c]) return c;
    const ci = c % this.nx, cj = Math.floor(c / this.nx);
    let best = -1, bd = 1e9;
    for (let rad = 1; rad <= 14 && best < 0; rad++) for (let dj = -rad; dj <= rad; dj++) for (let di = -rad; di <= rad; di++) {
      if (Math.max(Math.abs(di), Math.abs(dj)) !== rad) continue;
      const i = ci + di, j = cj + dj; if (i < 0 || j < 0 || i >= this.nx || j >= this.nz) continue;
      const n = j * this.nx + i; if (w[n]) continue; const d = di * di + dj * dj; if (d < bd) { bd = d; best = n; }
    }
    return best;
  }
  astar(w, s, goal) {
    const nx = this.nx, nz = this.nz, G = this.G, came = this.came, closed = this.closed, hc = this.hc, hf = this.hf;
    G.fill(Infinity); closed.fill(0); came.fill(-1);
    const gx = goal % nx, gz = Math.floor(goal / nx);
    const H = (c) => { const dx = Math.abs(c % nx - gx), dz = Math.abs(Math.floor(c / nx) - gz); return ((dx + dz) + (Math.SQRT2 - 2) * Math.min(dx, dz)) * 1.001; };
    let size = 0;
    const push = (c, f) => { if (size >= hc.length) return; let i = size++; while (i > 0) { const p = (i - 1) >> 1; if (hf[p] <= f) break; hc[i] = hc[p]; hf[i] = hf[p]; i = p; } hc[i] = c; hf[i] = f; };
    const pop = () => { const top = hc[0]; const lc = hc[--size], lf = hf[size]; let i = 0; for (;;) { let l = 2 * i + 1; if (l >= size) break; if (l + 1 < size && hf[l + 1] < hf[l]) l++; if (hf[l] >= lf) break; hc[i] = hc[l]; hf[i] = hf[l]; i = l; } hc[i] = lc; hf[i] = lf; return top; };
    G[s] = 0; push(s, H(s));
    while (size) {
      const c = pop(); if (c === goal) break; if (closed[c]) continue; closed[c] = 1;
      const cx = c % nx, cz = Math.floor(c / nx);
      for (const [dx, dz, cost] of DIRS) {
        const x = cx + dx, z = cz + dz; if (x < 0 || z < 0 || x >= nx || z >= nz) continue;
        const n = z * nx + x; if (w[n] || closed[n]) continue;
        if (dx && dz && (w[cz * nx + x] || w[z * nx + cx])) continue;   // 斜着走不许切墙角
        const ng = G[c] + cost; if (ng < G[n]) { G[n] = ng; came[n] = c; push(n, ng + H(n)); }
      }
    }
    if (G[goal] === Infinity) return null;
    const out = []; for (let c = goal; c !== -1; c = came[c]) out.push(c); out.reverse(); return out;
  }
  los(a, b, r, extra) {
    const L = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(1, Math.ceil(L / 0.025));
    for (let k = 1; k < n; k++) { const t = k / n; if (this.clear(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, extra) < r + 0.004) return false; }
    return true;
  }
  // 规划一条路：返回按 2.5 厘米采样的平滑路线 {xs, zs, cum, vm, len, n, at(s)}
  plan(ax, az, bx, bz, r, people, owner) {
    const extra = this.chairs.concat(people || []), start = [ax, az], end = [bx, bz];
    if (Math.hypot(ax - bx, az - bz) < .001 && this.clear(ax, az) >= r) return this.smooth([start, end], r, extra);
    // 只有本人进出座位才开放椅面的径向短段；其余路段连自己的空椅也绕开。
    // 真的坐着、或正沿椅子的朝向进出，才算在座位里；只是挨着椅子站，从那里按普通空地走，不能横穿椅面。
    const seated = (c, x, z) => {
      const dx = x - c.x, dz = z - c.z, sn = Math.sin(c.theta), cs = Math.cos(c.theta);
      return Math.hypot(dx, dz) < c.r + r && Math.abs(dx * cs - dz * sn) < .12 && dx * sn + dz * cs > -.12;
    };
    const gate = (x, z) => {
      const chair = this.chairs.find((c) => (c.id === owner || Array.isArray(owner) && owner.includes(c.id)) && seated(c, x, z));
      if (!chair) return null;
      const d = chair.r + r + .09;
      return [chair.x + Math.sin(chair.theta) * d, chair.z + Math.cos(chair.theta) * d];
    };
    const exit = gate(ax, az), entry = gate(bx, bz);
    if (people?.some((p) => Math.hypot(bx - p.x, bz - p.z) < p.r + r)) return null;
    if (exit) [ax, az] = exit;
    if (entry) [bx, bz] = entry;
    if (exit && this.clear(ax, az, extra) < r + .004 || entry && this.clear(bx, bz, extra) < r + .004) return null;
    const w = this.work; w.set(this.base);
    if (extra && extra.length) for (const o of extra) {
      const rr = o.r + r + 0.02, i0 = Math.floor((o.x - rr - ROOM.x0) / CELL), i1 = Math.floor((o.x + rr - ROOM.x0) / CELL), j0 = Math.floor((o.z - rr - ROOM.z0) / CELL), j1 = Math.floor((o.z + rr - ROOM.z0) / CELL);
      for (let j = Math.max(0, j0); j <= Math.min(this.nz - 1, j1); j++) for (let i = Math.max(0, i0); i <= Math.min(this.nx - 1, i1); i++) { const [cx, cz] = this.center(j * this.nx + i); if (Math.hypot(cx - o.x, cz - o.z) < rr) w[j * this.nx + i] = 1; }
    }
    const s = this.nearestFree(w, this.cell(ax, az)), g = this.nearestFree(w, this.cell(bx, bz));
    if (s < 0 || g < 0) return null;
    const cells = s === g ? [s] : this.astar(w, s, g); if (!cells) return null;
    const pts = [[ax, az]]; for (const c of cells) pts.push(this.center(c));
    // 被挡的目标留在最后一个可达空格；到站也使用这条路线的终点。
    const exact = this.clear(bx, bz, extra) >= r + .004 && this.los(pts[pts.length - 1], [bx, bz], r, extra);
    if (exact) pts.push([bx, bz]);
    else if (entry) return null;
    // 拉直：从当前锚点往前看，能直接走到的最远的点就连过去
    const out = [pts[0]]; let i = 0;
    while (i < pts.length - 1) { let j = i + 1; while (j + 1 < pts.length && this.los(out[out.length - 1], pts[j + 1], r, extra)) j++; out.push(pts[j]); i = j; }
    // 去掉几乎重合的点
    const simp = [out[0]]; for (let k = 1; k < out.length; k++) { const p = simp[simp.length - 1]; if (Math.hypot(out[k][0] - p[0], out[k][1] - p[1]) > 0.02 || k === out.length - 1) simp.push(out[k]); }
    if (simp.length >= 2 && Math.hypot(simp[simp.length - 1][0] - simp[simp.length - 2][0], simp[simp.length - 1][1] - simp[simp.length - 2][1]) < 0.02 && simp.length > 2) simp.splice(simp.length - 2, 1);
    if (exit) simp.unshift(start);
    if (entry) simp.push(end);
    return this.smooth(simp, r, extra);
  }
  // 圆角：每个拐角试一段圆弧（半径从 0.45 米起），圆弧离家具太近就减半，实在不行保留尖角
  smooth(V, r, extra) {
    const n = V.length, xs = [V[0][0]], zs = [V[0][1]];
    const pushTo = (x, z) => { const px = xs[xs.length - 1], pz = zs[zs.length - 1], L = Math.hypot(x - px, z - pz); if (L < 1e-4) return; const m = Math.max(1, Math.ceil(L / 0.025)); for (let k = 1; k <= m; k++) { xs.push(px + (x - px) * k / m); zs.push(pz + (z - pz) * k / m); } };
    for (let k = 1; k < n - 1; k++) {
      const A = V[k - 1], B = V[k], C = V[k + 1];
      const l1 = Math.hypot(B[0] - A[0], B[1] - A[1]), l2 = Math.hypot(C[0] - B[0], C[1] - B[1]);
      if (l1 < 1e-4 || l2 < 1e-4) continue;
      const d1 = [(B[0] - A[0]) / l1, (B[1] - A[1]) / l1], d2 = [(C[0] - B[0]) / l2, (C[1] - B[1]) / l2];
      const dotp = clamp(d1[0] * d2[0] + d1[1] * d2[1], -1, 1), theta = Math.acos(dotp);
      if (theta < 0.03) { pushTo(B[0], B[1]); continue; }
      const tMax = Math.min(l1 * (k === 1 ? 0.9 : 0.5), l2 * (k === n - 2 ? 0.9 : 0.5));
      let rho = 0.45, ok = false, arc = null;
      // 圆心在 d2 垂直于 d1 的那一侧
      let nx_ = d2[0] - d1[0] * dotp, nz_ = d2[1] - d1[1] * dotp; const nl = Math.hypot(nx_, nz_) || 1; nx_ /= nl; nz_ /= nl;
      for (let tries = 0; tries < 6 && !ok; tries++, rho *= 0.5) {
        const tl = Math.min(rho * Math.tan(theta / 2), tMax), rr = tl / Math.tan(theta / 2);
        if (rr < 0.02) break;
        const P = [B[0] - d1[0] * tl, B[1] - d1[1] * tl], Q = [B[0] + d2[0] * tl, B[1] + d2[1] * tl], O = [P[0] + nx_ * rr, P[1] + nz_ * rr];
        const a0 = Math.atan2(P[1] - O[1], P[0] - O[0]), a1 = Math.atan2(Q[1] - O[1], Q[0] - O[0]), sw = angDiff(a0, a1);
        const m = Math.max(2, Math.ceil(Math.abs(sw) * rr / 0.025)), pts = [];
        ok = true;
        for (let q = 0; q <= m; q++) { const a = a0 + sw * q / m, x = O[0] + Math.cos(a) * rr, z = O[1] + Math.sin(a) * rr; if (this.clear(x, z, extra) < r + 0.004) { ok = false; break; } pts.push([x, z]); }
        if (ok) arc = { P, pts };
      }
      if (ok && arc) { pushTo(arc.P[0], arc.P[1]); for (const p of arc.pts) pushTo(p[0], p[1]); }
      else pushTo(B[0], B[1]);
    }
    pushTo(V[n - 1][0], V[n - 1][1]);
    // 累计长度 + 每个采样点允许的最高速度（拐弯处慢、终点前慢慢停下）
    const N = xs.length, cum = new Float32Array(N), vm = new Float32Array(N);
    for (let i = 1; i < N; i++) cum[i] = cum[i - 1] + Math.hypot(xs[i] - xs[i - 1], zs[i] - zs[i - 1]);
    for (let i = 0; i < N; i++) {
      const a = Math.max(0, i - 2), b = Math.min(N - 1, i + 2);
      if (b - a < 2) { vm[i] = WALK.v; continue; }
      const h1 = Math.atan2(zs[i] - zs[a], xs[i] - xs[a]), h2 = Math.atan2(zs[b] - zs[i], xs[b] - xs[i]), ds = Math.max(0.02, cum[b] - cum[a]);
      const kap = Math.abs(angDiff(h1, h2)) / ds;
      vm[i] = Math.min(WALK.v, Math.sqrt(WALK.lat / Math.max(kap, 1e-3)));
    }
    vm[N - 1] = 0;
    for (let i = N - 2; i >= 0; i--) vm[i] = Math.min(vm[i], Math.sqrt(vm[i + 1] * vm[i + 1] + 2 * WALK.dec * (cum[i + 1] - cum[i])));
    const len = cum[N - 1];
    const idx = (s) => { let lo = 0, hi = N - 1; while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (cum[mid] <= s) lo = mid; else hi = mid; } return lo; };
    return {
      xs, zs, cum, vm, len, n: N,
      at(s) { s = clamp(s, 0, len); const i = idx(s), j = Math.min(N - 1, i + 1), seg = cum[j] - cum[i] || 1, t = (s - cum[i]) / seg; return { x: xs[i] + (xs[j] - xs[i]) * t, z: zs[i] + (zs[j] - zs[i]) * t }; },
      vmax(s) { const i = idx(clamp(s, 0, len)); return vm[i]; },
      heading(s) { const a = this.at(s - 0.06), b = this.at(s + 0.06); return Math.atan2(b.x - a.x, b.z - a.z); },
    };
  }
}
const WALK = { v: 1.15, acc: 1.6, dec: 1.4, lat: 1.5 };
// 高度：充电垫 5 厘米、椅面，走上去时平滑抬起
function heightAt(x, z, L, id) {
  const s = L.seat[id];
  return Math.max(floorAt(x, z, L), (0.12 + s.lift) * (1 - smooth01((Math.hypot(x - s.chairX, z - s.chairZ) - 0.20) / 0.19)));
}
// 影子要落在真正托着小家伙的那个面上：地面、充电垫面（不含椅子）。chairK：脚下有多少是椅面（0–1）
function floorAt(x, z, L) {
  let y = 0;
  if (L) for (const id of L.ids) { const p = L.pad[id]; y = Math.max(y, 0.05 * (1 - smooth01((Math.hypot(x - p.x, z - p.z) - p.r + 0.12) / 0.14))); }
  return y;
}
// 每帧：把软影子放回支撑面的高度（小家伙被抬高到椅面 / 梯子上时，影子不跟着抬）；越高越小越淡，坐进椅子里就不画了（不露出椅子轮廓、不和椅面抢位）。
// post = 这一帧小家伙刚更新过（它自己写了影子的大小和透明度，这里在它的基础上再收）
function fitShadow(c, L, post) {
  const p = c.root.position, floor = floorAt(p.x, p.z, L), h = Math.max(0, p.y - floor);
  c.shadow.position.y = (floor - p.y) / c.s + 0.004;
  if (!post) return;
  const m = clamp(1 - h * 3.2, 0, 1) * (1 - clamp(chairK(p.x, p.z, L) * 1.6, 0, 1)), sc = 0.7 + 0.3 * m;
  c.shadow.material.opacity *= m; c.shadow.scale.x *= sc; c.shadow.scale.y *= sc; c.shadow.visible = m > 0.01;
}
function chairK(x, z, L) {
  let k = 0;
  if (L) for (const id of L.ids) { const s = L.seat[id]; k = Math.max(k, 1 - smooth01((Math.hypot(x - s.chairX, z - s.chairZ) - 0.20) / 0.19)); }
  return k;
}

/* ───────── 撒彩纸：成员颜色的纸屑，带重力、空气阻力和飘摆，落地后躺平再慢慢消失 ───────── */
class Confetti {
  constructor(scene, max = 90) {
    this.max = max; this.p = [];
    this.mesh = new THREE.InstancedMesh(new THREE.PlaneGeometry(0.06, 0.034), new THREE.MeshStandardMaterial({ roughness: 0.55, metalness: 0, side: THREE.DoubleSide }), max);
    this.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage); this.mesh.count = 0; this.mesh.visible = false; this.mesh.frustumCulled = false; this.mesh.userData.fx = true;
    this.mesh.instanceColor = new THREE.InstancedBufferAttribute(new Float32Array(max * 3), 3);
    scene.add(this.mesh);
    this.M = new THREE.Matrix4(); this.Q = new THREE.Quaternion(); this.E = new THREE.Euler(); this.S = new THREE.Vector3(1, 1, 1); this.P = new THREE.Vector3(); this.C = new THREE.Color();
  }
  burst(x, y, z, colors, n = this.max, seed = 1) {
    const r = rng(seed);
    for (let i = 0; i < n && this.p.length < this.max; i++) {
      const a = r() * TAU, sp = 0.5 + r() * 1.3;
      this.p.push({ x: x + (r() - 0.5) * 0.2, y: y + r() * 0.1, z: z + (r() - 0.5) * 0.2, vx: Math.cos(a) * sp, vy: 1.2 + r() * 1.2, vz: Math.sin(a) * sp,
        rx: r() * TAU, ry: r() * TAU, rz: r() * TAU, wx: (r() - 0.5) * 14, wy: (r() - 0.5) * 10, wz: (r() - 0.5) * 14, ph: r() * TAU, fl: 1.5 + r() * 2.5,
        c: colors[i % colors.length], age: 0, life: 9, die: null, landed: false, s: 0.8 + r() * 0.5 });
    }
    this.mesh.visible = true;
  }
  get active() { return this.p.length > 0; }
  update(dt) {
    if (!this.p.length) { if (this.mesh.visible) { this.mesh.visible = false; this.mesh.count = 0; } return; }
    const keep = [];
    for (const q of this.p) {
      q.age += dt; if (q.age > (q.die ?? q.life)) continue;
      if (!q.landed) {
        q.vy -= 6.2 * dt;
        const drag = Math.exp(-2.0 * dt); q.vx *= drag; q.vz *= drag;
        if (q.vy < -0.65) q.vy = damp(q.vy, -0.65, 7, dt);           // 纸片下落很快就到"终端速度"（-0.65 m/s）
        q.x += (q.vx + Math.sin(q.age * q.fl * 2 + q.ph) * 0.35) * dt; q.y += q.vy * dt; q.z += (q.vz + Math.cos(q.age * q.fl * 1.7 + q.ph) * 0.3) * dt;
        q.rx += q.wx * dt; q.ry += q.wy * dt; q.rz += q.wz * dt;
        if (q.y <= 0.02) { q.y = 0.02; q.landed = true; q.rx = -Math.PI / 2; q.ry = 0; q.die = q.age + 1.0; }   // 落地躺 600ms，再 400ms 线性淡出
      }
      keep.push(q);
    }
    this.p = keep;
    const M = this.M;
    this.p.forEach((q, i) => {
      const fade = q.die != null ? clamp((q.die - q.age) / 0.4, 0, 1) : 1 - smooth01((q.age - (q.life - 0.8)) / 0.8);
      this.E.set(q.rx, q.ry, q.landed ? q.rz : q.rz); this.Q.setFromEuler(this.E);
      this.P.set(q.x, q.y, q.z); this.S.setScalar(q.s * fade);
      M.compose(this.P, this.Q, this.S); this.mesh.setMatrixAt(i, M); this.mesh.setColorAt(i, this.C.set(q.c));
    });
    this.mesh.count = this.p.length; this.mesh.instanceMatrix.needsUpdate = true; if (this.mesh.instanceColor) this.mesh.instanceColor.needsUpdate = true;
  }
}

/* ───────── 议题板 ───────── */
// 状态的颜色和记号都取自 状态.js，和面板、头顶标签是同一套。议题板自己有深有浅（夜航是白屏，黑曜是黑屏），按屏幕底色取
const ST_TONE = { run: 'run', slow: 'run', start: 'run', done: 'done', fail: 'fail', stop: 'stop', out: 'stop' };
let stColors = null;
function stateColor(kind, dark) {
  const NS = globalThis.NowState; if (!NS) return Pal.status(kind === 'fail' ? 'critical' : kind === 'queue' ? 'warning' : 'good');
  if (!stColors) {
    const read = (at) => Object.fromEntries([...(NS.CSS.split(at + '{')[1] || '').split('}')[0].matchAll(/--st-(\w+):(#\w+)/g)].map((m) => [m[1], m[2]]));
    stColors = { light: read(':root'), dark: read('[data-theme="obsidian"]') };
  }
  return stColors[dark ? 'dark' : 'light'][ST_TONE[kind] || 'wait'];
}
const markShapes = new Map();
function drawMark(g, kind, x, y, size, color, part = 'all') {
  const NS = globalThis.NowState; if (!NS) { dot(g, x, y, size * .27, color); return; }
  const key = kind + ':' + part;
  if (!markShapes.has(key)) {
    const svg = new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg">' + NS.glyph(kind, 6.4, part) + '</svg>', 'image/svg+xml'), n = (e, k) => +(e.getAttribute(k) || 0);
    markShapes.set(key, [...svg.querySelectorAll('circle,rect,path')].map((e) => {
      const p = e.localName === 'path' ? new Path2D(e.getAttribute('d')) : new Path2D();
      if (e.localName === 'circle') p.arc(n(e, 'cx'), n(e, 'cy'), n(e, 'r'), 0, TAU); else if (e.localName === 'rect') p.roundRect(n(e, 'x'), n(e, 'y'), n(e, 'width'), n(e, 'height'), n(e, 'rx'));
      return { p, fill: e.getAttribute('fill') !== 'none', w: n(e, 'stroke-width'), dash: (e.getAttribute('stroke-dasharray') || '').split(' ').filter(Boolean).map(Number), a: +(e.getAttribute('opacity') ?? 1) };
    }));
  }
  g.save(); g.translate(x, y); g.scale(size / 16, size / 16); g.lineCap = g.lineJoin = 'round'; g.fillStyle = g.strokeStyle = color; const a = g.globalAlpha;
  for (const s of markShapes.get(key)) { g.globalAlpha = a * s.a; if (s.fill) g.fill(s.p); else { g.lineWidth = s.w; g.setLineDash(s.dash); g.stroke(s.p); } }
  g.restore();
}
function boardColors(T, lit) {
  if (lit) {
    // 亮主题：白屏深字；黑曜：深色屏幕上发光的暖白字（像夜里开着的显示器），卡片是石墨灰。同样的字，发光的白底会把笔画吃细，所以白屏上的人名用深墨色、粗一档
    const dk = !!T.boardDark;
    return { bg: T.boardOn, ink: T.ink1, ink2: T.ink2, ink3: T.ink3, name: dk ? T.ink2 : T.ink1, nameW: dk ? 600 : 700, card: T.boardCard, cardsBg: T.boardCardsBg || '#F2F1EE', gold: T.gold, goldSoft: T.goldSoft,
      shadow: T.boardShadow || (T.dark ? 'rgba(10,14,30,0.22)' : 'rgba(20,24,40,0.16)'),
      tint: dk ? 'rgba(255,255,255,0.075)' : T.dark ? 'rgba(20,26,46,0.06)' : 'rgba(20,26,46,0.045)', track: dk ? 'rgba(255,255,255,0.15)' : 'rgba(20,26,46,0.32)',
      stack: dk ? '#000000' : '#8890a6', stackK: dk ? 0.3 : 0.1 };
  }
  const [r, g, b] = T.offInk; return { bg: T.boardOff, ink: `rgba(${r},${g},${b},0.6)`, ink2: `rgba(${r},${g},${b},0.42)`, ink3: `rgba(${r},${g},${b},0.3)`, tint: `rgba(${r},${g},${b},0.06)` };
}
function tape(g, cx, cy, w, h, rot, colors) {
  g.save(); g.translate(cx, cy); g.rotate(rot);
  const steps = 8;
  g.beginPath(); g.moveTo(-w / 2, -h / 2); g.lineTo(w / 2, -h / 2);
  for (let i = 1; i <= steps; i++) g.lineTo(w / 2 + (i % 2 ? 4 : 0), -h / 2 + i * h / steps);
  g.lineTo(-w / 2, h / 2);
  for (let i = 1; i <= steps; i++) g.lineTo(-w / 2 - (i % 2 ? 4 : 0), h / 2 - i * h / steps);
  g.closePath(); g.save(); g.clip();
  if (colors.length > 1) {
    const n = colors.length, sw = Math.max(24, w / (n * 2.2));
    for (let x = -w - h, k = 0; x < w; x += sw, k++) { g.fillStyle = Pal.rgba(colors[k % n], 0.8); g.beginPath(); g.moveTo(x, -h / 2); g.lineTo(x + sw, -h / 2); g.lineTo(x + sw + h * 0.7, h / 2); g.lineTo(x + h * 0.7, h / 2); g.closePath(); g.fill(); }
  } else { g.fillStyle = Pal.rgba(colors[0], 0.78); g.fillRect(-w / 2 - 6, -h / 2, w + 12, h); }
  // 和纸的纤维感：几道细细的白线 + 上沿一层高光
  g.fillStyle = 'rgba(255,255,255,0.2)'; for (let i = 0; i < 12; i++) g.fillRect(-w / 2 + ((i * 37) % w), -h / 2, 1, h);
  const gr = g.createLinearGradient(0, -h / 2, 0, h / 2); gr.addColorStop(0, 'rgba(255,255,255,0.32)'); gr.addColorStop(0.5, 'rgba(255,255,255,0.05)'); gr.addColorStop(1, 'rgba(255,255,255,0.12)'); g.fillStyle = gr; g.fillRect(-w / 2 - 6, -h / 2, w + 12, h);
  g.restore(); g.restore();
}
// 主持人的小皇冠：和面板 .mchip 里同一个图形（16×16 的路径），金色
let crownPath = null;
function crown(g, cx, cy, size, color) {
  if (!crownPath) {
    crownPath = new Path2D('M1.9 5.3 5.2 8.1 8 3.2l2.8 4.9 3.3-2.8-1.3 7H3.2z');
    crownPath.addPath(new Path2D('M4.05 12.9h7.9a.85.85 0 0 1 0 1.7h-7.9a.85.85 0 0 1 0-1.7z'));
    for (const [x, y, r] of [[8, 2.3, 1.1], [1.6, 4.6, 0.9], [14.4, 4.6, 0.9]]) { const c = new Path2D(); c.arc(x, y, r, 0, TAU); crownPath.addPath(c); }
  }
  g.save(); g.translate(cx - size / 2, cy - size / 2); g.scale(size / 16, size / 16); g.fillStyle = color; g.fill(crownPath); g.restore();
}
// 议题板上的胶囊（成员 / "+N" / "你"）：和面板的 .mchip 一个样子——圆点是成员色；主持人多一顶金色小皇冠，底色是淡金色
const CHIP = { h: 80, font: 50, pad: 32, dot: 12, gap: 16, crown: 38, sp: 18 };
function chipW(g, c) { return g.measureText(c.label).width + CHIP.pad * 2 + (c.color ? CHIP.dot * 2 + CHIP.gap : 0) + (c.mod ? CHIP.crown + 10 : 0); }
function drawChip(g, c, x, y, P) {
  const w = chipW(g, c), h = CHIP.h, cy = y + h / 2;
  g.fillStyle = c.mod ? P.goldSoft : P.tint; roundRect(g, x, y, w, h, h / 2); g.fill();
  let tx = x + CHIP.pad;
  if (c.mod) { crown(g, tx + CHIP.crown / 2, cy - 1, CHIP.crown, P.gold); tx += CHIP.crown + 10; }
  if (c.color) { dot(g, tx + CHIP.dot, cy, CHIP.dot, c.color); tx += CHIP.dot * 2 + CHIP.gap; }
  g.fillStyle = P.name; g.textBaseline = 'middle'; g.fillText(c.label, tx, cy + 2); g.textBaseline = 'alphabetic';
  return w;
}
function arrow(g, x, y, w, color) { g.save(); g.strokeStyle = color; g.lineWidth = 4; g.lineCap = 'round'; g.lineJoin = 'round'; g.beginPath(); g.moveTo(x, y); g.lineTo(x + w, y); g.moveTo(x + w - 12, y - 11); g.lineTo(x + w, y); g.lineTo(x + w - 12, y + 11); g.stroke(); g.restore(); }
// 一行胶囊：放不下时余下的合成一枚「+N」，第一枚（主持人 / 提问的人）永远留着
function chipRow(g, chips, x0, y, maxW, P) {
  g.font = F(P.nameW, CHIP.font);
  const items = chips.map((c) => (c.arrow ? { arrow: true, w: 56 } : { ...c, w: chipW(g, c) }));
  const span = (k) => items.slice(0, k).reduce((a, it) => a + it.w, 0) + Math.max(0, k - 1) * CHIP.sp;
  let n = items.length;
  if (span(n) > maxW) for (n = items.length - 1; n > 1; n--) if (span(n) + CHIP.sp + chipW(g, { label: '+' + (items.length - n) }) <= maxW) break;
  let x = x0;
  for (const it of items.slice(0, n)) { if (it.arrow) arrow(g, x + 8, y + CHIP.h / 2, 40, P.ink3); else drawChip(g, it, x, y, P); x += it.w + CHIP.sp; }
  if (n < items.length) drawChip(g, { label: '+' + (items.length - n) }, x, y, P);
}
// 议题板只放状态本身：没有标语、没有操作提示，也没有小号的次要标签（上一场、今天、当前、更多会商这类字都移进了悬停标签和读屏文字），同一个数不说两遍。
// 全景下整块板在屏幕上只有约 200px 宽，所以贴图里的字最小 40px（阶段胶囊 36px）；每种画面都按屏幕中线垂直居中
function cardRects(cards, W, H) {
  const gap = 36, x0 = 72, y = 84, w = (W - 2 * x0 - (cards.length - 1) * gap) / cards.length;
  return cards.map((card, i) => ({ ...card, x:x0 + i * (w + gap), y, w, h:H - 2 * y }));
}
function drawBoard(tex, B, T, now, anim, rects) {
  koCheck(B.title); if (B.cards) for (const c of B.cards) koCheck(c.title); if (B.last) koCheck(B.last); if (B.chips) for (const c of B.chips) koCheck(c.label);
  const g = tex.userData.ctx, W = tex.userData.canvas.width, H = tex.userData.canvas.height, MID = H / 2;
  const lit = B.mode !== 'idle' && B.mode !== 'night', P = boardColors(T, lit);
  g.save(); g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.letterSpacing = '0px'; g.textAlign = 'left'; g.textBaseline = 'alphabetic';
  g.fillStyle = B.mode === 'cards' ? P.cardsBg : P.bg; g.fillRect(0, 0, W, H);
  const good = Pal.status('good'), bad = Pal.status('critical');
  const X = 96;
  B.dot = null;
  if (B.mode === 'idle') {
    // 左：上一场的结果和标题；右：今天几场。小标签写明这是已经过去的事，数字带单位，不会看成正在进行
    const y0 = MID - 118, none = !B.last && !B.today, num = String(B.today || 0), unit = tr('studio.board.unit'); let nw = 0;
    if (!none) {
      g.textAlign = 'right'; g.fillStyle = P.ink2; g.font = F(600, 64); const uw = unit ? g.measureText(unit).width + 14 : 0; g.fillText(unit, W - X, y0 + 262);
      g.fillStyle = P.ink; g.font = F(300, 230); nw = g.measureText(num).width + uw; g.fillText(num, W - X - uw, y0 + 262);
      g.fillStyle = P.ink2; g.font = F(600, 48); g.fillText(tr('studio.board.today'), W - X, y0 + 34); nw = Math.max(nw, g.measureText(tr('studio.board.today')).width); g.textAlign = 'left';
    }
    const tw = W - 2 * X - nw - 110;
    if (B.last) {
      const NS = globalThis.NowState, kind = NS && B.lastState && NS.word(B.lastState, curLang()) ? NS.kind(B.lastState) : null;
      g.font = F(600, 48); g.fillStyle = P.ink2; const cap = tr('studio.board.last'); g.fillText(cap, X, y0 + 34);
      if (kind) { const x = X + g.measureText(cap).width + 44; drawMark(g, kind, x, y0 + 17, 44, P.ink2); g.fillText(NS.word(B.lastState, curLang()), x + 34, y0 + 34); }
      g.font = F(700, 84); g.fillStyle = P.ink; wrapText(g, B.last, tw, 2).forEach((l, i) => g.fillText(l, X, y0 + 150 + i * 104));
    } else { g.font = F(600, 76); g.fillStyle = P.ink2; g.fillText(fitText(g, tr('studio.board.todayNone'), tw), X, MID + 26); }
  } else if (B.mode === 'night') {
    const mx = W / 2, my = MID;
    // 弯月：先画满月，再用屏幕底色盖掉一块（不用挖透明洞——贴图不透明，挖出来的洞会变成黑色）
    g.fillStyle = P.ink2; g.beginPath(); g.arc(mx, my, 64, 0, TAU); g.fill(); g.fillStyle = P.bg; g.beginPath(); g.arc(mx + 32, my - 22, 58, 0, TAU); g.fill();
  } else if (B.mode === 'single') {
    // 第一行：状态记号 + 走到哪一步，右端是计时；下面是标题（三行内，平衡换行，永远在计时下面，不会叠上）；最后一行是谁在场（主持人在最前、戴金色小皇冠；单问是「谁 → 谁」）。核验由系统来做，最后一行换成进度
    const clock = B.started ? mmss(now - B.started) : '', kind = B.kind || (B.queued ? 'queue' : 'run'), tone = stateColor(B.held && ['run','slow','start'].includes(kind) ? 'wait' : kind, !!T.boardDark), clockFont = F(T.boardDark ? 300 : 500, 132);
    g.font = clockFont; const clockW = clock ? g.measureText(clock).width : 0;
    g.font = F(700, 92); const lines = wrapText(g, B.title, W - 2 * X, 3), chips = B.chips || [], under = clockW && g.measureText(lines[0] || '').width > W - 2 * X - clockW - 40 ? 30 : 0;
    const top = 212 + under, last = top + (lines.length - 1) * 108, blockH = last + (B.verify || chips.length ? 40 + CHIP.h : 22), y0 = Math.round(MID - blockH / 2), yc = y0 + 48;
    // 步骤字：最长的一句（质询 1 · 正在收尾 · 5 分钟没动静）也不碰右端的计时，放不下就缩小
    g.font = F(700, 60); const stepW = W - 2 * X - 140 - (clockW ? clockW + 48 : 0), sf = Math.max(42, Math.min(60, Math.floor(60 * stepW / g.measureText(B.step || B.phase).width)));
    g.font = F(700, sf); const step = fitText(g, B.step || B.phase, stepW), pw = g.measureText(step).width + 140;
    g.fillStyle = P.tint; roundRect(g, X, yc - 50, pw, 100, 50); g.fill();
    const live = !B.held && (kind === 'run' || kind === 'slow'); drawMark(g, kind, X + 54, yc, 56, tone, live && globalThis.NowState ? 'core' : 'all'); if (live) B.dot = [X + 54, yc, 56 / 44];
    g.fillStyle = tone; g.fillText(step, X + 98, yc + Math.round(sf * .35));
    g.font = F(700, 92); g.fillStyle = P.ink;
    lines.forEach((l, i) => g.fillText(l, X, y0 + top + i * 108));
    if (B.verify) {
      const [n, all] = B.verify, text = n + '/' + all, y = y0 + last + 40 + CHIP.h / 2, h = 22;
      g.font = F(700, 92); g.textAlign = 'right'; g.fillStyle = P.ink; g.fillText(text, W - X, y + 33); g.textAlign = 'left';   // 和标题一样粗：核验时最要紧的就是这个数，整间屋子的镜头里也要看得清
      const w = W - 2 * X - g.measureText(text).width - 48;
      g.fillStyle = P.track; roundRect(g, X, y - h / 2, w, h, h / 2); g.fill(); g.fillStyle = tone; if (n > 0) { roundRect(g, X, y - h / 2, Math.max(h, w * Math.min(1, n / all)), h, h / 2); g.fill(); }
    } else if (chips.length) chipRow(g, chips, X, y0 + last + 40, W - 2 * X, P);
    if (clock) { g.textAlign = 'right'; g.font = clockFont; g.fillStyle = P.ink; g.fillText(clock, W - X, yc + 47); g.textAlign = 'left'; }
  } else if (B.mode === 'cards') {
    // 几张便签卡并排：标题 + 底部状态条。正在议题板上的那一场，状态条里的点会跳动（代替"当前"两个字）；不再有眉题，几张卡本身就说明了
    const n = rects.length, fs = n >= 4 ? 52 : n === 3 ? 58 : 66;
    rects.forEach((cd, k) => {
      const { x, y:y0, h:ch, w:cw } = cd, hov = B.hover === cd.id;
      if (cd.more) {
        g.save(); g.shadowColor = P.shadow; g.shadowBlur = 18; g.shadowOffsetY = 8;
        g.fillStyle = Pal.mix(P.card, P.stack, P.stackK); roundRect(g, x + 18, y0 + 18, cw - 18, ch - 18, 20); g.fill();
        g.fillStyle = Pal.mix(P.card, P.stack, P.stackK / 2); roundRect(g, x + 9, y0 + 9, cw - 18, ch - 18, 20); g.fill();
        g.fillStyle = P.card; roundRect(g, x, y0, cw - 18, ch - 18, 20); g.fill(); g.restore();
        const receipts = cd.receipts || [];
        g.textAlign = 'center'; g.font = F(300, receipts.length ? 80 : 150); g.fillStyle = P.ink;
        g.fillText(`+${cd.more}`, x + (cw - 18) / 2, y0 + (receipts.length ? 100 : (ch - 18) / 2 + 52)); g.textAlign = 'left';
        receipts.slice(0, 3).forEach((r, i) => {
          const y = y0 + 185 + i * 166, width = cw - 72;
          g.fillStyle = P.ink; g.font = F(700, 48); g.fillText(fitText(g, r.title, width), x + 28, y);
          g.fillStyle = P.ink2; g.font = F(600, 40);
          g.fillText(fitText(g, r.recipient, width), x + 28, y + 50);
          g.fillText(fitText(g, r.label, width), x + 28, y + 100);
        });
        return;
      }
      const lift = hov ? -6 : 0, yy = y0 + lift;
      g.save(); g.shadowColor = P.shadow; g.shadowBlur = cd.focus || hov ? 36 : 22; g.shadowOffsetY = cd.focus || hov ? 14 : 8;
      g.fillStyle = P.card; roundRect(g, x, yy, cw, ch, 20); g.fill(); g.restore();
      tape(g, x + cw / 2, yy + 4, Math.min(190, cw * 0.46), 50, (k % 2 ? 1 : -1) * 0.05 + (hash(cd.id) % 7 - 3) * 0.006, cd.colors);
      g.font = F(700, fs); g.fillStyle = P.ink;
      wrapText(g, cd.title, cw - 72, 6).forEach((l, i) => g.fillText(l, x + 36, yy + 138 + i * (fs + 16)));
      const bh = 104, by = yy + ch - bh - 20;
      const kind = cd.kind || (cd.queued ? 'queue' : 'run'), tone = stateColor(B.held && ['run','slow','start'].includes(kind) ? 'wait' : kind, !!T.boardDark), focus = !B.held && cd.focus && (kind === 'run' || kind === 'slow');
      g.fillStyle = P.tint; roundRect(g, x + 20, by, cw - 40, bh, 20); g.fill();
      if (cd.paper) {
        const px = x + 56, py = by + bh / 2;
        g.save(); g.translate(px,py); g.lineWidth = 5; g.lineJoin = 'round'; g.strokeStyle = P.ink; g.fillStyle = P.card;
        g.beginPath(); g.moveTo(-26,-5); g.lineTo(25,-17); g.lineTo(11,21); g.lineTo(-2,6); g.closePath(); g.fill(); g.stroke();
        g.beginPath(); g.moveTo(-2,6); g.lineTo(25,-17); g.stroke(); g.restore();
      } else {
        drawMark(g, kind, x + 56, by + bh / 2, 40, tone, focus && globalThis.NowState ? 'core' : 'all'); if (focus) B.dot = [x + 56, by + bh / 2, 40 / 44];
      }
      g.font = F(600, 40); g.fillStyle = P.ink2;
      if (cd.paper) {
        g.fillText(fitText(g, cd.label, cw - 116), x + 86, by + 45);
        g.fillText(fitText(g, cd.recipient, cw - 116), x + 86, by + 90);
      } else if (cd.status.includes(' · ') && g.measureText(cd.status).width > cw - 132) {   // 一行放不下：谁在第一行，走到哪一步在第二行
        const [who, ...rest] = cd.status.split(' · ');
        g.fillText(fitText(g, who, cw - 132), x + 86, by + 45);
        g.fillText(fitText(g, rest.join(' · '), cw - 132), x + 86, by + 89);
      } else g.fillText(fitText(g, cd.status, cw - 132), x + 86, by + bh / 2 + 14);
    });
  } else if (B.mode === 'done' || B.mode === 'error') {
    const isDone = B.mode === 'done', tone = isDone ? good : bad, cx = X + 150, cy = MID, r = 124;
    // anim：板子动效开始后的秒数。完成：T+0.08s 起 420ms 画圈（decelerate），T+0.38s 起 540ms 打勾（前 36% 画到折点，之后提笔加速）；出错沿用原来 1.1 秒的节奏
    const p = anim / 1.1, k1 = isDone ? Motion.ease.decelerate((anim - CHEER.ringAt) / CHEER.ring) : smooth01(p * 1.7), k2 = isDone ? (anim - CHEER.tickAt) / CHEER.tick : smooth01((p - 0.4) / 0.6);
    const gr = g.createRadialGradient(cx, cy, r * 0.3, cx, cy, r * 2.4); gr.addColorStop(0, Pal.rgba(tone, 0.18 * k1)); gr.addColorStop(1, Pal.rgba(tone, 0)); g.fillStyle = gr; g.fillRect(0, 0, cx + r * 2.5, H);
    g.fillStyle = Pal.rgba(tone, 0.1); g.beginPath(); g.arc(cx, cy, r, 0, TAU); g.fill();
    g.lineWidth = 15; g.strokeStyle = tone; g.lineCap = 'round'; g.lineJoin = 'round';
    g.beginPath(); g.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + TAU * k1); g.stroke();
    if (isDone) {
      const pts = [[cx - r * 0.42, cy + r * 0.02], [cx - r * 0.1, cy + r * 0.32], [cx + r * 0.45, cy - r * 0.3]];
      const L1 = Math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]), L2 = Math.hypot(pts[2][0] - pts[1][0], pts[2][1] - pts[1][1]), u = clamp(k2, 0, 1), kn = CHEER.tickKnee;
      const s = u <= 0 ? 0 : u < kn ? L1 * Motion.ease.standard(u / kn) : L1 + L2 * Motion.ease.accelerate((u - kn) / (1 - kn));
      if (s > 0) { g.lineWidth = 20; g.beginPath(); g.moveTo(...pts[0]); if (s <= L1) g.lineTo(pts[0][0] + (pts[1][0] - pts[0][0]) * s / L1, pts[0][1] + (pts[1][1] - pts[0][1]) * s / L1); else { g.lineTo(...pts[1]); const u = (s - L1) / L2; g.lineTo(pts[1][0] + (pts[2][0] - pts[1][0]) * u, pts[1][1] + (pts[2][1] - pts[1][1]) * u); } g.stroke(); }
    } else if (k2 > 0) { g.globalAlpha = k2; g.fillStyle = tone; roundRect(g, cx - 10, cy - 68, 20, 88, 10); g.fill(); dot(g, cx, cy + 54, 13, tone); g.globalAlpha = 1; }
    const tx = cx + r + 84, up = B.who ? 42 : 0;
    const head = tr(isDone ? 'studio.board.done' : 'studio.board.error'); g.font = F(750, 120);
    g.font = F(750, Math.min(120, Math.floor(120 * (W - tx - X * .6) / g.measureText(head).width))); g.fillStyle = P.ink; g.fillText(head, tx, MID - 14 - up);   // 英文长，缩到放得下
    g.font = F(600, 56); g.fillStyle = P.ink2; g.fillText(fitText(g, B.title, W - tx - X), tx, MID + 84 - up);
    if (B.who) { const c = stateColor('fail', !!T.boardDark); drawMark(g, 'fail', tx + 20, MID + 127, 44, c); g.font = F(600, 50); g.fillStyle = c; g.fillText(fitText(g, B.who, W - tx - X - 60), tx + 56, MID + 145); }
  }
  g.restore(); tex.needsUpdate = true;
}
// 内屏占图集左半，顶盖的身份色徽标与三格灯占右半。
function drawLaptop(tex, { color, tick, line, seed, typing, error, off, user, title, phase }, T) {
  const g = tex.userData.ctx, W = 256, H = 168;
  g.clearRect(0, 0, W * 2, H);
  g.fillStyle = user ? title ? T.boardOn : T.boardOff : T.lidBg; roundRect(g, 1, 1, W - 2, H - 2, 8); g.fill();
  if (user && title) {
    koCheck(title); koCheck(phase); g.fillStyle = T.ink1; g.font = F(650, 26);
    const lines = wrapText(g, title, W - 34, 2);
    lines.forEach((line, i) => g.fillText(line, 17, 52 + i * 31));
    if (phase) {
      g.font = F(650, 18); const label = fitText(g, phase, W - 62), w = g.measureText(label).width + 24;
      g.fillStyle = T.boardDark ? '#41434B' : '#E1DACA'; roundRect(g, 17, 110, w, 36, 18); g.fill();
      g.fillStyle = T.ink1; g.fillText(label, 29, 134);
    }
  } else if (!user && !off) {
    if (error) { g.fillStyle = Pal.status('critical'); g.font = F(700, 80); g.fillText('!', 109, 116); }
    else {
      for (let i = 0; i < 5; i++) {
        const k = (seed + (line + i) * 7) % 13, left = 14 + k % 3 * 11, last = i === 4;
        const width = last && typing ? 21 + Math.min(tick, 15) * 9 : 40 + k * 9;
        g.fillStyle = last && typing ? color : 'rgba(' + T.lidCode + ',' + (0.33 + k % 4 * 0.11) + ')';
        roundRect(g, left, 22 + i * 26, width, 9, 4); g.fill();
        if (last && typing && (Motion.reduced || tick % 2 === 0)) { g.fillStyle = '#FFF6E6'; g.fillRect(left + width + 5, 19 + i * 26, 4, 16); }
      }
    }
  }
  g.globalAlpha = off ? 0.28 : typing ? 1 : 0.65;
  dot(g, W * 1.5, typing ? 66 : H / 2, 17, user ? T.ink3 : color);
  if (typing) for (let bar = 0; bar < 3; bar++) {
    g.globalAlpha = bar <= tick % 3 ? 1 : 0.2; g.fillStyle = color; roundRect(g, W + 87 + 29 * bar, 108, 23, 9, 4); g.fill();
  }
  g.globalAlpha = 1;
  tex.needsUpdate = true;
}
function drawPlate(tex, name, color, T) {
  const g = tex.userData.ctx; g.clearRect(0, 0, 256, 64); g.fillStyle = T.plateBg;
  roundRect(g, 2, 2, 252, 60, 14); g.fill(); dot(g, 27, 32, 8, color);
  g.fillStyle = T.plateInk; g.font = F(650, 28); g.fillText(fitText(g, name, 202), 45, 42); tex.needsUpdate = true;
}
function drawAway(tex, T) {
  const g = tex.userData.ctx; g.clearRect(0, 0, 256, 128);
  g.fillStyle = T.awayBg; roundRect(g, 4, 4, 248, 120, 24); g.fill();
  g.fillStyle = T.awayInk; g.font = F(600, 44); g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(fitText(g, tr('studio.away'), 220), 128, 66); g.textAlign = 'left'; g.textBaseline = 'alphabetic';
  tex.needsUpdate = true;
}
function drawNote(tex, n, color) {
  const g = tex.userData.ctx;
  g.fillStyle = Pal.mix('#FFF8E6', color, 0.22); g.fillRect(0, 0, 128, 128);
  g.fillStyle = 'rgba(0,0,0,0.05)'; g.fillRect(0, 112, 128, 16);
  g.fillStyle = Pal.mix('#3d4458', color, 0.3); g.font = F(300, 44); g.fillText(String(n).padStart(2, '0'), 14, 58);
  g.fillStyle = 'rgba(40,46,70,0.22)'; for (let i = 0; i < 3; i++) g.fillRect(14, 74 + i * 12, 96 - i * 22, 5);
  tex.needsUpdate = true;
}
const SKY = {
  clear: [['#9EC5E8','#F6C6A4'],['#9AD0F5','#E6F2FC'],['#5D76A8','#F29F6B'],['#1B2548','#303E73']],
  cloudy: [['#9FB2C5','#E8CAB5'],['#AEC4D8','#DCE6F0'],['#64708C','#CE8E6C'],['#1F273D','#343F5C']],
  rain: [['#7D93A8','#A8B7C4'],['#6E849C','#9AAEC2'],['#4E5B75','#7C7A8E'],['#182034','#2B3650']],
  snow: [['#BCC8D6','#E8E2E4'],['#C6D3E0','#EEF3F8'],['#7E86A0','#C8B4BA'],['#242F48','#3E4C6B']],
  fog: [['#D8D6D2','#EAE2DA'],['#CBD5DC','#E6ECEF'],['#9B969E','#C9B2A6'],['#202636','#343C4E']],
  thunder: [['#56667A','#7A8896'],['#4D5E73','#738498'],['#3B4359','#5E5B6E'],['#121828','#222B42']],
};
const WEATHER = {
  clear:   { effect: 0, count: 0,  sun: 1,   patch: 1,   lamp: .26 },
  cloudy:  { effect: 1, count: 8,  sun: .72, patch: .45, lamp: .26 },
  fog:     { effect: 2, count: 2,  sun: .60, patch: .18, lamp: .26 },
  rain:    { effect: 3, count: 36, sun: .55, patch: 0,   lamp: .55 },
  snow:    { effect: 4, count: 32, sun: .74, patch: .16, lamp: .65 },
  thunder: { effect: 5, count: 48, sun: .44, patch: 0,   lamp: .55 },
};
const DAYPART = ['dawn', 'day', 'dusk', 'night'];
function daypart(hour) { return hour < 5.5 || hour >= 19.5 ? 3 : hour < 8 ? 0 : hour < 16.5 ? 1 : 2; }
function drawSky(tex, hour, kind, obs) {
  const g = tex.userData.ctx, W = tex.image.width, H = tex.image.height, part = daypart(hour);
  const night = part === 3, rainy = kind === 'rain' || kind === 'thunder', rand = rng(207);
  const colors = SKY[kind].map((pair, i) => obs && i === 3 ? ['#141A29', rainy || kind === 'snow' ? '#2E3B54' : '#28334A'] : pair);
  // 边界前后各半小时连续混色，色键仅在时钟跨分钟时重绘。
  const boundary = [5.5, 8, 16.5, 19.5].findIndex(h => Math.abs(h - hour) < 0.5);
  const stops = boundary < 0 ? colors[part] : colors[(boundary + 3) % 4].map((color, i) =>
    Pal.mix(color, colors[boundary][i], smooth01(hour - [5.5, 8, 16.5, 19.5][boundary] + 0.5)));
  const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, stops[0]); gr.addColorStop(1, stops[1]); g.fillStyle = gr; g.fillRect(0, 0, W, H);
  if (kind === 'clear' && night) for (let i = 0; i < 24; i++) dot(g, rand() * W, rand() * H * .62, .5 + rand(), '#E1E8F4');
  if (!rainy && kind !== 'snow') {
    const px = W * (night ? .68 : .26 + .69 * clamp((hour - 5.5) / 14, 0, 1)), py = H * (part === 1 || night ? .27 : .48);
    const radius = kind === 'fog' ? 62 : 34, glow = g.createRadialGradient(px, py, 1, px, py, radius);
    glow.addColorStop(0, 'rgba(255,244,207,.84)'); glow.addColorStop(1, 'rgba(255,244,207,0)');
    g.fillStyle = glow; g.fillRect(px-radius, py-radius, radius*2, radius*2);
    if (kind !== 'fog') { dot(g, px, py, 9, night ? '#F5F4EC' : '#FFF3C8'); if (night) dot(g, px + 4, py - 3, 7.8, stops[0]); }
  }
  // 山脊、城市、近岸树冠分层，白昼与夜间使用不同的可靠轮廓对比。
  g.globalAlpha = kind === 'fog' ? .28 : 1;
  g.fillStyle = Pal.mix(stops[1], night ? '#0F1625' : '#657F95', .36);
  g.beginPath(); g.moveTo(0, H); for (let x = 0; x <= W; x+=4) g.lineTo(x, H*(.64+.035*Math.sin(x*.046)+.035*Math.cos(x*.021))); g.lineTo(W,H); g.fill();
  const silhouette = night ? '#0A0C10' : kind === 'snow' ? '#8C9CAB' : '#647D87';
  for (let i = 0, x = -4; x < W; i++) {
    const width = 8 + rand() * 15, y = H*(.55 + rand()*.25);
    g.fillStyle = Pal.mix(stops[1], silhouette, night ? .88 : .58); g.fillRect(x, y, width, H - y);
    if (night) { g.fillStyle = 'rgba(255,206,140,.68)'; for (let yy = y + 5; yy < H; yy += 10) for (let xx = x + 3; xx < x + width - 1; xx += 5) if (rand() > .53) g.fillRect(xx, yy, 2, 3); }
    if (kind === 'snow') { g.fillStyle = '#E5EDF6'; g.fillRect(x, y - 1, width, 2); }
    x += width + 2;
  }
  // 两列重叠的树冠比重复的锯齿更能在窄窗里读出远近。雨夜保留剪影，雪覆在枝冠顶端。
  for (let row = 0; row < 2; row++) {
    const leaf = night ? row ? '#101820' : '#1C2933' : row ? '#61796F' : '#82968C';
    for (let x = -12; x < W + 15;) {
      const radius = 5 + rand()*8, crest = .81 + .05*Math.sin(x*.033) - .18*Math.exp(-Math.pow((x-W*.80)/52,2));
      const y = H*(crest + row*.09) + rand()*10;
      g.fillStyle = leaf; g.fillRect(x-radius*.57,y+1,radius*1.14,H-y);
      for (let twig=0; twig<5; twig++) {
        const dx=(rand()-.5)*radius*1.6, dy=rand()*radius, r=radius*(.36+rand()*.44);
        dot(g,x+dx,y+dy,r,leaf);
        if(kind === 'snow') dot(g,x+dx,y+dy-r*.68,r*.38,night?'#8399AD':'#D7E2E6');
      }
      x += radius*.86;
    }
  }
  g.globalAlpha = 1;
  if (rainy) for (let i=0;i<16;i++) {
    const x=rand()*W, y=rand()*H, r=1+rand()*1.6;
    dot(g,x,y,r,'rgba(37,58,83,.45)'); dot(g,x-r*.2,y-r*.28,r*.57,'rgba(229,242,255,.75)');
  }
  if (obs && !night) { g.fillStyle = 'rgba(22,22,22,.24)'; g.fillRect(0,0,W,H); }
  tex.needsUpdate = true;
}

/* ───────── 状态 → 每位成员该在哪、做什么（真实数据只决定阶段，不编造内容） ───────── */
const RUNNING = new Set(['run', 'think', 'mod', 'review']);
// 编排稿 §2 的业务节拍（秒）；拍内过渡统一使用 Motion 的时长和曲线。
const CROWN_BOOST = 1.55;   // 队长的小皇冠相对原尺寸放大多少（全景里要一眼认出）
const VERIFY = { cycle: 9, top: 2.4, hand: 3.9, read: 4.8, react: 6, sort: 7.2 };
// 爬梯取书的时间表（秒，vu = 这一轮核验里的时间）：0.4 走到梯脚 → 到 1.9 一级一级爬到第 LADDER_STOP 级 → 停在上面伸手够书到 top →
// 到 3.6 一级一级下来 → 到 hand 走回梯脚北侧并把书递出去
const LADDER_T = { walk: 0.4, up: 1.9, down: 3.6 };
function ladderAt(vu) {
  const steps = (p) => { const x = clamp(p, 0, 1) * LADDER_STOP, i = Math.min(LADDER_STOP - 1, Math.floor(x)); return i + smooth01(x - i); };
  if (vu < LADDER_T.walk) return { rung: 0, walk: smooth01(vu / LADDER_T.walk) };
  if (vu < LADDER_T.up) return { rung: steps((vu - LADDER_T.walk) / (LADDER_T.up - LADDER_T.walk)), walk: 1 };
  if (vu < VERIFY.top) return { rung: LADDER_STOP, walk: 1 };
  if (vu < LADDER_T.down) return { rung: LADDER_STOP - steps((vu - VERIFY.top) / (LADDER_T.down - VERIFY.top)), walk: 1 };
  return { rung: 0, walk: 1 - smooth01((vu - LADDER_T.down) / (VERIFY.hand - LADDER_T.down)) };
}
/* v4.12 后端给每一场算好一份 now：走到哪一步、每一席在写、交了稿、在等还是没答上。有它就照它演，不再从活动记录里猜；
   没有 now 的（旧数据、演示里的排练、没有载入 状态.js 的页面）仍按原来的办法推断。接口见 codex任务/v4.12-接口约定.md。 */
function jobsOf(st) {
  return (Array.isArray(st.jobs) ? st.jobs : [st.job]).filter(Boolean).map((j) => {
    const now = nowOf(st, j);
    if (!now) return j.now ? { ...j, now: null } : j;
    return { ...j, now, state: now.state === 'starting' ? 'running' : now.state || j.state, phase: STEP_OF[now.phase] || (now.phase ? null : j.phase), round: now.round ?? j.round, started: Number.isFinite(now.began) ? now.began * 1000 : j.started };
  }).filter((j) => !OVER.has(j.state));
}
const OVER = new Set(['done', 'error', 'interrupted', 'stopped']);
const STEP_OF = { open: 'opening', cross: 'round', summary: 'summary', verify: 'verify' };
const SEAT_ORDER = ['write', 'start', 'fail', 'done', 'wait'];   // 一位成员占几席、同时在几场里：排在前面的说了算
function nowOf(st, j) {
  const n = globalThis.NowState && (st.live?.[j.id]?.now || j.now);
  return n && Array.isArray(n.seats) ? n : null;
}
// 这位成员在这一场里最要紧的那一席；席位里没有他、但名单上写着没答上的（中途换下的主持人）也算
function seatOf(j, e) {
  let best = null;
  for (const s of j.now.seats) if (Mem.canon(s.id) === e && (!best || SEAT_ORDER.indexOf(s.state) < SEAT_ORDER.indexOf(best.state))) best = s;
  if (best?.state !== 'write' && best?.state !== 'start' && j.now.failed?.some((x) => Mem.canon(x) === e)) return { ...best, id: e, state: 'fail' };
  return best;
}
const failedOf = (j) => [...new Set([...(j.now?.seats || []).filter((s) => s.state === 'fail').map((s) => s.id), ...(j.now?.failed || [])].map(Mem.canon).filter(Boolean))];
const word = (key, vars) => globalThis.NowState.word(key, curLang(), vars);
function jobCast(j, live) {
  if (j.now?.seats.length) {
    const who = (want) => [...new Set(j.now.seats.filter((s) => want(s.role || s.seat)).map((s) => Mem.canon(s.id)).filter(Boolean))];
    const engines = who((r) => r !== 'mod' && r !== 'ask'), mod = who((r) => r === 'mod')[0] || null, asker = who((r) => r === 'ask')[0];
    const sender = j.kind === 'ask' ? asker || Mem.canon(live?.flow?.find((f) => f.k === 'ask')?.from || j.sender || 'user') : null;
    return { engines, mod, sender, lost: failedOf(j).filter((e) => e !== mod && e !== sender && !engines.includes(e)) };
  }
  const seats = live?.seats || {}, roles = Object.entries(seats).filter(([seat]) => seat !== 'mod');
  const engines = j.kind === 'ask' && seats.ask ? [seats.ask] : roles.length ? roles.map(([, e]) => e) : j.engines || [];
  return { engines: [...new Set(engines.filter(Boolean).map(Mem.canon))],
    mod: j.kind === 'ask' ? null : Mem.canon(seats.mod || j.mod) || null,
    sender: j.kind === 'ask' ? Mem.canon(live?.flow?.find((f) => f.k === 'ask')?.from || j.sender || 'user') : null };
}
// 面板的展示副本换算过墙钟；保留同次采样的原始活动身份、成员卡归属和探测时刻。
function panelEvidence(st, rawJobs, cards, probe, sampledAt) {
  const live = {}, engines = { ...st.engines };
  let offset;
  for (const [id, job] of Object.entries(st.live || {})) {
    const raw = rawJobs[id], act = { ...job.act };
    for (const [seat, a] of Object.entries(act)) {
      const original = raw?.act?.[seat];
      if (original?.k !== a.k || !Number.isFinite(original?.t)) continue;
      offset ??= a.t - original.t;
      if (Number.isFinite(original.since)) act[seat] = { ...a, rawSince: original.since };
    }
    if (offset == null && job.flow?.length && raw?.flow?.length) {
      const last = job.flow.at(-1), original = raw.flow.find(e => e.id === last.id);
      if (original) offset = last.t - original.t;
    }
    live[id] = { ...job, act };
  }
  for (const [e, card] of Object.entries(cards || {})) {
    if (engines[e] && Number.isFinite(card.activityTime)) engines[e] = { ...engines[e], activityJob: card.el };
  }
  const checked = typeof probe?.checked === 'string' ? Date.parse(probe.checked.replace(' ', 'T')) / 1000 : NaN;
  const agCheckedAt = st.agCheckedAt ?? (Number.isFinite(checked) && st.agOff === (probe.running === false) ? checked + (offset ?? 0) : undefined);
  const liveObservedAt = Number.isFinite(sampledAt) ? (Date.now() - performance.now() + sampledAt) / 1000 : st.liveObservedAt;
  return { ...st, live, engines, agCheckedAt, liveObservedAt };
}
function agPresence(st, previous, now) {
  const flag = typeof st.agOff === 'boolean' ? st.agOff : previous?.flag ?? null;
  const off = flag === true;
  const stamp = st.agCheckedAt;
  const at = Number.isFinite(stamp) ? (stamp > 1e11 ? stamp / 1000 : stamp) :
    previous?.flag != null && flag !== previous.flag ? now : previous?.at || 0;
  let latest = -Infinity;
  if (off) for (const job of Object.values(st.live || {})) {
    for (const [seat, a] of Object.entries(job.act || {})) if (a && Mem.canon(a.e || job.seats?.[seat]) === 'antigravity' && Number.isFinite(a.t)) latest = Math.max(latest, a.t);
    for (const f of job.flow || []) if (f.from === 'antigravity' && ['answer','statement','challenge','agree','summary'].includes(f.k) && Number.isFinite(f.t)) latest = Math.max(latest, f.t);
  }
  return { flag, at, offline: off && !(latest > at && now - latest <= 60) };
}
function partsOf(j) { return [...new Set([...(j.engines || []), j.mod, j.sender, ...(j.lost || [])].filter(Boolean).map(Mem.canon))]; }
function jobColors(j) { const es = (j.engines || []).map(Mem.canon).filter(Boolean); if (j.kind === 'ask' || es.length < 2) return [Pal.agent(es[0] || j.sender || '')]; return es.map((e) => Pal.agent(e)); }
// 走到哪一步：「质询 1」「核验 3/9」「排队 · 前面 1 个」。面板、小窗、轨道、小屋同一套词
function nowPhase(j) {
  const n = j.now;
  if (n.state === 'queued') return word('queued') + (n.ahead > 0 ? ' · ' + word('ahead', { n: n.ahead }) : '');
  if (n.state !== 'running') return word(n.state) || word('unknown');
  const step = globalThis.NowState.phase(n, curLang()) || word('running'), still = n.seats.filter((s) => s.state === 'write').map((s) => globalThis.NowState.quietFor(s));
  return [n.phase === 'verify' && n.verify ? step + ' ' + n.verify.join('/') : step, n.wrapping && tr('studio.board.wrapping'),
    still.length && still.every(Boolean) && word('quiet', { t: globalThis.NowState.span(Math.min(...still), curLang()) })].filter(Boolean).join(' · ');
}
// 议题板上的状态记号：还有人在写就是进行中；写的人都很久没动静了是空心的
function markOf(j) {
  if (!j.now) return j.state === 'queued' ? 'queue' : 'run';
  if (j.now.state !== 'running') return { queued: 'queue', starting: 'start' }[j.now.state] || 'unknown';
  const writing = j.now.seats.filter((s) => s.state === 'write');
  return writing.length && writing.every((s) => globalThis.NowState.quietFor(s)) ? 'slow' : 'run';
}
function phaseText(j) {
  if (j.now) return nowPhase(j);
  if (j.state === 'queued') return j.queue?.ahead > 0 ? tr('studio.queue.ahead', {n:j.queue.ahead}) : tr('studio.board.queued');
  if (j.agStarting) return j.progressText;
  if (j.kind === 'ask') return tr('studio.board.phase.ask');
  if (j.phase === 'summary') return tr('studio.board.phase.summary');
  if (j.phase === 'verify') return tr('studio.board.phase.verify');
  return (j.round || 0) >= 1 ? tr('studio.board.phase.round', { n: j.round }) : tr('studio.board.phase.opening');
}
// 圆桌一轮只有一个主讲人。时钟从这一场、这一轮开始，轮询不会重置它。
function roundTurn(parts, t, start) {
  const n = parts.length, pair = n === 2, solo = pair ? 6.4 : n === 3 ? 4.8 : 4.5;
  const cycle = n * solo + (pair ? 0 : 3.6), age = (t - start) % cycle;
  const huddle = pair ? age % solo >= 5.2 : age >= n * solo;
  const slot = pair || !huddle ? Math.floor(age / solo) : Math.min(n - 1, Math.floor((age - n * solo) / (3.6 / n)));
  const speaker = parts[slot], next = parts[(slot + 1) % n];
  const beat = !pair && huddle ? (age - n * solo) % (3.6 / n) : age % solo;
  return { speaker, next, huddle, pair, slot, beat, age, from: pair && huddle ? next : speaker,
    to: pair && huddle ? speaker : next, reverse: pair && huddle, at: t - beat + (pair && huddle ? 5.2 : 0) };
}
const GUEST_NOW = new Set(['out', 'writing', 'returned', 'failed']);   // 带交接编号的新数据；旧数据只有 working / returned，没有编号
function direct(st, ids, t, stageStart = 0, verifyAge = 0, sortReady = false, previous = null) {
  const plan = {}, has = (e) => !!plan[e];
  for (const e of ids) plan[e] = { spot: 'seat', act: 'idle', look: 'board', tag: tr('studio.act.idle'), icon: '' };
  const hour = hourOf(st), jobs = jobsOf(st), running = jobs.filter((j) => j.state !== 'queued'), queued = jobs.filter((j) => j.state === 'queued').sort((a,b) => (a.queue?.ahead ?? Infinity) - (b.queue?.ahead ?? Infinity) || a.started - b.started);
  const focus = running[0] || jobs[0] || null, told = jobs.some((j) => j.now), guests = (st.guests || []).filter((g) => g && g.state !== 'late' && has(Mem.canon(g.id)));
  const taken = new Set(), busy = (e) => !told && st.engines && st.engines[e] && RUNNING.has(st.engines[e].st);
  let board = null, lamps = 'auto', focusId = null, folder = false, lead = null, recentKind = null, roundBeat = null, verifyCrew = null, hostLight = 0.5;
  // 对话线：谁在对谁说话（links）+ 头顶一句短状态（says）。只用计划里已有的 sender / target / mod / beat，不编造内容；
  // 'user' 是圆桌上留给用户的空位（问题来自用户 / 面板时，线从那把空椅子连到回答的人）
  const says = {}, links = [], owner = Object.create(null), activity = Object.create(null), now = (globalThis.NowState && !st.demoKey && NowState.Feed.now() || Date.now()) / 1000;
  const ag = agPresence(st, previous?.ag, now), card = st.engines?.antigravity;
  if (ag.offline && running.some((j) => j.now && ['write','start'].includes(seatOf(j, 'antigravity')?.state))) ag.offline = false;
  const startup = has('antigravity') && ['starting','startError'].includes(card?.st) && !running.some((j) => j.now && seatOf(j, 'antigravity'));
  const available = (e) => has(e) && !(e === 'antigravity' && (ag.offline || startup));
  const casts = new Map(jobs.map((j) => [j, jobCast(j, st.live?.[j.id])]));
  const jobParts = (j) => partsOf(casts.get(j));
  const ranks = Object.create(null);
  for (const j of [...running, ...queued]) {
    if (j.now) {
      for (const e of jobParts(j)) if (available(e)) {
        const rank = SEAT_ORDER.indexOf(j.state === 'queued' ? 'wait' : seatOf(j, e)?.state || 'wait');
        if (owner[e] == null || rank < ranks[e]) { owner[e] = j.id; ranks[e] = rank; }
      }
      continue;
    }
    for (const e of jobParts(j)) if (available(e) && owner[e] == null) owner[e] = j.id;
    for (const [seat, a] of Object.entries(st.live?.[j.id]?.act || {})) {
      if (!a || !['think','read','search','shell','edit','write','tool'].includes(a.k) || !(now - a.t <= 60)) continue;
      const e = Mem.canon(a.e || st.live[j.id].seats?.[seat]);
      if (j.state === 'queued' || !available(e) || !jobParts(j).includes(e)) continue;
      const old = activity[e], card = st.engines?.[e], order = card?.jobs || [];
      const rank = id => id === card?.activityJob ? -1 : order.includes(id) ? order.indexOf(id) : Infinity;
      if (old && (old.t > a.t || old.t === a.t && rank(j.id) >= rank(owner[e]))) continue;
      activity[e] = { ...a, seat }; owner[e] = j.id;
    }
  }
  // now 说他在做什么就是什么；开始的时刻和查的内容从同一席的活动记录里取
  for (const j of running) if (j.now?.state === 'running') for (const e of jobParts(j)) {
    const s = owner[e] === j.id ? seatOf(j, e) : null; if (s?.state !== 'write' || !s.doing) continue;
    const a = st.live?.[j.id]?.act?.[s.seat === 'answer' ? 'ask' : s.seat], same = a?.k === s.doing ? a : null;
    activity[e] = { k: s.doing, l: s.what || same?.l || '', seat: s.seat, t: now, since: same?.since ?? s.since, rawSince: same?.rawSince };
  }
  // 同一位提问者可以等上一轮回答，也可以拿着下一轮的问题排队。正在实际作答的成员留在工位。
  const responders = new Set(running.flatMap(j => [...casts.get(j).engines, casts.get(j).mod]));
  for (const j of [...queued].reverse()){
    const e = casts.get(j).sender;
    if (j.kind === 'ask' && available(e) && !responders.has(e) && !activity[e]) owner[e] = j.id;
  }
  const waiting = Object.create(null);
  for (const [j, cast] of casts) {
    const e = cast.sender;
    if (j.kind === 'ask' && owner[e] === j.id && !cast.engines.includes(e) && e !== cast.mod && !activity[e]) waiting[e] = true;
  }
  let showing = null, speaker = null, watch = null;
  const owns = (e) => available(e) && (showing == null || owner[e] === showing);
  // kind 是头顶那枚记号（和面板同一套）：run 在写、slow 很久没动静、start 启动、done 交了稿、wait 等候、fail 没答上、queue 排队、out 交出去了。
  // 灯也只认它——头顶写着在写的人才有光
  const say = (e, key, prio = 1, text, kind = 'run') => { if (owns(e) && !(says[e]?.prio > prio)) says[e] = { key, prio, text, kind }; };
  const link = (from, to, kind, both = false) => { if (from !== to && (from === 'user' || owns(from)) && (to === 'user' || owns(to)) && !links.some((l) => l.from === from && l.to === to || both && l.from === to && l.to === from)) links.push({ from, to, kind, both }); };
  // 每位成员手上的会商（笔记本小屏上的标签）
  const tabs = {}; for (const e of ids) tabs[e] = [];
  for (const j of jobs) for (const e of jobParts(j)) if (tabs[e]) tabs[e].push({ id: j.id, title: j.title, colors: jobColors(j), focus: owner[e] === j.id, queued: j.state === 'queued' });
  const assign = (e, o) => { if (!owns(e) || taken.has(e)) return false; Object.assign(plan[e], o); taken.add(e); return true; };
  const shelfSlots = new Set();
  const searchers = ids.filter((e) => activity[e]?.k === 'search');
  const searchSlot = new Map();
  for (const e of searchers) {
    const old = previous?.plan?.[e];
    if (old?.spot === 'shelf' && Number.isInteger(old.slot) && !shelfSlots.has(old.slot)) { searchSlot.set(e, old.slot); shelfSlots.add(old.slot); }
  }
  for (const e of searchers) if (!searchSlot.has(e)) {
    const slot = [0,1,2].find((n) => !shelfSlots.has(n));
    if (slot != null) { searchSlot.set(e, slot); shelfSlots.add(slot); }
  }
  const liveAction = (e, target, seat) => {
    const a = activity[e]; if (!a || !owns(e)) return;
    const quiet = seat ? globalThis.NowState.quietFor(seat) : 0;
    const tag = tr('studio.talk.' + a.k), w = { activity: a.k, detail: a.l || '', tag, act: 'type', look: 'desk' };
    if (a.k === 'search') {
      const slot = searchSlot.get(e);
      if (slot != null) Object.assign(w, { spot: 'shelf', slot, act: 'browse', look: 'shelf', climb: !slot && searchers.length === 1 && now - (a.since ?? a.t) >= DWELL,
        searchKey: JSON.stringify([showing, a.seat, a.k, a.rawSince ?? null]) });
      else w.act = 'read';
    } else if (a.k === 'read') w.act = 'read';
    else if (a.k === 'think') w.act = 'ponder';
    else if (a.k === 'write' && !seat) Object.assign(w, { stand: true, faceSeat: target, act: 'present', look: 'audience' });
    if (quiet) Object.assign(w, { slow: true, quiet: word('quiet', { t: globalThis.NowState.span(quiet, curLang()) }) });
    assign(e, w); say(e, a.k, 4, w.quiet, quiet ? 'slow' : 'run');
  };
  // 核验：系统在查，大家去书架帮忙。一位爬梯取书递下来，另一位接着对；坐着的人朝书架看
  const fetchBooks = (parts, mod, rehearsal) => {
    const u = verifyAge % VERIFY.cycle, slots = [0,1,2].filter((slot) => !shelfSlots.has(slot));
    const needsShelf = parts.filter((e) => !activity[e]), crew = needsShelf.slice(0, rehearsal ? slots.length : Math.min(2, slots.length));
    if (crew.length === 1 && slots.includes(1)) slots[0] = 1;
    verifyCrew = crew;
    for (const [i, e] of needsShelf.entries()) {
      if (i >= crew.length) { assign(e, rehearsal ? { act: 'lens', look: 'desk', tag: tr('studio.act.verify') } : { act: 'listen', look: 'shelf', tag: tr('studio.act.helpVerify') }); continue; }
      const last = i === crew.length - 1, fetch = i === 0 && (crew.length > 1 || u < VERIFY.hand);
      let act = fetch ? 'fetch' : i === 1 && crew.length === 3 ? 'read' : 'compare';
      if (last && sortReady && u >= VERIFY.sort && !Motion.reduced) act = 'sort';
      if (Motion.reduced && act === 'fetch') act = 'read';
      const label = act === 'fetch' ? 'fetchBook' : act === 'sort' ? 'sortBook' : 'compareBook';
      shelfSlots.add(slots[i]);
      assign(e, { spot: 'shelf', slot: slots[i], act, crew, look: fetch && !Motion.reduced ? 'shelf' : 'book', tag: tr(rehearsal ? 'studio.act.' + label : 'studio.act.helpVerify') });
    }
  };
  // 按 now 演：每一席的状态后端已经算好，这里只决定坐哪、做什么动作、头顶写什么
  const applyNow = (j, isFocus) => {
    showing = j.id;
    const n = j.now, live = st.live?.[j.id], cast = casts.get(j), mod = cast.mod, state = (e) => seatOf(j, e)?.state;
    const writer = cast.engines.find((e) => state(e) === 'write' && available(e)) || (mod && state(mod) === 'write' && available(mod) ? mod : null);
    if (owns(mod)) plan[mod].crown = true;
    if (isFocus) { lead = mod || cast.engines[0]; watch = writer || lead; }
    if (n.phase === 'verify' && n.state === 'running') {   // 待核实的不演：程序多半已经不在了
      if (isFocus) fetchBooks(cast.engines.filter(owns), mod);
      for (const e of jobParts(j)) assign(e, { act: 'listen', look: isFocus ? 'shelf' : 'board', tag: tr(e === mod ? 'studio.act.moderate' : 'studio.act.helpVerify') });
      return;
    }
    // 刚交上去的四秒：站到谁面前说、说的是补充、质询还是认同，照流水演
    const turns = new Map();
    if (live && n.state === 'running') for (const f of live.flow || []) {
      if (now - f.t > 4 || !['statement','challenge','agree'].includes(f.k)) continue;
      const from = Mem.canon(f.from), to = Mem.canon(f.to);
      if (from === to || !cast.engines.includes(from) || state(from) === 'write' || (to !== 'user' && !owns(to))) continue;
      turns.delete(from); turns.set(from, { to, kind: f.k });
    }
    for (const [from, { to, kind }] of turns) if (assign(from, { act: 'argue', eventKind: kind, look: to, tag: tr('studio.talk.' + kind) })) {
      say(from, kind, 3, null, 'done'); link(from, to, kind);
      if (isFocus) speaker = from;
    }
    // 总结：主持人站上椅子讲，大家朝他转过去。他去翻文件、查资料时照样坐着做
    const summing = n.state === 'running' && n.phase === 'summary' && state(mod) === 'write' && owns(mod), doing = activity[mod]?.k;
    if (summing && isFocus) folder = true;
    if (summing && isFocus && (!doing || doing === 'think' || doing === 'write')) {
      const seat = seatOf(j, mod), quiet = globalThis.NowState.quietFor(seat);
      hostLight = 1;
      assign(mod, { stand: true, act: 'speak', look: 'audience', urgent: true, slow: !!quiet, tag: tr('studio.act.summary') });
      say(mod, 'sum', 4, quiet ? word('quiet', { t: globalThis.NowState.span(quiet, curLang()) }) : null, quiet ? 'slow' : 'run');
    }
    for (const e of jobParts(j)) {
      if (!owns(e) || taken.has(e)) continue;
      const seat = seatOf(j, e), s = seat?.state;
      if (s === 'write' && n.state === 'running') {
        const quiet = globalThis.NowState.quietFor(seat), text = quiet ? word('quiet', { t: globalThis.NowState.span(quiet, curLang()) }) : word('seat.write');
        liveAction(e, mod && mod !== e ? mod : 'user', seat);
        if (assign(e, { act: 'type', look: 'desk', slow: !!quiet, tag: word('seat.write'), quiet: quiet ? text : null })) say(e, null, 4, text, quiet ? 'slow' : 'run');
      } else if (s === 'start') { assign(e, { act: 'wait', look: 'desk', tag: word('seat.start') }); say(e, null, 3, word('seat.start'), 'start'); }
      else if (s === 'fail') { assign(e, { act: 'fail', look: 'down', tag: word('seat.fail') }); say(e, null, 3, word('seat.fail'), 'fail'); }
      else if (s === 'done') { assign(e, { act: 'listen', look: writer || 'board', tag: word('seat.done') }); say(e, null, 2, word('seat.done'), 'done'); }
      else if (e === cast.sender && n.state !== 'unknown') {
        const T = cast.engines[0];
        const tag = T ? tr('studio.act.waitFor', { name: Mem.name(T) }) : word('seat.wait');   // 和右栏一样写清楚在等谁
        assign(e, { act: 'wait', look: T || 'board', tag }); say(e, null, 1, tag, 'wait');
      } else if (e === mod) assign(e, { act: 'listen', look: speaker || writer || 'board', tag: tr('studio.act.moderate') });
      else assign(e, { act: 'listen', look: summing ? mod : 'board', turnToStage: summing && isFocus, tag: tr(summing ? 'studio.act.hearSummary' : 'studio.act.idle') });
    }
    if (summing && plan[mod].act === 'speak') for (const e of cast.engines) link(mod, e, 'summary');
    if (owns(mod) && cast.engines.includes(mod) && !summing) plan[mod].tag += ' · ' + tr('studio.act.alsoMod');
  };
  // 一场会商里每个人该干什么（isFocus：议题板上的主场；其他进行中的会商就在各自桌上做）
  const applyJob = (j, isFocus) => {
    showing = j.id;
    const live = st.live?.[j.id], rehearsal = !!st.demoKey && !live;
    const cast = casts.get(j), parts = cast.engines.filter(owns);
    const mod = owns(cast.mod) ? cast.mod : null;
    if (j.kind === 'ask') {
      const T = cast.engines[0], sender = cast.sender;
      const label = tr('studio.act.answering');
      liveAction(T, sender); assign(T, { act: 'ponder', look: 'desk', tag: label }); say(T, null, 3, label);
      if (sender !== T) assign(sender, { act: 'wait', look: T || 'board', tag: tr('studio.act.waitFor', { name: Mem.name(T) }) });
      if (isFocus) lead = T;
      return;
    }
    const modIsPart = mod && parts.includes(mod), phase = j.phase, round = j.round || 0;
    const liveRound = !rehearsal && round >= 1 && phase !== 'verify' && phase !== 'summary';
    const summaryHost = isFocus && phase === 'summary' && !st.demoKey ? mod : null;
    const turns = new Map(), listeners = new Map();
    let lastSpeaker = null;
    if (live && phase !== 'verify' && (liveRound || isFocus && !st.demoKey)) {
      const flow = live.flow || [];
      // 演示的实况幕只用当前一拍；真实轮次可以多人同时交稿。
      for (const f of st.demoKey ? flow.slice(-1) : flow) {
        if (now - f.t > 4 || !['statement','challenge','agree'].includes(f.k)) continue;
        const from = Mem.canon(f.from), to = Mem.canon(f.to);
        if (from === to) continue;
        turns.delete(from);   // 同一人再次发言时，主持人的视线也跟随最后一次交稿的顺序。
        turns.set(from, { to, kind: f.k });
      }
    }
    for (const [from, { to, kind }] of turns) {
      if (!parts.includes(from) || from === summaryHost || (to !== 'user' && !owns(to))) continue;
      if (activity[from] && activity[from].k !== 'think') continue;
      const tag = tr('studio.talk.' + kind);
      if (!assign(from, { act:'argue', eventKind:kind, look:to, tag })) continue;
      say(from, kind, 3); link(from, to, kind);
      listeners.set(to, from); lastSpeaker = from;
      if (isFocus) speaker = from;
    }
    for (const e of jobParts(j)) {
      if (taken.has(e) || (e === summaryHost && ['think','write'].includes(activity[e]?.k))) continue;
      liveAction(e, mod && mod !== e ? mod : 'user');
    }
    if (phase === 'verify' && !rehearsal) {
      for (const e of jobParts(j)) assign(e, { act: 'idle', look: 'board', tag: tr('studio.act.idle') });
      if (mod) plan[mod].crown = true;
      return;
    }
    if (liveRound) {
      const label = tr('studio.act.round', { n: round });
      for (const e of parts) {
        assign(e, { act:'ponder', look:listeners.get(e) || 'desk', tag:label });
        say(e, null, 1, label);
      }
      if (mod) { assign(mod, { act: 'listen', look:lastSpeaker || 'board', tag:label }); plan[mod].crown = true; }
      if (isFocus) lead = mod || parts[0];
      return;
    }
    if (isFocus) {
      if (phase === 'summary' && mod) { hostLight = 1; assign(mod, { stand: true, act: 'speak', look: 'audience', urgent: true, tag: tr('studio.act.summary') }); for (const e of parts) assign(e, { act: 'listen', look: mod, turnToStage: true, tag: tr('studio.act.hearSummary') }); lead = mod; folder = true;
        say(mod, 'sum', 3); for (const e of parts) link(mod, e, 'summary'); }
      else if (phase === 'verify') {
        fetchBooks(parts, mod, true);
        if (mod && !modIsPart) assign(mod, { stand: true, act: 'read', look: 'audience', tag: tr('studio.act.verify') });
        lead = mod || parts[0];
      } else {
        if (mod && !modIsPart) assign(mod, { stand: true, act: 'conduct', look: 'audience', tag: tr('studio.act.moderate') });
        if (rehearsal && round >= 1 && parts.length > 1) {
          const beat = roundBeat = roundTurn(parts, t, stageStart);
          for (const e of parts) {
            const speaks = e === beat.speaker, notes = !beat.huddle && (beat.pair ? beat.beat >= 2.4 : e !== beat.next);
            const target = speaks ? (!beat.pair && !beat.huddle && beat.beat >= 2.4 ? parts[(beat.slot + parts.length - 1) % parts.length] : beat.next) : beat.speaker;
            assign(e, { act: speaks ? 'argue' : notes ? 'type' : 'ponder', look: notes && !speaks && beat.beat % 1.4 > .32 ? 'desk' : target,
              turn: beat.huddle ? 0 : speaks ? .35 : .2, toward: target, slide: beat.huddle ? .13 : speaks ? .10 : 0,
              tag: tr('studio.act.round', { n: round }) });
          }
          // 质询：发言的人 → 被质询的；圆桌碰头（两位时来回，三位以上两两之间）都连
          if (!beat.huddle) { const target = plan[beat.speaker].toward; say(beat.speaker, 'challenge', 3); link(beat.speaker, target, 'challenge'); }
          else {
            say(beat.speaker, 'discuss', 3);
            if (parts.length <= 4) for (let i = 0; i < parts.length; i++) for (let k = i + 1; k < parts.length; k++) link(parts[i], parts[k], 'huddle', true);
            else for (let i = 0; i < parts.length; i++) link(parts[i], parts[(i + 1) % parts.length], 'huddle', true);
          }
        } else {
          for (const e of parts) assign(e, { act: rehearsal ? 'type' : 'ponder', look: 'desk', tag: round === 0 ? tr('studio.act.opening') : tr('studio.act.debating') });
          // 辩论开场：主持人给每位辩手分配任务
          if (round === 0 && mod && rehearsal) { hostLight = 1; if (modIsPart && t - stageStart < 6) Object.assign(plan[mod], { stand: true, act: 'conduct', look: 'audience', tag: tr('studio.act.moderate') }); say(mod, 'assign', 3); for (const e of parts) if (e !== mod) { say(e, 'draft', 1); link(mod, e, 'assign'); } }
          if (round === 0 && live) for (const f of live.flow || []) if (f.k === 'assign' && f.from !== f.to && now - f.t <= 4) {
            const from = Mem.canon(f.from);
            if (plan[from]?.act !== 'argue') say(from, 'assign', 3);
            link(from, Mem.canon(f.to), 'assign');
          }
        }
        lead = mod || parts[0];
      }
      if (modIsPart && phase !== 'summary' && plan[mod]) plan[mod].tag += ' · ' + tr('studio.act.alsoMod');
      if (mod) plan[mod].crown = true;
    } else {
      for (const e of parts) assign(e, { act: 'type', look: 'desk', tag: phaseText(j) });
      if (mod) { assign(mod, { act: 'type', look: 'desk', tag: tr('studio.act.moderate') }); if (!plan[mod].crown) plan[mod].crown = true; }
    }
  };
  const play = (j, isFocus) => (j.now ? applyNow : applyJob)(j, isFocus);
  if (focus && focus.state !== 'queued') { focusId = focus.id; play(focus, true); }
  for (const j of running) if (j !== focus) play(j, false);
  // 排队：不在任何进行中会商里的成员去门口的排队墙前排成一列
  let qi = 0;
  const waitingMembers = j => j.kind === 'ask' ? [casts.get(j).sender] : jobParts(j);
  const reserved = queued.find(j => !waitingMembers(j).some(e => available(e) && owner[e] === j.id));
  for (const j of queued) {
    showing = j.id;
    for (const e of waitingMembers(j)) if (owns(e) && !taken.has(e)) {
      const slot = qi++, label = phaseText(j);
      assign(e, { ...(slot < QUEUE.n ? { spot: 'queue', slot, note:true, urgent:true } : {}), act: 'wait', look: slot ? 'table' : 'queue', tag: label });
      say(e, null, 1, label, 'queue');
    }
  }
  showing = null;
  // 只有交出去的事在外面时，议题板写交接的题目和从谁到谁
  const handoff = guests.map((g) => ({ g, from: g.from ? Mem.canon(g.from) : null })).find(({ g }) => GUEST_NOW.has(g.state) && globalThis.NowState);
  if (focus) {
    // 在排队的那一场里、还没轮到的人照常等着。哪一场都没参加的合上电脑，安静地看着
    const cast = new Set(jobs.flatMap(jobParts));
    for (const e of ids) if (!taken.has(e)) {
      if (busy(e)) Object.assign(plan[e], { act: 'type', look: 'desk', tag: (st.engines[e] && st.engines[e].say) || tr('studio.act.otherJob') });
      else if (cast.has(e)) Object.assign(plan[e], { act: 'listen', look: watch || lead || 'board', tag: tr('studio.act.idle') });
      else Object.assign(plan[e], { act: 'listen', look: watch || lead || 'board', turnToStage: focus.phase === 'summary', tag: tr('studio.act.notIn'), shut: true });
    }
    if (jobs.length >= 2) {
      const cards = [];
      jobs.forEach((j) => {
        const q = j.state === 'queued', ask = j.kind === 'ask' && !q && !j.agStarting;
        cards.push({ id: j.id, title: j.title, colors: jobColors(j), status: (ask ? Mem.name(casts.get(j).engines[0]) + ' · ' : '') + phaseText(j), queued: q, kind: markOf(j), focus: j === focus && !q });
      });
      board = { mode: 'cards', cards, total: jobs.length };
    } else {
      const j = focus, queuedOnly = j.state === 'queued';
      const cast = casts.get(j), parts = cast.engines, mod = cast.mod;
      // 胶囊：单问是「提问的 → 回答的」；辩论是主持人在最前（戴金色小皇冠），后面是发言的成员。line 是同一件事的文字版（读屏 / 悬停标签用）
      let chips = [], line = '';
      if (j.kind === 'ask') {
        const T = parts[0], S = cast.sender, fromMember = S !== 'user';
        if (T) {
          chips = [fromMember ? { label: Mem.name(S), color: Pal.agent(S) } : { label: tr('studio.board.you') }, { arrow: true }, { label: Mem.name(T), color: Pal.agent(T) }];
          line = fromMember ? tr('studio.board.ask', { from: Mem.name(S), to: Mem.name(T) }) : tr('studio.board.askYou', { to: Mem.name(T) });
        }
      } else {
        chips = (mod ? [{ label: Mem.name(mod), color: Pal.agent(mod), mod: true }] : []).concat(parts.filter((e) => e !== mod).map((e) => ({ label: Mem.name(e), color: Pal.agent(e) })));
        line = chips.map((c) => (c.mod ? `${c.label} · ${tr('studio.board.modShort')}` : c.label)).join(tr('studio.list.sep'));
      }
      // 排队的那一场：阶段胶囊已经写着「排队中」，下面照常是谁问谁 / 谁会来（「等前面的会商结束」这句说明只在悬停标签和读屏里）
      const verify = j.phase === 'verify' && j.state === 'running' && (j.now ? j.now.verify : null), stopwatch = !queuedOnly && (!j.now || ['running','starting'].includes(j.now.state));
      board = { mode: 'single', queued: queuedOnly, kind: markOf(j), phase: phaseText(j), title: j.title, chips, line, started: stopwatch ? j.started : null, ...(verify?.length === 2 && verify[1] > 0 ? { verify, step: tr('studio.board.phase.verify') } : {}) };
    }
    if (!focusId) focusId = focus.id;
  } else if (st.recent && (st.recent.state === 'done' || st.recent.state === 'error')) {
    const r = st.recent, inv = partsOf(r).filter(available);
    recentKind = r.state; focusId = r.id;
    if (r.state === 'done') {
      lead = Mem.canon((r.kind === 'ask' ? (r.engines || [])[0] : r.mod) || inv[0] || '');
      if (r.kind === 'ask') assign(lead, { act: 'idle', urgent: true, look: 'audience', tag: tr('studio.act.done') });
      else {
        for (const e of inv) assign(e, { act: 'clap', urgent: true, look: lead, turnToStage: true, tag: tr('studio.act.done') });
        if (has(lead)) { taken.delete(lead); hostLight = 1; assign(lead, { stand: true, urgent: true, crown: lead === Mem.canon(r.mod), act: 'bow', look: 'audience', tag: tr('studio.act.done') }); }
      }
      board = { mode: 'done', title: r.title }; folder = true;
    } else {
      const returned = st.live?.[r.id]?.flow?.findLast((f) => f.k === 'error')?.from || r.returnedBy, lost = failedOf(r);
      const failed = lost.length ? lost.filter(available) : returned ? [Mem.canon(returned)].filter(available) : inv;
      lead = failed[0] || lost.find(has) || null;
      for (const e of failed) assign(e, { act: 'error', urgent: true, look: 'down', tag: tr('studio.act.error') });
      for (const e of ids) if (!taken.has(e)) Object.assign(plan[e], { act: 'listen', look: lead || 'board' });
      board = { mode: 'error', title: r.title, who: lost.length ? lost.map((e) => Mem.name(e)).join(curLang() === 'zh' ? '、' : ', ') : '' };
    }
  } else if (handoff) {
    const { g, from } = handoff, name = Mem.name(Mem.canon(g.id)), who = from && from !== 'user' ? { label: Mem.name(from), color: Pal.agent(from) } : { label: tr('studio.board.you') };
    board = { mode: 'single', kind: { writing: 'run', returned: 'done', failed: 'fail' }[g.state] || 'out', phase: word(['returned','failed'].includes(g.state) ? 'guest.' + g.state : 'phase.handoff'), title: g.topic || '', chips: [who, { arrow: true }, { label: name, color: Pal.agent(Mem.canon(g.id)) }], line: who.label + ' → ' + name, started: null };
    focusId = g.job || null;
  } else if ((hour < 7 || hour >= 23) && !st.demoAwake && !guests.length) {
    for (const e of ids) Object.assign(plan[e], { spot: 'pad', act: 'sleep', look: 'none', tag: tr('studio.act.sleep') });
    board = { mode: 'night' }; lamps = 'off';
  } else {
    board = { mode: 'idle', today: st.today || 0, last: st.last ? st.last.title : '', lastState: st.last?.state || '' };
    if (st.last) focusId = st.last.id;
  }
  const agOff = ag.offline && has('antigravity');
  if (startup) {
    plan.antigravity = { spot: 'seat', act: card.st === 'starting' ? 'wait' : 'error', look: 'desk', tag: card.say };
    says.antigravity = { text: card.say, prio: 3, kind: card.st === 'starting' ? 'start' : 'fail' };
  } else if (agOff) plan.antigravity = { spot: 'away', act: 'away', look: 'none', icon: '', tag: tr('studio.act.away') };
  // 访客（Muse）：交出去还没动笔时坐着读信，不打字；回答文件真的在变才打字；带回时站起来递回结论。
  // 交出它的成员先做交接，随后照常做自己的事（指到他会写着在等谁）；到时间没带回的不留座，门边挂一块牌子
  for (const g of guests) {
    const id = Mem.canon(g.id), from = g.from ? Mem.canon(g.from) : null, age = now - g.since, name = Mem.name(id), NS = globalThis.NowState;
    const helper = from && from !== id && has(from) && !taken.has(from) && !(from === 'antigravity' && (ag.offline || startup)) ? from : null;
    const line = (a, b, kind) => { if (!links.some((l) => l.from === a && l.to === b || l.from === b && l.to === a)) links.push({ from: a, to: b, kind, both: false }); };
    if (g.state === 'leaving') { plan[id] = { spot: 'away', act: 'idle', look: 'none', urgent: true, tag: '' }; continue; }
    if (!NS || !GUEST_NOW.has(g.state) || g.state === 'returned' && !g.handoff) {   // 旧数据
      const back = g.state === 'returned', fresh = !back && age < 6, tag = tr(back ? 'studio.act.guestBack' : 'studio.act.guestWork');
      Object.assign(plan[id], { spot: 'seat', look: 'desk', shut: false, tag }, back ? { act: 'present', look: 'audience', stand: true } : { act: 'ponder' });
      says[id] = { text: tag, prio: 5, guest: true, kind: back ? 'done' : 'run' };
      if (helper) {
        const mine = back ? tr('studio.act.gotBack', { name }) : fresh ? tr('studio.act.handoffTo', { name }) : tr('studio.act.waitFor', { name });
        Object.assign(plan[helper], { shut: false, look: id, tag: mine }, back ? { act: 'listen' } : fresh ? { act: 'argue', eventKind: 'assign' } : { act: 'wait' });
        says[helper] = { text: mine, prio: 5, guest: true, kind: back ? 'done' : fresh ? 'out' : 'wait' }; taken.add(helper);
        if (back) line(id, helper, 'answer'); else line(helper, id, 'assign');
      }
      continue;
    }
    const out = NS.since(g.since), tag = word('guest.' + g.state);
    if (g.state === 'out') { Object.assign(plan[id], { spot: 'seat', act: 'letter', look: 'desk', shut: true, from, tag }); says[id] = { text: out >= 60000 ? tag + ' ' + NS.span(out, curLang()) : tag, prio: 5, guest: true, kind: 'out' }; }
    else if (g.state === 'writing') { Object.assign(plan[id], { spot: 'seat', act: 'type', look: 'desk', shut: false, tag }); says[id] = { text: tag, prio: 5, guest: true, kind: 'run' }; }
    else if (g.state === 'returned') { Object.assign(plan[id], { spot: 'seat', act: 'present', look: 'audience', stand: true, shut: false, tag }); says[id] = { text: tag, prio: 5, guest: true, kind: 'done' }; }
    else { Object.assign(plan[id], { spot: 'seat', act: 'fail', look: 'down', shut: true, tag }); says[id] = { text: tag, prio: 5, guest: true, kind: 'fail' }; }
    if (!helper) continue;
    if (g.state === 'returned') { Object.assign(plan[helper], { act: 'listen', look: id, shut: false, tag: tr('studio.act.gotBack', { name }) }); line(id, helper, 'answer'); }
    else if (g.state !== 'failed') {
      const fresh = age < 6, mine = tr(fresh ? 'studio.act.handoffTo' : 'studio.act.waitFor', { name });
      Object.assign(plan[helper], { shut: false, tag: mine }, fresh ? { act: 'argue', eventKind: 'assign', look: id } : {});
      if (fresh) { says[helper] = { text: mine, prio: 5, guest: true, kind: 'out' }; line(helper, id, 'assign'); }
    }
  }
  for (const e of ids) if (owner[e] != null) plan[e].jobId = owner[e];
  if (shelfSlots.size > 1) for (const e of searchers) plan[e].climb = false;
  // 灯只照头顶写着「在写」的人（kind 是 run 或 slow）；谁都没在写，就没有这束光
  const lights = ids.filter((e) => ['run','slow'].includes(says[e]?.kind) && plan[e].spot !== 'away').map((e) => ({ id: e, dim: says[e].kind === 'slow', main: hostLight === 1 && !!plan[e].stand }));
  return { plan, owner, waiting, ag, board, lights, shelfLit: running.some((j) => j.phase === 'verify' && j.state === 'running'), lamps, focus: focusId, folder, lead, hostLight, tabs, recentKind, jobs, roundBeat, speaker: speaker || roundBeat?.speaker, reserved, verifyCrew, says, links,
    verifyJob: verifyCrew?.length ? focus : null };
}
const HAS_REACH = Critters.STATES?.includes('reach');
const ACT2STATE = { idle: 'idle', listen: 'idle', present: 'speak', speak: 'speak', bow: 'done', clap: 'done', conduct: 'mod', argue: 'speak', ponder: 'think', type: 'run', wait: 'wait', read: 'review', compare: 'review', fetch: HAS_REACH ? 'reach' : 'review', sort: HAS_REACH ? 'reach' : 'review', lens: 'review', error: 'error', sleep: 'sleep', browse: 'review', reading: 'idle', water: 'idle', gaze: 'idle', away: 'off', walk: 'idle', fail: 'idle', letter: 'idle' };
// 空闲时的走动：每一趟都有看得出的目的，到了做一会儿事再回座位
const PURPOSES = [
  { key: 'book', spot: 'shelf', act: 'browse', look: 'shelf', stay: 7, back: 'reading', backFor: 22, tag: 'studio.act.browse', backTag: 'studio.act.read' },
  { key: 'water', spot: 'plant', act: 'water', look: 'plant', stay: 7, tag: 'studio.act.water' },
  { key: 'window', spot: 'window', act: 'gaze', look: 'window', stay: 9, tag: 'studio.act.gaze' },
  { key: 'archive', spot: 'archive', act: 'read', look: 'desk', stay: 6, tag: 'studio.act.archive' },
];
const DEBOUNCE = 1.5, DWELL = 6;
// 写的人头顶那束光：站着总结最亮，一个人在写次之，几个人同时写各自弱一些；很久没动静的再暗一档，动作也放慢
const BEAM = { main: 1, solo: .8, many: .5, quiet: .45 }, SLOW = .35;
const REST_AFTER = 30000;   // 看不见多久以后归还显存（毫秒）
// 完成庆祝的时间线（动效规范原稿 5.2，单位秒；T=0 = 主持人登台站定，赶路最多等 wait 秒）
const CHEER = { wait: 1.8, spot: 0.65, ringAt: 0.08, ring: 0.42, tickAt: 0.38, tick: 0.54, tickKnee: 0.36, leadAt: 0.16, crowdAt: 0.25, step: 0.09, confettiAt: 0.22, confettiN: 30, confettiY: 2.4, glowAt: 0.77, glow: 0.3, end: 3.8 };
const BOARD_END = 1.25;   // 议题板动效（圈、勾、绿意微光）全部落定的时刻
// 每场会商的完成庆祝只放一次：记在模块里（工作室卸载再挂上也记得），同一个 id 再推进来不重放
const FX_SEEN = new Set();
const FX_PENDING = new Map();
const LIVE_JOB_MEMO = new Map();
const LIVE_FLOW_SEEN = new Set();

/* ───────── 演示 ───────── */
const T_DEBATE = { kind: 'debate', engines: ['claude', 'codex'], mod: 'antigravity', title: '@t2' };
const DEMO = [
  { s: 12, key: 'idle', mail: 0 },
  { s: 12, key: 'queued', mail: 1, jobs: [{ id: 'd1', kind: 'ask', state: 'queued', engines: ['claude'], sender: 'codex', title: '@t1' }] },
  { s: 15, key: 'ask', mail: 3, jobs: [{ id: 'd1', kind: 'ask', state: 'running', engines: ['claude'], sender: 'codex', title: '@t1' }] },
  { s: 13, key: 'opening', mail: 3, jobs: [{ id: 'd2', state: 'running', phase: 'opening', round: 0, ...T_DEBATE }] },
  { s: 46, key: 'round', mail: 3, ensemble: true, jobs: [{ id: 'd2', state: 'running', phase: 'round', round: 2, ...T_DEBATE }] },
  { s: 13, key: 'summary', mail: 3, jobs: [{ id: 'd2', state: 'running', phase: 'summary', round: 2, ...T_DEBATE }] },
  { s: 30, hour: 21, key: 'verify', mail: 3, ensemble: true, jobs: [{ id: 'd2', state: 'running', phase: 'verify', round: 2, verifyCounts: { verified: 2, doubtful: 1, missing: 1 }, ...T_DEBATE }] },
  { s: 12, hour: 17, key: 'done', mail: 7, recent: { id: 'd2', state: 'done', ...T_DEBATE } },
  { s: 10, key: 'error', mail: 7, recent: { id: 'd3', state: 'error', kind: 'ask', engines: ['codex'], title: '@t3' } },
  { s: 16, key: 'multi', mail: 1, jobs: [
    { id: 'm1', state: 'running', phase: 'round', round: 1, ...T_DEBATE, started: -260 },
    { id: 'm2', kind: 'ask', state: 'running', engines: ['antigravity'], sender: 'claude', title: '@t5', started: -95 },
    { id: 'm3', kind: 'ask', state: 'running', engines: ['codex'], sender: 'antigravity', title: '@t6', started: -40 },
  ] },
  { s: 18, key: 'five', mail: 3, extra: 2, jobs: [{ id: 'f1', kind: 'debate', state: 'running', phase: 'round', round: 1, engines: ['claude', 'codex', '+0', '+1'], mod: 'antigravity', title: '@t4' }] },
  { s: 10, key: 'night', mail: 0, night: true },
  { s: 10, key: 'offline', mail: 0, agOff: true },
  { s: 65, key: 'liveAsk', jobs: [{ id: 'live-q', state: 'running', kind: 'ask', sender: 'codex', engines: ['claude'], title: '@t1' }],
    seats: { ask: 'claude' }, activity: [[5, 'ask', 'search'], [25, 'ask', 'read'], [40, 'ask', 'think'], [47, 'ask', 'write']],
    events: [[3, 'ask', 'codex', 'claude'], [57, 'answer', 'claude', 'codex'], [60, 'fetched', 'claude', 'codex']], end: [57, 'done'] },
  { s: 51, key: 'liveDebate', jobs: [{ id: 'live-d', state: 'running', phase: 'opening', round: 0, ...T_DEBATE }],
    seats: { a: 'claude', b: 'codex', mod: 'antigravity' },
    activity: [[4, 'a', 'search'], [5, 'b', 'read'], [20, 'a', 'write'], [21, 'b', 'write'], [26, 'a', null], [27, 'b', null]],
    events: [[3, 'assign', 'antigravity', 'claude'], [3.7, 'assign', 'antigravity', 'codex'], [26, 'statement', 'claude', 'antigravity'], [27, 'statement', 'codex', 'antigravity'],
      [29, 'assign', 'antigravity', 'claude'], [29.7, 'assign', 'antigravity', 'codex'], [33, 'statement', 'claude', 'antigravity'], [33.3, 'challenge', 'claude', 'codex'],
      [37, 'statement', 'codex', 'antigravity'], [37.3, 'agree', 'codex', 'claude'], [47, 'summary', 'antigravity', 'user']], end: [47, 'done'] },
  { s: 13, key: 'liveError', jobs: [{ id: 'live-e', state: 'running', kind: 'ask', sender: 'codex', engines: ['antigravity'], title: '@t3' }],
    seats: { ask: 'antigravity' }, activity: [[2, 'ask', 'tool']], events: [[1, 'ask', 'codex', 'antigravity'], [7, 'error', 'antigravity', 'codex']], end: [7, 'error'] },
];

/* ───────── 样式：工作室自己的 DOM（悬停小标签、读屏列表、名牌卡、"需要你"气泡）全写在这里，颜色只用面板的令牌 ─────────
   基础样式包在 :where() 里（特异性为 0）：面板有同名规则时以面板为准，概念稿这类没有定义的页面直接用这里的默认值。
   悬停小标签和读屏列表是工作室独有的，用正常特异性（读屏列表要压过面板旧的 .hall3d-tag 胶囊样式）。 */
function injectStyle() {
  if (document.getElementById('hall3d-v41')) return;
  const s = document.createElement('style'); s.id = 'hall3d-v41';
  s.textContent = `:where(.hall3d){position:relative;width:100%;height:100%}
:where(.hall3d-stage){position:absolute;inset:0;overflow:hidden}
:where(.hall3d-canvas){position:absolute;inset:0;width:100%;height:100%;display:block}
:where(.hall3d-labels){position:absolute;inset:0;pointer-events:none}
:where(.hall3d-tip){position:absolute;z-index:3;min-width:180px;padding:12px 14px;border-radius:14px;background:var(--glass,rgba(255,255,255,.9));backdrop-filter:blur(14px) saturate(1.2);border:1px solid var(--hair2,rgba(28,29,33,.14));box-shadow:var(--pop,0 24px 48px -20px rgba(20,24,40,.4));pointer-events:none;font:13px/1.45 var(--font,"Segoe UI",sans-serif);color:var(--ink1,#1c1d21)}
:where(.hall3d-tip .t-h){display:flex;align-items:center;gap:8px}:where(.hall3d-tip .t-h i){width:8px;height:8px;border-radius:50%}:where(.hall3d-tip .t-h b){font-size:14px;font-weight:600}:where(.hall3d-tip .t-h span){color:var(--ink3,#8a8d97);font-size:12px}
:where(.hall3d-tip .t-m){color:var(--ink3,#8a8d97);font-size:12px;margin-top:2px}:where(.hall3d-tip .t-a){margin-top:8px;font-weight:600}
:where(.hall3d-ask){pointer-events:auto;display:flex;align-items:center;gap:8px;padding:6px 6px 6px 12px;border-radius:14px;background:var(--glass,rgba(255,255,255,.9));backdrop-filter:blur(12px) saturate(1.2);border:1px solid var(--hair2,rgba(28,29,33,.14));box-shadow:var(--pop,0 14px 30px -12px rgba(20,24,40,.5));font:600 12px/1 var(--font,"Segoe UI",sans-serif);color:var(--ink1,#1c1d21);white-space:nowrap}
:where(.hall3d-ask[hidden]){display:none}
:where(.hall3d-ask i){width:8px;height:8px;border-radius:50%;background:var(--ok,#1e9a68);box-shadow:0 0 0 4px color-mix(in srgb,var(--ok,#1e9a68) 20%,transparent)}
:where(.hall3d-ask[data-tone=bad] i){background:var(--bad,#d2432f);box-shadow:0 0 0 4px color-mix(in srgb,var(--bad,#d2432f) 20%,transparent)}
.hall3d-ask button{appearance:none;border:0;border-radius:10px;height:26px;padding:0 12px;background:var(--accent,var(--ink1,#1c1d21));color:var(--on-accent,#fff);font:600 12px/1 var(--font,"Segoe UI",sans-serif);cursor:pointer}
:where(.hall3d-ask)::after{content:"";position:absolute;left:var(--tip-pin,50%);bottom:-6px;width:12px;height:12px;background:inherit;border-right:1px solid var(--hair2,rgba(28,29,33,.14));border-bottom:1px solid var(--hair2,rgba(28,29,33,.14));transform:translateX(-50%) rotate(45deg)}
.hall3d-pin{pointer-events:none}.hall3d-pin>.hall3d-ask{position:relative;margin-bottom:12px}
@media (max-width:480px){.hall3d-pin>.hall3d-ask{gap:6px;padding:4px 4px 4px 8px;border-radius:12px;font-size:11px}.hall3d-pin>.hall3d-ask button{height:24px;padding:0 10px;border-radius:8px;font-size:11px}}
.hall3d-tip .t-h small{font-weight:500;color:var(--ink3,#8a8d97);margin-left:2px}
.hall3d-talk{transition:opacity var(--dur-slow) var(--ease-standard)}[data-held]>.hall3d-talk{opacity:.74;--st-run:var(--st-wait)}
.hall3d-canvas{transition:opacity var(--dur-base) var(--ease-standard)}.hall3d-canvas.is-warming{opacity:0}
.hall3d-hint{position:absolute;left:0;top:0;z-index:3;display:flex;align-items:center;gap:8px;height:26px;padding:0 10px;border-radius:6px;box-sizing:border-box;
  background:var(--glass,rgba(255,255,255,.9));backdrop-filter:blur(12px) saturate(1.2);border:1px solid var(--hair2,rgba(28,29,33,.14));box-shadow:var(--sh2,0 10px 24px -12px rgba(20,24,40,.35));
  font:600 12px/1 var(--font,"Segoe UI",sans-serif);color:var(--ink1,#1c1d21);white-space:nowrap;font-variant-numeric:tabular-nums;pointer-events:none;
  opacity:0;transform:translate(-50%,calc(-100% + 3px));transition:opacity var(--dur-fast) var(--ease-decelerate),transform var(--dur-fast) var(--ease-decelerate)}
.hall3d-hint.on{opacity:1;transform:translate(-50%,-100%)}
.hall3d-hint.kb{outline:2px solid var(--focus,rgba(47,107,216,.45));outline-offset:2px}
.hall3d-hint.agenda{display:block;height:auto;max-width:min(460px,calc(100% - 16px));padding:7px 10px;white-space:normal;overflow-wrap:anywhere;line-height:1.4}
.hall3d-hint.agenda b,.hall3d-hint.agenda span:not(:empty){display:block}
.hall3d-hint.agenda span{white-space:pre-line}
.hall3d-hint.agenda span::before{display:none}
.hall3d-hint span{display:inline-flex;align-items:center;gap:4px;font-weight:500;color:var(--ink3,#8a8d97)}
.hall3d-hint span:empty{display:none}
.hall3d-hint span::before{content:"";width:1px;height:10px;margin-right:4px;background:var(--hair2,rgba(28,29,33,.14))}
.hall3d-more{display:inline-flex;align-items:center;height:18px;padding:0 6px;border-radius:9px;box-sizing:border-box;background:var(--glass,rgba(255,255,255,.9));backdrop-filter:blur(10px);border:1px solid var(--hair2,rgba(28,29,33,.14));
  font:600 11px/1 var(--font,"Segoe UI",sans-serif);color:var(--ink2,#5f667e);font-variant-numeric:tabular-nums;pointer-events:none;white-space:nowrap}
.hall3d-more[hidden]{display:none}
@media (prefers-reduced-motion:reduce){.hall3d-hint,.hall3d-canvas{transition:none}}
.hall3d .hall3d-sr{position:absolute;width:1px;height:1px;margin:-1px;padding:0;border:0;overflow:hidden;clip-path:inset(50%);white-space:nowrap;list-style:none}
.hall3d .hall3d-sr .hall3d-tag{display:block;transform:none;box-shadow:none;backdrop-filter:none}
.hall3d-navdbg{position:absolute;left:12px;bottom:12px;z-index:4;max-width:420px;padding:10px 12px;border-radius:12px;background:var(--glass,rgba(255,255,255,.94));font:12px/1.5 ui-monospace,Consolas,monospace;color:var(--ink1,#1c2133);box-shadow:var(--pop,0 10px 30px -12px rgba(0,0,0,.4));white-space:pre-wrap}`;
  document.head.appendChild(s);
}

/* ───────── 主体 ───────── */
export function mount(host, getState, opts = {}) {
  performance.mark('hall:mount');
  host.classList.add('hall3d');
  host.innerHTML = '';
  injectStyle();
  const wrap = document.createElement('div'); wrap.className = 'hall3d-stage'; host.appendChild(wrap);
  const canvas = document.createElement('canvas'); canvas.className = 'hall3d-canvas is-warming'; canvas.setAttribute('aria-hidden', 'true'); wrap.appendChild(canvas);   // 画面的文字版在下面的读屏列表里。放进页面时就藏着，画好第一帧才淡入（先亮后藏会多跑一次淡出，着色器编得快时看上去就是一下跳到全亮）
  const tip = document.createElement('div'); tip.className = 'hall3d-tip'; tip.hidden = true; wrap.appendChild(tip);
  tip.innerHTML = '<div class="t-h"><i></i><b></b><span></span></div><div class="t-a"></div><div class="t-m"></div>';
  // 旧版面板和已保存的主题仍可能传入原来的主题名。
  const roomTheme = (name) => name === 'blueprint' ? 'glass' : name;
  let themeName = roomTheme(opts.theme);
  if (!Object.hasOwn(THEMES, themeName)) themeName = 'porcelain';
  let T = THEMES[themeName];
  themeDark = !!T.dark;
  if (curLang() === 'ko') ensureKoFont(() => redrawText());
  const quality = opts.quality || (matchMedia('(max-width: 760px)').matches ? 'low' : 'high');
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: quality !== 'high', alpha: true, powerPreference: 'high-performance', preserveDrawingBuffer: !!opts.preserve });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap; renderer.shadowMap.autoUpdate = false;
  const restoreShadows = () => { renderer.shadowMap.needsUpdate = true; };
  canvas.addEventListener('webglcontextrestored', restoreShadows);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, quality === 'low' ? 1.25 : 1.5));
  renderer.setClearColor(0x000000, 0);
  const scene = new THREE.Scene();
  // 彩色、AO、图标与 CSS2D 共享这一帧的世界矩阵，每次 render 只更新一次。
  scene.matrixWorldAutoUpdate = false;
  // 环境光是在显卡上现算的一张图。显卡重置（更新驱动、休眠醒来）以后内容会丢，要重算，不然整间屋子一直偏暗
  let envTarget = null;
  function buildEnv() {
    const old = envTarget, pm = new THREE.PMREMGenerator(renderer), studioEnv = new RoomEnvironment();
    envTarget = pm.fromScene(studioEnv, 0.04); scene.environment = envTarget.texture;
    studioEnv.dispose(); pm.dispose(); old?.dispose();
  }
  buildEnv();
  const restoreEnv = () => { buildEnv(); freshSets(); aoDirty = true; kick(); };
  canvas.addEventListener('webglcontextrestored', restoreEnv);
  scene.environmentIntensity = T.env;
  // 两盏壁灯在房间内，天光、窗边补光、轮廓光和议题板泛光在此创建（主持人的光在桌子区）；换主题只调参数。
  const hemi = new THREE.HemisphereLight(T.hemiSky, T.hemiGround, T.hemiI); scene.add(hemi);
  const sun = new THREE.DirectionalLight(T.sun, T.sunI);
  sun.position.set(-5.5, 11, 8); sun.target.position.set(0.4, 0, -0.5);
  sun.castShadow = true; sun.shadow.mapSize.set(quality === 'low' ? 1024 : 2048, quality === 'low' ? 1024 : 2048);
  Object.assign(sun.shadow.camera, { left: -9.5, right: 9.5, top: 8, bottom: -8, near: 1, far: 30 });
  sun.shadow.radius = 4; sun.shadow.bias = -0.0005; sun.shadow.normalBias = 0.03;
  scene.add(sun, sun.target);
  const fill = new THREE.DirectionalLight(T.fill, T.fillI); fill.position.set(-12, 5, -2.3); fill.target.position.set(0, 0, -1); scene.add(fill, fill.target);
  // 冷白轮廓光（只有黑曜开）：从左后上方打过来（正对着镜头的反方向），绒布的边缘和头顶亮起一圈；这个方向照不到两面墙的内侧，墙不会被它染色
  const rim = new THREE.DirectionalLight(T.rim, T.rimI); rim.position.set(...T.rimPos); rim.target.position.set(0, 0.4, 0); scene.add(rim, rim.target);
  const boardLight = new THREE.PointLight(T.glow, 0, 6, 1.6); boardLight.position.set(BOARD.x, BOARD.y - 0.3, ROOM.z0 + 1.1); scene.add(boardLight);
  const bank = new MatBank(T);
  const room = new Room(bank); scene.add(room.group);
  const nav = new Nav();
  const confetti = new Confetti(scene);
  // 成员、桌子、小家伙
  const C = {}, brains = {};
  let members = [], layout = null, desks = null, rMax = 0.36;
  const ringTex = room.tex.ring;
  // 相机：正交、等轴测。方位角固定 36°；仰角随画布宽高比在 31°（宽画布，原来的样子）和 VIEW.elMax 之间取：画布偏方时稍微俯视一点，房间就能撑满画布而不是上下各空一大条
  const cam = new THREE.OrthographicCamera(-10, 10, 6, -6, 0.1, 100);
  const UP = new THREE.Vector3(0, 1, 0), VIEW = { elMin: 31, elMax: 40, fill: 0.94 };
  const camDir = new THREE.Vector3(), camRight = new THREE.Vector3(), camUp = new THREE.Vector3();
  let camEl = -1;
  function setView(deg) { const el = THREE.MathUtils.degToRad(deg); if (Math.abs(el - camEl) < 1e-5) return false; camEl = el; camDir.set(Math.sin(AZ) * Math.cos(el), Math.sin(el), Math.cos(AZ) * Math.cos(el)); camRight.crossVectors(UP, camDir).normalize(); camUp.crossVectors(camDir, camRight).normalize(); return true; }
  setView(VIEW.elMin);
  const CAM = JSON.parse(JSON.stringify(CAMS));
  let camKey = 'full', camTarget = new THREE.Vector3(...CAM.full.target), camZoom = 1, camTo = { t: camTarget.clone(), z: 1 }, camFullK = 1, camTrip = null;
  const camSpeed = new THREE.Vector3(), camPrev = new THREE.Vector3();
  let zoomSpeed = 0, fullSpeed = 0;

  let baseHalf = { w: 10, h: 6, cx: 0, cy: 0 };
  // 后期：环境光遮蔽（墙角、桌脚的柔和暗部）。走动时降到半分辨率
  let composer = null, gtao = null, aoScale = 1, aoDirty = true, resting = false, restTimer = 0;
  const fxObjects = [];
  if (quality === 'high') {
    const rt = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 });
    composer = new EffectComposer(renderer, rt);
    composer.addPass(new RenderPass(scene, cam));
    gtao = new GTAOPass(scene, cam, 4, 4);
    gtao.output = GTAOPass.OUTPUT.Default; gtao.blendIntensity = 1.0;
    // v4.4：薄的厚度 + 短衰减 + 更强的亮度平滑，去掉书架 / 窗帘 / 墙接缝边缘的颗粒（原来是深度跳变处没被降噪的 AO 噪点）
    gtao.updateGtaoMaterial({ radius: 0.42, distanceExponent: 1.5, thickness: 0.3, scale: 1.0, samples: 24, distanceFallOff: 0.3 });
    gtao.updatePdMaterial({ lumaPhi: 60, depthPhi: 1.5, normalPhi: 3, radius: 10, rings: 3, samples: 24 });
    gtao.blendIntensity = T.dark ? 1.0 : 0.85;
    // 发光的光锥、光斑、彩纸这些不参与遮蔽计算（否则会在它们周围算出假的暗部）
    gtao._overrideVisibility = function () {
      for (const o of fxObjects) if (o.visible) { o.visible = false; this._visibilityCache.push(o); }
      transfers.hideAOEffects(this._visibilityCache);
    };
    // 遮蔽只算出一张图，由最后输出到屏幕的那一步顺手乘上。以前要把整幅画面复制到第二张缓冲再混合一遍；现在两步都不换缓冲，第二张从不使用，显卡也就不为它分配显存。
    gtao.output = GTAOPass.OUTPUT.Off; gtao.needsSwap = false;
    // 遮蔽只有一个数，单通道就够，精度不变
    for (const rt of [gtao.gtaoRenderTarget, gtao.pdRenderTarget]) { rt.texture.format = THREE.RedFormat; rt.depthBuffer = false; }
    gtao.pdMaterial.defines.SAMPLE_LUMINANCE = 'a.r';
    // 静止时遮蔽图几乎不变：只隔几帧重算一次，其余帧直接用上一次的（省掉整场景再画一遍法线）
    const gtaoRender = gtao.render.bind(gtao);
    gtao.render = function (...args) { if (!this.reuse) gtaoRender(...args); };
    const ss = gtao.setSize.bind(gtao);
    gtao.setSize = (w, h) => { aoDirty = true; gtao._full = [w, h]; ss(Math.max(1, Math.round(w * aoScale)), Math.max(1, Math.round(h * aoScale))); };
    composer.addPass(gtao);
    const out = new OutputPass(); out.needsSwap = false;
    Object.assign(out.uniforms, { tAO: { value: gtao.pdRenderTarget.texture }, aoK: { value: 1 } });
    out.material.fragmentShader = out.material.fragmentShader.replace('uniform sampler2D tDiffuse;', 'uniform sampler2D tDiffuse; uniform sampler2D tAO; uniform float aoK;')
      .replace('gl_FragColor = texture2D( tDiffuse, vUv );', 'gl_FragColor = texture2D( tDiffuse, vUv ); gl_FragColor.rgb *= mix( 1.0, texture2D( tAO, vUv ).r, aoK );');
    const outRender = out.render.bind(out);
    out.render = (...args) => { out.uniforms.aoK.value = gtao.blendIntensity; outRender(...args); };
    composer.addPass(out);
  }
  const setAoScale = (k) => { if (!gtao || k === aoScale) return; aoScale = k; if (gtao._full) gtao.setSize(...gtao._full); };
  const collectFx = () => {
    fxObjects.length = 0;
    const decals = new Set(Object.values(C).flatMap(c => c.decalMats || []));
    scene.traverse(o => {
      // 刺绣五官和彩色印花沿毛绒表面贴合，宿主本身已写入法线。两次画同一片会产生假遮蔽。
      // 实例化网格排在普通网格后面、带实例色的又排在不带的后面：环境光遮蔽的法线覆盖材质在"普通 / 实例 / 实例带色"之间来回切就会每次重新算着色器参数（getParameters 占了约一成 CPU）
      if (o.isMesh && !o.userData.fx && !o.layers.isEnabled(FX_LAYER) && o.renderOrder === 0 && !(Array.isArray(o.material) ? o.material.some((m) => m.transparent) : o.material.transparent)) {
        o.renderOrder = (o.isInstancedMesh ? 1 : 0) + (o.instanceColor ? 2 : 0) + (o.isSkinnedMesh ? 4 : 0) + (o.geometry.morphAttributes?.position ? 8 : 0) + (o.geometry.attributes.color ? 16 : 0);
      }
      if (o.userData.fx || o.userData.fuzz || o.isPoints || o.isLine || o.isLine2 || decals.has(o.material)) fxObjects.push(o);
    });
  };
  // "需要你"气泡用 CSS2D 钉在小家伙头顶（会动、能点，常驻在场景里的只有它）
  // 对话线 + 头顶状态小胶囊：叠在画布上的一层 SVG / DOM（在"需要你"气泡之下）
  const talk = createTalkLines(wrap, { font: stack() }); talk.setTheme(themeDark);
  const labels = new CSS2DRenderer(); labels.domElement.className = 'hall3d-labels'; wrap.appendChild(labels.domElement);
  let labelsDirty = true;
  // 悬停小标签：全场只有一枚，指到哪个物件就浮到哪个物件头上（120ms 淡入），键盘聚焦读屏列表里的项时也亮
  const hint = document.createElement('div'); hint.className = 'hall3d-hint'; hint.setAttribute('aria-hidden', 'true'); hint.innerHTML = '<b></b><span></span>'; wrap.appendChild(hint);
  const hintB = hint.firstChild, hintS = hint.lastChild;
  // 读屏 / 智能体 / 键盘：同样的文字放进一组看不见的 .hall3d-tag（议题板、档案柜可以直接按），后面再列出每位成员在做什么
  const sr = document.createElement('ul'); sr.className = 'hall3d-sr'; wrap.appendChild(sr);
  const HOT = ['board', 'shelf', 'queue', 'archive', 'late'];
  // 交接指向的是话题（topic-<键>），由面板的 onTopic 打开；面板没给就不能点
  const isTopic = (id) => String(id || '').startsWith('topic-');
  const canOpen = (id) => !!id && !demo && (isTopic(id) ? !!opts.onTopic : true);
  const openIt = (id) => { if (isTopic(id)) { if (canOpen(id)) opts.onTopic(String(id).slice(6)); } else if (id) opts.onOpen?.(id); };
  const ACTION = { board: () => activateBoard(), archive: () => opts.onArchive && opts.onArchive(), late: () => openIt(lateList[0]?.job) };
  const spots = {};
  for (const key of HOT) {
    const li = document.createElement('li'), el = document.createElement('button'); el.type = 'button'; el.className = 'hall3d-tag'; el.dataset.key = key; el.innerHTML = '<b></b><span></span>';
    if (ACTION[key]) el.addEventListener('click', (ev) => { ev.stopPropagation(); ACTION[key](); }); else el.setAttribute('aria-disabled', 'true');
    el.addEventListener('focus', () => showHint(key, null, true)); el.addEventListener('blur', () => { if (hintKey === key) hideHint(); });
    li.appendChild(el); sr.appendChild(li);
    if (key === 'board') { el.setAttribute('aria-live', 'polite'); el.setAttribute('aria-atomic', 'true'); }
    if (key === 'late') li.hidden = true;
    spots[key] = { el, b: el.firstChild, s: el.lastChild, title: null, sub: null, desc: null };
  }
  const boardControls = document.createElement('div'); boardControls.className = 'hall3d-board-controls';
  boardControls.setAttribute('role', 'group'); boardControls.hidden = true; spots.board.el.parentNode.appendChild(boardControls);
  // 待读回信：读屏和键盘走这一组（"待读回信 N 封"，逐条一个按钮，点了和点信封一样打开那条记录）
  const mailList = document.createElement('li'); mailList.className = 'hall3d-mail'; mailList.setAttribute('role', 'group'); mailList.hidden = true; mailList.dataset.count = '0'; sr.appendChild(mailList);
  const padList = document.createElement('li'), whoList = document.createElement('li'); sr.append(padList, whoList);
  function setSpot(key, title, sub, desc = '') {
    const sp = spots[key];
    if (title !== sp.title) { sp.title = title; sp.b.textContent = title; }
    if (sub !== sp.sub) { sp.sub = sub; sp.s.textContent = sub; }
    if (desc !== sp.desc) { sp.desc = desc; if (desc) sp.el.setAttribute('aria-description', desc); else sp.el.removeAttribute('aria-description'); }
    if (hintKey === key) fillHint(key);
  }
  let hintKey = null, hintTimer = 0, hintTops = null, hintPad = null;
  const hintAnchor = new THREE.Vector3(), hintV = new THREE.Vector3();
  function fillHint(key) {
    const lines = key === 'board' ? boardHint(boardModel(), boardHover) : null;
    hint.classList.toggle('agenda', !!lines || key === 'shelf' && shelfRows.length > 0);
    const sp = spots[key];
    hintB.textContent = lines ? lines[0] : key === 'pads' ? padLabel(hintPad) : sp.title || '';
    hintS.textContent = lines ? lines[1] || '' : key === 'pads' ? '' : sp.sub || '';
  }
  // 标签水平对着锚点；底边放在"标签横向范围内物件投影的最高点"再往上 8px（斜着的议题板左上角也压不住它）
  function placeHint() {
    if (!hintKey) return;
    const w = wrap.clientWidth, h = wrap.clientHeight, hw = hint.offsetWidth / 2, hh = hint.offsetHeight;
    hintV.copy(hintAnchor).project(cam);
    const x = clamp((hintV.x + 1) / 2 * w, hw + 8, Math.max(hw + 8, w - hw - 8)); let y = (1 - hintV.y) / 2 * h;
    if (hintTops) for (const p of hintTops) { hintV.copy(p).project(cam); if (Math.abs((hintV.x + 1) / 2 * w - x) <= hw + 4) y = Math.min(y, (1 - hintV.y) / 2 * h); }
    hint.style.left = x + 'px';
    hint.style.top = clamp(y - 8, hh + 8, Math.max(hh + 8, h - 8)) + 'px';
  }
  function padLabel(id) {
    const n = quotaLeft(state?.engines?.[id]?.quota), name = Mem.name(id);
    return n == null ? name + ' · ' + tr('studio.tag.pads') : tr('studio.tag.quotaLeft', { name, n });
  }
  function showHint(key, anchor, kb, padId) {
    if (kb) pointerPoint = null;
    hintPad = padId || null; hintKey = key; fillHint(key);
    if (key === 'pads') { const p = layout.pad[padId]; hintAnchor.set(p.x, 0.36, p.z); }
    else hintAnchor.copy(anchor || room.hot[key].anchor);
    hintTops = key === 'pads' || key === 'mail' ? null : room.hot[key].tops;
    hint.classList.toggle('kb', !!kb); placeHint(); hint.classList.add('on');
  }
  function hideHint() { clearTimeout(hintTimer); if (!hintKey) return; hintKey = null; hint.classList.remove('on', 'kb'); }
  // 状态
  let cur = { plan: {}, board: { mode: 'idle' }, focus: null, tabs: {}, jobs: [] }, state = null, paused = false, demo = !!opts.demo, demoT0 = performance.now(), demoIdx = -1;
  let t0 = performance.now(), simT = 0, lastDirect = -1, stateSeq = 0, directSeq = -1;
  let stageKey = '', stageStart = 0, verifyStart = null, crewKey = '', sortIndex = -1;
  let verifyJobs = new Map(), settledVerification = [], shelfRows = [], binCounts = null;
  let verifyBook = null, bubbleFree = 0, directedBubble = null;
  let boardSig = '', boardSec = -1, boardHits = [], boardHover = null, boardAnim = BOARD_END, boardAnimKind = '', boardLit = 0, errFlash = 0, spotK = 0, spotAt = null, quotaBusy = false, shelfK = 0;
  let recentPurposes = [], fxUntil = -1, prevJobs = new Map(), celebrate = null, lastWanderStart = -1e9, hover = null, lastInput = -1e9, palVer = 0, langVer = 0;
  let pinned = null;
  // 和服务断开（NowState.Feed.stale）：屋里的时间停在那一刻，灯光降一档；连上以后从同一刻接着走。
  // heldFor 是一共停了多久：镜头走的是「场景时间 + 停住的时间」，所以断开时照样能切换视角。刚打开时先走两秒，让大家坐稳再停
  const FEED = globalThis.NowState?.Feed, HOLD_EV = .7;
  let holding = false, heldFor = 0, dimK = 0;
  const isHeld = () => !demo && simT > 2 && !!FEED?.stale;
  const clockNow = () => (demo || !FEED ? Date.now() : FEED.now() || Date.now());
  // 交出去的人按交接编号记着。名单里没了就去「带回」里找：收到了演带回，没收回演没收回，两处都没有（撤掉、删掉）安静地离场。
  // 走到门口才算离场，桌子等人走了再收；late 的不在屋里，只在门把手上挂一块牌子
  const VISIT = { returned: 7, failed: 6, wait: 12 }, VISIT_RANK = { returned: 5, failed: 4, writing: 3, out: 2, leaving: 1 }, visits = new Map();
  let inRoom = [], lateList = [], lag = 30;
  function watchGuests(s, t) {
    const crawl = lag > 110;   // 一帧超过 0.11 秒：走路会变成慢动作，那就不走路，演完直接收座位
    const here = new Set(), home = new Map((Array.isArray(s?.returns) ? s.returns : []).filter((x) => x?.id).map((x) => [String(x.id).replace(/^ret-/, ''), x]));
    for (const g of demo || !Array.isArray(s?.guests) ? [] : s.guests) {
      if (!g?.id) continue;
      const k = g.handoff || Mem.canon(g.id), old = visits.get(k); here.add(k);
      visits.set(k, { ...old, g, state: g.state, at: old?.state === g.state ? old.at : t });
    }
    for (const [k, v] of visits) {
      const id = Mem.canon(v.g.id), b = brains[id], back = home.get(k), ended = v.state === 'returned' || v.state === 'failed';
      const to = (state) => { v.state = state; v.at = t; };
      if (ended && !v.seated && (crawl || b?.goal?.key === 'seat' && !b.moving || t - v.at > VISIT.wait)) { v.seated = true; v.at = t; }   // 从门口走进来的，坐下才开始演
      if (here.has(k)) continue;
      if (!ended && v.state !== 'leaving') { if (back) to(back.fail ? 'failed' : 'returned'); else if (v.state === 'late') { visits.delete(k); continue; } else to('leaving'); }
      else if (ended && v.seated && t - v.at > VISIT[v.state]) to('leaving');
      if (v.state === 'leaving' && (crawl || !C[id] || !C[id].root.visible && b?.goal?.key === 'away' || t - v.at > VISIT.wait)) visits.delete(k);
    }
    const best = new Map(); lateList = [];
    for (const v of visits.values()) {
      const id = Mem.canon(v.g.id), old = best.get(id);
      let state = v.state;
      if (state === 'late') {   // 满一小时：先自己走出去，牌子同时挂上
        lateList.push(v.g); v.left ||= crawl || !C[id] || !C[id].root.visible || t - v.at > VISIT.wait;
        if (v.left) continue; state = 'leaving';
      }
      const rank = VISIT_RANK[state] ?? 3;
      if (!old || rank > old.rank || rank === old.rank && v.g.since > old.g.since) best.set(id, { rank, g: { ...v.g, state } });
    }
    inRoom = [...best.values()].map((x) => x.g);
  }
  const withGuests = (ids) => {
    if (demo || !visits.size) return ids;
    const come = inRoom.map((g) => Mem.canon(g.id)), away = lateList.map((g) => Mem.canon(g.id));
    const list = ids.filter((id) => !away.includes(Mem.canon(id)) || come.includes(Mem.canon(id)));
    for (const id of come) if (list.length < 8 && !list.some((x) => Mem.canon(x) === id)) list.push(id);
    return list;
  };
  const memberWanted = (si) => {
    if (demo) { const sc = DEMO[si != null ? si : Math.max(0, demoIdx)] || DEMO[0]; const all = forcedMembers && forcedMembers.length ? forcedMembers : opts.members && opts.members.length ? opts.members : Mem.ids(), base = all.slice(0, 3); return sc.extra ? base.concat(Mem.extra(sc.extra).filter((x) => !base.includes(x))) : all; }
    // 优先级：setMembers() 明确指定 > 面板每次给的 state.members > 挂载时的 opts.members > 成员表
    if (forcedMembers && forcedMembers.length) return forcedMembers;
    if (state && Array.isArray(state.members) && state.members.length) return withGuests(state.members);
    if (opts.members && opts.members.length) return opts.members;
    return Mem.ids();
  };
  let forcedMembers = null;
  function demoState(now) {
    const el = (now - demoT0) / 1000, total = DEMO.reduce((s, x) => s + x.s, 0), e2 = ((el % total) + total) % total;
    let acc = 0, i = 0; for (i = 0; i < DEMO.length; i++) { if (e2 < acc + DEMO[i].s) break; acc += DEMO[i].s; }
    const sc = DEMO[i] || DEMO[0], base = (getState && getState()) || { engines: {} }, engines = {};
    const ids = memberWanted(i), extra = ids.slice(3);
    const resolve = (e) => (/^\+\d$/.test(e) ? extra[+e.slice(1)] : e);
    const title = (s) => (String(s).startsWith('@') ? tr('studio.demo.' + s.slice(1)) : s);
    const wall0 = Date.now() - (now - demoT0);   // 演示开始时的墙钟时间（取整到秒，议题板不会因为毫秒抖动反复重画）
    const mk = (j) => Object.assign({ progress: 'demo' }, j, { engines: (j.engines || []).map(resolve).filter(Boolean), title: title(j.title), started: Math.round((j.started != null ? Date.now() + j.started * 1000 : wall0 + acc * 1000 - 95000) / 1000) * 1000 });
    const jobs = (sc.jobs || []).map(mk);
    if (sc.ensemble) { jobs[0].engines = ids.slice(); jobs[0].mod = ids[Math.min(2, ids.length - 1)]; }
    for (const e of ids) engines[e] = Object.assign({}, (base.engines || {})[e] || {}, { st: 'idle', say: tr('studio.act.idle') });
    let recent = sc.recent ? Object.assign({}, sc.recent, { title: title(sc.recent.title) }) : null;
    let live;
    if (sc.events) {
      const age = e2 - acc, start = Date.now() / 1000 - age, job = jobs[0], act = {};
      job.started = Math.round(start * 1000);
      if (sc.key === 'liveDebate' && age >= 29) { job.phase = age < 40 ? 'round' : 'summary'; job.round = 1; }
      const flow = sc.events.flatMap(([at, k, from, to], n) => age < at ? [] : [{ id: job.id + ':' + (n + 1), t: start + at, k, from, to, l: '' }]);
      if (age >= sc.end[0]) { recent = { ...jobs.pop(), state: sc.end[1] }; }
      else for (const [at, seat, k] of sc.activity) {
        if (at > age) break;
        if (k) act[seat] = { e: sc.seats[seat], k, since: start + at, t: Date.now() / 1000, l: '', n: 0 };
        else delete act[seat];
      }
      live = { [job.id]: { seats: sc.seats, act, flow } };
      // 实况幕也带一份 now，和真的会商走同一条路
      const [phase, from] = sc.key !== 'liveDebate' ? ['ask', 0] : age >= 40 ? ['summary', 40] : age >= 29 ? ['cross', 29] : ['open', 0];
      const seats = Object.entries(sc.seats).map(([seat, id]) => {
        const role = seat === 'ask' ? 'answer' : seat === 'mod' ? 'mod' : 'seat', on = (role === 'mod') === (phase === 'summary');
        const handed = sc.events.some(([at, k, e]) => k === 'statement' && e === id && at >= from && at <= age);
        return { seat: role === 'answer' ? role : seat, id, role, state: !on ? 'wait' : handed ? 'done' : 'write', since: start + from, seen: Date.now() / 1000, ...(on && !handed && act[seat] ? { doing: act[seat].k } : {}) };
      });
      if (phase === 'ask') seats.push({ seat: 'ask', id: job.sender, role: 'ask', state: 'wait' });
      if (jobs.length) job.now = { v: 1, state: 'running', phase, round: job.round || 0, rounds: 1, began: start, since: start + from, seen: Date.now() / 1000, seats };
    }
    for (const j of jobs) if (j.state === 'running') for (const e of j.engines) if (engines[e]) engines[e].st = 'run';
    const unread = Array.from({ length: sc.mail || 0 }, (_, k) => ({ id: 'u' + k, eng: ids[k % ids.length], title: title('@t' + (k % 6 + 1)), at: Math.round(wall0 / 1000) * 1000 - k * 60000 }));
    return { now: Date.now(), engines, job: jobs[0] || null, jobs, live, members: ids, recent, unread, unreadCount: unread.length, last: { id: 'demo', title: tr('studio.demo.t4'), state: 'done' }, today: 3,
      agOff: !!sc.agOff, weather: base.weather || null, hourOverride: base.hourOverride ?? (sc.night ? 2 : sc.hour), demoAwake: !sc.night, demoKey: sc.key, demoIndex: i };
  }
  const demoLabel = (i) => tr('studio.demo.' + (DEMO[i] || DEMO[0]).key);

  /* ── 待读回信：面板给 state.unread（[{id, eng, title, at}]，最新在前，最多 12 条），工作室在用户空位的桌沿摆信封 ──
     最多画 5 封（最新的 5 条，旧的在下、新的在上）；多出来的数量用一枚 2D 小标签「+N」。读了的从 state 里消失，信封上抬 5 厘米淡出；
     新来的从桌面上方 25 厘米落下（中等时长、decelerate），落地回弹一点点。减少动态：直接出现、直接消失。状态当帧写进 DOM 和 aria，动画只管画面。 */
  const MAIL_MAX = 5, MAIL_STEP = 0.004;
  const mail = { entries: new Map(), sig: '', list: [], fresh: true, busy: false, hoverId: null };
  const moreEl = document.createElement('div'); moreEl.className = 'hall3d-more'; moreEl.hidden = true; moreEl.setAttribute('role', 'img');
  const moreObj = new CSS2DObject(moreEl); moreObj.center.set(0, 0.5); moreObj.visible = false; scene.add(moreObj);
  const mailV = new THREE.Vector3();
  const mailYaw = (id) => ((hash(id) % 1000) / 999 * 2 - 1) * THREE.MathUtils.degToRad(8);
  const mailText = (u) => { const t = String(u.title || '').replace(/\s+/g, ' ').trim(), n = Mem.name(u.eng); return t ? tr('studio.mail.tip', { name: n, title: t.length > 42 ? t.slice(0, 41) + '…' : t }) : tr('studio.mail.tipBare', { name: n }); };
  function syncMail(t) {
    if (!desks || !desks.mailSlots) return;
    const raw = state && Array.isArray(state.unread) ? state.unread : [];
    const list = raw.filter((u) => u && u.id != null && u.id !== '').slice(0, 12).map((u) => ({ id: String(u.id), eng: Mem.canon(u.eng) || members[0], title: String(u.title ?? ''), at: u.at }));
    const total = state && Number.isInteger(state.unreadCount) && state.unreadCount >= 0 ? state.unreadCount : list.length;   // 真实总未读数；明细最多 12 条
    const sig = list.map((u) => u.id + '\u0001' + u.eng + '\u0001' + u.title).join('\u0002') + '|' + total + '|' + palVer + '|' + langVer;
    if (sig === mail.sig) return;
    mail.sig = sig; mail.list = list;
    const reduced = Motion.reduced, show = list.slice(0, MAIL_MAX).reverse();   // 从下往上叠：最旧的在最底下
    // 读屏列表和机器可读的计数：当帧写进 DOM
    wrap.dataset.mail = String(total);
    mailList.dataset.count = String(total); mailList.hidden = !total;
    mailList.setAttribute('aria-label', total === 1 ? tr('studio.mail.groupOne') : tr('studio.mail.group', { n: total }));
    mailList.replaceChildren();
    if (total) {
      const ul = document.createElement('ul');
      for (const u of list) {
        const li = document.createElement('li'), b = document.createElement('button'); b.type = 'button'; b.className = 'hall3d-tag'; b.dataset.mail = u.id; b.dataset.member = u.eng; b.textContent = mailText(u);
        b.addEventListener('click', (ev) => { ev.stopPropagation(); if (opts.onOpen) opts.onOpen(u.id); });
        b.addEventListener('focus', () => { const e = mail.entries.get(u.id); if (e && !e.leaving) showMailHint(e, true); });
        b.addEventListener('blur', () => { if (hintKey === 'mail') hideHint(); });
        li.appendChild(b); ul.appendChild(li);
      }
      mailList.appendChild(ul);
    }
    // 信封：不在最新 5 条里的收走，新进来的落下，原来的补位
    const want = new Set(show.map((u) => u.id));
    for (const [id, e] of mail.entries) if (!want.has(id) && !e.leaving) {
      if (reduced) { desks.mailSlots[e.slot].g.visible = false; mail.entries.delete(id); } else e.leaving = t;
    }
    const used = new Set([...mail.entries.values()].map((e) => e.slot));
    show.forEach((u, i) => {
      let e = mail.entries.get(u.id);
      if (!e) {
        let slot = [...Array(MAIL_MAX).keys()].find((k) => !used.has(k));
        if (slot == null) { const old = [...mail.entries.values()].filter((x) => x.leaving).sort((a, b) => a.leaving - b.leaving)[0]; if (!old) return; slot = old.slot; mail.entries.delete(old.id); }
        used.add(slot);
        e = { id: u.id, slot, born: mail.fresh || reduced ? -1e9 : t, leaving: null, k: i, idx: i };
        mail.entries.set(u.id, e);
        const sl = desks.mailSlots[slot]; sl.g.visible = true; sl.g.rotation.y = mailYaw(u.id);
      }
      e.idx = i; e.eng = u.eng; e.title = u.title;
      desks.mailSlots[e.slot].seal.color.set(Pal.agent(u.eng));
    });
    mail.fresh = false; mail.busy = true;
    if (mail.hoverId && !mail.entries.has(mail.hoverId)) { mail.hoverId = null; if (hintKey === 'mail') hideHint(); }
    const extra = Math.max(0, total - MAIL_MAX);
    moreEl.textContent = '+' + extra; moreEl.setAttribute('aria-label', tr('studio.mail.overflow', { n: extra })); moreEl.hidden = !extra; moreObj.visible = !!extra; labelsDirty = true;
    if (extra) moreObj.position.copy(desks.mailGroup.getWorldPosition(mailV)).addScaledVector(desks.mailTangent, 0.31).setY(DESK.h + 0.03);
  }
  function tickMail(t, dt) {
    if (!desks || !desks.mailSlots) { mail.busy = false; return; }
    if (!mail.entries.size) { desks.mailShadowMat.opacity = 0; mail.busy = false; return; }
    const reduced = Motion.reduced, base = Motion.dur.base / 1000, fast = Motion.dur.fast / 1000;
    let busy = false, shadow = 0;
    for (const [id, e] of mail.entries) {
      const sl = desks.mailSlots[e.slot];
      e.k = reduced ? e.idx : damp(e.k, e.idx, 14, dt);
      if (Math.abs(e.k - e.idx) > 0.02) busy = true; else e.k = e.idx;
      const cy = e.k * MAIL_STEP + 0.0015, stair = e.k * 0.017;   // 每层高 4 毫米，再向侧前方错开 24 毫米（x、z 各 17）露出封蜡
      let lift = 0, op = 1;
      if (e.leaving != null) {
        const u = reduced ? 1 : clamp((t - e.leaving) / fast, 0, 1);
        lift = 0.05 * Motion.ease.accelerate(u); op = 1 - u; busy = true;
        if (u >= 1) { sl.g.visible = false; mail.entries.delete(id); if (mail.hoverId === id && hintKey === 'mail') hideHint(); continue; }
      } else if (!reduced) {
        const age = t - e.born;
        if (age < base) { lift = 0.25 * (1 - Motion.ease.decelerate(age / base)); op = clamp(age / (fast * 0.6), 0, 1); busy = true; }
        else if (age < base + fast) { const v = (age - base) / fast; lift = 0.01 * Math.sin(Math.PI * v) * (1 - v); busy = true; }
      }
      sl.g.position.set(stair, cy + lift, stair);
      for (const m of sl.mats) m.opacity = op; sl.seal.opacity = op;
      shadow = Math.max(shadow, op);
    }
    desks.mailShadowMat.opacity = 0.22 * shadow;
    mail.busy = busy;
  }
  const mailBox = new THREE.Box3(new THREE.Vector3(-0.055, -0.006, -0.0375), new THREE.Vector3(0.055, 0.006, 0.0375)), mailInv = new THREE.Matrix4(), mailRay = new THREE.Ray();
  const mailAt = () => {   // 射线（pick 刚设好）命中哪一封：每封的拾取盒厚 1.2 厘米，取离镜头最近的；没命中盒子时退到离射线最近、不超过 3 厘米的
    let best = null, bd = 1e9, near = null, nd = 0.03;
    if (desks && desks.mailSlots) for (const e of mail.entries.values()) if (!e.leaving) {
      const g = desks.mailSlots[e.slot].g; g.updateWorldMatrix(true, false);
      mailRay.copy(ray.ray).applyMatrix4(mailInv.copy(g.matrixWorld).invert());
      if (mailRay.intersectBox(mailBox, mailV)) { const d = mailV.applyMatrix4(g.matrixWorld).distanceTo(ray.ray.origin); if (d < bd) { bd = d; best = e; } }
      const dd = ray.ray.distanceToPoint(g.getWorldPosition(mailV)) - e.idx * 0.002; if (dd <= nd) { nd = dd; near = e; }
    }
    return best || near;
  };
  function showMailHint(e, kb) {
    const u = mail.list.find((x) => x.id === e.id); if (!u) return;
    const sp = spots.mail || (spots.mail = { title: null, sub: '' }), text = mailText(u);
    if (sp.title !== text) { sp.title = text; if (hintKey === 'mail') fillHint('mail'); }
    mail.hoverId = e.id;
    showHint('mail', desks.mailSlots[e.slot].g.getWorldPosition(new THREE.Vector3()).add(new THREE.Vector3(0, 0.02, 0)), kb);
  }

  /* ── 成员变化：重排桌子、增减小家伙 ── */
  function normalizeCritter(c) {
    if (typeof c.radius !== 'number') { const s = 0.72; c.root.scale.setScalar(s); c.radius = 0.36; c.height = (c.topY || 1) * s; c._legacy = true; }
    if (typeof c.height !== 'number') c.height = c.topY || 1;
  }
  // 访客（Muse）用羊驼；Llama 也在场时，访客换成现有备用物种里没人用的第一只（顺序同 成员.js 的 ALL_SPECIES），不出现两只一样的
  const SPARE = ['whale', 'bear', 'owl', 'fox', 'penguin', 'cat'];
  function speciesFor(id) {
    const sp = Mem.species(id), m = Mem.get(id);
    if (!m || !m.guest) return sp;
    const used = new Set(Object.keys(C).filter((o) => o !== id).map((o) => Mem.species(o)));
    return used.has(sp) ? SPARE.find((s) => !used.has(s)) || sp : sp;
  }
  function addCritter(id) {
    let c;
    try { c = createCritter(id, { color: Pal.agent(id), species: speciesFor(id) }); } catch (e) { c = createCritter('claude'); }
    normalizeCritter(c);
    c.root.traverse((o) => { if (o.isMesh) o.castShadow = false; });
    scene.add(c.root);
    const ring = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: ringTex, color: Pal.agent(id), transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false }));
    ring.rotation.x = -Math.PI / 2; ring.userData.fx = true; scene.add(ring); c.hoverRing = ring;
    const ask = document.createElement('div'); ask.className = 'hall3d-ask'; ask.hidden = true;
    ask.innerHTML = '<i></i><b></b><button type="button"></button>';
    const resultButton = ask.querySelector('button');
    let pressedJob = null;
    resultButton.addEventListener('pointerdown', () => { pressedJob = ask.dataset.job; });
    resultButton.addEventListener('keydown', ev => { if (!ev.repeat && ['Enter',' '].includes(ev.key)) pressedJob = ask.dataset.job; });
    resultButton.addEventListener('blur', () => { pressedJob = null; });
    resultButton.addEventListener('click', ev => {
      ev.stopPropagation();
      const job = ask.dataset.job;
      if (job && (pressedJob == null || pressedJob === job)) opts.onOpen?.(job);
      pressedJob = null;
    });
    const holder = document.createElement('div'); holder.className = 'hall3d-pin'; holder.appendChild(ask);
    const mark = document.createElement('span'); mark.hidden = true; mark.setAttribute('aria-hidden', 'true');
    mark.style.cssText = 'background:var(--s1,#fff);color:var(--ink,#282828);padding:2px 6px;border-radius:50%;font:bold 13px system-ui;pointer-events:none';
    holder.appendChild(mark); c.stillMark = mark;
    const ao = new CSS2DObject(holder); ao.center.set(0.5, 1); scene.add(ao); c.askObj = ao; c.askEl = ask;
    c.nav = null; c.id = id;
    const padButton = document.createElement('button'); padButton.type = 'button'; padButton.className = 'hall3d-tag'; padButton.dataset.pad = id;
    padButton.addEventListener('focus', () => showHint('pads', null, true, id));
    padButton.addEventListener('click', () => showHint('pads', null, true, id));
    padButton.addEventListener('blur', () => { if (hintKey === 'pads' && hintPad === id) hideHint(); });
    padList.appendChild(padButton); c.padButton = padButton;
    const actorButton = document.createElement('button'); actorButton.type = 'button'; actorButton.dataset.member = id;
    actorButton.setAttribute('aria-pressed', 'false');
    actorButton.addEventListener('focus', () => { hover = id; refreshTip(); kick(); });
    actorButton.addEventListener('blur', () => { if (hover === id) hover = null; refreshTip(); kick(); });
    actorButton.addEventListener('click', () => pinActor(id));
    whoList.appendChild(actorButton); c.actorButton = actorButton;
    C[id] = c;
    brains[id] = { id, goal: null, goalWant: null, pendKey: null, pendT: 0, arrT: -1e9, moving: false, wander: null, nextWander: null, r: rng(hash(id) + 17), idx: 0 };
    return c;
  }
  function removeCritter(id) {
    const c = C[id]; if (!c) return;
    if (id === pinned || id === hover) { if (id === pinned) pinned = null; if (id === hover) hover = null; refreshTip(); }
    if (hintKey === 'pads' && hintPad === id) hideHint();
    c.actorButton.remove(); c.padButton.remove();
    scene.remove(c.root); scene.remove(c.hoverRing); scene.remove(c.askObj); c.askObj.element.remove();
    c.hoverRing.geometry.dispose(); c.hoverRing.material.dispose();
    if (c.dispose) { try { c.dispose(); } catch (e) {} } else c.root.traverse((o) => { if (o.geometry) o.geometry.dispose(); });
    if (c.prop) disposeProp(c.prop);
    delete C[id]; delete brains[id];
  }
  function setMembers(ids, how = {}) {
    ids = [...new Set((ids || []).map(Mem.canon).filter(Boolean))].slice(0, 8);
    if (!ids.length) ids = ['claude'];
    if (layout && ids.join() === members.join()) return false;
    const initial = !layout; aoDirty = true;
    for (const id of Object.keys(C)) if (!ids.includes(id)) removeCritter(id);
    const fresh = []; for (const id of ids) if (!C[id]) { addCritter(id); fresh.push(id); }
    members = ids; setDetail();
    rMax = Math.max(0.3, ...ids.map((id) => C[id].radius || 0.36));
    layout = computeLayout(ids, rMax);
    freshSets(); if (desks) desks.dispose();
    desks = new Desks(bank, room, layout); scene.add(desks.group);
    mail.entries.clear(); mail.sig = ''; mail.fresh = true; mail.hoverId = null; if (hintKey === 'mail') hideHint();
    nav.build(room.obstacles.concat(desks.obstacles), rMax, layout.seat);
    frameCams();
    members.forEach((id, i) => { brains[id].idx = i; });
    // 桌子挪了：原来坐着的直接换到新座位；新来的从门口走进来
    for (const id of ids) {
      const b = brains[id], c = C[id];
      if (initial || how.teleport || !fresh.includes(id)) { if (!b.goal || b.goal.key === 'seat' || how.teleport || initial) { b.goal = null; b.moving = false; c.nav = null; } else { b.goal.stale = true; b.goal.key += '~'; } }   // 桌子 / 垫子重排后，站位（同名也要）按新位置重新算：改个名，think 会让它走过去（减少动态时直接就位）
      else { const d = spotPos(id, { spot: 'door' }); c.root.position.set(d.x, 0, d.z); c.facing = c.faceTo = Math.PI; b.goal = { key: 'door', x: d.x, z: d.z, face: Math.PI, stale: true }; b.arrT = -1e9; b.joinWave = true; }
    }
    redrawDesks();
    buildQuota();
    collectFx();
    renderer.shadowMap.needsUpdate = true; labelsDirty = true; boardSig = '';
    if (opts.onMembers) opts.onMembers(members.slice());
    return true;
  }
  function setDetail() {
    const detail = members.length >= 6 && camKey === 'full' ? 'low' : 'high';
    for (const id of members) C[id].setDetail?.(detail);
  }
  function redrawDesks() {
    if (!desks) return;
    lidVer++;
    for (const id of members) {
      const it = desks.items[id], color = Pal.agent(id); it.color = color; drawPlate(it.plateTex, Mem.name(id), color, T); drawAway(it.awayTex, T);
      it.screen.material.color.set(color); it.litKey.color.set(Pal.mix(color, '#FFF5DF', 0.35)); it.ripple.material.color.copy(it.litKey.color);
    }
    for (const id of members) { const c = C[id]; if (c.hoverRing) c.hoverRing.material.color.set(Pal.agent(id)); }
  }
  /* ── 垫子上的额度数字：小家伙离开充电垫时，垫子正上方浮出它剩余的额度 ──
     用 Sprite：永远正对镜头、竖直不歪、不会镜像（正交镜头下也一样）；参与深度测试，小家伙从前面走过会挡住它。
     离开时淡入（略带放大）、回到垫子上时淡出，时长取 Motion；减少动态时直接出现 / 消失。低于 15% 用 warning 色；旧读数、没有数据、没上线：不显示。 */
  const QUOTA = { w: 0.62, y: 0.46, away: 0.9 }, quotaTags = {};
  let quotaGroup = null;
  function disposeQuota() { if (quotaGroup) scene.remove(quotaGroup); quotaGroup = null; for (const id in quotaTags) { quotaTags[id].tex.dispose(); quotaTags[id].mat.dispose(); delete quotaTags[id]; } }
  function buildQuota() {
    disposeQuota();
    quotaGroup = new THREE.Group(); scene.add(quotaGroup);
    for (const id of members) {
      const tex = canvasTex(256, 112), mat = new THREE.SpriteMaterial({ map: tex, transparent: true, opacity: 0, depthWrite: false, toneMapped: false });
      const sp = new THREE.Sprite(mat); sp.scale.set(QUOTA.w, QUOTA.w * 112 / 256, 1); sp.visible = false; sp.userData.fx = true; sp.renderOrder = 3; quotaGroup.add(sp);
      quotaTags[id] = { sp, mat, tex, key: '', k: 0 };
    }
  }
  function drawQuota(tg, left, warn) {
    const g = tg.tex.userData.ctx, W = 256, H = 112, num = String(Math.round(left));
    g.clearRect(0, 0, W, H);
    g.font = F(750, 66); const nw = g.measureText(num).width; g.font = F(700, 40); const pw = g.measureText('%').width + 3;
    const bw = nw + pw + 48, bx = (W - bw) / 2;
    g.globalAlpha = 0.62; g.fillStyle = T.plateBg; roundRect(g, bx, 12, bw, 88, 44); g.fill(); g.globalAlpha = 1;
    g.fillStyle = warn ? Pal.status('warning') : T.plateInk; g.textBaseline = 'middle'; g.textAlign = 'left';
    g.font = F(750, 66); g.fillText(num, bx + 24, 58); g.font = F(700, 40); g.fillText('%', bx + 24 + nw + 3, 62);
    g.textBaseline = 'alphabetic'; tg.tex.needsUpdate = true;
  }
  function quotaLeft(q) {
    if (q?.off || q?.old || q?.left == null || !Number.isFinite(Number(q.left))) return null;
    return Number(q.left);
  }
  function tickQuota(t, dt) {
    let busy = false; const reduced = Motion.reduced, dur = Motion.dur.base / 1000, eng = (state && state.engines) || {};
    for (const id of members) {
      const tg = quotaTags[id], pd = layout.pad[id], c = C[id]; if (!tg || !pd || !c) continue;
      const left = quotaLeft(eng[id]?.quota), has = left != null;
      const away = c.root.visible && Math.hypot(c.root.position.x - pd.x, c.root.position.z - pd.z) > pd.r * QUOTA.away;
      const want = camKey === 'full' && has && away ? 1 : 0;
      tg.k = reduced || !has || camKey === 'seats' ? want : tg.k < want ? Math.min(want, tg.k + dt / dur) : Math.max(want, tg.k - dt / dur);
      if (tg.k !== want) busy = true;
      tg.sp.visible = tg.k > 0.003;
      if (!tg.sp.visible) continue;
      if (has) { const warn = left < 15, key = Math.round(left) + '|' + warn + '|' + themeName + palVer; if (key !== tg.key) { tg.key = key; drawQuota(tg, left, warn); } }
      const e = reduced ? 1 : Motion.ease.decelerate(tg.k), s = reduced ? 1 : 0.84 + 0.16 * e;
      tg.mat.opacity = e; tg.sp.scale.set(QUOTA.w * s, QUOTA.w * 112 / 256 * s, 1); tg.sp.position.set(pd.x, QUOTA.y + (reduced ? 0 : (1 - e) * 0.05), pd.z);
    }
    return busy;
  }
  /* ── 站位 ── */
  function spotPos(id, w) {
    switch (w.spot) {
      case 'shelf': return shelfSpots[w.slot || 0];
      case 'queue': return { x: QUEUE.x, z: QUEUE.z0 + (w.slot || 0) * Math.max(.94, rMax * 2 + .07), face: w.slot ? -.65 : 2.85 };
      case 'archive': return { x: ARCH.x - .88, z: ARCH.z - .84, face: .85 };
      case 'pad': return layout.pad[id] || layout.pad[members[0]];
      case 'window': return { x: ROOM.x0 + 0.9, z: (WIN.z0 + WIN.z1) / 2 - 0.05, face: -Math.PI / 2 };
      case 'plant': return w.slot ? { x: PLANT_S.x - 0.57, z: PLANT_S.z + 0.34, face: Math.atan2(0.57, -0.34) } : { x: PLANT_B.x + 0.07, z: PLANT_B.z + 0.8, face: Math.atan2(-0.07, -0.8) };
      case 'door': case 'away': return { x: DOOR.x, z: ROOM.z0 + 0.62, face: Math.PI };
      default: return layout.seat[id] || { x: 0, z: 0, face: 0 };
    }
  }
  // 梯脚北侧进出；两位共读者隔着一本摊开的书，给最大物种也留足净距。
  const shelfSpots = [{ x: -4.98, z: .33, face: -.32 }, { x: -5.01, z: 2.15, face: .95 }, { x: -4.22, z: 2.72, face: -2.20 }];
  const shelfBook = { x: -4.615, y: .49, z: 2.435 };
  const spotKey = (w) => w.spot + (w.slot != null && (w.spot === 'shelf' || w.spot === 'queue' || w.spot === 'plant') ? ':' + w.slot : '');
  function allSpots() {
    const S = [];
    for (const id of members) { S.push({ key: 'seat:' + id, owner: id, ...layout.seat[id] }); S.push({ key: 'pad:' + id, ...layout.pad[id] }); }
    for (let i = 0; i < shelfSpots.length; i++) S.push({ key: 'shelf:' + i, ...shelfSpots[i] });
    S.push({ key: 'archive', ...spotPos(null, { spot: 'archive' }) });
    for (let i = 0; i < QUEUE.n; i++) S.push({ key: 'queue:' + i, ...spotPos(null, { spot: 'queue', slot: i }) });
    S.push({ key: 'window', ...spotPos(null, { spot: 'window' }) }, { key: 'plant:0', ...spotPos(null, { spot: 'plant', slot: 0 }) }, { key: 'plant:1', ...spotPos(null, { spot: 'plant', slot: 1 }) }, { key: 'door', ...spotPos(null, { spot: 'door' }) });
    return S;
  }
  /* ── 走路 ── */
  // 规划时要绕开的：站着不动的其他小家伙（多留 5 厘米，比"会不会撞上"的判断更宽，绕开后就不会再被判成挡路）
  function blockersFor(id, withStopped) { const out = []; for (const o of members) { if (o === id) continue; const c = C[o], b = brains[o]; if (!c.root.visible) continue; if (b.moving && !(withStopped && c.nav && c.nav.v < 0.05)) continue; out.push({ x: c.root.position.x, z: c.root.position.z, r: c.radius + 0.05 }); } return out; }
  function go(id, w, key, t) {
    const c = C[id], b = brains[id], sp = spotPos(id, w);
    if (!c.root.visible) { const d = spotPos(id, { spot: 'door' }); c.root.position.set(d.x, 0, d.z); c.root.visible = true; }
    if (b.retryKey === key && t < b.retryAt) return;
    const P = nav.plan(c.root.position.x, c.root.position.z, sp.x, sp.z, c.radius, blockersFor(id), id);
    if (!P) { b.retryKey = key; b.retryAt = t + .6; return; }
    b.retryKey = null;
    b.goal = { key, x: P.xs[P.n - 1], z: P.zs[P.n - 1], face: sp.face }; b.goalWant = w; b.pendKey = null;
    if (P.len < 0.03) { arrive(id, t); return; }
    c.nav = { path: P, s: 0, v: c.nav && b.moving ? c.nav.v : 0, start: t, face: c.facing, blockT: 0, replanAt: 0, x: c.root.position.x, z: c.root.position.z };
    b.moving = true;
  }
  function place(id, w, key, t) {
    const c = C[id], b = brains[id], sp = spotPos(id, w);
    c.root.position.set(sp.x, heightAt(sp.x, sp.z, layout, id), sp.z); c.facing = c.faceTo = sp.face; c.root.rotation.y = sp.face;
    b.hopY = b.slide = b.standK = 0; b.seatedInset = b.ladderPose = b.climbStart = null; c.target = null;
    c.root.visible = w.spot !== 'away'; c.nav = null;
    b.goal = { key, x: sp.x, z: sp.z, face: sp.face }; b.goalWant = w; b.moving = false; b.arrT = t - DWELL; b.pendKey = null;
  }
  function arrive(id, t) {
    const c = C[id], b = brains[id];
    b.moving = false; b.arrT = t; c.nav = null; c.target = null;
    c.root.position.x = b.goal.x; c.root.position.z = b.goal.z; c.faceAngle(b.goal.face);
    if (b.goalWant && b.goalWant.spot === 'away') c.root.visible = false;
    if (!Motion.reduced && b.goalWant?.spot === 'queue' && !b.goalWant.slot) c.emote?.('dots');
    if (!Motion.reduced && b.wander?.p.key === 'window' && ['rain', 'snow'].includes(readWeather(state))) c.emote?.('music');
    if (b.joinWave && b.goal.key === 'seat') { b.joinWave = false; if (c.wave) try { c.wave(); } catch (e) {} }
    if (!Motion.reduced && b.goal.key === 'seat' && desks?.items?.[id]) desks.bounce?.('chair', desks.items[id].chair.userData.slot);   // 坐进椅子的那一刻：坐垫压扁再弹回
    else if (!Motion.reduced && b.goal.key === 'pad') desks?.bounce?.('pad', id);   // 踩上充电垫的那一刻：垫子轻轻下沉
  }
  // 大脑：数据要它去别处 → 等 1.5 秒确认不是抖动 → 到了的话至少停 6 秒 → 再出发
  function think(t) {
    let wandering = members.filter((id) => brains[id].wander).length, relocated = false;
    for (const id of members) {
      const c = C[id], b = brains[id];
      let want = cur.plan[id] || { spot: 'seat', act: 'idle', look: 'board' };
      if (want.activity !== 'search') { b.lastClimb = null; b.climbStart = null; }
      if (want.hold && b.goal) {
        if (b.moving) { c.nav = null; c.target = null; b.moving = false; b.goal = { key: 'here', x: c.root.position.x, z: c.root.position.z, face: c.facing }; }
        b.goalWant = want; b.pendKey = null; b.wander = null; b.carry = null; continue;
      }
      const interruptWander = !!b.wander;
      const idleSeat = !Motion.reduced && want.spot === 'seat' && want.act === 'idle' && !(cur.jobs && cur.jobs.length) && cur.board.mode === 'idle';
      if (!idleSeat) { if (b.wander) wandering--; b.wander = null; b.nextWander = null; b.carry = null; }
      else {
        if (b.nextWander == null) b.nextWander = t + 60 + b.r() * 30;
        if (!b.wander && document.hasFocus() && t >= b.nextWander && !b.moving && b.goal && b.goal.key === 'seat' && t - b.arrT >= DWELL && wandering === 0 && t - lastWanderStart >= 60) {
          const pick = startWander(id, t); if (pick) { wandering++; lastWanderStart = t; }
        }
        if (b.wander) want = wanderWant(id, t, want);
      }
      const key = spotKey(want);
      if (!b.goal) { place(id, want, key, t); continue; }
      if (Motion.reduced && (!b.reduced || b.moving || key !== b.goal.key)) { place(id, want, key, t); relocated = true; continue; }
      if (key !== b.goal.key) {
        if (b.pendKey !== key) { b.pendKey = key; b.pendT = t; }
        const advancing = b.goal.key.startsWith('queue:');
        const released = b.goalWant?.jobId && (b.goalWant.jobId !== want.jobId || (b.goalWant.activity && !want.activity));
        const urgent = !!want._self || b.goal.stale || want.urgent || released || advancing || (!idleSeat && interruptWander) || (cur.jobs.length && b.goal.key === 'pad');
        const delay = advancing && want.spot === 'queue' ? Motion.staggerDelay(want.slot, Motion.dur.fast, Motion.stagger.cap) / 1000 : 0;
        const settled = t - b.pendT >= (urgent ? delay : DEBOUNCE);
        const dwelled = urgent || b.moving || t - b.arrT >= DWELL;
        if (settled && dwelled && !b.ladderPose) go(id, want, key, t);
      } else { b.pendKey = null; b.goalWant = want; }
    }
    if (relocated) canvas.animate([{ opacity: .84 }, { opacity: 1 }], { duration: Motion.dur.fast });
  }
  function startWander(id, t) {
    const b = brains[id], used = new Set(members.filter((o) => o !== id && brains[o].goal).map((o) => brains[o].goal.key));
    // 目的轮流来：先挑最近谁都没做过的，自己上一次做过的排最后
    const order = PURPOSES.slice().sort((a, c) => (a.key === b.lastPurpose) - (c.key === b.lastPurpose) || recentPurposes.indexOf(a.key) - recentPurposes.indexOf(c.key) || b.r() - 0.5);
    for (const p of order) {
      let slot = null;
      if (p.spot === 'shelf') { slot = 0; if (used.has('shelf:0')) continue; }
      if (p.spot === 'plant') { slot = Math.abs(spotPos(id, { spot: 'plant', slot: 0 }).x - C[id].root.position.x) < Math.abs(spotPos(id, { spot: 'plant', slot: 1 }).x - C[id].root.position.x) ? 0 : 1; if (used.has('plant:' + slot)) slot = 1 - slot; if (used.has('plant:' + slot)) continue; }
      if (p.spot === 'window' && used.has('window')) continue;
      b.wander = { p, slot, phase: 'go', t0: t }; b.lastPurpose = p.key;
      recentPurposes = recentPurposes.filter((k) => k !== p.key).concat(p.key);
      return true;
    }
    return false;
  }
  function wanderWant(id, t, base) {
    const b = brains[id], W = b.wander, p = W.p, there = { spot: p.spot, slot: W.slot, act: p.act, look: p.look, tag: tr(p.tag), _self: true };
    const at = (k) => b.goal && b.goal.key === k && !b.moving;
    if (W.phase === 'go') { if (at(spotKey(there))) { W.phase = 'stay'; W.t1 = t; } return there; }
    if (W.phase === 'stay') { if (t - W.t1 >= p.stay) { W.phase = 'back'; if (p.key === 'book') b.carry = 'book'; } else return there; }
    const back = { spot: 'seat', act: p.back || 'idle', look: p.back ? 'desk' : 'board', tag: p.backTag ? tr(p.backTag) : base.tag, _self: true };
    if (W.phase === 'back') { if (at('seat')) { W.phase = 'after'; W.t2 = t; } return back; }
    if (W.phase === 'after') { if (t - W.t2 >= (p.backFor || 0)) { b.wander = null; b.carry = null; b.nextWander = t + 60 + b.r() * 30; return base; } return back; }
    return base;
  }
  function moveAll(t, dt) {
    const movers = members.filter((id) => brains[id].moving && C[id].nav).sort((a, b) => C[a].nav.start - C[b].nav.start || brains[a].idx - brains[b].idx);
    const rank = new Map(movers.map((id, i) => [id, i]));
    for (const id of movers) {
      const c = C[id], n = c.nav, P = n.path, b = brains[id];
      // 看前方 0.9 秒：会不会撞上别人。前面有人站着 → 停下、0.6 秒后绕开它；两个都在走 → 后出发的让先出发的
      let block = null, still = false;
      const vc = Math.max(n.v, 0.55);
      for (const oid of members) {
        if (oid === id) continue; const o = C[oid], ob = brains[oid]; if (!o.root.visible) continue;
        const oMov = ob.moving && o.nav && o.nav.v > 0.04, rr = c.radius + o.radius + 0.01;
        const ox0 = ob.moving && o.nav ? o.nav.x : o.root.position.x, oz0 = ob.moving && o.nav ? o.nav.z : o.root.position.z;
        const dNow = Math.hypot(n.x - ox0, n.z - oz0);
        for (let k = 1; k <= 6; k++) {
          const tau = k * 0.15, p = P.at(n.s + vc * tau);
          let ox = ox0, oz = oz0;
          if (oMov) { const q = o.nav.path.at(o.nav.s + o.nav.v * tau); ox = q.x; oz = q.z; }
          const d = Math.hypot(p.x - ox, p.z - oz);
          if (d < rr && d < dNow - 0.003) { if (!oMov) { block = oid; still = true; } else if (rank.get(oid) < rank.get(id)) block = oid; break; }
        }
        if (block) break;
      }
      b.yieldTo = block;
      if (block) n.blockT += dt; else n.blockT = Math.max(0, n.blockT - dt * 2);
      if (block && still && n.blockT > 0.6 && t >= n.replanAt) {
        n.replanAt = t + 1.2;
        const P2 = nav.plan(n.x, n.z, b.goal.x, b.goal.z, c.radius, blockersFor(id, true), id);
        if (P2 && P2.len > 0.03) { n.path = P2; n.s = 0; n.blockT = 0; b.goal.x = P2.xs[P2.n - 1]; b.goal.z = P2.zs[P2.n - 1]; continue; }
      }
      const vT = b.yieldTo ? 0 : Math.max(0.1, n.path.vmax(n.s + 0.05));
      n.v = n.v < vT ? Math.min(vT, n.v + WALK.acc * dt) : Math.max(vT, n.v - (b.yieldTo ? 3.5 : WALK.dec) * dt);
      n.s = Math.min(n.path.len, n.s + n.v * dt);
      const p = n.path.at(n.s);
      n.x = p.x; n.z = p.z;
      n.face = n.face + angDiff(n.face, n.path.heading(n.s)) * (1 - Math.exp(-11 * dt));
      if (n.path.len - n.s < 0.012) arrive(id, t);
    }
  }
  function walkInput(c, dt) {
    // 让小家伙自己播放走路动画：给它一个远处的目标，速度设成这一帧真正要走的距离
    const n = c.nav;
    if (!n || n.v < 0.04) { c.target = null; return; }
    if (!c.target || !c.target.isVector3) c.target = new THREE.Vector3();
    c.target.set(n.x + Math.sin(n.face) * 3, 0, n.z + Math.cos(n.face) * 3); c.path = null; c.speed = n.v;
  }
  /* ── 庆祝 / 出错 ── */
  // finished 里的每一场只放一次反馈；参与者从最近见过的 jobs 里找（finished 本身只有编号、结果和标题）
  const jobMemo = new Map(), seenFin = new Set(), demoFinishQueue = new Map();
  let feedbackJob = null, feedbackInFrame = null, feedbackPresented = false;
  function rememberJob(j, live) {
    const memo = demo ? jobMemo : LIVE_JOB_MEMO, old = memo.get(j.id);
    const kind = j.kind || old?.job.kind, flow = live?.flow || [];
    const ask = kind === 'ask' && flow.find(e => e.k === 'ask');
    const delivery = kind === 'ask' && flow.findLast(e => ['answer','fetched','error'].includes(e.k));
    const seats = { ...old?.seats, ...live?.seats };
    const answerer = live?.seats?.ask || ask?.to || delivery?.from;
    if (answerer) seats.ask = answerer;
    const asker = ask?.from || delivery?.to || old?.asker;
    const returnedBy = flow.findLast(e => e.k === 'error')?.from || old?.job.returnedBy;
    const job = { ...old?.job, ...j, kind, engines: j.engines?.length ? j.engines : old?.job.engines || [],
      mod: j.mod || old?.job.mod, sender: asker || j.sender || old?.job.sender, returnedBy };
    Object.assign(job, jobCast(job, { seats }));
    memo.delete(j.id); memo.set(j.id, { job, seats, asker });
    if (memo.size > 40) memo.delete(memo.keys().next().value);
    return job;
  }
  function resetFinishedFx() {
    demoFinishQueue.clear(); feedbackJob = feedbackInFrame = celebrate = null; feedbackPresented = false; cheerNow.clear(); fxUntil = -1; errFlash = 0;
  }
  function playFinished(t) {
    if (celebrate || t < fxUntil || feedbackJob && !feedbackPresented) return;
    feedbackJob = (demo ? demoFinishQueue : FX_PENDING).values().next().value || null;
    feedbackPresented = false;
    if (feedbackJob?.state === 'done') startCelebration(feedbackJob, t);
    else if (feedbackJob?.state === 'error') startError(feedbackJob, t);
  }
  function confirmFeedbackFrame(t) {
    if (!feedbackJob || feedbackPresented || feedbackInFrame !== feedbackJob) return;
    feedbackPresented = true;
    fxUntil = Math.max(fxUntil, t + 1.4);
    const key = feedbackKey(feedbackJob), seen = demo ? seenFin : FX_SEEN;
    (demo ? demoFinishQueue : FX_PENDING).delete(key);
    seen.add(key);
    if (seen.size > 300) seen.delete(seen.values().next().value);
  }
  function feedbackKey(j) { return JSON.stringify([j.state,j.id,j.result_version || '']); }
  function queueFeedback(j, live) {
    const key = feedbackKey(j), queue = demo ? demoFinishQueue : FX_PENDING;
    if (queue.has(key) || (demo ? seenFin : FX_SEEN).has(key)) return;
    queue.set(key, rememberJob(j, live));
    if (queue.size > 300) queue.delete(queue.keys().next().value);
  }
  function finishedFx(st, t) {
    if (!Array.isArray(st.finished)) return false;
    for (const f of [...st.finished].sort((a, b) => (a?.at || 0) - (b?.at || 0))) {
      if (!f?.id || !['done','error'].includes(f.state)) continue;
      queueFeedback(f, st.live?.[f.id]);
    }
    return true;
  }
  function onTransition(prev, next, st, t) {
    // 有会商结束：完成就庆祝，出错就沮丧
    for (const [id, j] of prev) {
      if (next.has(id) || j.state === 'queued') continue;
      let outcome = null;
      if (st.recent && st.recent.id === id) outcome = st.recent.state;
      else if (st.last && st.last.id === id && st.last.state) outcome = st.last.state;
      if (['done','error'].includes(outcome)) queueFeedback({ ...j, state: outcome, result_version:(st.recent?.id === id ? st.recent : st.last)?.result_version },  st.live?.[id]);
    }
  }
  // 完成庆祝：单问留给回答者一次点头；辩论的纸屑和欢呼仍按原有座次错峰。
  const cheerNow = new Set();
  function startCelebration(j, t) {
    if (j.kind === 'ask') {
      const b = brains[Mem.canon(j.engines?.[0])];
      if (b && !Motion.reduced) b.answerNod = { job: j.id, start: null };
      boardAnim = BOARD_END; boardAnimKind = 'done'; fxUntil = t + 1.4;
      return;
    }
    const inv = partsOf(j).filter((e) => C[e]);
    if (Motion.reduced || !inv.length) { celebrate = null; cheerNow.clear(); boardAnim = Motion.reduced ? BOARD_END : 0; boardAnimKind = 'done'; fxUntil = t + 1.4; return; }
    const want = Mem.canon((j.kind === 'ask' ? (j.engines || [])[0] : j.mod) || inv[0]), lead = C[want] ? want : inv[0];
    const sx = (e) => C[e].root.position.dot(camRight), at = { [lead]: CHEER.leadAt };
    inv.filter((e) => e !== lead).sort((a, b) => sx(a) - sx(b)).forEach((e, i) => { at[e] = CHEER.crowdAt + Motion.staggerDelay(i, CHEER.step * 1000, Motion.stagger.cap) / 1000; });
    celebrate = { job: j.id, lead, inv, at, t0: t, T0: null, cheered: new Set(), confetti: false, colors: inv.map((e) => Pal.agent(e)) };
    cheerNow.clear();
    fxUntil = t + CHEER.wait + CHEER.end;
    boardAnim = -1e9; boardAnimKind = 'done';   // 圈和勾等 T=0 再画；"完成"和标题照常第 0 帧就在板上（状态先行）
    if (leadReady(lead)) beginCelebration(t);
  }
  // 主持人已经站在自己椅子的坐垫上（庆祝的 T=0）
  function leadReady(id) { const b = brains[id]; return !!b && !!b.goal && b.goal.key === 'seat' && !b.moving && (Motion.reduced || (b.standK || 0) > 0.92); }
  function beginCelebration(t) { if (celebrate && celebrate.T0 == null) { celebrate.T0 = t; boardAnim = 0; } }
  function tickCelebration(t) {
    const cb = celebrate; if (!cb) return;
    if (cb.T0 == null) {
      if (leadReady(cb.lead) || t - cb.t0 >= CHEER.wait) beginCelebration(t); else return;
    }
    const e = t - cb.T0;
    for (const id of cb.inv) if (!cb.cheered.has(id) && C[id] && !cur.owner?.[id] && e >= (cb.at[id] ?? CHEER.crowdAt)) { cb.cheered.add(id); cheerNow.add(id); }
    if (!cb.confetti && e >= CHEER.confettiAt) {
      cb.confetti = true;
      if (!Motion.reduced) confetti.burst(layout.table.x + ((layout.seat[cb.lead] || layout.table).x - layout.table.x) * 0.5, CHEER.confettiY, layout.table.z + ((layout.seat[cb.lead] || layout.table).z - layout.table.z) * 0.5, (cb.colors.length ? cb.colors : [Pal.agent(cb.lead)]).concat(['#FFF8EC', '#FFFFFF']), CHEER.confettiN, hash(cb.lead) + Math.floor(t));
    }
    if (e > CHEER.end && !confetti.active) celebrate = null;
  }
  function startError(j, t) {
    errFlash = Motion.reduced ? 0 : 1; boardAnim = Motion.reduced ? BOARD_END : 0; boardAnimKind = 'error';
    fxUntil = t + 1.4;
  }
  /* ── 静态内容（议题板、标签、充电垫、排队便签、笔记本小屏）── */
  function applyScene(t) {
    const s = state || {};
    room.setSorted(binCounts);
    // 门上的小圆窗、排队便签
    const q = (cur.jobs || []).filter((j) => j.state === 'queued');
    const qSig = q.map((j) => j.id + jobColors(j).join()).join('|') + palVer;
    if (room.qSig !== qSig) {
      room.qSig = qSig;
      room.notes.forEach((nt, i) => {
        const job = q[i], meta = nt.userData;
        if (meta.job !== job?.id) { meta.changed = t; meta.leaving = !job; meta.job = job?.id; }
        if (job) { nt.visible = true; drawNote(meta.tex, i + 1, jobColors(job)[0]); }
      });
    }
    // 门把手上的牌子
    const late = lateList[0], hot = room.hot.late, lateColor = late && Pal.agent(Mem.canon(late.id)) + themeName;
    if (hot.off === !!late) { hot.off = !late; room.lateAt = t; spots.late.el.parentNode.hidden = !late; if (!late && hintKey === 'late') hideHint(); }
    if (late) {
      if (room.lateColor !== lateColor) { room.lateColor = lateColor; room.drawLate(Pal.agent(Mem.canon(late.id))); }
      const row = (g) => [g.topic, globalThis.NowState?.span(NowState.since(g.since), curLang())].filter(Boolean).join(' · ');
      setSpot('late', Mem.name(Mem.canon(late.id)) + ' · ' + word('guest.late'), lateList.map(row).join('\n'));
      spots.late.el.setAttribute('aria-disabled', String(!canOpen(late.job)));
    }
    room.reservation.visible = !!cur.reserved;
    if (cur.reserved) room.reservation.material.color.set(jobColors(cur.reserved)[0]);
    room.porthole.material.color.set(q.length ? '#FFE08A' : T.porthole);
    // 悬停标签 / 读屏文字：名字 + 一句实时状态。这是什么地方、怎么开始、结论在哪，以及议题板上画着的标题和成员，都放进 aria-description
    const B = cur.board, bm = B.mode, sep = tr('studio.list.sep');
    const boardDesc = bm === 'idle' ? [B.last ? tr('studio.board.lastLine', { title: B.last }) : '', tr('studio.board.hint')]
      : bm === 'single' ? [B.title, B.line, B.queued ? tr('studio.board.queuedLine') : ''] : bm === 'cards' ? [B.cards.filter((c) => !c.more).map((c) => c.title).join(sep)]
        : bm === 'done' ? [B.title, tr('studio.board.doneLine')] : bm === 'error' ? [B.title, tr('studio.board.errorLine')] : [tr('studio.board.nightLine')];
    setSpot('board', tr('studio.tag.board'),
      bm === 'idle' ? (B.today ? trn('studio.board.todayN', B.today) : tr('studio.board.todayNone')) : bm === 'cards' ? (q.length && globalThis.NowState ? globalThis.NowState.countText({ running: B.total - q.length, queued: q.length }, curLang()) : trn('studio.board.multi', B.total)) : bm === 'single' ? B.phase : bm === 'done' ? tr('studio.board.done') : bm === 'error' ? tr('studio.board.error') : tr('studio.board.night'),
      boardDesc.filter(Boolean).join(' · '));
    setSpot('queue', tr('studio.tag.queue'), q.length ? tr('studio.tag.queue.n', { n: q.length }) : tr('studio.tag.queue.none'));
    // 文献库：副文字是谁在那里做什么（没人时"空着"）
    const at = (pre) => members.filter((id) => { const b = brains[id]; return b.goal && b.goal.key.startsWith(pre) && !b.moving && C[id].root.visible; });
    const shelfers = at('shelf');
    const checking = cur.jobs.filter((j) => j.phase === 'verify' && j.state === 'running').map((j) => j.now?.verify?.[1] ? ' ' + j.now.verify.join('/') : '');
    const countLines = shelfRows.map(row => row.counts ? row.title + ' · ' + tr('studio.tag.shelf.counts', row.counts) : row.title);
    const shelfText = checking.length ? tr('studio.board.phase.systemVerify') + checking[0] : shelfers.length ? tr('studio.tag.shelf.browse', { name: shelfers.map(Mem.name).join(sep) }) : tr('studio.tag.vacant');
    setSpot('shelf', tr('studio.tag.shelf'), [shelfText, ...countLines].join('\n'), tr('studio.tag.shelf.sub'));
    setSpot('archive', tr('studio.tag.archive'), s.archiveCount != null ? trn('studio.tag.archive.n', s.archiveCount) : tr('studio.tag.archive.sub'), s.archiveCount != null ? tr('studio.tag.archive.sub') : '');
    for (const id of members) {
      const left = quotaLeft(s.engines?.[id]?.quota);
      desks.setPad(id, left, Pal.agent(id));
      const label = padLabel(id);
      if (C[id].padButton.textContent !== label) C[id].padButton.textContent = label;
    }
    if (hintKey === 'pads') { fillHint('pads'); placeHint(); }
    // 每位成员在哪、在做什么（给读屏和智能体；data-act / data-spot 是机器可读的）
    for (const id of members) {
      const b = brains[id], p = cur.plan[id] || {}, w = p.act === 'idle' && b.wander && b.goalWant ? b.goalWant : p;
      C[id].plan = w;
      const place = w.hold ? b.goal?.key.split(':')[0] || 'seat' : w.spot || 'seat';
      // 对话线的文字版：和头顶的小胶囊同一句话，后面跟着说给谁听
      const sy = cur.says?.[id], to = (cur.links || []).filter((l) => l.from === id || l.both && l.to === id).map((l) => l.from === id ? l.to : l.from).filter((x) => x !== 'user');
      const statement = sy && (sy.text || tr('studio.talk.' + sy.key, sy.vars));
      const talkText = (statement && statement !== w.tag ? ' · ' + statement : '') + (to.length ? ' ' + tr('studio.talk.to', { name: to.map(Mem.name).join(tr('studio.list.sep')) }) : '');
      const el = C[id].actorButton, text = `${Mem.name(id)} · ${w.tag || tr('studio.act.idle')}${w.detail ? ' · ' + w.detail : ''}${talkText}`;
      if (el.textContent !== text) el.textContent = text;
      el.dataset.act = w.act || 'idle'; el.dataset.spot = place;
    }
    refreshTip();
    const nj = String((cur.jobs || []).length); if (wrap.dataset.state !== bm) wrap.dataset.state = bm; if (wrap.dataset.jobs !== nj) wrap.dataset.jobs = nj;
    const job = cur.jobs.find((j) => j.id === cur.focus);
    const phase = job ? (job.state === 'queued' ? 'queued' : job.phase || job.kind) : bm;
    if (wrap.dataset.phase !== phase) wrap.dataset.phase = phase;
    const speaker = cur.speaker || '';
    if (wrap.dataset.speaker !== speaker) wrap.dataset.speaker = speaker;
    // 未上线的立牌
    for (const id of members) { const it = desks.items[id]; if (it) it.away.visible = (cur.plan[id] || {}).act === 'away' && !C[id].root.visible; }
  }
  let boardPage = 0;
  const transferName = id => id === 'user' ? tr('studio.board.you') : id === 'system' ? tr('studio.flow.system') : Mem.name(id);
  function transferCardLine(jobId) {
    const e = transfers.boardMarks.get(jobId);
    if (!e) return '';
    const names = e.from === e.to ? transferName(e.to) : transferName(e.from) + ' → ' + transferName(e.to);
    return names + ' · ' + tr(transfers.labelKey(e.k));
  }
  function boardModel() {
    let B = cur.board;
    if (transfers.boardMarks.size) {
      const cards = B.mode === 'cards' ? B.cards.slice() : cur.jobs.map(j => ({
        id:j.id, title:j.title, colors:jobColors(j), status:B.phase, queued:B.queued, focus:j.id === cur.focus,
      }));
      for (const [id,mark] of transfers.boardMarks) {
        const i = cards.findIndex(c => c.id === id);
        const paper = { paper:true, markId:mark.id, status:transferCardLine(id), recipient:transferName(mark.to), label:tr(transfers.labelKey(mark.k)) };
        if (i >= 0) cards[i] = { ...cards[i], ...paper };
        else {
          const j = (demo ? jobMemo : LIVE_JOB_MEMO).get(id)?.job || [state?.recent,state?.last,...(state?.finished || []),...(state?.unread || [])].find(j => j?.id === id);
          const title = j?.title || (mark.displaced || mark.k === 'fetched' ? id : transferName(mark.from) + ' → ' + paper.recipient);
          cards.push({ id, title, colors:[tkColor(mark.from)], record:!!j, ...paper });
        }
      }
      B = { mode:'cards', cards, total:cards.length };
    }
    if (B.mode !== 'cards' || B.cards.length <= 4) { boardPage = 0; return B; }
    boardPage %= Math.ceil(B.cards.length / 3);
    const cards = B.cards.slice(boardPage * 3, boardPage * 3 + 3);
    const receipts = [];
    for (const card of B.cards) {
      const mark = transfers.boardMarks.get(card.id);
      if (mark && (mark.displaced || mark.k === 'fetched') && !cards.includes(card)) {
        receipts.push({ id:card.id, markId:mark.id, title:card.title, recipient:card.recipient, label:card.label });
      }
    }
    return { ...B, cards: [...cards, { more: B.cards.length - cards.length, receipts }] };
  }
  function activateBoard(card) {
    if (card?.record === false) return;
    if (card?.more) { boardPage++; redrawBoard(clockNow(), true); kick(); }
    else if (card?.id) opts.onOpen?.(card.id);
    else if (boardModel().mode === 'cards') { if (!card) boardControls.firstElementChild?.focus(); }
    else openIt(cur.focus);
  }
  function boardHint(B, hit) {
    if (B.mode === 'cards' && hit === true && B.cards.some(c => c.more)) {
      const pages = Math.ceil(B.total / 3);
      const next = tr('studio.board.nextPage', { page:(boardPage + 1) % pages + 1, pages });
      const receipts = B.cards.find(c => c.more).receipts || [];
      return [next, receipts.map(r => [r.title, r.recipient, r.label].join(' · ')).join(' / ')];
    }
    const card = B.mode === 'cards' ? B.cards.find(c => c.id && c.id === hit) : null;
    if (B.mode === 'cards' && !card) return null;
    const id = card?.id || cur.focus, active = cur.jobs.find(j => j.id === id);
    const job = active || (demo ? jobMemo : LIVE_JOB_MEMO).get(id)?.job || (state?.recent?.id === id && state.recent);
    const title = job?.title || card?.title || B.title || B.last;
    if (!title) return null;
    const transfer = transferCardLine(id);
    const details = [];
    if (job?.thread && job.thread !== title) details.push(job.thread);
    let phase = card?.status || B.phase || spots.board.sub;
    if (transfer) details.push(transfer);
    if (job) {
      const cast = jobCast(job, state?.live?.[id]);
      if (!transfer && job.kind === 'ask' && cast.engines.length) {
        details.push(transferName(cast.sender) + ' → ' + Mem.name(cast.engines[0]));
        if (active && job.state !== 'queued') phase = phaseText(active);
      } else if (job.kind === 'debate') {
        if (cast.mod) details.push(tr('studio.board.moderator', { name: Mem.name(cast.mod) }));
        if (cast.engines.length) details.push(tr('studio.board.debaters', { names: cast.engines.map(e => Mem.name(e)).join(tr('studio.list.sep')) }));
      }
    }
    if (phase && (!transfer || job?.state === 'queued')) details.push(phase);
    return [title, details.join(' · ')];
  }
  let controlsSig = '';
  function syncBoardControls(B) {
    const cards = B.mode === 'cards' ? B.cards : [];
    const labels = cards.map(c => boardHint(B, c.more ? true : c.id).filter(Boolean).join(' · '));
    spots.board.el.setAttribute('aria-disabled', String(!cards.length && (!cur.focus || isTopic(cur.focus) && !canOpen(cur.focus))));
    if (hintKey === 'board') { fillHint('board'); placeHint(); }
    const sig = JSON.stringify([boardPage, langVer, cards.map(c => [c.id,c.record]), labels]);
    if (sig === controlsSig) return;
    controlsSig = sig;
    const focused = boardControls.contains(document.activeElement), previous = document.activeElement?.dataset;
    const samePage = boardControls.dataset.page === String(boardPage);
    boardControls.dataset.page = String(boardPage); boardControls.hidden = !cards.length;
    boardControls.setAttribute('aria-label', tr('studio.tag.board')); boardControls.replaceChildren();
    cards.forEach((card, i) => {
      const button = document.createElement('button'); button.type = 'button'; button.textContent = labels[i];
      if (card.more) button.dataset.more = '1'; else button.dataset.job = card.id;
      if (card.record === false) button.setAttribute('aria-disabled', 'true');
      button.addEventListener('click', ev => { ev.stopPropagation(); activateBoard(card); });
      button.addEventListener('focus', () => { boardHover = card.more ? true : card.id; showHint('board', null, true); kick(); });
      button.addEventListener('blur', () => { boardHover = null; hideHint(); kick(); });
      boardControls.appendChild(button);
    });
    if (focused) {
      const match = samePage && Array.from(boardControls.children).find(b => previous.job ? b.dataset.job === previous.job : b.dataset.more);
      const point = pointerPoint;
      (match || boardControls.firstElementChild || spots.board.el).focus();
      pointerPoint = point;
    }
  }
  let boardKey = '', drawnMarkIds = [];
  function redrawBoard(now, force) {
    const ticking = cur.board.mode === 'single' && cur.board.started, sec = Math.floor(now / (ticking ? 1000 : 5000));   // 没有秒表的板子也隔五秒看一眼：「几分钟没动静」会变
    const k = directSeq + '|' + inRoom.map((g) => g.id + g.state) + '|' + themeName + palVer + langVer + '|' + boardHover + '|' + boardPage + '|' + transfers.boardVersion + '|' + Math.round(clamp(boardAnim, -1, BOARD_END) * 30) + '|' + sec;
    if (!force && k === boardKey) return; boardKey = k;
    const B = { ...boardModel(), held: holding }; syncBoardControls(B);
    const surface = room.boardTex.userData.canvas;
    boardHits = B.mode === 'cards' ? cardRects(B.cards, surface.width, surface.height) : [];
    if (pointerPoint) updateHover(pointerPoint);
    const sig = JSON.stringify([B, themeName, palVer, langVer, boardHover, Math.round(clamp(boardAnim, -1, BOARD_END) * 30)], (k, v) => (k === 'dot' || k === 'hover' ? undefined : v));
    if (!force && sig === boardSig && (!ticking || sec === boardSec)) return;
    boardSig = sig; boardSec = sec;
    B.hover = boardHover;
    drawBoard(room.boardTex, B, T, now, boardAnimKind && (B.mode === 'done' || B.mode === 'error') ? boardAnim : BOARD_END, boardHits);
    drawnMarkIds = boardHits.flatMap(c => c.markId ? [c.markId] : (c.receipts || []).slice(0, 3).map(r => r.markId));
    const ring = room.liveRing; ring.visible = !!B.dot && !!globalThis.NowState;
    if (B.dot) { const [x, y] = room.boardPoint(B.dot[0], B.dot[1]); ring.position.x = x; ring.position.y = y; ring.userData.size = B.dot[2]; ring.material.color.set(stateColor('run', !!T.boardDark)); }
    ring.userData.slow = (B.kind || B.cards?.find((c) => c.focus)?.kind) === 'slow';
  }
  function redrawLids(t, dt, flash) {
    const reduced = Motion.reduced, base = Motion.dur.base / 1000, night = cur.board.mode === 'night';
    const user = desks.user, job = cur.jobs?.find((j) => j.id === cur.focus);
    const result = cur.board.mode === 'done' || cur.board.mode === 'error';
    const title = feedbackJob ? feedbackJob.title || feedbackJob.id : job?.title || (result ? cur.board.title : '');
    const phase = feedbackJob ? tr('studio.board.' + feedbackJob.state) : job ? phaseText(job) : result ? tr('studio.board.' + cur.board.mode) : '';
    const userKey = JSON.stringify([lidVer, title, phase]);
    let uploads = 0;
    if (user.key !== userKey) {
      drawLaptop(user.lidTex, { user: true, title, phase }, T); user.key = userKey; uploads++;
    }
    feedbackInFrame = feedbackJob;
    // 夜里、不在这一场、没上线、信还没拆完的 Muse：合上
    const lidAt = (shut) => shut ? -Math.PI / 2 : Math.PI / 10;
    let tilt = lidAt(night);
    desks.tiltLid(user.lid, reduced ? tilt : damp(user.lid.rotation.x, tilt, 8, dt));
    // 轮转起点：在八人同时打字时，每帧的两次上传也公平分给每一席。
    for (let i = 0; i < members.length; i++) {
      const id = members[(i + lidStart) % members.length], it = desks.items[id], c = C[id], b = brains[id], p = b.goalWant || cur.plan[id] || {};
      const typing = b.goal?.key === 'seat' && !b.moving && !b.pendKey && p.act === 'type';
      const off = p.act === 'away' || night, error = p.act === 'error';
      const beat = t / base + b.idx * 0.618, fallback = Math.floor(beat) % 21;
      const pause = !reduced && typing && ('typingPause' in c ? c.typingPause : fallback >= 16);
      const hit = reduced || !typing || pause ? 0 : 'typingHit' in c ? clamp(c.typingHit, 0, 1) : 1 - Motion.ease.standard(beat % 1);
      if (typing && !reduced && !pause && (it.hit < 0.45 && hit >= 0.45 || !('typingHit' in c) && Math.floor(beat) !== it.beat)) it.tick = Math.min(15, it.tick + 1);
      if (pause && !it.pause) { it.line++; it.tick = 0; it.returnAt = t; }
      if (!typing || reduced) it.tick = 0;
      it.hit = hit; it.pause = pause; it.beat = Math.floor(beat);
      it.strike.visible = typing && !pause;
      if (it.strike.visible) {
        if (it.stroke !== it.tick || !it.wasTyping) {
          const side = it.tick % 2 ? 'handR' : 'handL', hand = c.anchors?.[side];
          let key = (it.tick * 5 + b.idx) % it.keycaps.length;
          if (hand) {
            it.lap.worldToLocal(hand.getWorldPosition(fingerPos));
            let best = Infinity;
            it.keycaps.forEach(([x, z], i) => {
              const distance = (x - fingerPos.x) ** 2 + (z - fingerPos.z) ** 2;
              if (distance < best) { best = distance; key = i; }
            });
          }
          const [x, z] = it.keycaps[key]; it.strike.position.set(x, 0.057, z); it.stroke = it.tick;
        }
        it.strike.position.y = 0.057 - hit * 0.006;
      }
      it.wasTyping = it.strike.visible;
      const u = (t - it.returnAt) / base;
      it.ripple.visible = typing && !reduced && u >= 0 && u < 1;
      if (it.ripple.visible) { it.ripple.scale.setScalar(lerp(0.6, 1.35, Motion.ease.standard(u))); it.ripple.material.opacity = 0.42 * (1 - u); }
      it.screen.material.opacity = off ? 0 : typing ? 0.045 + T.monGlow + (it.ripple.visible ? 0.06 * (1 - u) : 0) : 0;
      it.screen.visible = it.screen.material.opacity > 0.003;
      it.lidMat.color.set(error && flash > 0 ? Pal.mix('#FFFFFF', Pal.status('critical'), flash * 0.6) : '#FFFFFF');
      tilt = lidAt(night || cur.plan[id]?.shut || cur.plan[id]?.act === 'away');
      desks.tiltLid(it.lid, reduced ? tilt : damp(it.lid.rotation.x, tilt, 8, dt));
      const s = layout.seat[id], targetFace = s.face + (p.turnToStage ? 0.45 * angDiff(s.face, Math.atan2(hostSpot().x - s.x, hostSpot().z - s.z)) : 0);
      desks.turnChair(it.chair, reduced ? targetFace : damp(it.chair.rotation.y, targetFace, 8, dt));
      const sig = lidVer + '/' + (off ? 'off' : error ? 'error' : typing ? it.line + '.' + it.tick : 'idle');
      if (sig !== it.sig && uploads < 2) {
        drawLaptop(it.lidTex, { color: it.color, tick: it.tick, line: it.line, seed: b.idx, typing, error, off }, T);
        it.sig = sig; uploads++;
      }
    }
    lidStart = (lidStart + 2) % members.length;
  }
  const fingerPos = new THREE.Vector3();
  // 主持人所在的座位：听总结、庆祝时大家朝它转（没有主持人就朝圆桌中心）
  function hostSpot() { return (layout.seat[cur.lead] || layout.table); }
  let lidStart = 0;
  let lidVer = 0;
  const SKY_FADE = (Motion.dur.deliberate * 3 + Motion.dur.base / 2) / 1000;
  const WEATHER_FADE = (Motion.dur.deliberate + Motion.dur.instant / 2) / 1000;
  let weatherOverride = null, skyMinute = -1, skyTheme = '', skyKind = '', fadeAt = -Infinity;
  let effectKind = 'clear', effectAlpha = 0, pendantLevel = .26;
  function readWeather(s) {
    const kind = weatherOverride || s?.weather?.kind;
    return Object.hasOwn(SKY, kind) ? kind : 'clear';
  }
  function weatherState(s) {
    const kind = readWeather(s), part = DAYPART[daypart(hourOf(s))];
    if (wrap.dataset.weather !== kind) wrap.dataset.weather = kind;
    if (wrap.dataset.daypart !== part) wrap.dataset.daypart = part;
  }
  function setLighting(hour, sleeping, t, dt, atOnce = false) {
    const kind = readWeather(state), settings = WEATHER[kind], part = daypart(hour);
    const night = part === 3, evening = part === 2, minute = Math.round(hour * 60);
    const snap = atOnce || skyMinute < 0 || Motion.reduced;
    if (minute !== skyMinute || kind !== skyKind || themeName !== skyTheme) {
      if (!snap) {
        // 打断叠化时，留住当下两层的合成画面作下次起点。稳定时两张贴图都不上传。
        const ctx = room.skyPrev.userData.ctx;
        ctx.globalAlpha = room.skyFade.visible ? 1 - room.skyFade.material.opacity : 1;
        ctx.drawImage(room.skyTex.image, 0, 0); ctx.globalAlpha = 1; room.skyPrev.needsUpdate = true;
      }
      drawSky(room.skyTex, hour, kind, themeName === 'obsidian');
      skyMinute = minute; skyKind = kind; skyTheme = themeName;
      fadeAt = snap ? -Infinity : t;
      weatherState(state);
      room.snowSills.visible = kind === 'snow';
      room.patch.material.map = kind === 'clear' && !T.patchSoft ? room.patchTex : room.patchSoftTex;
      room.patch.scale.x = evening || daypart(hour) === 0 ? 1.3 : 1;
    }
    room.skyFade.visible = !Motion.reduced && t - fadeAt < SKY_FADE;
    if (room.skyFade.visible) room.skyFade.material.opacity = clamp(1 - Motion.ease.gentle((t - fadeAt) / SKY_FADE), 0, 1);
    const effects = room.weatherFx, u = effects.material.uniforms;
    const inc = snap ? 1 : dt / (WEATHER_FADE * .5);
    if (effectKind !== kind) {
      effectAlpha = Math.max(0, effectAlpha - inc);
      if (!effectAlpha || snap) { effectKind = kind; effectAlpha = snap ? 1 : 0; }
    } else effectAlpha = Math.min(1, effectAlpha + inc);
    const active = Motion.reduced && effectKind === 'thunder' ? WEATHER.rain : WEATHER[effectKind], id = active.effect;
    effects.count = active.count; effects.visible = !!effects.count && effectAlpha > 0;
    // 着色器里的时间按 4096 秒绕一圈（学 Ultra-Water 把波浪相位限在一个循环里）：面板常常整天开着，单精度浮点在十几万秒时只剩约 1/64 秒的分辨率，雨丝会一格一格地跳。约 68 分钟换一次位置，雨雪里看不出来
    const gpuT = Motion.reduced ? 0 : t % 4096;
    const wet = (id === 3 || id === 5) && effectAlpha > 0; room.drops.visible = wet; room.drops.material.uniforms.uTime.value = gpuT; room.drops.material.uniforms.uAlpha.value = effectAlpha;
    u.uTime.value = gpuT; u.uKind.value = id; u.uNight.value = night ? 1 : 0;
    u.uAlpha.value = effectAlpha * (id === 4 ? .90 : id === 3 || id === 5 ? night ? .68 : .74 : .85);
    const flashPeriod = Motion.dur.deliberate * 36 / 1000, cycle = Math.floor(t / flashPeriod);
    const flashAge = t % flashPeriod - flashPeriod * (.5 + .14 * Math.sin((cycle + 1) * 2.88));
    const ramp = Motion.dur.base / 2000, decay = Motion.dur.slow / 1000 - ramp;
    const flash = kind === 'thunder' && !Motion.reduced && flashAge >= 0 && flashAge < ramp + decay ?
      (flashAge < ramp ? Motion.ease.decelerate(flashAge / ramp) : 1 - Motion.ease.standard((flashAge - ramp) / decay)) : 0;
    u.uFlash.value = flash; room.lightning.visible = flash > .001; room.lightning.material.opacity = flash * .27;
    const dark = T.dark;
    const k = dark ? (sleeping ? .68 : night ? .82 : 1) : night ? .55 : evening ? .85 : 1;
    const blend = snap ? 1 : Motion.damp(1.5, dt), mix = (a, b) => lerp(a,b,blend);
    sun.intensity = mix(sun.intensity, T.sunI * k * settings.sun);
    sun.color.set(dark ? T.sun : night ? T.sunNight : evening ? '#FFD9B3' : T.sun);
    hemi.color.set(night && !dark ? '#B5C2EA' : T.hemiSky); hemi.groundColor.set(T.hemiGround);
    hemi.intensity = mix(hemi.intensity, T.hemiI * (sleeping ? .76 : night && !dark ? .8 : 1) * (kind === 'cloudy' ? 1.12 : 1));
    fill.color.set(night ? T.moon : T.fill);
    fill.intensity = mix(fill.intensity, T.fillI * (night && !dark ? 1.4 : 1) * (kind === 'snow' ? 1.25 : 1)) + flash * .25 * blend;
    rim.color.set(T.rim); rim.intensity = T.rimI; rim.position.set(...T.rimPos);
    scene.environmentIntensity = mix(scene.environmentIntensity, T.env * (night && !dark ? .7 : 1));
    const sconce = sleeping ? 1.1 : dark || night ? 4.6 : evening || kind === 'thunder' ? 1.4 : .12;
    for (const light of room.sconces) light.intensity = mix(light.intensity, sconce);
    room.sconceShade.emissiveIntensity = mix(room.sconceShade.emissiveIntensity, sconce * .28);
    room.sconceWash.opacity = mix(room.sconceWash.opacity, sconce * .078);
    room.patch.material.opacity = mix(room.patch.material.opacity, (night ? T.moonPatch : dark ? .21 : T.patch) * settings.patch + flash * .13);
    room.patch.material.color.set(night ? T.moonPatchColor : evening ? '#FFD7AE' : '#FFF0D8');
    pendantLevel = mix(pendantLevel, sleeping ? .16 : night || dark ? 1 : settings.lamp);
  }
  function setState(s) {
    if (!s) return;
    state = !demo && getState && getState === window.hallState && typeof window.liveJobs === 'function'
      ? panelEvidence(s, window.liveJobs(), typeof studioStates !== 'undefined' ? studioStates : null,
        typeof D !== 'undefined' ? D?.antigravity : null, typeof activityAt === 'number' ? activityAt : undefined)
      : s;
    stateSeq++; weatherState(s);
  }
  // 演示：每 250ms 生成一次演示状态就够了（以前每帧都生成，连带每帧重排一遍全部成员的计划）；切幕 / demoGo 时立刻生成
  let demoPolled = -1e9;
  function pollState(now, force) {
    if (demo) { if (!force && state && now - demoPolled < 250) return; demoPolled = now; const s = demoState(now); if (s.demoIndex !== demoIdx) { const was = demoIdx; demoIdx = s.demoIndex; if (opts.onDemo) opts.onDemo(demoLabel(demoIdx), demoIdx, DEMO.length); demoEnter(was, s); } setState(s); return; }
    if (getState && (!state || now - (state._at || 0) > 1000)) { const s = getState(); if (s) { s._at = now; setState(s); } }
  }
  function demoEnter(was, s) {
    clearStageFx();
    stageKey = ''; bubbleFree = 0;
    const want = memberWanted();
    if (want.join() !== members.join()) setMembers(want, { teleport: true });
    // 演示里一进"完成 / 出错"这一幕就放一次反馈
    if (s.recent && s.recent.state === 'done') pendingFx = 'done';
    else if (s.recent && s.recent.state === 'error') pendingFx = 'error';
  }
  let pendingFx = null, hostSet = { id: undefined, desks: null };
  function clearStageFx() {
    resetFinishedFx(); resetTransfers();
    verifyJobs.clear(); settledVerification = []; shelfRows = []; binCounts = null; directSeq = -1;
    if (cur) cur.ag = null;
    pendingFx = directedBubble = null; bubbleFree = 0;
    boardAnim = BOARD_END; boardAnimKind = ''; spotK = 0; boardPage = 0;
    confetti.p.length = 0; confetti.update(0);
    for (const id of members) {
      const c = C[id]; c.shot = null; c.hideFx?.(); c.faceOverride = null;
      brains[id].cue = null; brains[id].wakeAt = null; brains[id].answerNod = null; brains[id].lit = 0;
    }
  }
  function verificationCounts(j) {
    const counts = j?.verifyCounts;
    return counts && SORT_KEYS.every((k) => Number.isInteger(counts[k]) && counts[k] >= 0) ? { ...counts } : null;
  }
  function observeVerification(next, st) {
    const active = new Map(), ended = new Map();
    for (const [id, j] of next) {
      if (j.phase === 'verify' && j.state !== 'queued') {
        active.set(id, { id, title:j.title || id, counts:verificationCounts(j) || verifyJobs.get(id)?.counts });
      }
    }
    // finished 有最终读数，recent 可能仅有题名；分别按编号取有效值。
    for (const j of [...(st.finished || []), st.recent, ...next.values()]) {
      if (!j || active.has(j.id) || ended.has(j.id)) continue;
      const counts = verificationCounts(j);
      if (counts) ended.set(j.id, { id:j.id, title:j.title || verifyJobs.get(j.id)?.title || j.id, counts });
    }
    for (const [id, row] of verifyJobs) {
      if (row.counts && !active.has(id) && !ended.has(id)) ended.set(id, row);
    }
    verifyJobs = active;
    if (ended.size) settledVerification = [...ended.values()];
    shelfRows = active.size ? [...active.values()] : settledVerification;
    binCounts = shelfRows.find(row => row.counts)?.counts || null;
  }
  function syncScene(t) {
    syncMail(t);
    if (stateSeq !== directSeq || t - lastDirect > 0.25) watchGuests(state, t);
    // 成员可能变了
    const want = memberWanted(); if (want.join() !== members.join()) setMembers(want, { teleport: !!demo });
    if (stateSeq !== directSeq || t - lastDirect > 0.25) {
      const s = state || { engines: {} };
      const next = new Map(jobsOf(s).map((j) => [j.id, j]));
      for (const [id, j] of next) rememberJob(j, s.live?.[id]);
      const recent = s.recent && rememberJob(s.recent, s.live?.[s.recent.id]);
      // 完成 / 出错反馈：面板提供近期结束列表时按结果版本播放，否则按 jobs 前后的变化判断。
      const liveScene = !demo || !!s.live;
      if (liveScene && !finishedFx(s, t) && directSeq >= 0) onTransition(prevJobs, next, s, t);
      if (liveScene) playFinished(t);
      const focus = [...next.values()].find((j) => j.state !== 'queued');
      observeVerification(next, s);
      prevJobs = next; directSeq = stateSeq; lastDirect = t;
      const key = JSON.stringify([focus?.id, focus?.phase, focus?.round]);
      if (stageKey !== key) { stageKey = key; stageStart = t; verifyStart = null; crewKey = ''; directedBubble = null; }
      const verifyAge = verifyStart == null ? 0 : t - verifyStart;
      const counts = verifyJobs.get(focus?.id)?.counts;
      sortIndex = -1;
      if (!Motion.reduced && demo && counts && !s.live?.[focus.id]) {
        const filled = SORT_KEYS.map((k, i) => counts[k] > 0 ? i : -1).filter((i) => i >= 0);
        sortIndex = filled.length ? filled[Math.floor(verifyAge / VERIFY.cycle) % filled.length] : -1;
      }
      if (cur.board.mode === 'night' && next.size && !Motion.reduced) {
        members.forEach((id, i) => { brains[id].wakeAt = t + Motion.staggerDelay(i, Motion.dur.fast * .4, Motion.stagger.cap) / 1000; });
      }
      const fresh = s.finished?.find((f) => f?.id && ['done','error'].includes(f.state));
      const result = fresh ? rememberJob(fresh, s.live?.[fresh.id]) : recent || (!next.size && feedbackJob);
      const showingState = { ...s, ...(result || feedbackJob ? { recent: feedbackJob || result } : {}), guests: inRoom };
      cur = direct(showingState, members, t, stageStart, verifyAge, sortIndex >= 0, cur);
      cur.result = result || null;
      const crew = cur.verifyCrew || [], nextCrew = JSON.stringify(crew.map((id) => [id, cur.plan[id].slot]));
      if (crewKey !== nextCrew) { crewKey = nextCrew; verifyStart = null; }
      if (crew.length && verifyStart == null && crew.every((id) => !brains[id].moving && brains[id].goal?.key === spotKey(cur.plan[id]))) verifyStart = t;
      const beat = cur.roundBeat ? cur.roundBeat.huddle ? 'huddle' : 'turn' : cur.verifyJob ? verifyAge % VERIFY.cycle < VERIFY.hand ? 'fetch' : sortIndex >= 0 && verifyAge % VERIFY.cycle >= VERIFY.sort ? 'sort' : 'read' : '';
      if (wrap.dataset.beat !== beat) wrap.dataset.beat = beat;
      if (pendingFx) { const r = s.recent; if (pendingFx === 'done' && r) startCelebration(r, t); else if (pendingFx === 'error' && r) startError(r, t); pendingFx = null; }
      applyScene(t);
    }
  }
  /* ── 每一步（frame 和 settle 共用） ── */
  // 每场辩论只有一阵纸屑；角色各自只占用少量星星、气泡、水滴和音符。
  function limitParticles(pool, remaining, cap) {
    if (!pool) return remaining;
    for (let i = 0; i < pool.length; i++) {
      const sprite = pool[i];
      if (!sprite.visible) continue;
      if (i < cap && remaining > 0) remaining--;
      else sprite.visible = false;
    }
    return remaining;
  }
  function step(t, dt, now) {
    simT = t;
    syncScene(t);
    tickMail(t, dt);
    setLighting(hourOf(state), cur.board.mode === 'night', t, dt);
    think(t);
    moveAll(t, dt);
    tickCelebration(t);
    // 小家伙
    let anyMove = false, anyBusy = false, particleSlots = 12;
    const reduced = Motion.reduced, beat = cur.roundBeat;
    const vu = verifyStart == null ? 0 : (t - verifyStart) % VERIFY.cycle;
    const result = cur.result, resultLead = result && (cur.recentKind && cur.focus === result.id ? cur.lead : Mem.canon(result.returnedBy || (result.kind === 'ask' ? result.engines?.[0] : result.mod)));
    const onMember = resultLead && C[resultLead]?.root.visible && !cur.owner[resultLead];
    const resultAnchor = onMember ? resultLead : members[0];
    for (const id of members) {
      const c = C[id], b = brains[id], n = c.nav;
      const w = b.goalWant || cur.plan[id] || {};
      const act = b.moving ? 'walk' : b.pendKey ? 'idle' : w.act || 'idle';
      if (b.moving) anyMove = true;
      if (act === 'type' || act === 'argue' || act === 'conduct' || act === 'present' || act === 'speak' || act === 'clap' || act === 'bow' || act === 'error') anyBusy = true;
      const pos = c.root.position, atSeat = !b.moving && b.goal?.key === 'seat';
      const rate = w.slow && !b.moving && !reduced ? SLOW : 1; if (rate < 1) b.lag = (b.lag || 0) + dt * (1 - rate);
      const own = t - (b.lag || 0);   // 很久没动静的人动作放慢：走它自己的钟，恢复时接着走，不会跳一下
      const seat = layout.seat[id], slide = atSeat ? w.slide || 0 : 0;   // 减少动态：目标倾角照留，直接到位（不过渡）
      b.slide = reduced ? slide : damp(b.slide || 0, slide, 8, dt);
      // 主持（stand）：站到自己椅子的坐垫上发言。standK 0→1 是「起身 / 坐回」的进度（线性时间，视觉用 smooth01）；跳起一小段弧，落在坐垫上时椅子回弹
      const wantStand = atSeat && !!w.stand && !w.hold && !b.pendKey ? 1 : 0, standPrev = b.standK || 0;
      // 到位后停住：已经站直（或坐好）时不再往回减。v4.5 初版这里用 max(0, …)，站直后每帧被减一点再加回 1，人一直在坐垫上小跳、椅子每秒回弹五六次
      const standStep = dt / (Motion.dur.base * 1.2 / 1000);
      b.standK = reduced ? wantStand : standPrev < wantStand ? Math.min(wantStand, standPrev + standStep) : Math.max(wantStand, standPrev - standStep);
      const standE = smooth01(b.standK), hop = (reduced ? 0 : 0.11 * Math.sin(Math.PI * b.standK) * (b.standK > 0 && b.standK < 1 ? 1 : 0)) + 0.035 * standE;   // 站直比坐着高一点（脚踩在坐垫面上，不再陷进去）
      if (!reduced && (standPrev < 1 && b.standK >= 1 || standPrev > 0 && b.standK <= 0) && desks?.items?.[id]) desks.bounce?.('chair', desks.items[id].chair.userData.slot);
      if (atSeat && !w.hold) {
        // 作答时坐到键盘前；商讨时臀脚留在椅垫内，主要的向心动作交给上半身。站着时正好站在坐垫中央。
        const sitInset = act === 'type' ? seat.inset : seat.inset - 0.12 + b.slide * 0.18, inset = lerp(sitInset, seat.inset - 0.04, standE);
        b.seatedInset = reduced || b.standK > 0 ? inset : damp(b.seatedInset ?? inset, inset, 8, dt);
        pos.x = seat.x - Math.sin(seat.theta) * b.seatedInset;
        pos.z = seat.z - Math.cos(seat.theta) * b.seatedInset;
      } else b.seatedInset = null;
      // 爬梯：脚落在横档上（第 i 级 y = i·h/6，x 随梯子倾斜），身体贴着梯子、面朝书架；减少动态时直接站在地上伸手
      const searchStamp = w.climb && !b.pendKey && !b.moving && b.goal?.key === 'shelf:0' ? w.searchKey : null;
      if (!reduced && searchStamp && searchStamp !== b.lastClimb && !b.ladderPose && t - b.arrT >= 1) { b.lastClimb = searchStamp; b.climbStart = t; }
      const searchTime = searchStamp && b.lastClimb === searchStamp && b.climbStart != null ? t - b.climbStart : Infinity;
      const verifyClimb = act === 'fetch' && w.slot === 0 && w.crew?.length > 1 && verifyStart != null;
      let lp = !reduced && !b.moving && (verifyClimb && vu < VERIFY.hand || searchTime < VERIFY.hand) ? ladderAt(verifyClimb ? vu : searchTime) : null;
      if (!lp && b.ladderPose && !reduced && !b.moving) {
        const prev = b.ladderPose, rung = Math.max(0, prev.rung - dt * LADDER_STOP / .65);
        const walk = rung > 0 ? prev.walk : Math.max(0, prev.walk - dt / .3);
        if (walk > 0) lp = { rung, walk };
      }
      b.ladderPose = lp;
      const climbing = !!lp;
      let ladY = 0;
      if (lp) {
        const foot = shelfSpots[0];
        const lo = Math.min(LADDER_STOP - 1, Math.floor(lp.rung)), fr = lp.rung - lo;
        const r0 = ladderRung(lo), r1 = ladderRung(lo + 1), off = 0.1 + c.radius * 0.42;
        const y = lerp(r0.y, r1.y, fr) + (fr > 0.001 && fr < 0.999 ? Math.sin(Math.PI * fr) * 0.035 : 0);
        const gx = LADDER.x - y * Math.tan(LADDER_TILT) + off;
        pos.x = lerp(foot.x, gx, lp.walk); pos.z = lerp(foot.z, LADDER.z, lp.walk); ladY = y;
      } else if (!b.moving && b.goal?.key === 'shelf:0') {
        pos.x = b.goal.x; pos.z = b.goal.z;
      }
      const ground = heightAt(b.moving && n ? n.x : pos.x, b.moving && n ? n.z : pos.z, layout, id);
      pos.y = reduced ? ground : climbing ? ground + ladY : damp(pos.y - (b.hopY || 0), ground, 16, dt) + hop; b.hopY = hop;
      let gaze = w.look;
      if (b.moving && n) walkInput(c, dt);
      else if (b.goal) {
        c.target = null; let yaw = b.goal.face, target = null, turn = 1;
        if (w.turnToStage && cur.lead !== id) target = hostSpot();
        else if (atSeat && w.stand && w.faceSeat) target = w.faceSeat === 'user' ? layout.userSeat : layout.seat[w.faceSeat] || null;
        else if (atSeat && w.toward) { target = layout.seat[w.toward]; turn = w.turn; }
        else if (lp || act === 'browse' && w.activity === 'search') target = LADDER;
        else if (w.crew && !reduced) {
          if (act === 'sort') target = SORT;
          else if (act === 'fetch') target = vu >= VERIFY.hand && vu < VERIFY.read ? shelfBook : LADDER;
          else { target = shelfBook; if (vu % 2.2 > 1.85) gaze = w.crew.find((e) => e !== id && e !== w.crew[0]) || gaze; }
        }
        if (target) yaw += angDiff(yaw, Math.atan2(target.x - pos.x, target.z - pos.z)) * turn;
        if (act === 'sleep' && c.pillowRoot) yaw = layout.padTight ? SLEEP_YAW_TIGHT : 0;   // 侧躺睡觉：面向镜头，躺姿是「头在画面左、脸朝镜头」；垫子间距紧（7、8 位）时改成前后方向躺（身子垂直于那一排），脸朝画面右前方
        c.faceAngle(yaw);
        if (reduced) { c.facing = yaw; c.root.rotation.y = yaw; }
      }
      if ('lean' in c) {
        if (!c.lean) c.lean = { x: 0, z: 0 };
        const nod = w.turnToStage && !reduced ? Math.max(0, 1 - ((t + b.idx) % (4 + b.idx % 3)) * 3) * .045 : 0;
        c.lean.x = b.slide * 1.2 + nod; c.lean.z = 0;
      }
      if ('forceCrown' in c) c.forceCrown = !!w.crown;
      if ('reachUp' in c) c.reachUp = act === 'fetch' && vu < VERIFY.top || !!lp && searchTime < VERIFY.top;
      // 庆祝：还没轮到它欢呼时先不进"完成"（一进小家伙就会当场自己庆祝），轮到了再进；本来就在"完成"里（或计划里不是完成）的，轮到时直接叫它庆祝一次
      let st = act === 'walk' && HAS_WALK ? 'walk' : ACT2STATE[lp && searchTime < VERIFY.hand ? 'fetch' : act] || 'idle';
      if (st === 'done' && celebrate && celebrate.inv.includes(id) && !celebrate.cheered.has(id)) st = 'idle';
      const wasDone = c.state === 'done';
      // 正常模式用模型自带的 run 双手交替动作；减少动态时让它安静坐着，由常亮键帽与光标表示正在输入。
      if (b.lastAct !== act) { b.lastAct = act; b.actStart = t; }
      const errorSettled = act === 'error' && (boardAnimKind !== 'error' || t >= fxUntil || t - b.actStart >= 1.4);
      c.still = reduced || errorSettled;
      if (errorSettled) st = 'idle';
      if (reduced && !['sleep','review','off','mod','reach'].includes(st)) st = 'idle';
      if (st === 'done' && !celebrate && !cheerNow.has(id)) st = 'idle';
      c.setState(st);
      let expression = null;
      if (act === 'error' && (reduced || errorSettled) || act === 'fail') expression = 'sad';
      else if (['clap','bow'].includes(act) && (reduced || !celebrate)) expression = 'happy';
      else if (act === 'type' && reduced || act === 'ponder' || act === 'argue' && beat?.beat < 1.6) expression = 'focus';
      else if (act === 'compare' && vu >= VERIFY.react && vu < VERIFY.sort) expression = ['happy','focus','surprised'][sortIndex] || 'focus';
      else if (act === 'gaze' && readWeather(state) === 'clear' && daypart(hourOf(state)) === 2) expression = 'happy';
      c.setFace?.(expression);
      if (cheerNow.has(id) && !b.moving) { cheerNow.delete(id); if (!reduced && !(st === 'done' && !wasDone)) c.celebrate?.(); }
      // "需要你"：完成时请你看结论，出错时请你看原因
      const wantAsk = id === resultAnchor && result ? result.state === 'done' ? ['done', tr('studio.ask.done'), tr('studio.ask.doneBtn')] : ['bad', tr('studio.ask.error'), tr('studio.ask.errorBtn')] : null;
      // 头顶已经有气泡时不再叠小家伙自己的默认图标（出错的感叹号等）
      c.forceIcon = wantAsk || cur.says?.[id] || ['argue','ponder','wait','speak','type','error'].includes(act) ? 'none' : null;
      if ('forceProp' in c) {
        c.forceProp = act === 'compare' ? ('reachUp' in c ? 'lensOnly' : 'lens') : act === 'lens' ? 'lens' :
          act === 'read' ? w.crew ? reduced ? 'book' : 'none' : 'paper' : ['fetch','sort','letter'].includes(act) ? 'none' : null;
      }
      let emote = null, cue = '';
      if (!reduced && !b.moving && beat && w.toward) {
        if (beat.huddle && (!beat.pair && beat.slot === 1 && id === beat.speaker || beat.pair && id === beat.next)) emote = 'idea';
        else if (!beat.huddle && id === beat.speaker && beat.beat < .8) emote = 'question';
        cue = stageStart + ':' + Math.round(beat.at * 10) + ':' + emote;
      } else if (!reduced && act === 'compare' && sortIndex >= 0 && vu >= VERIFY.react && vu < VERIFY.sort && id === w.crew.at(-1)) {
        emote = sortIndex === 0 ? Critters.EMOTES?.includes('check') ? 'check' : 'star' : sortIndex === 2 ? 'exclaim' : 'question';
        cue = stageStart + ':check:' + Math.floor((t - verifyStart) / VERIFY.cycle);
      }
      if (emote && cue !== b.cue && t >= bubbleFree) {
        if (directedBubble) directedBubble.sp.visible = false;
        c.emote?.(emote); b.cue = cue; directedBubble = c.emotes?.at(-1); bubbleFree = t + 1.7;
      }
      if (b.wakeAt != null && t >= b.wakeAt) { if (!reduced) c.emote?.('exclaim'); b.wakeAt = null; }
      c.levitate = false;
      // 看谁
      if (hover !== id) look(c, b.moving ? null : gaze, t);
      if (reduced && c.shot) c.shot = null;
      // 旧版角色的 still 只屏蔽呼吸与粒子。给静态姿态一个固定采样时刻，关掉腿、耳朵与翻书的循环。
      if (reduced && (!b.reduced || b.staticState !== st)) b.poseAt = Math.max(t, c.t || 0) + 2;
      b.reduced = reduced; b.staticState = st;
      // 后台每隔一帧采样一次水母触手。换状态、走动和回到前台的第一帧仍立即更新。
      const skipSilhouette = !document.hasFocus() && !reduced && !b.moving && c.tents && !b.poseDebt && b.sampledAct === act;
      if (skipSilhouette) b.poseDebt = dt * rate;
      else {
        c.update(reduced ? b.poseAt : errorSettled ? b.actStart + 1.4 - (b.lag || 0) : own, dt * rate + (b.poseDebt || 0));
        if (b.answerNod) {
          if (reduced || (feedbackJob?.id || result?.id) !== b.answerNod.job || cur.owner[id]) b.answerNod = null;
          else if (atSeat) {
            b.answerNod.start ??= t;
            const u = (t - b.answerNod.start) / .52;
            if (u >= 1) b.answerNod = null;
            else c.head.rotation.x += .18 * Math.sin(Math.PI * u) ** 2;
          }
        }
        if (!reduced && t >= b.flowShake && t < b.flowShake + .68) {
          const u = (t - b.flowShake) / .68;
          c.head.rotation.y += .24 * Math.sin(u * Math.PI * 4) * Math.sin(u * Math.PI);
        }
        b.poseDebt = 0; b.sampledAct = act;
        fitShadow(c, layout, true);
        // 皇冠在全景里太小：放大一圈，一眼认出谁是队长（小家伙每帧会按原尺寸重设，这里只在它刚更新过的帧里放大）
        const crownObj = c.props?.crown; if (crownObj?.parent && c.forceCrown) crownObj.scale.multiplyScalar(CROWN_BOOST);
      }
      if (skipSilhouette) fitShadow(c, layout, false);
      // 兼任辩手时皇冠只是身份标志。只有站起来的指挥或总结使用角色自带的摆动。
      if (c.forceCrown && c.props?.crown?.parent && (reduced || act !== 'conduct' && act !== 'speak')) {
        c.props.crown.rotation.x = -.12; c.props.crown.rotation.z = 0;
      }
      // 托腮姿态也会自行冒灯泡。在质询和共读期间只显示导演给当前发言人或核验员的那一枚。
      if ((beat || cur.verifyJob) && !celebrate && c.emotes) {
        for (const bubble of c.emotes) if (bubble !== directedBubble) bubble.sp.visible = false;
      }
      if (reduced && act === 'sleep' && c.zs?.[0] && !c.pillowRoot) {   // 有 3D 枕头的物种不再用 zs[0] 当枕头
        const pillow = c.zs[0]; pillow.visible = true; pillow.material.opacity = 1; pillow.scale.set(.16, .16, 1); pillow.position.set(-c.radius, c.topY * .42, .06);
      }
      if (b.moving && n) { c.root.position.x = n.x; c.root.position.z = n.z; c.facing = n.face; c.faceTo = n.face; c.root.rotation.y = n.face; }
      updateProp(c, b, act, t, dt, searchTime);
      if (c.t - c.burstT < 3.2) {
        limitParticles(c.confetti, 0, 0);
        particleSlots = limitParticles(c.stars, particleSlots, 3);
      }
      if (c.bubbles?.length) particleSlots = limitParticles(c.bubblePool, particleSlots, 6);
      if (c.t - c.sprayT < 2) particleSlots = limitParticles(c.sprays, particleSlots, 8);
      particleSlots = limitParticles(c.notes, particleSlots, 3);
      particleSlots = limitParticles(c.prop?.userData?.drops, particleSlots, 4);
      // 悬停光圈跟着走
      const ring = c.hoverRing; ring.position.set(c.root.position.x, c.root.position.y + 0.012, c.root.position.z); ring.scale.setScalar(c.radius * 4.2);
      ring.material.opacity = damp(ring.material.opacity, (pinned || hover) === id ? 0.85 : 0, 10, dt); ring.visible = ring.material.opacity > 0.01 && c.root.visible;
      const key = wantAsk ? JSON.stringify([result.id, result.title, ...wantAsk]) : '';
      if (c.askEl.dataset.k !== key) {
        c.askEl.dataset.k = key; c.askEl.dataset.job = wantAsk ? result.id : ''; c.askEl.hidden = !wantAsk;
        if (wantAsk) {
          c.askEl.dataset.tone = wantAsk[0]; c.askEl.querySelector('b').textContent = wantAsk[1];
          const button = c.askEl.querySelector('button');
          button.textContent = wantAsk[2]; button.title = result.title || result.id;
          button.setAttribute('aria-label', wantAsk[2] + ' · ' + button.title);
        }
        labelsDirty = true;
      }
      const mark = reduced && !wantAsk && (act === 'argue' ? w.eventKind === 'agree' ? '✓' : w.eventKind === 'statement' ? '' : '?' : act === 'clap' || act === 'bow' ? '✓' : '');
      if (!mark !== c.stillMark.hidden || mark && c.stillMark.textContent !== mark) { c.stillMark.hidden = !mark; c.stillMark.textContent = mark || ''; labelsDirty = true; }
      if (wantAsk && !onMember) c.askObj.position.set(layout.userSeat.x, .98, layout.userSeat.z);
      else if (wantAsk || mark) c.askObj.position.set(pos.x, pos.y + c.height + 0.28, pos.z);
      c.askObj.visible = !!(wantAsk || mark);
    }
    tickVerifyBook(vu);
    quotaBusy = tickQuota(t, dt);
    // 主持人的椅子换个颜色（接口由桌子区提供：desks.setHost(id | null)，没有就不调）
    const hostId = members.find((id) => cur.plan[id]?.crown) || null;
    if (hostSet.id !== hostId || hostSet.desks !== desks) { hostSet = { id: hostId, desks }; desks?.setHost?.(hostId); }
    if (room.reservation.visible) room.reservation.material.opacity = reduced ? .8 : .62 + .22 * Math.sin(t * 2);
    for (const nt of room.notes) if (nt.visible) {
      const { changed, leaving } = nt.userData, u = reduced ? 1 : clamp((t - changed) * 1000 / Motion.dur.fast, 0, 1);
      nt.scale.setScalar(leaving ? 1 - Motion.ease.accelerate(u) : .72 + .28 * Motion.ease.snappy(u));
      if (leaving && u === 1) nt.visible = false;
    }
    // 灯：头顶写着在写的人各有一束，走去书架时光跟着走；庆祝时照着主持人。真正的聚光灯只有一盏，只在一束光时亮，换人时先暗下去再过去
    const cbE = celebrate && celebrate.T0 != null ? t - celebrate.T0 : -1, lit = cbE >= 0 && cbE < CHEER.end;
    const lights = lit ? [{ id: celebrate.lead, main: true }] : cur.lights || [];
    let fading = false, solo = null;
    for (const id of members) {
      const l = lights.find((x) => x.id === id && C[id].root.visible), b = brains[id], p = C[id].root.position, s = layout.seat[id];
      const want = !l ? 0 : (l.main ? BEAM.main : lights.length > 1 ? BEAM.many : BEAM.solo) * (l.dim ? BEAM.quiet : 1);
      const seated = !b.moving && b.goal?.key === 'seat', x = seated ? s.chairX : p.x, z = seated ? s.chairZ : p.z;
      b.beamX = b.beamX == null || reduced || !(b.lit > .003) ? x : damp(b.beamX, x, 10, dt); b.beamZ = b.beamZ == null || reduced || !(b.lit > .003) ? z : damp(b.beamZ, z, 10, dt);
      b.lit = reduced ? want : damp(b.lit || 0, want, want > (b.lit || 0) ? 2.4 : 1.6, dt);
      if (Math.abs(b.lit - want) > .004) fading = true; else b.lit = want;
      const R = layout.rug, onRug = Math.abs((b.beamX - layout.table.x) / R.a) ** R.n + Math.abs((b.beamZ - layout.table.z) / R.a) ** R.n < 1;
      desks.setBeam(id, b.lit, b.beamX, onRug ? RUG_TOP : floorAt(b.beamX, b.beamZ, layout), b.beamZ);
      if (l && lights.length === 1) solo = { id, want };
    }
    if (spotAt !== solo?.id && spotK < .02) spotAt = solo?.id ?? null;
    const spotWant = spotAt && spotAt === solo?.id && shadersFor(1) ? solo.want : 0;
    spotK = reduced ? spotWant : damp(spotK, spotWant, spotWant > spotK ? 2.4 : 3.2, dt);
    if (Math.abs(spotK - spotWant) > .004) fading = true; else spotK = spotWant;
    desks.setSpot(spotK, brains[spotAt]?.beamX, brains[spotAt]?.beamZ);
    if (!desks.hostFx.visible && !shadersFor(0)) desks.hostFx.visible = true;   // 亮度已经是 0，等不带这盏灯的那一套编好再撤
    desks.tickHost(dt, t, reduced);   // 光里的浮尘、坐垫回弹
    // 门把手上的牌子：挂上去时晃两下
    if (room.late.visible || !room.hot.late.off) {
      const on = !room.hot.late.off, a = t - (room.lateAt ?? -9), k = reduced ? 1 : clamp(a * 1000 / Motion.dur.base, 0, 1);
      room.late.visible = on || k < 1; room.late.scale.setScalar(on ? .5 + .5 * Motion.ease.snappy(k) : 1 - .5 * k); room.late.rotation.z = on && !reduced && a < 4 ? .22 * Math.exp(-1.5 * a) * Math.sin(8 * a) : 0;
    }
    // 核验文献时书架亮起来：这一步由系统来做，灯照的是书，不是人
    const shelfWant = cur.shelfLit ? 1 : 0; shelfK = reduced ? shelfWant : damp(shelfK, shelfWant, shelfWant ? 2.2 : 1.6, dt);
    if (Math.abs(shelfK - shelfWant) > .004) fading = true; else shelfK = shelfWant;
    if (room.shelfK !== shelfK) room.setShelf(shelfK);
    // 议题板：有会商时亮起，出错时闪红
    const mode = cur.board.mode, litT = mode === 'idle' || mode === 'night' ? 0 : 1;
    boardLit = damp(boardLit, litT, 3, dt); errFlash = reduced ? 0 : Math.max(0, errFlash - dt / .85);
    const ef = errFlash > 0 ? Math.pow(Math.sin(Math.PI * 2 * (1 - errFlash)), 2) * errFlash : 0;
    const gu = (cbE - CHEER.glowAt) / CHEER.glow, gf = ef <= 0.01 && gu > 0 && gu < 1 ? Math.sin(Math.PI * gu) : 0;   // 勾落成时板面泛起 300ms 绿意
    lightBoard(ef, gf);
    if (boardAnimKind === 'done' && celebrate && celebrate.T0 != null) boardAnim = Math.min(BOARD_END, t - celebrate.T0);
    else if (boardAnim >= 0 && boardAnim < BOARD_END) boardAnim = Math.min(BOARD_END, boardAnim + dt);
    if (flowLayout !== layout) { transfers.relayout(); flowLayout = layout; }
    const owners = members.map(id => (cur.waiting[id] ? '1' : '0') + (cur.owner[id] || '')).join('|');
    if (flowSeq !== stateSeq || owners !== flowOwners) {
      flowSeq = stateSeq; flowOwners = owners; transfers.sync(state?.live, cur.owner, now / 1000, state?.liveObservedAt, cur.waiting);
    }
    transfers.expireMarks(now / 1000);
    redrawBoard(clockNow());
    if (room.liveRing.visible) {   // 和面板的记号同一种呼吸：1.8 秒一次，很久没动静时 4.2 秒
      const { size, slow } = room.liveRing.userData, k = reduced ? 0 : .5 - .5 * Math.cos(TAU * t / (slow ? 4.2 : 1.8));
      room.liveRing.scale.setScalar(size * (1 - .1 * k)); room.liveRing.material.opacity = 1 - .58 * k;
    }
    const rb = cur.roundBeat;
    setLamp();
    const arc = desks.talkArc;
    const duration = rb?.reverse ? Motion.dur.slow : Motion.dur.deliberate, travel = rb ? (t - rb.at) * 1000 / duration : 1;
    arc.visible = !Motion.reduced && travel >= 0 && travel < 1 && !!layout.seat[rb?.from] && !!layout.seat[rb?.to];
    if (arc.visible) {
      const a = layout.seat[rb.from].theta - Math.PI / 2, b = layout.seat[rb.to].theta - Math.PI / 2;
      const sweep = angDiff(a, b), segments = Math.max(1, Math.round(Math.abs(sweep) * 80 / TAU)), progress = Motion.ease.emphasized(travel);
      arc.rotation.z = a + (sweep < 0 ? sweep * progress : 0);
      arc.geometry.setDrawRange(0, Math.max(1, Math.round(segments * progress)) * 6); arc.material.color.set(Pal.agent(rb.from)); arc.material.opacity = 0.22 * Math.sin(Math.PI * travel);
    }
    for (const id of members) {
      const pd = desks.pads[id], b = brains[id], sleep = cur.plan[id]?.act === 'sleep';
      const hk = T.padGlow && pd.left != null ? T.padGlow * (0.55 + 0.45 * pd.left / 100) * (sleep && !Motion.reduced ? 0.78 + 0.22 * Math.sin(t * 1.3 + b.idx) : 1) : 0;
      pd.halo.material.opacity = hk; pd.halo.visible = hk > 0.003;
    }
    redrawLids(t, dt, ef);
    // 彩纸
    confetti.update(dt);
    const clockDate = new Date();
    if (state?.hourOverride != null) { const minutes = Math.round(state.hourOverride * 60); clockDate.setHours(Math.floor(minutes / 60), minutes % 60, 0, 0); }
    room.tickClock(clockDate);

    if (step.themeDirty) { step.themeDirty = false; renderer.shadowMap.needsUpdate = true; }
    const camMoving = moveCam(t + heldFor, dt);
    talkSync();
    if (transfers.busy) transfers.frame(t, reduced);
    if (anyMove) labelsDirty = labelsDirty || members.some((id) => C[id].askObj.visible);
    return { anyMove, anyBusy, camMoving, fx: transfers.busy || mail.busy || t < fxUntil || confetti.active || (boardAnim >= 0 && boardAnim < BOARD_END) || errFlash > 0 || fading || quotaBusy || !!desks?.animating?.() || Math.abs(boardLit - litT) > 0.004 || camMoving };
  }
  function moveCam(t, dt) {
    const moving = !!camTrip;
    if (camTrip) {
      const f = camTrip, u = clamp((t - f.at) / f.duration, 0, 1), eased = Motion.ease.emphasized(u);
      const e = f.reduce ? Number(u >= 0.5) : f.redirect ? smooth01(u) : eased;
      const tangent = f.redirect && !f.reduce ? u * (1 - u) ** 2 * f.duration : 0;
      camPrev.copy(camTarget); const lastZoom = camZoom, lastFull = camFullK;
      camTarget.lerpVectors(f.start, camTo.t, e).addScaledVector(f.speed, tangent);
      camFullK = lerp(f.full, camKey === 'full' ? 1 : 0, e) + f.fullSpeed * tangent;
      camZoom = lerp(f.zoom, camTo.z, e) + f.zoomSpeed * tangent - (f.arc ? 0.14 * Math.sin(Math.PI * e) : 0);
      camSpeed.subVectors(camTarget, camPrev).multiplyScalar(1 / dt); zoomSpeed = (camZoom - lastZoom) / dt; fullSpeed = (camFullK - lastFull) / dt;
      if (f.reduce) canvas.style.opacity = String(1 - 0.28 * Math.sin(Math.PI * u));
      if (u === 1) { camTrip = null; canvas.style.opacity = ''; camSpeed.set(0, 0, 0); zoomSpeed = fullSpeed = 0; }
      applyCam(); labelsDirty = true; placeHint();
    }
    return moving;
  }
  // 议题板亮着的样子：板面、外圈光晕、照到墙上的光。ef、gf 是出错、完成时闪的那一下
  function lightBoard(ef = 0, gf = 0) {
    const tint = ef > 0.01 ? Pal.status('critical') : gf > 0.01 ? Pal.status('good') : null;
    room.boardMat.emissiveIntensity = lerp(T.boardEmOff, T.boardEm, boardLit) + ef * 0.4 + gf * 0.25;
    room.boardMat.emissive.set(tint ? Pal.mix('#ffffff', tint, Math.min(1, ef > 0.01 ? ef * 1.4 : gf * 0.9)) : '#ffffff');
    room.halo.material.opacity = T.glowI * boardLit + ef * 0.5 + gf * 0.35; room.halo.material.color.set(tint || T.glow); room.halo.visible = room.halo.material.opacity > 0.003;
    boardLight.intensity = T.boardLight * boardLit; boardLight.color.set(tint || T.glow);
  }
  // 吊灯：夜里熄掉，大家凑近时亮一点
  function setLamp() {
    const intensity = cur.board.mode === 'night' ? 0 : pendantLevel * (cur.roundBeat?.huddle && !Motion.reduced ? 1.12 : 1);
    desks.poolMat.opacity = intensity * (themeDark ? 0.59 : 0.204); desks.lampLight.intensity = intensity * (themeDark ? 7.36 : 2.64);
    desks.diffuser.emissiveIntensity = intensity * 1.65;
  }
  // 断开时每帧只做这些：换主题要跟上、指着谁谁脚下亮、镜头、议题板。人、灯、雨雪、秒表都停着
  function hold(t, dt) {
    const fresh = step.themeDirty; let busy = false;
    setLighting(hourOf(state), cur.board.mode === 'night', t, dt, fresh);   // 时间停着，慢慢过渡走不到头：换主题时天空和灯光一步到位
    if (fresh) { setLamp(); desks.setWarm(); lightBoard(); }
    for (const id of members) {
      const c = C[id], ring = c.hoverRing, on = (pinned || hover) === id ? .85 : 0; ring.position.set(c.root.position.x, c.root.position.y + .012, c.root.position.z); ring.scale.setScalar(c.radius * 4.2);
      ring.material.opacity = Motion.reduced ? on : damp(ring.material.opacity, on, 10, dt); ring.visible = ring.material.opacity > .01 && c.root.visible; if (Math.abs(ring.material.opacity - on) > .01) busy = true;
    }
    redrawBoard(clockNow()); if (room.liveRing.visible) room.liveRing.material.opacity = 1;
    if (step.themeDirty) { step.themeDirty = false; renderer.shadowMap.needsUpdate = true; busy = true; }
    const camMoving = moveCam(t + heldFor, dt); talkSync();
    return { anyMove: false, anyBusy: false, camMoving, fx: busy || camMoving };
  }
  // 灯光降一档：整幅画面的曝光一起降，颜色关系不变
  function tickHold(dt) {
    const on = holding ? 1 : 0; dimK = Motion.reduced ? on : damp(dimK, on, on ? 4 : 6, dt); if (Math.abs(dimK - on) < .004) dimK = on;
    renderer.toneMappingExposure = 1 - (1 - HOLD_EV) * dimK; if (wrap.hasAttribute('data-held') !== holding) wrap.toggleAttribute('data-held', holding);
    return dimK !== on;
  }
  const tmpV = new THREE.Vector3();
  function look(c, target, t) {
    if (!target || target === 'none' || target === 'audience') { c.lookAt2(0, target === 'audience' ? 0.08 : 0); return; }
    if (target === 'down') { c.lookAt2(0, -.3); return; }
    if (target === 'desk') { c.lookAt2(0, -0.18); return; }
    let x, z, up = 0.05;
    if (C[target] && C[target] !== c) { x = C[target].root.position.x; z = C[target].root.position.z; }
    else if (target === 'board') { x = BOARD.x; z = ROOM.z0; up = 0.35; }
    else if (target === 'shelf') { x = LADDER.x; z = LADDER.z; up = .45; }
    else if (target === 'book') { x = shelfBook.x; z = shelfBook.z; up = -.22; }
    else if (target === 'table') { x = layout.table.x; z = layout.table.z; }
    else if (target === 'user') { x = layout.userSeat.x; z = layout.userSeat.z; }
    else if (target === 'window') { x = ROOM.x0; z = c.root.position.z; up = 0.3; }
    else if (target === 'queue') { x = CORK.x; z = ROOM.z0; up = 0.25; }
    else if (target === 'plant') { c.lookAt2(0, -0.3); return; }
    else { c.lookAt2(0, 0); return; }
    const ang = angDiff(c.facing, Math.atan2(x - c.root.position.x, z - c.root.position.z));
    c.lookAt2(Math.sin(ang) * 0.9, Math.abs(ang) > 1.9 ? 0 : up);
  }
  // 小道具：拿回来的书、浇水壶（自己做的小网格，挂在小家伙身边）
  function tickVerifyBook(u) {
    const crew = cur.verifyCrew;
    const counts = binCounts;
    if (verifyStart == null || !crew?.length || Motion.reduced) {
      if (verifyBook) verifyBook.visible = false;
      return;
    }
    if (!verifyBook) {
      verifyBook = makeProp('book', 'verify'); verifyBook.scale.setScalar(1.45); room.group.add(verifyBook);
      const materials = new Set(); verifyBook.traverse((o) => { if (o.material) materials.add(o.material); });
      for (const mat of materials) room.own(mat);
    }
    const flight = Motion.dur.slow / 1000, handing = u >= VERIFY.hand && u < VERIFY.hand + flight, sorting = sortIndex >= 0 && u >= VERIFY.sort;
    const last = C[crew.at(-1)], first = C[crew[0]];
    const hand = (c) => ({ x: c.root.position.x + Math.sin(c.facing) * c.radius, y: c.root.position.y + c.height * .52, z: c.root.position.z + Math.cos(c.facing) * c.radius });
    const landing = room.sortBins[sortIndex];
    let from = shelfBook, to = shelfBook, k = 0;
    if (handing) { from = hand(first); k = (u - VERIFY.hand) / flight; }
    if (sorting) {
      const mid = VERIFY.sort + flight;
      if (u < mid) { to = hand(last); k = (u - VERIFY.sort) / flight; }
      else {
        from = hand(last); to = landing; k = clamp((u - mid) / flight, 0, 1);
      }
    }
    const e = Motion.ease.emphasized(k);
    verifyBook.visible = !sorting || u < VERIFY.cycle - Motion.dur.fast / 1000;
    verifyBook.position.set(lerp(from.x,to.x,e), lerp(from.y,to.y,e) + Math.sin(Math.PI * e) * .14, lerp(from.z,to.z,e));
    verifyBook.userData.open.visible = !handing && !sorting; verifyBook.userData.closed.visible = !verifyBook.userData.open.visible;
    verifyBook.rotation.set(verifyBook.userData.closed.visible ? -1.2 : .16, -.2, 0, 'YXZ');
    const glow = (u - VERIFY.sort - 2 * flight) * 1000 / Motion.dur.base;
    room.setSorted(counts, sortIndex, glow > 0 && glow < 1 ? Math.sin(Math.PI * glow) : 0);
  }
  function makeProp(kind, id) {
    const g = new THREE.Group();
    if (kind === 'book') {
      // 合着拿在手里；回到桌前摊开（两页微微翘起）
      const col = room.bookColors[hash(id) % room.bookColors.length], cm = new THREE.MeshStandardMaterial({ color: col, roughness: 0.7 }), pm = new THREE.MeshStandardMaterial({ color: '#FBF8F1', roughness: 0.9 });
      const closed = new THREE.Group();
      const cover = new THREE.Mesh(new RoundedBoxGeometry(0.17, 0.23, 0.04, 2, 0.008), cm);
      const pages = new THREE.Mesh(new THREE.BoxGeometry(0.155, 0.215, 0.03), pm); pages.position.x = 0.012;
      closed.add(cover, pages);
      const open = new THREE.Group();
      for (const s of [-1, 1]) { const half = new THREE.Group(); half.rotation.z = -s * 0.12; const c2 = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.008, 0.22), cm); c2.position.set(s * 0.082, 0, 0); const p2 = new THREE.Mesh(new THREE.BoxGeometry(0.15, 0.016, 0.205), pm); p2.position.set(s * 0.078, 0.011, 0); half.add(c2, p2); open.add(half); }
      g.add(closed, open); g.userData.closed = closed; g.userData.open = open;
    } else if (kind === 'letter') {
      // 拆开的信封，信纸抽出一半，封蜡是交代它的那位的颜色。一张平面贴在电脑顶盖上（信头朝外，对着坐着的人）
      const tex = canvasTex(256, 256, (c) => {
        const W = 256, lift = (b, y) => { c.shadowColor = 'rgba(40,28,16,0.35)'; c.shadowBlur = b; c.shadowOffsetY = y; }, line = 'rgba(70,56,40,0.30)';
        c.clearRect(0, 0, W, W); c.lineJoin = c.lineCap = 'round'; c.lineWidth = 2.5; c.strokeStyle = line;
        lift(8, 3); c.fillStyle = '#e4d9c6'; c.beginPath(); c.moveTo(26, 142); c.lineTo(128, 58); c.lineTo(230, 142); c.closePath(); c.fill();   // 掀开的封舌
        c.fillStyle = '#fffdf8'; roundRect(c, 48, 14, 160, 170, 5); c.fill(); lift(0, 0);
        c.strokeStyle = 'rgba(60,66,90,0.42)'; c.lineWidth = 6; for (const [y, w] of [[40, 70], [64, 118], [84, 108], [104, 122], [124, 64]]) { c.beginPath(); c.moveTo(66, y); c.lineTo(66 + w, y); c.stroke(); }
        lift(9, -2); c.fillStyle = '#f7efe1'; roundRect(c, 22, 136, 212, 112, 10); c.fill(); lift(0, 0);
        c.strokeStyle = line; c.lineWidth = 3; c.beginPath(); c.moveTo(30, 242); c.lineTo(112, 188); c.moveTo(226, 242); c.lineTo(144, 188); c.moveTo(24, 142); c.lineTo(128, 206); c.lineTo(232, 142); c.stroke();
        c.fillStyle = Pal.agent(id); c.beginPath(); c.arc(128, 206, 17, 0, TAU); c.fill(); c.fillStyle = 'rgba(255,255,255,0.35)'; c.beginPath(); c.arc(123, 200, 6, 0, TAU); c.fill();
      });
      const m = new THREE.Mesh(new THREE.PlaneGeometry(0.27, 0.27), new THREE.MeshStandardMaterial({ map: tex, transparent: true, roughness: 0.95, emissive: '#ffffff', emissiveMap: tex, emissiveIntensity: T.mailEm * 1.5, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }));
      m.rotation.z = Math.PI + 0.09; m.position.set(0.012, 0.185, 0.0142); m.userData.tex = tex; g.add(m);
    } else if (kind === 'note') {
      const paper = new THREE.Mesh(new RoundedBoxGeometry(.21,.19,.012,2,.005),
        new THREE.MeshStandardMaterial({color:T.mailPaper, roughness:.95}));
      g.add(paper);
    } else {
      const m = new THREE.MeshStandardMaterial({ color: T.dark ? '#B7C6E8' : '#9FC2D8', roughness: 0.45, metalness: 0.15 });
      const body = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.08, 0.13, 20), m); g.add(body);
      const spout = new THREE.Mesh(new THREE.CylinderGeometry(0.011, 0.016, 0.17, 10), m); spout.rotation.z = -1.0; spout.position.set(0.1, 0.03, 0); g.add(spout);
      const handle = new THREE.Mesh(new THREE.TorusGeometry(0.045, 0.01, 8, 18, Math.PI), m); handle.rotation.z = Math.PI / 2; handle.position.set(-0.075, 0.02, 0); g.add(handle);
      g.userData.drops = [0, 1, 2, 3].map((i) => { const d = new THREE.Mesh(new THREE.SphereGeometry(0.012, 8, 6), new THREE.MeshBasicMaterial({ color: '#8FD3FF', transparent: true })); g.add(d); d.userData.ph = i / 4; return d; });
    }
    g.traverse((o) => { if (o.isMesh) o.castShadow = false; });
    g.userData.kind = kind;
    return g;
  }
  function disposeProp(prop) {
    prop.removeFromParent();
    const owned = new Set();
    prop.traverse((o) => { if (o.isMesh) { owned.add(o.geometry); owned.add(o.material); } });
    for (const resource of owned) { if (prop.userData.kind === 'letter') resource.map?.dispose(); resource.dispose(); }
  }
  function updateProp(c, b, act, t, dt, searchTime) {
    const u = verifyStart == null ? 0 : (t - verifyStart) % VERIFY.cycle;
    const bookTime = act === 'browse' ? searchTime : act === 'fetch' ? u : Infinity;
    const fetching = !Motion.reduced && bookTime >= VERIFY.top && bookTime < VERIFY.hand;
    const lid = act === 'letter' && b.goal?.key === 'seat' ? desks.items[c.id].lid : null;
    const want = lid ? lid.rotation.x < -1.5 ? 'letter' : null : b.goalWant?.note ? 'note' : act === 'water' ? 'can' : (fetching || b.carry === 'book' || act === 'reading') ? 'book' : null;
    if ((c.prop && c.prop.userData.kind) !== want) {
      if (c.prop) { disposeProp(c.prop); c.prop = null; }
      if (want) { c.prop = makeProp(want, want === 'letter' && b.goalWant.from || c.id); c.prop.userData.at = t; scene.add(c.prop); }
    }
    if (!c.prop) return;
    if (want === 'letter') {   // 跟着顶盖走；桌子重排以后换到新的那台上
      if (c.prop.parent !== lid) lid.add(c.prop);
      const k = Motion.reduced ? 1 : clamp((t - c.prop.userData.at) * 1000 / Motion.dur.base, 0, 1); c.prop.scale.setScalar(k < 1 ? .6 + .4 * Motion.ease.snappy(k) : 1); c.prop.children[0].material.opacity = clamp(k * 2.5, 0, 1);
      return;
    }
    const p = c.prop, f = c.facing, h = c.height, r = c.radius;
    if (want === 'book') {
      const reading = act === 'reading' && !b.moving && b.goal && b.goal.key === 'seat';
      p.userData.open.visible = reading; p.userData.closed.visible = !reading;
      if (reading) {
        // 摊在自己桌上靠近身边的一侧
        const lap = desks.items[c.id].lap, f = lap.rotation.y;
        p.position.set(lap.position.x + Math.cos(f) * 0.36, DESK.h + 0.04, lap.position.z - Math.sin(f) * 0.36); p.rotation.set(0.1, f, 0, 'YXZ');
      } else {
        const fz = r * 0.92, y = c.root.position.y + h * 0.5 + (b.moving ? Math.abs(Math.sin(t * 9)) * 0.015 : 0);
        p.position.set(c.root.position.x + Math.sin(f) * fz, y, c.root.position.z + Math.cos(f) * fz);
        p.rotation.set(-0.2, f + 0.3, 0, 'YXZ');
      }
    } else if (want === 'note') {
      const hand = c.anchors?.handR;
      if (hand) hand.getWorldPosition(p.position);
      else p.position.set(c.root.position.x, c.root.position.y + h*.45, c.root.position.z);
      p.position.x += Math.sin(f) * (hand ? .055 : r*.95);
      p.position.z += Math.cos(f) * (hand ? .055 : r*.95);
      p.rotation.set(-.16, f, -.14, 'YXZ');
    } else {
      const tilt = b.moving ? 0 : -0.55 + Math.sin(t * 2) * 0.08;
      p.position.set(c.root.position.x + Math.sin(f) * r * 0.8 + Math.cos(f) * r * 0.55, c.root.position.y + h * 0.45, c.root.position.z + Math.cos(f) * r * 0.8 - Math.sin(f) * r * 0.55);
      p.rotation.set(0, f - Math.PI / 2, tilt, 'YXZ');
      for (const d of p.userData.drops) { const ph = (t * 1.6 + d.userData.ph) % 1; d.visible = !b.moving; d.position.set(0.19 + ph * 0.05, -0.02 - ph * 0.32, 0); d.material.opacity = 1 - ph; }
    }
  }
  /* ── 相机 ── */
  // 房间的真实外轮廓：地台的 8 个角 + 后墙、左墙顶上的角（前面和右边是切开的，那里没有墙顶）
  const SIL = (() => {
    const R = ROOM, sw = R.x1 - R.x0 + R.wallT + 0.06, sd = R.z1 - R.z0 + R.wallT + 0.06, cx = (R.x0 + R.x1) / 2 - R.wallT / 2, cz = (R.z0 + R.z1) / 2 - R.wallT / 2, pts = [];
    for (const x of [cx - sw / 2, cx + sw / 2]) for (const z of [cz - sd / 2, cz + sd / 2]) for (const y of [-R.slab, 0]) pts.push(new THREE.Vector3(x, y, z));
    for (const [x, z] of [[R.x0 - R.wallT, R.z0 - R.wallT], [R.x1, R.z0 - R.wallT], [R.x1, R.z0], [R.x0 - R.wallT, R.z1], [R.x0, R.z1]]) pts.push(new THREE.Vector3(x, R.wallH, z));
    return pts;
  })();
  const fitV = new THREE.Vector3();
  function extents() {
    const c0 = fitV.set(...CAM.full.target); let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
    for (const p of SIL) { const x = (p.x - c0.x) * camRight.x + (p.y - c0.y) * camRight.y + (p.z - c0.z) * camRight.z, y = (p.x - c0.x) * camUp.x + (p.y - c0.y) * camUp.y + (p.z - c0.z) * camUp.z; minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); }
    return { minX, maxX, minY, maxY, asp: (maxX - minX) / (maxY - minY) };
  }
  function fit() {
    const w = Math.max(1, wrap.clientWidth), h = Math.max(1, wrap.clientHeight), asp = w / h;
    renderer.setSize(w, h, false);
    if (composer && !resting) composer.setSize(w, h);
    labels.setSize(w, h);
    // 仰角：先试 31°；房间比画布宽得多（上下会空出大条）时，在 31°–elMax 之间二分找一个让房间宽高比贴近画布的角度
    let lo = VIEW.elMin, hi = VIEW.elMax, el = lo;
    setView(lo);
    if (extents().asp > asp) { setView(hi); if (extents().asp >= asp) el = hi; else { for (let i = 0; i < 14; i++) { const mid = (lo + hi) / 2; setView(mid); if (extents().asp > asp) lo = mid; else hi = mid; } el = (lo + hi) / 2; } }
    setView(el);
    // 全景：房间外框占画布约 90%（受限的那一边），四边留白居中
    const E = extents(), rw = (E.maxX - E.minX) / VIEW.fill / 2, rh = (E.maxY - E.minY) / VIEW.fill / 2;
    baseHalf = rw / rh > asp ? { w: rw, h: rw / asp } : { w: rh * asp, h: rh };
    baseHalf.cx = (E.maxX + E.minX) / 2; baseHalf.cy = (E.maxY + E.minY) / 2;
    room.dustPx.value = renderer.getPixelRatio();
    wrap.dataset.el = el.toFixed(1);
    frameCams();
    applyCam(); labelsDirty = true; placeHint();
  }
  // v4.5 只有两个镜头：全景（房间外轮廓居中，四周留白均匀）和圆桌特写（按画布比例和成员人数现算，屏幕平面坐标：camRight / camUp 上的投影）：
  //   圆桌特写：桌子、所有椅子（连同坐在上面的小家伙）居中，约 2.5 倍（人多了放不下就自动拉远）；议题板、充电垫、档案柜不被画框切成半截，
  //   尽量给底部留出 64px（演示字幕的位置）。
  let camReport = null;
  function frameCams() {
    if (!layout) return;
    const w = Math.max(1, wrap.clientWidth), h = Math.max(1, wrap.clientHeight), asp = w / h, cap = Math.min(0.2, 64 / h);
    const box = (pts) => { const b = { L: 1e9, R: -1e9, B: 1e9, T: -1e9 }; for (const [x, y, z] of pts) { const u = x * camRight.x + y * camRight.y + z * camRight.z, v = x * camUp.x + y * camUp.y + z * camUp.z; b.L = Math.min(b.L, u); b.R = Math.max(b.R, u); b.B = Math.min(b.B, v); b.T = Math.max(b.T, v); } return b; };
    const ring = (x, z, r, y0 = 0, y1 = 0) => { const o = []; for (let i = 0; i < 16; i++) { const a = i / 16 * TAU; o.push([x + Math.cos(a) * r, y0, z + Math.sin(a) * r], [x + Math.cos(a) * r, y1, z + Math.sin(a) * r]); } return o; };
    const cube = (x0, x1, y0, y1, z0, z1) => { const o = []; for (const x of [x0, x1]) for (const y of [y0, y1]) for (const z of [z0, z1]) o.push([x, y, z]); return o; };
    const board = box(cube(BOARD.x - BOARD.w / 2 - 0.06, BOARD.x + BOARD.w / 2 + 0.06, BOARD.y - BOARD.h / 2 - 0.12, BOARD.y + BOARD.h / 2 + 0.06, ROOM.z0, ROOM.z0 + 0.08));
    const table = layout.table, seats = [layout.userSeat, ...members.map((id) => layout.seat[id])];
    const deskB = [box([...ring(table.x, table.z, table.r + 0.03, 0, DESK.h), ...ring(table.x, table.z, 0.30, 2.74, 3.06)]),
      ...seats.map((s, i) => box(ring(s.x, s.z, rMax + 0.06, 0, i === 0 ? 0.50 : 1.30)))];
    const padB = members.map((id) => { const q = layout.pad[id]; return box(ring(q.x, q.z, q.r * 1.25)); });
    const arch = box(cube(ARCH.x - ARCH.w / 2, ARCH.x + ARCH.w / 2, 0, ARCH.h + 0.5, ARCH.z - ARCH.d / 2, ARCH.z + ARCH.d / 2));
    const union = (bs) => bs.reduce((u, b) => ({ L: Math.min(u.L, b.L), R: Math.max(u.R, b.R), B: Math.min(u.B, b.B), T: Math.max(u.T, b.T) }), { L: 1e9, R: -1e9, B: 1e9, T: -1e9 });
    // 主角框：四边留白，底部再让出字幕；画框按画布比例补齐（多出来的宽度 / 高度两边平分）
    // anchorLeft：画框比主角宽时多出来的宽度全放到右边（圆桌镜头这样就不会把左前方的充电垫拉进来）
    const frameFor = (keep, mx, my, anchorLeft) => { let hw = (keep.R - keep.L) / 2 + mx, hh = ((keep.T - keep.B) / 2 + my) / (1 - cap); if (hw < hh * asp) hw = hh * asp; else hh = hw / asp; return { cx: anchorLeft ? keep.L - mx + hw : (keep.L + keep.R) / 2, cy: (keep.B + keep.T) / 2 - hh * cap, hw, hh }; };
    const roomB = box(SIL.map((q) => [q.x, q.y, q.z]));
    const inF = (b, f) => b.L >= f.cx - f.hw - 1e-6 && b.R <= f.cx + f.hw + 1e-6 && b.T <= f.cy + f.hh + 1e-6 && b.B >= f.cy - f.hh - 1e-6;
    const cutF = (b, f) => b.R > f.cx - f.hw && b.L < f.cx + f.hw && b.T > f.cy - f.hh && b.B < f.cy + f.hh && !inF(b, f);
    // 找画框：在理想位置附近按 0.15 的网格平移、再试几档拉远（最多 1.5 倍），挑"没有任何物件被切成半截"里代价最小的那个。
    // 代价：主角离画框边（底边从字幕上沿算）不足 m 的部分按比例扣分（留白不够可以，但越少扣得越多）+ 挪动距离 + 拉远程度 + 露出房间外面的宽度。
    // 主角必须整个在画框里；只在画布尺寸或成员变化时算一次，约 1 毫秒
    const search = (f0, keep, objs, m, stageCenter = null) => {
      let best = f0, bs = Infinity;
      for (const k of [1, 1.08, 1.16, 1.25, 1.35, 1.5]) {
        const hw = f0.hw * k, hh = f0.hh * k;
        for (let i = -24; i <= 24; i++) for (let j = -24; j <= 24; j++) {
          const f = { cx: f0.cx + i * 0.15, cy: f0.cy + j * 0.15, hw, hh };
          const stageFrac = stageCenter == null ? 0.38 : 0.5 + (stageCenter - f.cx) / (2 * hw);
          if (!inF(keep, f) || Math.abs(stageFrac - 0.38) > 0.045) continue;
          const gap = Math.min(keep.L - (f.cx - hw), f.cx + hw - keep.R, f.cy + hh - keep.T, keep.B - (f.cy - hh + 2 * hh * cap));
          let c = Math.max(0, m - gap) * 40 + Math.hypot(i, j) * 0.15 + (k - 1) * 50 + (Math.max(0, roomB.L - (f.cx - hw)) + Math.max(0, f.cx + hw - roomB.R)) * 3;
          c += 80 * Math.abs(stageFrac - 0.38);
          if (c >= bs) continue;
          for (const o of objs) if (cutF(o, f)) { c += stageCenter == null ? 1000 : 4; if (c >= bs) break; }
          if (c < bs) { bs = c; best = f; }
        }
      }
      return best;
    };
    const shot = (f) => ({ target: [camRight.x * f.cx + camUp.x * f.cy, camRight.y * f.cx + camUp.y * f.cy, camRight.z * f.cx + camUp.z * f.cy], zoom: baseHalf.w / f.hw });
    deskB.forEach((b, i) => { b.name = i === 0 ? 'table' : i === 1 ? 'chair:user' : 'chair:' + members[i - 2]; }); padB.forEach((b, i) => { b.name = 'pad:' + members[i]; }); board.name = 'board'; arch.name = 'archive';
    const report = (f, objs) => ({ zoom: +(baseHalf.w / f.hw).toFixed(3), cut: objs.filter((b) => cutF(b, f)).map((b) => b.name), inside: objs.filter((b) => inF(b, f)).map((b) => b.name) });
    // v4.4 取景：按现在的布局重做。两个特写都是"主角必须整个在画里 + 在一串候选缩放 / 位置里挑代价最小的"，
    // 代价：别的家具（议题板、桌子、座椅、充电垫、档案柜）被画框切成半截 → 重罚；缩放偏离 2 倍 → 轻罚；露出房间外面 → 罚；底部留出字幕的位置。
    const roomOut = (f) => Math.max(0, roomB.L - (f.cx - f.hw)) + Math.max(0, f.cx + f.hw - roomB.R);
    const search2 = (zs, keep, c0, objs, m, st, ok) => {
      let best = null, bs = Infinity;
      for (const [z, zpen] of zs) {
        const hw = baseHalf.w / z, hh = hw / asp;
        for (let i = -18; i <= 18; i++) for (let j = -18; j <= 18; j++) {
          const f = { cx: c0.cx + i * 0.15, cy: c0.cy + j * 0.15, hw, hh };
          if (!inF(keep, f) || (ok && !ok(f))) continue;
          let c = zpen + Math.hypot(i, j) * 0.25 + roomOut(f) * 3;
          if (st) { const fr = 0.5 + (st.x - f.cx) / (2 * hw); if (fr < st.lo || fr > st.hi) continue; c += 40 * Math.abs(fr - st.mid); }
          const gap = Math.min(keep.L - (f.cx - hw), f.cx + hw - keep.R, f.cy + hh - keep.T, keep.B - (f.cy - hh + 2 * hh * cap));
          c += Math.max(0, m - gap) * 25;
          for (const [b, w, bonus] of objs) { if (cutF(b, f)) c += w; else if (bonus && inF(b, f)) c -= bonus; if (c >= bs) break; }
          if (c < bs) { bs = c; best = f; }
        }
      }
      return best;
    };
    // 吊灯（deskB[0] 里带着它）不算主角——它的灯线一直通到天花板；主角 = 桌子 + 所有椅子（连同坐在上面的小家伙）
    const tblB = box(ring(table.x, table.z, table.r + 0.03, 0, DESK.h)); tblB.name = 'table';
    const deskK = [tblB, ...deskB.slice(1)];
    const seatsKeep = union(deskK), mS = 0.2;
    // 圆桌特写（v4.5）：主角水平居中、垂直居中（给底部字幕留 cap）；理想 2.5 倍，放不下就拉远，不会更近；
    // 议题板：整块进画，或者画框上沿落在字的下面（只露板子下面一截，不切字），再不然整块不进
    const zS = []; for (let z = 2.9; z >= 1.3; z -= 0.04) zS.push([z, Math.abs(z - 2.5) * 28 + Math.max(0, z - 2.5) * 60]);
    const cS = { cx: (seatsKeep.L + seatsKeep.R) / 2, cy: (seatsKeep.B + seatsKeep.T) / 2 - (baseHalf.w / 2 / asp) * cap };
    const textLow = (board.B + board.T) / 2 - 0.62;
    const okS = (f) => seatsKeep.B - (f.cy - f.hh) >= 0.07 * 2 * f.hh && (inF(board, f) || f.cy + f.hh <= textLow || board.B >= f.cy + f.hh || board.T <= f.cy - f.hh || board.L >= f.cx + f.hw || board.R <= f.cx - f.hw);
    const fS = search2(zS, seatsKeep, cS, [[board, 0, 3], ...padB.map((b) => [b, 2, 0]), [arch, 2, 0]], mS, { x: (seatsKeep.L + seatsKeep.R) / 2, lo: 0.47, hi: 0.53, mid: 0.5 }, okS) || frameFor(seatsKeep, mS, 0.25, false);
    CAM.seats = shot(fS);
    camReport = { seats: report(fS, [...padB, arch, board, ...deskK]) };
    if (camKey !== 'full') {
      camTo = { t: new THREE.Vector3(...CAM[camKey].target), z: CAM[camKey].zoom };
      if (!camTrip) { camTarget.copy(camTo.t); camZoom = camTo.z; camFullK = 0; }
    }
  }
  function applyCam() {
    // 全景要把房间外框居中（偏移 cx / cy）；切到特写时这个偏移跟着镜头一起平滑过渡，不会先跳一下
    const k = 1 / camZoom, full = camFullK;
    const tgt = tmpV.copy(camTarget).addScaledVector(camRight, (baseHalf.cx || 0) * full).addScaledVector(camUp, (baseHalf.cy || 0) * full);
    cam.position.copy(tgt).addScaledVector(camDir, 40); cam.up.set(0, 1, 0); cam.lookAt(tgt);
    cam.left = -baseHalf.w * k; cam.right = baseHalf.w * k; cam.top = baseHalf.h * k; cam.bottom = -baseHalf.h * k; cam.updateProjectionMatrix();
    if (pointerPoint) { cam.updateMatrixWorld(); updateHover(pointerPoint); }
  }
  /* ── 交互：悬停 / 点击（不再有鼠标视差，房间不会跟着晃） ── */
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  let pointerPoint = null, pressedBoard;
  function pick(ev) {
    const r = canvas.getBoundingClientRect();
    ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, cam);
    let best = null, bd = 1e9;
    for (const id of members) {
      const c = C[id]; if (!c.root.visible) continue;
      const sph = new THREE.Sphere(new THREE.Vector3(c.root.position.x, c.root.position.y + c.height * 0.5, c.root.position.z), Math.max(c.radius, c.height * 0.55));
      const hit = ray.ray.intersectSphere(sph, new THREE.Vector3());
      if (hit) { const d = hit.distanceTo(ray.ray.origin); if (d < bd) { bd = d; best = id; } }
    }
    return { e: best, x: ev.clientX - r.left, y: ev.clientY - r.top, w: r.width, h: r.height };
  }
  function boardCardAt() {
    const hits = ray.intersectObject(room.boardMesh, false); if (!hits.length || !hits[0].uv) return { on: false };
    const u = hits[0].uv, px = u.x * 1536, py = (1 - u.y) * 864;
    const h = boardHits.find((b) => px >= b.x && px <= b.x + b.w && py >= b.y && py <= b.y + b.h);
    return { on: true, id: h?.id, more: !!h?.more, record:h?.record };
  }
  // 指着的是哪个物件：议题板看屏幕本身，其余看命中盒；桌子、小家伙挡在前面时不算（取离镜头最近的一个）
  const hitV = new THREE.Vector3(), padBox = new THREE.Box3(), deskBox = new THREE.Box3();
  function hotAt() {
    let best = null, bd = 1e9;
    const near = (box, key, anchor) => { const p = ray.ray.intersectBox(box, hitV); if (!p) return; const d = p.distanceTo(ray.ray.origin); if (d < bd) { bd = d; best = key ? { key, anchor } : null; } };
    const hb = ray.intersectObject(room.boardMesh, false); if (hb.length) { bd = hb[0].distance; best = { key: 'board' }; }
    for (const key in room.hot) if (key !== 'board' && spots[key] && !room.hot[key].off) for (const box of room.hot[key].boxes) near(box, key, null);
    if (layout) {
      for (const id of members) { const P = layout.pad[id]; padBox.min.set(P.x - P.r - 0.02, 0, P.z - P.r - 0.02); padBox.max.set(P.x + P.r + 0.02, 0.07, P.z + P.r + 0.02); const before = best; near(padBox, 'pads', null); if (best !== before && best) best.pad = id; }
      const { x, z, r } = layout.table;
      deskBox.min.set(x - r, 0, z - r); deskBox.max.set(x + r, DESK.h, z + r); near(deskBox, null);
    }
    return best;
  }
  function placeTip() {
    if (tip.hidden) return;
    const c = C[pinned || hover]; if (!c) return;
    const v = hintV.copy(c.root.position); v.y += c.height * 0.76; v.project(cam);
    const w = wrap.clientWidth, h = wrap.clientHeight, x = (1 + v.x) * w / 2, y = (1 - v.y) * h / 2;
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    tip.style.left = clamp(x + 18 + tw <= w - 8 ? x + 18 : x - tw - 18, 8, Math.max(8, w - tw - 8)) + 'px';
    tip.style.top = clamp(y - th - 8, 8, Math.max(8, h - th - 8)) + 'px';
  }
  function refreshTip() {
    const id = pinned || hover, c = C[id];
    if (!c?.root.visible) { tip.hidden = true; return; }
    const plan = c.plan || cur.plan[id] || {}, info = state?.engines?.[id] || {};
    const head = tip.firstElementChild, sp = tr('studio.critter.species.' + Mem.species(id));
    head.children[0].style.background = Pal.agent(id); head.children[1].textContent = Mem.name(id);
    head.children[2].textContent = sp.startsWith('studio.') ? '' : sp;
    tip.children[1].textContent = [...(plan.activity ? [tr('studio.card.' + plan.activity), plan.detail] : [plan.tag || info.say || tr('studio.act.idle')]), plan.quiet].filter(Boolean).join(' · ');
    tip.lastElementChild.textContent = info.model || ''; tip.lastElementChild.hidden = !info.model;
    tip.hidden = false; placeTip();
  }
  function pinActor(id) {
    const previous = pinned;
    if (previous && C[previous]) C[previous].actorButton.setAttribute('aria-pressed', 'false');
    pinned = id;
    if (id) {
      C[id].actorButton.setAttribute('aria-pressed', 'true');
      if (cur.board.mode === 'idle' && cur.plan[id]?.act === 'idle') C[id].poke();
      hideHint();
    }
    if (id || previous) opts.onActor?.(id);
    refreshTip(); kick();
  }
  function updateHover(ev) {
    const p = pick(ev); if (hover !== p.e) { hover = p.e; refreshTip(); }
    let cursor = p.e ? 'pointer' : '';
    if (!p.e) {
      const m = mailAt(), h = m ? null : hotAt();
      const bc = h?.key === 'board' ? boardCardAt() : null;
      boardHover = bc?.more || bc?.id || null;
      if (m) { showMailHint(m, false); cursor = 'pointer'; }
      else if (h) {
        showHint(h.key, h.anchor, false, h.pad);
        if (h.key === 'board' ? (boardHover && bc.record !== false) || (boardModel().mode !== 'cards' && cur.focus && (!isTopic(cur.focus) || canOpen(cur.focus))) : h.key === 'late' ? canOpen(lateList[0]?.job) : ACTION[h.key]) cursor = 'pointer';
      } else hideHint();
    } else { if (boardHover) boardHover = null; hideHint(); }
    canvas.style.cursor = cursor;
  }
  canvas.addEventListener('pointermove', (ev) => {
    lastInput = simT + heldFor;
    pointerPoint = { clientX:ev.clientX, clientY:ev.clientY };
    updateHover(pointerPoint);
    // 空闲时小家伙的眼睛跟着鼠标（只有眼睛，房间不动）
    for (const id of members) { const c = C[id]; if (c.state === 'idle' || c.state === 'wait') { const sp = new THREE.Vector3(c.root.position.x, c.root.position.y + c.height * 0.6, c.root.position.z).project(cam); c.lookAt2((ndc.x - sp.x) * 1.4, (ndc.y - sp.y) * 1.4); } }
    kick();
  });
  canvas.addEventListener('pointerleave', () => { pointerPoint = null; hover = null; refreshTip(); boardHover = null; canvas.style.cursor = ''; hideHint(); kick(); });
  function boardTarget(card) {
    if (card.more) return boardPage;
    if (card.record === false) return null;
    return card.id || (boardModel().mode === 'cards' ? null : cur.focus);
  }
  canvas.addEventListener('pointerdown', ev => {
    pressedBoard = !pick(ev).e && !mailAt() && hotAt()?.key === 'board' ? boardTarget(boardCardAt()) : null;
  });
  canvas.addEventListener('pointercancel', () => { pressedBoard = undefined; });
  canvas.addEventListener('click', (ev) => {
    const down = pressedBoard, p = pick(ev);
    pressedBoard = undefined;
    if (down != null && (p.e || mailAt() || hotAt()?.key !== 'board')) return;
    if (p.e) { pinActor(p.e); return; }
    hover = null; pinActor(null);
    const mk = mailAt(); if (mk && opts.onOpen) { opts.onOpen(mk.id); return; }
    const h = hotAt();
    if (h?.key === 'board') {
      const card = boardCardAt();
      if (down === undefined || down === boardTarget(card)) activateBoard(card);
      return;
    }
    if (h && ACTION[h.key]) { ACTION[h.key](); return; }
    // 触屏没有悬停：点一下物件，它的小标签亮 2.4 秒
    if (h && (h.pad || ev.pointerType && ev.pointerType !== 'mouse')) { showHint(h.key, h.anchor, false, h.pad); clearTimeout(hintTimer); hintTimer = setTimeout(hideHint, 2400); }
  });
  const onKey = (ev) => {
    if (!host.isConnected || ev.target.closest('input,textarea,select,[contenteditable]')) return;
    const camera = cameraKey(ev, host);
    if (ev.key === 'Escape' && (pinned || hover)) { hover = null; pinActor(null); }
    else if (camera) api.setCamera(camera);
    else if (ev.key === ' ' && !ev.target.closest('button') && host.contains(document.activeElement || document.body) && document.activeElement !== document.body) { ev.preventDefault(); api.pause(!paused); }
  };
  addEventListener('keydown', onKey);
  /* ── 循环：有人走动、飞信、移镜头时约 60 帧；在写、有小动作、刚动过鼠标时 30 帧；只剩呼吸时 15 帧；看不见时停 ── */
  let raf = 0, lastFrame = 0, visible = true, last = performance.now(), lastAct = { anyMove: false, anyBusy: false, fx: true }, moveSince = -1, stillSince = 0;
  let watchingTransfers = !document.hidden && !paused;
  function syncTransferVisibility() {
    const watching = !document.hidden && visible && !paused;
    if (watching && !watchingTransfers) {
      transfers.resume(Date.now() / 1000); flowSeq = -1; last = performance.now();
    }
    watchingTransfers = watching;
  }
  const io = new IntersectionObserver((ents) => {
    visible = ents.some((e) => e.isIntersecting); syncTransferVisibility(); restLater(); if (visible) kick();
  }, { threshold: 0.01 });
  io.observe(wrap);
  // 改大小会清空画布：当场补画一帧，拖窗口、从节奏轨道回来时都不会闪一下空白。被藏起来（大小为零）时什么都不动，最后一帧留着
  const ro = new ResizeObserver(() => {
    if (!wrap.clientWidth || !wrap.clientHeight) return;
    fit(); if (!warming && !document.hidden) { render(true); lastFrame = performance.now(); } kick();
  }); ro.observe(wrap);
  const onVis = () => { syncTransferVisibility(); restLater(); if (!document.hidden) kick(); }; document.addEventListener('visibilitychange', onVis);
  // 看不见满 30 秒，把后期用的几张大图还给显卡（画布上最后那一帧还在）；回来画第一帧之前先恢复大小
  function restLater() {
    clearTimeout(restTimer);
    if (!composer || resting || visible && !document.hidden) return;
    restTimer = setTimeout(() => { if (!warming && !destroyed) { resting = true; composer.setSize(1, 1); renderer.getContext().flush(); } }, REST_AFTER);
  }
  function wakeBuffers() {
    if (!resting) return;
    resting = false; composer.setSize(Math.max(1, wrap.clientWidth), Math.max(1, wrap.clientHeight)); restLater();
  }
  // warming：着色器还在后台编译时先不开循环（编好后 warmed() 画第一帧并淡入）
  let warming = true, destroyed = false;
  let reducedWake = 0;
  function kick() {
    clearTimeout(reducedWake);
    if (!raf && !paused && !warming && visible && !document.hidden) raf = requestAnimationFrame(frame);
  }
  function frame(now) {
    raf = 0;
    if (paused || !visible || document.hidden) return;
    const focused = document.hasFocus();
    const fast = lastAct.anyMove || lastAct.fx || simT + heldFor - lastInput < 0.5;
    const lively = lastAct.anyBusy || simT + heldFor - lastInput < 10 || members.some((id) => C[id]?.idleAct || C[id]?.shot);
    const rest = 1000 / (Motion.reduced || !focused ? 15 : fast ? 66 : lively ? 30 : 15) - 2 - (now - lastFrame);   // 66：60、75 赫兹的屏幕每帧都画，更快的屏幕隔几帧画一次
    if (rest > 8) { reducedWake = setTimeout(kick, rest - 4); return; }   // 还早：睡到快到点再等下一帧，不跟着屏幕每秒空转 240 次
    if (rest > 0) { raf = requestAnimationFrame(frame); return; }
    const gap = now - last, dt = Math.min(0.1, Math.max(0.0005, gap / 1000)); last = now; lastFrame = now; lag += (Math.min(gap, 300) - lag) * .08;
    const held = isHeld(); if (held || holding) { t0 += gap; heldFor += dt; }
    if (holding !== held) { holding = held; boardSig = boardKey = ''; }
    const t = (now - t0) / 1000;
    pollState(now);
    lastAct = held ? hold(t, dt) : step(t, dt, Date.now());
    if (tickHold(dt)) lastAct.fx = true;
    // 走动时环境光遮蔽降到半分辨率，停下来 0.8 秒后恢复
    if (focused) {
      if (lastAct.anyMove) { if (moveSince < 0) moveSince = t; if (t - moveSince > Motion.dur.base / 1000) setAoScale(.5); stillSince = t; }
      else { moveSince = -1; if (t - stillSince > (Motion.dur.deliberate + Motion.dur.base) / 1000) setAoScale(1); }
    }
    render();
    if (held && !lastAct.fx && simT + heldFor - lastInput > .5) return;   // 停稳以后一帧也不画，连上、动了鼠标、换了主题再醒
    // 减动效静态帧由交互或状态推送唤醒，秒针与无推送的概念页按时钟轮询。
    if (Motion.reduced && !lastAct.anyMove && !lastAct.fx) reducedWake = setTimeout(kick, 1000 - Date.now() % 1000);
    else raf = requestAnimationFrame(frame);
  }
  // 等编译完成：和 renderer.compileAsync 一样逐个问着色器好了没有，但编译期间有材质被释放（演示一开场就换成员、换主题）时直接跳过，不会抛错。
  // 要等哪几份当场记下：画面还在走的时候，材质下一帧就换回原来那一份了
  function compileQuiet(sc, lightsFrom) {
    const left = new Set(); for (const m of renderer.compile(sc, cam, lightsFrom)) for (const p of renderer.properties.get(m).programs?.values() || []) left.add(p);
    return new Promise((done) => { const check = () => { if (destroyed) { done(); return; } for (const p of left) if (!p.program || p.isReady()) left.delete(p); if (!left.size) done(); else setTimeout(check, 16); }; check(); });
  }
  const listOf = (list) => ({ traverse: (fn) => list.forEach(fn), traverseVisible() {} });   // 只编这几件，灯照场景里的算
  // 遮蔽那一步用同一种法线材质把全场再画一遍：普通、实例、带色实例、会变形的各要一份着色器
  function normals() {
    const kinds = new Map();
    if (gtao) scene.traverse((o) => { if (o.isMesh) { const g = o.geometry, m = g.morphAttributes, k = [!!o.isInstancedMesh, !!o.instanceColor, !!o.isSkinnedMesh, !!g.attributes.normal, (m.position || m.normal || m.color || []).length, !!m.normal].join(); if (!kinds.has(k)) kinds.set(k, Object.create(o, { material: { value: gtao.normalMaterial } })); } });
    return [...kinds.values()];
  }
  // 聚光灯亮着和熄着，场景里的灯差一盏，受光的材质要用两套着色器。临时现编会把画面停住（显卡没有缓存时停 6 秒），
  // 所以换过去之前先在后台编好：没编好就先不开灯（光柱和地上的光圈不等它）、不撤灯
  let sets = [0, 0];   // [熄着, 亮着]：0 没编过 · 1 正在编 · 2 好了
  // 换成员、换主题、显卡重置之后材质是新的：正用着的那一套随下一帧编，另一套要重新准备（亮度到 0、还没撤掉的那一刻，两套都要）
  function freshSets() { const lit = desks?.hostFx.visible; sets = [lit ? 0 : 2, lit && desks.hl.level > .003 ? 2 : 0]; }
  function shadersFor(on) {
    if (warming) return true;   // 开场那一套由下面的预编译管
    if (sets[on]) return sets[on] === 2;
    sets[on] = 1;
    const mine = sets, fx = desks.hostFx, was = fx.visible, prev = renderer.getRenderTarget(), lit = normals(); let job;
    scene.traverse((o) => { if ([o.material].flat().some((m) => m?.isMeshStandardMaterial || m?.isMeshLambertMaterial || m?.isMeshPhongMaterial)) lit.push(o); });
    fx.visible = !!on;
    try {
      if (composer) renderer.setRenderTarget(composer.readBuffer);
      job = compileQuiet(listOf(lit), scene);
    } catch (e) { /* 编不了就照旧，换过去那一帧再编 */ }
    renderer.setRenderTarget(prev); fx.visible = was;
    Promise.race([job, new Promise((r) => setTimeout(r, 12000))]).then(() => { mine[on] = 2; if (!destroyed) kick(); });
    return false;
  }
  let frames = 0, aoFrame = 0;
  function render(forceAO) {
    wakeBuffers();
    scene.updateMatrixWorld(true);
    if (gtao) {
      // 移镜与分辨率变化立即重建屏幕空间法线。固定全景里八席轮走时，相邻两帧共用半分辨率遮蔽。
      const geometryChanged = lastAct.anyMove || lastAct.fx;
      const every = !document.hasFocus() ? 4 : geometryChanged ? members.length >= 6 && camKey === 'full' ? 2 : 1 : 3;
      gtao.reuse = !forceAO && !aoDirty && !lastAct.camMoving && aoFrame % every !== 0;
      aoDirty = false; aoFrame++;
    }
    if (composer) {
      composer.render();
      // 图标层：不经过后期，直接叠在最上面
      if (members.some(id => C[id].root.visible && C[id].fx?.children.some(sprite => sprite.visible))) {
        cam.layers.set(FX_LAYER); renderer.autoClear = false; renderer.render(scene, cam); renderer.autoClear = true; cam.layers.set(0);
      }
    } else { cam.layers.enable(FX_LAYER); renderer.render(scene, cam); }
    // CSS2D 只管"需要你"气泡：有变化、或者有气泡亮着时隔几帧对一次位置；平时不遍历场景
    const layoutLabels = labelsDirty || (frames % 15 === 0 && askOn());
    if (layoutLabels) { labels.render(scene, cam); labelsDirty = false; }
    if (talk.active || transfers.hasBadge || (layoutLabels && askOn())) talkFrame();
    placeTip();
    if (visible && !document.hidden && drawnMarkIds.length) {
      transfers.boardShown(drawnMarkIds); drawnMarkIds = [];
    }
    if (visible && !document.hidden && !paused) confirmFeedbackFrame(simT);
    frames++; window.__studioFrames = frames;
  }
  const askOn = () => members.some((id) => C[id].askObj.visible);
  /* ── 对话线：计划里的「谁对谁说话」→ 头顶之间的虚线弧；每个人头顶一句短状态 ── */
  const tkV = new THREE.Vector3(), tkAt = new Map();
  const tkOk = (id) => id === 'user' || id === 'system' || !!C[id]?.root.visible;
  const tkColor = (id) => id === 'user' || id === 'system' ? (T.dark ? '#c9ced9' : '#6b7080') : Pal.agent(id);
  function transferHeading(id) {
    if (id === 'system') return Math.PI;
    const s = id === 'user' ? layout.userSeat : layout.seat[id];
    return s.theta + Math.min(.72, Math.PI / (layout.ids.length + 1));
  }
  function transferAnchor(id, head, launch) {
    if (!layout) return null;
    if (id === 'system') return new THREE.Vector3(BOARD.x, BOARD.y + (head ? .45 : 0), room.boardMesh.position.z + .16);
    const s = id === 'user' ? layout.userSeat : layout.seat[id];
    if (!s || (id === 'antigravity' && cur.ag?.offline)) return null;
    if (head) {
      const c = C[id];
      if (!c) return new THREE.Vector3(s.x, 1.06, s.z);
      if (!c.root.visible) return null;
      return c.root.position.clone().add(new THREE.Vector3(0, c.topY + (c.cur?.y || 0) * c.s + .28, 0));
    }
    // 贴桌沿在两台笔记本之间收发；纸页沿桌子的半径展开，避开开合中的屏幕。
    const r = layout.table.r - .18, yaw = transferHeading(id);
    return new THREE.Vector3(layout.table.x + r * Math.sin(yaw), DESK.h + (launch ? .16 : .042), layout.table.z + r * Math.cos(yaw));
  }
  const transfers = createPaperTransfers(scene, { anchor:transferAnchor, color:tkColor,
    getHistory:() => demo ? null : LIVE_FLOW_SEEN, isDemo:() => demo,
    table:() => ({ ...layout.table, h:DESK.h, rug:layout.rug, rugTop:RUG_TOP }),
    heading:transferHeading,
    shake(id,t) { if (brains[id]) brains[id].flowShake = t; } });
  let flowSeq = -1, flowOwners = '', flowLayout, tkPlan, tkVisible = -1, tkVersion = '', tkSignature = '';
  function resetTransfers() { transfers.clear(); flowSeq = -1; for (const id of members) delete brains[id].flowShake; }
  function talkSync() {
    if (cur === tkPlan && !tkSignature) return;
    const mode = cur.board.mode, visible = members.reduce((bits,id,i) => bits | (Number(tkOk(id)) << i),0);
    const version = themeName + '|' + palVer + '|' + langVer;
    if (cur === tkPlan && visible === tkVisible && version === tkVersion) return;
    tkPlan = cur; tkVisible = visible; tkVersion = version;
    if (mode === 'night' || !cur.links?.length && !Object.keys(cur.says || {}).length) {
      if (tkSignature) { tkSignature = ''; talk.clear(); }
      return;
    }
    const rehearsal = !!state?.demoKey && !state.live;
    const ended = mode === 'done' || mode === 'error', says = Object.entries(cur.says || {}).filter(([id, s]) => tkOk(id) && (!ended || s.guest));
    const sig = JSON.stringify([cur.links,says,visible,members,version,rehearsal]);
    if (sig === tkSignature) return;
    tkSignature = sig;
    const ls = [], tags = [];
    for (const l of cur.links || []) if (tkOk(l.from) && tkOk(l.to)) {
      const swap = l.both && l.from > l.to, from = swap ? l.to : l.from, to = swap ? l.from : l.to;
      ls.push({ key:from + (l.both ? '|' : '>') + to, from, to, both:!!l.both, c1:tkColor(from), c2:tkColor(to), rehearsal });
    }
    for (const [id, s] of says) {
      tags.push({id, text:s.text || tr('studio.talk.' + s.key, s.vars), kind:s.kind, prio:s.prio});
    }
    talk.sync(ls, tags);
  }
  function talkFrame() {
    const w = wrap.clientWidth, h = wrap.clientHeight; tkAt.clear();
    const proj = (x, y, z) => { tkV.set(x, y, z).project(cam); return [(tkV.x + 1) / 2 * w, (1 - tkV.y) / 2 * h]; };
    const unit = w * cam.zoom / (cam.right - cam.left);
    const at = (id) => {
      if (tkAt.has(id)) return tkAt.get(id);
      let r = null;
      if (id === 'user' && layout) { const p = proj(layout.userSeat.x, 0.8, layout.userSeat.z); r = { nx: p[0], ny: p[1], cx: p[0], cy: p[1], color: tkColor(id) }; }
      else if (id === 'system') { const p = proj(BOARD.x, BOARD.y, ROOM.z0 + .29); r = { nx:p[0], ny:p[1], cx:p[0], cy:p[1], color:tkColor(id) }; }
      else if (C[id] && C[id].root.visible) {
        const c = C[id], p = c.root.position, top = p.y + c.topY, n = proj(p.x, top + 0.05, p.z);
        const radius = c.radius * unit, over = c.forceCrown ? proj(p.x, top + .13, p.z) : n;   // 标签让开皇冠
        r = { nx:n[0], ny:n[1], tx:over[0], ty:over[1], cx:n[0], cy:n[1] - radius*.22, radius, color:Pal.agent(id) };
      }
      tkAt.set(id, r); return r;
    };
    // 议题板上的字不能被虚线盖住：把板子投到屏幕上，弧线遇到它就压低
    const bz = ROOM.z0 + 0.1, bx0 = BOARD.x - BOARD.w / 2, bx1 = BOARD.x + BOARD.w / 2, by0 = BOARD.y - BOARD.h / 2, by1 = BOARD.y + BOARD.h / 2;
    const bp = [proj(bx0, by0, bz), proj(bx1, by0, bz), proj(bx0, by1, bz), proj(bx1, by1, bz)];
    const lo = bp[0][0] < bp[1][0] ? [bp[0], bp[1]] : [bp[1], bp[0]];   // 板子的下沿（屏幕上是一条斜线）：弧线不能高过它
    const avoid = [{ x0: lo[0][0], x1: lo[1][0], y0: lo[0][1], y1: lo[1][1] }];
    const scale = clamp(Math.abs(proj(0, 1, 0)[1] - proj(0, 0, 0)[1]) / (w * 0.06), 0.6, 2.4);   // 全景 ≈ 1，特写按缩放等比
    const lamp = layout.table, base = proj(lamp.x,2.73,lamp.z), cap = proj(lamp.x,3.06,lamp.z);   // 吊灯（v4.10.8 挂高以后的位置）
    const obstacles = [{x0:base[0]-.31*unit,x1:base[0]+.31*unit,y0:cap[1],y1:base[1]+.3*unit*Math.sin(camEl)}];
    const results = [];
    for (const id of members) {
      const c = C[id], a = at(id);
      if (!a) continue;
      const p = c.root.position, chin = proj(p.x,p.y+(c.cur?.y || 0)*c.s+c.height*.38,p.z);
      obstacles.push({id,x0:a.nx-a.radius,x1:a.nx+a.radius,y0:a.ny-a.radius*.22,y1:chin[1]+a.radius*.38});
      if (!c.askEl.hidden) results.push(c);
    }
    for (const c of results) {
      const el = c.askEl, rect = el.getBoundingClientRect(), anchor = c.askObj.position;
      const [x,y] = proj(anchor.x,anchor.y,anchor.z), width = rect.width, height = rect.height;
      const pos = labelPosition({cx:x,cy:y-6}, width,height,obstacles,w,h,c.resultSlot,0,true);
      if (pos) {
        c.resultSlot = pos.index;
        el.style.translate = `${(pos.x-x).toFixed(1)}px ${(pos.y-y+12+height/2).toFixed(1)}px`;
        el.style.setProperty('--tip-pin', clamp(width/2+x-pos.x,10,width-10) + 'px');
      } else {
        el.style.translate = ''; el.style.removeProperty('--tip-pin'); c.resultSlot = null;
        obstacles.push({x0:x-width/2,x1:x+width/2,y0:y-height-12,y1:y});
      }
    }
    const marks = transfers.badges().map(m => ({...m,text:tr(m.key)}));
    talk.frame(simT, { at, ids: members, demo, reduced: Motion.reduced, avoid, obstacles, marks, w, h, scale,
      inFlight:transfers.inFlight, onBadgeLayout:transfers.onBadgeLayout });
  }
  /* ── 配色 / 语言变化：实时换色、换字 ── */
  function recolor() {
    palVer++; themeDark = !!T.dark;
    for (const id of members) { const c = C[id]; if (c.setColor) { try { c.setColor(Pal.agent(id)); } catch (e) {} } }
    redrawDesks(); room.qSig = ''; boardSig = ''; directSeq = -1;
    kick();
  }
  function redrawText() {
    if (destroyed) return;
    langVer++; redrawDesks(); boardSig = ''; directSeq = -1; talk.el.style.setProperty('--tk-font', stack());
    sr.setAttribute('aria-label', tr('studio.aria.scene')); whoList.dataset.sig = '';
    for (const k in spots) spots[k].title = spots[k].sub = spots[k].desc = null;
    if (demo && demoIdx >= 0 && opts.onDemo) opts.onDemo(demoLabel(demoIdx), demoIdx, DEMO.length);
    kick();
  }
  const offPal = window.Palette && window.Palette.onChange ? window.Palette.onChange(recolor) : null;
  const offLang = window.I18N && window.I18N.onChange ? window.I18N.onChange(() => { if (curLang() === 'ko') ensureKoFont(redrawText); redrawText(); }) : null;
  const offMem = window.Members && window.Members.onChange ? window.Members.onChange(() => { kick(); }) : null;
  // 字体加载完字宽会变：换行的缓存一起清掉
  const onFonts = () => { wrapMemo.clear(); boardSig = ''; boardKey = ''; redrawDesks(); talk.measure(); kick(); };
  const onKoReady = () => { if (!destroyed) { wrapMemo.clear(); boardSig = ''; boardKey = ''; lidVer++; talk.measure(); kick(); } };
  koRedraw = onKoReady;
  if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener('loadingdone', onFonts);
  /* ── 自检：枚举所有站位两两之间的路线，断言没有一段穿过家具或墙 ── */
  function navTest() {
    const S = allSpots(), R = rMax, res = { pairs: 0, fails: [], blocked: [], minClear: Infinity, spots: S.length, r: R, ms: 0 };
    const t1 = performance.now();
    for (const s of S) { const c = nav.clear(s.x, s.z, nav.chairs.filter((chair) => chair.id !== s.owner)); if (c < R - 1e-4) res.blocked.push({ key: s.key, clear: +c.toFixed(3) }); }
    const routes = [];
    for (const a of S) for (const b of S) {
      if (a === b) continue; res.pairs++;
      const owners = [a.owner, b.owner].filter(Boolean), chairs = nav.chairs.filter((c) => !owners.includes(c.id));
      const P = nav.plan(a.x, a.z, b.x, b.z, R, null, owners);
      if (!P) { res.fails.push({ a: a.key, b: b.key, why: 'no-path' }); continue; }
      if (Math.hypot(P.xs[P.n - 1] - b.x, P.zs[P.n - 1] - b.z) > .001) res.fails.push({ a: a.key, b: b.key, why: 'displaced' });
      routes.push(P);
      for (let i = 0; i < P.n; i++) { const c = nav.clear(P.xs[i], P.zs[i], chairs); if (c < res.minClear) res.minClear = c; if (c < R - 1e-4) { res.fails.push({ a: a.key, b: b.key, why: 'clip', x: +P.xs[i].toFixed(2), z: +P.zs[i].toFixed(2), clear: +c.toFixed(3) }); break; } }
    }
    res.ms = Math.round(performance.now() - t1); res.minClear = +res.minClear.toFixed(3); res.ok = !res.fails.length && !res.blocked.length;
    res._routes = routes;
    return res;
  }
  let dbg = null;
  function navDebug(on) {
    if (dbg) { scene.remove(dbg.grid, dbg.lines); dbg.grid.material.map.dispose(); dbg.grid.material.dispose(); dbg.lines.material.dispose(); dbg.grid.geometry.dispose(); dbg.lines.geometry.dispose(); dbg.panel.remove(); dbg = null; }
    if (!on) { kick(); return null; }
    const res = navTest();
    const tex = canvasTex(nav.nx, nav.nz, (g) => { for (let j = 0; j < nav.nz; j++) for (let i = 0; i < nav.nx; i++) if (nav.base[j * nav.nx + i]) { g.fillStyle = 'rgba(216,67,47,0.42)'; g.fillRect(i, j, 1, 1); } });
    tex.magFilter = THREE.NearestFilter;
    const grid = new THREE.Mesh(new THREE.PlaneGeometry(ROOM.x1 - ROOM.x0, ROOM.z1 - ROOM.z0), new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, toneMapped: false }));
    grid.rotation.x = -Math.PI / 2; grid.position.set((ROOM.x0 + ROOM.x1) / 2, 0.03, (ROOM.z0 + ROOM.z1) / 2); grid.userData.fx = true; scene.add(grid);
    const pts = [];
    for (const P of res._routes) for (let i = 1; i < P.n; i += 1) pts.push(P.xs[i - 1], 0.05, P.zs[i - 1], P.xs[i], 0.05, P.zs[i]);
    const lg = new THREE.BufferGeometry(); lg.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    const lines = new THREE.LineSegments(lg, new THREE.LineBasicMaterial({ color: '#2F6FE0', transparent: true, opacity: 0.18, toneMapped: false })); lines.userData.fx = true; scene.add(lines);
    const panel = document.createElement('div'); panel.className = 'hall3d-navdbg';
    panel.textContent = `导航自检 ${res.ok ? '通过 ✓' : '有问题 ✗'}\n站位 ${res.spots} 个 · 路线 ${res.pairs} 条 · 用时 ${res.ms} ms\n小家伙半径 ${res.r.toFixed(2)} 米 · 路线离家具最近 ${res.minClear} 米\n` + (res.blocked.length ? `站位被挡：${res.blocked.map((b) => b.key).join(', ')}\n` : '') + (res.fails.length ? `失败 ${res.fails.length} 条：\n` + res.fails.slice(0, 8).map((f) => `  ${f.a} → ${f.b} ${f.why} ${f.x ?? ''},${f.z ?? ''}`).join('\n') : '');
    wrap.appendChild(panel);
    dbg = { grid, lines, panel }; collectFx(); kick();
    const { _routes, ...plain } = res; return plain;
  }
  /* ── 对外接口 ── */
  const api = {
    // 演示时画面只听演示脚本的：面板每次刷新都会调 update()，这时不能拿真实状态把演示盖掉（以前每 2 秒闪回一次真实画面）。
    // 推进来的状态盖上时间戳，至少用满一个轮询周期（1 秒）才会被 getState() 换掉
    update(s) { if (!demo) { const st = s || (getState && getState()); if (st) { if (st._at == null) st._at = performance.now(); setState(st); syncScene(simT); if (paused) redrawBoard(clockNow()); } } kick(); },
    setDemo(on) {
      clearStageFx(); jobMemo.clear(); seenFin.clear(); visits.clear(); inRoom = []; lateList = []; stageKey = '';
      demo = !!on; demoT0 = performance.now(); demoIdx = -1; demoPolled = -1e9; prevJobs = new Map();
      if (!demo) { if (opts.onDemo) opts.onDemo('', -1, DEMO.length); state = null; }
      pollState(performance.now(), true); syncScene(simT); kick(); return demo;
    },
    isDemo() { return demo; },
    demoGo(i) { if (!demo) this.setDemo(true); let acc = 0; for (let k = 0; k < ((i % DEMO.length) + DEMO.length) % DEMO.length; k++) acc += DEMO[k].s; demoT0 = performance.now() - acc * 1000 - 300; demoIdx = -1; pollState(performance.now(), true); syncScene(simT); kick(); },
    demoNext() { this.demoGo((demoIdx + 1) % DEMO.length); },
    demoScenes() { return DEMO.map((d, i) => ({ i, key: d.key, label: demoLabel(i), s: d.s })); },
    setCamera(k) {
      if (k === 'podium') k = 'full';   // v4.5：只剩全景和圆桌两个镜头，旧的 podium 参数回退到全景
      if (!CAM[k] || camKey === k) return;
      const arc = camKey !== 'full' && k !== 'full', reduce = Motion.reduced;
      camTrip = { at: simT + heldFor, duration: (reduce ? Motion.dur.deliberate / 4 : Motion.dur.deliberate + (arc ? Motion.dur.instant : 0)) / 1000,
        start: camTarget.clone(), full: camFullK, zoom: camZoom, speed: camSpeed.clone(), zoomSpeed, fullSpeed, redirect: !!camTrip, arc: arc && !reduce, reduce };
      camKey = k; wrap.dataset.cam = k; camTo = { t: new THREE.Vector3(...CAM[k].target), z: CAM[k].zoom };
      if (k === 'seats') tickQuota(simT, 0);
      setDetail(); if (opts.onCamera) opts.onCamera(k); kick();
    },
    camera() { return camKey; },
    pause(on = true) { paused = on; syncTransferVisibility(); if (!on) kick(); },
    setTheme(name) {
      name = roomTheme(name);
      if (!Object.hasOwn(THEMES, name)) return; themeName = name; T = THEMES[name]; themeDark = !!T.dark; wrap.dataset.theme = name; talk.setTheme(themeDark);
      freshSets(); bank.setTheme(T); room.setTheme(T); if (desks) desks.setTheme(T); step.themeDirty = true; boardSig = ''; room.qSig = '';
      hemi.color.set(T.hemiSky); hemi.groundColor.set(T.hemiGround);
      if (gtao) gtao.blendIntensity = T.dark ? 1.0 : 0.85;
      recolor();
    },
    setMembers(ids) {
      forcedMembers = ids && ids.length ? ids.slice() : null;
      const changed = setMembers(memberWanted());
      if (changed) { if (demo) pollState(performance.now(), true); directSeq = -1; syncScene(simT); }
      kick(); return changed;
    },
    setLang() { if (curLang() === 'ko') ensureKoFont(redrawText); redrawText(); },
    // 截图用：把时间快进，让小家伙走到位
    settle(seconds = 4) {
      const n = Math.round(seconds * 30);
      sets.fill(2);   // 截图不等后台编译
      t0 -= seconds * 1000;
      const start = simT;
      for (let i = 1; i <= n; i++) { const t = start + i / 30; pollState(performance.now()); step(t, 1 / 30, Date.now()); }
      camTrip = null; camSpeed.set(0, 0, 0); zoomSpeed = fullSpeed = 0; canvas.style.opacity = ''; camTarget.copy(camTo.t); camZoom = camTo.z; camFullK = camKey === 'full' ? 1 : 0; applyCam(); last = performance.now(); labelsDirty = true;
      if (warming) warmed(); else { render(true); kick(); }
    },
    debugWeather(kind) {
      if (kind == null || Object.hasOwn(SKY, kind)) {
        weatherOverride = kind || null; weatherState(state); setLighting(hourOf(state), cur.board.mode === 'night', simT, 0); kick();
      }
      return readWeather(state);
    },
    navTest() { const { _routes, ...plain } = navTest(); return plain; },
    // 调试：每位成员现在在哪、要去哪、在做什么
    debugState() { return members.map((id) => { const c = C[id], b = brains[id], w = b.goalWant || {}; return { id, x: +c.root.position.x.toFixed(2), z: +c.root.position.z.toFixed(2), goal: b.goal && b.goal.key, moving: b.moving, act: b.moving ? 'walk' : w.act, wander: b.wander ? b.wander.p.key + ':' + b.wander.phase : null, prop:c.prop?.userData.kind || null, carry: b.carry || null, visible: c.root.visible, lit: +(desks.beams[id]?.k || 0).toFixed(2), lid: +(desks.items[id]?.lid?.rotation.x ?? 0).toFixed(2) }; }); },
    simTime() { return simT; },
    // 调试：现在画着哪些对话线、哪些头顶状态
    debugTalk() { return { ...talk.debug(), transfers:transfers.debug() }; },
    // 调试：待读回信现在的样子（每封：成员、位置、是否在离场）和「+N」
    debugMail() { return { count: mail.list.length, shown: [...mail.entries.values()].map((e) => ({ id: e.id, eng: e.eng, slot: e.slot, idx: e.idx, y: +desks.mailSlots[e.slot].g.position.y.toFixed(4), op: +desks.mailSlots[e.slot].mats[0].opacity.toFixed(2), leaving: e.leaving != null })), more: moreEl.hidden ? 0 : +moreEl.textContent.slice(1), total: +wrap.dataset.mail || 0, group: { hidden: mailList.hidden, label: mailList.getAttribute('aria-label') }, anchor: desks.mailGroup.getWorldPosition(new THREE.Vector3()).toArray() }; },
    debugBeat() { return { age: simT - stageStart, huddle: !!cur.roundBeat?.huddle, speaker: cur.speaker || null,
      verify: verifyStart == null ? 0 : (simT - verifyStart) % VERIFY.cycle, verifyReady: verifyStart != null, phase: wrap.dataset.beat, shelf: +room.shelfK.toFixed(2), late: room.late.visible, night: cur.board.mode === 'night' }; },
    // 调试：议题板当前画面（PNG data URL），截图比对和智能体读板子用
    debugBoard() { return room.boardTex.userData.canvas.toDataURL('image/png'); },
    // 调试：看 / 调全景构图（仰角上限、房间占画布的比例）
    view(o) { if (o) { Object.assign(VIEW, o); fit(); kick(); } return { el: +THREE.MathUtils.radToDeg(camEl).toFixed(2), ...VIEW }; },
    debugFrame() { return Object.assign({ focused: document.hasFocus(), input: +(simT + heldFor - lastInput).toFixed(2), held: holding, dim: +dimK.toFixed(3), aoScale }, lastAct); },
    // 调试：两个特写镜头的取景结果——缩放、哪些物件整个在画里、哪些被画框切成了半截（应当为空）
    debugCams() { return camReport; },
    // 调试：完成庆祝的时间线（T0 = 主持人登台站定；e = T0 之后的秒数；at = 每位的欢呼时刻）
    debugCheer() { const cb = celebrate; return cb ? { lead: cb.lead, waited: cb.T0 == null ? null : +(cb.T0 - cb.t0).toFixed(3), e: cb.T0 == null ? null : +(simT - cb.T0).toFixed(3), at: cb.at, cheered: [...cb.cheered], confetti: cb.confetti, pieces: confetti.p.length, board: +Math.max(-1, boardAnim).toFixed(3), spot: +spotK.toFixed(3), states: members.map((id) => C[id].state) } : null; },
    // 调试：世界坐标 → 舞台上的位置（CSS 像素）。截图取色、构图检查、智能体要点某个物件时用
    project(x, y, z) { const v = new THREE.Vector3(x, y, z).project(cam); return [+((v.x + 1) / 2 * wrap.clientWidth).toFixed(1), +((1 - v.y) / 2 * wrap.clientHeight).toFixed(1)]; },
    navDebug,
    // 调试：立刻放一次完成 / 出错反馈
    fx(kind = 'done') { const j = (cur.jobs && cur.jobs[0]) || (state && state.recent) || { id: 'fx', kind: 'debate', engines: members.slice(0, 2), mod: members[2] }; if (kind === 'error') startError(j, simT); else startCelebration(j, simT); kick(); },
    destroy() {
      destroyed = true; talk.dispose(); transfers.dispose(); scene.remove(moreObj); moreEl.remove(); clearTimeout(hintTimer); clearTimeout(reducedWake); clearTimeout(restTimer);
      cancelAnimationFrame(raf); raf = 0; paused = true; removeEventListener('keydown', onKey); document.removeEventListener('visibilitychange', onVis); io.disconnect(); ro.disconnect();
      if (offFeed) offFeed(); if (offPal) offPal(); if (offLang) offLang(); if (offMem) offMem(); if (document.fonts && document.fonts.removeEventListener) document.fonts.removeEventListener('loadingdone', onFonts);
      for (const id of Object.keys(C)) removeCritter(id);
      if (koRedraw === onKoReady) koRedraw = null;
      clearTimeout(warmTimer);
      confetti.mesh.dispose(); confetti.mesh.geometry.dispose(); confetti.mesh.material.dispose();
      if (verifyBook) disposeProp(verifyBook);
      disposeQuota(); if (desks) desks.dispose(); room.dispose(); navDebug(false);
      sun.shadow.dispose(); scene.environment = null; envTarget.dispose(); bank.dispose();
      if (composer) {
        for (const pass of composer.passes) pass.dispose();
        gtao.gtaoMaterial.dispose(); gtao.blendMaterial.dispose();
        composer.dispose();
      }
      canvas.removeEventListener('webglcontextrestored', restoreShadows); canvas.removeEventListener('webglcontextrestored', restoreEnv);
      renderer.dispose(); renderer.forceContextLoss(); host.innerHTML = ''; host.classList.remove('hall3d');
    },
    // 主持人的椅子换成金色面料 + 金色滚边（id = 成员 id，null = 无）；桌子区重建后自动沿用
    setHost(id) { room.hostId = id || null; if (desks) desks.setHost(id); kick(); },
    debugBounce(kind, key) { desks?.bounce?.(kind, key); kick(); return desks ? desks.bounces.length : 0; },   // 调试：手动触发坐垫 / 垫子回弹
    renderer, scene, critters: C, composer, gtao,
    get members() { return members.slice(); },
  };
  // 启动
  wrap.dataset.theme = themeName; wrap.dataset.cam = camKey; sr.setAttribute('aria-label', tr('studio.aria.scene'));
  setState(demo ? demoState(performance.now()) : (getState ? getState() : null));
  if (demo) { demoIdx = state.demoIndex; if (opts.onDemo) opts.onDemo(demoLabel(demoIdx), demoIdx, DEMO.length); }
  setMembers(memberWanted(), { teleport: true });
  fit();
  step.themeDirty = true;
  step(0, 1 / 60, Date.now());
  const offFeed = FEED?.on(() => kick());
  collectFx();
  renderer.shadowMap.needsUpdate = true;
  // 先让 GPU 驱动在后台线程把场景里所有材质的着色器编好（KHR_parallel_shader_compile），编好再画第一帧并淡入，切到工作室时不再卡一下。
  // 注意：有后期时场景是画进离屏缓冲的（不做色调映射、输出线性色），着色器和直接画到屏幕上的不是同一份——
  // 所以编译时要把渲染目标切到后期的缓冲上，编出来的才是真正会用到的那一份。后期的几张全屏材质也一起编；万一回调迟迟不来，4 秒后照常开始
  performance.mark('hall:built');
  function warmed() {
    if (!warming || destroyed) return;
    warming = false; last = performance.now(); performance.mark('hall:compiled'); render(true); performance.mark('hall:first-frame');
    getComputedStyle(canvas).opacity;   // 编得再快也先让浏览器记住起点是 0，淡入才会跑
    canvas.classList.remove('is-warming'); kick();
  }
  const extra = new THREE.Scene();
  if (gtao) {
    // 遮蔽的两张全屏材质
    const q = new THREE.PlaneGeometry(1, 1); for (const m of [gtao.gtaoMaterial, gtao.pdMaterial]) extra.add(new THREE.Mesh(q, m));
  }
  freshSets(); transfers.warm();
  const prevRT = renderer.getRenderTarget(), jobs = [];
  try {
    if (composer) renderer.setRenderTarget(composer.readBuffer);
    jobs.push(compileQuiet(scene), compileQuiet(listOf(normals()), scene), compileQuiet(extra));
  } catch (e) { /* 编译出错时照常开始，第一帧再编 */ }
  renderer.setRenderTarget(prevRT);
  Promise.allSettled(jobs).then(() => {
    const q = extra.children[0]?.geometry;
    q?.dispose(); extra.clear(); warmed();
  });
  const warmTimer = setTimeout(warmed, 4000);
  return api;
}

window.CouncilHall = { mount, CAMS, ready: true };
window.dispatchEvent(new Event('councilhall-ready'));
