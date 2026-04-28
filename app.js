/* Distance Vector Routing Simulator — frontend */
(() => {
  const socket = io({ transports: ["websocket", "polling"] });

  const $ = (sel) => document.querySelector(sel);
  const svg = $("#graph");
  const SVG_NS = "http://www.w3.org/2000/svg";
  const INFINITY = 16;

  const state = {
    topology: { nodes: [], links: [], positions: {} },
    tables: [],          // [{router, table:{dest:{next_hop,cost}}}]
    prevTables: {},      // router -> {dest -> cost}
    tick: 0,
    running: false,
  };

  // ---------- API ----------
  async function api(path, method = "POST", body = null) {
    const opts = { method, headers: { "Content-Type": "application/json" } };
    if (body) opts.body = JSON.stringify(body);
    const r = await fetch(path, opts);
    return r.json().catch(() => ({}));
  }

  // ---------- Connection status ----------
  socket.on("connect", () => {
    $("#conn-dot").classList.add("on");
    $("#conn-text").textContent = "connected";
  });
  socket.on("disconnect", () => {
    $("#conn-dot").classList.remove("on");
    $("#conn-text").textContent = "disconnected";
  });

  // ---------- Socket events ----------
  socket.on("topology", (topo) => {
    state.topology = topo;
    renderTopology();
    refreshSelectors();
  });
  socket.on("routing_tables", (payload) => {
    // Snapshot previous costs to detect changes
    const prev = {};
    for (const t of state.tables) {
      prev[t.router] = {};
      for (const [d, e] of Object.entries(t.table)) prev[t.router][d] = e.cost;
    }
    state.prevTables = prev;
    state.tables = payload.tables;
    state.tick = payload.tick;
    $("#tick").textContent = state.tick;
    renderTables();
  });
  socket.on("log", (entry) => appendLog(entry));

  // ---------- Topology rendering ----------
  function renderTopology() {
    svg.innerHTML = "";
    const pos = state.topology.positions || {};
    // edges
    for (const link of state.topology.links) {
      const a = pos[link.a], b = pos[link.b];
      if (!a || !b) continue;
      const line = document.createElementNS(SVG_NS, "line");
      line.setAttribute("x1", a.x); line.setAttribute("y1", a.y);
      line.setAttribute("x2", b.x); line.setAttribute("y2", b.y);
      line.setAttribute("class", "edge" + (link.up ? "" : " down"));
      svg.appendChild(line);

      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      const label = document.createElementNS(SVG_NS, "text");
      label.setAttribute("x", mx); label.setAttribute("y", my - 4);
      label.setAttribute("class", "edge-label");
      label.setAttribute("text-anchor", "middle");
      label.textContent = link.up ? `cost ${link.cost}` : "DOWN";
      svg.appendChild(label);
    }
    // nodes
    for (const n of state.topology.nodes) {
      const p = pos[n] || { x: 100, y: 100 };
      const g = document.createElementNS(SVG_NS, "g");
      g.setAttribute("class", "node");
      g.setAttribute("transform", `translate(${p.x},${p.y})`);
      const c = document.createElementNS(SVG_NS, "circle");
      c.setAttribute("r", 22);
      g.appendChild(c);
      const t = document.createElementNS(SVG_NS, "text");
      t.textContent = n;
      g.appendChild(t);
      svg.appendChild(g);
      enableDrag(g, n);
    }
  }

  // simple drag-to-reposition (local only; positions not persisted to backend)
  function enableDrag(g, name) {
    let dragging = false;
    g.addEventListener("mousedown", (e) => { dragging = true; e.preventDefault(); });
    window.addEventListener("mouseup", () => dragging = false);
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      const pt = svg.createSVGPoint();
      pt.x = e.clientX; pt.y = e.clientY;
      const cursor = pt.matrixTransform(svg.getScreenCTM().inverse());
      state.topology.positions[name] = { x: cursor.x, y: cursor.y };
      renderTopology();
    });
  }

  // ---------- Routing tables rendering ----------
  function renderTables() {
    const grid = $("#tables-grid");
    grid.innerHTML = "";
    const sorted = [...state.tables].sort((a, b) => a.router.localeCompare(b.router));
    for (const r of sorted) {
      const card = document.createElement("div");
      card.className = "rt-card";
      const h = document.createElement("h3");
      h.textContent = `Router ${r.router}`;
      card.appendChild(h);

      const table = document.createElement("table");
      table.innerHTML = `<thead><tr><th>Dest</th><th>Next hop</th><th>Cost</th></tr></thead>`;
      const tbody = document.createElement("tbody");
      const dests = Object.keys(r.table).sort();
      for (const d of dests) {
        const e = r.table[d];
        const tr = document.createElement("tr");
        const unreachable = e.cost >= INFINITY;
        tr.innerHTML = `
          <td>${d}</td>
          <td>${e.next_hop || "-"}</td>
          <td class="${unreachable ? "cost-inf" : ""}">${unreachable ? "∞" : e.cost}</td>
        `;
        const prevCost = state.prevTables?.[r.router]?.[d];
        if (prevCost === undefined || prevCost !== e.cost) tr.classList.add("flash");
        tbody.appendChild(tr);
      }
      table.appendChild(tbody);
      card.appendChild(table);
      grid.appendChild(card);
    }
  }

  // ---------- Log rendering ----------
  function appendLog(entry) {
    const ol = $("#log");
    const li = document.createElement("li");
    li.className = entry.kind || "info";
    li.innerHTML = `<span class="ts">${entry.ts}</span>${escapeHtml(entry.text)}`;
    ol.appendChild(li);
    while (ol.children.length > 400) ol.removeChild(ol.firstChild);
    ol.parentElement.scrollTop = ol.parentElement.scrollHeight;
  }
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({
      "&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"
    })[c]);
  }

  // ---------- Selectors ----------
  function refreshSelectors() {
    const nodes = state.topology.nodes;
    const links = state.topology.links;

    fillSelect("#rm-node", nodes);
    fillSelect("#add-a", nodes);
    fillSelect("#add-b", nodes);

    const linkOpts = links.map(l => ({
      value: `${l.a}|${l.b}`,
      label: `${l.a} — ${l.b}${l.up ? "" : " (down)"}`,
    }));
    fillSelect("#link-pick", linkOpts);
  }
  function fillSelect(sel, items) {
    const el = $(sel);
    if (!el) return;
    const prev = el.value;
    el.innerHTML = "";
    for (const it of items) {
      const opt = document.createElement("option");
      if (typeof it === "string") { opt.value = it; opt.textContent = it; }
      else { opt.value = it.value; opt.textContent = it.label; }
      el.appendChild(opt);
    }
    if ([...el.options].some(o => o.value === prev)) el.value = prev;
  }

  // ---------- Controls ----------
  document.querySelectorAll("[data-act]").forEach(btn => {
    btn.addEventListener("click", () => {
      const act = btn.dataset.act;
      api(`/api/simulation/${act}`);
      if (act === "start") $("#run-state").textContent = "running";
      if (act === "stop") $("#run-state").textContent = "stopped";
    });
  });

  $("#btn-add-node").onclick = () => {
    const name = $("#new-node").value.trim();
    if (!name) return;
    api("/api/topology/node", "POST", { name, x: 200 + Math.random() * 360, y: 100 + Math.random() * 280 });
    $("#new-node").value = "";
  };
  $("#btn-rm-node").onclick = () => {
    const name = $("#rm-node").value;
    if (name) api(`/api/topology/node/${encodeURIComponent(name)}`, "DELETE");
  };
  $("#btn-add-link").onclick = () => {
    const a = $("#add-a").value, b = $("#add-b").value;
    const cost = parseInt($("#add-cost").value, 10) || 1;
    if (a && b && a !== b) api("/api/topology/link", "POST", { a, b, cost });
  };
  function pickedLink() {
    const v = $("#link-pick").value;
    if (!v) return null;
    const [a, b] = v.split("|");
    return { a, b };
  }
  $("#btn-fail").onclick = () => { const l = pickedLink(); if (l) api("/api/topology/link/fail", "POST", l); };
  $("#btn-recover").onclick = () => { const l = pickedLink(); if (l) api("/api/topology/link/recover", "POST", l); };
  $("#btn-rm-link").onclick = () => { const l = pickedLink(); if (l) api("/api/topology/link", "DELETE", l); };

  $("#btn-clear-log").onclick = () => { $("#log").innerHTML = ""; };
})();
