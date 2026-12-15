import { get, post } from "../api.js";
import { fmtAppointment, fmtDateTime } from "../time.js";
import { STATUS_LABEL, busy, errorToast, h, modal } from "../ui.js";

export function updateButton(root, booking, refresh, label = "변경 내용 확인") {
  const button = h("button", { type: "button", class: "btn" }, label);
  button.onclick = busy(button, () => showUpdates(root, booking, refresh).catch(errorToast));
  return button;
}

const updateLabels = { book_by_staff: "교수자가 새 예약을 등록했습니다", cancel_by_staff: "교수자가 예약을 취소했습니다",
  cancel_by_slot: "상담 일정이 취소되었습니다", rescheduled: "예약 시간이 변경되었습니다", slot_changed: "상담 장소·안내가 변경되었습니다" };
function moveTime(label, [, start, end]) {
  const range = fmtAppointment(start, end);
  const split = range.lastIndexOf(" ");
  return h("div", { class: "update-when" }, h("span", {}, label, " · ", range.slice(0, split)),
    h("span", {}, range.slice(split + 1)));
}
function describeUpdate(event) {
  if (event.action !== "rescheduled") return event.detail;
  const times = [...event.detail.matchAll(/slot \d+ \[([\dT:.+Z-]+)~([\dT:.+Z-]+)\]/g)];
  if (times.length < 2 || times.slice(0, 2).some(t => !Number.isFinite(Date.parse(t[1])) ||
      !Number.isFinite(Date.parse(t[2])))) return event.detail;
  const separator = event.detail.indexOf("; ", times[1].index + times[1][0].length);
  return [
    moveTime("변경 전", times[0]),
    moveTime("변경 후", times[1]),
    separator < 0 ? null : h("p", { class: "pre" }, h("strong", {}, "변경 사유"), " · ", event.detail.slice(separator + 2)),
  ];
}
async function showUpdates(root, booking, refresh) {
  const current = await get(`/api/bookings/${booking.id}/updates?include_current=true`);
  if (!root.isConnected || document.querySelector('#modal-root [role="dialog"]')) return;
  const { events } = current;
  if (!Array.isArray(events) || !current.status || !current.start_at) {
    throw new Error("변경 내용을 확인할 수 없습니다. 내 예약에서 다시 시도해 주세요.");
  }
  const seen = events.at(-1)?.id;
  await modal("예약 변경 내용", h("div", { class: "booking-detail update-review" },
    h("div", { class: "selected-slot" },
      h("strong", {}, STATUS_LABEL[current.status], " · ", current.location || "장소 미정"),
      h("div", {}, fmtAppointment(current.start_at, current.end_at))),
    ...events.slice().reverse().map(e => h("section", { class: "panel" }, h("strong", {}, updateLabels[e.action]),
      h("p", { class: "muted" }, fmtDateTime(e.at)), h("div", {}, describeUpdate(e))))),
    [{ label: "확인했어요", primary: true, handler: async () => {
      if (seen) await post(`/api/bookings/${booking.id}/updates/${seen}/read`);
      return true;
    } }, { label: "나중에 확인", value: null }], { focusDialog: true });
  if (root.isConnected) await refresh();
}
