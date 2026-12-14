import json
import os
import socket
import uuid
import docker
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)
DATA_FILE = "/data/bookmarks.json"
PORT = int(os.environ.get("PORT", 47292))


def load_bookmarks():
    if not os.path.exists(DATA_FILE):
        return []
    with open(DATA_FILE, "r") as f:
        return json.load(f)


def save_bookmarks(items):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w") as f:
        json.dump(items, f, indent=2)


def check_port(host, port, timeout=0.35):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def discover_containers():
    try:
        client = docker.from_env()
        containers = client.containers.list(all=True)
    except Exception as e:
        return [], str(e)

    results = []
    for c in containers:
        attrs = c.attrs or {}
        config = attrs.get("Config") or {}
        labels = config.get("Labels") or {}
        net_settings = attrs.get("NetworkSettings") or {}
        host_cfg = attrs.get("HostConfig") or {}
        ports_map = net_settings.get("Ports") or {}

        discovered_ports = set()

        # 1. Standard bridge/published host ports
        for container_port, bindings in ports_map.items():
            if bindings:
                for b in bindings:
                    hp = b.get("HostPort")
                    if hp and hp.isdigit():
                        discovered_ports.add(int(hp))

        # 2. Host-networked containers (read x-casaos port_map or PORT env)
        if host_cfg.get("NetworkMode") == "host":
            pm = labels.get("org.casaos.port_map") or labels.get("x-casaos.port_map")
            if pm and str(pm).isdigit():
                discovered_ports.add(int(pm))
            for env_entry in config.get("Env") or []:
                if env_entry.startswith("PORT="):
                    val = env_entry.split("=", 1)[1].strip()
                    if val.isdigit():
                        discovered_ports.add(int(val))

        title = (
            labels.get("org.casaos.title")
            or labels.get("com.docker.compose.project")
            or c.name
        )
        icon = labels.get("org.casaos.icon") or ""
        category = labels.get("org.casaos.category") or "Docker"
        image_name = (config.get("Image") or "").split("@")[0]

        results.append({
            "id": c.short_id,
            "name": c.name,
            "title": title,
            "status": c.status,
            "image": image_name,
            "network_mode": host_cfg.get("NetworkMode", "bridge"),
            "ports": sorted(discovered_ports),
            "icon": icon,
            "category": category,
        })

    results.sort(key=lambda x: (x["status"] != "running", x["title"].lower()))
    return results, None


HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>JFPort-Pilot • App Launcher &amp; Port Map</title>
<style>
  :root {
    --bg: #080c14;
    --surface: #111827;
    --surface-2: #1e293b;
    --border: #263345;
    --text: #f1f5f9;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --accent-2: #6366f1;
    --green: #22c55e;
    --red: #ef4444;
    --amber: #f59e0b;
  }
  * { box-sizing: border-box; }
  body {
    font-family: 'Inter', system-ui, -apple-system, sans-serif;
    background: radial-gradient(circle at top left, #162038 0%, var(--bg) 50%);
    color: var(--text);
    margin: 0;
    min-height: 100vh;
  }
  header {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    padding: 16px 26px; border-bottom: 1px solid var(--border);
    background: rgba(17, 24, 39, 0.85); backdrop-filter: blur(10px);
    position: sticky; top: 0; z-index: 20; gap: 12px;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .logo {
    width: 38px; height: 38px; border-radius: 10px;
    background: linear-gradient(135deg, var(--accent), var(--accent-2));
    display: grid; place-items: center; font-weight: 800; color: #fff; font-size: 1rem;
  }
  .brand h1 { margin: 0; font-size: 1.15rem; }
  .brand span { font-size: 0.78rem; color: var(--muted); }
  .search-trigger {
    background: #0b1120; border: 1px solid var(--border); border-radius: 9px;
    padding: 8px 14px; color: var(--muted); font-size: 0.85rem; cursor: pointer;
    display: flex; align-items: center; gap: 12px; min-width: 240px; justify-content: space-between;
  }
  .search-trigger:hover { border-color: var(--accent); color: var(--text); }
  kbd {
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 5px;
    padding: 2px 6px; font-size: 0.72rem; font-family: ui-monospace, monospace; color: var(--text);
  }
  main { max-width: 1320px; margin: 0 auto; padding: 22px; }
  .stats { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 20px; align-items: center; }
  .pill {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 9px 15px; font-size: 0.84rem; color: var(--muted);
  }
  .pill strong { color: var(--text); margin-right: 4px; }
  .section-hdr {
    display: flex; justify-content: space-between; align-items: center;
    margin: 22px 0 12px; flex-wrap: wrap; gap: 10px;
  }
  .section-hdr h2 { margin: 0; font-size: 0.95rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--accent); }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 15px; }
  .card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 13px;
    padding: 16px; display: flex; flex-direction: column; gap: 10px;
    transition: 0.15s ease;
  }
  .card:hover { border-color: #3b4f6b; transform: translateY(-2px); }
  .row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .app-head { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .app-icon {
    width: 34px; height: 34px; border-radius: 8px; background: var(--surface-2);
    display: grid; place-items: center; font-weight: 700; font-size: 0.9rem; color: var(--accent);
    overflow: hidden; flex-shrink: 0;
  }
  .app-icon img { width: 100%; height: 100%; object-fit: cover; }
  .app-title { font-weight: 700; font-size: 1rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .sub { font-size: 0.76rem; color: var(--muted); font-family: ui-monospace, monospace; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .badge {
    font-size: 0.7rem; font-weight: 700; padding: 3px 9px; border-radius: 999px;
    text-transform: uppercase;
  }
  .running { background: rgba(34,197,94,0.15); color: #86efac; border: 1px solid rgba(34,197,94,0.3); }
  .exited { background: rgba(239,68,68,0.12); color: #fca5a5; border: 1px solid rgba(239,68,68,0.28); }
  .port-links { display: flex; gap: 7px; flex-wrap: wrap; }
  .port-btn {
    text-decoration: none; background: rgba(56,189,248,0.14); border: 1px solid rgba(56,189,248,0.38);
    color: #7dd3fc; padding: 5px 10px; border-radius: 7px; font-size: 0.8rem; font-weight: 600;
    font-family: ui-monospace, monospace;
  }
  .port-btn:hover { background: rgba(56,189,248,0.26); color: #fff; }
  button, input {
    background: #0b1120; color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 7px 11px; font-size: 0.82rem;
  }
  button { cursor: pointer; font-weight: 600; }
  button:hover { border-color: var(--accent); }
  .actions { display: flex; gap: 6px; margin-top: auto; }
  .port-table {
    width: 100%; border-collapse: collapse; background: var(--surface);
    border: 1px solid var(--border); border-radius: 12px; overflow: hidden; font-size: 0.84rem;
  }
  .port-table th, .port-table td { padding: 10px 14px; text-align: left; border-bottom: 1px solid var(--border); }
  .port-table th { color: var(--muted); font-size: 0.76rem; text-transform: uppercase; background: #0d1422; }
  .add-bar { display: flex; gap: 8px; flex-wrap: wrap; background: var(--surface); padding: 14px; border-radius: 12px; border: 1px solid var(--border); }
  .add-bar input { flex: 1; min-width: 160px; }
  /* Command Palette & Log Modal */
  .backdrop {
    display: none; position: fixed; inset: 0; background: rgba(2,6,23,0.8);
    backdrop-filter: blur(4px); z-index: 50; place-items: start center; padding-top: 10vh;
  }
  .backdrop.open { display: grid; }
  .palette {
    background: var(--surface); border: 1px solid var(--accent); border-radius: 14px;
    width: 92%; max-width: 560px; overflow: hidden; box-shadow: 0 20px 50px rgba(0,0,0,0.6);
  }
  .palette input {
    width: 100%; border: none; border-bottom: 1px solid var(--border); border-radius: 0;
    padding: 15px 18px; font-size: 1rem; outline: none;
  }
  .pal-list { max-height: 340px; overflow-y: auto; }
  .pal-item {
    display: flex; justify-content: space-between; align-items: center;
    padding: 12px 18px; cursor: pointer; border-bottom: 1px solid #192234;
  }
  .pal-item:hover, .pal-item.active { background: var(--surface-2); }
  .log-box {
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    width: 92%; max-width: 820px; padding: 20px;
  }
  pre {
    background: #050810; border: 1px solid var(--border); padding: 12px; border-radius: 8px;
    max-height: 60vh; overflow: auto; font-size: 0.78rem; color: #cbd5e1; white-space: pre-wrap;
  }
</style>
</head>
<body>
  <header>
    <div class="brand">
      <div class="logo">PP</div>
      <div>
        <h1>JFPort-Pilot</h1>
        <span>Auto-Discovering App Launcher &amp; Port Bookkeeper</span>
      </div>
    </div>
    <button class="search-trigger" onclick="openPalette()">
      <span>Quick launch app or port...</span>
      <kbd>Ctrl + K</kbd>
    </button>
    <button onclick="load()">↻ Refresh</button>
  </header>

  <main>
    <div class="stats" id="stats"></div>

    <div class="section-hdr"><h2>Auto-Discovered Containers</h2></div>
    <div id="containers" class="grid"></div>

    <div class="section-hdr"><h2>Custom LAN Bookmarks (PCs, Routers, Remote Services)</h2></div>
    <form id="bmForm" class="add-bar">
      <input name="title" placeholder="Label (e.g. Windows Ollama)" required>
      <input name="url" placeholder="URL (e.g. http://192.168.1.50:11434)" required>
      <input name="note" placeholder="Note (optional)">
      <button type="submit" style="background:#0284c7;border:none">+ Pin Link</button>
    </form>
    <div id="bookmarks" class="grid" style="margin-top:14px"></div>

    <div class="section-hdr"><h2>Active Port Map (Collision Check)</h2></div>
    <table class="port-table">
      <thead><tr><th>Port</th><th>Service</th><th>Mode</th><th>Status</th><th>Quick Open</th></tr></thead>
      <tbody id="portRows"></tbody>
    </table>
  </main>

  <!-- Ctrl+K Command Palette -->
  <div id="palModal" class="backdrop" onclick="if(event.target===this)closePalette()">
    <div class="palette">
      <input id="palInput" placeholder="Type app name or port number..." oninput="renderPalette()" onkeydown="palKey(event)">
      <div id="palList" class="pal-list"></div>
    </div>
  </div>

  <!-- Container Logs Modal -->
  <div id="logModal" class="backdrop" onclick="if(event.target===this)closeLogs()">
    <div class="log-box">
      <div class="row" style="margin-bottom:10px">
        <strong id="logTitle">Container Logs</strong>
        <button onclick="closeLogs()">✕ Close</button>
      </div>
      <pre id="logContent">Loading...</pre>
    </div>
  </div>

<script>
const HOST = window.location.hostname;
let state = { containers: [], bookmarks: [] };
let palItems = [];
let palIdx = 0;

async function load() {
  const res = await fetch('/api/overview');
  state = await res.json();

  const running = state.containers.filter(c => c.status === 'running').length;
  const allPorts = new Set(state.containers.flatMap(c => c.ports));
  document.getElementById('stats').innerHTML = `
    <div class="pill"><strong>${running}</strong> Running Containers</div>
    <div class="pill"><strong>${state.containers.length}</strong> Total Containers</div>
    <div class="pill"><strong>${allPorts.size}</strong> Mapped Ports</div>
    <div class="pill"><strong>${state.bookmarks.length}</strong> Pinned LAN Links</div>
  `;

  // Render Containers
  const cGrid = document.getElementById('containers');
  cGrid.innerHTML = '';
  for (const c of state.containers) {
    const initial = (c.title || c.name)[0].toUpperCase();
    const iconHtml = c.icon ? `<img src="${c.icon}" onerror="this.remove()">` : initial;
    const linksHtml = c.ports.length
      ? c.ports.map(p => `<a class="port-btn" href="http://${HOST}:${p}" target="_blank">:${p} ↗</a>`).join('')
      : `<span class="sub">No exposed HTTP port</span>`;

    const card = document.createElement('div');
    card.className = 'card';
    card.innerHTML = `
      <div class="row">
        <div class="app-head">
          <div class="app-icon">${iconHtml}</div>
          <div style="min-width:0">
            <div class="app-title">${c.title}</div>
            <div class="sub">${c.name} • ${c.network_mode}</div>
          </div>
        </div>
        <span class="badge ${c.status === 'running' ? 'running' : 'exited'}">${c.status}</span>
      </div>
      <div class="port-links">${linksHtml}</div>
      <div class="actions">
        <button onclick="viewLogs('${c.name}')">Logs</button>
        <button onclick="restartContainer('${c.name}')">↻ Restart</button>
      </div>
    `;
    cGrid.appendChild(card);
  }

  // Render Bookmarks
  const bGrid = document.getElementById('bookmarks');
  bGrid.innerHTML = '';
  for (const b of state.bookmarks) {
    const card = document.createElement('div');
    card.className = 'card';
    card.innerHTML = `
      <div class="row">
        <strong class="app-title">${b.title}</strong>
        <button onclick="delBookmark('${b.id}')" title="Delete">🗑</button>
      </div>
      <div class="sub">${b.url}</div>
      ${b.note ? `<div style="font-size:0.8rem;color:#94a3b8">${b.note}</div>` : ''}
      <div class="port-links"><a class="port-btn" href="${b.url}" target="_blank">Open Link ↗</a></div>
    `;
    bGrid.appendChild(card);
  }

  // Render Port Table
  const rows = [];
  for (const c of state.containers) {
    for (const p of c.ports) {
      rows.push({ port: p, name: c.title, mode: c.network_mode, status: c.status, url: `http://${HOST}:${p}` });
    }
  }
  rows.sort((a, b) => a.port - b.port);
  document.getElementById('portRows').innerHTML = rows.map(r => `
    <tr>
      <td><code>:${r.port}</code></td>
      <td>${r.name}</td>
      <td>${r.mode}</td>
      <td><span class="badge ${r.status === 'running' ? 'running' : 'exited'}">${r.status}</span></td>
      <td><a class="port-btn" href="${r.url}" target="_blank">Launch ↗</a></td>
    </tr>
  `).join('') || '<tr><td colspan="5" style="color:#94a3b8">No published ports detected.</td></tr>';
}

document.getElementById('bmForm').onsubmit = async (e) => {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(e.target).entries());
  await fetch('/api/bookmarks', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data) });
  e.target.reset();
  load();
};

async function delBookmark(id) {
  await fetch('/api/bookmarks/' + id, { method: 'DELETE' });
  load();
}

async function restartContainer(name) {
  await fetch(`/api/containers/${name}/restart`, { method: 'POST' });
  setTimeout(load, 1500);
}

async function viewLogs(name) {
  document.getElementById('logTitle').textContent = `Logs: ${name} (last 60 lines)`;
  document.getElementById('logContent').textContent = 'Fetching logs...';
  document.getElementById('logModal').classList.add('open');
  const res = await fetch(`/api/containers/${name}/logs`);
  const data = await res.json();
  document.getElementById('logContent').textContent = data.logs || data.error || 'No logs.';
}
function closeLogs() { document.getElementById('logModal').classList.remove('open'); }

// Ctrl+K Palette
function openPalette() {
  document.getElementById('palModal').classList.add('open');
  const inp = document.getElementById('palInput');
  inp.value = '';
  inp.focus();
  palIdx = 0;
  renderPalette();
}
function closePalette() { document.getElementById('palModal').classList.remove('open'); }

function renderPalette() {
  const q = document.getElementById('palInput').value.toLowerCase();
  const all = [];
  for (const c of state.containers) {
    for (const p of c.ports) {
      all.push({ label: `${c.title} (:${p})`, sub: c.name, url: `http://${HOST}:${p}` });
    }
  }
  for (const b of state.bookmarks) {
    all.push({ label: b.title, sub: b.url, url: b.url });
  }
  palItems = all.filter(i => i.label.toLowerCase().includes(q) || i.sub.toLowerCase().includes(q));
  if (palIdx >= palItems.length) palIdx = 0;
  document.getElementById('palList').innerHTML = palItems.map((item, idx) => `
    <div class="pal-item ${idx === palIdx ? 'active' : ''}" onclick="window.open('${item.url}','_blank');closePalette()">
      <strong>${item.label}</strong>
      <span class="sub">${item.sub}</span>
    </div>
  `).join('') || '<div class="pal-item"><span class="sub">No matching apps</span></div>';
}

function palKey(e) {
  if (e.key === 'Escape') closePalette();
  if (e.key === 'ArrowDown') { e.preventDefault(); palIdx = (palIdx + 1) % Math.max(palItems.length, 1); renderPalette(); }
  if (e.key === 'ArrowUp') { e.preventDefault(); palIdx = (palIdx - 1 + palItems.length) % Math.max(palItems.length, 1); renderPalette(); }
  if (e.key === 'Enter' && palItems[palIdx]) { window.open(palItems[palIdx].url, '_blank'); closePalette(); }
}

document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    openPalette();
  }
});

load();
setInterval(load, 20000);
</script>
</body>
</html>"""


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/api/overview")
def overview():
    containers, err = discover_containers()
    return jsonify({
        "containers": containers,
        "bookmarks": load_bookmarks(),
        "error": err,
    })


@app.route("/api/bookmarks", methods=["POST"])
def add_bookmark():
    data = request.get_json()
    items = load_bookmarks()
    data["id"] = str(uuid.uuid4())[:8]
    items.append(data)
    save_bookmarks(items)
    return jsonify({"ok": True})


@app.route("/api/bookmarks/<bm_id>", methods=["DELETE"])
def delete_bookmark(bm_id):
    items = [b for b in load_bookmarks() if b["id"] != bm_id]
    save_bookmarks(items)
    return jsonify({"ok": True})


@app.route("/api/containers/<name>/logs")
def container_logs(name):
    try:
        client = docker.from_env()
        c = client.containers.get(name)
        logs = c.logs(tail=60).decode("utf-8", errors="replace")
        return jsonify({"ok": True, "logs": logs})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/api/containers/<name>/restart", methods=["POST"])
def restart_container(name):
    try:
        client = docker.from_env()
        c = client.containers.get(name)
        c.restart(timeout=5)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)