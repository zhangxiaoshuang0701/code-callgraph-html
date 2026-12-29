#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render a self-contained interactive HTML call-graph document from a JSON spec.

Usage:  python render_html.py <spec.json> <out.html>

Layout: callers and callees are layered by longest path after condensing cycles.
The standalone page includes a 2D graph and an orbitable 3D view with shared
function details. Set spec["view"] to "2d" or "3d" to choose the opening view.

Spec schema:
{
  "title": "...", "source_file": "path/to/source.py",
  "stats": {"functions": 11, "edges": 15, "call_sites": 19, "unreachable": 0},
  "functions": [
    {"id":"main","name":"main","sig":"main()","start":285,"end":305,"kind":"entry",
     "short":"one-line role","role":"paragraph","io":"in/out/side-effects",
     "where":"position in the flow",
     "steps":[{"t":"title","l":"L285","d":"detail"}],
     "pseudocode":"...", "params":[["k","v","note"]],
     "tradeoffs":"...", "gotchas":["..."],
     "up":["..."], "down":["..."], "external":"...", "exc":"..."}
  ],
  "edges": [{"s":"main","t":"train","l":"L305","dashed":false}],
  "layout": {"main":[x,y,w,h]},          // optional
  "viewbox": [x,y,w,h]                    // optional
}
"""
import json
import math
import re
import sys
from collections import defaultdict, deque
from html import escape
from pathlib import Path


def call_levels(names, edges):
    """Assign a tier to each function, keeping recursive components together."""
    outgoing = {name: [] for name in names}
    incoming = {name: [] for name in names}
    for edge in edges:
        source, target = edge["s"], edge["t"]
        outgoing[source].append(target)
        incoming[target].append(source)

    finished = []
    visited = set()
    for name in names:
        if name in visited:
            continue
        visited.add(name)
        stack = [(name, iter(outgoing[name]))]
        while stack:
            current, children = stack[-1]
            child = next(children, None)
            if child is None:
                finished.append(current)
                stack.pop()
            elif child not in visited:
                visited.add(child)
                stack.append((child, iter(outgoing[child])))

    components = {}
    tiers = []
    for name in reversed(finished):
        if name in components:
            continue
        component = len(tiers)
        tiers.append(0)
        components[name] = component
        stack = [name]
        while stack:
            current = stack.pop()
            for parent in incoming[current]:
                if parent not in components:
                    components[parent] = component
                    stack.append(parent)

    successors = [set() for _ in tiers]
    for edge in edges:
        source, target = components[edge["s"]], components[edge["t"]]
        if source != target:
            successors[source].add(target)
    # Kosaraju discovers the condensed components in topological order.
    for source, targets in enumerate(successors):
        for target in targets:
            tiers[target] = max(tiers[target], tiers[source] + 1)
    return {name: tiers[components[name]] for name in names}


def auto_layout(fns, edges, target_ratio=1.6, level=None):
    """Module bands: each module gets a horizontal band (entry module first).
    Inside a band, levels become columns, columns are centered and siblings are
    split evenly (dynamic column count, no hard cap).

    Bands keep one module's callbacks together, so opening the entry module is
    readable instead of being spread across the whole canvas."""
    names = [f["id"] for f in fns]
    if level is None:
        level = call_levels(names, edges)
    outdeg = {n: 0 for n in names}
    for e in edges:
        if e["s"] != e["t"]:
            outdeg[e["s"]] += 1

    shorts = {f["id"]: f.get("short", "") for f in fns}
    mods = {f["id"]: (f.get("module") or "") for f in fns}
    wmap = {n: max(108, min(250, max(len(n) * 7 + 34, len(shorts.get(n, "")) * 7 + 26)))
            for n in names}
    hmap = {n: 54 + min(30, max(0, outdeg.get(n, 0) - 2) * 3) for n in names}
    colw = max(wmap.values()) + 110
    rowh = 100
    gap, top = 40, 24
    band_gap = 90

    entry_mod = next((f.get("module") for f in fns if f.get("kind") == "entry"), "")
    groups = {}
    for n in names:
        groups.setdefault(mods[n], []).append(n)
    order = sorted(groups, key=lambda m: (m != entry_mod, -len(groups[m])))

    pos = {}
    band_y = top
    for mod in order:
        nodes = groups[mod]
        layers = {}
        for n in nodes:
            layers.setdefault(level[n], []).append(n)

        chunks = []
        for lv in sorted(layers):
            ln = layers[lv]
            if len(ln) <= 1:
                chunks.append(ln)
                continue
            cols = max(1, round(math.sqrt(target_ratio * len(ln) * rowh / colw)))
            cols = min(cols, len(ln), max(1, -(-len(ln) // 6)))
            grid = [[] for _ in range(cols)]
            for i, node in enumerate(ln):
                grid[i % cols].append(node)
            chunks.extend(grid)

        band_h = max(sum(hmap[n] for n in c) + gap * (len(c) - 1) for c in chunks)
        col_x = 20
        for chunk in chunks:
            ch = sum(hmap[n] for n in chunk) + gap * (len(chunk) - 1)
            y = band_y + (band_h - ch) / 2
            for n in chunk:
                pos[n] = [col_x, y, wmap[n], hmap[n]]
                y += hmap[n] + gap
            col_x += colw
        band_y += band_h + band_gap

    return pos, "h", level


def compute_box(pos, pad=26):
    minx = min(p[0] for p in pos.values())
    miny = min(p[1] for p in pos.values())
    maxx = max(p[0] + p[2] for p in pos.values())
    maxy = max(p[1] + p[3] for p in pos.values())
    return [minx - pad, miny - pad, maxx - minx + pad * 2, maxy - miny + pad * 2]


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{
  color-scheme:light;
  --bg:#f4f7fb; --card:#fff; --graph-bg:#fbfdff; --tint:#edf5ff; --border:#dce6f2;
  --ink:#182b43; --muted:#526880; --brand:#163c66; --accent:#195d9c; --link:var(--accent); --scope-ink:#8a411c;
  --route:#339cff; --crossing:#f3883b; --edge:#7188a2; --selection:#174675;
  --selection-text:#fff; --selection-ring:#fff; --neighbor-bg:#e9f4ff;
  --neighbor-ink:#204e7c; --neighbor-border:#7ea8d1;
  --code-bg:#14243a; --code-ink:#e2efff; --code-muted:#a0b6ce; --panel-w:460px;
  --entry-fill:#dceeff; --entry-stroke:#689ccd; --train-fill:#e0f2ee; --train-stroke:#4f9289;
  --eval-fill:#fff0df; --eval-stroke:#be804f; --util-fill:#f1f5fb; --util-stroke:#91a5bf;
  --cb-fill:#f2eafd; --cb-stroke:#9679bc;
  --var-hit-bg:#fff1b8; --var-hit-border:#d97706; --var-hit-ink:#4a2b00;
  --var-picked-bg:#b45309; --var-picked-ink:#fff; --var-picked-ring:#fbbf24;
}
:root[data-theme="dark"]{
  color-scheme:dark;
  --bg:#0b0b0c; --card:#18191b; --graph-bg:#101112; --tint:#25272a; --border:#37393d;
  --ink:#ededed; --muted:#b3b3b3; --brand:#f5f5f5; --accent:#9acfff; --link:#d2d2d2; --scope-ink:#bfbfbf;
  --route:#83c3ff; --crossing:#f59a56; --edge:#898f98; --selection:#24598b;
  --selection-ring:#a7d5ff; --neighbor-bg:#263d55; --neighbor-ink:#e5e5e5; --neighbor-border:#658bb1;
  --code-bg:#101113; --code-ink:#efefef; --code-muted:#adadad;
  --entry-fill:#253c59; --entry-stroke:#6b9bd0; --train-fill:#203f3d; --train-stroke:#63aa9d;
  --eval-fill:#483628; --eval-stroke:#bd8a60; --util-fill:#26292e; --util-stroke:#85909f;
  --cb-fill:#3a2d4d; --cb-stroke:#9a80c0;
  --var-hit-bg:#4a3513; --var-hit-border:#fbbf24; --var-hit-ink:#fff1cc;
  --var-picked-bg:#fbbf24; --var-picked-ink:#241700; --var-picked-ring:#fde68a;
}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{display:flex;flex-direction:column;overflow:hidden;background:var(--bg);color:var(--ink);
  font:14px/1.6 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
header{flex:0 0 48px;height:48px;display:flex;align-items:center;gap:16px;
  padding:0 18px;background:var(--card);color:var(--brand);border-bottom:1px solid var(--border);overflow:hidden}
header h1{font-size:15px;margin:0;font-weight:600;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis;flex:0 1 auto}
header .stats{font-size:12px;color:var(--muted);display:flex;gap:14px;white-space:nowrap;flex:0 0 auto}
header .stats .scope{color:var(--scope-ink);border-left:1px solid var(--border);padding-left:14px}
header .spacer{flex:1 1 auto;min-width:12px}
header input{flex:0 0 auto;background:var(--graph-bg);border:1px solid var(--border);color:var(--ink);
  padding:5px 10px;border-radius:6px;font-size:13px;width:190px;outline:none}
header input::placeholder{color:var(--muted)}
header input:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
main{flex:1 1 auto;min-height:0;display:flex;overflow:hidden}
#graphwrap{flex:1 1 auto;min-width:220px;position:relative;margin:10px 0 10px 10px;
  background:var(--graph-bg);border:1px solid var(--border);border-radius:10px;overflow:hidden;
  display:flex;flex-direction:column;padding:10px 12px 4px;
  transition:border-color .15s,box-shadow .15s}
#graphwrap.panning{border-color:var(--accent);box-shadow:0 0 0 2px var(--tint)}
#graph{flex:1 1 auto;min-height:0;width:100%;display:block;touch-action:none;cursor:default}
[hidden]{display:none!important}
#graph-3d{flex:1 1 0;min-height:0;width:100%;display:block;touch-action:none;cursor:grab}
#graph-3d.node-hit{cursor:pointer}
#graph-3d.panning{cursor:grabbing}
:root[data-theme="light"] #graph-3d{cursor:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20width%3D%2224%22%20height%3D%2224%22%20viewBox%3D%220%200%2024%2024%22%3E%3Cpath%20fill%3D%22%23161616%22%20stroke%3D%22%23fff%22%20stroke-width%3D%221.35%22%20stroke-linejoin%3D%22round%22%20d%3D%22M7%2013V7a1.4%201.4%200%200%201%202.8%200v3-6a1.4%201.4%200%200%201%202.8%200v6-5a1.4%201.4%200%200%201%202.8%200v6-3a1.4%201.4%200%200%201%202.8%200v7a7%207%200%200%201-7%207h-.5a6%206%200%200%201-4.8-2.4l-3.1-4.1a1.5%201.5%200%200%201%202.2-2l2%201.8z%22%2F%3E%3C%2Fsvg%3E") 11 11,grab}
:root[data-theme="light"] #graph-3d.node-hit{cursor:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20width%3D%2224%22%20height%3D%2224%22%20viewBox%3D%220%200%2024%2024%22%3E%3Cpath%20fill%3D%22%23161616%22%20stroke%3D%22%23fff%22%20stroke-width%3D%221.35%22%20stroke-linejoin%3D%22round%22%20d%3D%22M7%2013V4a1.5%201.5%200%200%201%203%200v7-1a1.45%201.45%200%200%201%202.9%200v1a1.45%201.45%200%200%201%202.9%200v1a1.45%201.45%200%200%201%202.9%200v4a6%206%200%200%201-6%206h-1A6.5%206.5%200%200%201%207%2019.8l-4.1-4.5a1.5%201.5%200%200%201%202.1-2.1l2%201.8z%22%2F%3E%3C%2Fsvg%3E") 8 3,pointer}
:root[data-theme="light"] #graph-3d.panning{cursor:url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20width%3D%2224%22%20height%3D%2224%22%20viewBox%3D%220%200%2024%2024%22%3E%3Cpath%20fill%3D%22%23161616%22%20stroke%3D%22%23fff%22%20stroke-width%3D%221.35%22%20stroke-linejoin%3D%22round%22%20d%3D%22M5%2011V8a1.6%201.6%200%200%201%203.2%200v1-3a1.6%201.6%200%200%201%203.2%200v2-2a1.6%201.6%200%200%201%203.2%200v3-1a1.6%201.6%200%200%201%203.2%200v7a6.5%206.5%200%200%201-6.5%206.5H11a6.6%206.6%200%200%201-5.2-2.5l-3.1-4a1.55%201.55%200%200%201%202.1-2.2l2%201.4z%22%2F%3E%3C%2Fsvg%3E") 11 11,grabbing}
#space-hover-name{position:absolute;z-index:6;pointer-events:none;width:max-content;padding:4px 8px;border-radius:6px;
  background:var(--selection);color:var(--selection-text);font-size:13px;font-weight:600;overflow-wrap:anywhere}
.viewbar{display:flex;flex-wrap:wrap;gap:5px;align-items:center;flex:0 0 auto;padding:7px 10px 0}
.viewbar button,.viewbar input{font:inherit;font-size:12px;color:var(--brand);padding:4px 8px;
  border:1px solid var(--border);border-radius:6px;background:var(--card)}
.viewbar button{cursor:pointer}
.viewbar button:hover{background:var(--tint)}
.viewbar button[aria-pressed="true"]{background:var(--tint);border-color:var(--neighbor-border)}
#theme-switch{margin-left:auto;white-space:nowrap}
#space-controls{display:flex;flex-wrap:wrap;gap:5px;align-items:center}
.function-picker{position:relative;display:flex;width:min(212px,100%)}
#space-picker{min-width:0;width:100%;border-radius:6px 0 0 6px}
#space-picker::placeholder{color:var(--muted)}
#space-picker-toggle{border-radius:0 6px 6px 0;border-left:0;flex:none}
#space-picker:focus-visible,#space-picker-toggle:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.picker-results{position:absolute;top:calc(100% + 4px);left:0;z-index:20;width:max(100%,228px);
  max-height:min(300px,42vh);overflow:auto;overscroll-behavior:contain;padding:4px;
  border:1px solid var(--border);border-radius:8px;background:var(--card);color:var(--ink);font-size:12px}
.picker-option{display:flex;align-items:baseline;justify-content:space-between;gap:10px;padding:6px 8px;
  border-radius:4px;cursor:pointer;overflow-wrap:anywhere}
.picker-option:hover,.picker-option[aria-selected="true"]{background:var(--tint)}
.picker-level,.picker-empty{color:var(--muted);white-space:nowrap}
.picker-empty{padding:6px 8px}
#space-status{min-height:1.6em;font-size:12px;color:var(--muted);padding:2px;overflow-wrap:anywhere}
#splitter{flex:0 0 8px;cursor:col-resize;position:relative;margin:0;background:transparent}
#splitter::after{content:"";position:absolute;left:3px;top:8px;bottom:8px;width:2px;
  background:var(--border);border-radius:1px;transition:background .15s,width .15s}
#splitter:hover::after,#splitter.dragging::after{background:var(--accent);width:3px;left:2.5px}
#panel{flex:0 0 0;width:0;overflow:hidden;background:var(--card)}
#panel.open{flex:0 0 var(--panel-w);width:var(--panel-w);overflow-y:auto;
  border-left:1px solid var(--border);margin:10px 10px 10px 0;border-radius:10px 10px 10px 10px}
.panel-inner{padding:16px 18px 40px}
.panel-head{display:flex;align-items:flex-start;gap:10px;margin-bottom:4px}
.panel-head h2{font-size:17px;margin:0;color:var(--brand);word-break:break-all}
.panel-head .close{margin-left:auto;border:1px solid var(--border);background:var(--card);
  border-radius:6px;cursor:pointer;padding:3px 9px;color:var(--muted);flex:0 0 auto}
.loc{font-size:12px;color:var(--muted);margin-bottom:12px}
section.block{border:1px solid var(--border);border-radius:8px;margin:9px 0;background:var(--card)}
section.block > summary{cursor:pointer;padding:8px 12px;font-weight:600;font-size:13px;
  color:var(--brand);list-style:none;display:flex;align-items:center;gap:8px}
section.block > summary::-webkit-details-marker{display:none}
section.block > summary::before{content:"\25B8";color:var(--link);transition:transform .15s}
section.block[open] > summary::before{transform:rotate(90deg)}
section.block .body{padding:0 12px 12px;font-size:13px}
.block > summary, .step .t{color:var(--brand)}
.role{color:var(--ink)}
.step{margin:8px 0;padding-left:10px;border-left:3px solid var(--border)}
.step .t{font-weight:600}
.step .l{font-size:11px;color:var(--muted);font-family:Consolas,monospace}
.step .d{color:var(--ink);margin-top:2px}
.stepcode{margin:5px 0 2px}
.stepcode > summary{cursor:pointer;font-size:11px;color:var(--link);padding:1px 0;list-style:none}
.stepcode > summary::-webkit-details-marker{display:none}
.stepcode > summary::before{content:"\25B8 ";font-size:10px}
.stepcode[open] > summary::before{content:"\25BE "}
.stepcode pre{max-height:340px;overflow:auto;margin:4px 0 0;padding:8px}
pre{background:var(--code-bg);color:var(--code-ink);border-radius:8px;padding:11px;overflow:auto;
  font:12px/1.55 Consolas,"Cascadia Code",monospace;margin:6px 0 0}
pre.pseudo{background:var(--tint);color:var(--brand);border:1px solid var(--border)}
table{border-collapse:collapse;width:100%;font-size:12.5px}
th,td{border:1px solid var(--border);padding:5px 8px;text-align:left;vertical-align:top}
th{background:var(--tint);color:var(--brand);font-weight:600}
.entity-note{font-size:12px;color:var(--muted);margin:2px 0 8px}
.arg-card,.var-card,.fn-note{border:1px solid var(--border);border-left:3px solid var(--accent);
  border-radius:6px;padding:7px 9px;margin:7px 0;background:var(--graph-bg)}
.entity-head{display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:5px}
.entity-head code{font-weight:600;color:var(--brand)}
.meta-pill{display:inline-block;border:1px solid var(--border);background:var(--tint);
  border-radius:999px;padding:0 7px;color:var(--muted);font-size:11px;line-height:1.65}
.entity-line{margin:3px 0;overflow-wrap:anywhere}
.entity-line b{color:var(--brand)}
.fn-note .fn-role{margin-top:3px;color:var(--ink)}
.panel-sticky{position:sticky;top:-1px;z-index:15;background:var(--card);margin:0 0 8px;
  padding:3px 0 5px;border-bottom:1px solid var(--border)}
.panel-tabs{display:flex;align-items:center;gap:5px;padding:3px;border-radius:8px;background:var(--tint)}
.panel-tab{flex:1 1 auto;border:1px solid transparent;border-radius:6px;background:transparent;
  color:var(--muted);padding:5px 9px;font:600 12.5px/1.45 inherit;cursor:pointer;text-align:center}
.panel-tab:hover{color:var(--brand);border-color:var(--border)}
.panel-tab.active{color:var(--selection-text);background:var(--selection);border-color:var(--selection);
  box-shadow:0 1px 3px var(--border)}
.panel-tab:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.tab-count{display:inline-block;margin-left:4px;padding:0 6px;border-radius:999px;
  background:var(--card);color:var(--brand);font-size:11px;line-height:1.7}
.panel-tab.active .tab-count{background:var(--selection-text);color:var(--selection)}
.tab-page[hidden]{display:none!important}
.tab-page-intro{font-size:12px;color:var(--muted);margin:1px 0 9px}
.var-ref{cursor:pointer;color:var(--link);font-weight:600;text-decoration:underline dotted var(--accent);
  text-underline-offset:2px;border-radius:3px}
.var-ref:hover,.var-ref:focus-visible{background:var(--tint);outline:1px solid var(--accent);outline-offset:1px}
.var-ref.var-origin{color:var(--var-picked-ink);background:var(--var-picked-bg);
  border:1px solid var(--var-picked-bg);padding:0 3px;font-weight:700;text-decoration:none;
  box-shadow:0 0 0 2px var(--var-picked-ring)}
.var-card{scroll-margin-top:110px}
.var-card.var-target{background:var(--var-hit-bg);color:var(--var-hit-ink);
  border:2px solid var(--var-hit-border);box-shadow:0 0 0 3px var(--var-picked-ring);
  animation:varTargetPulse .8s ease-out}
.var-card.var-target .entity-head code,.var-card.var-target .entity-line b{color:var(--var-hit-ink)}
.var-card.var-target .entity-head::after{content:"当前选中";margin-left:auto;padding:1px 8px;
  border-radius:999px;background:var(--var-picked-bg);color:var(--var-picked-ink);
  font-size:11px;font-weight:700;letter-spacing:.04em}
@keyframes varTargetPulse{from{box-shadow:0 0 0 10px var(--var-picked-ring)}to{box-shadow:0 0 0 3px var(--var-picked-ring)}}
.var-return-bar{display:flex;align-items:center;flex-wrap:wrap;gap:8px;
  margin:6px 0 0;padding:6px 8px;border:1px solid var(--var-hit-border);border-radius:7px;
  background:var(--var-hit-bg);box-shadow:0 2px 8px var(--border);font-size:12px;color:var(--var-hit-ink)}
.var-return-bar button{border:1px solid var(--var-hit-border);border-radius:5px;background:var(--var-picked-bg);
  color:var(--var-picked-ink);padding:3px 9px;cursor:pointer;font-weight:700}
.var-return-bar button:hover,.var-return-bar button:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
#varReturnLabel{overflow-wrap:anywhere;color:var(--var-hit-ink)}
.links a{color:var(--link);text-decoration:none;border-bottom:1px dashed var(--neighbor-border);
  cursor:pointer;margin-right:8px}
.links a:hover{color:var(--brand)}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{border:1px solid var(--border);border-radius:999px;padding:2px 10px;font-size:12px;
  color:var(--muted);background:var(--graph-bg)}
ul.tight{margin:4px 0;padding-left:18px}
ul.tight li{margin:3px 0}
svg .node,svg .node rect{cursor:pointer}
svg .node rect{transition:stroke-width .12s}
svg .node:hover rect{stroke-width:2.4}
svg .node.selected rect{stroke:var(--accent);stroke-width:2.6}
svg .node.dim{opacity:.25}
svg .edge{stroke:var(--edge);fill:none;stroke-width:1.4;opacity:.62}
svg .edge.dashed{stroke:var(--crossing);stroke-dasharray:5 4}
svg .edge.dim{opacity:.12}
svg .edge.hl{stroke:var(--route);stroke-width:2.2;opacity:1}
svg .edge.dashed.hl{stroke:var(--crossing)}
svg .elabel{font-size:9px;fill:var(--muted);paint-order:stroke;stroke:var(--graph-bg);stroke-width:3}
svg .nlabel{font:13px "Microsoft YaHei",system-ui;fill:var(--ink);pointer-events:none}
svg .nsub{font:9px "Microsoft YaHei",system-ui;fill:var(--muted);pointer-events:none}
.mini{margin:6px 0 12px;padding:4px 6px;border:1px solid var(--border);border-radius:8px;background:var(--graph-bg)}
.mini svg{display:block;width:100%;height:auto}
.mini text{font:11px "Microsoft YaHei",system-ui;fill:var(--ink)}
.mini text.cur{fill:var(--selection-text);font-weight:600}
.mini-node:hover rect{stroke-width:2.4}
.legend{flex:0 0 auto;display:flex;gap:12px;flex-wrap:wrap;
  padding:5px 2px 3px;border-radius:8px;background:transparent;
  border:0;font-size:11.5px;color:var(--muted);z-index:5;align-items:center}
.legend-items{display:inline-flex;gap:12px;flex-wrap:wrap;align-items:center}
.legend i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:5px;
  border:1.5px solid var(--edge);vertical-align:-1px}
.modulebar{flex:0 0 auto;display:flex;gap:6px;flex-wrap:wrap;padding:2px 2px 4px;font-size:11.5px}
.modulebar:empty{display:none}
.mbtn{border:1px solid var(--border);background:var(--card);border-radius:999px;padding:1px 9px;
  cursor:pointer;color:var(--muted);font-size:11.5px}
.mbtn:hover{border-color:var(--accent);color:var(--brand)}
.mbtn.off{opacity:.42;text-decoration:line-through}
.mbtn[data-mod="__all"]{background:var(--tint);border-color:var(--border)}
.zoomctl{position:absolute;right:12px;top:10px;display:flex;gap:4px;z-index:5}
.zoomctl button{width:30px;height:28px;border:1px solid var(--border);background:var(--card);
  border-radius:6px;cursor:pointer;color:var(--ink);font-size:14px;line-height:1}
.zoomctl button:hover{background:var(--tint)}
.zoomctl button.wide{width:auto;padding:0 9px;font-size:12px}
.code .cl{display:flex;gap:10px;white-space:pre;font:12px/1.55 Consolas,"Cascadia Code",monospace}
.code .ln{color:var(--code-muted);user-select:none;text-align:right;min-width:26px}
.code .ct{color:var(--code-ink)}
.code .cl.cm .ct{color:var(--code-muted);font-style:italic}
@media (max-width:760px){
  header .stats{display:none}
  header input{width:140px}
  .legend{display:none}
  .picker-results{width:100%}
  #panel.open{flex-basis:100%;width:100%;margin:10px}
}
</style>
</head>
<body>
<header>
  <h1 id="title"></h1>
  <div class="stats" id="stats"></div>
  <div class="spacer"></div>
  <input id="search" placeholder="搜索函数…" autocomplete="off">
</header>
<div class="viewbar" role="group" aria-label="调用图视图">
  <button id="view-2d" type="button" aria-pressed="true">二维</button>
  <button id="view-3d" type="button" aria-pressed="false">三维</button>
  <div id="space-controls" hidden>
    <div class="function-picker">
      <input id="space-picker" type="text" placeholder="定位函数…" aria-label="定位函数" role="combobox"
        aria-controls="space-picker-results" aria-expanded="false" aria-autocomplete="list" autocomplete="off" spellcheck="false">
      <button id="space-picker-toggle" type="button" aria-label="展开或关闭函数列表"
        aria-controls="space-picker-results" aria-expanded="false">⌄</button>
      <div id="space-picker-results" class="picker-results" role="listbox" aria-label="匹配的函数" hidden></div>
    </div>
    <button id="space-focus" type="button" aria-pressed="false">仅看选中函数</button>
    <button id="space-grid" type="button" aria-pressed="false">显示网格</button>
    <button id="space-left" type="button" aria-label="向左旋转">←</button>
    <button id="space-right" type="button" aria-label="向右旋转">→</button>
    <button id="space-reset" type="button">适应窗口</button>
  </div>
  <button id="theme-switch" type="button">深色模式</button>
</div>
<main>
  <div id="graphwrap">
    <svg id="graph" xmlns="http://www.w3.org/2000/svg"></svg>
    <canvas id="graph-3d" hidden role="img" aria-label="分层三维调用图，拖动旋转，滚轮缩放。点击节点或相连函数名，也可用函数列表查看详情。"></canvas>
    <div id="space-hover-name" role="tooltip" hidden></div>
    <div id="zoom-2d" class="zoomctl">
      <button data-z="out" title="缩小">−</button>
      <button data-z="in" title="放大">+</button>
      <button data-z="fit" class="wide" title="只看主干（浅层）">主干</button>
      <button data-z="all" class="wide" title="显示全部函数">全图</button>
    </div>
    <div class="legend" id="legend-2d">
      <span id="legendItems" class="legend-items"></span>
      <span>滚轮缩放 · 空白处拖动平移 · 点节点看实现</span>
    </div>
    <div id="space-status" hidden aria-live="polite"></div>
    <div class="modulebar" id="modulebar"></div>
  </div>
  <div id="splitter" title="拖动调整宽度"></div>
  <div id="panel"><div class="panel-inner" id="panelInner"></div></div>
</main>
<script>
const DATA = __DATA__;
const VB0 = DATA.viewbox;
const FUNCS = Object.fromEntries(DATA.functions.map(f => [f.id, f]));
const KIND_ORDER = ["entry", "train", "eval", "util", "cb"];
const STYLE = Object.fromEntries(KIND_ORDER.map(kind => [
  kind, {fill:`var(--${kind}-fill)`, stroke:`var(--${kind}-stroke)`},
]));
const svg = document.getElementById("graph");
__GRAPH_3D__
const NS = "http://www.w3.org/2000/svg";
const byId = {};
let selected = null;
let dimMode = false;   /* keep the selected node dimmed even after the pointer leaves */
let hiddenMods = new Set();
let applyModuleFilter = null;
let space = null;
let opened2d = false;
let query = "";
const VB_MAIN = DATA.viewbox_main || VB0;
let vb = {x:VB_MAIN[0], y:VB_MAIN[1], w:VB_MAIN[2], h:VB_MAIN[3]};

function applyVB(){
  svg.setAttribute("viewBox", `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
}
function el(tag, attrs, parent){
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}
function esc(s){ return String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }
function matchesSearch(f){
  return (f.name + " " + f.short + " " + f.role).toLowerCase().includes(query);
}

function build(){
  const defs = el("defs", {}, svg);
  const marker = el("marker", {id:"arrow", viewBox:"0 0 10 10", refX:"9", refY:"5",
    markerWidth:"6", markerHeight:"6", orient:"auto-start-reverse"}, defs);
  el("path", {d:"M 0 0 L 10 5 L 0 10 z", fill:"var(--edge)"}, marker);

  /* spread edge anchors along node edges, otherwise all edges of a fan-out node
     leave from the same point and collapse into one thick bundle */
  const outCnt = {}, inCnt = {}, outs = {}, ins = {};
  DATA.edges.forEach(e => {
    outCnt[e.s] = (outCnt[e.s] || 0) + 1;
    inCnt[e.t] = (inCnt[e.t] || 0) + 1;
    (outs[e.s] = outs[e.s] || []).push(e);
    (ins[e.t] = ins[e.t] || []).push(e);
  });
  const yOf = id => (DATA.pos[id] ? DATA.pos[id][1] + DATA.pos[id][3] / 2 : 0);
  const xOf = id => (DATA.pos[id] ? DATA.pos[id][0] + DATA.pos[id][2] / 2 : 0);
  /* order anchors by the target position, otherwise fan-out edges cross each other */
  Object.values(outs).forEach(list => {
    list.sort((a, b) => yOf(a.t) - yOf(b.t) || xOf(a.t) - xOf(b.t));
    list.forEach((e, k) => { e._o = k + 1; });
  });
  Object.values(ins).forEach(list => {
    list.sort((a, b) => yOf(a.s) - yOf(b.s));
    list.forEach((e, k) => { e._i = k + 1; });
  });

  DATA.edges.forEach((e, i) => {
    const a = DATA.pos[e.s], b = DATA.pos[e.t];
    if (!a || !b) return;
    const on = outCnt[e.s], inn = inCnt[e.t];
    let d, lx, ly;
    const t = 0.74, mt = 1 - t;
    if (DATA.dir === "h") {
      const y1 = a[1] + a[3] * e._o / (on + 1);
      const y2 = b[1] + b[3] * e._i / (inn + 1);
      const x1 = a[0] + a[2], x2 = b[0];
      const dx = Math.max(52, (x2 - x1) * 0.45);
      const cy1 = y1 + (y2 - y1) * 0.28, cy2 = y2 - (y2 - y1) * 0.28;
      d = `M ${x1} ${y1} C ${x1+dx} ${cy1}, ${x2-dx} ${cy2}, ${x2} ${y2}`;
      lx = mt*mt*mt*x1 + 3*mt*mt*t*(x1+dx) + 3*mt*t*t*(x2-dx) + t*t*t*x2;
      ly = mt*mt*mt*y1 + 3*mt*mt*t*cy1 + 3*mt*t*t*cy2 + t*t*t*y2;
    } else {
      const x1 = a[0] + a[2] * e._o / (on + 1);
      const x2 = b[0] + b[2] * e._i / (inn + 1);
      const y1 = a[1] + a[3], y2 = b[1];
      const dy = Math.max(24, (y2 - y1) * 0.38);
      const cx1 = x1 + (x2 - x1) * 0.28, cx2 = x2 - (x2 - x1) * 0.28;
      d = `M ${x1} ${y1} C ${cx1} ${y1+dy}, ${cx2} ${y2-dy}, ${x2} ${y2}`;
      lx = mt*mt*mt*x1 + 3*mt*mt*t*cx1 + 3*mt*t*t*cx2 + t*t*t*x2;
      ly = mt*mt*mt*y1 + 3*mt*mt*t*(y1+dy) + 3*mt*t*t*(y2-dy) + t*t*t*y2;
    }
    const p = el("path", {d,
      class:"edge" + (e.dashed ? " dashed" : ""), "marker-end":"url(#arrow)",
      "data-s":e.s, "data-t":e.t}, svg);
    p.dataset.i = i;
    el("text", {x:lx, y:ly - 2, class:"elabel", "text-anchor":"middle"}, svg).textContent = e.l;
  });

  DATA.functions.forEach(f => {
    const p = DATA.pos[f.id];
    if (!p) return;
    const [x, y, w, h] = p;
    const st = STYLE[f.kind] || STYLE.util;
    const g = el("g", {class:"node", "data-id":f.id}, svg);
    el("rect", {x, y, width:w, height:h, rx:7, fill:st.fill,
      stroke:st.stroke, "stroke-width":1.6}, g);
    const t = el("text", {x:x+w/2, y:y+19, class:"nlabel", "text-anchor":"middle"}, g);
    t.textContent = f.name;
    const s = el("text", {x:x+w/2, y:y+34, class:"nsub", "text-anchor":"middle"}, g);
    s.textContent = f.short;
    g.addEventListener("click", () => select(f.id));
    g.addEventListener("mouseenter", () => highlight(f.id));
    g.addEventListener("mouseleave", () => highlight(dimMode ? selected : null));
    byId[f.id] = g;
  });
  applyVB();
}

function highlight(id){
  const on = new Set();
  if (id) { on.add(id); DATA.edges.forEach(e => { if (e.s === id) on.add(e.t); if (e.t === id) on.add(e.s); }); }
  DATA.functions.forEach(f => {
    const g = byId[f.id];
    if (g) g.classList.toggle("dim", !!id && !on.has(f.id));
  });
  svg.querySelectorAll(".edge").forEach(p => {
    const active = !!id && (p.dataset.s === id || p.dataset.t === id);
    p.classList.toggle("hl", active);
    p.classList.toggle("dim", !!id && !active);
  });
}

function codeBlock(f){
  const lines = (f.source || "").split("\n");
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const ln = f.start + i;
    const cls = raw.trim().startsWith("#") || raw.trim().startsWith("*") || raw.trim().startsWith("/*") ? "cm" : "";
    out.push(`<div class="cl ${cls}"><span class="ln">${ln}</span><span class="ct">${esc(raw) || " "}</span></div>`);
  }
  return `<pre class="code"><code>${out.join("")}</code></pre>`;
}
function chipList(arr){
  return (arr && arr.length) ? arr.map(x => `<a data-goto="${esc(x)}">${esc(x)}</a>`).join("")
                             : "<span style='color:var(--muted)'>—</span>";
}

function parseRanges(l){
  if (!l) return [];
  const m = String(l).match(/L\s*([\d,\-\s]+)/);
  if (!m) return [];
  const out = [];
  for (const part of m[1].split(",")) {
    const p = part.trim();
    if (!p) continue;
    const r = p.split("-").map(x => parseInt(x, 10));
    if (r.length === 1 && !isNaN(r[0])) out.push([r[0], r[0]]);
    else if (r.length === 2 && !isNaN(r[0]) && !isNaN(r[1])) out.push([r[0], r[1]]);
  }
  return out;
}

function renderRange(f, ranges){
  const lines = (f.source || "").split("\n");
  const out = [];
  const seen = new Set();
  for (const [a, b] of ranges) {
    for (let i = a; i <= b; i++) {
      if (seen.has(i)) continue;
      const idx = i - f.start;
      if (idx < 0 || idx >= lines.length) continue;
      seen.add(i);
      const raw = lines[idx];
      const cls = raw.trim().startsWith("#") || raw.trim().startsWith("*") || raw.trim().startsWith("/*") ? "cm" : "";
      out.push(`<div class="cl ${cls}"><span class="ln">${i}</span><span class="ct">${esc(raw) || " "}</span></div>`);
    }
  }
  if (!out.length) return null;
  return {html: out.join(""), count: seen.size};
}

const FN_NOTES = new Map((DATA.function_notes || []).map(note => [note.key, note]));
const FN_REF_RE = /\[\[fn:([^\]]+)\]\]/g;
const VAR_REF_RE = /\[\[var:([^\]]+)\]\]/g;
const CODE_SPAN_RE = /<code>([\s\S]*?)<\/code>/g;
let varJumpStack = [];

function decodeCodeEntities(s){
  return s.replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/&quot;/g, "\"").replace(/&#39;/g, "'").replace(/&amp;/g, "&");
}

function hasFunctionNeedle(text, needle){
  const tail = /[A-Za-z0-9_]$/.test(needle) ? "(?![A-Za-z0-9_])" : "";
  return new RegExp("(?<![A-Za-z0-9_.])" + needle.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + tail).test(text);
}

/* A token is authored as [[fn:key]]. It expands to the function name followed
   immediately by a detailed parenthetical, and records why the drawer needs
   the corresponding non-node function dictionary entry. */
function expandFnRefs(text, used){
  return String(text || "").replace(FN_REF_RE, (whole, rawKey) => {
    const key = rawKey.trim(), note = FN_NOTES.get(key);
    if (!note) return `<code>${esc(key)}</code>`;
    const first = !used.has(key);
    used.add(key);
    return `<code>${esc(note.label || key)}</code>` +
      (first ? `（${esc(note.role || "")}）` : "");
  });
}

/* In rich prose, <code>call(...)</code> is enough: the first matching use of
   each registered non-node function inside one drawer gets its explanation in
   parentheses. Later mentions stay concise because the first explanation and
   the dedicated dictionary block are still in the same drawer. */
function annotateCodeSpans(text, used){
  return String(text || "").replace(CODE_SPAN_RE, (whole, inner, offset, source) => {
    const plain = decodeCodeEntities(inner.replace(/<[^>]*>/g, ""));
    const additions = [];
    FN_NOTES.forEach((note, key) => {
      if (used.has(key)) return;
      const needles = [...new Set([key, ...(note.match || [])])];
      if (!needles.some(needle => hasFunctionNeedle(plain, needle))) return;
      used.add(key);
      additions.push(`${note.label || key}：${note.role || ""}`);
    });
    return whole + (additions.length ? `（${esc(additions.join("；"))}）` : "");
  });
}

function renderPanel(f){
  const inner = document.getElementById("panelInner");
  varJumpStack = [];
  const usedFnKeys = new Set();
  const varNames = new Set((f.variables || []).map(v => v.name));
  const varRef = name => `<code class="var-ref" role="link" tabindex="0" data-var="${esc(name)}"` +
    ` title="点击查看变量 ${esc(name)} 的说明">${esc(name)}</code>`;
  const expandVarRefs = html => String(html || "").replace(VAR_REF_RE, (whole, rawName) => {
    const name = rawName.trim();
    return varNames.has(name) ? varRef(name) : esc(rawName);
  });
  /* Besides explicit [[var:name]] tokens, a plain <code>tokens</code> span
     whose whole content is a variable name becomes clickable automatically. */
  const linkVarCodeSpans = html => String(html || "").replace(CODE_SPAN_RE, (whole, codeInner) => {
    const plain = decodeCodeEntities(codeInner.replace(/<[^>]*>/g, "")).trim();
    return varNames.has(plain) ? varRef(plain) : whole;
  });
  const prose = value => linkVarCodeSpans(
    annotateCodeSpans(expandVarRefs(expandFnRefs(value || "", usedFnKeys)), usedFnKeys), varNames);
  const entityText = value => linkVarCodeSpans(
    expandVarRefs(expandFnRefs(esc(String(value ?? "")), usedFnKeys)), varNames);

  const renderParams = rows => {
    if (!rows || !rows.length) {
      return `<div class="entity-note">没有显式入参或隐式输入；具体读取和副作用见上层「输入 / 输出 / 副作用」。</div>`;
    }
    if (rows.every(Array.isArray)) {
      return `<div class="entity-note">旧版简表：参数、取值、说明。</div><table><tr><th>参数</th><th>取值</th><th>说明</th></tr>` +
        rows.map(r => `<tr><td>${esc(r[0])}</td><td>${esc(r[1])}</td><td>${entityText(r[2])}</td></tr>`).join("") +
        `</table>`;
    }
    const nameHtml = name => varNames.has(name) ? varRef(name) : `<code>${esc(name || "")}</code>`;
    return rows.map(p => `<div class="arg-card"><div class="entity-head">${nameHtml(p.name || "")}` +
      `<span class="meta-pill">${entityText(p.type || "类型未注明")}</span></div>` +
      `<div class="entity-line"><b>默认值 / 来源：</b>${entityText(p.default || "未注明")}</div>` +
      `<div class="entity-line"><b>含义：</b>${entityText(p.meaning || "")}</div>` +
      `<div class="entity-line"><b>约束 / 备注：</b>${entityText(p.notes || "")}</div></div>`).join("");
  };

  const renderVariables = rows => {
    if (!rows || !rows.length) return `<div class="entity-note">该函数没有局部变量、参数、闭包变量或引用的全局名称。</div>`;
    return rows.map((v, index) => `<div class="var-card" id="var-card-${index}" data-var-card="${esc(v.name || "")}" tabindex="-1">` +
      `<div class="entity-head"><code>${esc(v.name || "")}</code>` +
      `<span class="meta-pill">${entityText(v.scope || "作用域未注明")}</span>` +
      `<span class="meta-pill">${entityText(v.type || "类型未注明")}</span></div>` +
      `<div class="entity-line"><b>变量含义：</b>${entityText(v.meaning || "")}</div></div>`).join("");
  };

  const role = prose(f.role);
  const where = f.where ? prose(f.where) : "";
  const io = prose(f.io);
  const params = renderParams(f.params);
  const variables = renderVariables(f.variables);
  const fsteps = (f.steps || []).map(s => {
    const ranges = parseRanges(s.l);
    let code = "";
    if (ranges.length && f.source) {
      const r = renderRange(f, ranges);
      if (r) {
        const open = r.count <= 18 ? "open" : "";
        code = `<details class="stepcode" ${open}><summary>${esc(s.l)} · ${r.count} 行</summary>` +
               `<pre class="code"><code>${r.html}</code></pre></details>`;
      }
    }
    return `<div class="step"><div class="t">${esc(s.t)} <span class="l">[${esc(s.l||"")}]</span></div>` +
           `<div class="d">${prose(s.d)}</div>${code}</div>`;
  }).join("");
  const pseudo = f.pseudocode ? `<details class="block" open><summary>核心流程伪代码</summary><div class="body"><pre class="pseudo"><code>${esc(f.pseudocode)}</code></pre></div></details>` : "";
  const tradeoffs = prose(f.tradeoffs || "—");
  const gotchas = (f.gotchas||[]).length ? `<ul class="tight">${f.gotchas.map(g=>`<li>${entityText(g)}</li>`).join("")}</ul>` : "";
  const external = entityText(f.external || "—");
  const exc = entityText(f.exc || "—");
  const fnNoteCards = (DATA.function_notes || []).filter(note => usedFnKeys.has(note.key)).map(note =>
    `<div class="fn-note"><div class="entity-head"><code>${esc(note.label || note.key)}</code></div>` +
    `<div class="fn-role"><b>作用：</b>${esc(note.role || "")}</div></div>`).join("");
  const fnNotes = fnNoteCards
    ? `<details class="block" open><summary>非节点函数释义（当前抽屉引用）</summary><div class="body">${fnNoteCards}</div></details>` : "";

  const varCount = (f.variables || []).length;
  inner.innerHTML = `
    <div class="panel-head"><h2>${esc(f.sig)}</h2><button class="close" id="closeBtn">关闭 ✕</button></div>
    <div class="loc">${esc(f.loc || "")}</div>
    <div class="panel-sticky">
      <div class="panel-tabs" role="tablist" aria-label="函数说明页面">
        <button class="panel-tab active" id="tabFlowBtn" type="button" role="tab" aria-selected="true" aria-controls="tabPageFlow">阅读流程</button>
        <button class="panel-tab" id="tabVarsBtn" type="button" role="tab" aria-selected="false" aria-controls="tabPageVariables">变量词典 <span class="tab-count">${varCount}</span></button>
      </div>
      <div class="var-return-bar" id="varReturnBar" hidden>
        <button id="varBackBtn" type="button">← 返回刚才位置</button>
        <span id="varReturnLabel" aria-live="polite"></span>
      </div>
    </div>
    <div class="mini"><svg id="miniSvg"></svg></div>
    <section class="tab-page" id="tabPageFlow" role="tabpanel" aria-labelledby="tabFlowBtn">
      <details class="block" open><summary>职责与定位</summary><div class="body role">${role}</div></details>
      ${where ? `<details class="block" open><summary>在流程中的位置</summary><div class="body">${where}</div></details>` : ""}
      <details class="block" open><summary>输入 / 输出 / 副作用</summary><div class="body">${io}</div></details>
      <details class="block" open><summary>入参 / 隐式输入详解</summary><div class="body">${params}</div></details>
      <details class="block" open><summary>实现步骤</summary><div class="body">${fsteps}</div></details>
      <details class="block"><summary>源码（实际文件 L${f.start}-${f.end}）</summary><div class="body">${codeBlock(f)}</div></details>
      ${pseudo}
      <details class="block"><summary>设计取舍</summary><div class="body">${tradeoffs}</div></details>
      <details class="block"><summary>注意事项 / 易错点</summary><div class="body">${gotchas || "—"}</div></details>
      <details class="block" open><summary>上游 / 下游</summary><div class="body">
        <div style="margin-bottom:6px"><b>上游（谁调用它）</b><div class="links">${chipList(f.up)}</div></div>
        <div><b>下游（它调用谁）</b><div class="links">${chipList(f.down)}</div></div>
      </div></details>
      ${fnNotes}
      <details class="block"><summary>外部依赖</summary><div class="body">${external}</div></details>
      <details class="block"><summary>异常与边界</summary><div class="body">${exc}</div></details>
      <div class="chips" style="margin-top:14px">
        <span class="chip">${esc(f.kind)}</span><span class="chip">${esc(f.short)}</span>
      </div>
    </section>
    <section class="tab-page" id="tabPageVariables" role="tabpanel" aria-labelledby="tabVarsBtn" hidden>
      <div class="tab-page-intro"><b>变量词典 · ${varCount} 条</b><br>这里只放变量参考，不打断阅读流程。点击正文里的变量名会自动切到本页并定位；「返回刚才位置」会回到原页面和原滚动位置。</div>
      ${variables}
    </section>`;
  const panel = document.getElementById("panel");
  const backBar = document.getElementById("varReturnBar");
  const backBtn = document.getElementById("varBackBtn");
  const backLabel = document.getElementById("varReturnLabel");
  const tabFlowBtn = document.getElementById("tabFlowBtn");
  const tabVarsBtn = document.getElementById("tabVarsBtn");
  const flowPage = document.getElementById("tabPageFlow");
  const varsPage = document.getElementById("tabPageVariables");
  backBar.hidden = true;
  backLabel.textContent = "";
  let activeVarCard = null, activeOrigin = null, activeTab = "flow";
  const focusWithoutScroll = el => {
    if (!el || typeof el.focus !== "function") return;
    try { el.focus({preventScroll:true}); } catch (_) { el.focus(); }
  };
  const setTab = (name, keepScroll) => {
    const showVars = name === "variables";
    activeTab = showVars ? "variables" : "flow";
    flowPage.hidden = showVars;
    varsPage.hidden = !showVars;
    tabFlowBtn.classList.toggle("active", !showVars);
    tabVarsBtn.classList.toggle("active", showVars);
    tabFlowBtn.setAttribute("aria-selected", String(!showVars));
    tabVarsBtn.setAttribute("aria-selected", String(showVars));
    if (!keepScroll) panel.scrollTop = 0;
  };
  const clearVarHighlight = () => {
    if (activeVarCard) {
      activeVarCard.classList.remove("var-target");
      activeVarCard.removeAttribute?.("aria-current");
    }
    if (activeOrigin) activeOrigin.classList.remove("var-origin");
    activeVarCard = null;
    activeOrigin = null;
  };
  const resetVariableNavigation = () => {
    clearVarHighlight();
    varJumpStack = [];
    backBar.hidden = true;
    backLabel.textContent = "";
  };
  const switchTabManually = name => {
    if (activeTab === name) return;
    resetVariableNavigation();
    setTab(name, false);
  };
  const jumpToVariable = (name, trigger) => {
    let target = null;
    const cards = inner.querySelectorAll ? inner.querySelectorAll("[data-var-card]") : [];
    for (const card of cards) {
      if (card.dataset.varCard === name) { target = card; break; }
    }
    if (!target) return false;
    varJumpStack.push({tab:activeTab, scrollTop: panel.scrollTop || 0, ref: trigger || null});
    clearVarHighlight();
    activeVarCard = target;
    activeOrigin = trigger || null;
    if (activeOrigin) activeOrigin.classList.add("var-origin");
    setTab("variables", true);
    const parentDetails = target.closest ? target.closest("details") : null;
    if (parentDetails) parentDetails.open = true;
    target.classList.remove("var-target");
    void target.offsetWidth;
    target.classList.add("var-target");
    target.setAttribute("aria-current", "true");
    if (typeof target.scrollIntoView === "function") {
      target.scrollIntoView({block:"center", behavior:"smooth"});
    }
    focusWithoutScroll(target);
    backBar.hidden = false;
    backLabel.textContent = `已选中变量：${name}（可继续点击其他变量）`;
    return true;
  };
  const returnToVariableOrigin = () => {
    const snapshot = varJumpStack.pop();
    if (!snapshot) return false;
    clearVarHighlight();
    const returningTo = snapshot.ref || null;
    if (returningTo) returningTo.classList.add("var-origin");
    activeOrigin = returningTo;
    setTab(snapshot.tab || "flow", true);
    backBar.hidden = varJumpStack.length === 0;
    backLabel.textContent = varJumpStack.length
      ? `已返回一步，还可继续返回 ${varJumpStack.length} 步` : "";
    panel.scrollTop = snapshot.scrollTop;
    focusWithoutScroll(returningTo);
    return true;
  };
  setTab("flow", true);
  inner.onclick = ev => {
    const ref = ev.target && ev.target.closest ? ev.target.closest(".var-ref") : null;
    if (!ref) return;
    ev.preventDefault?.();
    jumpToVariable(ref.dataset.var, ref);
  };
  inner.onkeydown = ev => {
    if (ev.key !== "Enter" && ev.key !== " ") return;
    const ref = ev.target && ev.target.closest ? ev.target.closest(".var-ref") : null;
    if (!ref) return;
    ev.preventDefault?.();
    jumpToVariable(ref.dataset.var, ref);
  };
  tabFlowBtn.onclick = () => switchTabManually("flow");
  tabVarsBtn.onclick = () => switchTabManually("variables");
  backBtn.onclick = returnToVariableOrigin;
  inner.querySelector("#closeBtn").onclick = () => select(null);
  inner.querySelectorAll("[data-goto]").forEach(a => a.addEventListener("click", () => select(a.dataset.goto)));
  renderMini(f);
}

/* ego graph: who calls this function (left), the function (center), what it calls (right) */
function renderMini(f){
  const svg = document.getElementById("miniSvg");
  if (!svg) return;
  const ups = [], downs = [];
  DATA.edges.forEach(e => {
    if (e.t === f.id) ups.push(e.s);
    if (e.s === f.id) downs.push(e.t);
  });
  const uniq = a => [...new Set(a)];
  const U = uniq(ups).slice(0, 8);
  const D = uniq(downs).slice(0, 8);
  const rows = Math.max(U.length, D.length, 1);
  const NW = 148, NH = 30, GAP = 9, PAD = 12, W = 660;
  const H = Math.max(96, rows * (NH + GAP) - GAP + PAD * 2);
  const midY = H / 2;
  const xL = PAD, xC = W / 2 - NW / 2, xR = W - PAD - NW;

  const place = (list, x) => list.map((id, i) => {
    const top = PAD + (rows - list.length) * (NH + GAP) / 2;
    return { id, x, y: top + i * (NH + GAP) };
  });
  const L = place(U, xL), R = place(D, xR);
  const stOf = id => (FUNCS[id] && STYLE[FUNCS[id].kind]) || STYLE.util;
  const labelOf = id => esc(((FUNCS[id] && FUNCS[id].name) || id)).slice(0, 20);
  let h = '<defs><marker id="mArrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">' +
          '<path d="M 0 0 L 10 5 L 0 10 z" fill="var(--edge)"/></marker></defs>';
  const edge = (x1, y1, x2, y2) => {
    const dx = Math.max(20, Math.abs(x2 - x1) * 0.35);
    h += `<path d="M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}" fill="none" ` +
         `stroke="var(--edge)" stroke-width="1.2" marker-end="url(#mArrow)"/>`;
  };
  L.forEach(n => edge(n.x + NW, n.y + NH / 2, xC, midY));
  R.forEach(n => edge(xC + NW, midY, n.x, n.y + NH / 2));

  const box = (x, y, st, label, id, isCur) => {
    const fill = isCur ? "var(--selection)" : st.fill;
    const stroke = isCur ? "var(--accent)" : st.stroke;
    return `<g ${id ? `data-fn="${id}"` : ""} class="mini-node" style="cursor:${id ? "pointer" : "default"}">` +
      `<rect x="${x}" y="${y}" width="${NW}" height="${NH}" rx="6" fill="${fill}" stroke="${stroke}" ` +
      `stroke-width="${isCur ? 2.4 : 1.3}"/>` +
      `<text class="${isCur ? "cur" : ""}" x="${x + NW / 2}" y="${y + NH / 2 + 4}" text-anchor="middle">${label}</text></g>`;
  };
  L.forEach(n => { h += box(n.x, n.y, stOf(n.id), labelOf(n.id), n.id, false); });
  R.forEach(n => { h += box(n.x, n.y, stOf(n.id), labelOf(n.id), n.id, false); });
  h += box(xC, midY - NH / 2, STYLE[f.kind] || STYLE.util, esc(f.name).slice(0, 20), "", true);

  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
  svg.innerHTML = h;
  svg.addEventListener("click", ev => {
    const g = ev.target.closest("[data-fn]");
    if (g) select(g.dataset.fn);
  });
}

function select(id){
  if (selected && byId[selected]) byId[selected].classList.remove("selected");
  selected = id;
  if (space) space.select(id);
  const panel = document.getElementById("panel");
  const sp = document.getElementById("splitter");
  if (!id) {
    panel.classList.remove("open");
    dimMode = false;
    highlight(null);
    if (sp) sp.style.display = "none";
    return;
  }
  /* if the target module is hidden, restore it so the node is visible */
  const fn = FUNCS[id];
  if (fn && fn.module && hiddenMods.has(fn.module)) {
    hiddenMods.delete(fn.module);
    if (typeof applyModuleFilter === "function") applyModuleFilter();
  }
  if (byId[id]) byId[id].classList.add("selected");
  dimMode = true;
  highlight(id);
  panel.classList.add("open");
  if (sp) sp.style.display = "";
  renderPanel(FUNCS[id]);
  panel.scrollTop = 0;
  /* keep the current viewport: selecting a node must not scroll the graph */
}

/* move viewport so the node is not outside the visible area */
function ensureVisible(id){
  const p = DATA.pos[id];
  if (!p) return;
  const cx = p[0] + p[2] / 2, cy = p[1] + p[3] / 2;
  const m = 0.12;
  if (cx < vb.x + vb.w * m || cx > vb.x + vb.w * (1 - m) ||
      cy < vb.y + vb.h * m || cy > vb.y + vb.h * (1 - m)) {
    vb.x = cx - vb.w / 2;
    vb.y = cy - vb.h / 2;
    applyVB();
  }
}

/* ---------- zoom / pan ---------- */
/* map a client point to viewBox coords, accounting for preserveAspectRatio=meet */
function viewBoxScale(r){
  return Math.min(r.width / vb.w, r.height / vb.h);
}
function svgPoint(clientX, clientY){
  const r = svg.getBoundingClientRect();
  const sc = viewBoxScale(r);
  const ox = (r.width - vb.w * sc) / 2;
  const oy = (r.height - vb.h * sc) / 2;
  return {x: vb.x + (clientX - r.left - ox) / sc,
          y: vb.y + (clientY - r.top - oy) / sc};
}
function zoomAt(factor, cx, cy){
  const nx = cx - (cx - vb.x) * factor;
  const ny = cy - (cy - vb.y) * factor;
  vb = {x:nx, y:ny, w:vb.w * factor, h:vb.h * factor};
  applyVB();
}
svg.addEventListener("wheel", ev => {
  ev.preventDefault();
  const p = svgPoint(ev.clientX, ev.clientY);
  zoomAt(ev.deltaY > 0 ? 1.12 : 0.893, p.x, p.y);
}, {passive:false});

let pan = null;
const graphwrap = document.getElementById("graphwrap");
graphwrap.addEventListener("mousedown", ev => {
  if (svg.hasAttribute("hidden") || ev.button !== 0) return;
  if (ev.target.closest(".node") || ev.target.closest(".zoomctl")) return;
  pan = {x:ev.clientX, y:ev.clientY, vb:{...vb}, moved:false};
  graphwrap.classList.add("panning");
});
window.addEventListener("mousemove", ev => {
  if (!pan) return;
  const r = svg.getBoundingClientRect();
  // 1px of mouse must move the drawing 1px: divide by the real scale
  if (Math.abs(ev.clientX - pan.x) + Math.abs(ev.clientY - pan.y) > 3) pan.moved = true;
  const sc = Math.min(r.width / pan.vb.w, r.height / pan.vb.h);
  if (!(sc > 0)) return;
  vb.x = pan.vb.x - (ev.clientX - pan.x) / sc;
  vb.y = pan.vb.y - (ev.clientY - pan.y) / sc;
  applyVB();
});
window.addEventListener("mouseup", () => {
  if (!pan) return;
  const blankClick = !pan.moved;
  pan = null;
  graphwrap.classList.remove("panning");
  /* clicking empty space restores all colors but keeps the drawer open */
  if (blankClick) { dimMode = false; highlight(null); }
});

document.querySelectorAll(".zoomctl button").forEach(b => {
  b.addEventListener("click", () => {
    const z = b.dataset.z;
    if (z === "fit") { vb = {x:VB_MAIN[0], y:VB_MAIN[1], w:VB_MAIN[2], h:VB_MAIN[3]}; applyVB(); return; }
    if (z === "all") { hiddenMods.clear(); if (typeof applyModuleFilter === "function") applyModuleFilter(); vb = {x:VB0[0], y:VB0[1], w:VB0[2], h:VB0[3]}; applyVB(); return; }
    const cx = vb.x + vb.w / 2, cy = vb.y + vb.h / 2;
    zoomAt(z === "in" ? 0.84 : 1.19, cx, cy);
  });
});

/* ---------- draggable splitter ---------- */
const splitter = document.getElementById("splitter");
const panel = document.getElementById("panel");
const root = document.documentElement;
const themeButton = document.getElementById("theme-switch");
const systemDark = window.matchMedia?.("(prefers-color-scheme: dark)");
let themePreference;
try {
  const savedTheme = localStorage.getItem("cgw-theme");
  if (savedTheme === "dark" || savedTheme === "light") themePreference = savedTheme;
} catch (e) {}

function updateTheme(){
  const theme = themePreference || (systemDark?.matches ? "dark" : "light");
  root.setAttribute("data-theme", theme);
  const next = theme === "dark" ? "浅色模式" : "深色模式";
  themeButton.textContent = next;
  themeButton.setAttribute("aria-label", "切换到" + next);
  space?.recolor();
}

themeButton.addEventListener("click", () => {
  themePreference = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
  try { localStorage.setItem("cgw-theme", themePreference); } catch (e) {}
  updateTheme();
});
systemDark?.addEventListener?.("change", updateTheme);
updateTheme();

try {
  const saved = localStorage.getItem("cgw-panelw");
  if (saved) root.style.setProperty("--panel-w", saved + "px");
} catch (e) {}

let dragW = null;
splitter.addEventListener("mousedown", ev => {
  if (!panel.classList.contains("open")) return;
  dragW = {startX: ev.clientX, w: panel.getBoundingClientRect().width};
  splitter.classList.add("dragging");
  ev.preventDefault();
});
window.addEventListener("mousemove", ev => {
  if (!dragW) return;
  const maxW = Math.max(280, window.innerWidth - 260);
  const w = Math.min(maxW, Math.max(300, dragW.w + (dragW.startX - ev.clientX)));
  root.style.setProperty("--panel-w", w + "px");
});
window.addEventListener("mouseup", () => {
  if (!dragW) return;
  dragW = null;
  splitter.classList.remove("dragging");
  try { localStorage.setItem("cgw-panelw", parseInt(getComputedStyle(root).getPropertyValue("--panel-w"))); } catch (e) {}
});

/* ---------- search / keys ---------- */
document.getElementById("search").addEventListener("input", ev => {
  query = ev.target.value.trim().toLowerCase();
  if (space) space.refresh();
  if (!query) { highlight(null); return; }
  DATA.functions.forEach(f => {
    if (byId[f.id]) byId[f.id].classList.toggle("dim", !matchesSearch(f));
  });
});
document.addEventListener("keydown", ev => { if (ev.key === "Escape") select(null); });

document.getElementById("title").textContent = DATA.title;
const st = DATA.stats || {};
document.getElementById("stats").innerHTML =
  `<span>${st.functions ?? DATA.functions.length} 个函数</span>` +
  `<span>${st.edges ?? DATA.edges.length} 条调用边</span>` +
  `<span>${st.call_sites ?? "?"} 处调用点</span>` +
  `<span>${st.unreachable ?? 0} 个不可达函数</span>` +
  (DATA.scope ? `<span class="scope">${esc(DATA.scope)}</span>` : "");

build();
const firstFn = DATA.functions.find(f => f.kind === "entry") || DATA.functions[0];

/* legend: only the kinds actually used, neutral names */
const KIND_NAME = {entry:"入口", train:"主流程", eval:"收尾", util:"工具/数据", cb:"回调"};
const usedKinds = new Set(DATA.functions.map(f => f.kind));
document.getElementById("legendItems").innerHTML = KIND_ORDER
  .filter(k => usedKinds.has(k))
  .map(k => `<span><i style="background:${STYLE[k].fill};border-color:${STYLE[k].stroke}"></i>${KIND_NAME[k]}</span>`)
  .join("");

/* module filter: hide a whole module when the graph is too big */
const MODS = [...new Set(DATA.functions.map(f => f.module).filter(Boolean))];
if (MODS.length > 1) {
  const bar = document.getElementById("modulebar");
  const counts = {};
  DATA.functions.forEach(f => { if (f.module) counts[f.module] = (counts[f.module] || 0) + 1; });
  const btn = (label, mod, extra) =>
    `<button class="mbtn ${extra||""}" data-mod="${mod}" title="${mod}">${label}</button>`;
  bar.innerHTML = btn("全部", "__all", "on") +
    MODS.map(m => btn(`${m} · ${counts[m]}`, m)).join("");
  applyModuleFilter = () => {
    DATA.functions.forEach(f => {
      const g = byId[f.id];
      if (!g) return;
      g.style.display = (f.module && hiddenMods.has(f.module)) ? "none" : "";
    });
    svg.querySelectorAll(".edge").forEach(p => {
      const s = FUNCS[p.dataset.s], t = FUNCS[p.dataset.t];
      const hide = !!((s && s.module && hiddenMods.has(s.module)) ||
                      (t && t.module && hiddenMods.has(t.module)));
      p.style.display = hide ? "none" : "";
    });
    bar.querySelectorAll(".mbtn").forEach(b => {
      if (b.dataset.mod === "__all") b.classList.toggle("off", hiddenMods.size === MODS.length);
      else b.classList.toggle("off", hiddenMods.has(b.dataset.mod));
    });
    if (space) space.refresh();
  };
  bar.addEventListener("click", ev => {
    const b = ev.target.closest(".mbtn");
    if (!b) return;
    if (b.dataset.mod === "__all") hiddenMods.clear();
    else {
      const m = b.dataset.mod;
      hiddenMods.has(m) ? hiddenMods.delete(m) : hiddenMods.add(m);
    }
    applyModuleFilter();
  });
}

function setView(view){
  const is3d = view === "3d";
  const canvas = document.getElementById("graph-3d");
  canvas.hidden = !is3d;
  // SVG elements do not reflect the HTML hidden property.
  svg.toggleAttribute("hidden", is3d);
  document.getElementById("space-controls").hidden = !is3d;
  document.getElementById("space-status").hidden = !is3d;
  document.getElementById("legend-2d").hidden = is3d;
  document.getElementById("zoom-2d").hidden = is3d;
  document.getElementById("view-2d").setAttribute("aria-pressed", String(!is3d));
  document.getElementById("view-3d").setAttribute("aria-pressed", String(is3d));
  if (is3d && pan) {
    pan = null;
    graphwrap.classList.remove("panning");
  }
  if (is3d && !space) {
    space = createCallGraph3D({
      canvas, data: DATA, selected: selected || firstFn.id, onSelect: select,
      matches: f => !hiddenMods.has(f.module) && matchesSearch(f),
    });
    if (!space) {
      document.getElementById("view-3d").disabled = true;
      setView("2d");
      return;
    }
  }
  if (is3d) space.refresh();
  else {
    space?.deactivate();
    if (!opened2d) {
      opened2d = true;
      if (!selected) select(firstFn.id);
    }
  }
}

document.getElementById("view-2d").addEventListener("click", () => setView("2d"));
document.getElementById("view-3d").addEventListener("click", () => setView("3d"));
if (DATA.view === "2d") {
  if (DATA.default_module && applyModuleFilter) {
    MODS.forEach(m => { if (m !== DATA.default_module) hiddenMods.add(m); });
    applyModuleFilter();
  }
}
setView(DATA.view);
</script>
</body>
</html>
"""


def main():
    if len(sys.argv) < 3:
        print("usage: render_html.py spec.json out.html")
        return 2
    spec_path, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    sources = {}
    for f in spec["functions"]:
        key = f.get("file") or spec["source_file"]
        f["file"] = key
        if key not in sources:
            p = Path(key)
            if not p.is_absolute():
                p = (spec_path.parent / p).resolve()
            if not p.is_file():
                print(f"source file not found: {p}")
                return 1
            sources[key] = p.read_text(encoding="utf-8")

    notes = spec.get("non_node_functions", [])
    if not isinstance(notes, list):
        print("non_node_functions must be an array")
        return 1
    note_keys = set()
    for i, note in enumerate(notes):
        if not isinstance(note, dict) or not all(
                isinstance(note.get(k), str) and note.get(k).strip()
                for k in ("key", "label", "role")):
            print(f"non_node_functions[{i}] needs non-empty key, label and role")
            return 1
        if note["key"] in note_keys:
            print(f"duplicate non_node_functions key: {note['key']}")
            return 1
        if "match" in note and (not isinstance(note["match"], list) or
                                not all(isinstance(x, str) and x for x in note["match"])):
            print(f"non_node_functions[{i}].match must be an array of non-empty strings")
            return 1
        note_keys.add(note["key"])
    authored = json.dumps(spec.get("functions", []), ensure_ascii=False)
    referenced = {m.strip() for m in re.findall(r"\[\[fn:([^\]]+)\]\]", authored)}
    unknown = sorted(referenced - note_keys)
    if unknown:
        print(f"unknown [[fn:...]] keys: {unknown}")
        return 1
    for f in spec["functions"]:
        names = {v.get("name") for v in f.get("variables", []) if isinstance(v, dict)}
        refs = {m.strip() for m in re.findall(
            r"\[\[var:([^\]]+)\]\]", json.dumps(f, ensure_ascii=False))}
        unknown_vars = sorted(refs - names)
        if unknown_vars:
            print(f"unknown [[var:...]] names in {f['id']}: {unknown_vars}")
            return 1

    ids = {f["id"] for f in spec["functions"]}
    if not ids or len(ids) != len(spec["functions"]):
        print("functions must be non-empty and have unique IDs")
        return 1
    missing = [e for e in spec["edges"] if e["s"] not in ids or e["t"] not in ids]
    if missing:
        print(f"edges reference unknown functions: {missing}")
        return 1
    for f in spec["functions"]:
        nlines = sources[f["file"]].count("\n") + 1
        if not (1 <= f["start"] <= f["end"] <= nlines):
            print(f"bad line range for {f['id']}: {f['file']} has {nlines} lines")
            return 1

    for f in spec["functions"]:
        lines = sources[f["file"]].splitlines()
        f["source"] = "\n".join(lines[f["start"] - 1:f["end"]])
        f.setdefault("loc", f"{Path(f['file']).name}:{f['start']}-{f['end']}")
        f.setdefault("kind", "util")
        f.setdefault("short", "")

    levels = call_levels([f["id"] for f in spec["functions"]], spec["edges"])
    view = spec.get("view", "3d" if len(ids) > 40 or max(levels.values()) > 4 else "2d")
    if view not in ("2d", "3d"):
        print('view must be "2d" or "3d"')
        return 1
    if spec.get("layout"):
        pos, direction = spec["layout"], spec.get("dir", "v")
    else:
        pos, direction, _ = auto_layout(spec["functions"], spec["edges"], level=levels)
    vb = spec.get("viewbox")
    if not (isinstance(vb, (list, tuple)) and len(vb) == 4
            and all(isinstance(v, (int, float)) for v in vb)):
        vb = compute_box(pos)

    # readable opening view: the subgraph reachable from the entry (3 levels deep),
    # not every level-0 node (DSA callbacks have no static caller and would all be roots)
    main_vb = vb
    if not spec.get("layout"):
        entries = [f["id"] for f in spec["functions"] if f.get("kind") == "entry"] \
                  or [n for n, lv in levels.items() if lv == 0]
        down_map = defaultdict(list)
        for e in spec["edges"]:
            down_map[e["s"]].append(e["t"])
        seen, q = set(entries), deque((e, 0) for e in entries)
        while q:
            n, d = q.popleft()
            if d >= 3:
                continue
            for t in down_map[n]:
                if t not in seen:
                    seen.add(t)
                    q.append((t, d + 1))
        ids = [n for n in seen if n in pos]
        if len(ids) >= 4:
            main_vb = [round(v) for v in compute_box({n: pos[n] for n in ids})]

    # default module: the one containing the entry; big projects open on it alone
    default_module = ""
    # only large projects open on one module; small ones fit fine as a whole
    if len(spec["functions"]) > 40 and any(f.get("module") for f in spec["functions"]):
        entry_fn = next((f for f in spec["functions"] if f.get("kind") == "entry"),
                        spec["functions"][0])
        default_module = entry_fn.get("module", "")
        members = [f["id"] for f in spec["functions"]
                   if f.get("module") == default_module and f["id"] in pos]
        if len(members) >= 2:
            bs = compute_box({n: pos[n] for n in members})
            # zoom in a bit so labels are readable on open
            w, h = bs[2] * 0.7, bs[3] * 0.7
            cx, cy = bs[0] + bs[2] / 2, bs[1] + bs[3] / 2
            main_vb = [round(cx - w / 2), round(cy - h / 2), round(w), round(h)]

    data = {
        "title": spec.get("title", ""),
        "stats": spec.get("stats", {}),
        "scope": spec.get("scope", ""),
        "functions": spec["functions"],
        "function_notes": notes,
        "edges": spec["edges"],
        "pos": pos,
        "dir": direction,
        "viewbox": vb,
        "viewbox_main": main_vb,
        "default_module": default_module,
        "levels": levels,
        "view": view,
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")

    graph_3d = Path(__file__).with_name("graph_3d.js").read_text(encoding="utf-8")
    html = (HTML.replace("__TITLE__", escape(spec.get("title", "call graph")))
                .replace("__GRAPH_3D__", graph_3d)
                .replace("__DATA__", payload))
    out_path.write_text(html, encoding="utf-8")
    print(f"ok functions={len(spec['functions'])} edges={len(spec['edges'])} "
          f"layout={'manual' if spec.get('layout') else 'auto'} view={view} bytes={len(html.encode('utf-8'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
