// Sign-in screen and account management for the ConvGuard app itself.
// (The banking demo's one-time password is a different thing: the host's check on a bank customer.)
import { h, mount, icon, reduceMotion } from "./util.js";
import { S, api } from "./store.js";
import { openSheet, openMenu, toast } from "./sheet.js";

// ---- sign-in / create account ---------------------------------------------------------------
export function showAuth(onSignedIn, { reason } = {}) {
  document.querySelector(".auth")?.remove();
  const app = document.getElementById("app");
  app.hidden = true;
  let mode = "signin";
  const err = h("p", { class: "auth-err", role: "alert" });
  const user = h("input", { class: "field-input", id: "auth-user", name: "username", autocomplete: "username",
    autocapitalize: "none", spellcheck: "false", required: true, maxlength: "32" });
  const name = h("input", { class: "field-input", id: "auth-name", name: "name", autocomplete: "name", maxlength: "60" });
  const pass = h("input", { class: "field-input", id: "auth-pass", name: "password", type: "password", required: true, maxlength: "200" });
  const reveal = h("button", { type: "button", class: "reveal", "aria-label": "Show password", onClick: () => {
    const show = pass.type === "password";
    pass.type = show ? "text" : "password";
    reveal.setAttribute("aria-label", show ? "Hide password" : "Show password");
    reveal.replaceChildren(icon(show ? "eyeOff" : "eye"));
  } }, icon("eye"));
  const hint = h("small", { class: "t-sub", text: "At least 8 characters." });
  const submit = h("button", { class: "btn primary auth-go", type: "submit" });
  const nameRow = h("label", { class: "auth-field" }, h("span", { text: "Your name" }), name);
  const field = (label, input, extra) => h("label", { class: "auth-field" }, h("span", { text: label }), input, extra || null);
  const seg = h("div", { class: "seg seg-full", role: "tablist", "aria-label": "Sign in or create an account" });
  const paint = () => {
    mount(seg,
      h("button", { type: "button", role: "tab", "aria-selected": String(mode === "signin"), onClick: () => { mode = "signin"; paint(); } }, "Sign in"),
      h("button", { type: "button", role: "tab", "aria-selected": String(mode === "signup"), onClick: () => { mode = "signup"; paint(); } }, "Create account"));
    nameRow.hidden = mode !== "signup";
    hint.hidden = mode !== "signup";
    pass.autocomplete = mode === "signup" ? "new-password" : "current-password";
    submit.textContent = mode === "signup" ? "Create account" : "Sign in";
    err.textContent = "";
  };
  const form = h("form", { class: "auth-card material", novalidate: true },
    h("div", { class: "auth-brand" }, h("span", { class: "brand-mark", "aria-hidden": "true" }), h("span", { class: "brand-name", text: "ConvGuard" })),
    h("h1", { class: "auth-title", text: "A verified firewall for chatbots" }),
    h("p", { class: "t-sub auth-lede", text: reason || "Sign in to keep your conversations private and in one place." }),
    seg, nameRow, field("Username", user), field("Password", h("span", { class: "pass-wrap" }, pass, reveal), hint), err, submit,
    h("p", { class: "t-sub auth-foot", text: "Passwords are stored as salted scrypt hashes. Sign-in uses a private, HttpOnly cookie." }));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    err.textContent = "";
    submit.disabled = true;
    try {
      const body = { username: user.value.trim(), password: pass.value };
      if (mode === "signup") body.name = name.value.trim();
      const res = await api(mode === "signup" ? "/api/auth/signup" : "/api/auth/login", { method: "POST", body });
      S.user = res.user;
      wrap.animate([{ opacity: 1 }, { opacity: 0 }], { duration: reduceMotion() ? 1 : 220, fill: "forwards" }).onfinish = () => wrap.remove();
      app.hidden = false;
      await onSignedIn(res.user);
    } catch (ex) {
      err.textContent = ex.message;
      if (!reduceMotion()) form.animate([{ transform: "translateX(0)" }, { transform: "translateX(-8px)" }, { transform: "translateX(6px)" }, { transform: "translateX(0)" }], { duration: 320 });
      pass.select();
    } finally { submit.disabled = false; }
  });
  const wrap = h("div", { class: "auth" }, form);
  document.body.append(wrap);
  paint();
  if (!reduceMotion()) form.animate([{ opacity: 0, transform: "translateY(12px) scale(.98)" }, { opacity: 1, transform: "none" }], { duration: 420, easing: "cubic-bezier(.2,.9,.25,1)" });
  setTimeout(() => user.focus(), 60);
}

// ---- the account chip in the sidebar and its menu --------------------------------------------
const initials = (n) => (n || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");

export function accountChip() {
  if (!S.user) return null;
  return h("button", { class: "account-chip", "aria-label": `Account: ${S.user.name}`, onClick: (e) => openAccountMenu(e.currentTarget) },
    h("span", { class: "avatar", "aria-hidden": "true", text: initials(S.user.name) }),
    h("span", { class: "who" }, h("b", { text: S.user.name }),
      h("small", { text: `@${S.user.username}${S.user.role === "admin" ? " · Admin" : ""}` })));
}

function openAccountMenu(origin) {
  openMenu(origin, [
    { label: "Account settings", icon: "gear", onClick: () => openAccountSettings(origin) },
    { label: "Download my data", icon: "download", onClick: downloadData },
    "-",
    { label: "Sign out", icon: "out", onClick: () => signOut(false) },
  ]);
}

export async function signOut(everywhere) {
  try { await api(`/api/auth/logout${everywhere ? "?everywhere=true" : ""}`, { method: "POST" }); } catch { /* already out */ }
  location.reload();
}

async function downloadData() {
  try {
    const res = await fetch("/api/auth/export");
    if (!res.ok) throw new Error(res.statusText);
    const a = h("a", { href: URL.createObjectURL(await res.blob()), download: `convguard-${S.user.username}.json` });
    document.body.append(a); a.click(); a.remove();
    toast("Your data was downloaded.");
  } catch (e) { toast(`Download failed: ${e.message}`); }
}

export function openAccountSettings(origin) {
  const msg = (el, text, ok) => { el.textContent = text; el.style.color = ok ? "var(--green-text)" : "var(--red-text)"; };
  const nameIn = h("input", { class: "field-input", value: S.user.name, maxlength: "60", "aria-label": "Display name", autocomplete: "name" });
  const nameMsg = h("small", { class: "t-sub" });
  const saveName = h("button", { class: "btn", onClick: async () => {
    try { const r = await api("/api/auth/profile", { method: "PATCH", body: { name: nameIn.value } }); S.user = r.user;
      msg(nameMsg, "Saved. New banking conversations use this name.", true); window.dispatchEvent(new CustomEvent("cg:user")); }
    catch (e) { msg(nameMsg, e.message); }
  } }, "Save");
  const cur = h("input", { class: "field-input", type: "password", autocomplete: "current-password", "aria-label": "Current password", placeholder: "Current password" });
  const nw = h("input", { class: "field-input", type: "password", autocomplete: "new-password", "aria-label": "New password", placeholder: "New password (8+ characters)" });
  const pwMsg = h("small", { class: "t-sub" });
  const changePw = h("button", { class: "btn", onClick: async () => {
    try {
      const r = await api("/api/auth/password", { method: "POST", body: { current: cur.value, new: nw.value } });
      cur.value = nw.value = "";
      msg(pwMsg, r.signed_out_elsewhere ? `Password changed. Signed out on ${r.signed_out_elsewhere} other device(s).` : "Password changed.", true);
    } catch (e) { msg(pwMsg, e.message); }
  } }, "Change password");
  const delPw = h("input", { class: "field-input", type: "password", autocomplete: "current-password", "aria-label": "Password to confirm deletion", placeholder: "Password" });
  const delMsg = h("small", { class: "t-sub" });
  const del = h("button", { class: "btn danger", onClick: async () => {
    if (!delPw.value) { msg(delMsg, "Enter your password to confirm."); return; }
    try { await api("/api/auth/delete", { method: "POST", body: { password: delPw.value } }); location.reload(); }
    catch (e) { msg(delMsg, e.message); }
  } }, "Delete account");
  const group = (title, ...kids) => h("section", { class: "acct-group" }, h("h3", { class: "t-eyebrow", text: title }), ...kids);
  const body = h("div", { class: "grid", style: { gap: "18px" } },
    h("div", { class: "acct-head" }, h("span", { class: "avatar lg", text: initials(S.user.name) }),
      h("div", null, h("b", { text: S.user.name }), h("div", { class: "t-sub", text: `@${S.user.username}${S.user.created ? ` · since ${new Date(S.user.created * 1000).toLocaleDateString()}` : ""}` }))),
    group("Profile", h("div", { class: "row" }, nameIn, saveName), nameMsg),
    group("Password", cur, nw, h("div", { class: "row" }, changePw), pwMsg),
    group("Devices", h("div", { class: "row" }, h("button", { class: "btn", onClick: () => signOut(true) }, icon("out"), "Sign out everywhere"))),
    group("Your data", h("p", { class: "t-sub", text: "Download every conversation and piece of feedback as JSON." }),
      h("div", { class: "row" }, h("button", { class: "btn", onClick: downloadData }, icon("download"), "Download my data"))),
    group("Delete account", h("p", { class: "t-sub", text: "Removes your account, conversations, audit logs and feedback. This can't be undone." }),
      delPw, h("div", { class: "row" }, del), delMsg));
  openSheet({ title: "Account", body, origin, width: 460 });
}
