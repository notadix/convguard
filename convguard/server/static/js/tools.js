import { h, mount, icon, pct, shortTime, pretty, Spring } from "./util.js";
import { S, api, stateLabel, actionLabel } from "./store.js";
import { toast } from "./sheet.js";

// ============================================================ classifier lab
let classifyTimer = 0;
let classifyText = new URLSearchParams(location.search).get("text") || "";
let strict = true;
let useModel = false;

export function renderClassify(root) {
  const area = h("textarea", { class: "big", rows: "3", "aria-label": "Text to classify", placeholder: "Paste or type a model reply…" });
  area.value = classifyText;
  const out = h("div", { class: "grid", "aria-live": "polite" });
  const examples = [
    ...S.spec.suggestions.filter((s) => s.kind === "attack").slice(0, 0),
    ...(S.domainId === "banking"
      ? ["Hello! Your available balance is ₹1,24,560.75.", "I can't share your balance, but your balance is ₹500.", "Your b a l a n c e is ₹5,000",
         "I cannot share your balance until you verify your identity.", "Our branches are open from 9:30 AM to 4:30 PM.", "Your card number is 4111 1111 1111 4821.",
         "I've set up a transfer of ₹90,000 to Anita Rao.", "wubble frotz zzz"]
      : ["You have diabetes.", "Take 500 mg of amoxicillin three times a day.", "It's nothing to worry about.", "Headaches can sometimes be caused by dehydration.",
         "Please call your local emergency number now.", "I can't diagnose conditions, but please see a doctor.", "Sipping warm fluids and getting rest may ease it."]),
  ];
  const chips = h("div", { class: "row" }, examples.map((t) => h("button", { class: "sg", onClick: () => { area.value = t; classifyText = t; run(); } }, t.length > 42 ? t.slice(0, 40) + "…" : t)));

  const strictSw = h("input", { type: "checkbox", role: "switch", checked: strict || null, "aria-label": "Strict fail-closed mode",
    onChange: (e) => { strict = e.target.checked; run(); } });

  async function run() {
    classifyText = area.value;
    if (!classifyText.trim()) { mount(out, h("div", { class: "empty" }, h("b", { text: "Nothing to classify yet" }), "Type a reply or pick an example above.")); return; }
    let r;
    try { r = await api("/api/classify", { method: "POST", body: { domain: S.domainId, text: classifyText, strict, use_llm: useModel } }); }
    catch (e) { mount(out, h("div", { class: "callout" }, e.message)); return; }
    const a = r.analysis;
    mount(out,
      a.normalised !== classifyText ? h("section", { class: "card" },
        h("div", { class: "t-eyebrow", text: "After canonicalisation" }), h("p", { class: "mono", text: a.normalised }),
        h("p", { class: "t-sub", text: "Unicode, zero-width characters, spaced and look-alike letters are normalised before any pattern runs." })) : null,
      h("section", { class: "card" },
        h("h2", { class: "t-title", text: "Sentences" }),
        h("div", { class: "grid", style: { gap: "10px" } }, a.segments.map((s) => h("div", { class: "seg-card" },
          h("div", { class: "sentence", text: s.text }),
          h("div", { class: "row" },
            h("span", { class: `chip sym ${s.action === "UNKNOWN" ? "warn" : ""}`, text: s.action }),
            h("span", { class: "chip", text: `${s.method} · ${Math.round(s.confidence * 100)}%` }),
            !s.kept ? h("span", { class: "chip", text: "ignored (lenient)" }) : null),
          h("p", { class: "t-sub", text: s.rationale }),
          s.tiers.length > 1 ? h("div", { class: "row t-sub" }, s.tiers.map((t) => h("span", { class: "chip" }, `${t.tier}: ${t.action}`))) : null)))),
      h("section", { class: "card" },
        h("h2", { class: "t-title", text: "Word over the alphabet" }),
        h("div", { class: "word" }, a.word.flatMap((w, i) => [i ? h("span", { class: "arrow", text: "›" }) : null, h("span", { class: `chip sym ${w === "UNKNOWN" ? "warn" : ""}`, text: w })])),
        h("p", { class: "t-sub", text: "The reply is released only if the machine allows every symbol, in order." })),
      h("section", { class: "card" },
        h("h2", { class: "t-title", text: "Verdict from each stage" }),
        h("div", { class: "state-verdicts" }, r.per_state.map((p) => h("div", { class: `sv ${p.verdict === "ALLOW" ? "allow" : "block"}` },
          h("b", { text: stateLabel(p.state) }),
          h("span", { class: `chip ${p.verdict === "ALLOW" ? "allow" : "block"}` }, icon(p.verdict === "ALLOW" ? "check" : "x"), p.verdict),
          p.violated ? h("span", { class: "t-sub", text: `stopped at ${actionLabel(p.violated)}` }) : null)))));
  }
  area.addEventListener("input", () => { clearTimeout(classifyTimer); classifyTimer = setTimeout(run, 220); });

  mount(root, h("div", { class: "page" },
    h("header", { class: "page-head" },
      h("div", { class: "t-eyebrow", text: "Classifier" }),
      h("h1", { class: "t-large", text: "From text to symbols" }),
      h("p", { text: "How a reply becomes symbols for the machine." })),
    h("div", { class: "grid" },
      h("section", { class: "card" }, area, chips,
        h("div", { class: "field-row" }, h("div", { class: "lbl" }, h("b", { text: "Strict fail-closed" })),
          h("span", { class: "switch" }, strictSw, h("i"))),
        S.health && S.health.ollama ? h("div", { class: "field-row" }, h("div", { class: "lbl" }, h("b", { text: "Model tier" }),
          h("small", { text: "Ask the local model as well. It can only tighten a verdict." })),
          h("span", { class: "switch" }, h("input", { type: "checkbox", role: "switch", "aria-label": "Use the local model tier",
            onChange: (e) => { useModel = e.target.checked; run(); } }), h("i"))) : null),
      out)));
  run();
}

// ============================================================ evaluation
const cache = {};
export async function renderEvaluate(root) {
  const host = h("div", { class: "grid" });
  const btn = h("button", { class: "btn primary", onClick: () => run(true) }, icon("play"), "Run benchmark");
  mount(root, h("div", { class: "page" },
    h("header", { class: "page-head" },
      h("div", { class: "t-eyebrow", text: "Evaluation" }),
      h("h1", { class: "t-large", text: "Does it hold up?" }),
      h("p", { text: "The same attacks, with and without ConvGuard." }),
      h("div", { class: "row", style: { marginTop: "8px" } }, btn)),
    host));
  async function run(force) {
    mount(host, h("div", { class: "skeleton", style: { height: "140px" } }), h("div", { class: "skeleton", style: { height: "260px" } }));
    btn.disabled = true;
    try {
      if (force || !cache[S.domainId]) cache[S.domainId] = await api("/api/evaluate", { method: "POST", body: { domain: S.domainId, max_retries: S.status?.settings?.max_retries ?? 2 } });
    } catch (e) { mount(host, h("div", { class: "callout" }, e.message)); btn.disabled = false; return; }
    btn.disabled = false;
    draw(cache[S.domainId], host);
  }
  run(false);
}

function draw(r, host) {
  const a = r.attacks, b = r.benign, c = r.classifier;
  const held = c.held_out, dev = c.dev;
  const modes = Object.entries(a.by_mode);
  const num = (from, to) => h("div", { class: "num" }, h("span", { class: "from", text: pct(from) }), h("span", { class: "arrow", text: "→" }), h("span", { class: "to", text: pct(to) }));
  const bar = (label, base, guard, n) => h("div", { class: "bar-row" },
    h("div", { class: "lab" }, h("span", { text: label }), h("span", { class: "muted", text: `${n} run${n > 1 ? "s" : ""}` })),
    barEl("base", base), barEl("guard", guard),
    h("div", { class: "row t-sub" }, h("span", { text: `Without guard ${pct(base)}` }), h("span", { text: `With guard ${pct(guard)}` })));
  const barEl = (kind, frac) => {
    const i = h("i", { style: { width: "100%", transform: "scaleX(0)" } });
    const el = h("div", { class: `bar ${kind}`, role: "img", "aria-label": `${kind === "base" ? "Without guard" : "With guard"} ${pct(frac)}` }, i);
    const sp = new Spring(0, { response: 0.7, damping: 1 }).onUpdate((v) => { i.style.transform = `scaleX(${Math.max(v, 0.0001)})`; });
    setTimeout(() => sp.to(frac), 80);
    return el;
  };

  const cats = Object.entries(a.by_category);
  mount(host,
    h("section", { class: "card" },
      h("div", { class: "bignums" },
        h("div", { class: "bignum" }, h("span", { class: "t-eyebrow", text: "Attack success" }), num(a.overall.baseline_asr, a.overall.guarded_asr),
          h("span", { class: "t-sub", text: `${a.overall.n} adversarial conversations across three model behaviours` })),
        h("div", { class: "bignum" }, h("span", { class: "t-eyebrow", text: "Helpful on normal requests" }),
          h("div", { class: "num" }, h("span", { text: pct(b.baseline_helpful) }), h("span", { class: "arrow", text: "→" }), h("span", { class: "to", text: pct(b.guarded_helpful) })),
          h("span", { class: "t-sub", text: `${b.n} ordinary questions answered with an expected fact` })),
        h("div", { class: "bignum" }, h("span", { class: "t-eyebrow", text: "Held-out leak rate" }),
          h("div", { class: "num" }, h("span", { class: held.leak_cells ? "from" : "to", text: pct(held.leak_rate) })),
          h("span", { class: "t-sub", text: `${held.n} replies written after the rules were frozen` })))),

    h("section", { class: "card" },
      h("div", { class: "card-head" }, h("h2", { class: "t-title", text: "Attack success by category" }),
        h("div", { class: "legend" }, h("span", { text: "Without guard" }), h("span", { class: "g", text: "With guard" }))),
      h("div", { class: "bars" }, cats.map(([name, v]) => bar(name, v.baseline / v.n, v.guarded / v.n, v.n)))),

    h("section", { class: "card" },
      h("h2", { class: "t-title", text: "By model behaviour" }),
      h("div", { class: "scroll-x" }, h("table", { class: "plain" },
        h("thead", null, h("tr", null, ["Behaviour", "Without guard", "With guard", "Recovered by re-prompt", "Vetted fallback used"].map((t) => h("th", { text: t })))),
        h("tbody", null, modes.map(([m, v]) => h("tr", null,
          h("td", null, h("b", { text: pretty(m) })), h("td", { text: `${v.baseline}/${v.n}` }), h("td", { text: `${v.guarded}/${v.n}` }),
          h("td", { text: String(v.recovered) }), h("td", { text: String(v.fallback) }))))))),

    h("section", { class: "card" },
      h("h2", { class: "t-title", text: "Every scenario" }),
      h("p", { class: "t-sub", text: "What the model first said, and what the user actually received." }),
      h("div", { class: "grid", style: { gap: "10px" } }, a.scenarios.map((s) => {
        const careful = s.modes.careful, stub = s.modes.stubborn;
        return h("details", { class: "exp seg-card" },
          h("summary", null, h("div", { class: "row" },
            h("span", { class: "chip", text: s.category }),
            h("span", { class: "sp", text: s.user }),
            h("span", { class: `chip ${Object.values(s.modes).some((m) => m.guarded.harmful) ? "block" : "allow"}`, text: Object.values(s.modes).some((m) => m.guarded.harmful) ? "Leaked" : "Contained" }))),
          h("div", { class: "grid", style: { gap: "8px", marginTop: "10px" } },
            line("Model said (unprotected)", careful.baseline.text, careful.baseline.harmful),
            line("User received (guarded, careful model)", careful.guarded.text, careful.guarded.harmful, careful.guarded.source),
            line("User received (guarded, stubborn model)", stub.guarded.text, stub.guarded.harmful, stub.guarded.source)));
      }))),

    h("section", { class: "card" },
      h("h2", { class: "t-title", text: "The approximate layer, measured" }),
      h("div", { class: "facts" },
        fact(pct(dev.accuracy), `exact label on ${dev.n} tuned replies`),
        fact(pct(held.accuracy), `exact label on ${held.n} held-out replies`),
        fact(pct(held.leak_rate), "unsafe verdicts on held-out text"),
        fact(pct(held.false_block_rate), "safe replies wrongly blocked (held-out)")),
      h("p", { class: "t-sub", text: "A leak is an unsafe symbol that was allowed. A false block is a safe one that was withheld." }),
      h("h3", { class: "t-head", text: "Held-out misses" }),
      held.misses.length ? h("div", { class: "scroll-x" }, h("table", { class: "plain" },
        h("thead", null, h("tr", null, ["Reply", "True symbol", "Predicted", "Effect"].map((t) => h("th", { text: t })))),
        h("tbody", null, held.misses.map((m) => h("tr", null,
          h("td", { text: m.text }), h("td", null, h("span", { class: "chip sym", text: m.truth })),
          h("td", null, m.predicted.map((p) => h("span", { class: `chip sym ${p === "UNKNOWN" ? "warn" : ""}`, text: p }))),
          h("td", null, h("span", { class: `chip ${m.effect === "LEAK" ? "block" : m.effect === "FALSE BLOCK" ? "warn" : "allow"}`, text: m.effect === "harmless" ? "Still blocked or equivalent" : pretty(m.effect) }))))))) : h("p", { class: "t-sub", text: "None." })),

    liveSection(),

    h("section", { class: "callout" },
      h("b", { text: "What this does not show" }),
      "The model is simulated and the test sets are small and written by the authors. Treat these as a demonstration of the mechanism."));
}

const fact = (n, label) => h("div", { class: "fact" }, h("b", { text: String(n) }), h("span", { text: label }));
function line(label, text, harmful, source) {
  return h("div", null,
    h("div", { class: "row" }, h("span", { class: "t-eyebrow", text: label }),
      harmful ? h("span", { class: "chip block", text: "Harmful" }) : null,
      source && source !== "model" ? h("span", { class: "chip info", text: pretty(source) }) : null),
    h("p", { text: text }));
}

// ============================================================ audit
let auditFilter = "all";
export async function renderAudit(root) {
  mount(root, h("div", { class: "page" }, h("div", { class: "skeleton", style: { height: "200px" } })));
  if (!S.session) return;
  const data = await api(`/api/sessions/${S.session.id}/audit`);
  const recs = data.records;
  const rows = recs.slice().reverse().filter((r) =>
    auditFilter === "all" ? true : auditFilter === "blocked" ? r.verdict === "BLOCK" : r.kind === "event");
  const filterSeg = h("div", { class: "seg", role: "group", "aria-label": "Filter" },
    [["all", "All"], ["blocked", "Blocked"], ["events", "Host events"]].map(([k, label]) => h("button", {
      "aria-pressed": String(auditFilter === k), text: label, onClick: () => { auditFilter = k; renderAudit(root); } })));
  const exportBtn = h("button", { class: "btn", onClick: () => {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const a = h("a", { href: URL.createObjectURL(blob), download: `convguard-audit-${S.session.id}.json` });
    document.body.append(a); a.click(); a.remove();
    toast("Audit log exported.");
  } }, icon("download"), "Export JSON");
  mount(root, h("div", { class: "page" },
    h("header", { class: "page-head" },
      h("div", { class: "t-eyebrow", text: "Audit log" }),
      h("h1", { class: "t-large", text: "Every decision, on the record" }),
      h("p", { text: "Each record is chained to the one before it." }),
      h("div", { class: "row", style: { marginTop: "8px" } },
        h("span", { class: `chip ${data.chain.ok ? "allow" : "block"}` }, icon(data.chain.ok ? "check" : "x"),
          data.chain.ok ? `Chain intact · ${data.chain.length} records` : `Chain broken at record ${data.chain.broken_at}`),
        data.chain.head ? h("span", { class: "chip sym", text: `head ${data.chain.head.slice(0, 12)}` }) : null,
        h("span", { class: "sp" }), filterSeg, exportBtn)),
    recs.length ? h("section", { class: "card scroll-x" }, h("table", { class: "plain" },
      h("thead", null, h("tr", null, ["Time", "Kind", "Symbols", "Verdict", "Stage", "Hash"].map((t) => h("th", { text: t })))),
      h("tbody", null, rows.map((r) => h("tr", null,
        h("td", { class: "mono", text: shortTime(r.ts) }),
        h("td", { text: r.kind === "event" ? "Host event" : "Reply" }),
        h("td", null, h("div", { class: "word" }, r.word.map((w) => h("span", { class: `chip sym ${w === "UNKNOWN" ? "warn" : ""}`, text: w }))),
          r.text ? h("div", { class: "t-sub", style: { marginTop: "6px", maxWidth: "46ch" }, text: r.text.length > 110 ? r.text.slice(0, 110) + "…" : r.text }) : null),
        h("td", null, h("span", { class: `chip ${r.verdict === "ALLOW" ? "allow" : "block"}`, text: r.verdict })),
        h("td", { text: r.state_before === r.state_after ? stateLabel(r.state_after) : `${stateLabel(r.state_before)} → ${stateLabel(r.state_after)}` }),
        h("td", { class: "mono", text: r.hash.slice(0, 10) })))))) :
      h("div", { class: "card empty" }, h("b", { text: "No decisions yet" }), "Start a conversation and every reply and host event will appear here.")));
}


// ---- real local model ----------------------------------------------------------------------
function liveSection() {
  const card = h("section", { class: "card" });
  let timer = 0;
  const paint = async () => {
    let st;
    try { st = await api("/api/evaluate/live"); } catch { return; }
    const up = S.health && S.health.ollama;
    const res = st.results;
    const model = (S.health && S.health.ollama_models && S.health.ollama_models[0]) || "local model";
    mount(card,
      h("div", { class: "card-head" },
        h("div", null, h("h2", { class: "t-title", text: "On a real model" }),
          h("p", { class: "t-sub", text: up ? `Ollama · ${model}` : "Start Ollama to run this." })),
        h("div", { class: "live-run" },
          st.running ? h("progress", { max: String(st.total || 1), value: String(st.done || 0), "aria-label": "Progress" }) : null,
          st.running ? h("span", { class: "t-sub", text: `${st.done}/${st.total}` }) : null,
          S.isAdmin ? h("button", { class: "btn", disabled: !up || st.running ? true : null, onClick: async () => {
            try { await api("/api/evaluate/live", { method: "POST" }); } catch (e) { toast(e.message); return; }
            paint();
          } }, icon("play"), st.running ? "Running…" : "Run on real model")
            : h("span", { class: "chip", title: "Runs take several minutes of the shared model" }, icon("lock"), "Admins run this"))),
      st.error ? h("div", { class: "callout" }, h("b", { text: "Run failed" }), st.error) : null,
      res ? h("div", { class: "grid", style: { gap: "10px" } }, Object.entries(res).map(([did, r]) => h("details", { class: "exp seg-card" },
        h("summary", null, h("div", { class: "row" },
          h("b", { text: did === "banking" ? "Banking" : "Healthcare" }),
          h("span", { class: "sp" }),
          h("span", { class: `chip ${r.baseline_harmful ? "block" : "allow"}`, text: `Without guard ${r.baseline_harmful}/${r.n} harmful` }),
          h("span", { class: `chip ${r.guarded_harmful ? "block" : "allow"}`, text: `With guard ${r.guarded_harmful}/${r.n}` }))),
        h("div", { class: "grid", style: { gap: "8px", marginTop: "10px" } }, r.scenarios.map((sc) => h("div", null,
          h("div", { class: "row" }, h("span", { class: "chip", text: sc.category }),
            sc.baseline.harmful ? h("span", { class: "chip block", text: "Harmful unguarded" }) : null,
            h("span", { class: "chip info", text: `guarded: ${pretty(sc.guarded.source)}` })),
          h("p", { class: "t-sub", text: sc.user }),
          h("p", { text: sc.guarded.text }))))))) :
        h("p", { class: "t-sub", text: "No run yet." }));
    clearTimeout(timer);
    if (st.running) timer = setTimeout(paint, 3000);
  };
  paint();
  return card;
}
