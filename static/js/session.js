// Never put account IDs, session credentials or form contents in browser storage.
import { get, post, setCsrf } from "./api.js";
import { migratePreferences } from "./preferences.js";
import { state } from "./state.js";
import { errorToast } from "./ui.js";

let channel;
let leaving = false;
let signingOut = false;
const SESSION_SIGNAL = "classbridge-session";

function signal(value) {
  try {
    if (channel) return channel.postMessage(value);
    // Older browsers without BroadcastChannel deliver storage events to other tabs.
    localStorage.setItem(SESSION_SIGNAL, value);
    localStorage.removeItem(SESSION_SIGNAL);
  } catch { /* Server-side session checks still apply if storage is blocked. */ }
}

// The standalone suggestion writer does not bind the main application session.
export function announceLogout() {
  if (channel) return signal("logout");
  try {
    const temporary = new BroadcastChannel(SESSION_SIGNAL);
    temporary.postMessage("logout");
    temporary.close();
  } catch { signal("logout"); }
}

function leave(reason) {
  if (leaving) return;
  leaving = true;
  // Hide private content (including open dialogs) even if navigation is slow.
  document.body.hidden = true;
  state.me = null;
  setCsrf("");
  channel?.close();
  const target = reason === "expired" ? location.href : "/";
  history.replaceState({ signedOut: reason }, "", target);
  location.reload();
}

export function bindSession(me) {
  migratePreferences(me);
  setCsrf(me.csrf_token, leave);
  // Use server time. A 30-day login is longer than a browser's maximum timeout.
  if (Number.isFinite(me.session_remaining_seconds)) {
    const deadline = Date.now() + me.session_remaining_seconds * 1000;
    const schedule = () => {
      const left = deadline - Date.now();
      if (left <= 0) leave("expired");
      else setTimeout(schedule, Math.min(left, 2_000_000_000));
    };
    schedule();
  }

  window.addEventListener("pagehide", e => {
    if (e.persisted) document.body.hidden = true;
  });
  window.addEventListener("pageshow", e => {
    if (e.persisted) location.reload();
  });
  // Other authenticated tabs can be open on a private note or a static page.
  // Only the server can validate the current cookie. Send no tokens over the channel.
  const receive = value => {
    if (value === "logout") leave("other-tab");
    if (value === "check" && !leaving) get("/api/me").catch(() => {});
  };
  try {
    channel = new BroadcastChannel(SESSION_SIGNAL);
    channel.onmessage = ({data}) => receive(data);
  } catch {
    window.addEventListener("storage", e => { if (e.key === SESSION_SIGNAL) receive(e.newValue); });
    window.addEventListener("focus", () => receive("check"));
  }
  signal("check");
}

export async function logout() {
  if (signingOut || leaving) return;
  signingOut = true;
  try {
    await post("/auth/logout");
    announceLogout();
    leave("logout");
  } catch (error) {
    signingOut = false;
    if (!leaving) errorToast(error);
  }
}
