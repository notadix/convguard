// Live automaton diagram. States sit on a wide canvas, edges carry small numbered
// badges (the legend under the diagram names them), and a halo glides between
// states on a spring. A blocked reply makes the halo strain and snap back.
import { Spring, reduceMotion } from "./util.js";

const NS = "http://www.w3.org/2000/svg";
const W = 440, H = 262, NW = 124, NH = 42, PAD_X = 72, PAD_Y = 34;
const el = (tag, attrs = {}, parent) => {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (parent) parent.append(n);
  return n;
};

export class Graph {
  constructor(container, spec) {
    this.spec = spec;
    this.nodes = {};
    this.edges = {};
    this.badges = {};
    this.container = container;
    this.legend = [];   // [{n, from, to, symbols}]
    this.anyOf = [];    // [{symbol, to, froms, all}]
    this.build();
  }

  center(state) {
    const s = this.spec.states.find((x) => x.id === state);
    return { x: PAD_X + (s.x / 100) * (W - 2 * PAD_X), y: PAD_Y + (s.y / 100) * (H - 2 * PAD_Y) };
  }

  build() {
    const { spec } = this;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, class: "graph", role: "img",
      "aria-label": `State machine for ${spec.name}` });
    const defs = el("defs", {}, svg);
    const m = el("marker", { id: "arrow", viewBox: "0 0 10 10", refX: "8.5", refY: "5", markerWidth: "7", markerHeight: "7", orient: "auto-start-reverse" }, defs);
    el("path", { d: "M1 1.5L9 5L1 8.5z" }, m);

    // aggregate state-changing allowed transitions
    const n = spec.states.length;
    const agg = new Map();
    for (const r of spec.rows) {
      if (r.verdict !== "ALLOW" || r.next === r.state) continue;
      const k = `${r.state}>${r.next}`;
      if (!agg.has(k)) agg.set(k, new Set());
      agg.get(k).add(r.symbol);
    }
    // a symbol that reaches the same state from many sources is a chip, not many edges
    const bySymbol = new Map();
    for (const [k, syms] of agg) {
      const [from, to] = k.split(">");
      for (const s of syms) {
        const key = `${s}>${to}`;
        if (!bySymbol.has(key)) bySymbol.set(key, new Set());
        bySymbol.get(key).add(from);
      }
    }
    const global = new Set();
    for (const [key, froms] of bySymbol) {
      if (froms.size >= 3 && froms.size >= n - 2) {
        const [sym, to] = key.split(">");
        this.anyOf.push({ symbol: sym, to, froms: [...froms], all: froms.size >= n - 1 });
        global.add(key);
      }
    }

    const pairs = [];
    for (const [k, syms] of agg) {
      const [from, to] = k.split(">");
      const keep = [...syms].filter((s) => !global.has(`${s}>${to}`));
      if (keep.length) pairs.push({ from, to, syms: keep });
    }
    const has = (a, b) => pairs.some((p) => p.from === a && p.to === b);

    const edgeLayer = el("g", {}, svg);
    const badgeLayer = el("g", {}, svg);
    pairs.forEach((p, i) => {
      const num = i + 1;
      const a = this.center(p.from), b = this.center(p.to);
      const bend = has(p.to, p.from) ? 38 : 0;
      const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1;
      const nx = -dy / len, ny = dx / len;
      const c = { x: (a.x + b.x) / 2 + nx * bend, y: (a.y + b.y) / 2 + ny * bend };
      const s = this.clip(a, c), e = this.clip(b, c);
      const path = el("path", { d: `M${s.x},${s.y} Q${c.x},${c.y} ${e.x},${e.y}`, class: "edge", "marker-end": "url(#arrow)" }, edgeLayer);
      this.edges[`${p.from}>${p.to}`] = path;
      const mid = { x: 0.25 * s.x + 0.5 * c.x + 0.25 * e.x, y: 0.25 * s.y + 0.5 * c.y + 0.25 * e.y };
      const g = el("g", { class: "badge", "data-n": String(num) }, badgeLayer);
      el("circle", { cx: mid.x, cy: mid.y, r: 10 }, g);
      const t = el("text", { x: mid.x, y: mid.y + 4, "text-anchor": "middle" }, g);
      t.textContent = String(num);
      this.badges[num] = { g, path };
      this.legend.push({ n: num, from: p.from, to: p.to, symbols: p.syms });
    });

    this.halo = el("rect", { class: "halo", rx: 15 }, svg);
    for (const s of spec.states) {
      const c = this.center(s.id);
      const g = el("g", { class: "node" }, svg);
      el("rect", { x: c.x - NW / 2, y: c.y - NH / 2, width: NW, height: NH, rx: 12 }, g);
      const t = el("text", { x: c.x, y: c.y + 4.5, "text-anchor": "middle" }, g);
      t.textContent = s.label;
      this.nodes[s.id] = g;
    }
    this.container.append(svg);
    this.svg = svg;

    this.hx = new Spring(0, { response: 0.5, damping: 1 });
    this.hy = new Spring(0, { response: 0.5, damping: 1 });
    this.shake = new Spring(0, { response: 0.22, damping: 0.32 });
    const draw = () => {
      this.halo.setAttribute("x", this.hx.value - NW / 2 - 5 + this.shake.value);
      this.halo.setAttribute("y", this.hy.value - NH / 2 - 5);
      this.halo.setAttribute("width", NW + 10);
      this.halo.setAttribute("height", NH + 10);
    };
    for (const s of [this.hx, this.hy, this.shake]) s.onUpdate(draw);
    this.current = null;
  }

  // clip a ray from a node centre toward point p to the node's border
  clip(center, p) {
    const dx = p.x - center.x, dy = p.y - center.y;
    const sx = dx ? (NW / 2 + 3) / Math.abs(dx) : Infinity;
    const sy = dy ? (NH / 2 + 3) / Math.abs(dy) : Infinity;
    const s = Math.min(sx, sy);
    return { x: center.x + dx * s, y: center.y + dy * s };
  }

  highlight(num, on) {
    const b = this.badges[num];
    if (!b) return;
    b.g.classList.toggle("hot", on);
    b.path.classList.toggle("flash", on);
  }

  setState(state, { blocked = false, instant = false } = {}) {
    const c = this.center(state);
    const prev = this.current;
    for (const [id, g] of Object.entries(this.nodes)) {
      g.classList.toggle("active", id === state);
      g.classList.toggle("locked", id === state && /LOCK|EMERGENCY/.test(state));
    }
    if (instant || prev === null) {
      this.hx.set(c.x); this.hy.set(c.y);
    } else if (prev !== state) {
      this.hx.to(c.x); this.hy.to(c.y);
      const edge = this.edges[`${prev}>${state}`];
      if (edge) { edge.classList.add("flash"); setTimeout(() => edge.classList.remove("flash"), 900); }
    }
    this.current = state;
    if (blocked) this.block();
  }

  block() {
    this.halo.classList.add("bad");
    setTimeout(() => this.halo.classList.remove("bad"), 650);
    if (reduceMotion()) return;
    this.shake.impulse(Math.random() > 0.5 ? 900 : -900);
  }
}
