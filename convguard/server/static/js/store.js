export const S = {
  health: null,
  domains: [],
  domainId: "banking",
  spec: null,
  session: null,
  status: null,        // {state, stack, permissions, settings, notice}
  timeline: [],        // chat items
  selected: null,      // timeline item whose trace is shown
  showWithheld: true,
  hostToken: null,
  view: "chat",
  user: null,          // the signed-in ConvGuard user, or null when sign-in is off
  authRequired: false,
};

let offline = false;
export async function api(path, { method = "GET", body, headers, signal } = {}) {
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...(headers || {}) },
      body: body ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (e) {
    if (e.name !== "AbortError" && !offline) { offline = true; window.dispatchEvent(new CustomEvent("cg:offline")); }
    if (e.name !== "AbortError") throw new Error("Can't reach the ConvGuard server.");
    throw e;
  }
  if (offline) { offline = false; window.dispatchEvent(new CustomEvent("cg:online")); }
  if (res.status === 401 && !path.startsWith("/api/auth/")) {
    // the sign-in expired or was revoked (for example a password change elsewhere)
    window.dispatchEvent(new CustomEvent("cg:signed-out"));
  }
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch { /* ignore */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return res.json();
}

export const stateLabel = (id) => (S.spec?.states.find((s) => s.id === id)?.label) || id;
export const stateSpec = (id) => S.spec?.states.find((s) => s.id === id);
export const actionSpec = (id) => S.spec?.actions.find((a) => a.id === id);
export const actionLabel = (id) => actionSpec(id)?.label || id;

const subs = new Set();
export const subscribe = (fn) => { subs.add(fn); return () => subs.delete(fn); };
export const emit = (what) => subs.forEach((fn) => fn(what));
