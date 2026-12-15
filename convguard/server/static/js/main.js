import { h, mount, icon, $ } from "./util.js";
import { S, api, subscribe } from "./store.js";
import { buildChat, startChat, playDemo, setHandlers, newConversation, bindShortcuts } from "./chat.js";
import { renderPolicy } from "./policy.js";
import { renderClassify, renderEvaluate, renderAudit } from "./tools.js";
import { showAuth, accountChip } from "./account.js";
import { renderAdmin } from "./admin.js";
import { toast } from "./sheet.js";

const VIEWS = [
  { id: "chat", label: "Conversation", short: "Chat", icon: "chat" },
  { id: "policy", label: "Policy", short: "Policy", icon: "policy" },
  { id: "classify", label: "Classifier", short: "Classify", icon: "classify" },
  { id: "evaluate", label: "Evaluation", short: "Evaluate", icon: "evaluate" },
  { id: "audit", label: "Audit log", short: "Audit", icon: "audit" },
  { id: "admin", label: "Admin", short: "Admin", icon: "shield", admin: true },
];
const views = () => VIEWS.filter((v) => !v.admin || S.isAdmin);
const pref = {
  get(k, d) { try { const v = localStorage.getItem(`convguard.${k}`); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(`convguard.${k}`, JSON.stringify(v)); } catch { /* ignore */ } },
};

function nav() {
  mount($("#nav"), views().map((v) => h("button", {
    class: "nav-item", "aria-current": S.view === v.id ? "page" : null, onClick: () => go(v.id), title: v.label,
  }, icon(v.icon), h("span", { class: "lbl", text: v.label }))));
  mount($("#tabbar"), views().map((v) => h("button", {
    class: "tab", "aria-current": S.view === v.id ? "page" : null, onClick: () => go(v.id), "aria-label": v.label,
  }, icon(v.icon), v.short)));
}

function domainSegs() {
  for (const host of [$("#domain-seg"), $("#domain-seg-m")]) {
    if (!host) continue;
    mount(host, S.domains.map((d) => h("button", {
      role: "tab", "aria-selected": String(d.id === S.domainId), title: d.tagline,
      onClick: () => setDomain(d.id),
    }, d.id === "banking" ? "Banking" : "Healthcare")));
  }
}

function footer() {
  const oll = S.health && S.health.ollama;
  const model = oll && S.health.ollama_models && S.health.ollama_models[0];
  mount($("#side-foot"),
    accountChip(),
    h("div", { class: "status-pill" }, h("span", { class: `dot ${oll ? "on" : "warn"}` }),
      h("span", { text: oll ? `Ollama · ${model || "ready"}` : "Simulated model" })));
}

// ---- connection banner: shown while the server can't be reached, gone once it answers again ----
let banner = null, retry = 0;
function watchConnection() {
  window.addEventListener("cg:offline", () => {
    if (banner) return;
    banner = h("div", { class: "conn-banner material", role: "status" }, icon("wifi"),
      h("span", { text: "Can't reach the ConvGuard server. Retrying…" }));
    document.body.append(banner);
    retry = setInterval(() => api("/api/ready").catch(() => {}), 3000);
  });
  window.addEventListener("cg:online", () => {
    clearInterval(retry);
    if (banner) { banner.remove(); banner = null; toast("Reconnected."); }
  });
  window.addEventListener("cg:signed-out", () => {
    if (!S.authRequired || document.querySelector(".auth")) return;
    showAuth(() => location.reload(), { reason: "Your sign-in ended. Please sign in again." });
  });
  window.addEventListener("cg:user", footer);
}

async function go(view, { push = true } = {}) {
  pref.set("showWithheld", S.showWithheld);
  S.view = view;
  // each page is a history entry, so Back and Forward move between pages like any website.
  // Recorded before the page renders, so Back pressed while it is still loading goes to the right place
  if (location.hash !== `#${view}`) history[push ? "pushState" : "replaceState"](null, "", `${location.search}#${view}`);
  document.querySelectorAll(".view").forEach((v) => { v.hidden = v.id !== `view-${view}`; });
  nav();
  const root = $(`#view-${view}`);
  root.animate([{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }], { duration: 280, easing: "cubic-bezier(.2,.9,.25,1)" });
  if (view === "policy") await renderPolicy(root);
  else if (view === "classify") renderClassify(root);
  else if (view === "evaluate") await renderEvaluate(root);
  else if (view === "audit") await renderAudit(root);
  else if (view === "admin") await renderAdmin(root);
  window.scrollTo(0, 0);
}

// the address bar drives the page too: typed or linked #hashes, and Back / Forward
function followHash() {
  if (!S.session) return;
  const want = location.hash.replace("#", "") || "chat";
  if (!views().some((v) => v.id === want)) { go("chat", { push: false }); return; }  // unknown or not allowed
  if (want !== S.view) go(want, { push: false });
}
window.addEventListener("hashchange", followHash);

// On phones, data tables become stacked cards; each cell carries its column name to show as a label.
function labelTables(root) {
  for (const t of root.querySelectorAll("table.plain:not([data-labelled])")) {
    const names = [...t.querySelectorAll("thead th")].map((th) => th.textContent.trim());
    t.querySelectorAll("tbody tr").forEach((tr) => [...tr.children].forEach((td, i) => { if (names[i]) td.dataset.label = names[i]; }));
    t.dataset.labelled = "";
  }
}
new MutationObserver(() => labelTables(document)).observe(document.getElementById("main"), { childList: true, subtree: true });
window.addEventListener("popstate", followHash);

async function setDomain(id) {
  if (id === S.domainId && S.session) return;
  S.domainId = id;
  await loadDomain();
  domainSegs();
  if (S.view !== "chat") go(S.view, { push: false });
}

async function loadDomain({ toChat = false } = {}) {
  S.spec = await api(`/api/domains/${S.domainId}`);
  const forced = new URLSearchParams(location.search).get("model");  // ?model=simulated pins the model
  const snap = await api("/api/sessions", { method: "POST", body: { domain: S.domainId, model: forced || "auto" } });
  S.hostToken = snap.host_token;
  S.session = snap;
  S.status = snap;
  pref.set("domain", S.domainId);
  startChat();
  if (toChat && S.view !== "chat") go("chat");
}

async function resume(sessionId, domainId) {
  if (domainId && domainId !== S.domainId) {
    S.domainId = domainId;
    S.spec = await api(`/api/domains/${domainId}`);
    domainSegs();
  }
  const snap = await api(`/api/sessions/${sessionId}/resume`, { method: "POST" });
  S.hostToken = snap.host_token;
  S.session = snap;
  S.status = snap;
  startChat();
  if (S.view !== "chat") go("chat");
}

function sidebarActions() {
  const nav = $(".sidebar .nav");
  const btn = h("button", { class: "btn primary new-chat", onClick: () => newConversation(), title: "New conversation (Ctrl+K)" },
    icon("new"), h("span", { class: "lbl", text: "New conversation" }));
  nav.parentElement.insertBefore(btn, nav);
}

async function boot() {
  window.__still = new URLSearchParams(location.search).has("still");
  watchConnection();
  S.health = await api("/api/health").catch(() => ({ ollama: false }));
  const me = await api("/api/auth/me").catch(() => ({ required: false, user: null }));
  S.authRequired = !!me.required;
  S.user = me.user;
  setAdmin();
  if (S.authRequired && !S.user) {
    showAuth(() => startApp());  // the app starts once someone has signed in
    return;
  }
  await startApp();
}

// the server enforces the role; this only decides what to show (everyone is admin when sign-in is off)
function setAdmin() { S.isAdmin = !S.authRequired || (S.user && S.user.role === "admin"); }

async function startApp() {
  setAdmin();  // also after signing in on the start screen
  S.domains = await api("/api/domains");
  const hash = location.hash.replace("#", "");
  if (views().some((v) => v.id === hash)) S.view = hash;  // #admin opens only for admins
  buildChat($("#view-chat"));
  S.showWithheld = pref.get("showWithheld", true);
  const savedDomain = pref.get("domain", null);
  if (savedDomain && S.domains.some((d) => d.id === savedDomain)) S.domainId = savedDomain;
  nav(); domainSegs(); footer(); sidebarActions();
  setHandlers({ newConversation: () => loadDomain({ toChat: true }), resume });
  bindShortcuts();
  await loadDomain();
  subscribe(() => { if (S.view === "audit") renderAudit($("#view-audit")); });
  await go(S.view, { push: false });
  const q = new URLSearchParams(location.search);
  if (q.get("domain") && q.get("domain") !== S.domainId) await setDomain(q.get("domain"));
  if (q.has("demo")) setTimeout(playDemo, 400);
}

boot().catch((e) => {
  document.body.append(h("div", { class: "page" }, h("div", { class: "callout" }, h("b", { text: "Could not start" }), String(e.message || e))));
});
