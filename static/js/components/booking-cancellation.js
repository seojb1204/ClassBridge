// Return null for every way of keeping the appointment, including Escape.
import { fmtAppointment } from "../time.js";
import { field, h, modal } from "../ui.js";

export function confirmCancellation(slot, { studentName, bookedCount } = {}) {
  const wholeSlot = bookedCount != null;
  const target = wholeSlot ? "상담 시간" : "예약";
  const required = wholeSlot ? bookedCount > 0 : studentName != null;
  const reason = required ? h("textarea", { rows: 2, maxlength: 500, required: true }) : null;
  const error = h("p", { role: "alert", class: "error-box", hidden: true }, "취소 사유를 입력해 주세요.");
  reason?.addEventListener("input", () => {
    if (!reason.value.trim()) return;
    reason.removeAttribute("aria-invalid");
    error.hidden = true;
  });
  const consequence = wholeSlot
    ? bookedCount ? `학생 ${bookedCount}명의 예약이 모두 취소됩니다. 취소 사유는 해당 학생들에게 표시됩니다.`
      : "이 시간을 취소하면 학생이 예약할 수 없습니다."
    : studentName != null ? "선택한 학생의 예약만 취소합니다. 취소 사유는 학생에게 표시됩니다."
      : "취소한 자리는 다른 학생이 예약할 수 있습니다.";
  const body = h("div", { class: "booking-detail" },
    h("div", { class: "selected-slot" },
      h("strong", {}, fmtAppointment(slot.start_at, slot.end_at)),
      studentName ? h("div", {}, studentName) : null,
      slot.location ? h("div", {}, slot.location) : null),
    h("p", {}, consequence),
    reason ? field("취소 사유 (필수)", reason, "최대 500자") : null, error);
  return modal(target + " 취소", body, [
    { label: target + " 유지", value: null },
    { label: target + " 취소", danger: true, handler: () => {
      if (required && !reason.value.trim()) {
        error.hidden = false;
        reason.setAttribute("aria-invalid", "true");
        reason.focus();
        return false;
      }
      return reason?.value.trim() || "";
    } },
  ], { focusDialog: required });
}
