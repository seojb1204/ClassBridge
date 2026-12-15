import { calendarGet, clearCalendarCache } from "../api.js";
import { h, mount } from "../ui.js";
import { weekNav } from "./week-calendar.js";

// A calendar and its roster are one view. Keep the navigation buttons available
// during a slow move, but prevent actions on the previous week's students.
export async function staffWeek(root, start, { current, navigate, retry, background = false }) {
  const surface = root.querySelector(".week-surface");
  if (!background && surface) {
    surface.setAttribute("aria-busy", "true");
    for (const control of surface.querySelectorAll("button")) {
      if (!control.closest(".week-nav")) control.disabled = true;
    }
  }
  const skip = () => !root.isConnected || !current() ||
    (background && document.querySelector('#modal-root [role="dialog"]'));
  try {
    const data = await Promise.all(["slots", "lectures", "bookings"].map(resource =>
      calendarGet(`/api/${resource}?start=${start}&days=7`)));
    if (!data.every(Array.isArray)) throw new Error("일정 응답을 확인할 수 없습니다.");
    return skip() ? null : data;
  } catch (error) {
    if (skip()) return null;
    if (!surface) throw error; // First visit uses the router's retry screen.
    const again = h("button", { type: "button", class: "btn", onclick: () => {
      clearCalendarCache();
      retry();
    } }, "다시 시도");
    surface.removeAttribute("aria-busy");
    mount(surface, weekNav(start, navigate),
      h("div", { role: "alert", class: "refresh-status error-box" },
        h("strong", {}, "선택한 주의 시간표를 불러오지 못했습니다."),
        h("div", {}, error.message), again));
    if (!background) again.focus();
    return null;
  }
}
