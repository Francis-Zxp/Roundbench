// 白宫 · 生成全套图标（只有改图标时才需要运行；需要 Node 和 Edge）
//   node 面板素材/生成图标.cjs
// 母版：面板素材/标志/复刻-母版.svg（2026-11-29 起的正式图标：橘色磨砂渐变底 + 白色聚拢符号，Antigravity 复刻）。
// 同一个符号按尺寸分三档线宽：大图用母版原样（线宽 20），30–64 像素加粗到 32，24 像素以下加粗到 44——形状不变，只是线粗一些，小图才看得清。
// 输出：图标.svg（母版）、图标-中.svg（面板顶栏 28 像素用）、图标-小.svg（浏览器标签 16 像素用）、各尺寸 PNG、可裁切的 maskable 图标、图标.ico、任务栏/标志.png。
// 旧的「白光」方向留在 面板素材/标志母版.js（概念稿/标志方向.html 还在用），这里不再用它。
const fs = require('fs');
const path = require('path');
let puppeteer;
try { puppeteer = require('puppeteer-core'); } catch (e) { puppeteer = require(path.join(process.env.USERPROFILE || 'C:/Users/Default', 'node_modules', 'puppeteer-core')); }
const HERE = __dirname;
const EDGE = ['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Microsoft/Edge/Application/msedge.exe'].find((p) => fs.existsSync(p));
const ICO_SIZES = [16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 256];

const raw = fs.readFileSync(path.join(HERE, '标志', '复刻-母版.svg'), 'utf8').replace(/<!--[\s\S]*?-->\s*/g, '');
if (!raw.includes('stroke-width="20"') || !raw.includes('stdDeviation="0.45"')) throw new Error('母版的符号线宽或柔边参数变了：请同步改这里的替换规则');
// 线加粗时去掉符号的 0.45 柔边（小图里只会让线发虚）
const weight = (w) => raw.replace('stroke-width="20"', `stroke-width="${w}"`).replace('stdDeviation="0.45"', 'stdDeviation="0.01"');
const master = raw, mid = weight(32), small = weight(44);
const pick = (N) => (N <= 24 ? small : N <= 64 ? mid : master);
// 铺满版（手机主屏幕、maskable、apple-touch）：去掉圆角，方块铺满；符号最远处离中心约 30%，本来就在 40% 的安全圈里，不用缩
const bleed = master.replace(/<clipPath id="squircle-clip"><path d="[^"]*" \/><\/clipPath>/, '<clipPath id="squircle-clip"><path d="M 344 491 H 834 V 981 H 344 Z" /></clipPath>');
if (bleed === master) throw new Error('没找到圆角方块的裁切路径');

(async () => {
  const note = (s) => `<!-- 白宫 · ${s}（生成：node 面板素材/生成图标.cjs；母版 面板素材/标志/复刻-母版.svg） -->\n`;
  fs.writeFileSync(path.join(HERE, '图标.svg'), note('正式图标') + master);
  fs.writeFileSync(path.join(HERE, '图标-中.svg'), note('30–64 像素用的加粗版') + mid);
  fs.writeFileSync(path.join(HERE, '图标-小.svg'), note('24 像素以下用的加粗版') + small);
  const browser = await puppeteer.launch({ executablePath: EDGE, headless: 'new' });
  const page = await browser.newPage();
  const render = async (svg, N) => {
    await page.setViewport({ width: N, height: N, deviceScaleFactor: 1 });
    const sized = svg.replace('<svg ', `<svg width="${N}" height="${N}" `);
    await page.setContent(`<html><body style="margin:0;background:transparent">${sized}</body></html>`);
    const el = await page.$('svg');
    return el.screenshot({ omitBackground: true });
  };
  const pngs = {};
  for (const N of new Set([...ICO_SIZES, 16, 20, 24, 32, 48, 192, 512])) pngs[N] = await render(pick(N), N);
  for (const N of [16, 20, 24, 32, 48, 192, 512]) fs.writeFileSync(path.join(HERE, `图标-${N}.png`), pngs[N]);
  fs.writeFileSync(path.join(HERE, '图标-180.png'), await render(bleed, 180));
  fs.writeFileSync(path.join(HERE, '图标-maskable-512.png'), await render(bleed, 512));
  fs.mkdirSync(path.join(HERE, '任务栏'), { recursive: true });
  fs.writeFileSync(path.join(HERE, '任务栏', '标志.png'), await render(master, 96));
  await browser.close();
  // ICO：每个尺寸存一张 PNG（Windows Vista 起都认）
  const imgs = ICO_SIZES.map((n) => pngs[n]);
  const head = Buffer.alloc(6 + 16 * imgs.length);
  head.writeUInt16LE(0, 0); head.writeUInt16LE(1, 2); head.writeUInt16LE(imgs.length, 4);
  let off = head.length;
  imgs.forEach((b, i) => {
    const n = ICO_SIZES[i], o = 6 + i * 16;
    head.writeUInt8(n >= 256 ? 0 : n, o); head.writeUInt8(n >= 256 ? 0 : n, o + 1); head.writeUInt8(0, o + 2); head.writeUInt8(0, o + 3);
    head.writeUInt16LE(1, o + 4); head.writeUInt16LE(32, o + 6); head.writeUInt32LE(b.length, o + 8); head.writeUInt32LE(off, o + 12);
    off += b.length;
  });
  fs.writeFileSync(path.join(HERE, '图标.ico'), Buffer.concat([head, ...imgs]));
  console.log('ok: 图标.svg, 图标-中.svg, 图标-小.svg, 图标-{16,20,24,32,48,192,512}.png, 图标-180.png, 图标-maskable-512.png, 图标.ico, 任务栏/标志.png');
})().catch((e) => { console.error(e); process.exit(1); });
