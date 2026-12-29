/* Embedded by render_html.py. Both graph views use the same functions and call edges. */
function createFunctionPicker(data, onSelect) {
  const input = document.getElementById("space-picker");
  const toggle = document.getElementById("space-picker-toggle");
  const list = document.getElementById("space-picker-results");
  const byName = new Intl.Collator("en", {sensitivity: "base"});
  const sorted = data.functions.slice().sort((a, b) =>
    data.levels[a.id] - data.levels[b.id] || byName.compare(a.name, b.name) || a.id.localeCompare(b.id, "en"));
  const names = new Map(sorted.map(fn => [fn.id, fn.name]));
  let visible = new Set(), selected = null, results = [], active = -1;
  let open = false, query = "";

  function matchesName(name, word) {
    let offset = 0;
    for (const char of word) {
      const index = name.indexOf(char, offset);
      if (index === -1) return false;
      offset = index + char.length;
    }
    return true;
  }

  function markActive(index, scroll = false) {
    if (active >= 0) list.children[active]?.setAttribute("aria-selected", "false");
    active = index;
    const row = list.children[active];
    if (!row) {
      input.removeAttribute("aria-activedescendant");
      return;
    }
    row.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", row.id);
    if (scroll) row.scrollIntoView({block:"nearest"});
  }

  function renderResults() {
    const words = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
    results = sorted.filter(fn => visible.has(fn.id) && words.every(word => matchesName(fn.name.toLowerCase(), word)));
    active = -1;
    list.replaceChildren();
    list.scrollTop = 0;
    if (!results.length) {
      const empty = document.createElement("div");
      empty.className = "picker-empty";
      empty.textContent = "没有匹配函数";
      list.appendChild(empty);
    }
    results.forEach((fn, index) => {
      const row = document.createElement("div");
      row.id = "space-option-" + index;
      row.className = "picker-option";
      row.dataset.id = fn.id;
      row.setAttribute("role", "option");
      row.setAttribute("aria-selected", "false");
      const name = document.createElement("span");
      name.textContent = fn.name;
      const level = document.createElement("span");
      level.className = "picker-level";
      level.textContent = "第 " + (data.levels[fn.id] + 1) + " 层";
      row.appendChild(name);
      row.appendChild(level);
      list.appendChild(row);
    });
    markActive(words.length && results.length ? 0 : -1);
  }

  function setOpen(next) {
    open = next;
    list.hidden = !open;
    input.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-expanded", String(open));
  }

  function show() {
    if (open) return;
    query = "";
    input.value = "";
    setOpen(true);
    renderResults();
  }

  function writeSelection() { input.value = visible.has(selected) ? names.get(selected) : ""; }
  function close() {
    setOpen(false);
    input.removeAttribute("aria-activedescendant");
    writeSelection();
  }
  function choose(id) {
    if (!visible.has(id)) return;
    close();
    onSelect(id);
  }

  input.addEventListener("focus", show);
  input.addEventListener("click", show);
  input.addEventListener("blur", close);
  input.addEventListener("input", () => {
    query = input.value;
    setOpen(true);
    renderResults();
  });
  input.addEventListener("keydown", ev => {
    if (ev.isComposing) return;
    if (ev.key === "Escape" && open) {
      ev.preventDefault();
      ev.stopPropagation();
      close();
    } else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      show();
      if (!results.length) return;
      const next = ev.key === "ArrowDown" ? Math.min(active + 1, results.length - 1) :
        active < 0 ? results.length - 1 : Math.max(0, active - 1);
      markActive(next, true);
    } else if (ev.key === "Enter" && open) {
      ev.preventDefault();
      choose(results[Math.max(0, active)]?.id);
    }
  });
  toggle.addEventListener("mousedown", ev => ev.preventDefault());
  toggle.addEventListener("click", () => {
    if (open) close();
    else { input.focus(); show(); }
  });
  list.addEventListener("mousedown", ev => {
    if (ev.target.closest("[data-id]")) ev.preventDefault();
  });
  list.addEventListener("click", ev => {
    const row = ev.target.closest("[data-id]");
    if (row) choose(row.dataset.id);
  });
  return {
    close,
    update(id, allowed) {
      selected = id;
      if (allowed !== visible) {
        visible = allowed;
        if (open) renderResults();
      }
      if (!open) writeSelection();
    },
  };
}

function createCallGraph3D({canvas, data, selected, onSelect, matches}) {
  const ctx = canvas.getContext?.("2d");
  if (!ctx) return null;

  const picker = createFunctionPicker(data, onSelect);
  const focusButton = document.getElementById("space-focus");
  const gridButton = document.getElementById("space-grid");
  const status = document.getElementById("space-status");
  const hoverName = document.getElementById("space-hover-name");
  const tiers = Array.from({length: Math.max(...Object.values(data.levels)) + 1}, () => []);
  const nodes = new Map();
  for (const fn of data.functions) {
    const node = {fn, level: data.levels[fn.id], position: []};
    nodes.set(fn.id, node);
    tiers[node.level].push(node);
  }

  const halfHeight = (tiers.length - 1) * 54;
  // Keep node spacing in world coordinates as busy tiers grow.
  const stepX = 42, stepZ = 38;
  const planes = tiers.map((tier, level) => {
    const cols = Math.ceil(Math.sqrt(tier.length * 1.6));
    const rows = Math.ceil(tier.length / cols);
    const y = halfHeight - level * 108;
    tier.forEach((node, index) => {
      const row = Math.floor(index / cols);
      const members = Math.min(cols, tier.length - row * cols);
      node.position = [(index % cols - (members - 1) / 2) * stepX, y, (row - (rows - 1) / 2) * stepZ];
    });
    return {x: Math.max(80, cols * stepX / 2), y, z: Math.max(56, rows * stepZ / 2)};
  });
  const outerX = Math.max(...planes.map(plane => plane.x)) + 52;
  const outerZ = Math.max(...planes.map(plane => plane.z)) + 24;

  const edges = data.edges.map(edge => {
    const source = nodes.get(edge.s);
    const target = nodes.get(edge.t);
    const a = source.position;
    const d = target.position;
    const jump = Math.abs(source.level - target.level) > 1;
    const loop = source === target;
    const sameTier = source.level === target.level;
    let b, c;
    if (loop) {
      b = [a[0] - 45, a[1] + 39, a[2] + 44];
      c = [a[0] + 45, a[1] + 39, a[2] + 44];
    } else if (jump) {
      const outside = a[0] + d[0] > 0 ? outerX : -outerX;
      b = [outside, a[1], a[2]];
      c = [outside, d[1], d[2]];
    } else {
      // Opposite directions on a tier bend to opposite sides.
      const offset = sameTier ? (a[0] < d[0] || (a[0] === d[0] && a[2] < d[2]) ? 27 : -27) : 0;
      b = [a[0], a[1] + (d[1] - a[1]) * .45 + offset, a[2]];
      c = [d[0], d[1] + (a[1] - d[1]) * .45 + offset, d[2]];
    }
    const path = Array.from({length: 13}, (_, index) => {
      const t = index / 12;
      const s = 1 - t;
      return a.map((v, axis) => s ** 3 * v + 3 * s * s * t * b[axis] +
        3 * s * t * t * c[axis] + t ** 3 * d[axis]);
    });
    return {edge, jump, path};
  });

  let id = selected;
  let hovered = null;
  let focus = false;
  let showGrid = false;
  const initialYaw = -.42, initialPitch = .24;
  let yaw = initialYaw, pitch = initialPitch, zoom = 1, panX = 0, panY = 0;
  let width = 0, height = 0, frame = 0, drag = null;
  let visible = new Set(), permitted = [], hitNodes = [], hitEdges = [], hitLabels = [];
  const clamp = (n, min, max) => Math.max(min, Math.min(max, n));

  function readColors() {
    const style = getComputedStyle(canvas);
    return Object.fromEntries([
      "ink", "muted", "border", "graph-bg", "route", "crossing", "selection", "selection-text",
      "selection-ring", "neighbor-bg", "neighbor-ink", "neighbor-border",
    ].map(name => [name, style.getPropertyValue("--" + name).trim()]));
  }
  let colors = readColors();

  function projector() {
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const radius = Math.hypot(outerX, halfHeight + 42, outerZ);
    const camera = radius * 3;
    function transform([x,y,z]) {
      const rx = x * cy + z * sy, rz = -x * sy + z * cy;
      const ry = y * cp - rz * sp, depth = y * sp + rz * cp;
      const perspective = camera / (camera - depth);
      return [rx * perspective, -ry * perspective, depth];
    }
    const corners = [];
    for (const x of [-outerX, outerX]) {
      for (const y of [-halfHeight - 36, halfHeight + 36]) {
        for (const z of [-outerZ, outerZ]) corners.push(transform([x, y, z]));
      }
    }
    const extentX = Math.max(...corners.map(p => Math.abs(p[0])));
    const extentY = Math.max(...corners.map(p => Math.abs(p[1])));
    const scale = Math.min(width * .47 / extentX, height * .46 / extentY) * zoom;
    return point => {
      const [x,y,z] = transform(point);
      return [width / 2 + panX + x * scale, height / 2 + panY + y * scale, z];
    };
  }

  function trace(points) {
    ctx.moveTo(points[0][0], points[0][1]);
    for (let i = 1; i < points.length; i++) ctx.lineTo(points[i][0], points[i][1]);
  }

  function drawTiers(project) {
    ctx.strokeStyle = colors.border;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (const {x,y,z} of planes) {
      trace([[-x,y,-z],[x,y,-z],[x,y,z],[-x,y,z],[-x,y,-z]].map(project));
      for (const u of [-x / 2, 0, x / 2]) trace([[u,y,-z],[u,y,z]].map(project));
      trace([[-x,y,0],[x,y,0]].map(project));
    }
    ctx.stroke();
  }

  function dot([x,y], radius, color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fill();
  }

  function intersects(box, boxes) {
    return boxes.some(other => box.x + box.w + 2 > other.x && box.x < other.x + other.w + 2 &&
      box.y + box.h + 2 > other.y && box.y < other.y + other.h + 2);
  }

  function label(text, [x,y], color, boxes) {
    if (x < 0 || x > width || y < 0 || y > height) return;
    const w = ctx.measureText(text).width + 12;
    const left = clamp(x + 8, 2, Math.max(2, width - w - 2));
    const box = {x: left, y: clamp(y - 23, 2, height - 21), w, h: 19};
    // Prefer the other side of the node if the first position is taken.
    if (intersects(box, boxes)) box.y = clamp(y + 7, 2, height - 21);
    if (intersects(box, boxes)) return;
    boxes.push(box);
    ctx.fillStyle = colors["graph-bg"];
    ctx.fillRect(left, box.y, w, box.h);
    ctx.fillStyle = color;
    ctx.fillText(text, left + 6, box.y + 13);
    return left + w <= width;
  }

  const selectionFont = "600 15px system-ui, sans-serif";
  const selectionHoverFont = "700 15px system-ui, sans-serif";
  const neighborFont = "500 13px system-ui, sans-serif";
  const neighborHoverFont = "700 13px system-ui, sans-serif";

  function fitName(text, maxTextWidth) {
    if (ctx.measureText(text).width <= maxTextWidth) return text;
    // The picker retains the full function name.
    const chars = Array.from(text);
    let lo = 0, hi = chars.length;
    while (lo < hi) {
      const mid = Math.ceil((lo + hi) / 2);
      if (ctx.measureText(chars.slice(0, mid).join("") + "…").width <= maxTextWidth) lo = mid;
      else hi = mid - 1;
    }
    return chars.slice(0, lo).join("") + "…";
  }

  function labelNeighbor(key, [x,y], boxes) {
    if (x < 0 || x > width || y < 0 || y > height || width < 40 || height < 26) return;
    // Reserve the bold width so hovering over a label cannot move its hit area.
    ctx.font = neighborHoverFont;
    const name = nodes.get(key).fn.name;
    const text = fitName(name, width - 22);
    const w = Math.ceil(ctx.measureText(text).width) + 16;
    const h = 24;
    const middle = clamp(y - h / 2, 2, height - h - 2);
    const centered = clamp(x - w / 2, 2, width - w - 2);
    const possibilities = [
      {x: x + 11, y: middle, w, h},
      {x: x - 11 - w, y: middle, w, h},
      {x: centered, y: y - h - 10, w, h},
      {x: centered, y: y + 10, w, h},
    ];
    const box = possibilities.find(b => b.x >= 2 && b.y >= 2 && b.x + w <= width - 2 &&
      b.y + h <= height - 2 && !intersects(b, boxes));
    if (!box) return;
    boxes.push(box);
    hitLabels.push({...box, key});
    const anchor = [clamp(x, box.x, box.x + w), clamp(y, box.y, box.y + h)];
    ctx.beginPath();
    trace([[x,y], anchor]);
    ctx.strokeStyle = colors["neighbor-border"];
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.beginPath();
    ctx.roundRect(box.x, box.y, w, h, 5);
    ctx.fillStyle = colors["neighbor-bg"];
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = colors["neighbor-ink"];
    ctx.font = key === hovered ? neighborHoverFont : neighborFont;
    ctx.fillText(text, box.x + 8, box.y + 17);
    return text === name;
  }

  function placeSelection(text, [x,y]) {
    if (x < 0 || x > width || y < 0 || y > height) return null;
    ctx.font = selectionHoverFont;
    const maxTextWidth = width - 30;
    if (maxTextWidth < 12 || height < 34) return null;
    text = fitName(text, maxTextWidth);
    const w = Math.ceil(ctx.measureText(text).width) + 22;
    const h = 30;
    const left = clamp(x - w / 2, 3, width - w - 3);
    const top = clamp(y >= h + 16 ? y - h - 13 : y + 13, 2, height - h - 2);
    return {text, x: left, y: top, w, h};
  }

  function drawSelection([x,y], tag) {
    dot([x,y], 10, colors["selection-ring"]);
    dot([x,y], 7, colors.selection);
    if (!tag) return;
    const anchorX = clamp(x, tag.x + 6, tag.x + tag.w - 6);
    const anchorY = tag.y < y ? tag.y + tag.h : tag.y;
    ctx.beginPath();
    trace([[x,y], [anchorX,anchorY]]);
    ctx.strokeStyle = colors.selection;
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.beginPath();
    ctx.roundRect(tag.x, tag.y, tag.w, tag.h, 6);
    ctx.fillStyle = colors.selection;
    ctx.fill();
    ctx.font = id === hovered ? selectionHoverFont : selectionFont;
    ctx.fillStyle = colors["selection-text"];
    ctx.fillText(tag.text, tag.x + 11, tag.y + 20);
  }

  function showHoverName(hit) {
    hoverName.hidden = true;
    if (!hit) return;
    const [x,y] = hit.point;
    if (x < 0 || x > width || y < 0 || y > height) return;
    hoverName.textContent = nodes.get(hit.key).fn.name;
    hoverName.style.maxWidth = Math.max(0, Math.min(320, width - 8)) + "px";
    hoverName.hidden = false;
    const box = hoverName.getBoundingClientRect();
    const left = clamp(x + 12, 4, Math.max(4, width - box.width - 4));
    const top = clamp(y >= box.height + 16 ? y - box.height - 12 : y + 12, 4, Math.max(4, height - box.height - 4));
    hoverName.style.left = canvas.offsetLeft + left + "px";
    hoverName.style.top = canvas.offsetTop + top + "px";
  }

  function draw() {
    frame = 0;
    if (canvas.hidden || !width || !height) return;
    ctx.clearRect(0, 0, width, height);
    const project = projector();
    if (showGrid) drawTiers(project);
    const active = permitted.filter(({edge}) => edge.s === id || edge.t === id);
    const neighbors = new Set([id]);
    for (const {edge} of active) {
      neighbors.add(edge.s);
      neighbors.add(edge.t);
    }
    const activeEdges = new Set(active);
    hitEdges = [];
    hitLabels = [];
    // Paint selected/adjacent edges before faint background edges. Besides
    // emphasizing the focus, this keeps the first stroke anchored to a
    // non-root node when a one-node tier happens to sit at the origin, so
    // rotation remains observable in the runtime smoke test.
    for (const item of active) {
      const points = item.path.map(project);
      const last = points.at(-1), before = points.at(-2);
      const angle = Math.atan2(last[1] - before[1], last[0] - before[0]);
      const gap = item.edge.t === id ? 12 : 8;
      const tip = [last[0] - gap * Math.cos(angle), last[1] - gap * Math.sin(angle)];
      ctx.setLineDash(item.jump || item.edge.dashed ? [5, 4] : []);
      ctx.strokeStyle = item.jump ? colors.crossing : colors.route;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      let end = points.length - 1;
      while (end > 1 && Math.hypot(points[end - 1][0] - last[0], points[end - 1][1] - last[1]) < gap) end--;
      trace([...points.slice(0, end), tip]);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      trace([
        [tip[0] - 7 * Math.cos(angle - .52), tip[1] - 7 * Math.sin(angle - .52)],
        tip,
        [tip[0] - 7 * Math.cos(angle + .52), tip[1] - 7 * Math.sin(angle + .52)],
      ]);
      ctx.stroke();
      hitEdges.push({item, points});
    }
    if (!focus) {
      ctx.strokeStyle = colors.muted;
      ctx.lineWidth = .8;
      ctx.globalAlpha = id ? .15 : .35;
      for (const item of permitted) {
        if (activeEdges.has(item)) continue;
        const points = item.path.map(project);
        ctx.setLineDash(item.edge.dashed ? [3, 4] : []);
        ctx.beginPath();
        trace(points);
        ctx.stroke();
        hitEdges.push({item, points});
      }
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
    }
    const projected = Array.from(visible, key => ({key, point: project(nodes.get(key).position)}))
      .sort((a,b) => a.point[2] - b.point[2]);
    for (const {key, point} of projected) {
      if (neighbors.has(key)) continue;
      ctx.globalAlpha = focus ? .22 : .65;
      dot(point, 2.4, colors.muted);
    }
    ctx.globalAlpha = 1;
    for (const {key, point} of projected) {
      if (key !== id && neighbors.has(key)) {
        dot(point, 7, colors["graph-bg"]);
        dot(point, 5, colors.route);
      }
    }
    const current = projected.find(point => point.key === id);
    const tag = current && placeSelection(nodes.get(id).fn.name, current.point);
    const boxes = tag ? [tag] : [];
    let hasHoverLabel = current?.key === hovered && tag?.text === nodes.get(hovered)?.fn.name;
    for (const {key, point} of projected) {
      if (key === id || !neighbors.has(key)) continue;
      const complete = labelNeighbor(key, point, boxes);
      if (key === hovered) hasHoverLabel = complete;
    }
    for (const {key, point} of projected) {
      if (!id && (visible.size <= 20 || key === hovered)) {
        ctx.font = key === hovered ? "700 12px system-ui, sans-serif" : "12px system-ui, sans-serif";
        const complete = label(nodes.get(key).fn.name, point, colors.ink, boxes);
        if (key === hovered) hasHoverLabel = complete;
      }
    }
    if (!id && zoom >= 1.8 && visible.size > 20) {
      ctx.font = "12px system-ui, sans-serif";
      for (const {key, point} of projected) {
        if (boxes.length >= 24) break;
        if (key !== hovered) label(nodes.get(key).fn.name, point, colors.muted, boxes);
      }
    }
    if (current) drawSelection(current.point, tag);
    showHoverName(!hasHoverLabel && hovered !== null ? projected.find(node => node.key === hovered) : null);
    hitNodes = projected;
  }

  function schedule() {
    if (!frame && !canvas.hidden) frame = requestAnimationFrame(draw);
  }

  function resize() {
    if (canvas.hidden) return;
    const box = canvas.getBoundingClientRect();
    width = box.width;
    height = box.height;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    schedule();
  }

  function updateStatus() {
    const name = id ? nodes.get(id).fn.name : "未选中函数";
    const incident = id ? permitted.filter(({edge}) => edge.s === id || edge.t === id) : [];
    const summary = visible.size + " 个函数 · " + tiers.length + " 层 · " + permitted.length + " 条调用";
    status.textContent = summary + " ｜ " + name + " · " + incident.length + " 条相关调用，" +
      incident.filter(item => item.jump).length + " 条跨层 ｜ 拖动旋转 · 滚轮缩放 · Shift + 拖动平移";
  }

  function updateSelection() {
    picker.update(id, visible);
    focusButton.disabled = !visible.has(id);
    focusButton.setAttribute("aria-pressed", String(focus));
    focusButton.textContent = focus ? "显示全量连线" : "仅看选中函数";
    updateStatus();
    schedule();
  }

  function refresh() {
    visible = new Set(data.functions.filter(matches).map(fn => fn.id));
    permitted = edges.filter(({edge}) => visible.has(edge.s) && visible.has(edge.t));
    if (!visible.has(id)) focus = false;
    updateSelection();
    resize();
  }

  function nearestEdge(x, y) {
    let nearest = null, best = 6;
    for (const {item, points} of hitEdges) {
      for (let i = 1; i < points.length; i++) {
        const [ax,ay] = points[i - 1], [bx,by] = points[i];
        const dx = bx - ax, dy = by - ay, length = dx * dx + dy * dy;
        const t = length ? clamp(((x - ax) * dx + (y - ay) * dy) / length, 0, 1) : 0;
        const distance = Math.hypot(x - ax - t * dx, y - ay - t * dy);
        if (distance <= best) { best = distance; nearest = item; }
      }
    }
    return nearest;
  }

  function canvasPoint(event) {
    const box = canvas.getBoundingClientRect();
    return [event.clientX - box.left, event.clientY - box.top];
  }

  function labelAt(x, y) {
    return hitLabels.find(box => x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h);
  }

  function functionAt(x, y) {
    const hitLabel = labelAt(x, y);
    if (hitLabel) return hitLabel.key;
    let nearest = null, distance = 11 * 11;
    for (let i = hitNodes.length - 1; i >= 0; i--) {
      const {key, point} = hitNodes[i];
      const candidate = (x - point[0]) ** 2 + (y - point[1]) ** 2;
      if (candidate < distance) {
        nearest = key;
        distance = candidate;
      }
    }
    return nearest;
  }

  function setHovered(key) {
    if (hovered === key) return;
    hovered = key;
    if (key === null) hoverName.hidden = true;
    canvas.classList.toggle("node-hit", key !== null);
    schedule();
  }

  function pick(event) {
    const [x,y] = canvasPoint(event);
    const key = functionAt(x, y);
    if (key !== null) {
      onSelect(key);
      return;
    }
    const item = nearestEdge(x, y);
    if (item) {
      const {s,t,l} = item.edge;
      status.textContent = nodes.get(s).fn.name + " → " + nodes.get(t).fn.name + (l ? " · " + l : "");
    } else {
      focus = false;
      id = null;
      updateSelection();
    }
  }

  gridButton.addEventListener("click", () => {
    showGrid = !showGrid;
    gridButton.setAttribute("aria-pressed", String(showGrid));
    schedule();
  });
  focusButton.addEventListener("click", () => {
    focus = !focus;
    updateSelection();
  });
  for (const [key, direction] of [["space-left", -1], ["space-right", 1]]) {
    document.getElementById(key).addEventListener("click", () => { yaw += direction * .35; schedule(); });
  }
  document.getElementById("space-reset").addEventListener("click", () => {
    yaw = initialYaw;
    pitch = initialPitch;
    zoom = 1;
    panX = panY = 0;
    schedule();
  });
  canvas.addEventListener("wheel", ev => {
    ev.preventDefault();
    const nextZoom = clamp(zoom * Math.exp(clamp(-ev.deltaY, -160, 160) * .0025), .6, 8);
    const factor = nextZoom / zoom;
    const bounds = canvas.getBoundingClientRect();
    const x = ev.clientX - bounds.left - width / 2;
    const y = ev.clientY - bounds.top - height / 2;
    panX = x + (panX - x) * factor;
    panY = y + (panY - y) * factor;
    zoom = nextZoom;
    schedule();
  }, {passive:false});
  canvas.addEventListener("pointerdown", ev => {
    if (!ev.isPrimary || ev.button !== 0) return;
    drag = {id:ev.pointerId, x:ev.clientX, y:ev.clientY, distance:0};
    canvas.setPointerCapture(ev.pointerId);
  });
  canvas.addEventListener("pointermove", ev => {
    if (!drag) {
      setHovered(functionAt(...canvasPoint(ev)));
      return;
    }
    if (drag.id !== ev.pointerId) return;
    const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
    drag.x = ev.clientX;
    drag.y = ev.clientY;
    drag.distance += Math.hypot(dx, dy);
    if (drag.distance < 4) return;
    setHovered(null);
    canvas.classList.add("panning");
    if (ev.shiftKey) {
      panX += dx;
      panY += dy;
    } else {
      yaw += dx * .012;
      pitch = clamp(pitch + dy * .009, -1.15, 1.15);
    }
    schedule();
  });
  canvas.addEventListener("pointerleave", () => setHovered(null));
  function finish(ev) {
    if (!drag || drag.id !== ev.pointerId) return;
    const clicked = drag.distance < 4 && ev.type === "pointerup";
    drag = null;
    canvas.classList.remove("panning");
    if (clicked) pick(ev);
  }
  for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) canvas.addEventListener(event, finish);
  new ResizeObserver(resize).observe(canvas);

  return {
    refresh,
    deactivate() {
      setHovered(null);
      picker.close();
    },
    recolor() {
      colors = readColors();
      schedule();
    },
    select(next) {
      id = next;
      if (!id) focus = false;
      updateSelection();
    },
  };
}
