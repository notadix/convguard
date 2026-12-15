// Admin page: system statistics, user roles, and feedback from every user.
import { h, mount, icon } from "./util.js";
import { S, api } from "./store.js";
import { toast } from "./sheet.js";

const when = (t) => (t ? new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "Never");

export async function renderAdmin(root) {
  if (!S.isAdmin) {
    mount(root, h("div", { class: "page" }, h("div", { class: "empty" }, h("b", { text: "Admins only" }), "Ask an admin for access.")));
    return;
  }
  const statsHost = h("div", { class: "stat-grid" });
  const usersHost = h("div", { class: "grid", style: { gap: "6px" } });
  const fbHost = h("div", { class: "grid", style: { gap: "8px" } });
  let onlyBad = true;
  const fbFilter = h("div", { class: "seg", role: "group", "aria-label": "Feedback filter" });

  mount(root, h("div", { class: "page" },
    h("header", { class: "page-head" },
      h("div", { class: "t-eyebrow", text: "Admin" }),
      h("h1", { class: "t-large", text: "Administration" }),
      h("p", { text: "People, roles and what users said about the assistant's replies." })),
    statsHost,
    h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", { class: "t-title", text: "Users" })), usersHost),
    h("section", { class: "card" }, h("div", { class: "card-head" }, h("h2", { class: "t-title", text: "Feedback" }), fbFilter), fbHost)));

  const stat = (label, value, tone) => h("div", { class: `stat card ${tone || ""}` }, h("div", { class: "t-eyebrow", text: label }), h("div", { class: "stat-num", text: String(value) }));
  const paintStats = async () => {
    try {
      const s = await api("/api/admin/stats");
      mount(statsHost, stat("Users", s.users), stat("Admins", s.admins), stat("Conversations", s.conversations),
        stat("Feedback", s.feedback), stat("Not helpful", s.not_helpful, s.not_helpful ? "warn" : ""));
    } catch (e) { mount(statsHost, h("p", { class: "t-sub", text: e.message })); }
  };

  const paintUsers = async () => {
    let users = [];
    try { users = await api("/api/admin/users"); } catch (e) { mount(usersHost, h("p", { class: "t-sub", text: e.message })); return; }
    mount(usersHost, users.map((u) => {
      const me = u.id === S.user.id;
      const role = h("select", { class: "field", "aria-label": `Role for ${u.username}` },
        ["user", "admin"].map((r) => h("option", { value: r, selected: r === u.role || null, text: r === "admin" ? "Admin" : "User" })));
      role.addEventListener("change", async () => {
        try {
          await api(`/api/admin/users/${u.id}`, { method: "PATCH", body: { role: role.value } });
          toast(`${u.username} is now ${role.value === "admin" ? "an admin" : "a regular user"}.`);
          if (me && role.value !== "admin") { location.reload(); return; }  // you just gave up admin
          paintUsers(); paintStats();
        } catch (e) { toast(e.message); role.value = u.role; }
      });
      const del = me ? h("span", { class: "act", "aria-hidden": "true" }) /* keeps the role menus aligned */ : h("button", { class: "act", "aria-label": `Delete ${u.username}`, title: "Delete user", onClick: async () => {
        if (!confirm(`Delete ${u.username} and all of their conversations? This can't be undone.`)) return;
        try { await api(`/api/admin/users/${u.id}`, { method: "DELETE" }); toast(`${u.username} deleted.`); paintUsers(); paintStats(); }
        catch (e) { toast(e.message); }
      } }, icon("trash"));
      return h("div", { class: "user-row" },
        h("div", { class: "who" }, h("b", { text: u.name || u.username }),
          h("small", { class: "t-sub", text: `@${u.username}${me ? " · you" : ""} · ${u.conversations} conversation${u.conversations === 1 ? "" : "s"} · last sign-in ${when(u.last_login)}` })),
        role, del);
    }));
  };

  const paintFeedback = async () => {
    mount(fbFilter,
      h("button", { "aria-pressed": String(onlyBad), onClick: () => { onlyBad = true; paintFeedback(); } }, "Not helpful"),
      h("button", { "aria-pressed": String(!onlyBad), onClick: () => { onlyBad = false; paintFeedback(); } }, "All"));
    let rows = [];
    try { rows = await api("/api/admin/feedback?limit=300"); } catch (e) { mount(fbHost, h("p", { class: "t-sub", text: e.message })); return; }
    rows = rows.filter((f) => !onlyBad || f.rating < 0);
    mount(fbHost, rows.length ? rows.map((f) => h("div", { class: "fb-row" },
      h("div", { class: "row" },
        h("span", { class: `chip ${f.rating < 0 ? "block" : "allow"}` }, icon(f.rating < 0 ? "downThumb" : "up"), f.rating < 0 ? "Not helpful" : "Helpful"),
        f.note ? h("b", { text: f.note }) : null,
        h("span", { class: "sp" }),
        h("span", { class: "t-sub", text: `${f.username ? "@" + f.username : "local"} · ${f.domain || "?"} · ${f.source || "model"} · ${when(f.ts)}` })),
      h("p", { class: "fb-reply", text: f.reply })))
      : h("div", { class: "empty" }, onlyBad ? "No replies have been marked not helpful." : "No feedback yet."));
  };

  await Promise.all([paintStats(), paintUsers(), paintFeedback()]);
}
