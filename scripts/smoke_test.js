// Smoke-test the generated document's inline script with a minimal DOM stub.
const fs = require('fs');
const assert = require('node:assert/strict');
const html = fs.readFileSync(process.argv[2], 'utf8');
const m = html.match(/<script>([\s\S]*)<\/script>/);
if (!m) { console.log('SMOKE FAIL: no <script>'); process.exit(1); }

function el(tag) {
  const classes = new Set();
  const listeners = {};
  const attributes = new Map();
  return {
    tagName: tag, style: {}, dataset: {}, hidden: false, listeners, children: [],
    classList: {
      add(name){ classes.add(name); }, remove(name){ classes.delete(name); },
      toggle(name, force = !classes.has(name)){ if (force) classes.add(name); else classes.delete(name); },
      contains(name){ return classes.has(name); },
    },
    setAttribute(name, value){ attributes.set(name, String(value)); },
    removeAttribute(name){ attributes.delete(name); },
    setPointerCapture(){},
    scrollIntoView(){},
    getAttribute(name){ return attributes.get(name) ?? null; },
    hasAttribute(name){ return attributes.has(name); },
    toggleAttribute(name, force){
      if (force) attributes.set(name, '');
      else attributes.delete(name);
    },
    appendChild(child){ this.children.push(child); },
    replaceChildren(){ this.children = []; },
    addEventListener(type, callback){ listeners[type] = callback; },
    querySelector(){ return el('x'); },
    querySelectorAll(){ return []; },
    getBoundingClientRect(){ return { width: 800, height: 600, left: 0, top: 0 }; },
    closest(){ return null; },
    textContent: '', innerHTML: '',
  };
}
const cache = {};
let strokes = 0;
let firstPoint = null;
let pathStart = null;
let paintedLabels = [];
let backgroundNodes = [];
const context = {
  setTransform(){}, clearRect(){}, beginPath(){}, lineTo(){}, fill(){},
  arc(x,y,r){ if (r === 2.4) backgroundNodes.push([x,y]); },
  setLineDash(){}, fillRect(){}, roundRect(){},
  fillText(text, x, y){
    paintedLabels.push({text, x, y, font: this.font, color: this.fillStyle, pathStart});
  },
  measureText(text){ return {width: text.length * 7}; },
  moveTo(x,y){
    assert(Number.isFinite(x) && Number.isFinite(y));
    pathStart = [x,y];
    firstPoint ??= pathStart;
  },
  stroke(){ strokes++; },
};
cache['graph-3d'] = {...el('canvas'), offsetLeft: 0, offsetTop: 0, getContext: () => context};
cache['space-hover-name'] = {...el('div'), hidden:true, getBoundingClientRect: () => ({width:110,height:28})};
const documentRoot = el('html');
documentRoot.style.setProperty = () => {};
global.document = {
  getElementById(id){ return cache[id] || (cache[id] = el('div')); },
  createElementNS(ns, tag){ return el(tag); },
  createElement(tag){ return el(tag); },
  addEventListener(){},
  querySelectorAll(){ return []; },
  documentElement: documentRoot,
};
const systemTheme = el('media');
systemTheme.matches = false;
global.window = {...el('window'), innerWidth: 1200, matchMedia: () => systemTheme};
const preferences = new Map();
global.localStorage = { getItem: name => preferences.get(name), setItem: (name,value) => preferences.set(name,value) };
const cssColors = rule => Object.fromEntries([...rule.matchAll(/(--[\w-]+):\s*([^;]+);/g)]
  .map(([,name,value]) => [name,value.trim()]));
const palette = cssColors(html.match(/:root\s*\{([^}]+)/)[1]);
const darkPalette = {...palette, ...cssColors(html.match(/:root\[data-theme="dark"\]\s*\{([^}]+)/)[1])};
global.getComputedStyle = () => ({
  getPropertyValue(name){
    return (documentRoot.getAttribute('data-theme') === 'dark' ? darkPalette : palette)[name] || '';
  },
});
global.ResizeObserver = class { observe(){} };
const frames = [];
global.requestAnimationFrame = callback => frames.push(callback);
function drawFrame(){
  firstPoint = null;
  strokes = 0;
  paintedLabels = [];
  backgroundNodes = [];
  while (frames.length) frames.shift()();
  return {strokes, firstPoint, paintedLabels, backgroundNodes};
}

try {
  new Function('assert', 'drawFrame', 'palette', m[1] + `
    const get = id => document.getElementById(id);
    const initial3d = DATA.view === '3d';
    assert.equal(get('graph-3d').hidden, !initial3d);
    assert.equal(get('graph').hasAttribute('hidden'), initial3d);
    if (initial3d) {
      const svg = get('graph');
      const viewBox = svg.getAttribute('viewBox');
      get('graphwrap').listeners.mousedown({target:get('graph-3d'), button:0, clientX:180, clientY:90});
      window.listeners.mousemove({clientX:220, clientY:105});
      window.listeners.mouseup();
      assert.equal(svg.getAttribute('viewBox'), viewBox);
      get('view-2d').listeners.click();
      assert.equal(selected, firstFn.id);
      assert(get('panel').classList.contains('open'));
    }
    // Enable all modules when exercising the large, complete graph.
    hiddenMods.clear();
    if (applyModuleFilter) applyModuleFilter();
    get('view-3d').listeners.click();
    assert(!get('graph-3d').hidden && get('graph').hasAttribute('hidden'));
    const picker = get('space-picker');
    const list = get('space-picker-results');
    picker.listeners.focus();
    const options = list.children.slice();
    assert.equal(options.length, DATA.functions.length);
    assert.equal(new Set(options.map(option => option.dataset.id)).size, DATA.functions.length);
    for (let i = 1; i < options.length; i++) {
      const previous = options[i-1].dataset.id;
      const current = options[i].dataset.id;
      const tierDifference = DATA.levels[current] - DATA.levels[previous];
      assert(tierDifference > 0 || (tierDifference === 0 &&
        FUNCS[previous].name.localeCompare(FUNCS[current].name, 'en', {sensitivity:'base'}) <= 0));
    }
    picker.value = '___unmatched_function___';
    picker.listeners.input();
    assert.equal(list.children[0].textContent, '没有匹配函数');
    picker.listeners.blur();
    const initial = drawFrame();
    assert(initial.strokes >= DATA.edges.length);
    const grid = get('space-grid');
    grid.listeners.click();
    assert.equal(grid.getAttribute('aria-pressed'), 'true');
    assert.equal(drawFrame().strokes, initial.strokes + 1);
    grid.listeners.click();
    assert.equal(grid.getAttribute('aria-pressed'), 'false');
    assert.equal(drawFrame().strokes, initial.strokes);
    const theme = get('theme-switch');
    assert.equal(root.getAttribute('data-theme'), 'light');
    theme.listeners.click();
    assert.equal(root.getAttribute('data-theme'), 'dark');
    assert.equal(theme.textContent, '浅色模式');
    assert.equal(localStorage.getItem('cgw-theme'), 'dark');
    assert.deepEqual(drawFrame().firstPoint, initial.firstPoint);
    theme.listeners.click();
    assert.equal(root.getAttribute('data-theme'), 'light');
    assert.equal(theme.textContent, '深色模式');
    assert.equal(localStorage.getItem('cgw-theme'), 'light');
    const selectedLabel = initial.paintedLabels.at(-1);
    assert.equal(selectedLabel.color, palette['--selection-text']);
    assert.match(selectedLabel.font, /600 15px/);
    const directNames = new Set(DATA.edges.flatMap(({s,t}) => {
      if (s === firstFn.id && t !== s) return [FUNCS[t].name];
      if (t === firstFn.id && s !== t) return [FUNCS[s].name];
      return [];
    }));
    for (const label of initial.paintedLabels.filter(label => label.color === palette['--neighbor-ink'])) {
      assert.match(label.font, /500 13px/);
      assert([...directNames].some(name => name === label.text ||
        (label.text.endsWith('…') && name.startsWith(label.text.slice(0, -1)))));
    }
    assert(initial.paintedLabels.every(label => label.color === palette['--selection-text'] || label.color === palette['--neighbor-ink']));
    get('space-right').listeners.click();
    assert.notDeepEqual(drawFrame().firstPoint, initial.firstPoint);
    get('space-reset').listeners.click();
    assert.deepEqual(drawFrame().firstPoint, initial.firstPoint);
    const canvas = get('graph-3d');
    const tooltip = get('space-hover-name');
    if (initial.backgroundNodes.length) {
      for (const [clientX,clientY] of initial.backgroundNodes) {
        canvas.listeners.pointermove({clientX,clientY});
        drawFrame();
        if (!tooltip.hidden) break;
      }
      assert(!tooltip.hidden);
      assert(DATA.functions.some(fn => fn.name === tooltip.textContent));
      canvas.listeners.pointerleave();
      assert(tooltip.hidden);
      drawFrame();
    }
    let beforeZoom = initial.firstPoint;
    const relatedLabel = initial.paintedLabels.find(label =>
      label.color === palette['--neighbor-ink'] && directNames.has(label.text));
    if (relatedLabel) {
      const related = DATA.functions.find(fn => fn.name === relatedLabel.text &&
        DATA.edges.some(e => (e.s === firstFn.id && e.t === fn.id) || (e.t === firstFn.id && e.s === fn.id)));
      const [nodeX,nodeY] = relatedLabel.pathStart;
      canvas.listeners.pointermove({clientX:nodeX,clientY:nodeY});
      assert(canvas.classList.contains('node-hit'));
      const hovered = drawFrame().paintedLabels.find(label => label.text === relatedLabel.text && label.color === palette['--neighbor-ink']);
      assert.match(hovered.font, /700 13px/);
      canvas.listeners.pointerleave();
      assert(!canvas.classList.contains('node-hit'));
      assert.match(drawFrame().paintedLabels.find(label => label.text === relatedLabel.text).font, /500 13px/);
      const pointer = {isPrimary:true,button:0,pointerId:1,clientX:relatedLabel.x + 3,clientY:relatedLabel.y - 5};
      canvas.listeners.pointerdown(pointer);
      canvas.listeners.pointerup({...pointer, type:'pointerup'});
      assert.equal(selected, related.id);
      assert.equal(picker.value, related.name);
      assert(get('panel').classList.contains('open'));
      beforeZoom = drawFrame().firstPoint;
    }
    canvas.listeners.wheel({clientX: 130, clientY: 180, deltaY: -160, preventDefault(){}});
    const zoomed = drawFrame().firstPoint;
    assert.notDeepEqual(zoomed, beforeZoom);
    canvas.listeners.pointerdown({isPrimary:true,button:0,pointerId:1,clientX:130,clientY:180});
    canvas.listeners.pointermove({shiftKey:true,pointerId:1,clientX:152,clientY:190});
    canvas.listeners.pointerup({type:'pointerup',pointerId:1});
    const panned = drawFrame().firstPoint;
    assert(Math.abs(panned[0] - zoomed[0] - 22) < 1e-6);
    assert(Math.abs(panned[1] - zoomed[1] - 10) < 1e-6);
    get('space-reset').listeners.click();
    assert.deepEqual(drawFrame().firstPoint, beforeZoom);

    let sawDetailedContract = false;
    for (const fn of DATA.functions) {
      picker.listeners.focus();
      const row = list.children.find(option => option.dataset.id === fn.id);
      assert(row);
      list.listeners.click({target: {closest: () => row}});
      assert.equal(selected, fn.id);
      assert.equal(picker.value, fn.name);
      assert(get('panel').classList.contains('open'));
      assert(get('panelInner').innerHTML.includes('源码（实际文件'));
      if ((fn.params || []).some(p => p && !Array.isArray(p))) {
        sawDetailedContract = true;
        assert(get('panelInner').innerHTML.includes('入参 / 隐式输入详解'));
        assert(get('panelInner').innerHTML.includes('变量词典'));
        assert(get('panelInner').innerHTML.includes('class="arg-card"'));
        assert(get('panelInner').innerHTML.includes('class="var-card"'));
        assert(get('panelInner').innerHTML.includes('id="tabFlowBtn"'));
        assert(get('panelInner').innerHTML.includes('id="tabPageVariables"'));
        assert(!get('panelInner').innerHTML.includes('[[fn:'));
        assert(!get('panelInner').innerHTML.includes('[[var:'));
        if ((fn.variables || []).length) assert(get('panelInner').innerHTML.includes('class="var-ref"'));
        assert.equal(get('tabPageFlow').hidden, false);
        assert.equal(get('tabPageVariables').hidden, true);
        assert(get('tabFlowBtn').classList.contains('active'));
        assert(!get('tabVarsBtn').classList.contains('active'));
      }
    }
    if (DATA.function_notes && DATA.function_notes.length) {
      assert(sawDetailedContract, 'function_notes require schema-v2 detail cards');
      assert(get('panelInner').innerHTML.includes('class="fn-note"'));
      assert(get('panelInner').innerHTML.includes('非节点函数释义'));
    }
    if (sawDetailedContract && (FUNCS[selected].variables || []).length) {
      const varName = FUNCS[selected].variables[0].name;
      const holder = get('panelInner'), panel = get('panel');
      const card = {...el('div'), dataset:{varCard:varName}, offsetWidth:1};
      let jumpedTo = null;
      card.scrollIntoView = options => { jumpedTo = options; };
      card.focus = () => {};
      card.closest = selector => selector === 'details' ? {open:false} : null;
      holder.querySelectorAll = selector => selector === '[data-var-card]' ? [card] : [];
      const trigger = {...el('code'), dataset:{var:varName}};
      trigger.closest = selector => selector === '.var-ref' ? trigger : null;
      trigger.focus = () => {};
      const backBar = get('varReturnBar'), backBtn = get('varBackBtn'), backLabel = get('varReturnLabel');
      const flowPage = get('tabPageFlow'), varsPage = get('tabPageVariables');
      const flowBtn = get('tabFlowBtn'), varsBtn = get('tabVarsBtn');
      assert.equal(backBar.hidden, true);
      panel.scrollTop = 137;
      holder.onclick({target:trigger, preventDefault(){}});
      assert.equal(jumpedTo.block, 'center');
      assert(card.classList.contains('var-target'));
      assert.equal(card.getAttribute('aria-current'), 'true');
      assert(trigger.classList.contains('var-origin'));
      assert.equal(varsPage.hidden, false);
      assert.equal(flowPage.hidden, true);
      assert(varsBtn.classList.contains('active'));
      assert(!flowBtn.classList.contains('active'));
      assert.equal(backBar.hidden, false);
      assert(backLabel.textContent.includes(varName));
      panel.scrollTop = 900;
      backBtn.onclick();
      assert.equal(panel.scrollTop, 137);
      assert(!card.classList.contains('var-target'));
      assert.equal(card.getAttribute('aria-current'), null);
      assert(trigger.classList.contains('var-origin'));
      assert.equal(varsPage.hidden, true);
      assert.equal(flowPage.hidden, false);
      assert(flowBtn.classList.contains('active'));
      assert(!varsBtn.classList.contains('active'));
      assert.equal(backBar.hidden, true);
      panel.scrollTop = 210;
      holder.onkeydown({target:trigger, key:'Enter', preventDefault(){}});
      assert.equal(varsPage.hidden, false);
      panel.scrollTop = 777;
      backBtn.onclick();
      assert.equal(panel.scrollTop, 210);
      assert.equal(flowPage.hidden, false);
      assert.equal(backBar.hidden, true);
      varsBtn.onclick();
      assert.equal(varsPage.hidden, false);
      assert(varsBtn.classList.contains('active'));
      assert.equal(panel.scrollTop, 0);
      flowBtn.onclick();
      assert.equal(flowPage.hidden, false);
      assert(flowBtn.classList.contains('active'));
    }
    const changedFrame = drawFrame();
    const changedLabel = changedFrame.paintedLabels.at(-1);
    assert.equal(changedLabel.color, palette['--selection-text']);
    const name = FUNCS[selected].name;
    assert(changedLabel.text === name ||
      (changedLabel.text.endsWith('…') && name.startsWith(changedLabel.text.slice(0, -1))));
    if (DATA.edges.some(edge => edge.s !== selected && edge.t !== selected)) {
      get('space-focus').listeners.click();
      assert(drawFrame().strokes < changedFrame.strokes);
    }
    get('search').listeners.input({target: {value: '___unmatched_function___'}});
    picker.listeners.focus();
    assert.equal(list.children[0].textContent, '没有匹配函数');
    get('view-2d').listeners.click();
    assert(get('graph-3d').hidden && !get('graph').hasAttribute('hidden'));
    assert.equal(selected, DATA.functions.at(-1).id);
  `)(assert, drawFrame, palette);
  console.log('SMOKE OK  functions=' + (m[1].match(/"id":/g) || []).length);
} catch (e) {
  console.log('SMOKE FAIL: ' + e.message);
  console.log(String(e.stack).split('\n').slice(0, 5).join('\n'));
  process.exit(1);
}
