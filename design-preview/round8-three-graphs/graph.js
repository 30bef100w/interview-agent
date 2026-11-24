(function () {
  const DATA = window.GRAPH_DATA;
  if (!DATA) return;

  const NS = "http://www.w3.org/2000/svg";
  const svg = document.getElementById("canvas");
  const tabs = document.getElementById("tabs");
  const titleEl = document.getElementById("graph-title");
  const subtitleEl = document.getElementById("graph-subtitle");
  const exampleNote = document.getElementById("example-note");
  const roleSelect = document.getElementById("role-filter");
  const hintEl = document.getElementById("recall-hint");

  let key = "kg";
  let nodes = [];
  let edges = [];
  let selected = null;
  let hotNodes = new Set();
  let hotEdges = new Set();
  let scale = 1;
  let tx = 0;
  let ty = 0;
  let viewport = null;

  function truncate(text, n) {
    const s = String(text || "");
    return s.length > n ? s.slice(0, n - 1) + "…" : s;
  }

  function el(name, attrs) {
    const node = document.createElementNS(NS, name);
    Object.entries(attrs || {}).forEach(([k, v]) => node.setAttribute(k, v));
    return node;
  }

  function layout(graph, graphKey) {
    const list = graph.nodes.map((n) => ({ ...n }));
    if (graphKey === "kg") {
      const cols = { Scene: 110, Concept: 390, Question: 690 };
      const groups = { Scene: [], Concept: [], Question: [] };
      list.forEach((n) => (groups[n.type] || groups.Question).push(n));
      Object.entries(groups).forEach(([type, arr]) => {
        const x = cols[type] || 500;
        const step = arr.length > 1 ? 400 / (arr.length - 1) : 0;
        arr.forEach((n, i) => {
          n.x = x;
          n.y = 80 + i * step;
        });
      });
      return list;
    }
    if (graphKey === "mg") {
      const concepts = list.filter((n) => n.type === "Concept");
      const questions = list.filter((n) => n.type !== "Concept");
      const cx = 410;
      const cy = 280;
      concepts.forEach((n, i) => {
        const a = (Math.PI * 2 * i) / Math.max(1, concepts.length) - Math.PI / 2;
        n.x = cx + Math.cos(a) * 170;
        n.y = cy + Math.sin(a) * 150;
      });
      questions.forEach((n, i) => {
        const a = (Math.PI * 2 * i) / Math.max(1, questions.length) - Math.PI / 2 + 0.25;
        n.x = cx + Math.cos(a) * 300;
        n.y = cy + Math.sin(a) * 240;
      });
      return list;
    }
    const cols = { Trigger: 110, Intent: 410, Probe: 700 };
    list.forEach((n, i) => {
      n.x = cols[n.type] || 410;
      const same = list.filter((x) => x.type === n.type);
      const index = same.indexOf(n);
      n.y = 110 + index * (same.length > 1 ? 340 / (same.length - 1) : 0);
    });
    return list;
  }

  function edgeLabel(a, b) {
    return "";
  }

  function render() {
    const graph = DATA[key];
    titleEl.textContent = graph.title;
    subtitleEl.textContent = graph.subtitle;
    exampleNote.hidden = !graph.example;

    nodes = layout(graph, key);
    edges = graph.edges;
    selected = null;
    hotNodes = new Set();
    hotEdges = new Set();

    svg.innerHTML = "";
    viewport = el("g", { transform: `translate(${tx},${ty}) scale(${scale})` });
    svg.appendChild(viewport);

    const map = new Map(nodes.map((n) => [n.id, n]));

    edges.forEach((edge, index) => {
      const a = map.get(edge.source);
      const b = map.get(edge.target);
      if (!a || !b) return;
      const line = el("line", {
        x1: a.x, y1: a.y, x2: b.x, y2: b.y,
        class: "edge", "stroke-linecap": "round",
      });
      line.dataset.index = String(index);
      viewport.appendChild(line);
    });

    nodes.forEach((n) => {
      const grp = el("g", { class: "node", transform: `translate(${n.x},${n.y})` });
      const rect = el("rect", {
        x: -78, y: -19, width: 156, height: 38, rx: 9,
        fill: "#ffffff", stroke: "#cbd5e1", "stroke-width": 1,
      });
      const text = el("text", {
        x: 0, y: 4, "text-anchor": "middle", "font-size": 10.5,
        "font-family": "PingFang SC, Microsoft YaHei, sans-serif", fill: "#334155",
      });
      text.textContent = truncate(n.label, 16);
      const dot = el("circle", {
        cx: -64, cy: 0, r: 3,
        fill: n.type === "Scene" ? "#0369a1" : n.type === "Concept" ? "#38bdf8" : n.type === "Question" ? "#94a3b8" : "#0f172a",
      });
      grp.appendChild(rect);
      grp.appendChild(dot);
      grp.appendChild(text);
      grp.__id = n.id;
      grp.addEventListener("click", (event) => {
        event.stopPropagation();
        select(n.id);
      });
      viewport.appendChild(grp);
    });

    renderRoleOptions();
    updateStats();
    applyHighlight();
    renderDetail(null);
    renderCandidates([]);
    hintEl.textContent = "从场景/种子出发，按 2 跳高亮召回路径";
  }

  function applyHighlight() {
    if (!viewport) return;
    viewport.querySelectorAll(".edge").forEach((line) => {
      line.classList.toggle("is-hot", hotEdges.has(Number(line.dataset.index)));
    });
    viewport.querySelectorAll(".node").forEach((grp) => {
      const id = grp.__id;
      grp.classList.toggle("is-selected", id === selected);
      grp.classList.toggle("is-hot", hotNodes.has(id) && id !== selected);
      grp.classList.toggle("is-dim", hotNodes.size > 0 && !hotNodes.has(id));
    });
  }

  function select(id) {
    selected = id;
    hotNodes = new Set([id]);
    hotEdges = new Set();
    edges.forEach((edge, index) => {
      if (edge.source === id || edge.target === id) {
        hotEdges.add(index);
        hotNodes.add(edge.source);
        hotNodes.add(edge.target);
      }
    });
    applyHighlight();
    renderDetail(id);
    const related = nodes.filter((n) => n.type === "Question" || n.type === "Probe");
    renderCandidates(related.slice(0, 6));
  }

  function renderDetail(id) {
    const typeEl = document.getElementById("detail-type");
    const companyEl = document.getElementById("detail-company");
    const title = document.getElementById("detail-title");
    const desc = document.getElementById("detail-desc");
    const rolesEl = document.getElementById("detail-roles");
    const edgesEl = document.getElementById("detail-edges");

    if (!id) {
      typeEl.textContent = "未选择";
      companyEl.hidden = true;
      title.textContent = "点击左侧节点查看详情";
      desc.textContent = "选择节点后显示类型、角色、定义与关联关系。";
      rolesEl.innerHTML = "";
      edgesEl.innerHTML = '<li class="muted">暂无</li>';
      return;
    }

    const node = nodes.find((n) => n.id === id);
    if (!node) return;
    typeEl.textContent = node.type || "Node";
    const company = Array.isArray(node.company) ? node.company[0] : node.company;
    if (company) {
      companyEl.textContent = "★ " + company;
      companyEl.hidden = false;
    } else {
      companyEl.hidden = true;
    }
    title.textContent = node.label;
    desc.textContent = node.detail || "暂无描述";

    const roles = Array.isArray(node.roles) ? node.roles : [];
    rolesEl.innerHTML = roles
      .map((r) => `<span class="role-tag">${escapeHtml(r)}</span>`)
      .join("");

    const related = [];
    edges.forEach((edge) => {
      if (edge.source === id || edge.target === id) {
        const otherId = edge.source === id ? edge.target : edge.source;
        const other = nodes.find((n) => n.id === otherId);
        if (other) related.push({ relation: edge.relation, label: other.label, type: other.type });
      }
    });
    edgesEl.innerHTML = related.length
      ? related
          .slice(0, 8)
          .map((r) => `<li><b>${escapeHtml(r.relation || "REL")}</b> · ${escapeHtml(r.label)}</li>`)
          .join("")
      : '<li class="muted">暂无</li>';
  }

  function renderCandidates(list) {
    const ol = document.getElementById("candidate-list");
    if (!list.length) {
      ol.innerHTML = '<li class="muted">点击“演示召回”或选择题目节点</li>';
      document.getElementById("stat-candidates").textContent = "0";
      return;
    }
    ol.innerHTML = "";
    list.slice(0, 6).forEach((n) => {
      const li = document.createElement("li");
      const company = Array.isArray(n.company) ? n.company[0] : n.company;
      li.innerHTML = `<b>${escapeHtml(n.type)}</b> ${escapeHtml(n.label)}${
        company ? ` <span style="color:#b45309">★ ${escapeHtml(company)}</span>` : ""
      }`;
      li.style.cursor = "pointer";
      li.addEventListener("click", () => select(n.id));
      ol.appendChild(li);
    });
    document.getElementById("stat-candidates").textContent = String(list.length);
  }

  function renderRoleOptions() {
    const roles = new Set();
    nodes.forEach((n) => (Array.isArray(n.roles) ? n.roles : []).forEach((r) => roles.add(r)));
    const current = roleSelect.value;
    roleSelect.innerHTML = '<option value="">全部岗位</option>';
    Array.from(roles).sort().forEach((r) => {
      const opt = document.createElement("option");
      opt.value = r;
      opt.textContent = r;
      roleSelect.appendChild(opt);
    });
    if (Array.from(roles).includes(current)) roleSelect.value = current;
  }

  function demoRecall() {
    const graph = DATA[key];
    const seed = graph.seed;
    if (!seed) return;
    const adj = new Map();
    edges.forEach((e) => {
      if (!adj.has(e.source)) adj.set(e.source, []);
      if (!adj.has(e.target)) adj.set(e.target, []);
      adj.get(e.source).push(e.target);
      adj.get(e.target).push(e.source);
    });
    const order = [seed];
    const seen = new Set([seed]);
    let level = [seed];
    for (let depth = 0; depth < 2; depth += 1) {
      const next = [];
      level.forEach((id) => {
        (adj.get(id) || []).forEach((other) => {
          if (!seen.has(other)) {
            seen.add(other);
            next.push(other);
            order.push(other);
          }
        });
      });
      level = next;
    }
    hotNodes = new Set();
    hotEdges = new Set();
    selected = null;
    applyHighlight();
    let step = 0;
    const timer = setInterval(() => {
      if (step >= order.length) {
        clearInterval(timer);
        finishRecall(seed, order);
        return;
      }
      const id = order[step];
      hotNodes.add(id);
      edges.forEach((edge, index) => {
        if (edge.source === id || edge.target === id) hotEdges.add(index);
      });
      applyHighlight();
      step += 1;
    }, 140);
  }

  function finishRecall(seed, order) {
    const candidates = order
      .map((id) => nodes.find((n) => n.id === id))
      .filter((n) => n && (n.type === "Question" || n.type === "Probe"));
    renderCandidates(candidates);
    hintEl.textContent = `种子 ${seed.split(":").pop()} · 2 跳召回 ${order.length} 个节点 · 候选 ${candidates.length} 道`;
  }

  function updateStats() {
    document.getElementById("stat-nodes").textContent = String(nodes.length);
    document.getElementById("stat-edges").textContent = String(edges.length);
  }

  function escapeHtml(value) {
    return String(value || "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  function updateViewport() {
    if (viewport) viewport.setAttribute("transform", `translate(${tx},${ty}) scale(${scale})`);
  }

  tabs.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-key]");
    if (!button) return;
    tabs.querySelectorAll("button").forEach((b) => b.classList.remove("is-active"));
    button.classList.add("is-active");
    key = button.dataset.key;
    render();
  });

  document.getElementById("zoom-in").addEventListener("click", () => {
    scale = Math.min(1.8, scale + 0.15);
    updateViewport();
  });
  document.getElementById("zoom-out").addEventListener("click", () => {
    scale = Math.max(0.5, scale - 0.15);
    updateViewport();
  });
  document.getElementById("zoom-reset").addEventListener("click", () => {
    scale = 1; tx = 0; ty = 0;
    updateViewport();
  });
  svg.addEventListener("wheel", (event) => {
    event.preventDefault();
    scale = Math.min(1.8, Math.max(0.5, scale + (event.deltaY > 0 ? -0.1 : 0.1)));
    updateViewport();
  }, { passive: false });

  let dragging = false;
  let dragX = 0;
  let dragY = 0;
  svg.addEventListener("mousedown", (event) => {
    dragging = true;
    dragX = event.clientX;
    dragY = event.clientY;
  });
  window.addEventListener("mousemove", (event) => {
    if (!dragging) return;
    tx += (event.clientX - dragX) * 0.9;
    ty += (event.clientY - dragY) * 0.9;
    dragX = event.clientX;
    dragY = event.clientY;
    updateViewport();
  });
  window.addEventListener("mouseup", () => { dragging = false; });

  roleSelect.addEventListener("change", () => {
    const role = roleSelect.value;
    if (!role) {
      hotNodes = new Set();
      hotEdges = new Set();
      applyHighlight();
      renderCandidates([]);
      hintEl.textContent = "从场景/种子出发，按 2 跳高亮召回路径";
      return;
    }
    const matched = nodes.filter((n) => Array.isArray(n.roles) && n.roles.includes(role));
    hotNodes = new Set(matched.map((n) => n.id));
    hotEdges = new Set();
    edges.forEach((edge, index) => {
      if (hotNodes.has(edge.source) && hotNodes.has(edge.target)) hotEdges.add(index);
    });
    applyHighlight();
    renderCandidates(matched.filter((n) => n.type === "Question" || n.type === "Probe"));
    hintEl.textContent = `岗位 ${role} · 匹配 ${matched.length} 个节点`;
  });

  document.getElementById("demo-recall").addEventListener("click", demoRecall);

  render();
})();