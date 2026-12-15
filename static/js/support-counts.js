// Multiple visible surfaces share one in-flight request. A completed read
// supersedes older network responses even if they arrive in the opposite order.
import { get } from "./api.js";

let pending;
let lastPaint = 0;

export function supportCounts(force = false) {
  if (pending && !force) return pending;
  const current = get("/api/support/counts").then(counts => {
    if (pending === current) {
      lastPaint = Date.now();
      document.querySelectorAll(".support-count").forEach(el => {
        const n = counts.mine + counts.inbox;
        el.textContent = n ? ` ${n}` : "";
        el.hidden = !n;
        el.setAttribute("aria-label", `미확인 문의 및 답변 ${n}건`);
      });
      document.querySelectorAll(".support-inbox-count").forEach(el => {
        el.textContent = `미확인 ${counts.inbox}건`;
      });
    }
    return counts;
  }).finally(() => { if (pending === current) pending = null; });
  pending = current;
  return current;
}

export function refreshBadge() {
  // A short burst of normal navigation should not issue a new count per page.
  if (document.hidden || Date.now() - lastPaint < 15000) return;
  supportCounts().catch(() => {}); // Help itself stays available.
}
