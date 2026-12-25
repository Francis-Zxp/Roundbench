// 白宫 v4.4 · 工作室房间的程序化贴图和小件几何（全部 canvas / 数学生成，不下载任何素材）
// 工作室.js 导入这里的函数；贴图都是平均亮度接近白色的"细节层"，由材质的 color 令牌着色，所以换主题只换色、不换图。
import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeVertices, mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const TAU = Math.PI * 2;
function rng(seed) { let s = (seed >>> 0) || 1; return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; }; }
function make(w, h, draw, { repeat = true, aniso = 8, srgb = true } = {}) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d'); draw(g, w, h);
  const t = new THREE.CanvasTexture(c);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = aniso;
  if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
  return t;
}
// 可无缝平铺的点：靠近边缘的点在对边也画一份
function wrapDot(g, w, h, x, y, rw, rh, draw) {
  for (const dx of [0, -w, w]) for (const dy of [0, -h, h]) {
    const px = x + dx, py = y + dy;
    if (px + rw < 0 || px - rw > w || py + rh < 0 || py - rh > h) continue;
    draw(px, py);
  }
}

/* 墙面：哑光乳胶漆 / 灰泥的细颗粒。strength 1 = 普通；琉璃用更低 */
export function plasterTex(strength = 1, seed = 11) {
  return make(512, 512, (g, w, h) => {
    const r = rng(seed);
    g.fillStyle = '#f7f7f7'; g.fillRect(0, 0, w, h);
    // 大块的极淡云斑（刷漆的不均匀）
    for (let i = 0; i < 26; i++) {
      const x = r() * w, y = r() * h, rad = 60 + r() * 120, a = (0.012 + r() * 0.018) * strength;
      wrapDot(g, w, h, x, y, rad, rad, (px, py) => { const gr = g.createRadialGradient(px, py, 0, px, py, rad); const dark = r() < 0.5; gr.addColorStop(0, dark ? `rgba(60,60,70,${a})` : `rgba(255,255,255,${a * 1.6})`); gr.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = gr; g.fillRect(px - rad, py - rad, rad * 2, rad * 2); });
    }
    // 细颗粒
    for (let i = 0; i < 9000; i++) {
      const x = r() * w, y = r() * h, d = r() < 0.5, a = (0.018 + r() * 0.03) * strength;
      g.fillStyle = d ? `rgba(70,70,80,${a})` : `rgba(255,255,255,${a * 1.6})`; g.fillRect(x, y, 1 + (r() < 0.2 ? 1 : 0), 1);
    }
  });
}

/* 琉璃的地板：微水泥大板，缝 1px、色差约 2.5%，板面是极低对比的云雾 */
export function softFloorTex() {
  return make(1024, 1024, (g, w, h) => {
    const r = rng(2026), slab = 256;
    g.fillStyle = '#fbfbfb'; g.fillRect(0, 0, w, h);
    for (let y = 0; y < h; y += slab) for (let x = 0; x < w; x += slab) {
      const tone = (r() - 0.5) * 0.03;
      g.fillStyle = tone > 0 ? `rgba(255,255,255,${tone * 2})` : `rgba(80,92,110,${-tone * 1.6})`; g.fillRect(x, y, slab, slab);
    }
    for (let i = 0; i < 70; i++) {
      const x = r() * w, y = r() * h, rad = 80 + r() * 160, a = 0.012 + r() * 0.014;
      wrapDot(g, w, h, x, y, rad, rad, (px, py) => { const gr = g.createRadialGradient(px, py, 0, px, py, rad); gr.addColorStop(0, r() < 0.5 ? `rgba(90,102,120,${a})` : `rgba(255,255,255,${a * 1.5})`); gr.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = gr; g.fillRect(px - rad, py - rad, rad * 2, rad * 2); });
    }
    for (let i = 0; i < 5000; i++) { g.fillStyle = `rgba(90,100,115,${0.012 + r() * 0.02})`; g.fillRect(r() * w, r() * h, 1, 1); }
    g.fillStyle = 'rgba(110,122,140,0.17)';
    for (let k = 0; k < 4; k++) { g.fillRect(k * slab, 0, 1, h); g.fillRect(0, k * slab, w, 1); }
  });
}

/* 圆毯：圈绒 + 近边缘两道织边（颜色用明暗表示，由材质 color 着色），边缘一圈缝线 */
export function rugTex() {
  return make(1024, 1024, (g, w, h) => {
    const r = rng(77), c = w / 2;
    g.fillStyle = '#f2f2f2'; g.fillRect(0, 0, w, h);
    for (let rad = 3; rad < c - 2; rad += 6) {
      g.lineWidth = 3; g.strokeStyle = `rgba(40,34,30,${0.10 + (rad / 6 % 2) * 0.06})`; g.beginPath(); g.arc(c, c, rad, 0, TAU); g.stroke();
      g.lineWidth = 1.5; g.setLineDash([2, 3]); g.strokeStyle = 'rgba(255,255,255,0.55)'; g.beginPath(); g.arc(c, c, rad + 2, 0, TAU); g.stroke(); g.setLineDash([]);
    }
    for (let i = 0; i < 26000; i++) { const a = r() * TAU, d = Math.sqrt(r()) * (c - 6); g.fillStyle = r() < 0.5 ? 'rgba(40,34,30,0.07)' : 'rgba(255,255,255,0.18)'; g.fillRect(c + Math.cos(a) * d, c + Math.sin(a) * d, 1.5, 1.5); }
    // 织边：最外圈两条深带、中间一条浅带，再一圈虚线缝线
    const band = (r0, r1, a) => { g.fillStyle = `rgba(35,28,22,${a})`; g.beginPath(); g.arc(c, c, r1, 0, TAU); g.arc(c, c, r0, 0, TAU, true); g.fill(); };
    band(c - 46, c - 34, 0.22); band(c - 24, c - 14, 0.22);
    g.lineWidth = 2; g.setLineDash([9, 7]); g.strokeStyle = 'rgba(255,255,255,0.7)'; g.beginPath(); g.arc(c, c, c - 8, 0, TAU); g.stroke(); g.setLineDash([]);
  });
}

/* 长条地毯：纵向人字纹 + 两侧锁边（u 横向 0..1，v 纵向） */
export function runnerTex() {
  return make(256, 1024, (g, w, h) => {
    const r = rng(5);
    g.fillStyle = '#f4f4f4'; g.fillRect(0, 0, w, h);
    const bw = 8;
    for (let y = 0; y < h; y += bw) for (let x = 12; x < w - 12; x += bw) {
      const up = ((x / bw) | 0) % 2 === 0; g.fillStyle = `rgba(40,34,30,${0.07 + r() * 0.05})`;
      g.beginPath(); g.moveTo(x, y + (up ? bw : 0)); g.lineTo(x + bw, y + (up ? 0 : bw)); g.lineTo(x + bw, y + (up ? 0 : bw) + 3); g.lineTo(x, y + (up ? bw : 0) + 3); g.closePath(); g.fill();
    }
    for (let i = 0; i < 9000; i++) { g.fillStyle = r() < 0.5 ? 'rgba(40,34,30,0.06)' : 'rgba(255,255,255,0.2)'; g.fillRect(r() * w, r() * h, 1.5, 1.5); }
    g.fillStyle = 'rgba(35,28,22,0.2)'; g.fillRect(0, 0, 12, h); g.fillRect(w - 12, 0, 12, h);
    g.fillStyle = 'rgba(255,255,255,0.55)'; g.fillRect(11, 0, 1.5, h); g.fillRect(w - 12.5, 0, 1.5, h);
  });
}

/* 书脊图集：16 列 × 2 行 = 32 种版式，白底（颜色由每本书的实例色给），格内四周留 4% 的纯白边——其余面的 uv 指向边上的一个点 */
export const SPINES = { cols: 16, rows: 2 };
export function spineAtlas() {
  return make(1024, 1024, (g, w, h) => {
    const r = rng(909), cw = w / SPINES.cols, ch = h / SPINES.rows;
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
    for (let k = 0; k < SPINES.cols * SPINES.rows; k++) {
      const x0 = (k % SPINES.cols) * cw, y0 = Math.floor(k / SPINES.cols) * ch, m = cw * 0.06;
      g.save(); g.beginPath(); g.rect(x0 + m, y0 + ch * 0.012, cw - 2 * m, ch * 0.976); g.clip();
      // 书脊两侧微暗的折痕 + 上下的布边
      const gr = g.createLinearGradient(x0, 0, x0 + cw, 0); gr.addColorStop(0, 'rgba(0,0,0,0.20)'); gr.addColorStop(0.18, 'rgba(0,0,0,0)'); gr.addColorStop(0.5, 'rgba(255,255,255,0.12)'); gr.addColorStop(0.82, 'rgba(0,0,0,0)'); gr.addColorStop(1, 'rgba(0,0,0,0.22)');
      g.fillStyle = gr; g.fillRect(x0, y0, cw, ch);
      const kind = k % 4;
      // 烫金细条：用奶油色（乘上书色后是一条低调的亮线）
      const gilt = (yy, hh) => { g.fillStyle = 'rgba(255,244,214,0.95)'; g.fillRect(x0 + m, y0 + yy, cw - 2 * m, hh); };
      const top = 0.07 + r() * 0.05;
      if (kind !== 3) { gilt(ch * top, 3); gilt(ch * top + 8, 1.5); gilt(ch * (1 - top) - 3, 3); gilt(ch * (1 - top) - 11, 1.5); }
      // 书名条（奶油色标签 + 几行假字）
      if (kind === 0 || kind === 1) {
        const ty = ch * (0.22 + r() * 0.12), th = ch * (0.28 + r() * 0.1);
        g.fillStyle = 'rgba(250,240,214,0.96)'; g.fillRect(x0 + m + 3, y0 + ty, cw - 2 * m - 6, th);
        g.fillStyle = 'rgba(40,30,24,0.78)';
        for (let l = 0; l < 3; l++) g.fillRect(x0 + cw / 2 - 2 + (l - 1) * 6, y0 + ty + 10, 3, th - 20 - r() * th * 0.25);
        g.strokeStyle = 'rgba(120,90,40,0.6)'; g.lineWidth = 1; g.strokeRect(x0 + m + 5.5, y0 + ty + 2.5, cw - 2 * m - 11, th - 5);
      }
      // 色带（腰封）
      if (kind === 1 || kind === 2) { const by = ch * (0.62 + r() * 0.12); g.fillStyle = 'rgba(255,248,225,0.9)'; g.fillRect(x0 + m, y0 + by, cw - 2 * m, 7 + r() * 8); g.fillStyle = 'rgba(0,0,0,0.25)'; g.fillRect(x0 + m, y0 + by + 15, cw - 2 * m, 2); }
      if (kind === 2) { g.fillStyle = 'rgba(40,30,24,0.62)'; for (let l = 0; l < 4; l++) g.fillRect(x0 + cw / 2 - 2 + (l % 2 ? 4 : -4), y0 + ch * (0.28 + l * 0.07), 3, ch * 0.05); }
      if (kind === 3) { g.fillStyle = 'rgba(255,248,225,0.88)'; g.fillRect(x0 + m, y0 + ch * 0.5, cw - 2 * m, 5); g.fillRect(x0 + m, y0 + ch * 0.5 + 10, cw - 2 * m, 2); g.fillStyle = 'rgba(40,30,24,0.55)'; g.fillRect(x0 + cw / 2 - 2, y0 + ch * 0.16, 4, ch * 0.2); }
      g.restore();
    }
  }, { repeat: false, aniso: 4 });
}
/* 书：圆角盒，+x 面（书脊）贴书脊图集，其余面指向格子左边缘的纯白点；aSpine = [ox, oy, sx, sy] 由每本书的实例属性给 */
export function bookGeometry() {
  const geo = new RoundedBoxGeometry(1, 1, 1, 1, 0.06);
  const p = geo.attributes.position, n = geo.attributes.normal, uv = geo.attributes.uv;
  for (let i = 0; i < p.count; i++) {
    if (n.getX(i) > 0.7) uv.setXY(i, THREE.MathUtils.clamp(0.5 - p.getZ(i), 0.07, 0.93), THREE.MathUtils.clamp(p.getY(i) + 0.5, 0.02, 0.98));
    else uv.setXY(i, 0.01, 0.5);
  }
  uv.needsUpdate = true;
  return geo;
}
// light：层板灯的颜色 × 亮度（全黑 = 没开）。row = [第一层书底的高度, 每层多高]：越靠近上面那条灯带越亮，往下渐渐暗
export function patchSpineMaterial(mat, light, row) {
  mat.onBeforeCompile = (sh) => {
    sh.uniforms.uShelf = { value: light };
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute vec4 aSpine;\nvarying float vRow;')
      .replace('#include <uv_vertex>', `#include <uv_vertex>\n#ifdef USE_MAP\n vMapUv = vMapUv * aSpine.zw + aSpine.xy;\n#endif\n vRow = ((instanceMatrix * vec4(position, 1.0)).y - ${row[0].toFixed(3)}) / ${row[1].toFixed(3)};`);
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform vec3 uShelf;\nvarying float vRow;')
      .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n float lit = fract(vRow); totalEmissiveRadiance += diffuseColor.rgb * uShelf * (0.22 + 0.78 * lit * lit);');
  };
  mat.customProgramCacheKey = () => 'spine-atlas';
  return mat;
}

/* 天鹅绒绳：斜向三股绞纹（沿管长度重复） */
export function ropeTex() {
  return make(64, 64, (g, w, h) => {
    g.fillStyle = '#f0f0f0'; g.fillRect(0, 0, w, h);
    g.lineCap = 'butt';
    for (let k = -2; k < 6; k++) {
      g.strokeStyle = 'rgba(30,10,14,0.26)'; g.lineWidth = 5; g.beginPath(); g.moveTo(k * 16 - 8, 0); g.lineTo(k * 16 + 24, h); g.stroke();
      g.strokeStyle = 'rgba(255,255,255,0.20)'; g.lineWidth = 3; g.beginPath(); g.moveTo(k * 16 - 2, 0); g.lineTo(k * 16 + 30, h); g.stroke();
    }
  }, { aniso: 8 });
}

/* 地台的切面（侧面）：表层饰面 · 灰泥结构芯 · 底部软木垫，层间一条暗缝；v 方向 = 高度，v=1 在顶。接近白色，乘上地台色 */
export function slabTex() {
  return make(16, 256, (g, w, h) => {
    const r = rng(61);
    g.fillStyle = '#f3f3f3'; g.fillRect(0, 0, w, h);
    g.fillStyle = '#fdfdfd'; g.fillRect(0, 0, w, h * 0.09);
    g.fillStyle = 'rgba(0,0,0,0.20)'; g.fillRect(0, h * 0.09, w, 2);
    for (let i = 0; i < 160; i++) { g.fillStyle = r() < 0.5 ? 'rgba(60,60,60,0.06)' : 'rgba(255,255,255,0.4)'; g.fillRect(r() * w, h * 0.1 + r() * h * 0.7, 1 + r() * 2, 1); }
    g.fillStyle = 'rgba(0,0,0,0.22)'; g.fillRect(0, h * 0.82, w, 2);
    g.fillStyle = '#d2c7b6'; g.fillRect(0, h * 0.82 + 2, w, h);
    for (let i = 0; i < 260; i++) { g.fillStyle = r() < 0.5 ? 'rgba(90,60,30,0.28)' : 'rgba(255,240,210,0.35)'; g.fillRect(r() * w, h * 0.83 + r() * h * 0.17, 1 + r() * 2, 1 + r()); }
  }, { aniso: 4 });
}
/* 墙顶的切面：两侧各一层薄饰面（比芯略深一线），中间是灰泥芯。along = 'u'：厚度沿 u（左墙），'v'：厚度沿 v（后墙） */
export function wallTopTex(along) {
  return make(256, 256, (g, w, h) => {
    const r = rng(17);
    g.fillStyle = '#f6f6f6'; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 2600; i++) { g.fillStyle = r() < 0.5 ? 'rgba(70,70,70,0.05)' : 'rgba(255,255,255,0.5)'; g.fillRect(r() * w, r() * h, 1.5, 1.5); }
    g.fillStyle = 'rgba(0,0,0,0.10)';
    const t = 0.1;
    if (along === 'u') { g.fillRect(0, 0, w * t, h); g.fillRect(w * (1 - t), 0, w * t, h); g.fillStyle = 'rgba(0,0,0,0.16)'; g.fillRect(w * t, 0, 2, h); g.fillRect(w * (1 - t) - 2, 0, 2, h); }
    else { g.fillRect(0, 0, w, h * t); g.fillRect(0, h * (1 - t), w, h * t); g.fillStyle = 'rgba(0,0,0,0.16)'; g.fillRect(0, h * t, w, 2); g.fillRect(0, h * (1 - t) - 2, w, 2); }
  }, { aniso: 4 });
}

/* 椅面料：粗纺 / 圈圈绒的细小凹凸（接近白色，乘上面料色；每格约 5 厘米，重复 14 次） */
export function fabricTex() {
  return make(128, 128, (g, w, h) => {
    const r = rng(404);
    g.fillStyle = '#f4f4f4'; g.fillRect(0, 0, w, h);
    for (let y = 0; y < h; y += 4) for (let x = 0; x < w; x += 4) {
      const v = r(); g.fillStyle = v < 0.5 ? `rgba(50,44,40,${0.05 + r() * 0.05})` : `rgba(255,255,255,${0.15 + r() * 0.2})`;
      g.beginPath(); g.arc(x + 2, y + 2, 1.6 + r() * 0.8, 0, TAU); g.fill();
    }
  }, { aniso: 4 });
}

/* 赤陶 / 瓷盆的砂粒 */
export function clayTex() {
  return make(256, 256, (g, w, h) => {
    const r = rng(33);
    g.fillStyle = '#f6f6f6'; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 2600; i++) { g.fillStyle = r() < 0.5 ? 'rgba(60,40,30,0.09)' : 'rgba(255,255,255,0.25)'; g.fillRect(r() * w, r() * h, 1 + r(), 1 + r()); }
    for (let y = 0; y < h; y += 7) { g.fillStyle = 'rgba(60,40,30,0.035)'; g.fillRect(0, y + r() * 3, w, 1.5); }
  });
}

/* 带棱的仙人掌体：车削外形 + 沿圆周的棱（棱数 ribs，棱深 depth）；返回合并了顶点的平滑几何 */
export function cactusGeometry(R, H, ribs, depth = 0.12, dome = 0.5) {
  const pts = [], N = 22;
  pts.push(new THREE.Vector2(0.0001, 0));
  for (let i = 0; i <= N; i++) {
    const t = i / N, y = H * t;
    const body = 1 - 0.07 * Math.pow(1 - t, 2);                         // 下面略收
    const cap = t > 1 - dome ? Math.sqrt(Math.max(0, 1 - Math.pow((t - (1 - dome)) / dome, 2))) : 1;   // 顶部圆穹
    pts.push(new THREE.Vector2(Math.max(0.0001, R * body * cap), y));
  }
  let g = new THREE.LatheGeometry(pts, ribs * 8);
  const p = g.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), z = p.getZ(i), th = Math.atan2(z, x), c = Math.abs(Math.cos(th * ribs / 2));
    const k = 1 - depth * (1 - Math.pow(c, 0.55));                       // 棱脊圆润、棱谷收窄
    p.setX(i, x * k); p.setZ(i, z * k);
  }
  g.deleteAttribute('normal'); g.deleteAttribute('uv');
  g = mergeVertices(g, 1e-4); g.computeVertexNormals();
  g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(g.attributes.position.count * 2), 2));   // 合并静态网格时要求有 uv
  return g;
}
/* 刺座：沿每条棱脊、每隔一段一个，返回 [{x,y,z,nx,nz}]（相对仙人掌体底部中心） */
export function areoles(R, H, ribs, depth, dome, rows) {
  const out = [];
  for (let j = 0; j < rows; j++) {
    const t = 0.1 + (j / (rows - 1)) * 0.8, y = H * t;
    const body = 1 - 0.07 * Math.pow(1 - t, 2), cap = t > 1 - dome ? Math.sqrt(Math.max(0, 1 - Math.pow((t - (1 - dome)) / dome, 2))) : 1;
    if (cap < 0.35) continue;
    for (let k = 0; k < ribs; k++) {
      const th = (k + 0.0) * TAU / ribs + (j % 2 ? 0 : 0), rad = R * body * cap;
      out.push({ x: Math.cos(th) * rad, y, z: Math.sin(th) * rad, nx: Math.cos(th), nz: Math.sin(th), th });
    }
  }
  return out;
}

/* 带壁厚的陶盆：外壁 → 口沿 → 内壁 → 土面；返回 Lathe（单面材质即可） */
export function potGeometry(rTop, rBot, h, wall = 0.012, soilDrop = 0.03) {
  const pts = [
    [0.0001, 0], [rBot - 0.008, 0], [rBot, 0.008], [rTop - 0.004, h - 0.026], [rTop + 0.006, h - 0.026], [rTop + 0.006, h - 0.004], [rTop + 0.002, h],
    [rTop - wall, h], [rTop - wall - 0.002, h - 0.01], [rTop - wall - 0.004, h - soilDrop], [0.0001, h - soilDrop],
  ].map(([r, y]) => new THREE.Vector2(r, y));
  return new THREE.LatheGeometry(pts, 48);
}

/* 悬链线（两个端点 a、b 之间，下垂 sag）：返回 THREE.Curve 点列 */
export function catenaryPoints(a, b, sag, n = 28) {
  const pts = [];
  for (let i = 0; i <= n; i++) {
    const u = i / n, d = 2 * u - 1, y = -sag * (1 - Math.cosh(d * 1.6) / Math.cosh(1.6)) / (1 - 1 / Math.cosh(1.6));
    // y 在两端为 0、中间为 -sag
    pts.push(new THREE.Vector3(THREE.MathUtils.lerp(a.x, b.x, u), THREE.MathUtils.lerp(a.y, b.y, u) + y, THREE.MathUtils.lerp(a.z, b.z, u)));
  }
  return pts;
}

/* ───────── v4.5：地毯 ───────── */
/* 平织羊毛：细经纬 + 毛絮的深浅斑（接近白色的细节层，由材质色着色）；一格 0.5 米，重复 2 次 */
export function weaveTex() {
  return make(512, 512, (g, w, h) => {
    const r = rng(2026);
    g.fillStyle = '#f3f3f3'; g.fillRect(0, 0, w, h);
    // 大一点的毛絮斑（1–3 厘米），让大面不是一块死色
    for (let i = 0; i < 520; i++) { const x = r() * w, y = r() * h, s = 10 + r() * 26, a = 0.018 + r() * 0.03; wrapDot(g, w, h, x, y, s, s, (px, py) => { const gr = g.createRadialGradient(px, py, 0, px, py, s); gr.addColorStop(0, `rgba(${r() < 0.5 ? '60,50,40' : '255,255,255'},${a})`); gr.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = gr; g.fillRect(px - s, py - s, s * 2, s * 2); }); }
    // 经纬：每 4 像素一根纱，上下交错出平织的小方格
    for (let y = 0; y < h; y += 4) for (let x = 0; x < w; x += 4) {
      const over = ((x + y) / 4) % 2 === 0, v = r();
      g.fillStyle = over ? `rgba(45,38,32,${0.055 + v * 0.05})` : `rgba(255,255,255,${0.16 + v * 0.14})`;
      if (over) g.fillRect(x, y + 1, 4, 2); else g.fillRect(x + 1, y, 2, 4);
    }
    for (let i = 0; i < 1400; i++) { g.fillStyle = r() < 0.5 ? 'rgba(40,34,30,0.07)' : 'rgba(255,255,255,0.22)'; g.fillRect(r() * w, r() * h, 1 + r() * 3, 1); }
  }, { aniso: 8 });
}
/* 超椭圆轮廓点（|x/a|^n + |z/a|^n = 1），n 越大越方；返回 [[x, z], …] */
export function superellipsePoints(a, n, count = 360) {
  const o = [], e = 2 / n;
  for (let i = 0; i < count; i++) { const t = i / count * TAU, c = Math.cos(t), s = Math.sin(t); o.push([a * Math.sign(c) * Math.abs(c) ** e, a * Math.sign(s) * Math.abs(s) ** e]); }
  return o;
}
/* 圆角方形地毯：2.85 厘米厚、边缘圆润（上缘落在 top 高度）；cord 是离边 inset 处的一圈包边线（半埋的细圆管） */
export function rugGeometry(a, n, top = 0.0285, inset = 0.065) {
  const bev = 0.012, shape = new THREE.Shape();
  superellipsePoints(a - bev, n).forEach(([x, z], i) => (i ? shape.lineTo(x, z) : shape.moveTo(x, z)));
  shape.closePath();
  const body = new THREE.ExtrudeGeometry(shape, { depth: Math.max(0.001, top - 2 * bev), bevelEnabled: true, bevelThickness: bev, bevelSize: bev, bevelSegments: 4, curveSegments: 1, steps: 1 });
  body.translate(0, 0, bev); body.rotateX(-Math.PI / 2);
  const cp = superellipsePoints(a - inset, n, 480).map(([x, z]) => new THREE.Vector3(x, 0, z));
  const cord = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(cp, true, 'centripetal'), 480, 0.0062, 8, true);
  return { body, cord };
}

/* ───────── v4.5：桶椅 ───────── */
/* 靠背 + 扶手是连续的一整块：沿半圆弧扫过一个圆角矩形截面（内径 ri、外径 ro、底 y0），上沿高度从扶手（armTop）平滑升到靠背正中（backTop）；
   两端各收成半椭球的圆头（截面按 cos 缩到一个点），没有端盖，也就没有楔形。靠背在 -z 一侧（θ = π/2 正后方）。 */
export const CHAIR = { ri: 0.318, ro: 0.402, y0: 0.07, armTop: 0.29, backTop: 0.47, seatTop: 0.1625, cushion: 0.352 };
function chairTop(th) { const s = Math.max(0, Math.sin(th)); return CHAIR.armTop + (CHAIR.backTop - CHAIR.armTop) * Math.pow(s, 1.5); }
export function chairShellGeometry() {
  const { ri, ro, y0 } = CHAIR, sc = (ri + ro) / 2, cr = 0.036, DOME = 0.05, ND = 7, NM = 56;
  const loop = (ht) => {
    const o = [], cs = [[ri + cr, y0 + cr, Math.PI, 1.5 * Math.PI], [ro - cr, y0 + cr, 1.5 * Math.PI, 2 * Math.PI], [ro - cr, ht - cr, 0, 0.5 * Math.PI], [ri + cr, ht - cr, 0.5 * Math.PI, Math.PI]];
    for (const [cx, cy, a0, a1] of cs) for (let k = 0; k <= 4; k++) { const a = a0 + (a1 - a0) * k / 4; o.push([cx + Math.cos(a) * cr, cy + Math.sin(a) * cr]); }
    return o;
  };
  const rings = [];   // [{th, k}]
  for (let j = ND; j >= 1; j--) { const al = j / ND * Math.PI / 2; rings.push({ th: -DOME * Math.sin(al) / sc, k: Math.cos(al), end: -1 }); }
  for (let i = 0; i <= NM; i++) rings.push({ th: Math.PI * i / NM, k: 1 });
  for (let j = 1; j <= ND; j++) { const al = j / ND * Math.PI / 2; rings.push({ th: Math.PI + DOME * Math.sin(al) / sc, k: Math.cos(al), end: 1 }); }
  const pos = [], idx = [], L = 20;
  const apexAt = (th) => { const ht = chairTop(th < 0 ? 0 : th > Math.PI ? Math.PI : th); return [Math.cos(th) * sc, (y0 + ht) / 2, -Math.sin(th) * sc]; };
  // 两端的尖点（k = 0）
  const first = rings[0], last = rings[rings.length - 1];
  pos.push(...apexAt(first.th)); const apexA = 0;
  const base = [];
  for (let i = 1; i < rings.length - 1; i++) {
    const { th, k } = rings[i], ht = chairTop(th), yc = (y0 + ht) / 2; base.push(pos.length / 3);
    for (const [s, y] of loop(ht)) { const ss = sc + (s - sc) * k, yy = yc + (y - yc) * k; pos.push(Math.cos(th) * ss, yy, -Math.sin(th) * ss); }
  }
  pos.push(...apexAt(last.th)); const apexB = pos.length / 3 - 1;
  for (let j = 0; j < L; j++) idx.push(apexA, base[0] + (j + 1) % L, base[0] + j);
  for (let i = 0; i < base.length - 1; i++) for (let j = 0; j < L; j++) { const a = base[i] + j, b = base[i] + (j + 1) % L, c = base[i + 1] + j, d = base[i + 1] + (j + 1) % L; idx.push(a, b, c, b, d, c); }
  for (let j = 0; j < L; j++) idx.push(apexB, base[base.length - 1] + j, base[base.length - 1] + (j + 1) % L);
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setIndex(idx);
  // 保证朝外：算有向体积，负的就翻面
  let vol = 0; for (let i = 0; i < idx.length; i += 3) { const a = idx[i] * 3, b = idx[i + 1] * 3, c = idx[i + 2] * 3; const ax = pos[a], ay = pos[a + 1], az = pos[a + 2], bx = pos[b], by = pos[b + 1], bz = pos[b + 2], cx = pos[c], cy = pos[c + 1], cz = pos[c + 2]; vol += ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx); }
  if (vol < 0) { const f = g.index.array; for (let i = 0; i < f.length; i += 3) { const t = f[i + 1]; f[i + 1] = f[i + 2]; f[i + 2] = t; } }
  const uv = new Float32Array(pos.length / 3 * 2);
  for (let i = 0; i < pos.length / 3; i++) { uv[i * 2] = (pos[i * 3] + pos[i * 3 + 1] * 0.7) / 0.7; uv[i * 2 + 1] = (pos[i * 3 + 2] + pos[i * 3 + 1] * 0.4) / 0.7; }
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.computeVertexNormals();
  return g;
}
/* 坐垫：带圆边的软垫（比靠背内径略大，边缘塞进椅壳里一点点，看不出缝），顶面 seatTop */
export function chairCushionGeometry() {
  const t = CHAIR.seatTop, R = CHAIR.cushion;
  const prof = [[0.0001, t - 0.095], [R - 0.05, t - 0.095], [R - 0.022, t - 0.09], [R - 0.008, t - 0.076], [R, t - 0.052], [R, t - 0.03], [R - 0.008, t - 0.014], [R - 0.026, t - 0.004], [R - 0.06, t], [0.0001, t + 0.004]].map(([r, y]) => new THREE.Vector2(r, y));
  const g = new THREE.LatheGeometry(prof, 48), uv = g.attributes.uv;
  for (let i = 0; i < uv.count; i++) uv.set([uv.getX(i) * 3.1, uv.getY(i) * 0.6], i * 2) ;
  return g;
}
/* 主持人椅的金色滚边：沿靠背 / 扶手的上沿走，两头各收一个小圆头 */
export function chairTrimGeometry() {
  const sc = (CHAIR.ri + CHAIR.ro) / 2, a0 = 0.1, a1 = Math.PI - 0.1, pts = [];
  for (let i = 0; i <= 56; i++) { const th = a0 + (a1 - a0) * i / 56; pts.push(new THREE.Vector3(Math.cos(th) * sc, chairTop(th) + 0.0035, -Math.sin(th) * sc)); }
  const tube = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 112, 0.0125, 8, false);
  const caps = [pts[0], pts[pts.length - 1]].map((p) => new THREE.SphereGeometry(0.0125, 8, 6).translate(p.x, p.y, p.z));
  return mergeGeometries([tube, ...caps]);
}

/* ───────── v4.5：文件分拣架 ───────── */
/* 分格的侧板 / 隔板：梯形（后高前低），厚度沿 x，边缘有小圆角；返回的几何以板中心为原点，z 向前 */
export function sortPanelGeometry(pd, hb, hf, t) {
  const bt = 0.005, sh = new THREE.Shape();
  sh.moveTo(-pd / 2 + bt, bt); sh.lineTo(pd / 2 - bt, bt); sh.lineTo(pd / 2 - bt, hf - bt); sh.lineTo(-pd / 2 + bt, hb - bt); sh.closePath();
  const g = new THREE.ExtrudeGeometry(sh, { depth: Math.max(0.001, t - 2 * bt), bevelEnabled: true, bevelThickness: bt, bevelSize: bt, bevelSegments: 2, curveSegments: 1 });
  g.rotateY(-Math.PI / 2); g.translate(t / 2 - bt, 0, 0);
  return g;
}
/* 珐琅牌的图案：状态色圆盘 + 一圈细白边 + ✓ / ? / ✕（线条画的，不依赖字体）；ink 是图案的颜色 */
export function enamelTex(kind, color, ink) {
  return make(192, 192, (g, w) => {
    const c = w / 2;
    g.fillStyle = color; g.beginPath(); g.arc(c, c, c, 0, TAU); g.fill();
    g.strokeStyle = ink; g.globalAlpha = 0.55; g.lineWidth = 5; g.beginPath(); g.arc(c, c, c - 13, 0, TAU); g.stroke(); g.globalAlpha = 1;
    g.strokeStyle = ink; g.fillStyle = ink; g.lineWidth = 17; g.lineCap = 'round'; g.lineJoin = 'round';
    g.beginPath();
    if (kind === 'ok') { g.moveTo(c - 38, c + 2); g.lineTo(c - 11, c + 30); g.lineTo(c + 42, c - 30); g.stroke(); }
    else if (kind === 'no') { g.moveTo(c - 32, c - 32); g.lineTo(c + 32, c + 32); g.moveTo(c + 32, c - 32); g.lineTo(c - 32, c + 32); g.stroke(); }
    else { g.arc(c, c - 17, 24, Math.PI * 1.08, Math.PI * 2.38); g.stroke(); g.beginPath(); g.moveTo(c + 1, c + 6); g.lineTo(c + 1, c + 15); g.stroke(); g.beginPath(); g.arc(c + 1, c + 41, 8.5, 0, TAU); g.fill(); }
  }, { repeat: false, aniso: 8 });
}
