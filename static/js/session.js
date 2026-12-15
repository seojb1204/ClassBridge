// Never put account IDs, session credentials or form contents in browser storage.
import { get, post, setCsrf } from "./api.js";
import { state } from "./state.js";
import { errorToast } from "./ui.js";

let channel;
let leaving = false;
let signingOut = false;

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
  if ("BroadcastChannel" in window) {
    channel = new BroadcastChannel("classbridge-session");
    channel.onmessage = ({data}) => {
      if (data === "logout") leave("other-tab");
      if (data === "check" && !leaving) get("/api/me").catch(() => {});
    };
    channel.postMessage("check");
  }
}

export async function logout() {
  if (signingOut || leaving) return;
  signingOut = true;
  try {
    await post("/auth/logout");
    channel?.postMessage("logout");
    leave("logout");
  } catch (error) {
    signingOut = false;
    if (!leaving) errorToast(error);
  }
}
