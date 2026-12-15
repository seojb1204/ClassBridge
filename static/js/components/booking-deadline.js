import { fmtAppointment } from "../time.js";
import { h } from "../ui.js";

// Both change and cancellation follow the same server-side policy (KST).
export function bookingDeadline(booking) {
  if (!booking.change_deadline || booking.status !== "booked") return null;
  const closed = booking.can_change === false;
  return h("div", { class: "booking-deadline" + (closed ? " closed" : "") },
    h("strong", {}, closed ? "변경·취소 마감됨" : "변경·취소 마감"),
    h("time", { datetime: booking.change_deadline }, fmtAppointment(booking.change_deadline) + " (한국시간)"),
    closed ? h("span", {}, "일정 조정이 필요하면 교수자에게 문의하세요.") : null);
}
