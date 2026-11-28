from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw

from pipeline.config import GRAPH_MANIFEST_PATH, KNOWLEDGE_DIR, REPO_ROOT
from pipeline.validate import parse_markdown_cell

PWA_VENDOR_DIR = REPO_ROOT / "pipeline" / "pwa_vendor"
DEFAULT_PWA_OUT = REPO_ROOT / "pwa_dist"


def _generate_app_icon(out_path: Path, size: int) -> None:
    """Generates a crisp geometric node-DAG app icon for Home Screen installation."""
    img = Image.new("RGBA", (size, size), (11, 15, 23, 255))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.08)
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=int(size * 0.22),
        fill=(18, 25, 38, 255),
        outline=(56, 189, 248, 255),
        width=max(2, size // 48),
    )

    # 4-Tier DAG nodes & edges motif
    pts = [
        (int(size * 0.50), int(size * 0.24), (52, 211, 153, 255)),   # Tier 1 Emerald
        (int(size * 0.30), int(size * 0.46), (251, 191, 36, 255)),   # Tier 2 Amber
        (int(size * 0.70), int(size * 0.46), (251, 191, 36, 255)),   # Tier 2 Amber
        (int(size * 0.50), int(size * 0.66), (96, 165, 250, 255)),   # Tier 3 Blue
        (int(size * 0.50), int(size * 0.81), (251, 113, 133, 255)),  # Tier 4 Rose
    ]
    edges = [(0, 1), (0, 2), (1, 3), (2, 3), (3, 4)]
    lw = max(3, size // 36)
    for u, v in edges:
        draw.line([pts[u][:2], pts[v][:2]], fill=(148, 163, 184, 210), width=lw)

    r = max(6, int(size * 0.068))
    for x, y, col in pts:
        draw.ellipse([x - r, y - r, x + r, y + r], fill=col, outline=(255, 255, 255, 230), width=max(1, size // 96))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")


PWA_INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=5, viewport-fit=cover" />
<meta name="theme-color" content="#111418" id="meta-theme-color" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
<meta name="apple-mobile-web-app-title" content="nodebox" />
<link rel="manifest" href="./manifest.webmanifest" />
<link rel="icon" type="image/png" sizes="192x192" href="./icons/icon-192.png" />
<link rel="apple-touch-icon" href="./icons/icon-192.png" />
<title>nodebox — Offline Learning DAG</title>
<link rel="stylesheet" href="./vendor/katex.min.css" />
<script src="./vendor/marked.min.js"></script>
<script src="./vendor/katex.min.js"></script>
<style>
  :root {
    --bg: #111418; --surface: #1a1e24; --surface2: #232933; --text: #e5e7eb;
    --sub: #9ca3af; --primary: #60a5fa; --primary-bg: #1e3a5f; --border: #2e3642;
    --code-bg: #171b21; --quote-bg: #172230;
  }
  body[data-theme="LIGHT"] {
    --bg: #f8fafc; --surface: #ffffff; --surface2: #f1f5f9; --text: #0f172a;
    --sub: #475569; --primary: #1d4ed8; --primary-bg: #dbeafe; --border: #cbd5e1;
    --code-bg: #f1f5f9; --quote-bg: #eff6ff;
  }
  body[data-theme="SEPIA"] {
    --bg: #fbf0d9; --surface: #f5e6c8; --surface2: #ebdcb9; --text: #2b2118;
    --sub: #5c4b37; --primary: #8b4513; --primary-bg: #edd9b4; --border: #d5c39e;
    --code-bg: #efe0c0; --quote-bg: #f2e3c4;
  }
  body[data-theme="AMOLED"] {
    --bg: #000000; --surface: #090b0e; --surface2: #12161c; --text: #f1f5f9;
    --sub: #94a3b8; --primary: #38bdf8; --primary-bg: #0c2d48; --border: #1e2630;
    --code-bg: #0b0e12; --quote-bg: #0a1520;
  }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  html, body {
    margin: 0; padding: 0; height: 100%; background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    overscroll-behavior-y: none;
  }
  .app-shell {
    max-width: 760px; margin: 0 auto; height: 100dvh; display: flex; flex-direction: column;
    background: var(--bg); position: relative; overflow: hidden;
  }
  .topbar {
    background: var(--surface);
    padding: calc(10px + env(safe-area-inset-top, 0px)) 16px 10px 16px;
    border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between; gap: 8px; z-index: 10;
  }
  .topbar-title { min-width: 0; cursor: pointer; }
  .topbar-title h1 {
    margin: 0; font-size: 17px; font-weight: 750; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .topbar-title small {
    display: block; font-size: 11.5px; color: var(--sub); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .btn {
    background: var(--surface2); color: var(--text); border: 1px solid var(--border);
    border-radius: 10px; padding: 7px 11px; font-size: 12.5px; font-weight: 600; cursor: pointer;
    display: inline-flex; align-items: center; gap: 5px; white-space: nowrap;
  }
  .btn:active { opacity: 0.78; }
  .btn.primary { background: var(--primary-bg); border-color: var(--primary); }
  .main-scroll { flex: 1; overflow-y: auto; -webkit-overflow-scrolling: touch; padding: 16px 18px 28px 18px; }
  .hero {
    background: var(--primary-bg); border: 1px solid var(--border); border-radius: 18px;
    padding: 16px; margin-bottom: 14px;
  }
  .offline-pill {
    display: inline-block; font-size: 10.5px; font-weight: 700; letter-spacing: 0.03em;
    padding: 3px 8px; border-radius: 999px; background: rgba(52,211,153,0.16); color: #34d399;
    border: 1px solid rgba(52,211,153,0.4); margin-bottom: 6px;
  }
  .card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 15px;
    padding: 15px; margin-bottom: 12px; cursor: pointer;
  }
  .card:hover { border-color: var(--primary); }
  .progress-track {
    height: 6px; width: 100%; background: var(--surface2); border-radius: 4px; overflow: hidden; margin: 9px 0 12px;
  }
  .progress-fill { height: 100%; background: var(--primary); border-radius: 4px; transition: width 0.2s; }
  .tier-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; }
  .tier-pill {
    border-radius: 9px; padding: 6px 4px; text-align: center; font-size: 11px; font-weight: 700;
  }
  .t1 { background: rgba(52,211,153,0.14); color: #10b981; border: 1px solid rgba(52,211,153,0.4); }
  .t2 { background: rgba(251,191,36,0.14); color: #d97706; border: 1px solid rgba(251,191,36,0.4); }
  .t3 { background: rgba(96,165,250,0.14); color: #3b82f6; border: 1px solid rgba(96,165,250,0.4); }
  .t4 { background: rgba(251,113,133,0.14); color: #f43f5e; border: 1px solid rgba(251,113,133,0.4); }
  body[data-theme="DARK"] .t1, body[data-theme="AMOLED"] .t1 { color: #34d399; }
  body[data-theme="DARK"] .t2, body[data-theme="AMOLED"] .t2 { color: #fbbf24; }
  body[data-theme="DARK"] .t3, body[data-theme="AMOLED"] .t3 { color: #60a5fa; }
  body[data-theme="DARK"] .t4, body[data-theme="AMOLED"] .t4 { color: #fb7185; }

  .chip-row { display: flex; flex-wrap: wrap; gap: 7px; margin: 8px 0; }
  .chip {
    background: var(--surface2); border: 1px solid var(--border); color: var(--text);
    border-radius: 999px; padding: 6px 12px; font-size: 12px; font-weight: 600; cursor: pointer;
  }
  .chip.active { background: var(--primary-bg); border-color: var(--primary); color: var(--primary); }
  .chip.portal { border-style: dashed; border-color: var(--primary); color: var(--primary); background: transparent; }

  /* Interactive 2D Pan/Scroll SVG DAG Viewport */
  .dag-canvas-box {
    width: 100%; height: calc(100dvh - 175px); min-height: 420px; overflow: auto;
    border: 1px solid var(--border); border-radius: 14px; background: var(--bg);
    -webkit-overflow-scrolling: touch; position: relative;
  }
  .reader-body {
    font-size: var(--font-sp, 17.5px); line-height: 1.62; word-wrap: break-word;
  }
  .reader-body h2 { font-size: 1.24em; margin-top: 1.4em; margin-bottom: 0.5em; }
  .reader-body h3 { font-size: 1.08em; margin-top: 1.2em; margin-bottom: 0.4em; }
  .reader-body pre {
    background: var(--code-bg); border: 1px solid var(--border); border-radius: 12px;
    padding: 13px; overflow-x: auto; -webkit-overflow-scrolling: touch; font-size: 13.5px; line-height: 1.45;
  }
  .reader-body code {
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    background: var(--code-bg); padding: 2px 5px; border-radius: 5px; font-size: 0.88em;
  }
  .reader-body pre code { padding: 0; background: transparent; }
  .reader-body table {
    width: 100%; border-collapse: collapse; margin: 14px 0; font-size: 0.88em; display: block; overflow-x: auto;
  }
  .reader-body th, .reader-body td {
    border: 1px solid var(--border); padding: 8px 10px; text-align: left;
  }
  .reader-body th { background: var(--code-bg); }
  .reader-body blockquote {
    margin: 14px 0; padding: 11px 15px; background: var(--quote-bg);
    border-left: 3.5px solid var(--primary); border-radius: 9px;
  }
  .katex-display { overflow-x: auto; overflow-y: hidden; padding: 6px 0; }
  .cite-badge {
    color: var(--primary); font-weight: 700; cursor: pointer; padding: 0 2px;
    text-decoration: none; border-bottom: 1.5px dotted var(--primary);
  }
  .bottom-bar {
    background: var(--surface); border-top: 1px solid var(--border);
    padding: 10px 16px calc(10px + env(safe-area-inset-bottom, 0px)) 16px;
    display: flex; justify-content: space-between; align-items: center; gap: 10px; z-index: 10;
  }
  .backdrop {
    position: absolute; inset: 0; background: rgba(0,0,0,0.52); z-index: 25;
  }
  .drawer {
    position: absolute; inset: auto 0 0 0; max-height: 78%; background: var(--surface);
    border-top: 2px solid var(--primary); border-radius: 22px 22px 0 0;
    padding: 16px 16px calc(20px + env(safe-area-inset-bottom, 0px)) 16px;
    overflow-y: auto; z-index: 30; box-shadow: 0 -16px 42px rgba(0,0,0,0.55);
  }
  .excerpt-box {
    background: var(--quote-bg); border-radius: 10px; padding: 11px; margin-top: 8px;
    font-style: italic; font-size: 13.5px; line-height: 1.5; border: 1px solid var(--border);
  }
  input.search-in {
    width: 100%; padding: 11px 13px; border-radius: 12px; border: 1px solid var(--border);
    background: var(--surface); color: var(--text); font-size: 15px; margin-bottom: 8px;
  }
  .settings-box {
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 12px 14px; margin-bottom: 14px;
  }
</style>
</head>
<body data-theme="DARK">
<div class="app-shell">
  <div class="topbar" id="topbar"></div>
  <div class="main-scroll" id="main">
    <div style="padding:40px 0;text-align:center;color:var(--sub)">Loading offline progressive DAG…</div>
  </div>
  <div id="bottom"></div>
  <div id="drawer-host"></div>
</div>

<script>
let MANIFEST = null;
let NODES_BY_ID = {};
let TOPIC_PACKS = {};
let UNDERSTOOD = new Set(JSON.parse(localStorage.getItem("nb_understood") || "[]"));
let LAST_OPENED = localStorage.getItem("nb_last_opened") || "";
let THEME = localStorage.getItem("nb_theme") || "DARK";
let FONT_SP = parseFloat(localStorage.getItem("nb_font") || "17.5");
let DAG_MODE = localStorage.getItem("nb_dag_mode") || "CANVAS"; // CANVAS | LIST
let SW_STATUS = "Caching for offline use…";
let CURRENT_CELL = null;
let SHOW_TYPO = false;
let SEARCH_TOPIC = "";
let SEARCH_TIER = 0;

function applyAppearance() {
  document.body.setAttribute("data-theme", THEME);
  document.documentElement.style.setProperty("--font-sp", FONT_SP + "px");
  const themeColors = { LIGHT: "#ffffff", SEPIA: "#f5e6c8", DARK: "#1a1e24", AMOLED: "#000000" };
  document.getElementById("meta-theme-color").setAttribute("content", themeColors[THEME] || "#111418");
}
applyAppearance();

function saveProgress() {
  localStorage.setItem("nb_understood", JSON.stringify([...UNDERSTOOD]));
}

async function ensureTopicPack(topicSlug) {
  if (!TOPIC_PACKS[topicSlug]) {
    const r = await fetch(`./data/topic_${topicSlug}.json`);
    TOPIC_PACKS[topicSlug] = await r.json();
  }
  return TOPIC_PACKS[topicSlug];
}

async function preloadAllPacksInBackground() {
  if (!MANIFEST) return;
  for (const t of MANIFEST.topics) {
    try { await ensureTopicPack(t.topic_slug); } catch (_) {}
  }
  SW_STATUS = `✓ 100% Offline Ready (${MANIFEST.total_nodes} cells cached)`;
  const badge = document.getElementById("sw-pill");
  if (badge) badge.textContent = SW_STATUS;
}

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./sw.js").then(() => {
      SW_STATUS = "✓ Offline Service Worker Active";
      const badge = document.getElementById("sw-pill");
      if (badge) badge.textContent = SW_STATUS;
    }).catch(() => {});
  });
}

async function boot() {
  const res = await fetch("./data/manifest.json");
  MANIFEST = await res.json();
  MANIFEST.nodes.forEach(n => { NODES_BY_ID[n.id] = n; });
  routeFromHash();
  window.addEventListener("hashchange", routeFromHash);
  preloadAllPacksInBackground();
}

function routeFromHash() {
  const h = decodeURIComponent(location.hash || "");
  if (h.startsWith("#/dag/")) {
    showDag(h.slice(6));
  } else if (h.startsWith("#/cell/")) {
    openReader(h.slice(7));
  } else if (h.startsWith("#/search")) {
    showSearch();
  } else {
    showHub();
  }
}

function navTo(hash) {
  if (location.hash === hash) routeFromHash();
  else location.hash = hash;
}

function renderTopbar(title="nodebox", subtitle=null, backHash=null, extraRight="") {
  const sub = subtitle || `${MANIFEST.total_nodes} empirically balanced cells · ${THEME}`;
  document.getElementById("topbar").innerHTML = `
    <div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1">
      ${backHash !== null ? `<button class="btn" onclick="navTo('${backHash}')">←</button>` : ""}
      <div class="topbar-title" onclick="navTo('#/')">
        <h1>${title}</h1>
        <small>${sub}</small>
      </div>
    </div>
    <div style="display:flex;gap:6px;align-items:center">
      ${extraRight}
      <button class="btn" onclick="navTo('#/search')" title="Search">🔍</button>
      <button class="btn" onclick="cycleTheme()" title="Switch Theme">${THEME}</button>
    </div>`;
}

function cycleTheme() {
  const modes = ["LIGHT", "SEPIA", "DARK", "AMOLED"];
  THEME = modes[(modes.indexOf(THEME) + 1) % modes.length];
  localStorage.setItem("nb_theme", THEME);
  applyAppearance();
  routeFromHash();
}

function showHub() {
  document.getElementById("bottom").innerHTML = "";
  document.getElementById("drawer-host").innerHTML = "";
  renderTopbar();

  const starter = (LAST_OPENED && NODES_BY_ID[LAST_OPENED])
    || MANIFEST.nodes.find(n => !UNDERSTOOD.has(n.id) && n.depth_tier === 1)
    || MANIFEST.nodes[0];

  let html = `
    <div class="hero">
      <div class="offline-pill" id="sw-pill">${SW_STATUS}</div>
      <div style="font-size:17px;font-weight:750;margin:4px 0">${starter.title}</div>
      <div style="font-size:12.5px;opacity:0.88;margin-bottom:12px">
        ${starter.topic} · Tier ${starter.depth_tier} (${starter.depth_label}) · ${starter.read_time_mins} min read
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:8px">
        <button class="btn primary" onclick="navTo('#/cell/${starter.id}')">▶ Continue Reading</button>
        <button class="btn" onclick="jumpRandom()">🧭 Jump Anywhere</button>
      </div>
    </div>
    <div style="margin-bottom:12px">
      <div style="font-size:12px;color:var(--sub);font-weight:600;margin-bottom:6px">
        Jump Directly Into Any Depth Tier (All 556 Nodes Unlocked)
      </div>
      <div class="chip-row">
        <span class="chip" onclick="SEARCH_TIER=1;navTo('#/search')">T1 · Overview</span>
        <span class="chip" onclick="SEARCH_TIER=2;navTo('#/search')">T2 · Idea</span>
        <span class="chip" onclick="SEARCH_TIER=3;navTo('#/search')">T3 · Details</span>
        <span class="chip" onclick="SEARCH_TIER=4;navTo('#/search')">T4 · Engineering</span>
      </div>
    </div>`;

  for (const t of MANIFEST.topics) {
    const tNodes = MANIFEST.nodes.filter(n => n.topic_slug === t.topic_slug);
    const done = tNodes.filter(n => UNDERSTOOD.has(n.id)).length;
    const pct = t.total_nodes > 0 ? Math.round((done / t.total_nodes) * 100) : 0;
    const tierBoxes = [1,2,3,4].map(tr => {
      const tot = tNodes.filter(n => n.depth_tier === tr).length;
      const dn = tNodes.filter(n => n.depth_tier === tr && UNDERSTOOD.has(n.id)).length;
      const lbl = {1:"Overview",2:"Idea",3:"Details",4:"Eng"}[tr];
      return `<div class="tier-pill t${tr}">T${tr} ${lbl}<br>${dn}/${tot}</div>`;
    }).join("");
    html += `
      <div class="card" onclick="navTo('#/dag/${t.topic_slug}')">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
          <strong style="font-size:16px">${t.title}</strong>
          <span style="font-size:12px;color:var(--primary);font-weight:700">${done}/${t.total_nodes} (${pct}%)</span>
        </div>
        <div style="font-size:12.5px;color:var(--sub);margin-top:4px">${t.subtitle}</div>
        <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
        <div class="tier-grid">${tierBoxes}</div>
      </div>`;
  }
  document.getElementById("main").innerHTML = html;
}

function jumpRandom() {
  const pick = MANIFEST.nodes[Math.floor(Math.random() * MANIFEST.nodes.length)];
  navTo(`#/cell/${pick.id}`);
}

function toggleDagMode() {
  DAG_MODE = DAG_MODE === "CANVAS" ? "LIST" : "CANVAS";
  localStorage.setItem("nb_dag_mode", DAG_MODE);
  routeFromHash();
}

function showDag(topicSlug) {
  document.getElementById("bottom").innerHTML = "";
  document.getElementById("drawer-host").innerHTML = "";
  const tInfo = MANIFEST.topics.find(t => t.topic_slug === topicSlug) || MANIFEST.topics[0];
  const tNodes = MANIFEST.nodes.filter(n => n.topic_slug === tInfo.topic_slug);
  const modeToggleBtn = `<button class="btn" onclick="toggleDagMode()">${DAG_MODE === "CANVAS" ? "☰ List" : "❖ 2D DAG"}</button>`;
  renderTopbar(tInfo.title, `${tNodes.length} unlocked nodes · T1 → T4`, "#/", modeToggleBtn);

  if (DAG_MODE === "CANVAS") {
    renderInteractiveSvgDag(tInfo, tNodes);
  } else {
    renderTieredListDag(tNodes);
  }
}

function renderInteractiveSvgDag(tInfo, tNodes) {
  const cardW = 210, cardH = 84;
  const xs = tNodes.map(n => n.layout.x_dp);
  const ys = tNodes.map(n => n.layout.y_dp);
  const minX = Math.min(...xs) - cardW;
  const maxX = Math.max(...xs) + cardW;
  const minY = 20;
  const maxY = Math.max(...ys) + cardH + 90;
  const width = Math.max(760, maxX - minX);
  const height = maxY - minY;
  const offsetX = -minX;

  const tierColors = { 1: "#10b981", 2: "#f59e0b", 3: "#3b82f6", 4: "#f43f5e" };
  const tierNames = {
    1: "TIER 1 · OVERVIEW (30,000-FT MAP)",
    2: "TIER 2 · IDEA (CORE INTUITION & WHY)",
    3: "TIER 3 · DETAILS (MECHANICS & MATH)",
    4: "TIER 4 · ENGINEERING (PRODUCTION & SYSTEMS)"
  };

  let bandsSvg = "";
  for (const t of [1,2,3,4]) {
    const grp = tNodes.filter(n => n.depth_tier === t);
    if (!grp.length) continue;
    const bTop = Math.min(...grp.map(n => n.layout.y_dp)) - cardH * 0.72;
    const bBot = Math.max(...grp.map(n => n.layout.y_dp)) + cardH * 0.92;
    const col = tierColors[t];
    bandsSvg += `
      <rect x="0" y="${bTop}" width="${width}" height="${bBot - bTop}" fill="${col}" fill-opacity="0.06" />
      <text x="16" y="${bTop + 18}" fill="${col}" font-size="11" font-weight="800">${tierNames[t]}</text>`;
  }

  const localMap = Object.fromEntries(tNodes.map(n => [n.id, n]));
  let edgesSvg = "";
  for (const src of tNodes) {
    const x1 = src.layout.x_dp + offsetX;
    const y1 = src.layout.y_dp + cardH / 2;
    for (const tid of src.leads_to) {
      const dst = localMap[tid];
      if (!dst) continue;
      const x2 = dst.layout.x_dp + offsetX;
      const y2 = dst.layout.y_dp - cardH / 2;
      const my = (y1 + y2) / 2;
      edgesSvg += `<path d="M ${x1} ${y1} C ${x1} ${my}, ${x2} ${my}, ${x2} ${y2}" stroke="#64748b" stroke-opacity="0.55" stroke-width="2" fill="none" marker-end="url(#arrow)" />`;
    }
  }

  let nodesSvg = "";
  for (const n of tNodes) {
    const cx = n.layout.x_dp + offsetX;
    const cy = n.layout.y_dp;
    const x = cx - cardW / 2;
    const y = cy - cardH / 2;
    const col = tierColors[n.depth_tier];
    const done = UNDERSTOOD.has(n.id);
    const unreadP = n.prerequisites.filter(p => !UNDERSTOOD.has(p)).length;
    const t1 = n.title.length > 27 ? n.title.slice(0, 26) + "…" : n.title;
    const t2 = n.title.length > 27 ? n.title.slice(26, 52) + (n.title.length > 52 ? "…" : "") : "";
    const statusText = done ? "✓ Understood" : (unreadP > 0 ? `${unreadP} prereq(s) · Unlocked` : "Ready · Tap to read");

    nodesSvg += `
      <g style="cursor:pointer" onclick="navTo('#/cell/${n.id}')">
        <rect x="${x}" y="${y}" width="${cardW}" height="${cardH}" rx="13" fill="var(--surface)" stroke="${col}" stroke-width="${done ? 2.8 : 1.6}" />
        <text x="${x + 11}" y="${y + 18}" fill="${col}" font-size="10.5" font-weight="700">T${n.depth_tier} ${n.depth_label} · ${n.read_time_mins}m</text>
        <text x="${x + 11}" y="${y + 38}" fill="var(--text)" font-size="12" font-weight="700">${escapeXml(t1)}</text>
        ${t2 ? `<text x="${x + 11}" y="${y + 54}" fill="var(--text)" font-size="12" font-weight="700">${escapeXml(t2)}</text>` : ""}
        <text x="${x + 11}" y="${y + cardH - 10}" fill="var(--sub)" font-size="10">${statusText}</text>
      </g>`;

    if (n.cross_topic_links.length > 0) {
      const cid = n.cross_topic_links[0];
      const tgt = NODES_BY_ID[cid];
      if (tgt) {
        const px = cx - cardW * 0.44, py = y + cardH + 6, pw = cardW * 0.88;
        nodesSvg += `
          <g style="cursor:pointer" onclick="navTo('#/cell/${cid}')">
            <rect x="${px}" y="${py}" width="${pw}" height="24" rx="8" fill="var(--surface2)" stroke="${col}" stroke-width="1.4" stroke-dasharray="6,4" />
            <text x="${px + 8}" y="${py + 15}" fill="${col}" font-size="10" font-weight="700">⇄ Portal: ${escapeXml(tgt.topic)} T${tgt.depth_tier}</text>
          </g>`;
      }
    }
  }

  document.getElementById("main").innerHTML = `
    <div style="font-size:12px;color:var(--sub);margin-bottom:8px;display:flex;justify-content:space-between">
      <span>Swipe 2D map freely · Tap any node or dashed ⇄ portal</span>
      <span>100% Unlocked</span>
    </div>
    <div class="dag-canvas-box" id="dag-scroll">
      <svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b" />
          </marker>
        </defs>
        ${bandsSvg}
        ${edgesSvg}
        ${nodesSvg}
      </svg>
    </div>`;

  // Center horizontal scroll onto Tier 1 start
  const scroller = document.getElementById("dag-scroll");
  if (scroller && tNodes.length) {
    const firstX = tNodes[0].layout.x_dp + offsetX;
    scroller.scrollLeft = Math.max(0, firstX - scroller.clientWidth / 2);
  }
}

function escapeXml(s) {
  return s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

function renderTieredListDag(tNodes) {
  const labels = {
    1: "TIER 1 · OVERVIEW (30,000-FT MAP)",
    2: "TIER 2 · IDEA (CORE INTUITION & WHY)",
    3: "TIER 3 · DETAILS (MECHANICS & MATH)",
    4: "TIER 4 · ENGINEERING (PRODUCTION & SYSTEMS)"
  };
  let html = "";
  for (const tier of [1,2,3,4]) {
    const group = tNodes.filter(n => n.depth_tier === tier);
    html += `<div style="margin:12px 0 8px" class="tier-pill t${tier}">${labels[tier]} (${group.length})</div>`;
    for (const n of group) {
      const unreadP = n.prerequisites.filter(p => !UNDERSTOOD.has(p)).length;
      const portals = n.cross_topic_links.map(cid => {
        const tgt = NODES_BY_ID[cid];
        return tgt ? `<span class="chip portal" onclick="event.stopPropagation();navTo('#/cell/${cid}')">⇄ ${tgt.topic} T${tgt.depth_tier}</span>` : "";
      }).join("");
      html += `
        <div class="card" onclick="navTo('#/cell/${n.id}')">
          <div style="display:flex;justify-content:space-between;font-size:11.5px;color:var(--sub)">
            <span>${UNDERSTOOD.has(n.id) ? "✓ Understood" : (unreadP > 0 ? unreadP + " unread prereq(s) · Unlocked" : "Ready")}</span>
            <span>${n.read_time_mins} min read</span>
          </div>
          <div style="font-weight:650;margin-top:5px">${n.title}</div>
          ${portals ? `<div class="chip-row">${portals}</div>` : ""}
        </div>`;
    }
  }
  document.getElementById("main").innerHTML = html;
}

function renderMarkdownWithMath(mdText) {
  const codeBlocks = [];
  let s = mdText.replace(/```[\s\S]*?```/g, m => {
    codeBlocks.push(m);
    return `@@CODEBLOCK_${codeBlocks.length - 1}@@`;
  });
  const inlineCodes = [];
  s = s.replace(/`[^`\n]+`/g, m => {
    inlineCodes.push(m);
    return `@@INLINECODE_${inlineCodes.length - 1}@@`;
  });
  s = s.replace(/\$\$([\s\S]+?)\$\$/g, (_, expr) => {
    try { return katex.renderToString(expr.trim(), { displayMode: true, throwOnError: false }); }
    catch { return expr; }
  });
  s = s.replace(/(?<!\\)\$([^$\n]+?)\$/g, (_, expr) => {
    try { return katex.renderToString(expr.trim(), { displayMode: false, throwOnError: false }); }
    catch { return expr; }
  });
  s = s.replace(/(?<![a-zA-Z0-9_])\[(\d{1,2})\](?!\()/g, (_, r) =>
    `<a class="cite-badge" onclick="openProvenance(${r})">[${r}]</a>`
  );
  inlineCodes.forEach((c, i) => { s = s.replace(`@@INLINECODE_${i}@@`, c); });
  codeBlocks.forEach((c, i) => { s = s.replace(`@@CODEBLOCK_${i}@@`, c); });
  return marked.parse(s);
}

async function openReader(nodeId) {
  document.getElementById("drawer-host").innerHTML = "";
  const meta = NODES_BY_ID[nodeId];
  if (!meta) { showHub(); return; }

  LAST_OPENED = nodeId;
  localStorage.setItem("nb_last_opened", nodeId);

  const pack = await ensureTopicPack(meta.topic_slug);
  CURRENT_CELL = pack[nodeId];
  const fm = CURRENT_CELL.frontmatter;

  const fontBtn = `<button class="btn" onclick="SHOW_TYPO=!SHOW_TYPO;openReader('${nodeId}')">Aa</button>`;
  renderTopbar(fm.topic, `DAG Map · T${fm.depth_tier} ${fm.depth_label}`, `#/dag/${fm.topic_slug}`, fontBtn);

  const prereqObjs = fm.prerequisites.map(id => NODES_BY_ID[id]).filter(Boolean);
  const nextObjs = fm.leads_to.map(id => NODES_BY_ID[id]).filter(Boolean);
  const stepDown = prereqObjs.filter(x => x.depth_tier < fm.depth_tier).sort((a,b)=>b.depth_tier-a.depth_tier)[0] || prereqObjs[0];
  const goDeeper = nextObjs.filter(x => x.depth_tier > fm.depth_tier).sort((a,b)=>a.depth_tier-b.depth_tier)[0] || nextObjs[0];

  let chips = "";
  if (stepDown) chips += `<button class="chip" onclick="navTo('#/cell/${stepDown.id}')">↑ Step Down a Tier (T${stepDown.depth_tier} ${stepDown.depth_label})</button>`;
  if (goDeeper) chips += `<button class="chip" onclick="navTo('#/cell/${goDeeper.id}')">↓ Go Deeper (T${goDeeper.depth_tier} ${goDeeper.depth_label})</button>`;
  for (const cid of fm.cross_topic_links) {
    const t = NODES_BY_ID[cid];
    if (t) chips += `<button class="chip portal" onclick="navTo('#/cell/${cid}')">⇄ ${t.topic} (T${t.depth_tier})</button>`;
  }

  const typoPanel = SHOW_TYPO ? `
    <div class="settings-box">
      <div style="font-size:12px;font-weight:700;margin-bottom:6px">Reading Theme</div>
      <div class="chip-row">
        ${["LIGHT","SEPIA","DARK","AMOLED"].map(m =>
          `<span class="chip ${THEME===m?'active':''}" onclick="THEME='${m}';localStorage.setItem('nb_theme',THEME);applyAppearance();openReader('${nodeId}')">${m}</span>`
        ).join("")}
      </div>
      <div style="font-size:12px;font-weight:700;margin-top:8px">
        Body Font Size: <span id="sp-lbl">${FONT_SP}</span>px (1.6x line height)
      </div>
      <input type="range" min="14" max="24" step="0.5" value="${FONT_SP}" style="width:100%"
        oninput="FONT_SP=parseFloat(this.value);localStorage.setItem('nb_font',FONT_SP);applyAppearance();document.getElementById('sp-lbl').textContent=FONT_SP">
    </div>` : "";

  const mainEl = document.getElementById("main");
  mainEl.scrollTop = 0;
  mainEl.innerHTML = `
    ${typoPanel}
    <div style="display:flex;gap:8px;align-items:center;margin-bottom:10px">
      <span class="tier-pill t${fm.depth_tier}" style="padding:4px 10px">Tier ${fm.depth_tier} · ${fm.depth_label}</span>
      <span style="font-size:12px;color:var(--sub);background:var(--surface2);padding:4px 10px;border-radius:8px">${fm.read_time_mins} min read</span>
    </div>
    <h2 style="margin:4px 0 10px;line-height:1.28;font-size:22px">${fm.title}</h2>
    <div class="chip-row">${chips}</div>
    <hr style="border:none;border-top:1px solid var(--border);margin:14px 0">
    <div class="reader-body">${renderMarkdownWithMath(CURRENT_CELL.body)}</div>`;

  renderBottomBar();
}

function renderBottomBar() {
  const fm = CURRENT_CELL.frontmatter;
  const done = UNDERSTOOD.has(fm.id);
  document.getElementById("bottom").innerHTML = `
    <div class="bottom-bar">
      <button class="btn primary" onclick="openProvenance(null)">📚 Verified Sources (${fm.sources.length})</button>
      <button class="btn" onclick="toggleDone('${fm.id}')">${done ? "✓ Understood" : "○ Mark Understood"}</button>
    </div>`;
}

function toggleDone(id) {
  if (UNDERSTOOD.has(id)) UNDERSTOOD.delete(id); else UNDERSTOOD.add(id);
  saveProgress();
  renderBottomBar();
}

function closeDrawer() {
  document.getElementById("drawer-host").innerHTML = "";
}

function openProvenance(focusRef) {
  const srcs = CURRENT_CELL.frontmatter.sources.slice().sort((a,b) =>
    (a.ref === focusRef ? -1 : b.ref === focusRef ? 1 : a.ref - b.ref)
  );
  const cards = srcs.map(s => `
    <div class="card" style="cursor:default;border-width:${s.ref===focusRef?'2px':'1px'};border-color:${s.ref===focusRef?'var(--primary)':'var(--border)'}">
      <div style="font-weight:750;font-size:14px">[${s.ref}] ${s.title}</div>
      <div style="font-size:12px;color:var(--primary);font-weight:600;margin:4px 0">Location: ${s.location}</div>
      <div style="font-size:12.5px;color:var(--sub)">${s.note}</div>
      <div class="excerpt-box">
        <div style="font-style:normal;font-size:10.5px;font-weight:800;color:var(--primary);margin-bottom:4px">VERBATIM OFFLINE RAG EXCERPT</div>
        “${s.excerpt}”
      </div>
      <div style="font-size:11.5px;color:var(--sub);margin-top:8px;word-break:break-all">${s.url}</div>
    </div>`).join("");

  document.getElementById("drawer-host").innerHTML = `
    <div class="backdrop" onclick="closeDrawer()"></div>
    <div class="drawer">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
        <div>
          <strong style="font-size:15px">Offline Provenance & RAG Excerpts</strong>
          <div style="font-size:11.5px;color:var(--sub)">${focusRef ? `Focused on inline citation [${focusRef}]` : `${srcs.length} verified primary sources`}</div>
        </div>
        <button class="btn" onclick="closeDrawer()">✕ Close</button>
      </div>
      ${cards}
    </div>`;
}

function showSearch() {
  document.getElementById("bottom").innerHTML = "";
  document.getElementById("drawer-host").innerHTML = "";
  renderTopbar("Offline Full-Text Search", `${MANIFEST.total_nodes} cells indexed`, "#/");

  const topicChips = [
    ["", "All Topics"],
    ...MANIFEST.topics.map(t => [t.topic_slug, t.title])
  ].map(([slug, lbl]) =>
    `<span class="chip ${SEARCH_TOPIC===slug?'active':''}" onclick="SEARCH_TOPIC='${slug}';showSearch()">${lbl}</span>`
  ).join("");

  const tierChips = [
    [0, "Any Tier"], [1, "T1 Overview"], [2, "T2 Idea"], [3, "T3 Details"], [4, "T4 Eng"]
  ].map(([tr, lbl]) =>
    `<span class="chip ${SEARCH_TIER===tr?'active':''}" onclick="SEARCH_TIER=${tr};showSearch()">${lbl}</span>`
  ).join("");

  document.getElementById("main").innerHTML = `
    <input class="search-in" id="q-in" placeholder="Search concepts, equations, MLA, RoPE, JSON-RPC, excerpts…" oninput="executeSearch(this.value)">
    <div class="chip-row">${topicChips}</div>
    <div class="chip-row" style="margin-bottom:12px">${tierChips}</div>
    <div id="search-results"></div>`;
  executeSearch("");
}

function executeSearch(q) {
  const ql = q.trim().toLowerCase();
  const hits = [];
  for (const n of MANIFEST.nodes) {
    if (SEARCH_TOPIC && n.topic_slug !== SEARCH_TOPIC) continue;
    if (SEARCH_TIER && n.depth_tier !== SEARCH_TIER) continue;
    if (ql) {
      let match = n.title.toLowerCase().includes(ql) || n.topic.toLowerCase().includes(ql) || n.id.toLowerCase().includes(ql);
      if (!match && TOPIC_PACKS[n.topic_slug] && TOPIC_PACKS[n.topic_slug][n.id]) {
        const cell = TOPIC_PACKS[n.topic_slug][n.id];
        match = cell.body.toLowerCase().includes(ql)
          || cell.frontmatter.sources.some(s => s.title.toLowerCase().includes(ql) || s.excerpt.toLowerCase().includes(ql));
      }
      if (!match) continue;
    }
    hits.push(n);
    if (hits.length >= 120) break;
  }

  document.getElementById("search-results").innerHTML = hits.map(n => `
    <div class="card" onclick="navTo('#/cell/${n.id}')">
      <div style="display:flex;justify-content:space-between;align-items:center;font-size:11.5px">
        <span class="tier-pill t${n.depth_tier}" style="padding:2px 8px">T${n.depth_tier} ${n.depth_label}</span>
        <span style="color:var(--sub)">${UNDERSTOOD.has(n.id) ? "✓ · " : ""}${n.topic} · ${n.read_time_mins}m</span>
      </div>
      <div style="font-weight:650;margin-top:6px">${n.title}</div>
    </div>`).join("") || `<div style="color:var(--sub);padding:20px;text-align:center">No matching cells.</div>`;
}

boot();
</script>
</body>
</html>
"""


def build_offline_pwa(
    knowledge_dir: Path = KNOWLEDGE_DIR,
    manifest_path: Path = GRAPH_MANIFEST_PATH,
    vendor_dir: Path = PWA_VENDOR_DIR,
    out_dir: Path = DEFAULT_PWA_OUT,
) -> dict:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "data").mkdir(parents=True, exist_ok=True)
    (out_dir / "vendor").mkdir(parents=True, exist_ok=True)
    (out_dir / "icons").mkdir(parents=True, exist_ok=True)

    # 1. Copy manifest.json and compile compact per-topic packs
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    (out_dir / "data" / "manifest.json").write_text(
        json.dumps(manifest, separators=(",", ":")),
        encoding="utf-8",
    )

    by_topic: dict[str, dict[str, dict]] = defaultdict(dict)
    for node_meta in manifest["nodes"]:
        nid = node_meta["id"]
        t_slug = node_meta["topic_slug"]
        md_path = knowledge_dir / t_slug / f"{nid}.md"
        fm, body = parse_markdown_cell(md_path)
        by_topic[t_slug][nid] = {"frontmatter": fm, "body": body}

    for t_slug, pack in by_topic.items():
        (out_dir / "data" / f"topic_{t_slug}.json").write_text(
            json.dumps(pack, separators=(",", ":")),
            encoding="utf-8",
        )

    # 2. Copy self-hosted Marked + KaTeX + woff2 math fonts
    shutil.copytree(vendor_dir, out_dir / "vendor", dirs_exist_ok=True)

    # 3. Generate Home-Screen PNG icons + .nojekyll
    _generate_app_icon(out_dir / "icons" / "icon-192.png", 192)
    _generate_app_icon(out_dir / "icons" / "icon-512.png", 512)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    # 4. Write Web App Manifest
    webmanifest = {
        "name": "nodebox — Offline Learning DAG",
        "short_name": "nodebox",
        "description": "100% offline 4-tier progressive learning DAG with LaTeX math and verbatim RAG provenance.",
        "start_url": "./",
        "scope": "./",
        "display": "standalone",
        "background_color": "#111418",
        "theme_color": "#111418",
        "orientation": "portrait-primary",
        "icons": [
            {"src": "./icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "./icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        ],
    }
    (out_dir / "manifest.webmanifest").write_text(
        json.dumps(webmanifest, indent=2) + "\n",
        encoding="utf-8",
    )

    # 5. Write index.html
    (out_dir / "index.html").write_text(PWA_INDEX_HTML.lstrip(), encoding="utf-8")

    # 6. Build deterministic versioned Service Worker pre-caching EVERY asset for 100% offline use
    all_assets: list[str] = ["./"]
    hasher = hashlib.sha256()
    for f in sorted(out_dir.rglob("*")):
        if f.is_file() and f.name not in (".nojekyll", "sw.js"):
            rel = "./" + f.relative_to(out_dir).as_posix()
            all_assets.append(rel)
            hasher.update(f.read_bytes())

    cache_version = f"nodebox-pwa-{hasher.hexdigest()[:10]}"
    sw_js = f"""const CACHE_NAME = "{cache_version}";
const PRECACHE_ASSETS = {json.dumps(all_assets, indent=2)};

self.addEventListener("install", event => {{
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => cache.addAll(PRECACHE_ASSETS)).then(() => self.skipWaiting())
  );
}});

self.addEventListener("activate", event => {{
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
}});

self.addEventListener("fetch", event => {{
  if (event.request.method !== "GET") return;
  event.respondWith(
    caches.match(event.request, {{ ignoreSearch: true }}).then(cached => {{
      if (cached) return cached;
      return fetch(event.request).then(resp => {{
        if (resp && resp.status === 200) {{
          const copy = resp.clone();
          caches.open(CACHE_NAME).then(cache => cache.put(event.request, copy));
        }}
        return resp;
      }});
    }})
  );
}});
"""
    (out_dir / "sw.js").write_text(sw_js, encoding="utf-8")

    total_bytes = sum(f.stat().st_size for f in out_dir.rglob("*") if f.is_file())
    return {
        "cache_version": cache_version,
        "precached_file_count": len(all_assets),
        "total_size_mb": round(total_bytes / (1024 * 1024), 2),
        "out_dir": str(out_dir),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export nodebox knowledge DAG as a 100% offline static PWA.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_PWA_OUT)
    args = parser.parse_args()

    stats = build_offline_pwa(out_dir=args.out_dir)
    print(f"[PWA BUILT] {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
