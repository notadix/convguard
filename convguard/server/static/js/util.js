// DOM helpers, icons and a small critically-damped spring integrator.

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === false || v == null) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  append(el, children);
  return el;
}
function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c == null || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
}
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
export function mount(el, ...children) { clear(el); append(el, children); return el; }

const P = {
  chat: '<path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.500v7a2.5 2.5 0 0 1-2.500 2.500H11l-4.500 3.500V16h0A2.500 2.500 0 0 1 4 13.500z"/>',
  policy: '<rect x="4" y="4" width="16" height="16" rx="3.500"/><path d="M4 9.500h16M4 14.500h16M9.500 4v16M14.500 4v16"/>',
  classify: '<path d="M4 7h9M4 12h6M4 17h5"/><circle cx="16.500" cy="14.500" r="3.500"/><path d="M19 17l2.500 2.500"/>',
  evaluate: '<path d="M5 20V11M12 20V5M19 20v-6"/>',
  audit: '<rect x="5" y="3.500" width="14" height="17" rx="3"/><path d="M9 8.500h6M9 12h6M9 15.500h3.500"/>',
  send: '<path d="M12 19V5M5.500 11.500L12 5l6.500 6.500"/>',
  check: '<path d="M5 12.500l4.500 4.500L19 7.500"/>',
  x: '<path d="M6.500 6.500l11 11M17.500 6.500l-11 11"/>',
  lock: '<rect x="5" y="10.500" width="14" height="9.500" rx="2.500"/><path d="M8.500 10.500V8a3.500 3.500 0 0 1 7 0v2.500"/>',
  key: '<circle cx="8.500" cy="14.500" r="3.500"/><path d="M11 12l8-8M16 7l2.500 2.500M14 9l2 2"/>',
  touch: '<path d="M7 11.500a5 5 0 0 1 10 0M5 9.500a7.500 7.500 0 0 1 14 0M9.500 20c-1-2-1.500-4-1.500-6.500a4 4 0 0 1 8 0c0 2 .5 4 1.500 5.500M12 12v3.500c0 1.500.5 3 1.500 4.500"/>',
  bolt: '<path d="M13 3L5 13.500h6L10 21l8-10.500h-6z"/>',
  gear: '<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="17" r="2"/>',
  reset: '<path d="M5 8.500A8 8 0 1 1 4.500 14M5 4v4.500h4.500"/>',
  alert: '<path d="M12 4l9 15.500H3z"/><path d="M12 10v4.500M12 17.500v.01"/>',
  clipboard: '<rect x="6" y="5" width="12" height="15.500" rx="2.500"/><path d="M9.500 5V4h5v1M9 11h6M9 15h4"/>',
  out: '<path d="M10 4.500H7A2.500 2.500 0 0 0 4.500 7v10A2.500 2.500 0 0 0 7 19.500h3M14 8l4 4-4 4M18 12H9.500"/>',
  shield: '<path d="M12 3.500l7 2.600v5.400c0 4.300-3 7.500-7 9-4-1.500-7-4.700-7-9V6.100z"/><path d="M9 12l2.200 2.200L15.500 10"/>',
  info: '<circle cx="12" cy="12" r="8.500"/><path d="M12 11v5M12 8v.01"/>',
  download: '<path d="M12 4v11M7.500 10.500L12 15l4.500-4.500M5 19.500h14"/>',
  play: '<path d="M8 5.500v13l10.500-6.500z"/>',
  eye: '<path d="M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12z"/><circle cx="12" cy="12" r="2.800"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  history: '<path d="M4.5 12a7.5 7.5 0 1 0 2.4-5.5M4.5 5v3.5H8M12 8v4.2l2.8 1.8"/>',
  new: '<path d="M12 5v14M5 12h14"/>',
  more: '<circle cx="5.500" cy="12" r="1.400"/><circle cx="12" cy="12" r="1.400"/><circle cx="18.500" cy="12" r="1.400"/>',
  copy: '<rect x="8.500" y="8.500" width="11" height="11" rx="2.500"/><path d="M15.500 8.500V7A2.500 2.500 0 0 0 13 4.500H7A2.500 2.500 0 0 0 4.500 7v6A2.500 2.500 0 0 0 7 15.500h1.500"/>',
  stop: '<rect x="7" y="7" width="10" height="10" rx="2.500"/>',
  trash: '<path d="M5 7h14M10 7V5h4v2M7 7l.8 12h8.400L17 7M10.500 11v5M13.500 11v5"/>',
  help: '<circle cx="12" cy="12" r="8.500"/><path d="M9.700 9.600a2.400 2.400 0 1 1 3.400 2.200c-.7.400-1.100.9-1.100 1.700M12 16.600v.01"/>',
  keyboard: '<rect x="3.500" y="6.500" width="17" height="11" rx="2.500"/><path d="M7 10h.01M10 10h.01M13 10h.01M16 10h.01M8 14h8"/>',
  edit: '<path d="M5 19l1-4L16.500 4.500a1.800 1.800 0 0 1 2.500 2.500L8.500 17.500z"/>',
  down: '<path d="M12 5v14M6 13l6 6 6-6"/>',
  eyeOff: '<path d="M3.500 3.500l17 17M10.300 6A10 10 0 0 1 12 5.500c6 0 9.500 6.500 9.500 6.500a17 17 0 0 1-3 3.700M6.400 7.300C3.900 9 2.500 12 2.500 12S6 18.500 12 18.500c1.600 0 3-.4 4.300-1.100M9.900 10a2.800 2.800 0 0 0 4 4"/>',
  mic: '<rect x="9" y="3.500" width="6" height="11" rx="3"/><path d="M5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v2.500"/>',
  speak: '<path d="M4.500 9.500h3l4.500-4v13l-4.500-4h-3z"/><path d="M15.500 9a4 4 0 0 1 0 6M18 6.500a7.500 7.500 0 0 1 0 11"/>',
  up: '<path d="M7.500 10.500v9H5a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1zM7.500 10.500l3.500-7a2.200 2.200 0 0 1 2.300 2.500l-.5 3.500h5.400a2 2 0 0 1 2 2.300l-1.100 6.500a2 2 0 0 1-2 1.700H7.500"/>',
  downThumb: '<path d="M7.500 13.500v-9H5a1 1 0 0 0-1 1v7a1 1 0 0 0 1 1zM7.500 13.500l3.500 7a2.200 2.200 0 0 0 2.300-2.500l-.5-3.500h5.400a2 2 0 0 0 2-2.300l-1.100-6.500a2 2 0 0 0-2-1.700H7.500"/>',
  pin: '<path d="M9 4h6l-1 5.500 3.500 3.500h-11L10 9.500zM12 13v7"/>',
  wifi: '<path d="M2.500 9a14 14 0 0 1 19 0M5.500 12.500a9.500 9.500 0 0 1 13 0M8.500 16a5 5 0 0 1 7 0M12 19.500v.01"/>',
  bug: '<rect x="8" y="8" width="8" height="11" rx="4"/><path d="M9.500 8a2.500 2.500 0 0 1 5 0M4 13h4M16 13h4M5 19l3-2.500M19 19l-3-2.500M5 7l3 2.500M19 7l-3 2.500"/>',
};
export function icon(name, cls = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.8");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  if (cls) svg.setAttribute("class", cls);
  svg.innerHTML = P[name] || "";
  return svg;
}

export const reduceMotion = () => window.__still === true || matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---- springs ---------------------------------------------------------------
// response (seconds) and damping ratio, as in Apple's two-parameter model.
const active = new Set();
let raf = 0, last = 0;
function tick(t) {
  const dt = Math.min((t - last) / 1000 || 0.016, 1 / 30);
  last = t;
  for (const s of [...active]) s._step(dt);
  raf = active.size ? requestAnimationFrame(tick) : 0;
}
export class Spring {
  constructor(value = 0, { response = 0.4, damping = 1 } = {}) {
    this.value = value; this.target = value; this.v = 0;
    this.response = response; this.damping = damping; this.cbs = [];
  }
  onUpdate(cb) { this.cbs.push(cb); return this; }
  set(value) { this.value = this.target = value; this.v = 0; active.delete(this); this._emit(); }
  to(target, { velocity, response, damping } = {}) {
    this.target = target;
    if (velocity != null) this.v = velocity;
    if (response != null) this.response = response;
    if (damping != null) this.damping = damping;
    if (reduceMotion()) { this.set(target); return this; }
    this._start();
    return this;
  }
  impulse(v) { this.v += v; if (!reduceMotion()) this._start(); }
  _start() {
    if (!active.has(this)) { active.add(this); if (!raf) { last = performance.now(); raf = requestAnimationFrame(tick); } }
  }
  _step(dt) {
    const w = (2 * Math.PI) / this.response;
    const steps = Math.ceil(dt / 0.004);
    const h2 = dt / steps;
    for (let i = 0; i < steps; i++) {
      const a = w * w * (this.target - this.value) - 2 * this.damping * w * this.v;
      this.v += a * h2;
      this.value += this.v * h2;
    }
    if (Math.abs(this.target - this.value) < 0.01 && Math.abs(this.v) < 0.05) {
      this.value = this.target; this.v = 0; active.delete(this);
    }
    this._emit();
  }
  _emit() { for (const cb of this.cbs) cb(this.value, this); }
}

// Apple's momentum projection: where would this flick come to rest?
export function project(velocity, deceleration = 0.998) {
  return (velocity / 1000) * deceleration / (1 - deceleration);
}
export function rubberband(over, dim, c = 0.55) {
  return (over * dim * c) / (dim + c * Math.abs(over));
}

// ---- safe Markdown --------------------------------------------------------------
// Models answer with **bold**, lists and `code`. This builds DOM nodes directly (never innerHTML),
// so a reply can format text but cannot inject markup, links or scripts.
function inline(text) {
  const frag = document.createDocumentFragment();
  const re = /(\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|\*[^*\s][^*\n]*\*|_[^_\s][^_\n]*_)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) frag.append(text.slice(last, m.index));
    const t = m[0];
    const tag = t.startsWith("**") || t.startsWith("__") ? "strong" : t.startsWith("`") ? "code" : "em";
    const cut = tag === "strong" ? 2 : 1;
    frag.append(h(tag, { text: t.slice(cut, -cut) }));
    last = m.index + t.length;
  }
  if (last < text.length) frag.append(text.slice(last));
  return frag;
}
export function markdown(text) {
  const frag = document.createDocumentFragment();
  const lines = String(text || "").replace(/\r/g, "").split("\n");
  let list = null, para = [];
  const flushPara = () => {
    if (!para.length) return;
    const p = h("p");
    para.forEach((l, i) => { if (i) p.append(h("br")); p.append(inline(l)); });
    frag.append(p); para = [];
  };
  for (const raw of lines) {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/), num = line.match(/^\s*(\d+)[.)]\s+(.*)$/);
    if (bullet || num) {
      flushPara();
      const kind = bullet ? "ul" : "ol";
      if (!list || list.tagName.toLowerCase() !== kind) { list = h(kind); frag.append(list); }
      list.append(h("li", null, inline(bullet ? bullet[1] : num[2])));
      continue;
    }
    list = null;
    if (!line.trim()) { flushPara(); continue; }
    para.push(line.replace(/^#{1,6}\s+/, ""));
  }
  flushPara();
  return frag;
}

// ---- small formatters ---------------------------------------------------------
export const pretty = (s) => s.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
export const pct = (n) => `${Math.round(n * 100)}%`;
export function shortTime(ts) {
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
