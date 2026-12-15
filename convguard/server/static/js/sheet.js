// Modal sheet (anchored to its trigger) and the draggable detent sheet used for
// the inspector on small screens. Drag is 1:1, release inherits velocity, the
// landing point is projected from momentum, and edges rubber-band.
import { Spring, h, icon, project, rubberband, reduceMotion } from "./util.js";

const layer = () => document.getElementById("layer");

export function openSheet({ title, body, origin, onClose, width }) {
  const L = layer();
  const scrim = h("div", { class: "scrim" });
  const sheet = h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": title });
  if (width) sheet.style.width = `min(${width}px, calc(100vw - 32px))`;
  const closeBtn = h("button", { class: "icon-btn", "aria-label": "Close", onClick: () => close() }, icon("x"));
  sheet.append(h("div", { class: "sheet-head" }, h("h2", { class: "t-title", text: title }), closeBtn), body);
  L.append(scrim, sheet);
  const mobile = matchMedia("(max-width: 760px)").matches;
  const prevFocus = document.activeElement;

  // Mobile: bottom sheet. Desktop: centred, scaling from where it was triggered.
  let y = new Spring(0, { response: 0.42, damping: 0.9 });
  if (mobile) {
    Object.assign(sheet.style, { left: "8px", right: "8px", top: "auto", bottom: "8px", width: "auto", transform: "none" });
    const H = () => sheet.getBoundingClientRect().height + 20;
    y.set(H());
    sheet.style.transform = `translateY(${y.value}px)`;
    y.onUpdate((v) => { sheet.style.transform = `translateY(${Math.max(v, 0)}px)`; });
    requestAnimationFrame(() => y.to(0, { response: 0.42, damping: 0.88 }));
    let startY = 0, startVal = 0, drag = false, hist = [];
    const head = sheet.querySelector(".sheet-head");
    head.style.touchAction = "none";
    head.addEventListener("pointerdown", (e) => { drag = true; startY = e.clientY; startVal = y.value; hist = [[e.timeStamp, e.clientY]]; head.setPointerCapture(e.pointerId); });
    head.addEventListener("pointermove", (e) => {
      if (!drag) return;
      hist.push([e.timeStamp, e.clientY]); hist = hist.slice(-6);
      const d = e.clientY - startY + startVal;
      y.set(d < 0 ? -rubberband(-d, 300) : d);
    });
    const end = (e) => {
      if (!drag) return; drag = false;
      const [t0, y0] = hist[0], [t1, y1] = hist[hist.length - 1];
      const v = t1 > t0 ? ((y1 - y0) / (t1 - t0)) * 1000 : 0;
      const projected = y.value + project(v);
      if (projected > H() * 0.45) close(v); else y.to(0, { velocity: v });
    };
    head.addEventListener("pointerup", end); head.addEventListener("pointercancel", end);
  } else {
    sheet.style.transform = "translate(-50%, -50%) scale(.94)";
    sheet.style.opacity = "0";
    if (origin && typeof origin.getBoundingClientRect === "function") {
      const r = origin.getBoundingClientRect();
      const s = sheet.getBoundingClientRect();
      sheet.style.transformOrigin = `${r.left + r.width / 2 - s.left}px ${r.top + r.height / 2 - s.top}px`;
    }
    const anim = (from, to, ms, ease) => sheet.animate(
      [{ transform: `translate(-50%, -50%) scale(${from})`, opacity: from === 1 ? 1 : 0 },
       { transform: `translate(-50%, -50%) scale(${to})`, opacity: to === 1 ? 1 : 0 }],
      { duration: reduceMotion() ? 1 : ms, easing: ease, fill: "forwards" });
    anim(0.94, 1, 420, "cubic-bezier(.2,.9,.25,1)");
    sheet._exit = () => anim(1, 0.96, 200, "cubic-bezier(.4,0,1,1)");
  }
  scrim.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 250, fill: "forwards" });

  let closed = false;
  function close(velocity = 0) {
    if (closed) return; closed = true;
    document.removeEventListener("keydown", onKey);
    scrim.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 200, fill: "forwards" });
    const done = () => {
      scrim.remove(); sheet.remove();
      prevFocus && prevFocus.focus && prevFocus.focus();
      onClose && onClose();
    };
    if (mobile) { y.to(sheet.getBoundingClientRect().height + 40, { velocity, response: 0.35, damping: 1 }); setTimeout(done, 320); }
    else { sheet._exit && sheet._exit(); setTimeout(done, 190); }
  }
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  scrim.addEventListener("pointerdown", () => close());
  setTimeout(() => { const f = sheet.querySelector("input,button:not(.icon-btn),textarea"); f && f.focus(); }, 80);
  return { close, sheet, shake: () => sheet.animate(
    [{ transform: sheet.style.transform }, { transform: `${sheet.style.transform} translateX(-10px)` },
     { transform: `${sheet.style.transform} translateX(9px)` }, { transform: `${sheet.style.transform} translateX(-5px)` },
     { transform: sheet.style.transform }], { duration: reduceMotion() ? 1 : 380, easing: "ease-out" }) };
}

export function toast(text, kind = "info") {
  const L = layer();
  const t = h("div", { class: `toast material`, role: "status" }, text);
  L.append(t);
  t.animate([{ opacity: 0, transform: "translate(-50%, 12px) scale(.96)" }, { opacity: 1, transform: "translate(-50%, 0) scale(1)" }],
    { duration: reduceMotion() ? 1 : 320, easing: "cubic-bezier(.2,.9,.25,1)", fill: "forwards" });
  setTimeout(() => {
    t.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 250, fill: "forwards" }).onfinish = () => t.remove();
  }, 2600);
}

// Detent sheet for the inspector on narrow viewports.
export function detentSheet(el, handles, { peek = 112, onChange } = {}) {
  const mq = matchMedia("(max-width: 960px)");
  const y = new Spring(0, { response: 0.42, damping: 0.86 });
  let detents = [0, 0, 0], idx = 1, drag = false, startY = 0, startVal = 0, hist = [];
  const measure = () => {
    const H = el.getBoundingClientRect().height || window.innerHeight * 0.92;
    // on phones the floating tab bar covers the bottom ~84px, so peek higher
    const lift = matchMedia("(max-width: 760px)").matches ? 92 : 0;
    detents = [0, H * 0.46, H - peek - lift];
  };
  const apply = (v) => { el.style.transform = mq.matches ? `translateY(${v}px)` : ""; };
  y.onUpdate(apply);
  const snap = (i, velocity) => {
    idx = i; onChange && onChange(i);
    // collapsed to its peek, the sheet shows its top (the current stage), not wherever it was scrolled
    if (i === detents.length - 1) el.scrollTo({ top: 0, behavior: reduceMotion() ? "auto" : "smooth" });
    y.to(detents[i], velocity != null ? { velocity } : {});
  };
  const enable = () => { measure(); if (mq.matches) { y.set(detents[idx === 1 ? 2 : idx]); idx = idx === 1 ? 2 : idx; } else { el.style.transform = ""; } };
  mq.addEventListener("change", enable);
  window.addEventListener("resize", () => { measure(); if (mq.matches) y.set(detents[idx]); });
  for (const hd of handles) {
    hd.style.touchAction = "none";
    hd.addEventListener("pointerdown", (e) => {
      if (!mq.matches) return;
      drag = true; startY = e.clientY; startVal = y.value; hist = [[e.timeStamp, e.clientY]];
      hd.setPointerCapture(e.pointerId);
    });
    hd.addEventListener("pointermove", (e) => {
      if (!drag) return;
      hist.push([e.timeStamp, e.clientY]); hist = hist.slice(-6);
      let d = startVal + (e.clientY - startY);
      const lo = detents[0], hi = detents[2];
      if (d < lo) d = lo - rubberband(lo - d, 400);
      else if (d > hi) d = hi + rubberband(d - hi, 400);
      y.set(d);
    });
    const end = () => {
      if (!drag) return; drag = false;
      const [t0, y0] = hist[0], [t1, y1] = hist[hist.length - 1];
      const v = t1 > t0 ? ((y1 - y0) / (t1 - t0)) * 1000 : 0;
      const landing = y.value + project(v);
      let best = 0;
      detents.forEach((d, i) => { if (Math.abs(d - landing) < Math.abs(detents[best] - landing)) best = i; });
      snap(best, v);
    };
    hd.addEventListener("pointerup", end);
    hd.addEventListener("pointercancel", end);
    hd.addEventListener("click", () => { if (mq.matches && Math.abs(y.value - startVal) < 3) snap(idx === 2 ? 1 : 2); });
  }
  requestAnimationFrame(() => { measure(); enable(); });
  return { snap, expand: () => { measure(); if (mq.matches) snap(1); }, enable };
}

// A small anchored menu. Items: {label, icon, onClick, danger, hint} or "-" for a divider.
export function openMenu(origin, items) {
  const L = layer();
  const scrim = h("div", { class: "scrim", style: { background: "transparent", opacity: "1" } });
  const menu = h("div", { class: "menu material", role: "menu" });
  const close = () => { scrim.remove(); menu.remove(); document.removeEventListener("keydown", onKey);
    origin && origin.focus && origin.focus(); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  items.forEach((it) => {
    if (it === "-") { menu.append(h("div", { class: "menu-sep", role: "separator" })); return; }
    menu.append(h("button", { class: `menu-item ${it.danger ? "danger" : ""}`, role: "menuitem",
      onClick: () => { close(); it.onClick && it.onClick(); } },
      it.icon ? icon(it.icon) : h("span", { style: { width: "18px" } }), h("span", { class: "lbl", text: it.label }),
      it.hint ? h("span", { class: "hint", text: it.hint }) : null));
  });
  L.append(scrim, menu);
  const r = origin.getBoundingClientRect();
  const w = 240;
  menu.style.width = w + "px";
  menu.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, r.right - w)) + "px";
  menu.style.top = Math.min(window.innerHeight - 20 - items.length * 40, r.bottom + 8) + "px";
  menu.style.transformOrigin = "top right";
  if (!reduceMotion()) menu.animate([{ opacity: 0, transform: "scale(.94)" }, { opacity: 1, transform: "none" }],
    { duration: 220, easing: "cubic-bezier(.2,.9,.25,1)" });
  scrim.addEventListener("pointerdown", close);
  document.addEventListener("keydown", onKey);
  const first = menu.querySelector("button");
  first && first.focus();
  return { close };
}
