const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { pathToFileURL } = require('node:url');

const root = path.resolve(__dirname, '../..');
const scene = file => fs.readFileSync(path.join(root, '面板素材/场景', file), 'utf8');
const members = ['claude', 'codex', 'antigravity'];

function director(source = scene('工作室.js')) {
  let clock;
  const ctx = vm.createContext({
    Date: { now: () => clock * 1000 }, hourOf: () => 12,
    Mem: { canon: e => e || '', name: e => e }, Pal: { agent: () => '#666' },
    tr: key => key, DWELL: 6, QUEUE: { n: 6 }, RUNNING: new Set(['run','think','mod','review']),
    Motion: { reduced: false }, VERIFY: {cycle:9, top:2.4, hand:3.9, sort:7.2},
  });
  const direct = vm.runInContext(source.slice(source.indexOf('function jobsOf(st)'), source.indexOf('const HAS_REACH')) + '\ndirect', ctx);
  return (state, now, previous) => {
    clock = now;
    return direct(state, members, now, 0, 0, false, previous);
  };
}

async function paperTransfers(options = {}, source = scene('对话线.js')) {
  const THREE = await import(pathToFileURL(path.join(root, '面板素材/vendor/three/three.core.min.js')));
  const code = source.slice(source.indexOf('const flowLabels =')).replace('export function', 'function');
  // Three.js builds the real meshes and runs the flight clock. Only the paper texture needs a browser canvas.
  const create = vm.runInNewContext(code + '\npaperInk = () => new THREE.Texture(); createPaperTransfers', {
    THREE, clamp: (v, a, b) => Math.min(b, Math.max(a, v)),
    smooth(u) { u = Math.min(1, Math.max(0, u)); return u*u*(3-2*u); },
  });
  return create(new THREE.Scene(), {
    anchor: id => [...members, 'user', 'system'].includes(id) ? new THREE.Vector3(members.indexOf(id), 1, 0) : null,
    table: () => ({x:0, z:0}), color: () => '#444', heading: () => 0, shake: () => {}, ...options,
  });
}

module.exports = { scene, members, director, paperTransfers };
