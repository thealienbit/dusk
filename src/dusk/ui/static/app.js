(() => {
  const state = {
    projects: [],
    activeSlug: "",
    activeView: "projects", // projects | dashboard | page | audit | diagrams | search
    activePath: null,
    tree: [],
    zoom: 1,
  };

  const els = {
    brandBtn: document.getElementById("brand-btn"),
    projectSelect: document.getElementById("project-select"),
    searchInput: document.getElementById("search-input"),
    themeToggle: document.getElementById("theme-toggle"),
    navViews: document.getElementById("nav-views"),
    treeHeader: document.getElementById("tree-header"),
    fileTree: document.getElementById("file-tree"),
    content: document.getElementById("content"),
  };

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function api(url) {
    const res = await fetch(url);
    if (!res.ok) {
      let msg = res.statusText;
      try {
        const body = await res.json();
        msg = body.detail || msg;
      } catch (_) {}
      throw new Error(msg);
    }
    return res.json();
  }

  function statusBadge(status) {
    if (!status) return "";
    const map = {
      active: "badge-accent",
      done: "badge-ok",
      accepted: "badge-ok",
      frozen: "badge-ok",
      blocked: "badge-bad",
      superseded: "badge-warn",
      paused: "badge-warn",
      review: "badge-warn",
    };
    return `<span class="badge ${map[status] || ""}">${esc(status)}</span>`;
  }

  function setNavActive(view) {
    els.navViews.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === view);
    });
  }

  function setTreeActive(path) {
    els.fileTree.querySelectorAll(".tree-file").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.path === path);
    });
  }

  async function loadProjects() {
    const data = await api("/api/projects");
    state.projects = data.projects || [];
    els.projectSelect.innerHTML =
      `<option value="">All Projects (${state.projects.length})</option>` +
      state.projects
        .map((p) => `<option value="${esc(p.slug)}">${esc(p.name)} (${esc(p.slug)})</option>`)
        .join("");
    if (state.activeSlug) {
      els.projectSelect.value = state.activeSlug;
    }
  }

  function renderProjectsOverview() {
    state.activeSlug = "";
    state.activeView = "projects";
    state.activePath = null;
    els.projectSelect.value = "";
    els.searchInput.disabled = true;
    els.searchInput.value = "";
    els.navViews.classList.add("hidden");
    els.treeHeader.classList.add("hidden");
    els.fileTree.innerHTML = "";

    if (!state.projects.length) {
      els.content.innerHTML = `
        <div class="page-header">
          <h1>Dusk Vaults</h1>
          <p class="subtitle">Manage and browse documentation vaults across all your projects.</p>
        </div>
        <div class="empty-state">
          <p>No projects registered yet.</p>
          <p>Run <code>dusk init</code> inside a repository or <code>dusk init my-project</code> to create your first vault.</p>
        </div>`;
      return;
    }

    const cards = state.projects
      .map((p) => {
        const s = p.stats;
        const sources = Object.keys(p.sources || {});
        return `
          <div class="card clickable" data-open-project="${esc(p.slug)}">
            <div class="card-title">${esc(p.name)} <span class="badge">${esc(p.slug)}</span></div>
            <div class="card-path">${esc(p.vault_path)}</div>
            <div class="badges">
              ${s ? `<span class="badge">${s.total_pages} pages</span>` : `<span class="badge badge-bad">Vault missing</span>`}
              ${s && s.active_epics ? `<span class="badge badge-accent">${s.active_epics} active epics</span>` : ""}
              ${s && s.active_tasks ? `<span class="badge badge-accent">${s.active_tasks} active tasks</span>` : ""}
              ${s && s.stale_pages ? `<span class="badge badge-warn">${s.stale_pages} stale</span>` : ""}
              ${s && s.unresolved_links ? `<span class="badge badge-bad">${s.unresolved_links} broken links</span>` : ""}
              ${s && s.excalidraw_count ? `<span class="badge">${s.excalidraw_count} drawings</span>` : ""}
            </div>
            <div class="subtitle" style="font-size:12px;">
              Sources: ${sources.length ? sources.map((k) => `<code>${esc(k)}</code>`).join(", ") : "none"}
            </div>
          </div>`;
      })
      .join("");

    els.content.innerHTML = `
      <div class="page-header">
        <h1>Projects</h1>
        <p class="subtitle">${state.projects.length} registered documentation vault(s)</p>
      </div>
      <div class="grid-cards">${cards}</div>`;

    els.content.querySelectorAll("[data-open-project]").forEach((card) => {
      card.addEventListener("click", () => selectProject(card.dataset.openProject));
    });
  }

  function renderTreeNodes(nodes, depth = 0) {
    return nodes
      .map((node) => {
        if (node.kind === "folder") {
          const openAttr = depth === 0 && ["systems", "work", "reference"].includes(node.name) ? " open" : "";
          return `
            <details class="tree-folder"${openAttr}>
              <summary>${esc(node.name)}</summary>
              <div class="tree-children">${renderTreeNodes(node.children || [], depth + 1)}</div>
            </details>`;
        }
        const label = node.name.replace(/\.excalidraw\.md$/, " ✎").replace(/\.md$/, "");
        return `
          <button class="tree-file" data-path="${esc(node.path)}" title="${esc(node.path)}">
            <span>${esc(label)}</span>
            ${node.status ? statusBadge(node.status) : ""}
          </button>`;
      })
      .join("");
  }

  async function selectProject(slug) {
    if (!slug) {
      renderProjectsOverview();
      return;
    }
    state.activeSlug = slug;
    els.projectSelect.value = slug;
    els.searchInput.disabled = false;
    els.navViews.classList.remove("hidden");
    els.treeHeader.classList.remove("hidden");

    const treeData = await api(`/api/projects/${encodeURIComponent(slug)}/tree`);
    state.tree = treeData.tree || [];
    els.fileTree.innerHTML = renderTreeNodes(state.tree);
    els.fileTree.querySelectorAll(".tree-file").forEach((btn) => {
      btn.addEventListener("click", () => openPage(btn.dataset.path));
    });

    await openDashboard();
  }

  async function openDashboard() {
    state.activeView = "dashboard";
    state.activePath = null;
    setNavActive("dashboard");
    setTreeActive(null);

    const data = await api(`/api/projects/${encodeURIComponent(state.activeSlug)}/dashboard`);
    const p = data.project;
    const s = p.stats || {};

    const epicRows = (data.epics || [])
      .map(
        (e) => `<tr>
          <td><button class="link-btn" data-open-page="${esc(e.path)}">${esc(e.path.split("/").slice(-1)[0].replace(/\.md$/, ""))}</button></td>
          <td>${statusBadge(e.status)}</td>
          <td>${esc(e.owner || "—")}</td>
          <td>${esc(e.updated || "—")}</td>
        </tr>`
      )
      .join("");

    const taskRows = (data.tasks || [])
      .map(
        (t) => `<tr>
          <td><button class="link-btn" data-open-page="${esc(t.path)}">${esc(t.path.split("/").slice(-1)[0].replace(/\.md$/, ""))}</button></td>
          <td>${statusBadge(t.status)}</td>
          <td><span class="badge">${esc(t.priority || "—")}</span></td>
          <td>${esc(t.epic || "_tasks")}</td>
          <td>${esc(t.owner || "—")}</td>
        </tr>`
      )
      .join("");

    const freshRows = (data.freshness || [])
      .map(
        (f) => `<tr>
          <td><button class="link-btn" data-open-page="${esc(f.path)}">${esc(f.path)}</button></td>
          <td><code>${esc(f.source_repo || "—")}</code></td>
          <td><code>${esc(f.last_validated_commit || "unvalidated")}</code></td>
          <td>${esc(f.updated || "—")}</td>
          <td>${f.is_stale ? `<span class="badge badge-warn">Stale (${f.age_days}d / ${f.ttl_days}d)</span>` : `<span class="badge badge-ok">Fresh</span>`}</td>
        </tr>`
      )
      .join("");

    const decisionRows = (data.decisions || [])
      .map(
        (d) => `<tr>
          <td><button class="link-btn" data-open-page="${esc(d.path)}">${esc(d.path.replace(/^decisions\//, "").replace(/\.md$/, ""))}</button></td>
          <td>${statusBadge(d.status)}</td>
          <td><code>${esc(d.source_repo || "—")}</code></td>
          <td>${esc(d.created || "—")}</td>
        </tr>`
      )
      .join("");

    els.content.innerHTML = `
      <div class="page-header">
        <h1>${esc(p.name)}</h1>
        <p class="subtitle">${esc(p.vault_path)}</p>
      </div>

      <div class="stats-row">
        <div class="stat-box"><div class="stat-label">Pages</div><div class="stat-value">${s.total_pages || 0}</div></div>
        <div class="stat-box"><div class="stat-label">Active Epics</div><div class="stat-value">${s.active_epics || 0}</div></div>
        <div class="stat-box"><div class="stat-label">Active Tasks</div><div class="stat-value">${s.active_tasks || 0}</div></div>
        <div class="stat-box"><div class="stat-label">Stale Docs</div><div class="stat-value">${s.stale_pages || 0}</div></div>
        <div class="stat-box"><div class="stat-label">Broken Links</div><div class="stat-value">${s.unresolved_links || 0}</div></div>
      </div>

      <div class="section-card">
        <h2>Epics <span>${(data.epics || []).length}</span></h2>
        ${epicRows ? `<table><thead><tr><th>Epic</th><th>Status</th><th>Owner</th><th>Updated</th></tr></thead><tbody>${epicRows}</tbody></table>` : `<p class="subtitle">No epics in <code>work/</code> yet.</p>`}
      </div>

      <div class="section-card">
        <h2>Open Tasks <span>${(data.tasks || []).length}</span></h2>
        ${taskRows ? `<table><thead><tr><th>Task</th><th>Status</th><th>Priority</th><th>Epic</th><th>Owner</th></tr></thead><tbody>${taskRows}</tbody></table>` : `<p class="subtitle">No open tasks.</p>`}
      </div>

      <div class="section-card">
        <h2>Systems &amp; Reference Freshness <span>${(data.freshness || []).length}</span></h2>
        ${freshRows ? `<table><thead><tr><th>Page</th><th>Source Repo</th><th>Validated Commit</th><th>Updated</th><th>Status</th></tr></thead><tbody>${freshRows}</tbody></table>` : `<p class="subtitle">No source-backed system or reference pages yet.</p>`}
      </div>

      <div class="section-card">
        <h2>Recent Decisions <span>${(data.decisions || []).length}</span></h2>
        ${decisionRows ? `<table><thead><tr><th>Decision</th><th>Status</th><th>Repo</th><th>Created</th></tr></thead><tbody>${decisionRows}</tbody></table>` : `<p class="subtitle">No decisions recorded yet.</p>`}
      </div>`;

    bindPageButtons(els.content);
  }

  function bindPageButtons(root) {
    root.querySelectorAll("[data-open-page]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        openPage(btn.dataset.openPage);
      });
    });
  }

  function renderMarkdownWithWikilinks(markdown, linkMap) {
    // Replace [[target|alias]] before markdown parsing while protecting code fences.
    const parts = markdown.split(/(```[\s\S]*?```|`[^`]+`)/g);
    const transformed = parts
      .map((part, idx) => {
        if (idx % 2 === 1) return part;
        return part.replace(/\[\[([^\]|#]+)(?:#([^\]|]*))?(?:\|([^\]]*))?\]\]/g, (_, target, heading, alias) => {
          const clean = target.trim();
          const label = (alias || clean).trim();
          const resolved = linkMap[clean];
          if (resolved) {
            return `<a href="#" class="vault-link" data-open-page="${esc(resolved)}">${esc(label)}</a>`;
          }
          return `<span class="broken-link" title="Unresolved link: ${esc(clean)}">[[${esc(label)}]]</span>`;
        });
      })
      .join("");

    if (window.marked) {
      return window.marked.parse(transformed);
    }
    return `<pre>${esc(transformed)}</pre>`;
  }

  async function openPage(path) {
    state.activeView = "page";
    state.activePath = path;
    setNavActive(null);
    setTreeActive(path);

    const data = await api(
      `/api/projects/${encodeURIComponent(state.activeSlug)}/page?path=${encodeURIComponent(path)}`
    );

    if (data.is_excalidraw) {
      await renderExcalidrawView(path);
      return;
    }

    const fm = data.frontmatter || {};
    const badges = [
      `<span class="badge">${esc(data.zone)}</span>`,
      fm.type ? `<span class="badge badge-accent">${esc(fm.type)}</span>` : "",
      fm.kind ? `<span class="badge">${esc(fm.kind)}</span>` : "",
      fm.status ? statusBadge(fm.status) : "",
      fm.source_repo ? `<span class="badge">repo: ${esc(fm.source_repo)}</span>` : "",
      fm.last_validated_commit ? `<span class="badge badge-ok">@${esc(fm.last_validated_commit)}</span>` : "",
    ]
      .filter(Boolean)
      .join("");

    const fmRows = Object.entries(fm)
      .map(([k, v]) => `<div class="meta-kv"><span class="meta-k">${esc(k)}</span><span class="meta-v">${esc(Array.isArray(v) ? v.join(", ") : v)}</span></div>`)
      .join("");

    const outLinks = (data.links || [])
      .map((l) => `<li><button class="link-btn" data-open-page="${esc(l)}">${esc(l)}</button></li>`)
      .join("");
    const backLinks = (data.backlinks || [])
      .map((l) => `<li><button class="link-btn" data-open-page="${esc(l)}">${esc(l)}</button></li>`)
      .join("");
    const broken = (data.unresolved_links || [])
      .map((l) => `<li><span class="broken-link">[[${esc(l)}]]</span></li>`)
      .join("");

    const htmlBody = renderMarkdownWithWikilinks(data.content || "", data.link_map || {});

    els.content.innerHTML = `
      <div class="page-header">
        <div class="subtitle" style="font-family:var(--font-mono);font-size:12px;">${esc(data.path)}</div>
        <div class="badges">${badges}</div>
      </div>
      <div class="reader-grid">
        <article class="markdown-body">${htmlBody}</article>
        <aside class="meta-panel">
          <h3>Frontmatter</h3>
          ${fmRows || `<p class="subtitle">None</p>`}
          <h3>Outgoing Links (${(data.links || []).length})</h3>
          <ul class="link-list">${outLinks || `<li class="subtitle">None</li>`}</ul>
          <h3>Backlinks (${(data.backlinks || []).length})</h3>
          <ul class="link-list">${backLinks || `<li class="subtitle">None</li>`}</ul>
          ${broken ? `<h3>Unresolved (${data.unresolved_links.length})</h3><ul class="link-list">${broken}</ul>` : ""}
        </aside>
      </div>`;

    bindPageButtons(els.content);

    // Render Mermaid blocks if Mermaid CDN loaded.
    if (window.mermaid) {
      const blocks = els.content.querySelectorAll("pre code.language-mermaid");
      if (blocks.length) {
        const theme = document.documentElement.dataset.theme === "light" ? "default" : "dark";
        window.mermaid.initialize({ startOnLoad: false, theme });
        blocks.forEach((codeEl) => {
          const div = document.createElement("div");
          div.className = "mermaid";
          div.textContent = codeEl.textContent;
          codeEl.parentElement.replaceWith(div);
        });
        try {
          await window.mermaid.run({ querySelector: ".mermaid" });
        } catch (_) {}
      }
    }
  }

  // Pure SVG fallback renderer for Excalidraw scenes (works completely offline!)
  function renderSceneToSvg(scene) {
    const elsList = (scene.elements || []).filter((e) => !e.isDeleted);
    if (!elsList.length) return `<p class="subtitle">Empty drawing</p>`;

    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const e of elsList) {
      const x1 = e.x || 0;
      const y1 = e.y || 0;
      let x2 = x1 + (e.width || 0);
      let y2 = y1 + (e.height || 0);
      if (Array.isArray(e.points)) {
        for (const [px, py] of e.points) {
          minX = Math.min(minX, x1 + px);
          minY = Math.min(minY, y1 + py);
          maxX = Math.max(maxX, x1 + px);
          maxY = Math.max(maxY, y1 + py);
        }
      }
      minX = Math.min(minX, x1, x2);
      minY = Math.min(minY, y1, y2);
      maxX = Math.max(maxX, x1, x2);
      maxY = Math.max(maxY, y1, y2);
    }
    const pad = 40;
    const vbX = minX - pad;
    const vbY = minY - pad;
    const vbW = Math.max(200, maxX - minX + pad * 2);
    const vbH = Math.max(200, maxY - minY + pad * 2);

    const svgParts = [
      `<svg xmlns="http://www.w3.org/2000/svg" width="${Math.round(vbW)}" height="${Math.round(vbH)}" viewBox="${vbX} ${vbY} ${vbW} ${vbH}" style="background:#ffffff;font-family:Helvetica,Arial,sans-serif">`,
      `<defs><marker id="arrowhead" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto"><polygon points="0 0, 10 3.5, 0 7" fill="#1e1e1e" /></marker></defs>`,
    ];

    for (const e of elsList) {
      const stroke = e.strokeColor || "#1e1e1e";
      const fill = e.backgroundColor && e.backgroundColor !== "transparent" ? e.backgroundColor : "none";
      const sw = e.strokeWidth || 1;
      const dash = e.strokeStyle === "dashed" ? ` stroke-dasharray="8 6"` : "";
      const op = (e.opacity ?? 100) / 100;

      if (e.type === "frame") {
        svgParts.push(`<rect x="${e.x}" y="${e.y}" width="${e.width}" height="${e.height}" fill="#fafafa" stroke="#adb5bd" stroke-width="2" rx="6" />`);
        if (e.name) {
          svgParts.push(`<text x="${e.x + 12}" y="${e.y - 8}" font-size="14" fill="#495057" font-weight="600">${esc(e.name)}</text>`);
        }
      } else if (e.type === "rectangle") {
        const rx = e.roundness ? 8 : 0;
        svgParts.push(`<rect x="${e.x}" y="${e.y}" width="${e.width}" height="${e.height}" rx="${rx}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" opacity="${op}"${dash} />`);
      } else if (e.type === "ellipse") {
        svgParts.push(`<ellipse cx="${e.x + e.width / 2}" cy="${e.y + e.height / 2}" rx="${e.width / 2}" ry="${e.height / 2}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" opacity="${op}"${dash} />`);
      } else if (e.type === "diamond") {
        const cx = e.x + e.width / 2, cy = e.y + e.height / 2;
        const pts = `${cx},${e.y} ${e.x + e.width},${cy} ${cx},${e.y + e.height} ${e.x},${cy}`;
        svgParts.push(`<polygon points="${pts}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}" opacity="${op}"${dash} />`);
      } else if ((e.type === "arrow" || e.type === "line") && Array.isArray(e.points) && e.points.length >= 2) {
        const d = e.points.map(([px, py], i) => `${i === 0 ? "M" : "L"}${e.x + px} ${e.y + py}`).join(" ");
        const marker = e.type === "arrow" && e.endArrowhead !== null ? ` marker-end="url(#arrowhead)"` : "";
        svgParts.push(`<path d="${d}" fill="none" stroke="${stroke}" stroke-width="${sw}" opacity="${op}"${dash}${marker} />`);
      } else if (e.type === "text" && e.text) {
        const fs = e.fontSize || 16;
        const lh = fs * (e.lineHeight || 1.25);
        const lines = String(e.text).split("\n");
        const anchor = e.textAlign === "center" ? "middle" : e.textAlign === "right" ? "end" : "start";
        const tx = e.textAlign === "center" ? e.x + (e.width || 0) / 2 : e.textAlign === "right" ? e.x + (e.width || 0) : e.x;
        const fontFamily = e.fontFamily === 3 ? "monospace" : "Helvetica, Arial, sans-serif";
        const tspans = lines
          .map((ln, idx) => `<tspan x="${tx}" dy="${idx === 0 ? fs : lh}">${esc(ln)}</tspan>`)
          .join("");
        svgParts.push(`<text x="${tx}" y="${e.y}" font-size="${fs}" font-family="${fontFamily}" text-anchor="${anchor}" fill="${stroke}" opacity="${op}">${tspans}</text>`);
      }
    }

    svgParts.push(`</svg>`);
    return svgParts.join("");
  }

  async function renderExcalidrawView(path) {
    state.zoom = 0.65;
    const data = await api(
      `/api/projects/${encodeURIComponent(state.activeSlug)}/excalidraw?path=${encodeURIComponent(path)}`
    );
    const count = (data.scene.elements || []).length;
    els.content.innerHTML = `
      <div class="page-header">
        <h1>${esc(path.split("/").slice(-1)[0])}</h1>
        <p class="subtitle">${esc(path)} · ${count} elements</p>
      </div>
      <div class="excalidraw-toolbar">
        <div>
          <button class="btn" id="zoom-out">− Zoom</button>
          <button class="btn" id="zoom-reset">Fit</button>
          <button class="btn" id="zoom-in">+ Zoom</button>
        </div>
        <span class="subtitle" id="zoom-label">65%</span>
      </div>
      <div class="excalidraw-stage" id="excalidraw-stage"></div>`;

    const stage = document.getElementById("excalidraw-stage");
    stage.innerHTML = renderSceneToSvg(data.scene);
    const svg = stage.querySelector("svg");

    function applyZoom() {
      if (svg) svg.style.transform = `scale(${state.zoom})`;
      document.getElementById("zoom-label").textContent = `${Math.round(state.zoom * 100)}%`;
    }
    applyZoom();
    document.getElementById("zoom-out").onclick = () => { state.zoom = Math.max(0.15, state.zoom - 0.15); applyZoom(); };
    document.getElementById("zoom-in").onclick = () => { state.zoom = Math.min(2.5, state.zoom + 0.15); applyZoom(); };
    document.getElementById("zoom-reset").onclick = () => { state.zoom = 0.65; applyZoom(); };
  }

  async function openDiagramsList() {
    state.activeView = "diagrams";
    state.activePath = null;
    setNavActive("diagrams");
    setTreeActive(null);

    const data = await api(`/api/projects/${encodeURIComponent(state.activeSlug)}/dashboard`);
    const drawings = data.drawings || [];
    els.content.innerHTML = `
      <div class="page-header">
        <h1>Excalidraw Drawings</h1>
        <p class="subtitle">${drawings.length} drawing(s) in <code>Excalidraw/</code></p>
      </div>
      ${
        drawings.length
          ? `<div class="grid-cards">${drawings
              .map(
                (p) => `<div class="card clickable" data-open-page="${esc(p)}">
                  <div class="card-title">${esc(p.split("/").slice(-1)[0].replace(/\.excalidraw\.md$/, ""))}</div>
                  <div class="card-path">${esc(p)}</div>
                </div>`
              )
              .join("")}</div>`
          : `<div class="empty-state">No Excalidraw drawings found. Add Python frame modules in <code>_meta/diagrams/</code> and run <code>dusk diagram build ${esc(state.activeSlug)}</code>.</div>`
      }`;
    bindPageButtons(els.content);
  }

  async function openAudit(graphOnly = false) {
    state.activeView = "audit";
    state.activePath = null;
    setNavActive("audit");
    setTreeActive(null);

    els.content.innerHTML = `<div class="page-header"><h1>Audit &amp; Drift</h1><p class="subtitle">Running audit…</p></div>`;
    const data = await api(
      `/api/projects/${encodeURIComponent(state.activeSlug)}/audit?graph_only=${graphOnly}`
    );

    const rows = (data.findings || [])
      .map(
        (f) => `<tr>
          <td><span class="badge ${f.level === "error" ? "badge-bad" : "badge-warn"}">${esc(f.level.toUpperCase())}</span></td>
          <td><button class="link-btn" data-open-page="${esc(f.page)}">${esc(f.page)}</button></td>
          <td>${esc(f.message)}</td>
        </tr>`
      )
      .join("");

    els.content.innerHTML = `
      <div class="page-header">
        <h1>Audit &amp; Drift</h1>
        <p class="subtitle">Deterministic graph, root-layout, TTL, source diff, and assertion verification.</p>
      </div>
      <div style="display:flex;gap:10px;margin-bottom:18px;">
        <button class="btn ${!graphOnly ? "btn-primary" : ""}" id="run-full-audit">Full Source + Graph Audit</button>
        <button class="btn ${graphOnly ? "btn-primary" : ""}" id="run-graph-audit">Graph Only</button>
      </div>
      <div class="stats-row">
        <div class="stat-box"><div class="stat-label">Status</div><div class="stat-value">${data.clean ? "Clean" : "Attention"}</div></div>
        <div class="stat-box"><div class="stat-label">Errors</div><div class="stat-value">${data.error_count}</div></div>
        <div class="stat-box"><div class="stat-label">Drift Findings</div><div class="stat-value">${data.drift_count}</div></div>
      </div>
      <div class="section-card">
        <h2>Findings <span>${(data.findings || []).length}</span></h2>
        ${rows ? `<table><thead><tr><th>Level</th><th>Page</th><th>Message</th></tr></thead><tbody>${rows}</tbody></table>` : `<p class="subtitle">No findings — vault is clean.</p>`}
      </div>`;

    document.getElementById("run-full-audit").onclick = () => openAudit(false);
    document.getElementById("run-graph-audit").onclick = () => openAudit(true);
    bindPageButtons(els.content);
  }

  async function runSearch(query) {
    if (!state.activeSlug || !query.trim()) return;
    state.activeView = "search";
    setNavActive(null);
    const data = await api(
      `/api/projects/${encodeURIComponent(state.activeSlug)}/search?q=${encodeURIComponent(query)}`
    );
    const hits = data.hits || [];
    els.content.innerHTML = `
      <div class="page-header">
        <h1>Search: "${esc(query)}"</h1>
        <p class="subtitle">${data.total} matching page(s)</p>
      </div>
      ${
        hits.length
          ? hits
              .map(
                (h) => `<div class="section-card">
                  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                    <button class="link-btn" style="font-weight:650;" data-open-page="${esc(h.path)}">${esc(h.path)}</button>
                    ${h.type ? `<span class="badge">${esc(h.type)}</span>` : ""}
                  </div>
                  ${(h.lines || [])
                    .map((ln) => `<div style="font-family:var(--font-mono);font-size:12px;color:var(--text-muted);">L${ln.line}: ${esc(ln.snippet)}</div>`)
                    .join("")}
                </div>`
              )
              .join("")
          : `<div class="empty-state">No matches found for <code>${esc(query)}</code>.</div>`
      }`;
    bindPageButtons(els.content);
  }

  // Event wiring
  els.brandBtn.addEventListener("click", async () => {
    await loadProjects();
    renderProjectsOverview();
  });

  els.projectSelect.addEventListener("change", () => selectProject(els.projectSelect.value));

  els.navViews.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.view === "dashboard") openDashboard();
      if (btn.dataset.view === "audit") openAudit(false);
      if (btn.dataset.view === "diagrams") openDiagramsList();
    });
  });

  let searchTimer = null;
  els.searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    const q = els.searchInput.value.trim();
    if (!q) {
      if (state.activeSlug) openDashboard();
      return;
    }
    searchTimer = setTimeout(() => runSearch(q), 220);
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && document.activeElement !== els.searchInput && !els.searchInput.disabled) {
      e.preventDefault();
      els.searchInput.focus();
    }
  });

  els.themeToggle.addEventListener("click", () => {
    const html = document.documentElement;
    const next = html.dataset.theme === "dark" ? "light" : "dark";
    html.dataset.theme = next;
    els.themeToggle.textContent = next === "dark" ? "Light" : "Dark";
  });

  // Boot
  (async () => {
    try {
      await loadProjects();
      renderProjectsOverview();
    } catch (err) {
      els.content.innerHTML = `<div class="empty-state">Failed to load Dusk projects: ${esc(err.message)}</div>`;
    }
  })();
})();
