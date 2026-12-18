"use strict";
/* Transcription: one page, no framework. Talks to app.py (/api/...). Texts: t() + i18n.js (French). */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const main = $("#main");

/* ------------------------------------------------------------------ language */
const lang = () => (document.documentElement.lang === "fr" ? "fr" : "en");
function t(key, vars) {
  let s = (lang() === "fr" && window.FR && window.FR[key]) || key;
  if (vars) s = s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? ""));
  return s;
}
const tn = (n, one, many, vars = {}) => t(n === 1 || (lang() === "fr" && n === 0) ? one : many, { n, ...vars });
const loc = () => (lang() === "fr" ? "fr-FR" : "en-GB");
function applyStatic() {
  $$("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  $$("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
  $$("[data-i18n-aria]").forEach((el) => el.setAttribute("aria-label", t(el.dataset.i18nAria)));
  $$(".lang-switch [data-lang]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.lang === lang())));
  $("#langSwitch").dataset.active = lang();
  $("#dialogCancel").textContent = t("Cancel");
  setCrumb();
}
const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
function setLang(l) {
  if (l === lang()) return;
  localStorage.setItem("stt-lang", l);
  $("#langSwitch").dataset.active = l;               // the thumb slides at once
  const apply = () => {
    document.documentElement.lang = l;
    applyStatic();
    applyTheme(themeChoice());
    renderSidebar();
    return route(true);
  };
  if (document.startViewTransition && !reduceMotion()) document.startViewTransition(apply);   // cross-fade
  else apply();
}

const ICON = {
  ok: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.6 2.5L16 9.5"/></svg>',
  edit: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/></svg>',
  busy: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  night: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>',
  fail: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5v.01"/></svg>',
  person: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="3.6"/><path d="M5 20c.8-3.6 3.6-5.6 7-5.6s6.2 2 7 5.6"/></svg>',
  ai: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/></svg>',
  play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.2v13.6a.8.8 0 0 0 1.2.7l10.6-6.8a.8.8 0 0 0 0-1.4L9.2 4.5A.8.8 0 0 0 8 5.2z" fill="currentColor" stroke="none"/></svg>',
  pause: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="5" width="4" height="14" rx="1" fill="currentColor" stroke="none"/><rect x="13.5" y="5" width="4" height="14" rx="1" fill="currentColor" stroke="none"/></svg>',
  back5: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M5 3.5V7h3.5"/><text x="12.3" y="15.6" text-anchor="middle" font-size="8.5" font-weight="700" fill="currentColor" stroke="none" font-family="Segoe UI, Arial">5</text></svg>',
  fwd5: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19 3.5V7h-3.5"/><text x="11.7" y="15.6" text-anchor="middle" font-size="8.5" font-weight="700" fill="currentColor" stroke="none" font-family="Segoe UI, Arial">5</text></svg>',
  restart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5v14"/><path d="M18 5.5v13L8.5 12z" fill="currentColor"/></svg>',
  check: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
  x: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  dots: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5.5" cy="12" r="1.4" fill="currentColor"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/><circle cx="18.5" cy="12" r="1.4" fill="currentColor"/></svg>',
  down: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10l5 5 5-5"/></svg>',
  dl: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19.5h14"/></svg>',
  trash: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 7h15M10 7V4.5h4V7M6.5 7l.8 12.5h9.4L17.5 7"/></svg>',
  pkg: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7.5L12 4l8 3.5v9L12 20l-8-3.5z"/><path d="M4 7.5l8 3.5 8-3.5M12 11v9"/></svg>',
  redo: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12a7 7 0 1 1-2-4.9"/><path d="M19 4v4h-4"/></svg>',
  upload: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15.5V4.5M7.5 9L12 4.5 16.5 9M5 19.5h14"/></svg>',
  link: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
  compare: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="4.5" width="7" height="15" rx="1.6"/><rect x="13.5" y="4.5" width="7" height="15" rx="1.6"/></svg>',
  copy: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/></svg>',
};

const S = {
  recs: [], queue: {}, etag: "", settings: null, view: "", rec: null, editing: false, dirty: false, reviewing: false,
  comparing: false, cmp: null, cmpKey: "",
  gloss: null, glossDirty: false, back: "#/", here: location.hash || "#/", capture: null,
  filter: JSON.parse(localStorage.getItem("stt-filter") || "null") || { change: "all", lang: "any", status: "any", summary: "any", reviewed: "any" },
};

/* ------------------------------------------------------------------ api */
async function req(method, url, body, form) {
  const opt = { method, headers: {} };
  if (body !== undefined) {
    if (form) opt.body = body;
    else { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  }
  const r = await fetch(url, opt);
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { msg = (await r.json()).detail || msg; } catch (_) { /* not json */ }
    throw new Error(t(msg));
  }
  return (r.headers.get("content-type") || "").includes("json") ? r.json() : r.text();
}
const api = {
  get: (u) => req("GET", u), post: (u, b, f) => req("POST", u, b, f), put: (u, b) => req("PUT", u, b),
  patch: (u, b) => req("PATCH", u, b), del: (u) => req("DELETE", u),
};

/* ------------------------------------------------------------------ formatting */
const pad = (n) => String(n).padStart(2, "0");
function dur(sec) {
  if (sec == null || isNaN(sec)) return "";
  sec = Math.round(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}
const clock = (x) => { const s = Math.max(0, Math.floor(x)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${pad(m)}:${pad(s % 60)}`; };
const dateTime = (iso) => new Date(iso).toLocaleString(loc(), { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
const timeOnly = (iso) => new Date(iso).toLocaleTimeString(loc(), { hour: "2-digit", minute: "2-digit" });
function dayLabel(iso) {
  const d = new Date(iso), now = new Date();
  const days = Math.round((new Date(now.toDateString()) - new Date(d.toDateString())) / 864e5);
  if (days === 0) return t("Today");
  if (days === 1) return t("Yesterday");
  if (days < 7) { const w = d.toLocaleDateString(loc(), { weekday: "long" }); return w[0].toUpperCase() + w.slice(1); }
  return d.toLocaleDateString(loc(), { day: "numeric", month: "long", year: "numeric" });
}
const SOURCE = () => ({ mic: t("Microphone"), file: t("File"), youtube: "YouTube" });
const LANGNAME = () => ({ ar: t("Darija + French"), fr: t("French") });
const MODE = () => ({ auto: t("Detect French or Darija"), darija: t("Darija + French"), french: t("French only") });

/* speech models: "whisper" (our fine-tuned Whisper turbo) and "cohere" (fine-tuned Cohere Transcribe 2.0) */
const MODELS = () => S.settings?.models || [];
const modelOn = (id) => MODELS().some((x) => x.id === id && x.available);
const bothModels = () => modelOn("whisper") && modelOn("cohere");
const MODEL_HINT = () => ({ whisper: t("Fast, runs well on a processor"), cohere: t("Most accurate, best with a graphics card") });
const modelName = (id) => (id === "cohere" ? "Cohere" : "Whisper");
const modelOf = (m) => (m.engine ? (m.engine.startsWith("cohere") ? "cohere" : "whisper") : (m.model_choice || S.settings?.model || "whisper"));
const modelSelect = (attr, cur) => `<label class="field"><span>${esc(t("Speech model"))}</span><select ${attr}>${MODELS().filter((x) => x.available)
  .map((x) => `<option value="${x.id}" ${x.id === cur ? "selected" : ""}>${esc(x.label)} · ${esc(MODEL_HINT()[x.id])}</option>`).join("")}</select></label>`;

function statusOf(m) {
  if (m.status === "processing") return { cls: "busy", icon: "busy", text: t("Transcribing {p} %", { p: Math.round((m.progress || 0) * 100) }) };
  if (m.status === "queued") return { cls: "busy", icon: "busy", text: t("In line") };
  if (m.status === "waiting") return { cls: "night", icon: "night", text: t("Tonight") };
  if (m.status === "failed") return { cls: "fail", icon: "fail", text: t("Failed") };
  if (m.summary?.status === "processing") return { cls: "busy", icon: "busy", text: t("Writing summary") };
  if (m.review?.status === "processing") return { cls: "busy", icon: "busy", text: t("AI review {p} %", { p: Math.round((m.review.progress || 0) * 100) }) };
  if (m.compare?.status === "processing") return { cls: "busy", icon: "busy", text: t("Comparing {p} %", { p: Math.round((m.compare.progress || 0) * 100) }) };
  if (m.review?.pending) return { cls: "todo", icon: "ai", text: t("{n} to review", { n: m.review.pending }) };
  return { cls: "ok", icon: "ok", text: t("Ready") };
}
const chip = (cls, icon, text) => `<span class="state ${cls}">${ICON[icon]}${esc(text)}</span>`;
const statusChip = (m) => { const s = statusOf(m); return chip(s.cls, s.icon, s.text); };
function provenance(m, withText = false) {
  const e = m.edits || {}, out = [];
  const hp = tn(e.human_lines, "{n} line edited by a person", "{n} lines edited by a person");
  const ai = tn(e.ai_lines, "{n} AI fix accepted", "{n} AI fixes accepted");
  if (e.human_lines) out.push(`<span class="prov person" title="${esc(hp)}">${ICON.person}${withText ? `<span>${esc(hp)}</span>` : ""}</span>`);
  if (e.ai_lines) out.push(`<span class="prov ai" title="${esc(ai)}">${ICON.ai}${withText ? `<span>${esc(ai)}</span>` : ""}</span>`);
  return out.join("");
}

/* ------------------------------------------------------------------ toast, dialog, menu */
let toastTimer;
function toast(msg, err = false) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.toggle("err", err);
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), err ? 6500 : 3400);
}
function dialog(title, bodyHTML, okLabel, { danger = false, wide = false } = {}) {
  const d = $("#dialog");
  $("#dialogTitle").textContent = title;
  $("#dialogBody").innerHTML = bodyHTML;
  const ok = $("#dialogOk");
  ok.textContent = okLabel;
  ok.className = danger ? "btn btn-danger-solid" : "btn btn-primary";
  d.classList.toggle("wide", wide);
  d.showModal();
  const first = $("#dialogBody input:not([type=radio]):not([type=checkbox]), #dialogBody select");
  if (first) setTimeout(() => first.focus(), 30);
  return new Promise((res) => d.addEventListener("close", () => {
    if (d.returnValue !== "ok") return res(null);
    const v = {};
    $$("[name]", $("#dialogBody")).forEach((el) => {
      if (el.type === "radio") { if (el.checked) v[el.name] = el.value; }
      else v[el.name] = el.type === "checkbox" ? el.checked : el.value;
    });
    res(v);
  }, { once: true }));
}
const confirmDlg = (title, text, okLabel, danger = true) => dialog(title, `<p class="dialog-text">${esc(text)}</p>`, okLabel, { danger });

function openMenu(anchor, items) {
  const m = $("#menu");
  m.innerHTML = items.map((it, i) => it === "-" ? "<hr>" :
    `<button role="menuitem" data-i="${i}" class="${it.danger ? "danger" : ""}">${ICON[it.icon] || ""}<span>${esc(it.label)}</span></button>`).join("");
  m.hidden = false;
  const r = anchor.getBoundingClientRect(), mw = m.offsetWidth, mh = m.offsetHeight;
  const left = Math.min(window.innerWidth - mw - 8, Math.max(8, r.right - mw));
  let top = r.bottom + 6;
  if (top + mh > window.innerHeight - 8) top = Math.max(8, r.top - mh - 6);
  m.style.left = `${left}px`;
  m.style.top = `${top}px`;
  const close = () => { m.hidden = true; document.removeEventListener("mousedown", outside, true); anchor.focus({ preventScroll: true }); };
  const outside = (e) => { if (!m.contains(e.target) && !anchor.contains(e.target)) close(); };
  document.addEventListener("mousedown", outside, true);
  m.onclick = (e) => { const b = e.target.closest("[data-i]"); if (b) { close(); items[+b.dataset.i].action(); } };
  m.onkeydown = (e) => {
    const bs = $$("button", m), i = bs.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); bs[(i + 1) % bs.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); bs[(i - 1 + bs.length) % bs.length].focus(); }
    else if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); close(); }
  };
  $("button", m).focus();
}

/* ------------------------------------------------------------------ theme */
const themeChoice = () => localStorage.getItem("stt-theme") || "system";
function applyTheme(choice) {
  const th = choice === "system" ? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light") : choice;
  document.documentElement.dataset.theme = th;
  const label = t(th === "dark" ? "Light mode" : "Dark mode");
  $("#themeBtn").setAttribute("aria-label", label);
  $("#themeBtn").title = label;
  if (window.drawWave) window.drawWave();
}
function switchTheme(next, x, y) {
  localStorage.setItem("stt-theme", next);
  if (!document.startViewTransition || reduceMotion()) return applyTheme(next);
  const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.documentElement.classList.add("theme-anim");
  const vt = document.startViewTransition(() => applyTheme(next));
  vt.ready.then(() => document.documentElement.animate(
    { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
    { duration: 520, easing: "cubic-bezier(.45,0,.2,1)", pseudoElement: "::view-transition-new(root)" }));
  vt.finished.finally(() => document.documentElement.classList.remove("theme-anim"));
}
$("#themeBtn").addEventListener("click", (e) => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  const b = e.currentTarget.getBoundingClientRect();
  e.currentTarget.classList.remove("spin");
  void e.currentTarget.offsetWidth;                 // restart the icon animation
  e.currentTarget.classList.add("spin");
  switchTheme(next, b.left + b.width / 2, b.top + b.height / 2);
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => themeChoice() === "system" && applyTheme("system"));
$$(".lang-switch [data-lang]").forEach((b) => b.addEventListener("click", () => setLang(b.dataset.lang)));

function setCrumb() {
  const el = $("#crumb");
  if (!el) return;
  const v = S.view;
  el.textContent = v === "glossary" ? t("Glossary") : v === "settings" ? t("Settings") : v === "new" ? t("New recording")
    : v === "rec" && S.rec ? `${t("Recordings")} / ${S.rec.meta.title}` : t("Recordings");
}

/* ------------------------------------------------------------------ sidebar: filters + list */
const CHANGES = [["all", "All"], ["person", "Edited by a person"], ["ai", "AI fixes"], ["both", "Both"], ["untouched", "Untouched"]];
const changeTest = {
  all: () => true,
  person: (m) => (m.edits?.human_lines || 0) > 0,
  ai: (m) => (m.edits?.ai_lines || 0) > 0,
  both: (m) => (m.edits?.human_lines || 0) > 0 && (m.edits?.ai_lines || 0) > 0,
  untouched: (m) => m.status === "ready" && !(m.edits?.segments_changed > 0),
};
function otherFilters(m) {
  const f = S.filter, q = $("#search").value.trim().toLowerCase();
  if (q && !m.title.toLowerCase().includes(q)) return false;
  if (f.lang !== "any" && (m.language || "") !== f.lang) return false;
  if (f.status === "ready" && m.status !== "ready") return false;
  if (f.status === "tonight" && !(m.status === "waiting" || m.summary?.status === "waiting" || m.review?.status === "waiting")) return false;
  if (f.status === "working" && !["queued", "processing"].includes(m.status)) return false;
  if (f.status === "failed" && m.status !== "failed") return false;
  if (f.summary === "with" && m.summary?.status !== "ready") return false;
  if (f.summary === "without" && m.summary?.status === "ready") return false;
  if (f.reviewed === "yes" && m.review?.status !== "ready") return false;
  if (f.reviewed === "no" && m.review?.status === "ready") return false;
  return true;
}
const visible = () => S.recs.filter((m) => otherFilters(m) && changeTest[S.filter.change](m));
const extraActive = () => ["lang", "status", "summary", "reviewed"].filter((k) => S.filter[k] !== "any").length;
function saveFilter() { localStorage.setItem("stt-filter", JSON.stringify(S.filter)); renderSidebar(); }

const FILTER_DEFAULT = { change: "all", lang: "any", status: "any", summary: "any", reviewed: "any" };
const GROUPS = [
  ["lang", "Language", [["any", "Any"], ["ar", "Darija + French"], ["fr", "French"]]],
  ["status", "Status", [["any", "Any"], ["ready", "Ready"], ["tonight", "Tonight"], ["working", "In progress"], ["failed", "Failed"]]],
  ["summary", "French summary", [["any", "Any"], ["with", "With summary"], ["without", "Without summary"]]],
  ["reviewed", "AI review", [["any", "Any"], ["yes", "Done"], ["no", "Not done"]]],
];
const activeFilters = () => (S.filter.change !== "all" ? 1 : 0) + extraActive();

function renderSidebar() {
  const shown = visible().length, total = S.recs.length, n = activeFilters();
  const badge = $("#filterBadge");
  badge.hidden = !n;
  badge.textContent = n;
  $("#filterBtn").classList.toggle("on", n > 0);
  // active filters as removable tokens
  const tokens = [];
  if (S.filter.change !== "all") tokens.push(["change", t(CHANGES.find(([k]) => k === S.filter.change)[1])]);
  for (const [key, , opts] of GROUPS) if (S.filter[key] !== "any") tokens.push([key, t(opts.find(([v]) => v === S.filter[key])[1])]);
  $("#filterTokens").innerHTML = tokens.length ? tokens.map(([k, l]) => `<button class="token" data-k="${k}" aria-label="${esc(t("Remove filter {s}", { s: l }))}">${esc(l)}${ICON.x}</button>`).join("")
    + `<button class="link-btn" id="clearTokens">${esc(t("Clear"))}</button>` : "";
  $$("#filterTokens .token").forEach((b) => b.addEventListener("click", () => { S.filter[b.dataset.k] = FILTER_DEFAULT[b.dataset.k]; saveFilter(); }));
  const ct = $("#clearTokens");
  if (ct) ct.addEventListener("click", () => { S.filter = { ...FILTER_DEFAULT }; saveFilter(); });
  $("#listCount").textContent = shown === total ? tn(total, "{n} recording", "{n} recordings") : t("{n} of {total}", { n: shown, total });
  $("#exportBtn").innerHTML = `${ICON.pkg}<span>${esc(t("Export"))}</span>`;
  $("#exportBtn").disabled = !shown;
  if (!$("#filterPop").hidden) renderFilterPop();
  renderList();
  renderQueueStrip();
}
$("#search").addEventListener("input", renderSidebar);
$("#exportBtn").addEventListener("click", () => exportDialog(visible().map((m) => m.id)));

/* the filter panel: every option with its count, applied at once */
function renderFilterPop() {
  const pop = $("#filterPop"), f = S.filter;
  const base = S.recs.filter(otherFilters);
  const icon = { person: ICON.person, ai: ICON.ai, both: ICON.edit, untouched: ICON.ok, all: ICON.dots };
  pop.innerHTML = `
    <div class="pop-head"><h2>${esc(t("Filters"))}</h2><button class="icon-btn" id="popClose" aria-label="${esc(t("Close"))}">${ICON.x}</button></div>
    <section class="pop-sec"><h3>${esc(t("Changes"))}</h3>
      <div class="opt-list" role="radiogroup">${CHANGES.map(([k, l]) => `
        <button class="opt ${k}" role="radio" aria-checked="${f.change === k}" data-change="${k}">
          <span class="opt-ic">${icon[k]}</span><span class="opt-l">${esc(t(l))}</span><span class="opt-n">${base.filter(changeTest[k]).length}</span></button>`).join("")}</div></section>
    ${GROUPS.map(([key, label, opts]) => `<section class="pop-sec"><h3>${esc(t(label))}</h3>
      <div class="pills" role="radiogroup" aria-label="${esc(t(label))}">${opts.map(([v, l]) => `<button role="radio" aria-checked="${f[key] === v}" data-key="${key}" data-v="${v}">${esc(t(l))}</button>`).join("")}</div></section>`).join("")}
    <div class="pop-foot"><button class="btn btn-ghost btn-sm" id="popClear" ${activeFilters() ? "" : "disabled"}>${esc(t("Clear all"))}</button>
      <button class="btn btn-primary btn-sm" id="popShow">${esc(tn(visible().length, "Show {n} recording", "Show {n} recordings"))}</button></div>`;
  $$("[data-change]", pop).forEach((b) => b.addEventListener("click", () => { S.filter.change = b.dataset.change; saveFilter(); $(`[data-change="${b.dataset.change}"]`, pop)?.focus(); }));
  $$("[data-key]", pop).forEach((b) => b.addEventListener("click", () => { S.filter[b.dataset.key] = b.dataset.v; saveFilter(); $(`[data-key="${b.dataset.key}"][data-v="${b.dataset.v}"]`, pop)?.focus(); }));
  $("#popClear").addEventListener("click", () => { S.filter = { ...FILTER_DEFAULT }; saveFilter(); });
  $("#popShow").addEventListener("click", () => openFilters(false));
  $("#popClose").addEventListener("click", () => openFilters(false));
}
function openFilters(open) {
  const pop = $("#filterPop"), btn = $("#filterBtn");
  if (!open) {
    if (pop.hidden) return;
    pop.classList.remove("show");
    pop.hidden = true;
    btn.setAttribute("aria-expanded", "false");
    btn.focus({ preventScroll: true });
    return;
  }
  renderFilterPop();
  pop.hidden = false;
  const r = btn.getBoundingClientRect();
  const w = Math.min(320, innerWidth - 16);
  pop.style.width = `${w}px`;
  pop.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, r.left))}px`;
  pop.style.top = `${r.bottom + 8}px`;
  pop.style.maxHeight = `${innerHeight - r.bottom - 24}px`;
  requestAnimationFrame(() => pop.classList.add("show"));
  btn.setAttribute("aria-expanded", "true");
  $(".opt[aria-checked=true]", pop)?.focus();
}
$("#filterBtn").addEventListener("click", () => openFilters($("#filterPop").hidden));
document.addEventListener("mousedown", (e) => { if (!$("#filterPop").hidden && !e.target.closest("#filterPop, #filterBtn")) openFilters(false); }, true);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#filterPop").hidden) openFilters(false); });

function renderList() {
  if ($(".rec-edit")) return;                       // a name is being typed: do not redraw under the cursor
  const list = visible();
  const cur = S.view === "rec" && S.rec ? S.rec.meta.id : "";
  if (!list.length) {
    $("#recList").innerHTML = `<p class="rec-empty">${esc(S.recs.length ? t("No recording matches these filters.") : t("Your recordings appear here."))}</p>`;
    return;
  }
  let html = "", group = "";
  for (const m of list) {
    const g = dayLabel(m.created);
    if (g !== group) { group = g; html += `<p class="rec-group">${esc(g)}</p>`; }
    const st = statusOf(m);
    html += `<div class="rec-item${m.id === cur ? " is-current" : ""}" data-id="${m.id}">
      <a class="rec-link" href="#/r/${m.id}" ${m.id === cur ? 'aria-current="page"' : ""}>
        <span class="rec-title">${esc(m.title)}</span>
        <span class="rec-meta"><span>${esc(timeOnly(m.created))}</span>${m.duration_s ? `<span>${esc(dur(m.duration_s))}</span>` : ""}${provenance(m)}${st.cls !== "ok" ? chip(st.cls, st.icon, st.text) : ""}</span>
      </a>
      <button class="rec-more" aria-label="${esc(t("Actions for {name}", { name: m.title }))}" title="${esc(t("Actions"))}">${ICON.dots}</button>
    </div>`;
  }
  $("#recList").innerHTML = html;
  $$(".rec-more").forEach((b) => b.addEventListener("click", (e) => { e.preventDefault(); recMenu(b, b.closest(".rec-item").dataset.id); }));
  $$(".rec-link").forEach((a) => a.addEventListener("dblclick", (e) => { e.preventDefault(); renameInList(a.closest(".rec-item").dataset.id); }));
}

function recMenu(anchor, id) {
  const m = S.recs.find((r) => r.id === id);
  if (!m) return;
  openMenu(anchor, [
    { label: t("Rename"), icon: "edit", action: () => renameInList(id) },
    ...(m.status === "ready" ? [{ label: t("Download transcript (.txt)"), icon: "dl", action: () => { location.href = `/api/recordings/${id}/download/txt`; } }] : []),
    { label: t("Export for fine-tuning"), icon: "pkg", action: () => exportDialog([id]) },
    "-",
    { label: t("Delete"), icon: "trash", danger: true, action: () => deleteRec(m) },
  ]);
}

function renameInList(id) {
  const row = $(`.rec-item[data-id="${id}"]`), m = S.recs.find((r) => r.id === id);
  if (!row || !m || $(".rec-edit", row)) return;
  row.classList.add("is-renaming");
  row.insertAdjacentHTML("afterbegin", `<form class="rec-edit-form">
      <input class="rec-edit" value="${esc(m.title)}" maxlength="120" aria-label="${esc(t("New name"))}">
      <button class="mini ok" type="submit" aria-label="${esc(t("Save name"))}" title="${esc(t("Save name"))}">${ICON.check}</button>
      <button class="mini" type="button" aria-label="${esc(t("Cancel"))}" title="${esc(t("Cancel"))}">${ICON.x}</button></form>`);
  const form = $(".rec-edit-form", row), input = $(".rec-edit", row);
  input.focus();
  input.select();
  const done = () => { form.remove(); row.classList.remove("is-renaming"); renderList(); if (S.rec?.meta.id === id && !$("#titleForm")) renderTitle(); };
  form.addEventListener("submit", async (e) => { e.preventDefault(); await saveTitle(id, input.value); done(); });
  $("button[type=button]", form).addEventListener("click", done);
  input.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); done(); } });
}

async function saveTitle(id, title) {
  title = title.trim();
  const m = S.recs.find((r) => r.id === id);
  if (!title || (m && title === m.title)) return false;
  try {
    const nm = await api.patch(`/api/recordings/${id}`, { title });
    if (m) m.title = nm.title;
    if (S.rec?.meta.id === id) S.rec.meta.title = nm.title;
    setCrumb();
    toast(t("Renamed to “{name}”.", { name: nm.title }));
    return true;
  } catch (e) { toast(e.message, true); return false; }
}

async function deleteRec(m) {
  const ok = await confirmDlg(t("Delete this recording?"), t("“{name}”, its transcript and its summary will be deleted. This cannot be undone.", { name: m.title }), t("Delete"));
  if (!ok) return;
  await api.del(`/api/recordings/${m.id}`);
  toast(t("Recording deleted."));
  const wasOpen = S.rec?.meta.id === m.id;
  await refresh(true);
  if (wasOpen) location.hash = "#/";
}

async function exportDialog(ids) {
  if (!ids.length) return;
  const all = S.recs.length, single = ids.length === 1;
  const v = await dialog(single ? t("Export this recording") : t("Export recordings"), `
    ${single ? "" : `<fieldset class="choice"><legend>${esc(t("Which recordings"))}</legend>
      <label><input type="radio" name="scope" value="shown" checked><span><strong>${esc(tn(ids.length, "The {n} shown", "The {n} shown"))}</strong><small>${esc(t("With the current filters."))}</small></span></label>
      <label><input type="radio" name="scope" value="all"><span><strong>${esc(tn(all, "All {n} recordings", "All {n} recordings"))}</strong><small>${esc(t("The whole library."))}</small></span></label>
    </fieldset>`}
    <fieldset class="choice"><legend>${esc(t("Format"))}</legend>
      <label><input type="radio" name="format" value="training" checked><span><strong>${esc(t("Fine-tuning set"))}</strong><small>${esc(t("Each line cut into a clip of 30 s or less, with its final text and who changed it. Ready for finetune.py."))}</small></span></label>
      <label><input type="radio" name="format" value="originals"><span><strong>${esc(t("Original files"))}</strong><small>${esc(t("The original audio, transcript, metadata and summary of each recording."))}</small></span></label>
    </fieldset>`, t("Export"), { wide: true });
  if (!v) return;
  const chosen = v.scope === "all" ? S.recs.map((m) => m.id) : ids;
  const f = $("#exportForm");
  f.ids.value = chosen.join(",");
  f.format.value = v.format;
  f.submit();
  toast(tn(chosen.length, "Preparing the export of {n} recording. The download starts by itself.", "Preparing the export of {n} recordings. The download starts by itself."));
}

function renderQueueStrip() {
  const q = S.queue;
  let html = "";
  if (q.running) {
    const m = S.recs.find((r) => r.id === q.running.id);
    const name = m ? m.title : "";
    const p = q.running.kind === "transcribe" ? m?.progress : q.running.kind === "review" ? m?.review?.progress : null;
    const label = { transcribe: "Transcribing “{name}”", summary: "Writing the summary of “{name}”", review: "AI review of “{name}”" }[q.running.kind];
    html += `<p>${esc(t(label, { name }))}</p>${p != null ? `<div class="meter"><i style="width:${Math.round((p || 0) * 100)}%"></i></div>` : '<div class="meter indet"><i></i></div>'}`;
  }
  if (q.tonight) {
    html += `<div class="strip-row"><p>${ICON.night}${esc(tn(q.tonight, "{n} waits for tonight, {t}", "{n} wait for tonight, {t}", { t: q.nightly }))}</p>
      <button class="btn btn-sm" id="runNow">${esc(t("Process now"))}</button></div>`;
  }
  $("#queueStrip").innerHTML = html ? `<div class="queue-strip">${html}</div>` : "";
  const b = $("#runNow");
  if (b) b.addEventListener("click", async () => {
    b.disabled = true;
    const r = await api.post("/api/queue/run");
    toast(tn(r.started, "Processing {n} item now.", "Processing {n} items now."));
    refresh(true);
  });
}

/* mobile: the sidebar slides over the page */
const openNav = (open) => { $("#sideNav").classList.toggle("open", open); $("#scrim").hidden = !open; };
$("#openNav").addEventListener("click", () => openNav(true));
$("#closeNav").addEventListener("click", () => openNav(false));
$("#scrim").addEventListener("click", () => openNav(false));

/* ------------------------------------------------------------------ polling (one request, 304 when unchanged) */
let pollTimer;
async function refresh(force = false) {
  clearTimeout(pollTimer);
  try {
    const r = await fetch("/api/state", { headers: force || !S.etag ? {} : { "If-None-Match": S.etag }, cache: "no-store" });
    if (r.status === 200) {
      S.etag = r.headers.get("ETag") || "";
      const st = await r.json();
      S.recs = st.recordings;
      S.queue = st.queue;
      renderSidebar();
      if (S.view === "rec" && S.rec) {
        const m = S.recs.find((x) => x.id === S.rec.meta.id);
        if (m) liveUpdate(m);
      }
    }
  } catch (_) { /* server restarting: try again */ }
  const busy = S.queue.running || S.queue.queued;
  pollTimer = setTimeout(refresh, document.hidden ? 30000 : busy ? 1500 : 12000);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

/* ------------------------------------------------------------------ router */
function setNav() {
  const h = location.hash || "#/";
  const key = h.startsWith("#/glossary") ? "glossary" : h.startsWith("#/settings") ? "settings" : "";
  $$(".nav-link").forEach((a) => (a.dataset.nav === key ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
}
async function route(keepScroll = false) {
  const h = location.hash || "#/";
  if ((S.dirty || S.glossDirty) && h !== S.here) {
    const target = h;
    history.replaceState(null, "", S.here);
    const leave = await confirmDlg(t("Leave without saving?"), S.dirty ? t("Your corrections to this transcript are not saved.") : t("Your glossary changes are not saved."), t("Leave"), false);
    if (!leave) return;
    S.dirty = S.glossDirty = false;
    S.editing = false;
    location.hash = target;
    return;
  }
  if (!h.startsWith("#/glossary") && !h.startsWith("#/settings")) S.back = h;
  S.here = h;
  openNav(false);
  openFilters(false);
  setNav();
  stopAudio();
  const toCapture = !/^#\/(r\/|glossary|settings)/.test(h);
  if (REC.recorder && !toCapture) cancelRecording();          // leaving the page stops the microphone
  if (REC.recorder && toCapture && S.view === "new") return;  // same page: keep recording
  let m;
  if ((m = h.match(/^#\/r\/([\w-]+)/))) await showRecording(m[1]);
  else if (h.startsWith("#/glossary")) await showGlossary();
  else if (h.startsWith("#/settings")) await showSettings();
  else showNew();
  setCrumb();
  renderList();
  if (keepScroll !== true) { main.focus({ preventScroll: true }); window.scrollTo(0, 0); }
}
window.addEventListener("hashchange", () => route());
window.addEventListener("beforeunload", (e) => { if (S.dirty || S.glossDirty) { e.preventDefault(); e.returnValue = ""; } });

/* ------------------------------------------------------------------ new recording */
const REC = { recorder: null, stream: null, ctx: null, raf: 0, timer: 0, levels: [], chunks: [], started: 0, pausedAt: 0, pausedMs: 0, cancel: false };
const MIC_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11.5" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/></svg>';
const STOP_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="6.5" width="11" height="11" rx="2.5" fill="currentColor" stroke="none"/></svg>';

function showNew() {
  S.view = "new";
  S.rec = null;
  const lng = S.settings?.language || "auto";
  main.innerHTML = `
  <section class="capture">
    <header class="page-head">
      <h1>${esc(t("New recording"))}</h1>
      <p class="lead">${esc(t("Record a voice note, drop a meeting file or paste a YouTube link. Then transcribe it now, or leave it for tonight."))}</p>
    </header>
    <div class="tiles">
      <section class="tile rec-tile" id="recTile" data-state="idle" aria-labelledby="recH">
        <div class="tile-top"><h2 id="recH">${esc(t("Record"))}</h2>
          <span class="rec-flag" id="recFlag" hidden><i></i><span id="recFlagText">${esc(t("Recording"))}</span></span></div>
        <div class="rec-center">
          <button class="mic-btn" id="micBtn" aria-label="${esc(t("Start recording"))}">${MIC_ICON}</button>
          <p class="rec-clock" id="recClock">0:00</p>
          <p class="hint" id="recHint">${esc(t("Voice notes and short meetings. Press to start."))}</p>
        </div>
        <canvas class="live" id="liveWave" aria-hidden="true"></canvas>
        <div class="rec-controls" id="recControls" hidden>
          <button class="btn btn-ghost" id="recCancel">${esc(t("Cancel"))}</button>
          <button class="btn" id="recPause"></button>
          <button class="btn btn-primary" id="recFinish">${ICON.check}<span>${esc(t("Finish"))}</span></button>
        </div>
      </section>
      <section class="tile drop-tile" id="dropTile" aria-labelledby="dropH">
        <div class="tile-top"><h2 id="dropH">${esc(t("Import a file"))}</h2></div>
        <label class="dropzone" id="dropZone">
          <input type="file" id="fileIn" accept="audio/*,video/*" hidden>
          <span class="drop-ic">${ICON.upload}</span>
          <strong class="drop-title">${esc(t("Drop an audio or video file here"))}</strong>
          <span class="drop-or">${esc(t("or"))}</span>
          <span class="btn btn-soft">${esc(t("Browse files"))}</span>
          <span class="hint">MP3, WAV, M4A, OGG, MP4, WEBM</span>
          <span class="drop-release">${esc(t("Release to import"))}</span>
        </label>
      </section>
    </div>
    <details class="yt">
      <summary>${ICON.link}<span>${esc(t("From a YouTube link"))}</span>${ICON.down}</summary>
      <div class="yt-body">
        <label class="field grow"><span>${esc(t("Video link"))}</span><input id="ytUrl" type="url" placeholder="https://www.youtube.com/watch?v=..." value="https://www.youtube.com/watch?v=WWjEPfjUOIQ"></label>
        <label class="field narrow"><span>${esc(t("Start (s)"))}</span><input id="ytStart" type="number" min="0" value="0"></label>
        <label class="field narrow"><span>${esc(t("Length (s)"))}</span><input id="ytDur" type="number" min="0" value="180"></label>
        <button class="btn" id="ytUse">${esc(t("Use this video"))}</button>
      </div>
      <p class="hint">${esc(t("Length 0 = the whole video. For tests with public videos."))}</p>
    </details>
    <section class="next" id="next" hidden aria-labelledby="nextTitle">
      <div class="next-head"><div><h2 id="nextTitle"></h2><p class="hint" id="nextSub"></p></div><button class="btn btn-ghost btn-sm" id="discardCap">${esc(t("Discard"))}</button></div>
      <div id="preview"></div>
      <div class="next-grid">
        <label class="field"><span>${esc(t("Name"))}</span><input id="capTitle" maxlength="120"></label>
        <label class="field"><span>${esc(t("Language"))}</span>
          <select id="capLang">${Object.entries(MODE()).map(([k, v]) => `<option value="${k}" ${k === lng ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
        ${bothModels() ? modelSelect('id="capModel"', S.settings?.model || "whisper") : ""}
      </div>
      <div class="opts">
        <label class="switch"><input type="checkbox" id="capSummary" ${S.settings?.summary_overnight ? "checked" : ""}><span class="track"></span><span>${esc(t("Write a French summary"))}<small>${esc(t("Summary, decisions and actions."))}</small></span></label>
        <label class="switch"><input type="checkbox" id="capReview"><span class="track"></span><span>${esc(t("Run the AI review"))}<small>${esc(t("Suggestions you accept or reject."))}</small></span></label>
      </div>
      <div class="next-actions">
        <p class="hint">${esc(t("Tonight's queue starts at {t} and keeps the server free during the day.", { t: S.settings?.nightly || "22:00" }))}</p>
        <button class="btn" id="goTonight">${ICON.night}<span>${esc(t("Tonight"))}</span></button>
        <button class="btn btn-primary" id="goNow">${esc(t("Transcribe now"))}</button>
      </div>
    </section>
  </section>`;

  $("#micBtn").addEventListener("click", () => (REC.recorder ? finishRecording() : startRecording()));
  $("#recFinish").addEventListener("click", finishRecording);
  $("#recPause").addEventListener("click", togglePause);
  $("#recCancel").addEventListener("click", cancelRecording);
  $("#fileIn").addEventListener("change", (e) => e.target.files[0] && setCapture({ kind: "file", file: e.target.files[0] }));
  $("#ytUse").addEventListener("click", () => {
    const url = $("#ytUrl").value.trim();
    if (!/^https?:\/\/(www\.|m\.)?(youtube\.com|youtu\.be)\//.test(url)) return toast(t("Paste a YouTube link (youtube.com or youtu.be)."), true);
    setCapture({ kind: "youtube", url, start: +$("#ytStart").value || 0, duration: +$("#ytDur").value || 0 });
  });
  $("#discardCap").addEventListener("click", () => setCapture(null));
  $("#goNow").addEventListener("click", () => submitCapture("now"));
  $("#goTonight").addEventListener("click", () => submitCapture("tonight"));
  requestAnimationFrame(() => drawLive([]));
  if (S.capture) setCapture(S.capture);
}
/* drop a file anywhere on the new-recording page: the import tile lights up */
let dragDepth = 0;
main.addEventListener("dragenter", (e) => { if (S.view === "new" && e.dataTransfer?.types?.includes("Files")) { dragDepth++; $("#dropTile")?.classList.add("over"); } });
main.addEventListener("dragover", (e) => { if (S.view === "new" && e.dataTransfer?.types?.includes("Files")) e.preventDefault(); });
main.addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; $("#dropTile")?.classList.remove("over"); } });
main.addEventListener("drop", (e) => {
  if (S.view !== "new") return;
  e.preventDefault();
  dragDepth = 0;
  $("#dropTile")?.classList.remove("over");
  const f = e.dataTransfer.files[0];
  if (!f) return;
  if (!/^(audio|video)\//.test(f.type) && !/\.(wav|mp3|m4a|ogg|opus|flac|mp4|webm|mkv|mov|aac)$/i.test(f.name)) return toast(t("This file is not audio or video."), true);
  setCapture({ kind: "file", file: f });
});

function fileSize(n) { return n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`; }
function setCapture(c) {
  S.capture = c;
  const next = $("#next");
  if (!next) return;
  next.hidden = !c;
  if (!c) return;
  const prev = $("#preview"), title = $("#capTitle");
  if (c.kind === "mic") {
    prev.innerHTML = `<audio controls src="${URL.createObjectURL(c.blob)}"></audio>`;
    $("#nextTitle").textContent = t("Voice note");
    $("#nextSub").textContent = `${dur(c.seconds)}, ${fileSize(c.blob.size)}`;
    title.placeholder = t("Voice note {t}", { t: new Date().toLocaleTimeString(loc(), { hour: "2-digit", minute: "2-digit" }) });
  } else if (c.kind === "file") {
    prev.innerHTML = `<audio controls src="${URL.createObjectURL(c.file)}"></audio>`;
    $("#nextTitle").textContent = c.file.name;
    $("#nextSub").textContent = fileSize(c.file.size);
    title.placeholder = c.file.name.replace(/\.[^.]+$/, "");
  } else {
    prev.innerHTML = "";
    $("#nextTitle").textContent = t("YouTube video");
    $("#nextSub").textContent = c.url;
    title.placeholder = t("Video title");
  }
  next.scrollIntoView({ behavior: "smooth", block: "nearest" });
  title.focus({ preventScroll: true });
}

/* live waveform while recording */
function drawLive(levels) {
  const cv = $("#liveWave");
  if (!cv) return;
  const dpr = window.devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const css = getComputedStyle(document.documentElement);
  const step = 5, n = Math.floor(w / step), data = levels.slice(-n);
  const on = css.getPropertyValue("--accent").trim(), off = css.getPropertyValue("--wave").trim();
  for (let i = 0; i < n; i++) {
    const v = data[i - (n - data.length)];
    const bh = Math.max(3, (v ?? 0.03) * h * 0.9);
    g.fillStyle = v == null ? off : on;
    g.globalAlpha = v == null ? 0.7 : 0.35 + 0.65 * (i / n);       // older bars fade out to the left
    g.fillRect(i * step, (h - bh) / 2, 3, bh);
  }
  g.globalAlpha = 1;
}

function recUI(state) {            // idle | rec | paused
  const tile = $("#recTile");
  if (!tile) return;
  tile.dataset.state = state;
  const mic = $("#micBtn");
  mic.innerHTML = state === "idle" ? MIC_ICON : STOP_ICON;
  mic.setAttribute("aria-label", t(state === "idle" ? "Start recording" : "Finish recording"));
  $("#recControls").hidden = state === "idle";
  $("#recFlag").hidden = state === "idle";
  $("#recFlagText").textContent = t(state === "paused" ? "Paused" : "Recording");
  $("#recPause").innerHTML = state === "paused" ? `${ICON.play}<span>${esc(t("Resume"))}</span>` : `${ICON.pause}<span>${esc(t("Pause"))}</span>`;
  $("#recHint").textContent = state === "idle" ? t("Voice notes and short meetings. Press to start.") : state === "paused" ? t("Paused. Resume or finish.") : t("Speak normally. Press the square to finish.");
  if (state === "idle") $("#recClock").textContent = "0:00";
}
const recSeconds = () => ((REC.pausedAt || Date.now()) - REC.started - REC.pausedMs) / 1000;

async function startRecording() {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    return toast(t("The microphone works only on a secure address (https://). Ask the administrator to turn on HTTPS."), true);
  }
  try { REC.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
  catch (_) { return toast(t("The browser blocked the microphone. Allow it in the address bar, then try again."), true); }
  const type = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find((x) => MediaRecorder.isTypeSupported(x)) || "";
  REC.recorder = new MediaRecorder(REC.stream, type ? { mimeType: type } : undefined);
  Object.assign(REC, { chunks: [], levels: [], started: Date.now(), pausedAt: 0, pausedMs: 0, cancel: false });
  REC.recorder.ondataavailable = (e) => e.data.size && REC.chunks.push(e.data);
  REC.recorder.onstop = onRecordingStopped;
  REC.recorder.start(1000);
  recUI("rec");
  REC.timer = setInterval(() => { const el = $("#recClock"); if (el) el.textContent = dur(recSeconds()); }, 250);
  REC.ctx = new AudioContext();
  const an = REC.ctx.createAnalyser();
  an.fftSize = 1024;
  REC.ctx.createMediaStreamSource(REC.stream).connect(an);
  const buf = new Float32Array(an.fftSize);
  let last = 0;
  const tick = (ts) => {
    if (ts - last > 45 && REC.recorder?.state === "recording") {
      an.getFloatTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) sum += v * v;
      REC.levels.push(Math.min(1, Math.sqrt(Math.sqrt(sum / buf.length)) * 1.6));
      drawLive(REC.levels);
      last = ts;
    }
    REC.raf = requestAnimationFrame(tick);
  };
  REC.raf = requestAnimationFrame(tick);
}
function togglePause() {
  const r = REC.recorder;
  if (!r) return;
  if (r.state === "recording") { r.pause(); REC.pausedAt = Date.now(); recUI("paused"); }
  else if (r.state === "paused") { r.resume(); REC.pausedMs += Date.now() - REC.pausedAt; REC.pausedAt = 0; recUI("rec"); }
}
function finishRecording() { if (REC.recorder && REC.recorder.state !== "inactive") REC.recorder.stop(); }
function cancelRecording() { REC.cancel = true; finishRecording(); }
function onRecordingStopped() {
  const seconds = recSeconds();
  clearInterval(REC.timer);
  cancelAnimationFrame(REC.raf);
  REC.stream?.getTracks().forEach((x) => x.stop());
  REC.ctx?.close();
  const r = REC.recorder;
  REC.recorder = REC.stream = REC.ctx = null;
  recUI("idle");
  drawLive([]);
  if (REC.cancel) { toast(t("Recording discarded.")); return; }
  const mime = r.mimeType || "audio/webm";
  const ext = mime.includes("ogg") ? "ogg" : mime.includes("mp4") ? "m4a" : "webm";
  const blob = new Blob(REC.chunks, { type: mime });
  if (blob.size < 2000) return toast(t("Nothing was recorded. Check the microphone."), true);
  setCapture({ kind: "mic", blob, ext, seconds });
}

async function submitCapture(when) {
  const c = S.capture;
  if (!c) return;
  const now = $("#goNow"), night = $("#goTonight");
  now.disabled = night.disabled = true;
  const label = when === "now" ? now : night, old = label.innerHTML;
  label.textContent = c.kind === "youtube" ? t("Downloading the video…") : t("Uploading…");
  const title = $("#capTitle").value.trim(), language = $("#capLang").value, summary = $("#capSummary").checked, review = $("#capReview").checked;
  const model = $("#capModel")?.value || "";
  try {
    let m;
    if (c.kind === "youtube") {
      m = await api.post("/api/recordings/youtube", { url: c.url, start: c.start, duration: c.duration, title, language, when, summary, model });
    } else {
      const fd = new FormData();
      if (c.kind === "mic") fd.append("file", c.blob, `voice-note.${c.ext}`);
      else fd.append("file", c.file, c.file.name);
      fd.append("source", c.kind === "mic" ? "mic" : "file");
      fd.append("title", title);
      fd.append("language", language);
      fd.append("when", when);
      fd.append("summary", summary ? "true" : "false");
      fd.append("model", model);
      m = await api.post("/api/recordings", fd, true);
    }
    if (review) await api.post(`/api/recordings/${m.id}/process`, { what: "review", when });
    S.capture = null;
    toast(when === "now" ? t("Transcribing. The text appears here as soon as it is ready.") : t("Added to tonight's queue. It will be ready after {t}.", { t: S.settings?.nightly || "22:00" }));
    await refresh(true);
    location.hash = `#/r/${m.id}`;
  } catch (e) {
    toast(e.message, true);
    now.disabled = night.disabled = false;
    label.innerHTML = old;
  }
}

/* ------------------------------------------------------------------ recording page */
let audio = null;
function stopAudio() {
  if (audio) { audio.pause(); audio = null; }
  window.drawWave = null;
}

async function showRecording(id) {
  S.view = "rec";
  S.editing = S.dirty = S.reviewing = S.comparing = false;
  try { S.rec = await api.get(`/api/recordings/${id}`); }
  catch (_) {
    S.rec = null;
    main.innerHTML = `<div class="empty"><h1>${esc(t("Recording not found"))}</h1><p>${esc(t("It may have been deleted."))}</p><a class="btn" href="#/">${esc(t("Back to recordings"))}</a></div>`;
    return;
  }
  renderRecording();
}

function metaChips(m) {
  const out = [`<span class="fact">${esc(dateTime(m.created))}</span>`];
  if (m.duration_s) out.push(`<span class="fact">${esc(dur(m.duration_s))}</span>`);
  out.push(`<span class="fact">${esc(SOURCE()[m.source] || m.source)}</span>`);
  out.push(`<span class="fact">${esc(m.language ? LANGNAME()[m.language] : MODE()[m.language_mode])}</span>`);
  if (m.engine || bothModels()) out.push(`<span class="fact" title="${esc(t("Speech model"))}">${esc(modelName(modelOf(m)))}</span>`);
  return out.join("") + statusChip(m) + provenance(m, true);
}

function renderRecording() {
  const { meta: m } = S.rec;
  main.innerHTML = `
  <article class="rec-view">
    <header class="rec-head">
      <div class="title-line" id="titleLine"></div>
      <div class="chips-line" id="metaLine">${metaChips(m)}</div>
    </header>
    <div class="rec-body">
      <section class="doc" aria-label="${esc(t("Transcript"))}"><div id="docBody"></div></section>
      <aside class="inspector" id="inspector" aria-label="${esc(t("Details"))}"></aside>
    </div>
    <div class="dock" id="dock">
      <div class="transport" role="group" aria-label="${esc(t("Playback"))}">
        <button class="tbtn" id="restart" aria-label="${esc(t("Restart from the beginning"))}" title="${esc(t("Restart"))} (Home)">${ICON.restart}</button>
        <button class="tbtn" id="back5" aria-label="${esc(t("Back 5 seconds"))}" title="${esc(t("Back 5 seconds"))} (←)">${ICON.back5}</button>
        <button class="play" id="playBtn" aria-label="${esc(t("Play"))}" title="${esc(t("Play or pause"))} (Space)">${ICON.play}</button>
        <button class="tbtn" id="fwd5" aria-label="${esc(t("Forward 5 seconds"))}" title="${esc(t("Forward 5 seconds"))} (→)">${ICON.fwd5}</button>
      </div>
      <div class="wave" id="wave" role="slider" tabindex="0" aria-label="${esc(t("Position"))}" aria-valuemin="0" aria-valuemax="${Math.round(m.duration_s || 0)}" aria-valuenow="0">
        <canvas id="waveCv"></canvas><div class="wave-hover" id="waveHover"><span id="waveTip"></span></div>
      </div>
      <span class="time" id="ptime">00:00 / ${esc(clock(m.duration_s || 0))}</span>
      <div class="speed-menu">
        <button class="speed-btn" id="speedBtn" aria-haspopup="listbox" aria-expanded="false" aria-label="${esc(t("Playback speed"))}" title="${esc(t("Speed"))} (Shift + &lt; &gt;)"><span id="speedVal">1×</span>${ICON.down}</button>
        <ul class="speed-list" id="speedList" role="listbox" aria-label="${esc(t("Playback speed"))}" tabindex="-1" hidden></ul>
      </div>
    </div>
  </article>
  <audio id="audio" preload="metadata" src="/api/recordings/${m.id}/audio"></audio>`;
  renderTitle();
  setupDock();
  renderDoc();
  renderInspector();
}

function renderTitle(editing = false) {
  const box = $("#titleLine");
  if (!box || !S.rec) return;
  const m = S.rec.meta;
  if (editing) {
    box.innerHTML = `<form class="title-edit" id="titleForm">
        <input id="titleInput" value="${esc(m.title)}" maxlength="120" aria-label="${esc(t("Recording name"))}">
        <button class="btn btn-primary" type="submit">${esc(t("Save"))}</button>
        <button class="btn btn-ghost" type="button" id="titleCancel">${esc(t("Cancel"))}</button></form>`;
    const input = $("#titleInput");
    input.focus();
    input.select();
    $("#titleForm").addEventListener("submit", async (e) => { e.preventDefault(); await saveTitle(m.id, input.value); renderTitle(); renderList(); });
    $("#titleCancel").addEventListener("click", () => renderTitle());
    input.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); renderTitle(); } });
    return;
  }
  box.innerHTML = `<h1 class="rec-h1"><button class="title-btn" id="titleBtn" title="${esc(t("Click to rename"))}">${esc(m.title)}</button></h1>
    <div class="title-actions">
      <button class="btn btn-ghost btn-sm" id="renameBtn" title="${esc(t("Rename"))} (F2)">${ICON.edit}<span>${esc(t("Rename"))}</span></button>
      <button class="btn btn-sm" id="dlBtn" aria-haspopup="menu">${ICON.dl}<span>${esc(t("Download"))}</span>${ICON.down}</button>
      <button class="icon-btn" id="moreBtn" aria-haspopup="menu" aria-label="${esc(t("More actions"))}" title="${esc(t("More actions"))}">${ICON.dots}</button>
    </div>`;
  $("#titleBtn").addEventListener("click", () => renderTitle(true));
  $("#renameBtn").addEventListener("click", () => renderTitle(true));
  const ready = m.status === "ready";
  $("#dlBtn").addEventListener("click", (e) => openMenu(e.currentTarget, [
    ...(ready ? [{ label: t("Transcript (.txt)"), icon: "dl", action: () => { location.href = `/api/recordings/${m.id}/download/txt`; } },
      { label: t("Subtitles (.srt)"), icon: "dl", action: () => { location.href = `/api/recordings/${m.id}/download/srt`; } },
      { label: t("Copy the text"), icon: "copy", action: copyText }] : []),
    ...(m.summary?.status === "ready" ? [{ label: t("French summary (.md)"), icon: "dl", action: () => { location.href = `/api/recordings/${m.id}/download/summary`; } }] : []),
    { label: t("Audio file"), icon: "dl", action: () => { const a = document.createElement("a"); a.href = `/api/recordings/${m.id}/audio`; a.download = ""; a.click(); } },
  ]));
  $("#moreBtn").addEventListener("click", (e) => openMenu(e.currentTarget, [
    { label: t("Transcribe again…"), icon: "redo", action: transcribeAgain },
    { label: t("Export for fine-tuning"), icon: "pkg", action: () => exportDialog([m.id]) },
    "-",
    { label: t("Delete"), icon: "trash", danger: true, action: () => deleteRec(m) },
  ]));
}

async function copyText() {
  await navigator.clipboard.writeText(S.rec.segments.map((s) => s.text).join("\n"));
  toast(t("Transcript copied."));
}

async function transcribeAgain() {
  const m = S.rec.meta;
  const warn = m.edits?.segments_changed ? t("The new transcript replaces the current one, including the corrections.") : t("The new transcript replaces the current one.");
  const v = await dialog(t("Transcribe again"), `<p class="dialog-text">${esc(warn)}</p>
    <label class="field"><span>${esc(t("Language"))}</span><select name="language">${Object.entries(MODE()).map(([k, x]) => `<option value="${k}" ${k === m.language_mode ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
    ${bothModels() ? modelSelect('name="model"', modelOf(m)) : ""}
    ${m.summary?.status === "ready" ? `<label class="switch"><input type="checkbox" name="summary_again" checked><span class="track"></span><span>${esc(t("Write the French summary again"))}</span></label>` : ""}
    <div class="seg-ctl" role="radiogroup" aria-label="${esc(t("When"))}"><label><input type="radio" name="when" value="now" checked><span>${esc(t("Now"))}</span></label><label><input type="radio" name="when" value="tonight"><span>${esc(t("Tonight"))}</span></label></div>`,
  t("Transcribe again"));
  if (!v) return;
  await api.post(`/api/recordings/${m.id}/process`, { what: "transcript", when: v.when || "now", language: v.language, summary_again: !!v.summary_again, model: v.model || null });
  toast(v.when === "tonight" ? t("Added to tonight's queue.") : t("Transcribing again."));
  await reloadRecording();
  refresh(true);
}

function renderDoc() {
  const body = $("#docBody");
  if (!body || !S.rec) return;
  const { meta: m, segments, dir } = S.rec;
  if (m.status !== "ready") { body.innerHTML = stateHTML(m); wireState(); return; }
  if (!segments.length) { body.innerHTML = `<div class="state-card"><h2>${esc(t("No speech found"))}</h2><p>${esc(t("The recording seems silent. Check the microphone or the file."))}</p></div>`; return; }
  if (S.comparing) return renderCompare();
  $(".rec-body")?.classList.remove("comparing");
  if (S.reviewing && segments.some((s) => s.diff)) return renderReview();
  S.reviewing = false;
  const pending = segments.filter((s) => s.diff).length;
  body.innerHTML = `
    ${pending ? `<div class="banner">${ICON.ai}<p>${esc(tn(pending, "The AI suggests a change on {n} line. Nothing changes until you accept.", "The AI suggests changes on {n} lines. Nothing changes until you accept."))}</p><button class="btn btn-primary btn-sm" id="openReview">${esc(t("Review"))}</button></div>` : ""}
    <div class="doc-tools">
      <p class="hint">${esc(tn(segments.length, "{n} line", "{n} lines"))}. ${esc(t("Select a time to listen from there."))}</p>
      <div class="row">${bothModels() ? `<button class="btn btn-sm" id="cmpBtn">${ICON.compare}<span>${esc(t("Compare Whisper and Cohere"))}</span></button>` : ""}
      <button class="btn btn-sm" id="editBtn">${ICON.edit}<span>${esc(t("Correct transcript"))}</span></button></div>
    </div>
    <div class="transcript" id="tr" dir="${dir}">${segments.map((s, i) => segRow(s, i)).join("")}</div>`;
  $("#editBtn").addEventListener("click", startEditing);
  $("#cmpBtn")?.addEventListener("click", openCompare);
  const ob = $("#openReview");
  if (ob) ob.addEventListener("click", () => { S.reviewing = true; renderDoc(); });
  $("#tr").addEventListener("click", seekFromClick);
}
function segRow(s, i) {
  const who = s.edited ? (s.human && s.by_ai ? "both" : s.by_ai ? "ai" : "person") : "";
  const label = { person: t("Edited by a person"), ai: t("AI fix accepted"), both: t("Edited by a person and the AI") }[who];
  const mark = who ? `<span class="who ${who}" title="${esc(label)}">${who === "ai" ? ICON.ai : ICON.person}<span class="sr-only">${esc(label)}</span></span>` : "";
  return `<div class="seg" data-i="${i}">
    <button class="t" data-seek="${s.start}" aria-label="${esc(t("Play from {t}", { t: clock(s.start) }))}">${clock(s.start)}${mark}</button>
    <p class="seg-text" dir="${s.dir}">${s.html}</p></div>`;
}
function seekFromClick(e) {
  const b = e.target.closest("[data-seek]");
  if (b && audio) { audio.currentTime = +b.dataset.seek + 0.01; audio.play(); }
}

function renderReview() {
  const { segments, dir } = S.rec, id = S.rec.meta.id;
  const items = segments.map((s, i) => ({ s, i })).filter(({ s }) => s.diff);
  const diffHTML = (ops) => ops.map(([op, x]) => op === "eq" ? `<span>${esc(x)}</span>` : op === "del" ? `<del>${esc(x)}</del>` : `<ins>${esc(x)}</ins>`).join(" ");
  $("#docBody").innerHTML = `
    <div class="review-head">
      <div><h2>${esc(t("AI suggestions"))}</h2><p class="hint"><del>${esc(t("Struck"))}</del> ${esc(t("words would be removed,"))} <ins>${esc(t("highlighted"))}</ins> ${esc(t("words added."))}</p></div>
      <div class="row"><button class="btn btn-sm" id="rejAll">${esc(t("Reject all"))}</button><button class="btn btn-sm" id="accAll">${esc(t("Accept all"))}</button><button class="btn btn-ghost btn-sm" id="revDone">${esc(t("Back to transcript"))}</button></div>
    </div>
    <div class="transcript review" dir="${dir}">${items.map(({ s, i }) => `
      <div class="seg rev" data-i="${i}">
        <button class="t" data-seek="${s.start}" aria-label="${esc(t("Play from {t}", { t: clock(s.start) }))}">${clock(s.start)}</button>
        <div><p class="seg-text diff" dir="${s.dir}">${diffHTML(s.diff)}</p>
          <div class="row rev-actions"><button class="btn btn-sm" data-act="accept" data-i="${i}">${ICON.check}<span>${esc(t("Accept"))}</span></button><button class="btn btn-ghost btn-sm" data-act="reject" data-i="${i}">${esc(t("Reject"))}</button></div></div>
      </div>`).join("")}</div>`;
  const act = async (index, action) => {
    S.rec = await api.post(`/api/recordings/${id}/review`, { index, action });
    if (!S.rec.segments.some((x) => x.diff)) { S.reviewing = false; toast(t("Review finished.")); }
    renderDoc(); renderInspector();
    $("#metaLine").innerHTML = metaChips(S.rec.meta);
    refresh(true);
  };
  $$("[data-act]").forEach((b) => b.addEventListener("click", () => act(+b.dataset.i, b.dataset.act)));
  $("#accAll").addEventListener("click", () => act(null, "accept"));
  $("#rejAll").addEventListener("click", () => act(null, "reject"));
  $("#revDone").addEventListener("click", () => { S.reviewing = false; renderDoc(); });
  $(".transcript.review").addEventListener("click", seekFromClick);
}

/* Whisper and Cohere side by side: rows in time, words that differ highlighted */
async function openCompare() {
  const m = S.rec.meta;
  S.comparing = true;
  if (!["ready", "queued", "processing"].includes(m.compare?.status)) await startCompare();
  else renderDoc();
}
async function startCompare() {
  try { S.rec.meta = await api.post(`/api/recordings/${S.rec.meta.id}/process`, { what: "compare", when: "now" }); }
  catch (e) { S.comparing = false; toast(e.message, true); }
  S.cmp = null;
  renderDoc();
  $("#metaLine").innerHTML = metaChips(S.rec.meta);
  refresh(true);
}
function closeCompare() {
  S.comparing = false;
  renderDoc();
}
async function renderCompare() {
  const body = $("#docBody"), m = S.rec.meta, c = m.compare || {};
  $(".rec-body")?.classList.add("comparing");
  const head = (sub) => `<div class="review-head"><div><h2>${esc(t("Whisper and Cohere side by side"))}</h2>${sub ? `<p class="hint">${esc(sub)}</p>` : ""}</div>
    <div class="row"><button class="btn btn-ghost btn-sm" id="cmpDone">${esc(t("Back to transcript"))}</button></div></div>`;
  const wire = () => $("#cmpDone")?.addEventListener("click", closeCompare);
  if (c.status === "queued" || c.status === "processing") {
    const p = Math.round((c.progress || 0) * 100), run = c.status === "processing";
    body.innerHTML = head("") + `<div class="state-card" aria-live="polite">${ICON.busy}
      <h2 id="cmpTitle">${esc(!run ? t("In line") : c.step ? t("{m} is transcribing", { m: modelName(c.step) }) : t("Preparing"))}</h2>
      <p id="cmpText">${esc(run ? t("{p} % done. Only the model that has not transcribed this recording yet runs.", { p }) : t("Another job is running. This one starts right after it."))}</p>
      <div class="meter"><i id="cmpMeter" style="width:${run ? p : 0}%"></i></div></div>`;
    return wire();
  }
  if (c.status === "failed") {
    body.innerHTML = head("") + `<div class="state-card fail">${ICON.fail}<h2>${esc(t("The comparison failed"))}</h2><p>${esc(c.error || "")}</p>
      <button class="btn btn-primary" id="cmpAgain">${esc(t("Try again"))}</button></div>`;
    wire();
    return $("#cmpAgain").addEventListener("click", startCompare);
  }
  const key = [m.id, c.created, m.engine, m.transcribed_at, m.language].join("|");
  if (!S.cmp || S.cmpKey !== key) {
    body.innerHTML = head("") + `<p class="hint">${esc(t("Loading…"))}</p>`;
    wire();
    try { S.cmp = await api.get(`/api/recordings/${m.id}/compare`); S.cmpKey = key; }
    catch (e) { return toast(e.message, true); }
    if (!S.comparing || S.rec?.meta.id !== m.id) return;
  }
  const d = S.cmp;
  if (!d.ready) {
    body.innerHTML = head("") + `<div class="state-card"><p>${esc(t("The comparison is out of date. Compare again to run the missing model."))}</p>
      <button class="btn btn-primary" id="cmpAgain">${esc(t("Compare again"))}</button></div>`;
    wire();
    return $("#cmpAgain").addEventListener("click", startCompare);
  }
  const card = (id) => {
    const r = d.runs[id], cur = d.current === id;
    const facts = [tn(r.words, "{n} word", "{n} words"), t("{p} % in Latin letters", { p: r.latin_pct })];
    if (r.processing_s) facts.push(t(r.device === "cuda" ? "{s} s on the graphics card" : "{s} s on the processor", { s: Math.round(r.processing_s) }));
    return `<div class="cmp-card${cur ? " is-cur" : ""}"><div class="cmp-name"><h3>${esc(modelName(id))}</h3>${cur ? `<span class="state ok">${ICON.ok}${esc(t("Current transcript"))}</span>` : ""}</div>
      <p class="hint">${esc(facts.join(" · "))}</p>${cur ? "" : `<button class="btn btn-sm" data-use="${id}">${esc(t("Use this transcript"))}</button>`}</div>`;
  };
  const cell = (x, label) => `<p class="seg-text cmp-cell" dir="${x.dir}" data-label="${label}">${x.html || '<span class="hint">—</span>'}</p>`;
  body.innerHTML = head(t("Words that differ are highlighted. The two agree on {p} % of the words.", { p: d.agreement })) + `
    <div class="cmp" id="cmp" dir="ltr">
      <div class="cmp-row cmp-top"><span></span>${card("whisper")}${card("cohere")}</div>
      ${d.rows.map((r, i) => `<div class="cmp-row" data-i="${i}">
        <button class="t" data-seek="${r.start}" aria-label="${esc(t("Play from {t}", { t: clock(r.start) }))}">${clock(r.start)}</button>
        ${cell(r.whisper, "Whisper")}${cell(r.cohere, "Cohere")}</div>`).join("")}
    </div>`;
  wire();
  $("#cmp").addEventListener("click", seekFromClick);
  $$("[data-use]").forEach((b) => b.addEventListener("click", async () => {
    const id = b.dataset.use;
    if (m.edits?.segments_changed && !(await confirmDlg(t("Use the {m} transcript", { m: modelName(id) }), t("Your corrections on the current transcript will be replaced."), t("Use it"), false))) return;
    try { S.rec = await api.post(`/api/recordings/${m.id}/use`, { model: id }); }
    catch (e) { return toast(e.message, true); }
    S.comparing = false;
    toast(t("Now using the {m} transcript.", { m: modelName(id) }));
    renderDoc(); renderInspector();
    $("#metaLine").innerHTML = metaChips(S.rec.meta);
    refresh(true);
  }));
}

function stateHTML(m) {
  const night = S.settings?.nightly || S.queue.nightly || "22:00";
  if (m.status === "waiting") return `<div class="state-card">${ICON.night}
      <h2>${esc(t("Waiting for tonight"))}</h2>
      <p>${esc(t("This recording will be transcribed tonight from {t}. You can already listen to it below.", { t: night }))}</p>
      <button class="btn btn-primary" data-act="now">${esc(t("Transcribe now"))}</button></div>`;
  if (m.status === "failed") return `<div class="state-card fail">${ICON.fail}
      <h2>${esc(t("The transcription failed"))}</h2><p>${esc(m.error || "")}</p>
      <button class="btn btn-primary" data-act="now">${esc(t("Try again"))}</button></div>`;
  const p = Math.round((m.progress || 0) * 100), running = m.status === "processing";
  return `<div class="state-card" aria-live="polite">${ICON.busy}
      <h2>${esc(running ? t("Transcribing") : t("In line"))}</h2>
      <p id="stateText">${esc(running ? t("{p} % done. The text appears here when it is finished.", { p }) : t("Another job is running. This one starts right after it."))}</p>
      <div class="meter"><i id="stateMeter" style="width:${running ? p : 0}%"></i></div></div>`;
}
function wireState() {
  const b = $('[data-act="now"]');
  if (b) b.addEventListener("click", async () => {
    b.disabled = true;
    await api.post(`/api/recordings/${S.rec.meta.id}/process`, { what: "transcript", when: "now" });
    toast(t("Transcribing now."));
    await reloadRecording();
    refresh(true);
  });
}

/* inspector: Summary | AI review | Details */
let inspectorTab = "summary";
function renderInspector() {
  const box = $("#inspector");
  if (!box || !S.rec) return;
  const { meta: m } = S.rec;
  const tabs = [["summary", t("Summary")], ["review", t("AI review")], ["details", t("Details")]];
  box.innerHTML = `<div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" aria-selected="${inspectorTab === k}" data-tab="${k}">${esc(l)}${k === "review" && m.review?.pending ? `<span class="n on">${m.review.pending}</span>` : ""}</button>`).join("")}</div>
    <div class="tab-body" role="tabpanel">${{ summary: summaryTab, review: reviewTab, details: detailsTab }[inspectorTab](m)}</div>`;
  $$("[data-tab]", box).forEach((b) => b.addEventListener("click", () => { inspectorTab = b.dataset.tab; renderInspector(); }));
  wireInspector(m);
}
function summaryTab(m) {
  const st = m.summary?.status || "none", ready = m.status === "ready";
  if (st === "ready") return `<div class="summary-body">${markdown(S.rec.summary)}</div>
    <div class="row"><a class="btn btn-sm" href="/api/recordings/${m.id}/download/summary">${ICON.dl}<span>${esc(t("Download"))}</span></a><button class="btn btn-ghost btn-sm" data-sum="now">${esc(t("Write again"))}</button></div>`;
  if (st === "processing") return `<p>${esc(t("Writing the summary. About one minute per ten minutes of audio."))}</p><div class="meter indet"><i></i></div>`;
  if (st === "queued") return `<p>${esc(ready ? t("In line: it starts when the server is free.") : t("It will be written right after the transcription."))}</p>`;
  if (st === "waiting") return `<p>${esc(t("It will be written tonight from {t}.", { t: S.settings?.nightly || "22:00" }))}</p>${ready ? `<button class="btn btn-sm" data-sum="now">${esc(t("Write it now"))}</button>` : ""}`;
  if (st === "failed") return `<p>${esc(m.summary.error || t("The summary failed."))}</p><button class="btn btn-sm" data-sum="now">${esc(t("Try again"))}</button>`;
  return `<p>${esc(t("Summary, decisions and actions in French, written from the transcript."))}</p>
    <div class="row"><button class="btn btn-sm" data-sum="now" ${ready ? "" : "disabled"}>${esc(t("Write it now"))}</button><button class="btn btn-ghost btn-sm" data-sum="tonight">${esc(t("Tonight"))}</button></div>`;
}
function reviewTab(m) {
  const r = m.review || { status: "none" }, ready = m.status === "ready";
  if (r.status === "processing") return `<p>${esc(t("Reading the transcript: {p} %.", { p: Math.round((r.progress || 0) * 100) }))}</p><div class="meter"><i style="width:${Math.round((r.progress || 0) * 100)}%"></i></div>`;
  if (r.status === "queued") return `<p>${esc(ready ? t("In line: it starts when the server is free.") : t("It runs right after the transcription."))}</p>`;
  if (r.status === "waiting") return `<p>${esc(t("It will run tonight from {t}.", { t: S.settings?.nightly || "22:00" }))}</p>${ready ? `<button class="btn btn-sm" data-rev="now">${esc(t("Run it now"))}</button>` : ""}`;
  if (r.status === "failed") return `<p>${esc(r.error || t("The review failed."))}</p><button class="btn btn-sm" data-rev="now">${esc(t("Try again"))}</button>`;
  if (r.status === "ready" && r.pending) return `<p>${esc(tn(r.pending, "{n} suggestion waits for your decision.", "{n} suggestions wait for your decision."))}</p><button class="btn btn-primary btn-sm" data-rev="open">${esc(t("Review suggestions"))}</button>`;
  if (r.status === "ready") return `<p>${esc(r.found ? t("Done: {a} of {f} suggestions accepted.", { a: r.accepted || 0, f: r.found }) : t("Done: the AI found nothing to fix."))}</p><button class="btn btn-ghost btn-sm" data-rev="now">${esc(t("Review again"))}</button>`;
  return `<p>${esc(t("The AI reads the transcript and suggests fixes, mostly French words written in Arabic letters. You see every change and decide: nothing is applied without you."))}</p>
    <div class="row"><button class="btn btn-sm" data-rev="now" ${ready ? "" : "disabled"}>${esc(t("Review now"))}</button><button class="btn btn-ghost btn-sm" data-rev="tonight">${esc(t("Tonight"))}</button></div>`;
}
function detailsTab(m) {
  const e = m.edits || {};
  const rows = [
    [t("Lines"), e.lines ?? "—"],
    [t("Edited by a person"), e.human_lines || 0],
    [t("AI fixes accepted"), e.ai_lines || 0],
    [t("Last change"), e.edited_at ? dateTime(e.edited_at) : "—"],
    [t("Speech model"), m.engine ? `${modelName(modelOf(m))} (${m.engine})` : "—"],
    [t("Processed on"), m.device ? (m.device === "cuda" ? t("Graphics card") : t("Processor")) : "—"],
    [t("Processing time"), m.processing_s ? `${Math.round(m.processing_s)} s` : "—"],
  ];
  return `<dl class="kv">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
    <p class="hint">${esc(t("Corrections never overwrite the model's text: both are kept, with who changed each line."))}</p>
    ${m.status === "ready" ? `<button class="btn btn-sm" id="reapply">${esc(t("Apply glossary again"))}</button><p class="hint">${esc(t("Updates the lines nobody corrected with the latest glossary."))}</p>` : ""}`;
}
function wireInspector(m) {
  $$("[data-sum]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    await api.post(`/api/recordings/${m.id}/process`, { what: "summary", when: b.dataset.sum });
    toast(b.dataset.sum === "now" ? t("Writing the French summary.") : t("The summary will be written tonight."));
    await reloadRecording(); refresh(true);
  }));
  $$("[data-rev]").forEach((b) => b.addEventListener("click", async () => {
    if (b.dataset.rev === "open") { S.reviewing = true; renderDoc(); return; }
    b.disabled = true;
    await api.post(`/api/recordings/${m.id}/process`, { what: "review", when: b.dataset.rev });
    toast(b.dataset.rev === "now" ? t("AI review started. Nothing changes until you accept a suggestion.") : t("The AI review will run tonight."));
    await reloadRecording(); refresh(true);
  }));
  const re = $("#reapply");
  if (re) re.addEventListener("click", async () => {
    const r = await api.post(`/api/recordings/${m.id}/reapply-glossary`);
    S.rec = r;
    renderDoc(); renderInspector();
    toast(r.changed ? tn(r.changed, "Glossary applied: {n} line updated.", "Glossary applied: {n} lines updated.") : t("Glossary applied: no line changed."));
  });
}

async function reloadRecording() {
  if (!S.rec || !$("#docBody")) return;
  S.rec = await api.get(`/api/recordings/${S.rec.meta.id}`);
  renderDoc(); renderInspector();
  $("#metaLine").innerHTML = metaChips(S.rec.meta);
  if (!$("#titleForm")) renderTitle();
}
function liveUpdate(m) {
  const old = S.rec.meta;
  const key = (x) => [x.status, x.summary?.status, x.review?.status, x.review?.pending, x.title, x.compare?.status, x.compare?.step, x.engine].join("|");
  if (key(old) !== key(m)) { if (!S.editing) reloadRecording(); return; }
  if (m.status === "processing" && m.progress !== old.progress) {
    const p = Math.round((m.progress || 0) * 100);
    const meter = $("#stateMeter"), txt = $("#stateText");
    if (meter) meter.style.width = `${p}%`;
    if (txt) txt.textContent = t("{p} % done. The text appears here when it is finished.", { p });
    S.rec.meta = m;
    $("#metaLine").innerHTML = metaChips(m);
  }
  if (m.review?.status === "processing" && m.review.progress !== old.review?.progress) { S.rec.meta = m; if (inspectorTab === "review") renderInspector(); }
  if (m.compare?.status === "processing" && m.compare.progress !== old.compare?.progress) {
    const p = Math.round((m.compare.progress || 0) * 100), meter = $("#cmpMeter"), txt = $("#cmpText");
    if (meter) meter.style.width = `${p}%`;
    if (txt) txt.textContent = t("{p} % done. Only the model that has not transcribed this recording yet runs.", { p });
    S.rec.meta = m;
    $("#metaLine").innerHTML = metaChips(m);
  }
}

/* ------------------------------------------------------------------ the player dock with its waveform */
function setupDock() {
  audio = $("#audio");
  const m = S.rec.meta, btn = $("#playBtn"), cv = $("#waveCv"), wave = $("#wave"), time = $("#ptime");
  let total = m.duration_s || 0, peaks = [], lastEl = null, raf = 0;
  const draw = () => {
    if (!cv.isConnected) return;
    const dpr = window.devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight;
    if (!w || !h) return;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    const g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    const css = getComputedStyle(document.documentElement);
    const played = css.getPropertyValue("--accent").trim(), rest = css.getPropertyValue("--wave").trim();
    const step = 3, bars = Math.floor(w / step), pos = total && audio ? (audio.currentTime / total) * w : 0;
    for (let i = 0; i < bars; i++) {
      const v = peaks.length ? peaks[Math.floor((i / bars) * peaks.length)] : 0.12;
      const bh = Math.max(2, v * (h - 6));
      g.fillStyle = i * step < pos ? played : rest;
      g.fillRect(i * step, (h - bh) / 2, 2, bh);
    }
    if (pos > 0) { g.fillStyle = played; g.fillRect(Math.max(0, pos - 1), 2, 2, h - 4); }
  };
  window.drawWave = draw;
  fetch(`/api/recordings/${m.id}/peaks`).then((r) => (r.ok ? r.json() : null)).then((p) => { if (p) { peaks = p.peaks; total = total || p.duration; draw(); } }).catch(() => {});
  new ResizeObserver(draw).observe(cv);
  const show = () => {
    if (!audio) return;
    const now = audio.currentTime;
    time.textContent = `${clock(now)} / ${clock(total || audio.duration || 0)}`;
    wave.setAttribute("aria-valuenow", String(Math.round(now)));
    wave.setAttribute("aria-valuetext", clock(now));
    const cmp = S.comparing && $("#cmp") && S.cmp?.rows ? S.cmp.rows : null;
    const segs = cmp || S.rec?.segments || [];
    let idx = -1;
    if (!(audio.paused && now === 0)) for (let i = 0; i < segs.length; i++) { if (now >= segs[i].start - 0.05) idx = i; else break; }
    const el = idx >= 0 ? $(cmp ? `#cmp .cmp-row[data-i="${idx}"]` : `#tr .seg[data-i="${idx}"]`) : null;
    if (el !== lastEl) {
      $$(".seg.is-now, .cmp-row.is-now").forEach((e) => e.classList.remove("is-now"));
      if (el) { el.classList.add("is-now"); if (!audio.paused && !S.editing) el.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
      lastEl = el;
    }
    draw();
  };
  const loop = () => { show(); raf = requestAnimationFrame(loop); };
  audio.addEventListener("loadedmetadata", () => { if (isFinite(audio.duration)) total = audio.duration; show(); });
  audio.addEventListener("seeked", show);
  audio.addEventListener("play", () => { btn.innerHTML = ICON.pause; btn.setAttribute("aria-label", t("Pause")); cancelAnimationFrame(raf); raf = requestAnimationFrame(loop); });
  audio.addEventListener("pause", () => { btn.innerHTML = ICON.play; btn.setAttribute("aria-label", t("Play")); cancelAnimationFrame(raf); show(); });
  btn.addEventListener("click", () => (audio.paused ? audio.play() : audio.pause()));
  $("#back5").addEventListener("click", () => skip(-5));
  $("#fwd5").addEventListener("click", () => skip(5));
  $("#restart").addEventListener("click", () => { audio.currentTime = 0; audio.play(); });
  const at = (e) => { const r = wave.getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)); };
  let dragging = false;
  wave.addEventListener("pointerdown", (e) => { dragging = true; wave.setPointerCapture(e.pointerId); audio.currentTime = at(e) * total; show(); });
  wave.addEventListener("pointermove", (e) => {
    const x = at(e);
    $("#waveHover").style.left = `${x * 100}%`;
    $("#waveTip").textContent = clock(x * total);
    if (dragging) { audio.currentTime = x * total; show(); }
  });
  wave.addEventListener("pointerup", () => { dragging = false; });
  wave.addEventListener("keydown", (e) => { if (e.key === "End") { e.preventDefault(); audio.currentTime = Math.max(0, total - 0.1); } });
  setupSpeed();
}
function skip(sec) {
  if (!audio) return;
  const end = isFinite(audio.duration) ? audio.duration : S.rec.meta.duration_s || 0;
  audio.currentTime = Math.min(Math.max(0, audio.currentTime + sec), Math.max(0, end - 0.05));
}
const SPEEDS = [0.5, 0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
const numFmt = (v) => String(v).replace(".", lang() === "fr" ? "," : ".");
const speedLabel = (v) => (v === 1 ? t("1× Normal") : `${numFmt(v)}×`);
function setSpeed(v) {
  if (!audio) return;
  audio.playbackRate = v;
  audio.preservesPitch = true;
  localStorage.setItem("stt-speed", String(v));
  $("#speedVal").textContent = `${numFmt(v)}×`;
  $$("#speedList li").forEach((li) => li.setAttribute("aria-selected", String(+li.dataset.v === v)));
}
function setupSpeed() {
  const btn = $("#speedBtn"), list = $("#speedList");
  list.innerHTML = SPEEDS.map((v) => `<li role="option" data-v="${v}" tabindex="-1"><span class="tick">${ICON.check}</span>${esc(speedLabel(v))}</li>`).join("");
  const saved = +localStorage.getItem("stt-speed");
  setSpeed(SPEEDS.includes(saved) ? saved : 1);
  const open = (show) => {
    list.hidden = !show;
    btn.setAttribute("aria-expanded", String(show));
    if (show) (list.querySelector('[aria-selected="true"]') || list.firstElementChild).focus();
  };
  btn.addEventListener("click", () => open(list.hidden));
  list.addEventListener("click", (e) => { const li = e.target.closest("li"); if (li) { setSpeed(+li.dataset.v); open(false); btn.focus(); } });
  list.addEventListener("keydown", (e) => {
    const items = [...list.children], i = items.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); items[Math.min(items.length - 1, i + 1)].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); items[Math.max(0, i - 1)].focus(); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSpeed(+document.activeElement.dataset.v); open(false); btn.focus(); }
    else if (e.key === "Escape" || e.key === "Tab") { open(false); btn.focus(); }
  });
  document.addEventListener("mousedown", (e) => { if (!list.hidden && !e.target.closest(".speed-menu")) open(false); });
}
function nudgeSpeed(dir) {
  const cur = audio ? audio.playbackRate : 1;
  const i = SPEEDS.findIndex((v) => Math.abs(v - cur) < 0.001);
  const next = SPEEDS[Math.min(SPEEDS.length - 1, Math.max(0, (i < 0 ? 3 : i) + dir))];
  setSpeed(next);
  toast(t("Speed {s}", { s: speedLabel(next) }));
}

/* ------------------------------------------------------------------ correcting the transcript */
function startEditing() {
  S.editing = true;
  S.dirty = false;
  $$("#tr .seg").forEach((row) => {
    const s = S.rec.segments[+row.dataset.i];
    const ta = document.createElement("textarea");
    ta.value = s.text;
    ta.dir = s.dir;
    ta.rows = 1;
    ta.setAttribute("aria-label", t("Line at {t}", { t: clock(s.start) }));
    ta.addEventListener("input", () => { grow(ta); markDirty(); });
    $(".seg-text", row).replaceWith(ta);
    grow(ta);
  });
  $("#editBtn").remove();
  $("#docBody").insertAdjacentHTML("beforeend", `
    <div class="edit-bar"><span class="hint" id="editNote">${esc(t("Correct the lines, then save. The model's text is kept."))}</span>
      <button class="btn btn-ghost" id="discardEdit">${esc(t("Discard"))}</button>
      <button class="btn btn-primary" id="saveEdit">${esc(t("Save corrections"))}</button></div>`);
  $("#discardEdit").addEventListener("click", discardEditing);
  $("#saveEdit").addEventListener("click", saveEditing);
  const first = $("#tr textarea");
  if (first) first.focus();
}
function grow(ta) { ta.style.height = "auto"; ta.style.height = `${ta.scrollHeight + 2}px`; }
function markDirty() { if (!S.dirty) { S.dirty = true; const n = $("#editNote"); if (n) n.textContent = t("Unsaved corrections."); } }
async function discardEditing() {
  if (S.dirty && !(await confirmDlg(t("Discard your corrections?"), t("The changes made since the last save are lost."), t("Discard")))) return;
  S.editing = S.dirty = false;
  renderDoc();
}
async function saveEditing() {
  const texts = $$("#tr textarea").map((x) => x.value);
  const b = $("#saveEdit");
  b.disabled = true;
  try {
    S.rec = await api.put(`/api/recordings/${S.rec.meta.id}/transcript`, { texts });
    S.editing = S.dirty = false;
    renderDoc(); renderInspector();
    $("#metaLine").innerHTML = metaChips(S.rec.meta);
    toast(t("Corrections saved."));
    refresh(true);
  } catch (e) { toast(e.message, true); b.disabled = false; }
}

document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
    if (S.editing) { e.preventDefault(); saveEditing(); }
    else if (S.view === "glossary" && S.glossDirty) { e.preventDefault(); saveGlossary(); }
    return;
  }
  const tag = (e.target.tagName || "").toLowerCase();
  const typing = ["input", "textarea", "select"].includes(tag) || !!e.target.isContentEditable;
  if (typing || e.ctrlKey || e.metaKey || e.altKey || $("dialog[open]") || !$("#menu").hidden) return;
  if (e.key === "F2" && S.view === "rec" && S.rec) { e.preventDefault(); renderTitle(true); return; }
  if (!audio || S.view !== "rec") return;
  const inList = !!(e.target.closest && e.target.closest(".speed-list"));
  if (e.key === " " && !["button", "a"].includes(tag)) { e.preventDefault(); audio.paused ? audio.play() : audio.pause(); }
  else if (e.key === "ArrowLeft" && !inList) { e.preventDefault(); skip(-5); }
  else if (e.key === "ArrowRight" && !inList) { e.preventDefault(); skip(5); }
  else if (e.key === "Home") { e.preventDefault(); audio.currentTime = 0; }
  else if (e.key === ">") nudgeSpeed(1);
  else if (e.key === "<") nudgeSpeed(-1);
});

/* ------------------------------------------------------------------ summary markdown (small subset) */
function markdown(src) {
  const inline = (x) => esc(x).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  let html = "", list = false;
  for (const raw of (src || "").split(/\r?\n/)) {
    const line = raw.trim();
    const close = () => { if (list) { html += "</ul>"; list = false; } };
    if (/^#{1,6}\s/.test(line)) { close(); html += `<h4>${inline(line.replace(/^#+\s*/, ""))}</h4>`; }
    else if (/^[-*•]\s+/.test(line)) { if (!list) { html += "<ul>"; list = true; } html += `<li>${inline(line.replace(/^[-*•]\s+/, ""))}</li>`; }
    else if (!line) close();
    else { close(); html += `<p>${inline(line)}</p>`; }
  }
  return html + (list ? "</ul>" : "");
}

/* ------------------------------------------------------------------ glossary */
async function showGlossary() {
  S.view = "glossary";
  S.rec = null;
  const g = await api.get("/api/glossary");
  S.gloss = { terms: g.terms.map((x) => ({ ...x })), suggestions: g.suggestions, fresh: new Set() };
  S.glossDirty = false;
  main.innerHTML = `
  <section class="page">
    <header class="page-head">
      <h1>${esc(t("Glossary"))}</h1>
      <p class="lead">${esc(t("French terms your team uses. When the model writes one in Arabic letters, add the spelling it used: from the next transcription, the French term is written instead."))} ${esc(t("{n} everyday French spellings are also corrected automatically.", { n: g.automatic }))}</p>
    </header>
    <form class="add-term" id="addTerm">
      <label class="field"><span>${esc(t("French term"))}</span><input name="latin" placeholder="cahier des charges" required autocomplete="off"></label>
      <label class="field grow"><span>${esc(t("How the model writes it"))}</span><input name="arabic" dir="rtl" placeholder="كاييه دي شارج، كايي دو شارج" required autocomplete="off"></label>
      <button class="btn btn-soft" type="submit">${esc(t("Add term"))}</button>
      <p class="hint full">${esc(t("Separate several spellings with commas."))}</p>
    </form>
    <div id="suggestBox"></div>
    <div class="terms-head"><h2>${esc(t("Terms"))} <span class="count" id="termCount"></span></h2>
      <label class="search small"><span class="sr-only">${esc(t("Filter terms"))}</span><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/></svg><input type="search" id="termFilter" placeholder="${esc(t("Filter terms"))}"></label></div>
    <div class="terms" id="termRows"></div>
    <div class="sticky-actions"><span class="hint" id="glossNote">${esc(t("No changes."))}</span>
      <button class="btn btn-ghost" id="glossCancel">${esc(t("Cancel"))}</button>
      <button class="btn btn-primary" id="glossSave">${esc(t("Save glossary"))}</button></div>
  </section>`;
  $("#addTerm").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = e.target, latin = f.latin.value.trim();
    const arabic = f.arabic.value.split(/[,،\n]/).map((x) => x.trim()).filter(Boolean);
    if (!latin || !arabic.length) return;
    if (!arabic.every((a) => /[؀-ۿ]/.test(a))) return toast(t("The spellings must be in Arabic letters, as the model writes them."), true);
    addTerm(latin, arabic);
    f.reset();
    f.latin.focus();
  });
  $("#termFilter").addEventListener("input", renderTerms);
  $("#glossSave").addEventListener("click", saveGlossary);
  $("#glossCancel").addEventListener("click", () => { location.hash = S.back; });
  renderSuggestions();
  renderTerms();
}
function addTerm(latin, arabic) {
  const x = S.gloss.terms.find((y) => y.latin.toLowerCase() === latin.toLowerCase());
  if (x) arabic.forEach((a) => !x.arabic.includes(a) && x.arabic.push(a));
  else S.gloss.terms.unshift({ latin, arabic: [...arabic] });
  S.gloss.fresh.add(latin.toLowerCase());
  glossChanged();
  renderTerms();
}
function glossChanged() { S.glossDirty = true; $("#glossNote").textContent = t("Unsaved changes."); }
function renderTerms() {
  const q = ($("#termFilter")?.value || "").trim().toLowerCase();
  const rows = S.gloss.terms.map((x, i) => ({ x, i })).filter(({ x }) => !q || x.latin.toLowerCase().includes(q) || x.arabic.some((a) => a.includes(q)));
  $("#termCount").textContent = String(S.gloss.terms.length);
  $("#termRows").innerHTML = rows.map(({ x, i }) => `
    <div class="term${S.gloss.fresh.has(x.latin.toLowerCase()) ? " is-new" : ""}" data-i="${i}">
      <div class="term-fr">${esc(x.latin)}</div>
      <div class="chipset">${x.arabic.map((a, k) => `<span class="ar-chip">${esc(a)}<button type="button" data-rm="${k}" aria-label="${esc(t("Remove {s}", { s: a }))}">${ICON.x}</button></span>`).join("")}
        <input class="chip-add" placeholder="${esc(t("add a spelling"))}" aria-label="${esc(t("Add a spelling for {s}", { s: x.latin }))}"></div>
      <button class="icon-btn" data-del aria-label="${esc(t("Remove {s}", { s: x.latin }))}" title="${esc(t("Remove"))}">${ICON.trash}</button>
    </div>`).join("") || `<p class="hint">${esc(t("No term matches this filter."))}</p>`;
  $$("#termRows .term").forEach((row) => {
    const x = S.gloss.terms[+row.dataset.i];
    $$("[data-rm]", row).forEach((b) => b.addEventListener("click", () => {
      x.arabic.splice(+b.dataset.rm, 1);
      if (!x.arabic.length) S.gloss.terms.splice(+row.dataset.i, 1);
      glossChanged(); renderTerms();
    }));
    const add = $(".chip-add", row);
    add.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== ",") return;
      e.preventDefault();
      const v = add.value.trim();
      if (!v) return;
      if (!/[؀-ۿ]/.test(v)) return toast(t("Write the spelling in Arabic letters."), true);
      if (!x.arabic.includes(v)) x.arabic.push(v);
      glossChanged(); renderTerms();
      const again = $(`#termRows .term[data-i="${row.dataset.i}"] .chip-add`);
      if (again) again.focus();
    });
    $("[data-del]", row).addEventListener("click", () => { S.gloss.terms.splice(+row.dataset.i, 1); glossChanged(); renderTerms(); });
  });
}
function renderSuggestions() {
  const list = S.gloss.suggestions;
  if (!list.length) { $("#suggestBox").innerHTML = ""; return; }
  $("#suggestBox").innerHTML = `<section class="suggest"><h2>${esc(t("From your corrections"))}</h2>
    <p class="hint">${esc(t("French words the model wrote in Arabic letters and that someone corrected by hand."))}</p>
    ${list.map((s, i) => `<div class="suggest-row"><span class="ar" dir="rtl">${esc(s.arabic)}</span><span class="hint">${esc(t("to"))}</span><strong>${esc(s.latin)}</strong>
      <span class="hint grow">${esc(tn(s.count, "corrected once", "corrected {n} times"))}</span>
      <button class="btn btn-sm" data-take="${i}">${esc(t("Add to glossary"))}</button><button class="btn btn-ghost btn-sm" data-skip="${i}">${esc(t("Dismiss"))}</button></div>`).join("")}</section>`;
  $$("[data-take]").forEach((b) => b.addEventListener("click", () => {
    const s = list[+b.dataset.take];
    addTerm(s.latin, [s.arabic]);
    list.splice(+b.dataset.take, 1);
    renderSuggestions();
  }));
  $$("[data-skip]").forEach((b) => b.addEventListener("click", async () => {
    const s = list[+b.dataset.skip];
    await api.post("/api/glossary/dismiss", { arabic: s.arabic });
    list.splice(+b.dataset.skip, 1);
    renderSuggestions();
  }));
}
async function saveGlossary() {
  const b = $("#glossSave");
  if (b) b.disabled = true;
  try {
    const r = await api.put("/api/glossary", { terms: S.gloss.terms });
    S.glossDirty = false;
    toast(tn(r.saved, "Glossary saved: {n} term. The next transcriptions use it.", "Glossary saved: {n} terms. The next transcriptions use it."));
    location.hash = S.back;
  } catch (e) { toast(e.message, true); if (b) b.disabled = false; }
}

/* ------------------------------------------------------------------ settings */
async function showSettings() {
  S.view = "settings";
  S.rec = null;
  const st = await api.get("/api/settings");
  S.settings = st;
  const theme = themeChoice();
  const radio = (name, val, label, cur, dis = false) => `<label${dis ? ' class="is-off"' : ""}><input type="radio" name="${name}" value="${val}" ${cur === val ? "checked" : ""} ${dis ? "disabled" : ""}><span>${esc(label)}</span></label>`;
  main.innerHTML = `
  <section class="page settings">
    <header class="page-head"><h1>${esc(t("Settings"))}</h1></header>
    <form id="setForm">
      <section class="set-row"><div><h2>${esc(t("Language"))}</h2><p class="hint">${esc(t("The language of this page. Saved in this browser."))}</p></div>
        <div><div class="seg-ctl" role="radiogroup" aria-label="${esc(t("Language"))}">${radio("uilang", "en", "English", lang())}${radio("uilang", "fr", "Français", lang())}</div></div></section>
      <section class="set-row"><div><h2>${esc(t("Appearance"))}</h2><p class="hint">${esc(t("Saved in this browser."))}</p></div>
        <div><div class="seg-ctl" role="radiogroup" aria-label="${esc(t("Appearance"))}">${radio("theme", "light", t("Light"), theme)}${radio("theme", "dark", t("Dark"), theme)}${radio("theme", "system", t("Match system"), theme)}</div></div></section>
      <section class="set-row"><div><h2>${esc(t("Processing"))}</h2><p class="hint">${esc(t("Where transcriptions run. A graphics card is faster; the company server has none."))}</p></div>
        <div class="stack"><div class="seg-ctl" role="radiogroup" aria-label="${esc(t("Processing"))}">${radio("device", "auto", t("Automatic"), st.device)}${radio("device", "cpu", t("Processor"), st.device)}${radio("device", "cuda", t("Graphics card"), st.device, !st.gpu_available)}</div>
          <p class="hint">${esc(st.gpu_available ? t("A graphics card is available on this computer.") : t("No usable graphics card here: Automatic uses the processor."))} ${esc(t(st.device_now === "cuda" ? "Running now on the graphics card." : "Running now on the processor."))} ${esc(t("Summaries and AI reviews always use the processor."))}</p></div></section>
      <section class="set-row"><div><h2>${esc(t("Tonight's queue"))}</h2><p class="hint">${esc(t("Long meetings wait for the night, so the server stays fast during the day."))}</p></div>
        <div class="stack"><label class="field narrow"><span>${esc(t("Start time"))}</span><input type="time" name="nightly" value="${esc(st.nightly)}" required></label>
          <label class="switch"><input type="checkbox" name="summary_overnight" ${st.summary_overnight ? "checked" : ""}><span class="track"></span><span>${esc(t("Write a French summary by default"))}<small>${esc(t("Pre-ticks the summary option for new recordings."))}</small></span></label></div></section>
      <section class="set-row"><div><h2>${esc(t("Speech model"))}</h2><p class="hint">${esc(t("Which model transcribes new recordings. Each recording can use the other one, and the two can be compared."))}</p></div>
        <div class="stack"><div class="seg-ctl" role="radiogroup" aria-label="${esc(t("Speech model"))}">${(st.models || []).map((x) => radio("model", x.id, x.label, st.model, !x.available)).join("")}</div>
          <p class="hint">${esc(t("On the CAFE test Cohere gets fewer words wrong (39.5 % against 48.5 % for Whisper) and keeps more French words in Latin letters. Whisper is lighter for a server without a graphics card."))}</p>
          ${(st.models || []).filter((x) => !x.available).map((x) => `<p class="hint">${esc(x.label)}: ${esc(t(x.why || "Not available here"))}</p>`).join("")}</div></section>
      <section class="set-row"><div><h2>${esc(t("Transcription language"))}</h2><p class="hint">${esc(t("Default for new recordings. Each recording can use another one."))}</p></div>
        <label class="field medium"><span>${esc(t("Default"))}</span><select name="language">${Object.entries(MODE()).map(([k, v]) => `<option value="${k}" ${k === st.language ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></label></section>
      <section class="set-row"><div><h2>${esc(t("This server"))}</h2></div>
        <dl class="kv"><dt>${esc(t("Speech model"))}</dt><dd>${esc((st.models || []).filter((x) => x.available).map((x) => `${x.label} (${x.engine})`).join(", "))}</dd><dt>${esc(t("Recordings"))}</dt><dd>${st.recordings}</dd>
          <dt>${esc(t("Edited by a person"))}</dt><dd>${st.corrected}</dd><dt>${esc(t("Storage used"))}</dt><dd>${st.storage_mb >= 1000 ? (st.storage_mb / 1000).toFixed(1) + " GB" : st.storage_mb + " MB"}</dd></dl></section>
      <div class="sticky-actions"><span class="hint">${esc(t("Language and appearance apply at once."))}</span>
        <button type="button" class="btn btn-ghost" id="setCancel">${esc(t("Cancel"))}</button>
        <button type="submit" class="btn btn-primary">${esc(t("Save settings"))}</button></div>
    </form>
  </section>`;
  $$('input[name="theme"]').forEach((r) => r.addEventListener("change", () => { localStorage.setItem("stt-theme", r.value); applyTheme(r.value); }));
  $$('input[name="uilang"]').forEach((r) => r.addEventListener("change", () => setLang(r.value)));
  $("#setCancel").addEventListener("click", () => { location.hash = S.back; });
  $("#setForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target;
    try {
      const device = f.querySelector('input[name="device"]:checked')?.value || "auto";
      const model = f.querySelector('input[name="model"]:checked')?.value || "whisper";
      const saved = await api.put("/api/settings", { nightly: f.nightly.value, language: f.language.value, summary_overnight: f.summary_overnight.checked, device, model });
      S.settings = { ...S.settings, ...saved };
      toast(t("Settings saved."));
      refresh(true);
      location.hash = S.back;
    } catch (err) { toast(err.message, true); }
  });
}

/* ------------------------------------------------------------------ start */
(async function start() {
  applyStatic();
  applyTheme(themeChoice());
  try { S.settings = await api.get("/api/settings"); } catch (_) { S.settings = { nightly: "22:00", language: "auto", summary_overnight: true }; }
  await refresh(true);
  route();
})();
