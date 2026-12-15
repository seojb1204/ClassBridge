import { calendarGet as get } from "../api.js";
import { preference, savePreference } from "../preferences.js";
import { h } from "../ui.js";

// A notice-loading failure must not prevent booking.
export async function loadAnnouncement() {
  try { return (await get("/api/announcement")).announcement; }
  catch (_) { return undefined; }
}

export function announcementPanel(value, previous) {
  if (value === undefined) return h("p", { class: "muted" }, "공지를 불러오지 못했습니다. 새로고침해 주세요.");
  if (!value || value.published === false) return null;
  // Students receive published text and its timestamp only. Never request staff metadata.
  const version = String(value.updated_at ?? value.revision ?? "");
  const unread = version && preference("announcement-read") !== version;
  const marker = h("span", { class: "badge", hidden: !unread }, "새 공지");
  const details = h("details", { class: "announcement-panel", "aria-label": "공지사항",
    open: previous?.open && previous.dataset.version === version, dataset: { version } },
    h("summary", {}, h("strong", {}, value.title || "공지사항"), " ", marker),
    h("p", { class: "announcement-body" }, value.body));
  details.addEventListener("toggle", () => {
    if (!details.isConnected || !details.open || !version) return;
    savePreference("announcement-read", version);
    marker.hidden = true;
  });
  return details;
}
