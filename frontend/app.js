const state = {
  view: "home",
  tab: "overview",
  project: null,
  projects: [],
  metrics: {},
  recentProjects: [],
  providers: [],
  settings: {},
  preview: null,
  searchTimer: null,
  pollers: new Set(),
  busy: false,
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const main = $("#main-content");
const modal = $("#modal");
const modalContent = $("#modal-content");
const modalFooter = $("#modal-footer");
const fileInput = $("#file-input");

function esc(value = "") {
  return String(value).replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}

function label(value = "") {
  return String(value).replaceAll("_", " ").replaceAll("-", " ").replace(/\b\w/g, char => char.toUpperCase());
}

function shortHash(value = "") {
  return value ? `${value.slice(0, 12)}…${value.slice(-6)}` : "—";
}

function date(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function relative(value) {
  if (!value) return "—";
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)}h ago`;
  return `${Math.floor(minutes / 1440)}d ago`;
}

function bytes(value = 0) {
  const size = Number(value);
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

function pill(value, extra = "") {
  const key = String(value || "unknown").toLowerCase().replace(/[^a-z0-9_-]/g, "-");
  return `<span class="status-pill ${esc(key)} ${extra}">${esc(label(value || "unknown"))}</span>`;
}

function button(text, action, options = {}) {
  const cls = options.className || "button button-quiet button-small";
  const attrs = options.attrs || "";
  const title = options.title ? ` title="${esc(options.title)}"` : "";
  const disabled = options.disabled ? " disabled" : "";
  return `<button class="${esc(cls)}" data-action="${esc(action)}" ${attrs}${title}${disabled}>${text}</button>`;
}

function empty(title, copy, action = "", actionText = "") {
  return `<div class="empty-state"><div class="empty-state-icon">◇</div><h3>${esc(title)}</h3><p>${esc(copy)}</p>${action ? button(esc(actionText), action, { className: "button button-primary button-small" }) : ""}</div>`;
}

function toast(message, type = "") {
  const node = document.createElement("div");
  node.className = `toast ${type}`;
  node.textContent = message;
  $("#toast-region").append(node);
  setTimeout(() => node.remove(), 4600);
}

function showModal(title, content, actions = [], subtitle = "", eyebrow = "TASKSPLIT STUDIO") {
  $("#modal-title").textContent = title;
  $("#modal-subtitle").textContent = subtitle;
  $("#modal-eyebrow").textContent = eyebrow;
  modalContent.innerHTML = content;
  modalFooter.innerHTML = actions.join("");
  if (!modal.open) modal.showModal();
}

function closeModal() {
  if (modal.open) modal.close();
}

async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("Accept", "application/json");
  let body = options.body;
  if (body !== undefined && typeof body !== "string" && !(body instanceof Blob)) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(body);
  }
  const response = await fetch(path, { ...options, headers, body });
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) throw new Error(payload?.error || payload || `Request failed (${response.status})`);
  return payload;
}

async function download(path, fallbackName, options = {}) {
  const response = await fetch(path, { ...options, headers: { Accept: "application/octet-stream", ...(options.headers || {}) } });
  if (!response.ok) {
    let message = `Download failed (${response.status})`;
    try { message = (await response.json()).error || message; } catch { }
    throw new Error(message);
  }
  const blob = await response.blob();
  const header = response.headers.get("content-disposition") || "";
  const match = header.match(/filename="?([^";]+)"?/i);
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(blob);
  anchor.download = match ? match[1] : fallbackName;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
}

async function refreshWorkspace() {
  const [dashboard, projectsResult, providersResult, settingsResult, health] = await Promise.all([
    request("/api/dashboard"), request("/api/projects"), request("/api/providers"), request("/api/settings"), request("/api/health"),
  ]);
  state.metrics = dashboard.metrics || {};
  state.recentProjects = dashboard.recent_projects || [];
  state.projects = projectsResult.projects || [];
  state.providers = providersResult.providers || [];
  state.settings = settingsResult.settings || {};
  $("#app-version").textContent = health.version || "local";
  $("#nav-project-count").textContent = state.projects.filter(item => item.status !== "archived").length;
  renderSidebar();
}

async function refreshProject(id = state.project?.id) {
  if (!id) return;
  const result = await request(`/api/projects/${encodeURIComponent(id)}`);
  state.project = result.project;
  await refreshWorkspace();
  render();
}

function renderSidebar() {
  const recent = state.recentProjects.length ? state.recentProjects : state.projects.filter(project => project.status !== "archived").slice(0, 5);
  $("#recent-projects").innerHTML = recent.slice(0, 6).map(project => `
    <button class="recent-project ${state.project?.id === project.id ? "active" : ""}" data-action="open-project" data-id="${esc(project.id)}">
      <span class="project-dot"></span><span class="recent-project-name">${esc(project.name)}</span>
    </button>`).join("") || `<div class="recent-empty">No projects yet</div>`;
  $$(".primary-nav .nav-item").forEach(item => item.classList.toggle("active", (state.view === "home" && item.dataset.action === "home") || (state.view === "projects" && item.dataset.action === "projects")));
  $$(".sidebar-footer .nav-item").forEach(item => item.classList.toggle("active", state.view === item.dataset.action));
}

function render() {
  renderSidebar();
  if (state.view === "home") renderHome();
  else if (state.view === "projects") renderProjects();
  else if (state.view === "providers") renderProviders();
  else if (state.view === "settings") renderSettings();
  else if (state.view === "project" && state.project) renderProject();
  const crumb = $("#breadcrumbs");
  if (state.view === "project" && state.project) {
    crumb.innerHTML = `<button class="crumb-link" data-action="projects">Projects</button><span class="crumb-separator">/</span><strong>${esc(state.project.name)}</strong><span class="crumb-separator">/</span><span class="crumb-muted">${esc(label(state.tab))}</span>`;
  } else {
    const text = { home: "Overview", projects: "Projects", providers: "AI providers", settings: "Settings" }[state.view] || "Workspace";
    crumb.innerHTML = `<span class="crumb-muted">WORKSPACE</span><span class="crumb-separator">/</span><strong>${esc(text)}</strong>`;
  }
}

function metricCard(title, value, note, icon = "◌") {
  return `<article class="metric-card"><span class="metric-icon">${icon}</span><div class="metric-label">${esc(title)}</div><div class="metric-value">${esc(value)}</div><div class="metric-note">${esc(note)}</div></article>`;
}

function projectRow(project) {
  const counts = project.counts || {};
  return `<button class="project-row" data-action="open-project" data-id="${esc(project.id)}">
    <span class="project-glyph">${esc(project.name.slice(0, 1).toUpperCase())}</span>
    <span class="project-row-copy"><strong>${esc(project.name)}</strong><small>${esc(project.summary || "No brief yet")}</small>
    <span class="project-row-meta">${pill(project.status)} <span>${esc(relative(project.updated_at))}</span></span></span>
    <span class="project-counts"><span>${counts.components ?? 0}<small>components</small></span><span>${counts.requirements ?? 0}<small>requirements</small></span></span>
  </button>`;
}

function renderHome() {
  const metrics = state.metrics;
  const recent = state.recentProjects;
  main.innerHTML = `<section class="page-heading"><div class="page-heading-copy"><p class="eyebrow">ENGINEERING WORKSPACE</p><h1>Turn the brief into a buildable plan.</h1><p class="lede">Keep source material traceable, split work into reviewable components, and track what is actually verified.</p></div><div class="heading-actions">${button("＋ New project", "new-project", { className: "button button-primary" })}</div></section>
    <section class="metrics-grid">
      ${metricCard("Active projects", metrics.active_projects ?? 0, `${metrics.projects ?? 0} total, excluding archived`, "◫")}
      ${metricCard("Requirements", metrics.requirements ?? 0, "Source-linked, reviewable records", "≋")}
      ${metricCard("Components", metrics.components ?? 0, `${metrics.awaiting_review ?? 0} awaiting review`, "⬡")}
      ${metricCard("Needs attention", (metrics.pending_tasks ?? 0) + (metrics.failed_validation ?? 0) + (metrics.running_jobs ?? 0), `${metrics.pending_tasks ?? 0} task approvals · ${metrics.failed_validation ?? 0} failed checks`, "◉")}
    </section>
    <section class="content-grid">
      <div class="panel"><div class="panel-header"><div><h2>Recent projects</h2><p>Your latest active workspaces</p></div>${button("View all", "projects", { className: "button button-quiet button-small" })}</div>
        <div class="panel-body flush">${recent.length ? `<div class="project-list">${recent.map(projectRow).join("")}</div>` : empty("Your workspace is ready", "Create a project from a brief, or start with the sample scenario.", "new-project", "Create a project")}</div></div>
      <div class="stack"><div class="panel"><div class="panel-header"><div><h2>Project flow</h2><p>Each step leaves an auditable trail</p></div></div><div class="panel-body"><div class="flow-steps"><div><span>01</span><strong>Preserve sources</strong><small>Original files stay local and hash-checked.</small></div><div><span>02</span><strong>Review analysis</strong><small>Heuristic output is a proposal, not a verdict.</small></div><div><span>03</span><strong>Package components</strong><small>Approve specs and individual task exports.</small></div><div><span>04</span><strong>Verify with evidence</strong><small>Imported code is never executed here.</small></div></div></div></div>
      <div class="callout info"><strong>Privacy by default</strong><p>Local analysis never contacts a model. Remote analysis shows the exact text and prompt before you approve transmission.</p></div></div>
    </section>`;
}

function renderProjects() {
  const active = state.projects.filter(project => project.status !== "archived");
  const archived = state.projects.filter(project => project.status === "archived");
  main.innerHTML = `<section class="page-heading"><div class="page-heading-copy"><p class="eyebrow">WORKSPACE</p><h1>Projects</h1><p class="lede">Briefs, requirements, component specifications, delivery tasks, and evidence in one place.</p></div><div class="heading-actions">${button("＋ New project", "new-project", { className: "button button-primary" })}</div></section>
    <div class="panel"><div class="panel-header"><div><h2>All projects</h2><p>${active.length} active or paused · ${archived.length} archived</p></div><span class="tag">Local SQLite workspace</span></div><div class="panel-body flush">${active.length ? `<div class="project-list">${active.map(projectRow).join("")}</div>` : empty("No projects yet", "Create a project to preserve a brief and begin decomposing work.", "new-project", "Create the first project")}</div></div>
    ${archived.length ? `<div class="panel section-gap"><div class="panel-header"><div><h2>Archived</h2><p>Archived projects remain in history and exports.</p></div></div><div class="panel-body flush"><div class="project-list">${archived.map(projectRow).join("")}</div></div></div>` : ""}`;
}

const PROJECT_TABS = [
  ["overview", "Overview"], ["sources", "Sources"], ["requirements", "Requirements"], ["architecture", "Architecture"], ["components", "Components"], ["tasks", "Build tasks"], ["validation", "Validation"], ["history", "History & audit"], ["exports", "Exports"],
];

function renderProject() {
  const project = state.project;
  const counts = project.counts || {};
  const jobs = (project.jobs || []).filter(job => ["queued", "running"].includes(job.status));
  const nav = PROJECT_TABS.map(([key, text]) => `<button class="tab-button ${state.tab === key ? "active" : ""}" data-action="project-tab" data-tab="${key}">${esc(text)}${key === "sources" ? `<span class="tab-count">${counts.sources || 0}</span>` : key === "requirements" ? `<span class="tab-count">${counts.requirements || 0}</span>` : key === "components" ? `<span class="tab-count">${counts.components || 0}</span>` : key === "tasks" ? `<span class="tab-count">${counts.tasks || 0}</span>` : ""}</button>`).join("");
  const lastAnalysis = (project.audit_events || []).find(event => event.action === "analysis.completed");
  const catalogLabel = lastAnalysis ? `Catalog: ${lastAnalysis.payload?.catalog_name || lastAnalysis.payload?.catalog || "Generic built-in"}` : "";
  main.innerHTML = `<section class="project-hero"><div class="project-hero-content"><div><p class="eyebrow">PROJECT WORKSPACE · ${esc(project.id.slice(0, 8))}</p><h1>${esc(project.name)}</h1><p class="project-summary">${esc(project.summary || "Add a brief or sources to begin.")}</p><div class="hero-meta">${pill(project.status)} <span>Updated ${esc(relative(project.updated_at))}</span><span>${esc(label(project.analysis_state))} analysis</span>${catalogLabel ? `<span>${esc(catalogLabel)}</span>` : ""}</div></div><div class="project-hero-actions">${button("Edit", "edit-project", { className: "button button-quiet button-small" })}${button("Analyze locally", "analyze-local", { className: "button button-primary button-small", disabled: !counts.sources })}${button("More", "project-more", { className: "button button-quiet button-small" })}</div></div></section>
    <div class="tabs" role="tablist">${nav}</div>
    ${jobs.map(job => `<div class="job-banner"><span class="spinner"></span><div><strong>${esc(job.message || "Working")}</strong><small>${esc(label(job.kind))} · ${job.progress}%</small></div>${button("Cancel", "cancel-job", { className: "button button-quiet button-small", attrs: `data-id="${esc(job.id)}"` })}</div>`).join("")}
    <section class="tab-panel">${renderProjectTab()}</section>`;
}

function renderProjectTab() {
  switch (state.tab) {
    case "sources": return renderSources();
    case "requirements": return renderRequirements();
    case "architecture": return renderArchitecture();
    case "components": return renderComponents();
    case "tasks": return renderTasks();
    case "validation": return renderValidation();
    case "history": return renderHistory();
    case "exports": return renderExports();
    default: return renderProjectOverview();
  }
}

function renderProjectOverview() {
  const project = state.project;
  const counts = project.counts || {};
  const requirements = project.requirements || [];
  const components = project.components || [];
  const proposals = project.proposals || [];
  const jobs = project.jobs || [];
  const flagged = components.filter(item => item.review_classification === "review_required");
  const pending = proposals.filter(item => item.status === "pending");
  const latest = (project.audit_events || []).slice(0, 5);
  return `<div class="metrics-grid project-metrics">${metricCard("Sources", counts.sources || 0, "Originals preserved with SHA-256", "▧")}${metricCard("Requirements", counts.requirements || 0, `${requirements.filter(item => item.status === "needs_clarification").length} open questions`, "≋")}${metricCard("Components", counts.components || 0, `${counts.completed_components || 0} completed with evidence`, "⬡")}${metricCard("Build tasks", counts.tasks || 0, `${project.tasks.filter(item => item.status === "pending_approval").length} awaiting approval`, "⇢")}</div>
    ${pending.length ? `<div class="callout orange"><strong>Remote analysis is waiting for review</strong><p>A provider returned a proposal. It has not changed the project. Review exact source links before adopting it.</p>${button("Review proposal", "review-proposal", { className: "button button-primary button-small", attrs: `data-id="${esc(pending[0].id)}"` })}</div>` : ""}
    <div class="content-grid section-gap"><div class="stack">
      <div class="panel"><div class="panel-header"><div><h2>Component map</h2><p>${components.length ? "Review scope, status, and traceability." : "Analysis starts with the sources you add."}</p></div>${button("Open architecture", "project-tab", { className: "button button-quiet button-small", attrs: `data-tab="architecture"` })}</div><div class="panel-body">${components.length ? `<div class="component-grid">${components.slice(0, 4).map(componentCard).join("")}</div>` : empty("No components yet", "Add a project brief or source, then run deterministic analysis.", "source-upload", "Add a source")}</div></div>
      <div class="panel"><div class="panel-header"><div><h2>Recent changes</h2><p>Append-only, hash-chained audit records</p></div>${button("View history", "project-tab", { className: "button button-quiet button-small", attrs: `data-tab="history"` })}</div><div class="panel-body flush">${latest.length ? `<div class="item-list">${latest.map(auditRow).join("")}</div>` : `<div class="panel-body muted">No recorded changes yet.</div>`}</div></div>
    </div><div class="stack"><div class="panel"><div class="panel-header"><div><h2>Review queue</h2><p>Items that need a human decision</p></div></div><div class="panel-body"><div class="review-summary"><div><span>${requirements.filter(item => item.status === "needs_clarification").length}</span><small>open questions</small></div><div><span>${flagged.length}</span><small>review flags</small></div><div><span>${pending.length}</span><small>AI proposals</small></div></div>${button("Review requirements", "project-tab", { className: "button button-quiet button-small full", attrs: `data-tab="requirements"` })}</div></div>
      <div class="callout info"><strong>Scope stays explicit</strong><p>Task exports require approval. Raw source files are excluded from project exports unless you approve each file separately.</p></div>
      <div class="panel"><div class="panel-header"><div><h2>Project controls</h2><p>Archive without deleting its audit history.</p></div></div><div class="panel-body">${pill(project.status)}<div class="action-row section-gap-small">${button(project.status === "paused" ? "Resume project" : "Pause project", "toggle-project-status", { className: "button button-quiet button-small" })}${button("Archive", "archive-project", { className: "button button-danger button-small" })}</div></div></div>
    </div></div>`;
}

function componentCard(component) {
  const requirements = component.fields?.source_requirement_keys || [];
  const spec = component.latest_specification;
  return `<article class="component-card" data-action="open-component" data-id="${esc(component.id)}" tabindex="0" role="button"><div class="component-card-top"><div><span class="component-key">${esc(component.component_key)}</span><h3>${esc(component.name)}</h3></div>${pill(component.status)}</div><p>${esc(component.purpose || component.description || "Purpose needs review.")}</p><div class="component-card-footer"><span class="tag">${esc(component.category)}</span><span>${requirements.length} linked req.</span><span>${spec ? `Spec v${spec.version}` : "No spec"}</span></div></article>`;
}

function renderSources() {
  const project = state.project;
  const sources = project.sources || [];
  const providerCount = state.providers.filter(item => item.enabled).length;
  return `<div class="toolbar"><div><h2>Source material</h2><p>Original files are stored locally; extracted text and provenance are reviewable.</p></div><div class="action-row">${button("Remote analysis…", "remote-analysis", { className: "button button-quiet button-small", disabled: !sources.some(item => item.inspected_status === "inspected" || item.source_kind === "description") || !providerCount })}${button("＋ Add source", "source-upload", { className: "button button-primary button-small" })}</div></div>
    <div class="callout info section-gap-small"><strong>Source handling</strong><p>Uploads are hashed and inspected as data only. ZIP repositories are inventoried without extraction or execution. Source export is off until you approve each source.</p></div>
    <div class="panel section-gap-small"><div class="panel-header"><div><h2>Files <span class="tab-count">${sources.length}</span></h2><p>File names, byte counts, inspection status, and content hashes</p></div>${button("Validate JSON/YAML", "validate-sources", { className: "button button-quiet button-small", disabled: !sources.some(item => /\.(json|ya?ml)$/i.test(item.filename)) })}</div>
    ${sources.length ? `<div class="source-list">${sources.map(sourceRow).join("")}</div>` : `<div class="panel-body">${empty("No sources attached", "Add a brief, spec, repository snapshot, or structured data file.", "source-upload", "Add a source")}</div>`}</div>`;
}

function sourceRow(source) {
  const ext = source.filename.split(".").pop().toUpperCase().slice(0, 5);
  const languageCount = Object.values(source.inventory?.languages || {}).reduce((a, b) => a + b, 0);
  return `<div class="source-item"><div class="source-item-main"><span class="file-icon">${esc(ext || "FILE")}</span><div class="source-item-copy"><strong>${esc(source.filename)}</strong><small>${esc(label(source.source_kind))} · ${esc(bytes(source.size_bytes))} · ${esc(date(source.created_at))}</small><div class="source-hash">SHA-256 <code>${esc(shortHash(source.sha256))}</code> · ${esc(label(source.inspected_status))}${source.inventory?.entry_count ? ` · ${source.inventory.entry_count} repository files` : languageCount ? ` · ${languageCount} source files inventoried` : ""}</div></div></div><div class="source-actions">${source.export_approved ? pill("approved") : `<span class="tag">export not approved</span>`}${button("Inspect", "view-source", { attrs: `data-id="${esc(source.id)}"` })}${button("Download", "download-source", { attrs: `data-id="${esc(source.id)}"` })}${button(source.export_approved ? "Revoke export" : "Approve export", "toggle-source-export", { attrs: `data-id="${esc(source.id)}" data-approved="${source.export_approved}"` })}</div></div>`;
}

function renderRequirements() {
  const rows = state.project.requirements || [];
  return `<div class="toolbar"><div><h2>Requirements <span class="tab-count">${rows.length}</span></h2><p>Each proposal records a source excerpt, location where available, confidence, and review status.</p></div><div class="action-row">${button("Analyze sources", "analyze-local", { className: "button button-primary button-small", disabled: !(state.project.sources || []).length })}</div></div>
    ${rows.length ? `<div class="panel section-gap-small"><div class="table-scroll"><table class="data-table"><thead><tr><th>ID / type</th><th>Requirement</th><th>Confidence</th><th>Status</th><th></th></tr></thead><tbody>${rows.map(req => `<tr><td><span class="req-key">${esc(req.requirement_key)}</span><div class="muted tiny">${esc(label(req.classification))}</div></td><td><div class="req-title">${esc(req.description)}</div><div class="req-source">${esc(req.source_ref?.filename || "source unavailable")} · ${req.source_ref?.line ? `line ${req.source_ref.line}` : esc(req.source_ref?.origin || "location unknown")}${req.source_ref?.excerpt ? ` · “${esc(req.source_ref.excerpt.slice(0, 120))}${req.source_ref.excerpt.length > 120 ? "…" : ""}”` : ""}</div></td><td>${pill(req.confidence)}</td><td>${pill(req.status)}</td><td>${button("Edit", "edit-requirement", { attrs: `data-id="${esc(req.id)}"` })}</td></tr>`).join("")}</tbody></table></div></div>` : `<div class="panel section-gap-small"><div class="panel-body">${empty("No requirements extracted", "Run local analysis to create source-linked candidate requirements.", "analyze-local", "Analyze locally")}</div></div>`}`;
}

function renderArchitecture() {
  const project = state.project;
  const graph = project.dependency_graph || { nodes: project.components || [], edges: [], cycle_nodes: [], recommended_order: [] };
  const components = project.components || [];
  const edges = project.dependencies || [];
  const graphSvg = drawGraph(components, edges, graph);
  return `<div class="toolbar"><div><h2>Architecture & dependencies</h2><p>Directed edge means “this component depends on that component.” Proposed edges stay unapproved until reviewed.</p></div>${button("＋ Add dependency", "add-dependency", { className: "button button-primary button-small", disabled: components.length < 2 })}</div>
    ${graph.cycle_nodes?.length ? `<div class="callout error section-gap-small"><strong>Cycle detected</strong><p>Resolve the circular dependency before scheduling work.</p></div>` : ""}
    <div class="panel section-gap-small"><div class="panel-header"><div><h2>Dependency graph</h2><p>${components.length} components · ${edges.length} relationship(s) · ${graph.unapproved_edges?.length || 0} proposed</p></div><span class="tag">No hidden edges</span></div><div class="panel-body"><div class="graph-panel">${graphSvg}</div><div class="graph-legend"><span><i class="legend-line"></i>Approved dependency</span><span><i class="legend-line proposed"></i>Proposed dependency</span></div></div></div>
    <div class="content-grid section-gap-small"><div class="panel"><div class="panel-header"><div><h2>Dependency ledger</h2><p>Rationale and reviewer decision</p></div></div><div class="panel-body flush">${edges.length ? `<div class="item-list">${edges.map(edgeRow).join("")}</div>` : `<div class="panel-body">${empty("No edges recorded", "The graph is intentionally empty until a relationship is proposed.", "add-dependency", "Propose dependency")}</div>`}</div></div>
    <div class="panel"><div class="panel-header"><div><h2>Suggested order</h2><p>Dependency-first topological order</p></div></div><div class="panel-body">${graph.cycle_nodes?.length ? `<p class="error-text">Blocked by a dependency cycle.</p>` : graph.recommended_order?.length ? `<ol class="order-list">${graph.recommended_order.map(id => { const node = components.find(item => item.id === id); return node ? `<li><span>${esc(node.component_key)}</span>${esc(node.name)}</li>` : ""; }).join("")}</ol>` : `<p class="muted">Add components to calculate a suggested order.</p>`}${graph.orphaned?.length ? `<p class="help">${graph.orphaned.length} isolated component(s); independence is not proven.</p>` : ""}</div></div></div>`;
}

function drawGraph(components, edges, graph) {
  if (!components.length) return `<div class="graph-empty">Add project sources and run analysis to map components.</div>`;
  const layers = [];
  const remaining = new Set(components.map(item => item.id));
  const completed = new Set();
  while (remaining.size) {
    const layer = [...remaining].filter(id => edges.filter(edge => edge.approved).filter(edge => edge.component_id === id).every(edge => completed.has(edge.dependency_component_id)));
    const safeLayer = layer.length ? layer : [...remaining];
    layers.push(safeLayer);
    safeLayer.forEach(id => { remaining.delete(id); completed.add(id); });
    if (!layer.length) break;
  }
  const maxRows = Math.max(...layers.map(item => item.length), 1);
  const width = Math.max(700, 230 * layers.length + 90);
  const height = Math.max(260, maxRows * 105 + 70);
  const pos = new Map();
  layers.forEach((layer, col) => layer.forEach((id, row) => pos.set(id, { x: 35 + col * 230, y: 25 + row * 105 })));
  const paths = edges.map(edge => {
    const target = pos.get(edge.component_id);
    const source = pos.get(edge.dependency_component_id);
    if (!target || !source) return "";
    const x1 = source.x + 176, y1 = source.y + 37;
    const x2 = target.x, y2 = target.y + 37;
    const mid = (x1 + x2) / 2;
    return `<path class="graph-edge ${edge.approved ? "" : "unapproved"}" d="M${x1} ${y1} C${mid} ${y1},${mid} ${y2},${x2} ${y2}"/>`;
  }).join("");
  const nodes = components.map(node => {
    const point = pos.get(node.id) || { x: 30, y: 30 };
    return `<g data-id="${esc(node.id)}" data-action="open-component" class="graph-node-group" tabindex="0" role="button"><rect class="graph-node" x="${point.x}" y="${point.y}" width="176" height="74" rx="10"/><text class="graph-node-key" x="${point.x + 12}" y="${point.y + 20}">${esc(node.component_key)}</text><text class="graph-node-label" x="${point.x + 12}" y="${point.y + 42}">${esc(node.name.slice(0, 23))}</text><text class="graph-node-status" x="${point.x + 12}" y="${point.y + 60}">${esc(label(node.status))}</text></g>`;
  }).join("");
  return `<svg class="graph-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Component dependency graph"><defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#709080"/></marker></defs>${paths}${nodes}</svg>`;
}

function edgeRow(edge) {
  const component = state.project.components.find(item => item.id === edge.component_id);
  const dependency = state.project.components.find(item => item.id === edge.dependency_component_id);
  return `<div class="list-item"><div class="list-item-main"><span class="project-glyph small-glyph">⇢</span><div class="list-item-copy"><strong>${esc(component?.component_key || "Unknown")} depends on ${esc(dependency?.component_key || "Unknown")}</strong><small>${esc(edge.rationale || "No rationale recorded.")} · ${esc(label(edge.edge_type))} · ${esc(label(edge.confidence))} confidence</small></div></div><div class="item-actions">${pill(edge.approved ? "approved" : "proposed")}${button(edge.approved ? "Revoke" : "Approve", "toggle-dependency", { attrs: `data-id="${esc(edge.id)}" data-approved="${edge.approved}"` })}</div></div>`;
}

function renderComponents() {
  const components = state.project.components || [];
  const completed = components.filter(item => item.status === "completed").length;
  return `<div class="toolbar"><div><h2>Components</h2><p>${completed} of ${components.length} marked complete with accepted evidence.</p></div>${button("＋ Add dependency", "add-dependency", { className: "button button-quiet button-small", disabled: components.length < 2 })}</div>
    <div class="progress-track section-gap-small"><span class="progress-segment" style="width:${components.length ? Math.round(completed / components.length * 100) : 0}%"></span></div>
    ${components.length ? `<div class="component-grid section-gap-small">${components.map(componentCard).join("")}</div>` : `<div class="panel section-gap-small"><div class="panel-body">${empty("No components yet", "Run local analysis on your source material.", "analyze-local", "Analyze locally")}</div></div>`}`;
}

function renderTasks() {
  const tasks = state.project.tasks || [];
  const pending = tasks.filter(item => item.status === "pending_approval").length;
  return `<div class="toolbar"><div><h2>Build tasks</h2><p>Component-scoped prompts for coding assistants or human developers. Review and approve each export.</p></div><span class="tag">${pending} pending approval</span></div>
    <div class="callout info section-gap-small"><strong>Manual handoff</strong><p>TaskSplit Studio prepares and tracks work; it does not dispatch prompts to providers or execute generated code. Import results for review.</p></div>
    <div class="panel section-gap-small"><div class="panel-header"><div><h2>Task queue</h2><p>Every prompt is tied to a specification version and SHA-256 hash.</p></div></div><div class="panel-body flush">${tasks.length ? `<div class="item-list">${tasks.map(taskRow).join("")}</div>` : `<div class="panel-body">${empty("No tasks packaged", "Open a component and create a scoped build task.", "project-tab", "Open components")}</div>`}</div></div>`;
}

function taskRow(task) {
  const component = state.project.components.find(item => item.id === task.component_id);
  const deliverables = task.deliverables || [];
  return `<div class="list-item"><div class="list-item-main"><span class="project-glyph small-glyph">⇢</span><div class="list-item-copy"><strong>${esc(task.title)}</strong><small>${esc(component?.component_key || "Component")} · ${esc(label(task.target_profile))} · Spec ${esc(task.specification_id.slice(0, 8))} · ${esc(relative(task.created_at))}</small><div class="source-hash">Prompt SHA-256 <code>${esc(shortHash(task.prompt_hash))}</code> · ${deliverables.length} result(s)</div></div></div><div class="item-actions">${pill(task.status)}${button("Review", "open-task", { attrs: `data-id="${esc(task.id)}"` })}</div></div>`;
}

function renderValidation() {
  const runs = state.project.validation_runs || [];
  return `<div class="toolbar"><div><h2>Validation & evidence</h2><p>Only recorded results count. Static file checks do not execute application code.</p></div><div class="action-row">${button("Validate JSON/YAML sources", "validate-sources", { className: "button button-primary button-small", disabled: !(state.project.sources || []).some(item => /\.(json|ya?ml)$/i.test(item.filename)) })}${button("＋ Record result", "add-validation", { className: "button button-quiet button-small" })}</div></div>
    <div class="callout orange section-gap-small"><strong>Evidence is not inferred</strong><p>PASS means the listed check passed—not that the whole project is production-ready. Imported/manual results are labeled as user-reported.</p></div>
    <div class="panel section-gap-small"><div class="panel-header"><div><h2>Validation runs <span class="tab-count">${runs.length}</span></h2><p>Result status, environment, artifact hash, and timestamp</p></div></div><div class="panel-body flush">${runs.length ? `<div class="item-list">${runs.map(run => `<div class="list-item"><div class="list-item-main"><span class="project-glyph small-glyph">✓</span><div class="list-item-copy"><strong>${esc(run.name)}</strong><small>${esc(run.initiated_by)} · ${esc(date(run.created_at))} · ${run.results?.length || 0} result(s)</small>${run.artifact_hash ? `<div class="source-hash">SHA-256 <code>${esc(shortHash(run.artifact_hash))}</code></div>` : ""}<div class="validation-results">${(run.results || []).map(result => `<div><span>${pill(result.status)}</span><strong>${esc(result.test_name)}</strong><small>${esc(result.output || result.error || "No output recorded.")}</small></div>`).join("")}</div></div></div>${pill(run.status)}</div>`).join("")}</div>` : `<div class="panel-body">${empty("No validation evidence", "Run static validation for JSON/YAML sources or record a test result from another environment.", "add-validation", "Record a result")}</div>`}</div></div>`;
}

function renderHistory() {
  const project = state.project;
  const valid = project.audit_integrity?.valid;
  return `<div class="toolbar"><div><h2>History & audit</h2><p>Project snapshots are versioned. Audit events are append-only and chained with SHA-256.</p></div><div class="action-row">${button("Verify hash chain", "verify-audit", { className: "button button-primary button-small" })}${button("Compare snapshots", "compare-versions", { className: "button button-quiet button-small", disabled: (project.versions || []).length < 2 })}</div></div>
    <div class="audit-integrity ${valid ? "pass" : "fail"}"><span class="integrity-mark">${valid ? "✓" : "!"}</span><div><strong>${valid ? "Hash chain verified" : "Integrity issue detected"}</strong><small>${esc(project.audit_integrity?.checked_events || 0)} events checked · head ${esc(shortHash(project.audit_integrity?.head_hash || ""))}</small></div><span class="tag">${valid ? "tamper-evident" : esc(project.audit_integrity?.reason || "invalid")}</span></div>
    <div class="content-grid section-gap-small"><div class="panel"><div class="panel-header"><div><h2>Audit events</h2><p>Newest first · ${project.audit_events?.length || 0} shown</p></div></div><div class="panel-body flush">${project.audit_events?.length ? `<div class="item-list">${project.audit_events.map(auditRow).join("")}</div>` : `<div class="panel-body muted">No audit events.</div>`}</div></div>
      <div class="panel"><div class="panel-header"><div><h2>Project snapshots</h2><p>Hash-linked point-in-time summaries</p></div></div><div class="panel-body flush">${project.versions?.length ? `<div class="item-list">${project.versions.map(version => `<div class="list-item"><div class="list-item-copy"><strong>Version ${version.version}</strong><small>${esc(date(version.created_at))}</small><div class="source-hash">SHA-256 <code>${esc(shortHash(version.content_hash))}</code></div></div>${button("View", "view-version", { attrs: `data-id="${esc(version.id)}"` })}</div>`).join("")}</div>` : `<div class="panel-body muted">No snapshots yet.</div>`}</div></div></div>`;
}

function auditRow(event) {
  return `<div class="list-item audit-row"><div class="audit-sequence">${esc(event.sequence)}</div><div class="list-item-copy"><strong>${esc(label(event.action))}</strong><small>${esc(event.object_type)} · ${esc(event.object_id?.slice(0, 12) || "")} · ${esc(date(event.timestamp))}</small><div class="source-hash">Event <code>${esc(shortHash(event.event_hash))}</code> · prev <code>${esc(shortHash(event.previous_hash))}</code></div></div><span class="tag">${esc(event.actor)}</span></div>`;
}

function renderExports() {
  const project = state.project;
  const sources = project.sources || [];
  const exportsList = project.exports || [];
  return `<div class="toolbar"><div><h2>Exports & backups</h2><p>Project packages include requirements, architecture, specs, approved tasks, validation records, and a per-file SHA-256 manifest.</p></div></div>
    <div class="content-grid section-gap-small"><div class="panel"><div class="panel-header"><div><h2>Build project package</h2><p>Raw sources are excluded unless selected and approved individually.</p></div></div><div class="panel-body"><form id="export-form" class="stack-form"><label class="checkbox-row"><input type="checkbox" name="include_tasks" checked><span>Include approved and tracked task prompts</span></label><label class="checkbox-row"><input type="checkbox" name="include_audit" checked><span>Include audit events</span></label><label class="checkbox-row"><input type="checkbox" name="include_sources"><span>Include approved original sources</span></label><div class="source-export-choices">${sources.length ? sources.map(source => `<label class="checkbox-row"><input type="checkbox" name="source_ids" value="${esc(source.id)}" ${source.export_approved ? "" : "disabled"}><span>${esc(source.filename)} ${source.export_approved ? "" : "(approve in Sources first)"}</span></label>`).join("") : `<p class="muted">No source files attached.</p>`}</div><button class="button button-primary" type="submit">Create ZIP package</button></form></div></div>
      <div class="stack"><div class="panel"><div class="panel-header"><div><h2>Full workspace backup</h2><p>Database and original source files; credentials are never included.</p></div></div><div class="panel-body"><div class="notice">Backups may contain private project content. Keep them in a secure location. Restore requires confirmation and first creates a safety backup.</div>${button("Create backup", "create-backup", { className: "button button-quiet button-small section-gap-small" })}${button("Restore backup…", "restore-backup", { className: "button button-danger button-small section-gap-small" })}</div></div>
      <div class="callout info"><strong>Integrity</strong><p>Each project ZIP includes SHA-256 hashes for its files. The package manifest does not include its own hash; the downloaded archive hash is shown here.</p></div></div></div>
    <div class="panel section-gap-small"><div class="panel-header"><div><h2>Previous project exports</h2><p>Download a previously generated archive.</p></div></div><div class="panel-body flush">${exportsList.length ? `<div class="item-list">${exportsList.map(item => `<div class="list-item"><div class="list-item-copy"><strong>${esc(label(item.format))} · ${esc(date(item.created_at))}</strong><small>${item.manifest?.files?.length || 0} files · ${esc(item.approval_status)}</small></div>${button("Download", "download-export", { attrs: `data-id="${esc(item.id)}"` })}</div>`).join("")}</div>` : `<div class="panel-body muted">No exports yet.</div>`}</div></div>`;
}

function renderProviders() {
  return `<section class="page-heading"><div class="page-heading-copy"><p class="eyebrow">AI CONFIGURATION</p><h1>Providers</h1><p class="lede">Configure an OpenAI-compatible endpoint. Connection tests and model discovery contact that endpoint; source material is never sent until you preview and approve a remote analysis.</p></div><div class="heading-actions">${button("＋ Add provider", "add-provider", { className: "button button-primary" })}</div></section>
    <div class="callout info section-gap-small"><strong>No automatic transmission</strong><p>Provider credentials are stored in a permission-restricted local secret file and are never returned to the browser. Task prompts are not dispatched automatically.</p></div>
    <div class="provider-grid section-gap-small">${state.providers.length ? state.providers.map(providerCard).join("") : empty("No providers configured", "Local deterministic analysis works without credentials. Add a provider only if you want remote model analysis.", "add-provider", "Add provider")}</div>`;
}

function providerCard(provider) {
  return `<article class="provider-card"><div class="provider-card-head"><div><span class="provider-indicators"><i class="${provider.is_local ? "local" : "remote"}"></i>${provider.is_local ? "LOCAL ENDPOINT" : "REMOTE ENDPOINT"}</span><h3>${esc(provider.name)}</h3><p>${esc(provider.endpoint)}</p></div>${pill(provider.enabled ? "active" : "paused")}</div><div class="provider-meta"><span>${esc(label(provider.kind))}</span><span>${esc(provider.default_model || "No default model")}</span><span>${provider.has_secret ? "Credential stored" : "No credential"}</span></div>${provider.last_test_at ? `<div class="provider-test-state">Last test ${esc(date(provider.last_test_at))} · ${esc(provider.last_test_status || "unknown")}</div>` : ""}<div class="provider-actions">${button("Discover models", "discover-models", { attrs: `data-id="${esc(provider.id)}"` })}${button("Test", "test-provider", { attrs: `data-id="${esc(provider.id)}"` })}${button("Edit", "edit-provider", { attrs: `data-id="${esc(provider.id)}"` })}${button("Remove", "delete-provider", { className: "button button-danger button-small", attrs: `data-id="${esc(provider.id)}"` })}</div>${provider.models?.length ? `<details class="models-details"><summary>${provider.models.length} model(s)</summary><div>${provider.models.map(model => `<code>${esc(model.model_id)}</code>`).join(" ")}</div></details>` : ""}</article>`;
}

function renderSettings() {
  const defaults = state.settings.defaults || {};
  const privacy = state.settings.privacy || {};
  return `<section class="page-heading"><div class="page-heading-copy"><p class="eyebrow">WORKSPACE</p><h1>Settings & backups</h1><p class="lede">TaskSplit Studio is a single-user local app. It binds to 127.0.0.1 and keeps its database and uploaded sources under the configured data directory.</p></div></section>
    <div class="content-grid"><div class="panel"><div class="panel-header"><div><h2>Workspace defaults</h2><p>Appearance and task defaults</p></div></div><div class="panel-body"><form id="settings-form" class="stack-form"><div class="field"><label for="setting-theme">Theme</label><select id="setting-theme" name="theme"><option value="dark" ${defaults.theme === "dark" ? "selected" : ""}>Dark</option><option value="light" ${defaults.theme === "light" ? "selected" : ""}>Light</option></select></div><div class="field"><label for="setting-profile">Default task profile</label><select id="setting-profile" name="task_profile">${profileOptions(defaults.task_profile || "general-coding-assistant")}</select></div><label class="checkbox-row"><input type="checkbox" name="telemetry" ${privacy.telemetry ? "checked" : ""}><span>Allow anonymous diagnostics (currently disabled by default)</span></label><button class="button button-primary button-small" type="submit">Save settings</button></form></div></div>
      <div class="stack"><div class="panel"><div class="panel-header"><div><h2>Privacy boundaries</h2><p>Explicit actions, no implicit sharing</p></div></div><div class="panel-body"><ul class="check-list"><li>Source files remain on this machine.</li><li>Remote analysis shows exact prompt and source text first.</li><li>Task generation never dispatches to an assistant.</li><li>Imported code is stored as data and never executed.</li><li>API keys are stored outside SQLite with owner-only file permissions.</li></ul><div class="callout orange section-gap-small"><strong>Local security is not multi-user isolation</strong><p>Do not bind this app to a public network or use it as a multi-user service. The local HTTP interface has no account login.</p></div></div></div>
      <div class="panel"><div class="panel-header"><div><h2>Provider setup</h2><p>Connect an OpenAI-compatible endpoint</p></div>${button("Configure", "providers", { className: "button button-quiet button-small" })}</div><div class="panel-body"><p>${state.providers.length} provider(s) configured. ${state.providers.filter(item => item.enabled).length} enabled.</p>${button("Add or manage providers", "providers", { className: "button button-quiet button-small" })}</div></div></div></div>
    <div class="panel section-gap-small"><div class="panel-header"><div><h2>Data directory</h2><p>Set TASKSPLIT_DATA_DIR before startup to relocate it.</p></div></div><div class="panel-body"><code class="code-chip">${esc(state.settings.data_dir || "Application directory / data")}</code><p class="help section-gap-small">Database, source uploads, exports, backups, and restricted secret files are kept here. Add this directory to your own backup plan.</p>${button("Create full backup", "create-backup", { className: "button button-quiet button-small" })}</div></div>`;
}

function profileOptions(selected = "general-coding-assistant") {
  const values = [["general-coding-assistant", "General coding assistant"], ["openai-compatible", "OpenAI-compatible model"], ["claude-compatible", "Claude-compatible model"], ["gemini-compatible", "Gemini-compatible model"], ["local-ollama", "Local Ollama model"], ["custom-provider", "Custom provider"], ["human-developer", "Human developer"]];
  return values.map(([value, text]) => `<option value="${value}" ${value === selected ? "selected" : ""}>${text}</option>`).join("");
}

function openNewProject() {
  showModal("New project", `<form id="new-project-form" class="form-grid"><div class="field full"><label for="project-name">Project name</label><input id="project-name" name="name" required maxlength="160" placeholder="e.g. Field research workspace"></div><div class="field full"><label for="project-brief">Initial project brief <span class="muted">optional</span></label><textarea id="project-brief" name="brief" maxlength="1000000" placeholder="Paste a brief, constraints, goals, and known questions. It will be preserved as a source file."></textarea><small class="help">The initial brief becomes a source document with its own SHA-256 hash.</small></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="new-project-form">Create project</button>`], "Start with a preserved brief or add sources later.");
}

const SAMPLE_BRIEF = `# Field Research Collaboration Workspace\n\nBuild a privacy-conscious research collaboration workspace for a small team that collects field observations from phones and desktop browsers. Researchers can create a study, define structured observation forms, record notes and optional GPS coordinates, attach photos, and continue working offline.\n\nThe system must synchronize local changes when a connection returns without silently overwriting another researcher's edits. Coordinators can search, review, correct, and export approved observations.\n\nSign-in and role-based permissions distinguish researchers from coordinators. Sensitive location data must be protected in storage and excluded from exports unless explicitly approved. The application should provide an audit trail for edits and support backup and restore.\n\nThe initial release should run on a single workstation with SQLite. Do not execute imported files.\n\nOpen questions: What authentication method is appropriate for an initial single-workstation release? How long should photos and exported files be retained? What conflict policy should apply when two offline devices edit the same observation? Is precise GPS required, or should users be able to reduce location precision?`;

function openEditProject() {
  const project = state.project;
  showModal("Project settings", `<form id="edit-project-form" class="form-grid"><div class="field full"><label for="edit-project-name">Name</label><input id="edit-project-name" name="name" value="${esc(project.name)}" maxlength="160" required></div><div class="field full"><label for="edit-project-summary">Summary</label><textarea id="edit-project-summary" name="summary" maxlength="10000">${esc(project.summary || "")}</textarea></div><div class="field"><label for="edit-project-status">Status</label><select name="status" id="edit-project-status"><option value="active" ${project.status === "active" ? "selected" : ""}>Active</option><option value="paused" ${project.status === "paused" ? "selected" : ""}>Paused</option><option value="archived" ${project.status === "archived" ? "selected" : ""}>Archived</option></select></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="edit-project-form">Save changes</button>`], "Project edits create an auditable snapshot.");
}

function openEditRequirement(id) {
  const item = state.project.requirements.find(row => row.id === id);
  if (!item) return;
  showModal(`Edit ${item.requirement_key}`, `<form id="edit-requirement-form" class="stack-form"><input type="hidden" name="id" value="${esc(id)}"><div class="field"><label>Description</label><textarea name="description" required maxlength="3000">${esc(item.description)}</textarea></div><div class="form-grid"><div class="field"><label>Classification</label><select name="classification">${["functional", "nonfunctional", "constraint", "acceptance", "unknown"].map(value => `<option value="${value}" ${item.classification === value ? "selected" : ""}>${label(value)}</option>`).join("")}</select></div><div class="field"><label>Confidence</label><select name="confidence">${["high", "medium", "low"].map(value => `<option value="${value}" ${item.confidence === value ? "selected" : ""}>${label(value)}</option>`).join("")}</select></div><div class="field"><label>Review status</label><select name="status">${["proposed", "approved", "rejected", "needs_clarification", "implemented", "verified"].map(value => `<option value="${value}" ${item.status === value ? "selected" : ""}>${label(value)}</option>`).join("")}</select></div><div class="field"><label>Validation method</label><input name="validation_method" maxlength="2000" value="${esc(item.validation_method || "")}"></div></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="edit-requirement-form">Save requirement</button>`], `Source: ${item.source_ref?.filename || "unknown"} · ${item.source_ref?.line ? `line ${item.source_ref.line}` : "location not available"}`);
}

function openComponent(id) {
  const item = state.project.components.find(row => row.id === id);
  if (!item) return;
  const spec = item.latest_specification;
  const dependenciesFor = (state.project.dependencies || []).filter(edge => edge.component_id === id);
  const deliverables = item.deliverables || [];
  const body = `<div class="component-detail-grid"><div><span class="component-key">${esc(item.component_key)} · v${item.version}</span><h3>${esc(item.name)}</h3><p>${esc(item.purpose || item.description || "Purpose needs review.")}</p><div class="status-row">${pill(item.status)}${pill(item.review_classification)}</div><p class="help">${esc(item.review_note || item.limitations || "Review the scope, interfaces, assumptions, and limitations before export.")}</p></div><div class="detail-block"><strong>Traceability</strong><div>${(item.fields?.source_requirement_keys || []).length} linked requirement(s)</div><div>${item.fields?.source_refs?.length || 0} source reference(s)</div><div>${dependenciesFor.length} incoming dependency(ies)</div></div></div>
    <div class="section-title section-gap"><h3>Specification</h3><div class="action-row">${spec ? pill(spec.status) : ""}${button("Regenerate", "regenerate-spec", { attrs: `data-id="${esc(id)}"` })}${spec?.status === "draft" ? button("Approve", "approve-spec", { className: "button button-success button-small", attrs: `data-id="${esc(spec.id)}"` }) : ""}</div></div>
    ${spec ? `<div class="spec-meta"><span>Version ${spec.version}</span><span>SHA-256 <code>${esc(shortHash(spec.content_hash))}</code></span><span>Updated ${esc(date(spec.created_at))}</span></div><pre class="spec-preview">${esc(spec.content_md || "Specification content unavailable")}</pre>` : `<div class="callout orange">No specification exists yet. Generate one before packaging a build task.</div>`}
    <div class="section-title section-gap"><h3>Delivery evidence</h3>${button("＋ Manual verification", "manual-verification", { attrs: `data-id="${esc(id)}"` })}</div>
    ${deliverables.length ? `<div class="item-list">${deliverables.map(item => `<div class="list-item"><div class="list-item-copy"><strong>${esc(item.name)}</strong><small>${esc(label(item.kind))} · ${esc(date(item.created_at))} · SHA-256 ${esc(shortHash(item.sha256))}</small></div>${pill(item.result_status)}${button("Review", "view-deliverable", { attrs: `data-id="${esc(item.id)}"` })}</div>`).join("")}</div>` : `<p class="muted">No implementation evidence imported.</p>`}
    <div class="section-title section-gap"><h3>Component workflow</h3></div><form id="component-status-form" class="action-row"><input type="hidden" name="id" value="${esc(id)}"><label class="field-label" for="component-status">Status</label><select id="component-status" name="status">${["not_started", "ready", "in_progress", "awaiting_review", "blocked", "completed", "failed", "rejected"].map(value => `<option value="${value}" ${item.status === value ? "selected" : ""}>${label(value)}</option>`).join("")}</select><button class="button button-quiet button-small" type="submit">Update</button>${button("Create build task", "create-task", { className: "button button-primary button-small", attrs: `data-id="${esc(id)}"`, disabled: !spec })}${button("Add dependency", "add-dependency", { className: "button button-quiet button-small", attrs: `data-id="${esc(id)}"`, disabled: state.project.components.length < 2 })}</form>`;
  showModal(item.name, body, [button("Close", "close-modal")], `Component ${item.component_key} · ${esc(item.category)} · reviewer-controlled`);
}

function openDependencyDialog(componentId = "") {
  const components = state.project.components || [];
  const options = components.filter(item => item.id !== componentId).map(item => `<option value="${esc(item.id)}">${esc(item.component_key)} — ${esc(item.name)}</option>`).join("");
  if (!options) return toast("Add at least two components first.", "info");
  showModal("Propose a dependency", `<form id="dependency-form" class="stack-form"><input type="hidden" name="component_id" value="${esc(componentId)}"><div class="field"><label>Component that depends</label><select name="dependent_id" required>${components.filter(item => !componentId || item.id === componentId).map(item => `<option value="${esc(item.id)}">${esc(item.component_key)} — ${esc(item.name)}</option>`).join("")}</select></div><div class="field"><label>Prerequisite</label><select name="dependency_id" required>${options}</select></div><div class="form-grid"><div class="field"><label>Relationship</label><select name="edge_type">${["prerequisite", "shared_service", "data_flow", "api", "integration"].map(item => `<option value="${item}">${label(item)}</option>`).join("")}</select></div><div class="field"><label>Confidence</label><select name="confidence"><option>high</option><option selected>medium</option><option>low</option></select></div></div><div class="field"><label>Why is this dependency needed?</label><textarea name="rationale" maxlength="2000" placeholder="Describe the interface, shared resource, or sequencing constraint."></textarea></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="dependency-form">Save proposed edge</button>`], "New edges are proposals and are not treated as approved until reviewed.");
}

function openTask(task) {
  showModal(task.title, `<div class="task-meta-row">${pill(task.status)}<span>${esc(label(task.target_profile))}</span><span>Spec ${esc(task.specification_id.slice(0, 8))}</span></div><div class="hash-box"><span>Prompt SHA-256</span><code>${esc(task.prompt_hash)}</code><span>Current prompt integrity: ${esc(task.prompt_integrity === task.prompt_hash ? "verified" : "MISMATCH")}</span></div><pre class="spec-preview task-prompt">${esc(task.prompt)}</pre>${task.deliverables?.length ? `<div class="section-title section-gap"><h3>Imported results</h3></div><div class="item-list">${task.deliverables.map(item => `<div class="list-item"><div class="list-item-copy"><strong>${esc(item.name)}</strong><small>${esc(label(item.kind))} · ${esc(date(item.created_at))} · ${esc(shortHash(item.sha256))}</small></div>${pill(item.result_status)}${item.result_status === "submitted" ? button("Accept", "review-deliverable", { className: "button button-success button-small", attrs: `data-id="${esc(item.id)}" data-accept="true"` }) : ""}${button("Open", "view-deliverable", { attrs: `data-id="${esc(item.id)}"` })}</div>`).join("")}</div>` : ""}`, [button("Close", "close-modal"), button("Copy prompt", "copy-task", { attrs: `data-id="${esc(task.id)}"` }), task.status === "pending_approval" ? button("Approve task", "approve-task", { className: "button button-primary", attrs: `data-id="${esc(task.id)}"` }) : "", ["approved", "exported"].includes(task.status) ? button("Approve & download", "export-task", { className: "button button-primary", attrs: `data-id="${esc(task.id)}"` }) : "", ["approved", "exported", "submitted"].includes(task.status) ? button("Import result", "import-result", { attrs: `data-id="${esc(task.id)}"` }) : ""], `Review the scoped task before it leaves this workspace. No assistant is called automatically.`);
}

function openCreateTask(componentId) {
  showModal("Create component task", `<form id="create-task-form" class="stack-form"><input type="hidden" name="component_id" value="${esc(componentId)}"><div class="field"><label>Target handoff profile</label><select name="profile">${profileOptions((state.settings.defaults || {}).task_profile)}</select></div><div class="field"><label>Configured provider (optional; informational only)</label><select name="provider_id"><option value="">No provider attached</option>${state.providers.filter(item => item.enabled).map(item => `<option value="${esc(item.id)}">${esc(item.name)}</option>`).join("")}</select><small class="help">This records the intended target only. TaskSplit does not transmit or execute the task.</small></div><div class="field"><label>Model ID (optional)</label><input name="model_id" maxlength="250" placeholder="e.g. model name"></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="create-task-form">Generate review-only task</button>`], "The prompt is generated from the latest component specification.");
}

function openManualVerification(componentId) {
  showModal("Record manual verification", `<form id="manual-verification-form" class="stack-form"><input type="hidden" name="component_id" value="${esc(componentId)}"><div class="field"><label>Evidence label</label><input name="name" value="Manual verification" maxlength="200"></div><div class="field"><label>What was checked and what happened?</label><textarea name="evidence" minlength="8" maxlength="10000" required placeholder="Describe the exact manual checks, environment, observed result, and any limitations. This record does not claim automated tests ran."></textarea></div><div class="field"><label>Notes</label><input name="notes" maxlength="2000"></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="manual-verification-form">Record evidence</button>`], "This creates accepted manual evidence. The component must still be marked complete explicitly.");
}

function openImportResult(taskId) {
  showModal("Import implementation result", `<form id="import-result-form" class="stack-form"><input type="hidden" name="task_id" value="${esc(taskId)}"><div class="form-grid"><div class="field"><label>Result name</label><input name="name" value="Implementation result" maxlength="200" required></div><div class="field"><label>Result type</label><select name="kind">${["code", "patch", "artifact", "test_result", "implementation_note", "other"].map(item => `<option value="${item}">${label(item)}</option>`).join("")}</select></div></div><div class="field"><label>Result text</label><textarea name="content" maxlength="5000000" required placeholder="Paste a patch, code excerpt, test report, or implementation summary. Imported code is stored, never executed."></textarea></div><div class="field"><label>Review notes</label><textarea name="notes" maxlength="2000"></textarea></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="import-result-form">Import for review</button>`], "Content is integrity-hashed and remains untrusted until reviewed.");
}

function openManualValidation() {
  showModal("Record a validation result", `<form id="validation-form" class="stack-form"><div class="field"><label>Run name</label><input name="name" value="Imported validation evidence" maxlength="300"></div><div class="field"><label>Component <span class="muted">optional</span></label><select name="component_id"><option value="">Project-wide</option>${state.project.components.map(item => `<option value="${esc(item.id)}">${esc(item.component_key)} — ${esc(item.name)}</option>`).join("")}</select></div><div class="field"><label>Check name</label><input name="test_name" required maxlength="300" placeholder="e.g. API contract tests"></div><div class="field"><label>Result</label><select name="status"><option>PASS</option><option>FAIL</option><option>NOT RUN</option><option>INCONCLUSIVE</option></select></div><div class="field"><label>Evidence / output</label><textarea name="output" maxlength="20000" placeholder="State what actually ran, the environment, and the outcome."></textarea></div><div class="field"><label>Error / limitations</label><textarea name="error" maxlength="10000"></textarea></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="validation-form">Save result</button>`], "This will be labeled user-reported; TaskSplit does not run project code.");
}

function openAddProvider(existing = null) {
  const p = existing || { name: "", kind: "openai-compatible", endpoint: "https://api.openai.com/v1", auth_type: "bearer", default_model: "", timeout_seconds: 60, max_context: "", enabled: true };
  showModal(existing ? `Edit ${p.name}` : "Add AI provider", `<form id="provider-form" class="form-grid"><input type="hidden" name="id" value="${esc(p.id || "")}"><div class="field"><label>Name</label><input name="name" required maxlength="120" value="${esc(p.name)}" placeholder="Local Ollama"></div><div class="field"><label>Adapter</label><select name="kind">${[["openai-compatible", "OpenAI-compatible"], ["ollama", "Ollama OpenAI-compatible API"], ["llama.cpp", "llama.cpp server"], ["custom", "Custom compatible server"]].map(([v, t]) => `<option value="${v}" ${p.kind === v ? "selected" : ""}>${t}</option>`).join("")}</select></div><div class="field full"><label>Base endpoint</label><input name="endpoint" type="url" required maxlength="2000" value="${esc(p.endpoint)}" placeholder="http://127.0.0.1:11434/v1"><small class="help">Use a compatible /v1 endpoint; do not include API credentials in the URL.</small></div><div class="field"><label>Authentication</label><select name="auth_type"><option value="none" ${p.auth_type === "none" ? "selected" : ""}>None</option><option value="bearer" ${p.auth_type === "bearer" ? "selected" : ""}>Bearer token</option></select></div><div class="field"><label>${existing?.has_secret ? "Replace credential (leave blank to keep)" : "Bearer token"}</label><input name="api_key" type="password" autocomplete="new-password" maxlength="20000" placeholder="Stored locally; never shown again"></div><div class="field"><label>Default model ID</label><input name="default_model" maxlength="250" value="${esc(p.default_model || "")}" placeholder="e.g. gpt-4.1-mini"></div><div class="field"><label>Request timeout (seconds)</label><input name="timeout_seconds" type="number" min="3" max="300" value="${esc(p.timeout_seconds || 60)}"></div><div class="field"><label>Context limit <span class="muted">optional</span></label><input name="max_context" type="number" min="256" max="10000000" value="${esc(p.max_context || "")}"></div><div class="field"><label>Provider status</label><select name="enabled"><option value="true" ${p.enabled ? "selected" : ""}>Enabled</option><option value="false" ${!p.enabled ? "selected" : ""}>Disabled</option></select></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="provider-form">${existing ? "Save provider" : "Save provider"}</button>`], "Adding a provider enables optional remote analysis. Tests and model discovery contact the endpoint only when you trigger them.");
}

function openRemoteAnalysis() {
  const sources = state.project.sources || [];
  const providersList = state.providers.filter(item => item.enabled);
  if (!sources.some(item => item.inspected_status !== "unsupported") || !providersList.length) {
    toast("Add a readable source and configure an enabled provider first.", "info");
    return;
  }
  showModal("Prepare remote analysis", `<form id="remote-preview-form" class="stack-form"><div class="field"><label>Provider</label><select name="provider_id" required>${providersList.map(item => `<option value="${esc(item.id)}">${esc(item.name)} · ${esc(item.endpoint)}</option>`).join("")}</select></div><div class="field"><label>Model ID</label><input name="model_id" maxlength="250" placeholder="Use provider default model if blank"></div><div class="field"><label>Source files to send</label><div class="source-select-list">${sources.map(source => `<label class="checkbox-row"><input type="checkbox" name="source_ids" value="${esc(source.id)}" ${source.inspected_status === "unsupported" ? "disabled" : "checked"}><span><strong>${esc(source.filename)}</strong><small>${esc(bytes(source.size_bytes))} · ${esc(source.extracted_text ? `${source.extracted_text} characters readable` : label(source.inspected_status))}</small></span></label>`).join("")}</div></div><div class="notice">No network request happens here. The next screen displays the exact prompt, endpoint, source text, and payload hash before asking you to approve.</div></form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="remote-preview-form">Preview exact transmission</button>`], "Optional model-assisted proposal. Local deterministic analysis stays available.");
}

function openProposal(proposal) {
  const requirements = proposal.requirements || [];
  const components = proposal.components || [];
  showModal("Remote analysis proposal", `<div class="callout orange"><strong>Review-only output</strong><p>${esc(proposal.note || "Nothing has been adopted. Verify each exact source excerpt and component boundary.")}</p></div><div class="proposal-meta"><span>${esc(proposal.provider || "Provider")} · ${esc(proposal.model || "Model")}</span><span>Proposal hash <code>${esc(shortHash(proposal.response_hash || ""))}</code></span><span>${requirements.length} requirements · ${components.length} components</span></div><h3>Objective</h3><p>${esc(proposal.summary || "No objective returned.")}</p><div class="proposal-section"><h3>Requirement proposals</h3>${requirements.map(item => `<article class="proposal-item"><div>${pill(item.classification)} ${pill(item.confidence)}</div><p>${esc(item.description)}</p><small>${esc(item.source_ref?.filename || "source")} · ${item.source_ref?.line ? `line ${item.source_ref.line}` : "location unknown"}</small><blockquote>${esc(item.source_ref?.excerpt || "No exact excerpt; this item should not have passed verification.")}</blockquote></article>`).join("") || `<p class="muted">No source-verified requirement proposals.</p>`}</div><div class="proposal-section"><h3>Component proposals</h3>${components.map(item => `<article class="proposal-item"><strong>${esc(item.name)}</strong><span class="tag">${esc(item.category)}</span><p>${esc(item.purpose)}</p><small>${esc(item.limitations || "Review required")}</small></article>`).join("") || `<p class="muted">No component proposals.</p>`}</div><div class="proposal-section"><h3>Open questions and risks</h3><ul>${[...(proposal.questions || []), ...(proposal.warnings || [])].map(item => `<li>${esc(item)}</li>`).join("") || "<li>None returned.</li>"}</ul></div>`, [button("Close", "close-modal"), button("Reject", "reject-proposal", { className: "button button-danger button-small", attrs: `data-id="${esc(proposal.proposal_id)}"` }), button("Adopt proposal", "accept-proposal", { className: "button button-primary", attrs: `data-id="${esc(proposal.proposal_id)}"` })], `Source selection hash ${shortHash(proposal.source_selection_hash || proposal.preview_hash || "")}`);
}

function openExportDialog() {
  state.tab = "exports";
  render();
  document.querySelector("#export-form")?.scrollIntoView({ behavior: "smooth", block: "center" });
}

function openSource(sourceId) {
  request(`/api/sources/${encodeURIComponent(sourceId)}`).then(({ source }) => {
    showModal(source.filename, `<div class="source-meta-grid"><span>${esc(bytes(source.size_bytes))}</span><span>${esc(source.media_type)}</span><span>${esc(label(source.inspected_status))}</span><span>SHA-256 <code>${esc(source.sha256)}</code></span></div>${source.inventory?.entry_count ? `<div class="callout info section-gap-small"><strong>Repository inventory</strong><p>${source.inventory.entry_count} files indexed. No archive extraction or code execution took place.</p><pre class="spec-preview">${esc(JSON.stringify(source.inventory, null, 2))}</pre></div>` : ""}<h3 class="section-gap">Extracted text preview</h3><pre class="spec-preview source-preview">${esc(source.extracted_text || "No text was extracted; original file is retained and downloadable.")}</pre>`, [button("Close", "close-modal"), button("Download original", "download-source", { attrs: `data-id="${esc(source.id)}"` })], `Source added ${date(source.created_at)}`);
  }).catch(error => toast(error.message, "error"));
}

function confirmRemote(preview) {
  state.preview = preview;
  showModal("Approve remote transmission", `<div class="callout orange"><strong>This sends your selected source text to a configured provider.</strong><p>${esc(preview.notice)}</p></div><div class="transmission-summary"><div><small>Provider</small><strong>${esc(preview.provider)}</strong></div><div><small>Endpoint</small><strong class="mono">${esc(preview.endpoint)}</strong></div><div><small>Model</small><strong>${esc(preview.model_id)}</strong></div><div><small>Payload hash</small><code>${esc(preview.payload_hash)}</code></div></div><div class="source-transmission-list">${preview.sources.map(source => `<details><summary>${esc(source.filename)} · ${source.characters} characters · ${esc(shortHash(source.sha256))}</summary><pre class="spec-preview">${esc(source.text)}</pre></details>`).join("")}</div><details class="request-inspection"><summary>Inspect exact HTTP request body</summary><pre class="json-preview">${esc(JSON.stringify(preview.request_body, null, 2))}</pre></details><form id="remote-confirm-form" class="section-gap-small"><label class="checkbox-row"><input id="remote-approval" name="approved" type="checkbox" required><span>I reviewed the files and approve sending this exact payload to <strong>${esc(preview.provider)}</strong>.</span></label></form>`, [button("Cancel", "close-modal"), `<button id="transmit-button" class="button button-danger" type="submit" form="remote-confirm-form" disabled>Transmit and analyze</button>`], "No request has been sent yet. Approval is one-time and tied to the displayed SHA-256 hash.");
}

function openCompareVersions() {
  const versions = state.project.versions || [];
  if (versions.length < 2) return toast("At least two project snapshots are required.", "info");
  showModal("Compare project snapshots", `<form id="compare-form" class="form-grid"><div class="field"><label>Older snapshot</label><select name="older">${versions.map(item => `<option value="${esc(item.id)}">v${item.version} · ${esc(date(item.created_at))}</option>`).join("")}</select></div><div class="field"><label>Newer snapshot</label><select name="newer">${versions.map((item, index) => `<option value="${esc(item.id)}" ${index === 0 ? "selected" : ""}>v${item.version} · ${esc(date(item.created_at))}</option>`).join("")}</select></div></form><div id="version-diff" class="section-gap-small"></div>`, [button("Close", "close-modal"), `<button class="button button-primary" type="submit" form="compare-form">Compare</button>`], "Snapshots contain hashes and a compact project state; they do not copy raw source files.");
}

function openRestoreDialog() {
  showModal("Restore full workspace backup", `<div class="callout error"><strong>This replaces the current database and source directory.</strong><p>TaskSplit first creates a safety backup. Restored API credentials are cleared and must be entered again; backups never contain secrets. Wait for all jobs to finish.</p></div><form id="restore-form" class="stack-form section-gap-small"><div class="field"><label>Backup ZIP file</label><input type="file" name="backup" accept=".zip,application/zip" required></div><div class="field"><label>Type RESTORE to confirm</label><input name="confirmation" required pattern="RESTORE" autocomplete="off"></div></form>`, [button("Cancel", "close-modal"), `<button class="button button-danger" type="submit" form="restore-form">Restore workspace</button>`], "All workspaces in this local installation will be replaced.");
}

function openVersion(id) {
  request(`/api/projects/${encodeURIComponent(state.project.id)}/versions/${encodeURIComponent(id)}`).then(({ version }) => {
    showModal(`Project snapshot v${version.version}`, `<div class="hash-box"><span>Snapshot SHA-256</span><code>${esc(version.content_hash)}</code><span>Previous snapshot ${esc(version.previous_version_id || "none")}</span></div><pre class="spec-preview">${esc(JSON.stringify(version.snapshot, null, 2))}</pre>`, [button("Close", "close-modal")], `Captured ${date(version.created_at)}`);
  }).catch(error => toast(error.message, "error"));
}

function renderSearch(results) {
  const box = $("#search-results");
  if (!results?.length) {
    box.innerHTML = `<div class="search-empty">No matches</div>`;
  } else {
    box.innerHTML = results.map(item => `<button class="search-result" data-action="search-result" data-project="${esc(item.project_id)}" data-type="${esc(item.type)}" data-id="${esc(item.id)}"><span class="search-result-kind">${esc(label(item.type))}</span><strong>${esc(item.title)}</strong><small>${esc(item.excerpt || "")}</small></button>`).join("");
  }
  box.classList.remove("hidden");
}

async function openLocalAnalysisPicker() {
  try {
    const { catalogs = [], warnings = [] } = await request("/api/catalogs");
    const options = catalogs.map(item => `<option value="${esc(item.id || "")}">${esc(item.name)}</option>`).join("");
    const warningNote = warnings.length ? `<p class="help">Some local catalogs were skipped: ${esc(warnings.join("; "))}</p>` : "";
    showModal("Choose analysis catalog", `<form id="local-analysis-form" class="form-grid"><div class="field full"><label for="analysis-catalog">Component vocabulary</label><select id="analysis-catalog" name="catalog">${options}</select><small class="help">The built-in generic catalog is the default. Domain catalogs add matching components without replacing generic ones.</small></div>${warningNote}</form>`, [button("Cancel", "close-modal"), `<button class="button button-primary" type="submit" form="local-analysis-form">Analyze locally</button>`], "Analysis stays local; all generated requirements and components remain reviewable proposals.");
  } catch (error) { toast(error.message, "error"); }
}

async function startAnalysis(kind = "deterministic", catalog = null) {
  const project = state.project;
  if (!project) return;
  try {
    const body = { kind };
    if (kind === "deterministic" && catalog) body.catalog = catalog;
    const result = await request(`/api/projects/${encodeURIComponent(project.id)}/analyze`, { method: "POST", body });
    state.tab = "overview";
    await refreshProject(project.id);
    toast("Analysis started. Generated items remain proposals for review.", "info");
    watchJob(result.job.id, project.id);
  } catch (error) { toast(error.message, "error"); }
}

async function watchJob(jobId, projectId) {
  if (state.pollers.has(jobId)) return;
  state.pollers.add(jobId);
  let attempts = 0;
  while (attempts++ < 900) {
    await new Promise(resolve => setTimeout(resolve, 900));
    try {
      const { job } = await request(`/api/jobs/${encodeURIComponent(jobId)}`);
      if (state.project?.id === projectId) {
        state.project.jobs = [job, ...(state.project.jobs || []).filter(item => item.id !== job.id)];
        render();
      }
      if (["completed", "failed", "cancelled"].includes(job.status)) {
        if (state.project?.id === projectId) await refreshProject(projectId);
        if (job.status === "completed") {
          toast(job.kind === "provider_analysis" ? "Remote proposal is ready for review; nothing was adopted." : "Local analysis completed.", "info");
          const proposalId = job.result?.proposal_id;
          if (proposalId && state.project?.id === projectId) {
            const { proposal } = await request(`/api/proposals/${encodeURIComponent(proposalId)}`);
            openProposal(proposal);
          }
        } else if (job.status === "failed") toast(job.error || "Analysis failed.", "error");
        state.pollers.delete(jobId);
        return;
      }
    } catch (error) {
      if (attempts > 4) { toast(`Job status unavailable: ${error.message}`, "error"); state.pollers.delete(jobId); return; }
    }
  }
  state.pollers.delete(jobId);
  toast("Job is still running; refresh the project to check its status.", "info");
}

function triggerFile(mode) {
  fileInput.dataset.mode = mode;
  fileInput.value = "";
  fileInput.accept = mode === "restore" ? ".zip,application/zip" : ".md,.markdown,.txt,.json,.yaml,.yml,.toml,.ini,.py,.js,.jsx,.ts,.tsx,.java,.go,.rs,.sql,.html,.css,.pdf,.docx,.zip,*/*";
  fileInput.click();
}

async function handleFile(file) {
  if (!file) return;
  const mode = fileInput.dataset.mode;
  try {
    if (mode === "restore") {
      if (!state.restoreConfirmation) { toast("Confirm RESTORE before choosing the archive.", "error"); return; }
      const response = await fetch("/api/backups/restore", { method: "POST", headers: { Accept: "application/json", "Content-Type": "application/zip", "X-Confirm-Restore": "RESTORE" }, body: file });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "Restore failed");
      closeModal(); state.restoreConfirmation = false;
      await refreshWorkspace(); state.project = null; state.view = "home"; render();
      toast(`Workspace restored. Safety backup: ${payload.backup_before_restore}`, "info");
      return;
    }
    if (!state.project) return;
    const path = `/api/projects/${encodeURIComponent(state.project.id)}/sources?filename=${encodeURIComponent(file.name)}`;
    const response = await fetch(path, { method: "POST", headers: { Accept: "application/json", "Content-Type": file.type || "application/octet-stream" }, body: file });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Upload failed");
    await refreshProject(state.project.id);
    toast(`${payload.source.filename} saved locally and hashed.`, "info");
  } catch (error) { toast(error.message, "error"); }
}

async function handleForm(event) {
  const form = event.target;
  if (!form.id) return;
  event.preventDefault();
  const data = new FormData(form);
  const values = Object.fromEntries(data.entries());
  try {
    switch (form.id) {
      case "new-project-form": {
        const result = await request("/api/projects", { method: "POST", body: { name: values.name, brief: values.brief } });
        closeModal(); state.view = "project"; state.tab = "overview"; state.project = result.project;
        await refreshProject(result.project.id); toast("Project created; the brief is preserved as a source.", "info"); break;
      }
      case "local-analysis-form": {
        closeModal();
        await startAnalysis("deterministic", values.catalog || null);
        break;
      }
      case "edit-project-form": {
        const result = await request(`/api/projects/${encodeURIComponent(state.project.id)}`, { method: "PATCH", body: { name: values.name, summary: values.summary, status: values.status } });
        closeModal(); await refreshProject(state.project.id); toast("Project settings saved.", "info"); break;
      }
      case "edit-requirement-form": {
        const id = values.id; delete values.id;
        await request(`/api/requirements/${encodeURIComponent(id)}`, { method: "PATCH", body: values });
        closeModal(); await refreshProject(); toast("Requirement updated; linked specifications were versioned.", "info"); break;
      }
      case "component-status-form": {
        await request(`/api/components/${encodeURIComponent(values.id)}`, { method: "PATCH", body: { status: values.status } });
        closeModal(); await refreshProject(); toast("Component status updated.", "info"); break;
      }
      case "edit-component-form": {
        const id = values.id; delete values.id;
        values.fields = JSON.parse(values.fields || "{}");
        await request(`/api/components/${encodeURIComponent(id)}`, { method: "PATCH", body: values });
        closeModal(); await refreshProject(); toast("Component updated and specification versioned.", "info"); break;
      }
      case "dependency-form": {
        const componentId = values.dependent_id;
        await request(`/api/components/${encodeURIComponent(componentId)}/dependencies`, { method: "POST", body: { dependency_id: values.dependency_id, edge_type: values.edge_type, confidence: values.confidence, rationale: values.rationale } });
        closeModal(); await refreshProject(); toast("Dependency proposed. Review it before relying on the edge.", "info"); break;
      }
      case "create-task-form": {
        const result = await request(`/api/components/${encodeURIComponent(values.component_id)}/tasks`, { method: "POST", body: { profile: values.profile, provider_id: values.provider_id, model_id: values.model_id } });
        closeModal(); await refreshProject(); openTask(result.task); toast("Task created pending your approval.", "info"); break;
      }
      case "manual-verification-form": {
        await request(`/api/components/${encodeURIComponent(values.component_id)}/manual-verification`, { method: "POST", body: values });
        closeModal(); await refreshProject(); toast("Manual verification evidence recorded; no automated test is implied.", "info"); break;
      }
      case "import-result-form": {
        const id = values.task_id; delete values.task_id;
        await request(`/api/tasks/${encodeURIComponent(id)}/results`, { method: "POST", body: values });
        closeModal(); await refreshProject(); toast("Result imported for review. It was not executed.", "info"); break;
      }
      case "validation-form": {
        const results = [{ test_name: values.test_name, status: values.status, output: values.output, error: values.error }];
        await request(`/api/projects/${encodeURIComponent(state.project.id)}/validation`, { method: "POST", body: { name: values.name, component_id: values.component_id || null, results, environment: { source: "user-reported", execution: "not performed by TaskSplit" } } });
        closeModal(); await refreshProject(); toast("Validation result recorded as user-reported.", "info"); break;
      }
      case "provider-form": {
        const id = values.id; delete values.id;
        values.enabled = values.enabled === "true";
        values.timeout_seconds = Number(values.timeout_seconds || 60);
        values.max_context = values.max_context ? Number(values.max_context) : null;
        if (!values.api_key) delete values.api_key;
        const result = await request(id ? `/api/providers/${encodeURIComponent(id)}` : "/api/providers", { method: id ? "PATCH" : "POST", body: values });
        closeModal(); await refreshWorkspace(); toast(`Provider ${result.provider.name} saved.`, "info"); break;
      }
      case "remote-preview-form": {
        const source_ids = data.getAll("source_ids");
        const previewResult = await request(`/api/projects/${encodeURIComponent(state.project.id)}/analysis-preview`, { method: "POST", body: { provider_id: values.provider_id, model_id: values.model_id, source_ids } });
        closeModal(); confirmRemote(previewResult.preview); break;
      }
      case "remote-confirm-form": {
        if (!data.get("approved") || !state.preview) throw new Error("Review and approve the displayed transmission first.");
        const preview = state.preview; state.preview = null;
        const result = await request(`/api/projects/${encodeURIComponent(state.project.id)}/analyze`, { method: "POST", body: { kind: "provider", confirm_transmission: true, provider_id: preview.provider_id, model_id: preview.model_id, source_ids: preview.source_ids, preview_hash: preview.payload_hash } });
        closeModal(); await refreshProject(); watchJob(result.job.id, state.project.id); toast("Approved payload sent; waiting for a review-only proposal.", "info"); break;
      }
      case "export-form": {
        const selected = data.getAll("source_ids");
        const options = { include_tasks: data.has("include_tasks"), include_audit: data.has("include_audit"), include_sources: data.has("include_sources"), source_ids: selected };
        if (options.include_sources && !selected.length) throw new Error("Select at least one source, or turn off original-source inclusion.");
        const result = await request(`/api/projects/${encodeURIComponent(state.project.id)}/exports`, { method: "POST", body: options });
        closeModal(); await refreshProject();
        showModal("Project package created", `<div class="hash-box"><span>${result.export.file_count} files · ${bytes(result.export.size_bytes)}</span><span>Archive SHA-256</span><code>${esc(result.export.sha256)}</code><span>Per-file manifest is included in the ZIP.</span></div>`, [button("Close", "close-modal"), button("Download package", "download-export", { className: "button button-primary", attrs: `data-id="${esc(result.export.id)}"` })], "Original sources were included only if selected and individually approved."); break;
      }
      case "settings-form": {
        const defaults = { ...(state.settings.defaults || {}), theme: values.theme, task_profile: values.task_profile };
        const privacy = { ...(state.settings.privacy || {}), telemetry: data.has("telemetry"), analytics: false, remote_transmission: "explicit_approval" };
        await request("/api/settings", { method: "PATCH", body: { defaults, privacy } });
        closeModal(); await refreshWorkspace(); render(); toast("Settings saved.", "info"); break;
      }
      case "compare-form": {
        const [older, newer] = await Promise.all([request(`/api/projects/${encodeURIComponent(state.project.id)}/versions/${encodeURIComponent(values.older)}`), request(`/api/projects/${encodeURIComponent(state.project.id)}/versions/${encodeURIComponent(values.newer)}`)]);
        const oldSnapshot = older.version.snapshot; const newSnapshot = newer.version.snapshot;
        const oldCounts = { components: oldSnapshot.components?.length || 0, requirements: oldSnapshot.requirements?.length || 0, specs: oldSnapshot.specifications?.length || 0 };
        const newCounts = { components: newSnapshot.components?.length || 0, requirements: newSnapshot.requirements?.length || 0, specs: newSnapshot.specifications?.length || 0 };
        $("#version-diff").innerHTML = `<div class="version-diff-grid">${Object.keys(oldCounts).map(key => `<div><small>${esc(label(key))}</small><strong>${oldCounts[key]} → ${newCounts[key]}</strong></div>`).join("")}</div><p class="help">Snapshot comparison is structural and compact; inspect each version for full details.</p>`; break;
      }
      case "restore-form": {
        if (values.confirmation !== "RESTORE") throw new Error("Type RESTORE to confirm replacement.");
        const file = data.get("backup");
        if (!file || !file.size) throw new Error("Choose a backup archive.");
        state.restoreConfirmation = true;
        closeModal();
        const response = await fetch("/api/backups/restore", { method: "POST", headers: { Accept: "application/json", "Content-Type": "application/zip", "X-Confirm-Restore": "RESTORE" }, body: file });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "Restore failed");
        state.restoreConfirmation = false; state.project = null; state.view = "home";
        await refreshWorkspace(); render(); toast(`Restored. A safety backup is available: ${payload.backup_before_restore}`, "info"); break;
      }
      default: return;
    }
  } catch (error) { toast(error.message || "The action could not be completed.", "error"); }
}

async function handleClick(event) {
  const target = event.target.closest("[data-action]");
  if (!target) return;
  event.preventDefault();
  const action = target.dataset.action;
  const id = target.dataset.id;
  try {
    switch (action) {
      case "home": state.view = "home"; state.project = null; render(); break;
      case "projects": state.view = "projects"; state.project = null; render(); break;
      case "providers": state.view = "providers"; render(); break;
      case "settings": state.view = "settings"; render(); break;
      case "new-project": openNewProject(); break;
      case "sample-brief": $("#project-brief").value = SAMPLE_BRIEF; break;
      case "open-project": state.view = "project"; state.tab = "overview"; await refreshProject(id); break;
      case "project-tab": state.view = "project"; state.tab = target.dataset.tab || "overview"; render(); break;
      case "edit-project": openEditProject(); break;
      case "toggle-project-status": {
        const status = state.project.status === "paused" ? "active" : "paused";
        await request(`/api/projects/${encodeURIComponent(state.project.id)}`, { method: "PATCH", body: { status } });
        await refreshProject(); toast(`Project ${status}.`, "info"); break;
      }
      case "archive-project": {
        showModal("Archive this project?", `<div class="callout orange"><strong>Archive keeps the project and its audit history.</strong><p>It will be hidden from active-project counts. No source, task, or history is deleted.</p></div>`, [button("Cancel", "close-modal"), button("Archive project", "confirm-archive", { className: "button button-danger", attrs: `data-id="${esc(state.project.id)}"` })], "Reversible from project settings by changing status to active."); break;
      }
      case "confirm-archive": await request(`/api/projects/${encodeURIComponent(id)}`, { method: "PATCH", body: { status: "archived" } }); closeModal(); state.project = null; state.view = "projects"; await refreshWorkspace(); render(); toast("Project archived; audit records retained.", "info"); break;
      case "source-upload": triggerFile("source"); break;
      case "view-source": openSource(id); break;
      case "download-source": await download(`/api/sources/${encodeURIComponent(id)}/download`, "source.bin"); break;
      case "toggle-source-export": {
        const next = target.dataset.approved !== "true";
        const source = state.project.sources.find(item => item.id === id);
        if (next) showModal("Approve original-source export?", `<div class="callout orange"><strong>${esc(source?.filename || "This source")} may contain sensitive project information.</strong><p>This approval allows the file to be included in future project ZIPs when you select it. It is not shared automatically.</p></div>`, [button("Cancel", "close-modal"), button("Approve source export", "confirm-source-export", { className: "button button-primary", attrs: `data-id="${esc(id)}" data-approved="true"` })], "You can revoke this approval at any time.");
        else { await request(`/api/sources/${encodeURIComponent(id)}`, { method: "PATCH", body: { export_approved: false } }); await refreshProject(); toast("Source export approval revoked.", "info"); }
        break;
      }
      case "confirm-source-export": await request(`/api/sources/${encodeURIComponent(id)}`, { method: "PATCH", body: { export_approved: true } }); closeModal(); await refreshProject(); toast("This source may now be selected for a project export.", "info"); break;
      case "analyze-local": await openLocalAnalysisPicker(); break;
      case "remote-analysis": openRemoteAnalysis(); break;
      case "review-proposal": { const { proposal } = await request(`/api/proposals/${encodeURIComponent(id)}`); openProposal(proposal); break; }
      case "accept-proposal": {
        showModal("Adopt this proposal?", `<div class="callout orange"><strong>Adoption adds requirements and components to the project.</strong><p>Items remain reviewable, and their source excerpts must still be checked by a human.</p></div>`, [button("Cancel", "close-modal"), button("Adopt proposal", "confirm-accept-proposal", { className: "button button-primary", attrs: `data-id="${esc(id)}"` })], "A proposal cannot be silently applied."); break;
      }
      case "confirm-accept-proposal": {
        const result = await request(`/api/proposals/${encodeURIComponent(id)}/accept`, { method: "POST", body: {} });
        closeModal(); await refreshProject(); toast(`Adopted ${result.result.requirements_added} requirements and ${result.result.components_added} components.`, "info"); break;
      }
      case "reject-proposal": await request(`/api/proposals/${encodeURIComponent(id)}/reject`, { method: "POST", body: { note: "Rejected from proposal review." } }); closeModal(); await refreshProject(); toast("Proposal rejected and retained in history.", "info"); break;
      case "edit-requirement": openEditRequirement(id); break;
      case "open-component": openComponent(id); break;
      case "regenerate-spec": await request(`/api/components/${encodeURIComponent(id)}/specifications`, { method: "POST", body: {} }); closeModal(); await refreshProject(); openComponent(id); toast("New specification version created.", "info"); break;
      case "approve-spec": await request(`/api/specifications/${encodeURIComponent(id)}/approve`, { method: "POST", body: {} }); closeModal(); await refreshProject(); toast("Specification approved.", "info"); break;
      case "add-dependency": openDependencyDialog(id || ""); break;
      case "toggle-dependency": {
        const approved = target.dataset.approved !== "true";
        await request(`/api/dependencies/${encodeURIComponent(id)}`, { method: "PATCH", body: { approved } });
        await refreshProject(); toast(approved ? "Dependency approved." : "Dependency approval revoked.", "info"); break;
      }
      case "create-task": openCreateTask(id); break;
      case "open-task": {
        const result = await request(`/api/tasks/${encodeURIComponent(id)}`); openTask(result.task); break;
      }
      case "approve-task": await request(`/api/tasks/${encodeURIComponent(id)}/approve`, { method: "POST", body: { note: "Approved after prompt review." } }); await refreshProject(); openTask(await getTask(id)); toast("Task approved. Export remains a separate action.", "info"); break;
      case "export-task": await download(`/api/tasks/${encodeURIComponent(id)}/export`, "component-task.md", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); closeModal(); await refreshProject(); toast("Approved task prompt downloaded.", "info"); break;
      case "copy-task": { const task = await getTask(id); await navigator.clipboard.writeText(task.prompt); toast("Prompt copied to clipboard.", "info"); break; }
      case "import-result": openImportResult(id); break;
      case "view-deliverable": {
        const { deliverable } = await request(`/api/deliverables/${encodeURIComponent(id)}`);
        showModal(deliverable.name, `<div class="hash-box"><span>${esc(label(deliverable.kind))} · ${esc(label(deliverable.result_status))}</span><span>SHA-256</span><code>${esc(deliverable.sha256)}</code></div><pre class="spec-preview">${esc(deliverable.content || "")}</pre>`, [button("Close", "close-modal"), deliverable.result_status === "submitted" ? button("Accept", "review-deliverable", { className: "button button-success button-small", attrs: `data-id="${esc(id)}" data-accept="true"` }) : "", deliverable.result_status === "submitted" ? button("Reject", "review-deliverable", { className: "button button-danger button-small", attrs: `data-id="${esc(id)}" data-accept="false"` }) : ""], `Imported ${date(deliverable.created_at)} · untrusted content, not executed.`); break;
      }
      case "review-deliverable": {
        const accept = target.dataset.accept === "true";
        await request(`/api/deliverables/${encodeURIComponent(id)}/review`, { method: "POST", body: { accept, note: accept ? "Reviewed and accepted." : "Rejected during review." } });
        closeModal(); await refreshProject(); toast(accept ? "Deliverable accepted." : "Deliverable rejected.", "info"); break;
      }
      case "manual-verification": openManualVerification(id); break;
      case "validate-sources": {
        const result = await request(`/api/projects/${encodeURIComponent(state.project.id)}/validate-sources`, { method: "POST", body: {} });
        await refreshProject(); toast(`${result.run.status}: static JSON/YAML checks recorded.`, result.run.status === "FAIL" ? "error" : "info"); break;
      }
      case "add-validation": openManualValidation(); break;
      case "verify-audit": {
        const { audit } = await request(`/api/projects/${encodeURIComponent(state.project.id)}/audit/verify`);
        await refreshProject(); toast(audit.valid ? `Hash chain valid: ${audit.checked_events} events.` : `Integrity problem at sequence ${audit.failed_sequence}.`, audit.valid ? "info" : "error"); break;
      }
      case "view-version": openVersion(id); break;
      case "compare-versions": openCompareVersions(); break;
      case "download-export": await download(`/api/exports/${encodeURIComponent(id)}/download`, "tasksplit-project.zip"); toast("Project package downloaded.", "info"); break;
      case "create-backup": {
        if (!state.project) { toast("Open a project first to attach the backup audit event.", "info"); break; }
        const result = await request(`/api/projects/${encodeURIComponent(state.project.id)}/backup`, { method: "POST", body: {} });
        showModal("Workspace backup created", `<div class="hash-box"><span>${esc(bytes(result.backup.size_bytes))}</span><span>SHA-256</span><code>${esc(result.backup.sha256)}</code></div><p class="muted">Credentials are not included; provider keys must be re-entered after restoring on another installation.</p>`, [button("Close", "close-modal"), button("Download backup", "download-backup", { className: "button button-primary", attrs: `data-name="${esc(result.backup.filename)}"` })], `Created ${date(result.backup.created_at)}`); break;
      }
      case "download-backup": await download(`/api/backups/${encodeURIComponent(target.dataset.name)}/download`, target.dataset.name); break;
      case "restore-backup": openRestoreDialog(); break;
      case "add-provider": openAddProvider(); break;
      case "edit-provider": openAddProvider(state.providers.find(item => item.id === id)); break;
      case "delete-provider": {
        const provider = state.providers.find(item => item.id === id);
        showModal("Remove provider?", `<div class="callout orange"><strong>${esc(provider?.name || "Provider")}</strong><p>Stored credentials will be deleted. Existing tasks keep their recorded target metadata.</p></div>`, [button("Cancel", "close-modal"), button("Remove provider", "confirm-delete-provider", { className: "button button-danger", attrs: `data-id="${esc(id)}"` })], "This does not contact the provider."); break;
      }
      case "confirm-delete-provider": await request(`/api/providers/${encodeURIComponent(id)}`, { method: "DELETE" }); closeModal(); await refreshWorkspace(); render(); toast("Provider removed and credential deleted.", "info"); break;
      case "discover-models": {
        const result = await request(`/api/providers/${encodeURIComponent(id)}/discover`, { method: "POST", body: {} });
        await refreshWorkspace(); render(); toast(`${result.models.length} model(s) discovered.`, "info"); break;
      }
      case "test-provider": {
        const provider = state.providers.find(item => item.id === id);
        const model = provider?.default_model || provider?.models?.[0]?.model_id || "";
        const result = await request(`/api/providers/${encodeURIComponent(id)}/test`, { method: "POST", body: { model_id: model } });
        toast(result.test.message || (result.test.ok ? "Provider connected." : "Provider test failed."), result.test.ok ? "info" : "error"); await refreshWorkspace(); render(); break;
      }
      case "project-more": showModal("Project actions", `<p class="muted">Project ID <code>${esc(state.project.id)}</code></p><p class="muted">Current audit chain: ${state.project.audit_integrity?.valid ? "verified" : "not verified"}.</p>`, [button("Close", "close-modal"), button("Open exports", "project-tab", { attrs: `data-tab="exports"` }), button("Edit project", "edit-project")], "Archive preserves audit history."); break;
      case "search-result": {
        const projectId = target.dataset.project;
        state.view = "project"; state.tab = target.dataset.type === "requirement" ? "requirements" : target.dataset.type === "component" ? "components" : "overview";
        $("#search-results").classList.add("hidden"); $("#global-search").value = "";
        await refreshProject(projectId); break;
      }
      case "close-modal": closeModal(); break;
      default: break;
    }
  } catch (error) { toast(error.message || "The action could not be completed.", "error"); }
}

async function getTask(id) {
  const result = await request(`/api/tasks/${encodeURIComponent(id)}`);
  return result.task;
}

async function handleFileChange() {
  await handleFile(fileInput.files?.[0]);
}

$("#modal").addEventListener("click", event => {
  if (event.target === modal) closeModal();
  if (event.target.closest("[data-action]")) handleClick(event);
});
$("#modal").addEventListener("submit", handleForm);
$("#modal").addEventListener("change", event => {
  if (event.target.id === "remote-approval") $("#transmit-button").disabled = !event.target.checked;
});
main.addEventListener("click", handleClick);
main.addEventListener("submit", handleForm);
$(".sidebar").addEventListener("click", handleClick);
$(".topbar").addEventListener("click", handleClick);
fileInput.addEventListener("change", handleFileChange);
$("#global-search").addEventListener("input", event => {
  clearTimeout(state.searchTimer);
  const query = event.target.value.trim();
  if (query.length < 2) { $("#search-results").classList.add("hidden"); return; }
  state.searchTimer = setTimeout(async () => {
    try { renderSearch((await request(`/api/search?q=${encodeURIComponent(query)}`)).results); }
    catch (error) { toast(error.message, "error"); }
  }, 180);
});
document.addEventListener("click", event => {
  if (!event.target.closest(".topbar") && !event.target.closest("#search-results")) $("#search-results").classList.add("hidden");
});
document.addEventListener("keydown", event => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") { event.preventDefault(); $("#global-search").focus(); }
  if (event.key === "Escape") $("#search-results").classList.add("hidden");
});

$("#main-content").addEventListener("keydown", event => {
  const card = event.target.closest(".component-card[role=button], .graph-node-group[role=button]");
  if (card && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); openComponent(card.dataset.id); }
});

window.addEventListener("DOMContentLoaded", async () => {
  try {
    await refreshWorkspace();
    state.view = "home";
    render();
  } catch (error) {
    main.innerHTML = `<div class="panel"><div class="panel-body"><h2>TaskSplit could not open</h2><p class="error-text">${esc(error.message)}</p><p class="muted">Start the local server from the project directory, then reload this page.</p></div></div>`;
  }
});
