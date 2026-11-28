from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlparse
import webbrowser

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import GRAPH_MANIFEST_PATH, KNOWLEDGE_DIR
from pipeline.validate import parse_markdown_cell

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>nodebox — Laptop Phone-Frame Preview</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script src="https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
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
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #0b0d10; color: var(--text); display: flex; justify-content: center;
    min-height: 100vh; padding: 18px;
  }
  .phone-shell {
    width: 430px; max-width: 100%; height: calc(100vh - 36px); min-height: 700px;
    background: var(--bg); border: 2px solid #333b48; border-radius: 34px;
    box-shadow: 0 24px 70px rgba(0,0,0,0.65); display: flex; flex-direction: column;
    overflow: hidden; position: relative;
  }
  .topbar {
    background: var(--surface); padding: 14px 16px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
  }
  .topbar h1 { margin: 0; font-size: 17px; font-weight: 700; cursor: pointer; }
  .topbar small { display: block; font-size: 11px; color: var(--sub); }
  .icon-btn {
    background: var(--surface2); color: var(--text); border: 1px solid var(--border);
    border-radius: 10px; padding: 6px 10px; font-size: 12px; cursor: pointer;
  }
  .icon-btn:hover { border-color: var(--primary); }
  .content { flex: 1; overflow-y: auto; padding: 16px; }
  .hero {
    background: var(--primary-bg); border-radius: 16px; padding: 16px; margin-bottom: 14px;
    border: 1px solid var(--border);
  }
  .card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 15px;
    padding: 14px; margin-bottom: 12px; cursor: pointer; transition: transform 0.1s;
  }
  .card:hover { border-color: var(--primary); }
  .tier-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin-top: 10px; }
  .tier-pill {
    border-radius: 9px; padding: 6px 4px; text-align: center; font-size: 11px; font-weight: 700;
  }
  .t1 { background: rgba(52,211,153,0.15); color: #34d399; border: 1px solid rgba(52,211,153,0.4); }
  .t2 { background: rgba(251,191,36,0.15); color: #fbbf24; border: 1px solid rgba(251,191,36,0.4); }
  .t3 { background: rgba(96,165,250,0.15); color: #60a5fa; border: 1px solid rgba(96,165,250,0.4); }
  .t4 { background: rgba(251,113,133,0.15); color: #fb7185; border: 1px solid rgba(251,113,133,0.4); }
  .chip-row { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0; }
  .chip {
    background: var(--surface2); border: 1px solid var(--border); color: var(--text);
    border-radius: 999px; padding: 5px 11px; font-size: 12px; cursor: pointer;
  }
  .chip.portal { border-style: dashed; border-color: var(--primary); color: var(--primary); }
  .dag-wrap {
    width: 100%; height: 100%; overflow: auto; background: var(--bg); position: relative;
  }
  .reader-body { font-size: var(--font-sp, 17.5px); line-height: 1.62; }
  .reader-body pre {
    background: var(--code-bg); border: 1px solid var(--border); border-radius: 11px;
    padding: 12px; overflow-x: auto; font-size: 13.5px; line-height: 1.45;
  }
  .reader-body code {
    background: var(--code-bg); padding: 2px 5px; border-radius: 5px; font-size: 0.9em;
  }
  .reader-body table {
    width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 0.9em; display: block; overflow-x: auto;
  }
  .reader-body th, .reader-body td {
    border: 1px solid var(--border); padding: 7px 9px; text-align: left;
  }
  .reader-body blockquote {
    margin: 12px 0; padding: 10px 14px; background: var(--quote-bg);
    border-left: 3px solid var(--primary); border-radius: 8px;
  }
  .cite-badge {
    color: var(--primary); font-weight: 700; cursor: pointer; padding: 0 2px;
    text-decoration: none; border-bottom: 1px dotted var(--primary);
  }
  .bottom-bar {
    background: var(--surface); border-top: 1px solid var(--border); padding: 10px 16px;
    display: flex; justify-content: space-between; align-items: center;
  }
  .drawer {
    position: absolute; inset: auto 0 0 0; max-height: 74%; background: var(--surface);
    border-top: 2px solid var(--primary); border-radius: 22px 22px 0 0; padding: 16px;
    overflow-y: auto; box-shadow: 0 -18px 40px rgba(0,0,0,0.6); z-index: 20;
  }
  .excerpt-box {
    background: var(--quote-bg); border-radius: 10px; padding: 10px; margin-top: 8px;
    font-style: italic; font-size: 13.5px; border: 1px solid var(--border);
  }
  input.search-in {
    width: 100%; padding: 10px 12px; border-radius: 11px; border: 1px solid var(--border);
    background: var(--surface); color: var(--text); font-size: 14px; margin-bottom: 10px;
  }
</style>
</head>
<body data-theme="DARK">
<div class="phone-shell">
  <div class="topbar" id="topbar"></div>
  <div class="content" id="main"></div>
  <div id="bottom"></div>
  <div id="drawer-host"></div>
</div>
<script>
let MANIFEST = null;
let NODES_BY_ID = {};
let UNDERSTOOD = new Set(JSON.parse(localStorage.getItem("nb_understood") || "[]"));
let THEME = localStorage.getItem("nb_theme") || "DARK";
let FONT_SP = parseFloat(localStorage.getItem("nb_font") || "17.5");
let CURRENT_CELL = null;

document.body.setAttribute("data-theme", THEME);
document.documentElement.style.setProperty("--font-sp", FONT_SP + "px");

function saveProgress() {
  localStorage.setItem("nb_understood", JSON.stringify([...UNDERSTOOD]));
}
function cycleTheme() {
  const modes = ["LIGHT", "SEPIA", "DARK", "AMOLED"];
  THEME = modes[(modes.indexOf(THEME) + 1) % modes.length];
  document.body.setAttribute("data-theme", THEME);
  localStorage.setItem("nb_theme", THEME);
  renderTopbar();
}

async function boot() {
  const res = await fetch("/api/manifest");
  MANIFEST = await res.json();
  MANIFEST.nodes.forEach(n => { NODES_BY_ID[n.id] = n; });
  showHub();
}

function renderTopbar(title="nodebox", subtitle=null, backFn=null) {
  const sub = subtitle || `${MANIFEST.total_nodes} balanced cells · ${THEME}`;
  document.getElementById("topbar").innerHTML = `
    <div style="display:flex;align-items:center;gap:8px">
      ${backFn ? `<button class="icon-btn" id="back-btn">←</button>` : ""}
      <div onclick="showHub()"><h1>${title}</h1><small>${sub}</small></div>
    </div>
    <div style="display:flex;gap:6px">
      <button class="icon-btn" onclick="showSearch()">🔍</button>
      <button class="icon-btn" onclick="cycleTheme()">🎨 ${THEME}</button>
    </div>`;
  if (backFn) document.getElementById("back-btn").onclick = backFn;
}

function showHub() {
  document.getElementById("bottom").innerHTML = "";
  document.getElementById("drawer-host").innerHTML = "";
  renderTopbar();
  const starter = MANIFEST.nodes.find(n => !UNDERSTOOD.has(n.id) && n.depth_tier === 1) || MANIFEST.nodes[0];
  let html = `
    <div class="hero">
      <div style="font-size:11px;opacity:0.8;font-weight:700">100% OFFLINE PROGRESSIVE DAG</div>
      <div style="font-size:16px;font-weight:700;margin:6px 0">${starter.title}</div>
      <div style="font-size:12px;opacity:0.85;margin-bottom:10px">${starter.topic} · T${starter.depth_tier} (${starter.depth_label}) · ${starter.read_time_mins}m</div>
      <div style="display:flex;gap:8px">
        <button class="icon-btn" onclick="openReader('${starter.id}')">▶ Continue Reading</button>
        <button class="icon-btn" onclick="jumpRandom()">🧭 Jump Anywhere</button>
      </div>
    </div>`;
  for (const t of MANIFEST.topics) {
    const tNodes = MANIFEST.nodes.filter(n => n.topic_slug === t.topic_slug);
    const done = tNodes.filter(n => UNDERSTOOD.has(n.id)).length;
    const tierBoxes = [1,2,3,4].map(tr => {
      const tot = tNodes.filter(n => n.depth_tier === tr).length;
      const dn = tNodes.filter(n => n.depth_tier === tr && UNDERSTOOD.has(n.id)).length;
      const lbl = {1:"Overview",2:"Idea",3:"Details",4:"Eng"}[tr];
      return `<div class="tier-pill t${tr}">T${tr} ${lbl}<br>${dn}/${tot}</div>`;
    }).join("");
    html += `
      <div class="card" onclick="showDag('${t.topic_slug}')">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <strong>${t.title}</strong>
          <span style="font-size:12px;color:var(--primary)">${done}/${t.total_nodes} understood</span>
        </div>
        <div style="font-size:12px;color:var(--sub);margin-top:4px">${t.subtitle}</div>
        <div class="tier-grid">${tierBoxes}</div>
      </div>`;
  }
  document.getElementById("main").innerHTML = html;
}

function jumpRandom() {
  const pick = MANIFEST.nodes[Math.floor(Math.random() * MANIFEST.nodes.length)];
  openReader(pick.id);
}

function showDag(topicSlug) {
  document.getElementById("bottom").innerHTML = "";
  document.getElementById("drawer-host").innerHTML = "";
  const tInfo = MANIFEST.topics.find(t => t.topic_slug === topicSlug);
  const tNodes = MANIFEST.nodes.filter(n => n.topic_slug === topicSlug);
  renderTopbar(tInfo.title, `${tNodes.length} unlocked nodes · Banded T1 → T4`, showHub);

  // Group cleanly by tier 1..4 so all nodes are crisp and scrollable inside phone frame
  let html = "";
  const labels = {
    1: "TIER 1 · OVERVIEW (30,000-FT MAP)",
    2: "TIER 2 · IDEA (CORE INTUITION & WHY)",
    3: "TIER 3 · DETAILS (MECHANICS & MATH)",
    4: "TIER 4 · ENGINEERING (PRODUCTION & SYSTEMS)"
  };
  for (const tier of [1,2,3,4]) {
    const group = tNodes.filter(n => n.depth_tier === tier);
    html += `<div style="margin:12px 0 6px;font-size:11px;font-weight:800" class="tier-pill t${tier}">${labels[tier]} (${group.length})</div>`;
    for (const n of group) {
      const unreadP = n.prerequisites.filter(p => !UNDERSTOOD.has(p)).length;
      const portals = n.cross_topic_links.map(cid => {
        const tgt = NODES_BY_ID[cid];
        return tgt ? `<span class="chip portal" onclick="event.stopPropagation();openReader('${cid}')">⇄ ${tgt.topic} T${tgt.depth_tier}</span>` : "";
      }).join("");
      html += `
        <div class="card" onclick="openReader('${n.id}')">
          <div style="display:flex;justify-content:space-between;font-size:11px;color:var(--sub)">
            <span>${UNDERSTOOD.has(n.id) ? "✓ Understood" : (unreadP > 0 ? unreadP + " unread prereq(s) · Unlocked" : "Ready")}</span>
            <span>${n.read_time_mins} min read</span>
          </div>
          <div style="font-weight:600;margin-top:4px">${n.title}</div>
          ${portals ? `<div class="chip-row">${portals}</div>` : ""}
        </div>`;
    }
  }
  document.getElementById("main").innerHTML = html;
}

function renderMathAndCitations(mdText) {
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
  const res = await fetch(`/api/cell?id=${encodeURIComponent(nodeId)}`);
  CURRENT_CELL = await res.json();
  const fm = CURRENT_CELL.frontmatter;
  renderTopbar(fm.topic, `T${fm.depth_tier} ${fm.depth_label} · ${fm.read_time_mins} min`, () => showDag(fm.topic_slug));

  const prereqObjs = fm.prerequisites.map(id => NODES_BY_ID[id]).filter(Boolean);
  const nextObjs = fm.leads_to.map(id => NODES_BY_ID[id]).filter(Boolean);
  const stepDown = prereqObjs.filter(x => x.depth_tier < fm.depth_tier).sort((a,b)=>b.depth_tier-a.depth_tier)[0] || prereqObjs[0];
  const goDeeper = nextObjs.filter(x => x.depth_tier > fm.depth_tier).sort((a,b)=>a.depth_tier-b.depth_tier)[0] || nextObjs[0];

  let chips = "";
  if (stepDown) chips += `<button class="chip" onclick="openReader('${stepDown.id}')">↑ Step Down (T${stepDown.depth_tier} ${stepDown.depth_label})</button>`;
  if (goDeeper) chips += `<button class="chip" onclick="openReader('${goDeeper.id}')">↓ Go Deeper (T${goDeeper.depth_tier} ${goDeeper.depth_label})</button>`;
  for (const cid of fm.cross_topic_links) {
    const t = NODES_BY_ID[cid];
    if (t) chips += `<button class="chip portal" onclick="openReader('${cid}')">⇄ ${t.topic} (T${t.depth_tier})</button>`;
  }

  document.getElementById("main").scrollTop = 0;
  document.getElementById("main").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
      <span class="tier-pill t${fm.depth_tier}" style="padding:4px 10px">Tier ${fm.depth_tier} · ${fm.depth_label}</span>
      <div style="font-size:12px;color:var(--sub)">
        Font: <input type="range" min="14" max="23" step="0.5" value="${FONT_SP}" oninput="setFont(this.value)" style="vertical-align:middle;width:80px">
      </div>
    </div>
    <h2 style="margin:6px 0 10px;line-height:1.3">${fm.title}</h2>
    <div class="chip-row">${chips}</div>
    <hr style="border:none;border-top:1px solid var(--border);margin:12px 0">
    <div class="reader-body">${renderMathAndCitations(CURRENT_CELL.body)}</div>`;

  renderBottomBar();
}

function setFont(v) {
  FONT_SP = parseFloat(v);
  localStorage.setItem("nb_font", FONT_SP);
  document.documentElement.style.setProperty("--font-sp", FONT_SP + "px");
}

function renderBottomBar() {
  const fm = CURRENT_CELL.frontmatter;
  const done = UNDERSTOOD.has(fm.id);
  document.getElementById("bottom").innerHTML = `
    <div class="bottom-bar">
      <button class="icon-btn" onclick="openProvenance(null)">📚 Verified Sources (${fm.sources.length})</button>
      <button class="icon-btn" onclick="toggleDone('${fm.id}')">${done ? "✓ Understood" : "○ Mark Understood"}</button>
    </div>`;
}

function toggleDone(id) {
  if (UNDERSTOOD.has(id)) UNDERSTOOD.delete(id); else UNDERSTOOD.add(id);
  saveProgress();
  renderBottomBar();
}

function openProvenance(focusRef) {
  const srcs = CURRENT_CELL.frontmatter.sources.slice().sort((a,b) =>
    (a.ref === focusRef ? -1 : b.ref === focusRef ? 1 : a.ref - b.ref)
  );
  const cards = srcs.map(s => `
    <div class="card" style="cursor:default;border-color:${s.ref===focusRef ? 'var(--primary)' : 'var(--border)'}">
      <div style="font-weight:700;font-size:13.5px">[${s.ref}] ${s.title}</div>
      <div style="font-size:12px;color:var(--primary);margin:4px 0">Location: ${s.location}</div>
      <div style="font-size:12px;color:var(--sub)">${s.note}</div>
      <div class="excerpt-box"><strong>VERBATIM RAG EXCERPT:</strong><br>“${s.excerpt}”</div>
      <div style="font-size:11px;color:var(--sub);margin-top:6px;word-break:break-all">${s.url}</div>
    </div>`).join("");
  document.getElementById("drawer-host").innerHTML = `
    <div class="drawer">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
        <strong>Offline Provenance ${focusRef ? `(Focused on [${focusRef}])` : ""}</strong>
        <button class="icon-btn" onclick="document.getElementById('drawer-host').innerHTML=''">✕ Close</button>
      </div>
      ${cards}
    </div>`;
}

function showSearch() {
  document.getElementById("bottom").innerHTML = "";
  document.getElementById("drawer-host").innerHTML = "";
  renderTopbar("Search Library", `${MANIFEST.total_nodes} offline cells`, showHub);
  document.getElementById("main").innerHTML = `
    <input class="search-in" placeholder="Filter by title, topic, MLA, RoPE, JSON-RPC..." oninput="filterList(this.value)">
    <div id="search-results"></div>`;
  filterList("");
}

function filterList(q) {
  const ql = q.trim().toLowerCase();
  const hits = MANIFEST.nodes.filter(n =>
    !ql || n.title.toLowerCase().includes(ql) || n.topic.toLowerCase().includes(ql) || n.id.toLowerCase().includes(ql)
  ).slice(0, 80);
  document.getElementById("search-results").innerHTML = hits.map(n => `
    <div class="card" onclick="openReader('${n.id}')">
      <div style="display:flex;justify-content:space-between;font-size:11px">
        <span class="tier-pill t${n.depth_tier}" style="padding:2px 7px">T${n.depth_tier} ${n.depth_label}</span>
        <span style="color:var(--sub)">${n.topic} · ${n.read_time_mins}m</span>
      </div>
      <div style="font-weight:600;margin-top:5px">${n.title}</div>
    </div>`).join("");
}

boot();
</script>
</body>
</html>
"""


class PreviewHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def _send_json(self, obj: dict, status: int = 200) -> None:
        data = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = INDEX_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/manifest":
            manifest = json.loads(GRAPH_MANIFEST_PATH.read_text(encoding="utf-8"))
            self._send_json(manifest)
            return

        if parsed.path == "/api/cell":
            qs = parse_qs(parsed.query)
            node_id = (qs.get("id") or [""])[0].strip()
            matches = list(KNOWLEDGE_DIR.glob(f"*/{node_id}.md"))
            if not matches:
                self._send_json({"error": f"Cell '{node_id}' not found"}, status=404)
                return
            fm, body = parse_markdown_cell(matches[0])
            self._send_json({"frontmatter": fm, "body": body})
            return

        self._send_json({"error": "Not found"}, status=404)


def main() -> int:
    parser = argparse.ArgumentParser(description="Instant local phone-frame preview of nodebox on macOS/Linux.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open browser tab")
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    server = ThreadingHTTPServer(("127.0.0.1", args.port), PreviewHandler)
    print(f"[nodebox preview] Phone-frame simulator live at: {url}", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[nodebox preview] Stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
