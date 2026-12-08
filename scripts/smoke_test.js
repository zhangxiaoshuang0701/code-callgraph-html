// Smoke-test the generated document's inline script with a minimal DOM stub.
const fs = require('fs');
const html = fs.readFileSync(process.argv[2], 'utf8');
const m = html.match(/<script>([\s\S]*)<\/script>/);
if (!m) { console.log('SMOKE FAIL: no <script>'); process.exit(1); }

function el(tag) {
  return {
    tagName: tag, style: {}, dataset: {},
    classList: { add(){}, remove(){}, toggle(){}, contains(){ return false; } },
    setAttribute(){}, getAttribute(){ return null; }, appendChild(){}, addEventListener(){},
    querySelector(){ return el('x'); },
    querySelectorAll(){ return []; },
    getBoundingClientRect(){ return { width: 800, height: 600, left: 0, top: 0 }; },
    closest(){ return null; },
    textContent: '', innerHTML: '',
  };
}
const cache = {};
global.document = {
  getElementById(id){ return cache[id] || (cache[id] = el('div')); },
  createElementNS(ns, tag){ return el(tag); },
  addEventListener(){},
  querySelectorAll(){ return []; },
  documentElement: { style: { setProperty(){} } },
};
global.window = { addEventListener(){}, innerWidth: 1200 };
global.localStorage = { getItem(){ return null; }, setItem(){} };
global.getComputedStyle = () => ({ getPropertyValue(){ return '460px'; } });

try {
  new Function(m[1])();
  console.log('SMOKE OK  functions=' + (m[1].match(/"id":/g) || []).length);
} catch (e) {
  console.log('SMOKE FAIL: ' + e.message);
  console.log(String(e.stack).split('\n').slice(0, 5).join('\n'));
  process.exit(1);
}
