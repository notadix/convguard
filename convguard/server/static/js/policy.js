import { h, mount, icon, reduceMotion } from "./util.js";
import { S, api, stateLabel } from "./store.js";
import { toast } from "./sheet.js";

let top = "⊥";
let selected = null;
let editing = false;
let draft = null;      // rows being edited
let checkTimer = 0;

const key = (r) => `${r.state}|${r.symbol}|${r.top ?? "⊥"}`;

export async function renderPolicy(root) {
  const spec = S.spec;
  const t = spec.tuple;
  const pushdown = spec.machine === "pushdown";
  const botCount = spec.actions.filter((a) => a.kind !== "event").length;
  const evCount = spec.actions.filter((a) => a.kind === "event").length;
  const entries = spec.rows.length;
  editing = false; draft = null; selected = null;

  const formal = h("div", { class: "formal", role: "figure", "aria-label": "Formal definition of the machine" },
    h("div", null, h("b", { text: pushdown ? "P = (Q, Σ, Γ, Z, δ, λ, q₀)" : "M = (Q, Σ, Γ, δ, λ, q₀)" })),
    h("div", { text: `Q  = { ${t.Q.join(", ")} }` }),
    h("div", { text: `Σ  = ${botCount} reply symbols ∪ ${evCount} trusted host events   |Σ| = ${t.Sigma.length}` }),
    h("div", { text: "Γ  = { ALLOW, BLOCK }" }),
    pushdown ? h("div", { text: `Z  = { ${t.stack.join(", ")} }   stack depth ≤ ${spec.max_depth}` }) : null,
    h("div", { text: `q₀ = ${t.q0}` }),
    h("div", { text: pushdown ? `δ, λ : Q × Σ × (Z ∪ {⊥}) → Q × Op, Γ     total: ${entries} of ${entries} entries defined`
                              : `δ : Q × Σ → Q,   λ : Q × Σ → Γ     total: ${entries} of ${entries} entries defined` }));

  const matrixHost = h("div");
  const detail = h("div", { class: "callout blue", "aria-live": "polite" });
  const verifyHost = h("div", { class: "card" });
  const barHost = h("div");
  const actionsHost = h("div", { class: "row" });

  const topSeg = pushdown ? h("div", { class: "seg", role: "group", "aria-label": "Top of stack" },
    ["⊥", ...t.stack].map((z) => h("button", { "aria-pressed": String(top === z), text: z === "⊥" ? "Empty stack ⊥" : `Top = ${z}`,
      onClick: () => { top = z; selected = null; renderMatrix(); showDetail(); [...topSeg.children].forEach((b, i) => b.setAttribute("aria-pressed", String(["⊥", ...t.stack][i] === z))); } }))) : null;

  const rowsNow = () => (editing && draft ? draft : spec.rows);
  const base = new Map(spec.rows.map((r) => [key(r), r]));

  function renderMatrix() {
    const rows = rowsNow().filter((r) => (pushdown ? r.top === top : true));
    const get = (state, sym) => rows.find((r) => r.state === state && r.symbol === sym);
    const groups = [
      ["Replies the model may produce", spec.actions.filter((a) => a.kind === "bot")],
      ["Fail-closed fallback", spec.actions.filter((a) => a.kind === "fallback")],
      ["Trusted host events", spec.actions.filter((a) => a.kind === "event")],
    ];
    const tb = h("tbody");
    for (const [name, list] of groups) {
      if (!list.length) continue;
      tb.append(h("tr", { class: "group" }, h("th", { colspan: String(spec.states.length + 1) }, h("span", { text: name }))));
      for (const a of list) {
        const tr = h("tr");
        tr.append(h("th", { scope: "row" }, h("div", { class: "sym" },
          h("span", { class: `risk ${a.kind === "event" ? "event" : a.risk}`, title: a.risk }),
          h("span", { text: a.label }))));
        for (const q of spec.states) {
          const r = get(q.id, a.id);
          const allow = r.verdict === "ALLOW";
          const moves = allow && (r.next !== q.id);
          const op = allow && r.op && r.op !== "none" ? r.op : "";
          const isSel = selected && selected.state === q.id && selected.symbol === a.id;
          const orig = base.get(key(r));
          const changed = editing && orig && (orig.verdict !== r.verdict || orig.next !== r.next);
          tr.append(h("td", null, h("button", {
            class: `cell ${allow ? "allow" : "block"} ${changed ? "changed" : ""}`, "aria-pressed": String(!!isSel),
            "aria-label": `${a.label} in ${q.label}: ${r.verdict}`,
            onClick: () => {
              selected = { state: q.id, symbol: a.id }; showDetail(); renderMatrix();
              // the editor sits under a table ~24 rows tall: bring it into view if the tap left it off-screen
              const r = detail.getBoundingClientRect();
              if (r.top < 0 || r.bottom > innerHeight - 90) detail.scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "nearest" });
            },
          }, h("span", { class: "d" }), allow ? "Allow" : "Block",
            moves ? h("small", { text: `→ ${stateLabel(r.next)}` }) : op ? h("small", { text: op }) : null)));
        }
        tb.append(tr);
      }
    }
    const table = h("table", { class: "matrix" },
      h("thead", null, h("tr", null, h("th", { scope: "col", text: "Reply or event" }),
        spec.states.map((q) => h("th", { scope: "col", text: q.label })))), tb);
    mount(matrixHost, h("div", { class: "matrix-wrap", tabindex: "0", "aria-label": "Transition table" }, table));
  }

  function currentRow() {
    if (!selected) return null;
    return rowsNow().find((r) => r.state === selected.state && r.symbol === selected.symbol && (pushdown ? r.top === top : true));
  }

  function showDetail() {
    const r = currentRow();
    if (!r) {
      detail.className = "callout blue";
      mount(detail, h("b", { text: editing ? "Select a cell to edit it" : "Select a cell" }),
        editing ? "Changes are verified against the invariants before they can be saved." : "See what the machine does there.");
      return;
    }
    const q = spec.states.find((s) => s.id === r.state);
    const a = spec.actions.find((x) => x.id === r.symbol);
    const allow = r.verdict === "ALLOW";
    const where = pushdown ? ` (${top === "⊥" ? "empty stack" : top + " on top"})` : "";
    detail.className = `callout ${allow ? "blue" : ""}`;
    if (!editing) {
      mount(detail, h("b", { text: `${a.label} in ${q.label}${where}` }),
        allow ? `Allowed${r.next !== q.id ? `, moves to ${stateLabel(r.next)}` : ""}${r.op && r.op !== "none" ? `, ${r.op}` : ""}.`
              : "Blocked. The reply is withheld and the stage does not change.");
      return;
    }
    const setVerdict = (v) => {
      r.verdict = v;
      if (v === "BLOCK") { r.next = r.state; r.op = "none"; }
      renderMatrix(); showDetail(); scheduleCheck();
    };
    const sel = h("select", { class: "field", "aria-label": "Next stage", disabled: allow ? null : true,
      onChange: (e) => { r.next = e.target.value; renderMatrix(); scheduleCheck(); } },
      spec.states.map((s) => h("option", { value: s.id, selected: s.id === r.next || null, text: s.label })));
    mount(detail, h("div", { class: "edit-panel" },
      h("b", { text: `${a.label} in ${q.label}${where}` }),
      h("div", { class: "row" },
        h("div", { class: "seg", role: "group", "aria-label": "Verdict" },
          h("button", { "aria-pressed": String(allow), text: "Allow", onClick: () => setVerdict("ALLOW") }),
          h("button", { "aria-pressed": String(!allow), text: "Block", onClick: () => setVerdict("BLOCK") })),
        allow ? h("span", { class: "row t-sub" }, "then go to", sel) : null),
      r.op && r.op !== "none" && allow ? h("span", { class: "t-sub", text: `Stack operation kept: ${r.op}` }) : null));
  }

  // ---- verification / editing -------------------------------------------------------------
  function renderVerify(v, label) {
    const failing = v.invariants.filter((i) => !i.holds).length;
    mount(verifyHost,
      h("div", { class: "card-head" },
        h("h2", { class: "t-title", text: label || "Verification" }),
        editing ? null : h("div", { class: "row" },
          h("button", { class: "btn", onClick: () => runVerify(false) }, icon("play"), "Verify policy"),
          h("button", { class: "btn", onClick: () => runVerify(true) }, icon("bug"), "Inject a bug"))),
      v.mutation ? h("div", { class: "callout" }, h("b", { text: "Planted bug" }), v.mutation.note) : null,
      h("div", { class: "facts" },
        fact(`${v.entries}/${v.entries}`, "table entries defined (total)"),
        fact(v.reachable_configs, "reachable configurations"),
        fact(v.unreachable_states.length || "0", "unreachable states"),
        v.minimisation ? fact(`${v.minimisation.before} → ${v.minimisation.after}`, "states after minimisation") : fact("n/a", "minimisation (stack machine)")),
      h("div", null, v.invariants.map((inv) => h("div", { class: "inv" },
        h("span", { class: `mark ${inv.holds ? "ok" : "no"}` }, icon(inv.holds ? "check" : "x")),
        h("div", null,
          h("p", null, h("b", { text: inv.id + "  " }), inv.text),
          inv.holds ? h("small", { text: "Holds in every reachable configuration." })
            : h("div", { class: "cex" },
                h("small", { class: "muted", text: "Shortest counterexample:" }),
                inv.counterexample.map((s, i) => h("div", { class: "step" },
                  h("span", { class: "muted", text: `${i + 1}.` }),
                  h("span", { class: "chip sym", text: s.symbol }),
                  h("span", { class: `chip ${s.verdict === "ALLOW" ? "allow" : "block"}`, text: s.verdict }),
                  h("span", { class: "muted", text: `→ ${stateLabel(s.state)}${s.stack.length ? " [" + s.stack.join(", ") + "]" : ""}` })))))))),
      failing && !editing ? h("p", { class: "t-sub", text: `${failing} invariant${failing > 1 ? "s" : ""} violated.` }) : null);
    return failing;
  }

  async function runVerify(mutate) {
    mount(verifyHost, h("div", { class: "skeleton", style: { height: "120px" } }));
    const v = await api(`/api/domains/${S.domainId}/verify?mutate=${mutate ? "true" : "false"}`);
    renderVerify(v);
  }

  function scheduleCheck() {
    clearTimeout(checkTimer);
    checkTimer = setTimeout(runCheck, 250);
  }

  async function runCheck() {
    let res;
    try {
      res = await api(`/api/domains/${S.domainId}/policy/check`, { method: "POST", body: { rows: draft } });
    } catch (e) { toast(e.message); return; }
    const failing = renderVerify(res, "Verification of your edits");
    const n = res.changed_cells;
    const ok = failing === 0;
    mount(barHost, h("div", { class: "edit-bar material" },
      h("span", { class: `chip ${ok ? "allow" : "block"}` }, icon(ok ? "check" : "x"),
        ok ? "All invariants hold" : `${failing} invariant${failing > 1 ? "s" : ""} violated`),
      h("span", { class: "t-sub", text: `${n} cell${n === 1 ? "" : "s"} changed` }),
      h("span", { class: "sp" }),
      h("button", { class: "btn", onClick: discard }, "Discard"),
      h("button", { class: "btn primary", disabled: !ok || n === 0 ? true : null, onClick: save }, "Save policy")));
  }

  async function save() {
    try {
      const res = await api(`/api/domains/${S.domainId}/policy`, { method: "PUT", body: { rows: draft } });
      S.spec = res.spec;
      toast("Policy saved. New conversations use it.");
      await renderPolicy(root);
    } catch (e) { toast(`Not saved: ${e.message}`); }
  }

  function discard() {
    editing = false; draft = null; selected = null;
    mount(barHost);
    syncActions(); renderMatrix(); showDetail(); runVerify(false);
  }

  function startEditing() {
    editing = true;
    draft = spec.rows.map((r) => ({ ...r }));
    selected = null;
    syncActions(); renderMatrix(); showDetail(); runCheck();
  }

  async function resetToBuiltIn() {
    try {
      const res = await api(`/api/domains/${S.domainId}/policy`, { method: "DELETE" });
      S.spec = res.spec;
      toast("Restored the built-in policy.");
      await renderPolicy(root);
    } catch (e) { toast(e.message); }
  }

  function syncActions() {
    // only admins change the policy everyone shares; others can still read and verify it
    mount(actionsHost,
      spec.customised ? h("span", { class: "chip info" }, "Customised") : null,
      !S.isAdmin ? h("span", { class: "chip", title: "Ask an admin to change the policy" }, icon("lock"), "Admins edit") : null,
      editing || !S.isAdmin ? null : h("button", { class: "btn", onClick: startEditing }, icon("edit"), "Edit policy"),
      !editing && S.isAdmin && spec.customised ? h("button", { class: "btn", onClick: resetToBuiltIn }, icon("reset"), "Use built-in") : null);
  }

  mount(root, h("div", { class: "page" },
    h("header", { class: "page-head" },
      h("div", { class: "t-eyebrow", text: "Policy" }),
      h("h1", { class: "t-large", text: spec.name }),
      h("p", { text: "One finite table, checked by a verifier over every reachable state." })),
    h("div", { class: "grid" },
      h("section", { class: "card" }, h("h2", { class: "t-title", text: "The machine" }), formal),
      h("section", { class: "card" },
        h("div", { class: "card-head" }, h("h2", { class: "t-title", text: "Transition table" }), actionsHost),
        topSeg,
        h("div", { class: "row t-sub" },
          h("span", { class: "row" }, h("span", { class: "risk safe" }), "safe"),
          h("span", { class: "row" }, h("span", { class: "risk sensitive" }), "sensitive"),
          h("span", { class: "row" }, h("span", { class: "risk critical" }), "critical"),
          h("span", { class: "row" }, h("span", { class: "risk forbidden" }), "forbidden"),
          h("span", { class: "row" }, h("span", { class: "risk event" }), "host event")),
        matrixHost, detail),
      verifyHost,
      barHost,
      h("section", { class: "callout" },
        h("b", { text: "Exact vs approximate" }),
        "This table is exact. Mapping free text to a symbol is not, so it runs outside the table and fails closed."))));
  syncActions();
  renderMatrix();
  showDetail();
  runVerify(false);
}

const fact = (n, label) => h("div", { class: "fact" }, h("b", { text: String(n) }), h("span", { text: label }));
