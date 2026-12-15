import { get, saveBooking } from "../api.js";
import { field, h, modal, mount, select, toast } from "../ui.js";
import { fmtAppointment, fmtDate, fmtTime, isoDayNumber, kstParts, todayKst } from "../time.js";
import { canRegisterAt } from "./book-for-student.js";

// Both a shortcut and a manually entered day require an explicit choice of time.
// Keep the dialog mounted across failures so a reason never follows a different booking.
export async function reschedule(b) {
  const today = todayKst();
  const original = kstParts(b.slot.start_at).date;
  const day = h("input", { type: "date", value: original < today ? today : original, min: today, required: true });
  const choices = h("div", { class: "move-days", role: "group", "aria-label": "빈 시간이 있는 날짜" });
  const slots = select([]);
  const reason = h("input", { type: "text", maxlength: 500, "aria-label": "사유 (선택)",
    "aria-describedby": "move-audience" });
  const status = h("div", { role: "status", class: "hint" });
  const error = h("div", { role: "alert", class: "move-error", tabindex: -1 });
  const summary = h("div", { class: "move-selection", role: "status" });
  const panel = h("div", { class: "move-form" },
    h("div", { class: "selected-slot" },
      h("strong", {}, b.applicant_name || b.student_name), b.slot.location ? " · " + b.slot.location : null,
      h("div", {}, "변경 전 · ", fmtAppointment(b.slot.start_at, b.slot.end_at))),
    error, choices,
    field("변경 후 날짜", day), field("변경 후 시간", slots), status, summary,
    field(h("span", {}, "사유 (선택) · ", h("span", { id: "move-audience" },
      b.student_id == null ? "변경 이력에 남습니다" : "학생에게 표시됩니다")), reason));
  let dayVersion = 0, listVersion = 0, options = [];
  function showDays(rows, all = false) {
    const buttons = (all ? rows : rows.slice(0, 3)).map(({ date, count }) => {
      const parts = kstParts(date + "T12:00:00+09:00");
      const year = date.slice(0, 4);
      const label = year === today.slice(0, 4) ? "" : year + ".";
      return h("button", { type: "button", class: "btn", "aria-label": `${year}년 ${fmtDate(date)} · 빈 시간 ${count}개`,
        dataset: { date }, "aria-pressed": String(day.value === date), onclick: () => {
          day.value = date;
          loadTimes();
        } }, `${label}${+date.slice(5, 7)}.${+date.slice(8, 10)}`, h("small", {}, `${parts.weekday} · ${count}개`));
    });
    mount(choices, h("div", { class: "move-days-head" },
      rows.length ? "빈 시간이 있는 날짜" : "현재 변경할 수 있는 상담 시간이 없습니다.",
      rows.length > 3 ? h("button", { type: "button", class: "link", "aria-expanded": String(all),
        onclick: () => showDays(rows, !all) }, all ? "접기" : `전체 ${rows.length}일`) : null),
    rows.length ? h("div", { class: "move-day-buttons" }, buttons) : null);
  }
  async function loadDays() {
    const version = ++listVersion;
    try {
      const days = await get(`/api/slots/available-days?staff_move_from=${b.slot.id}`);
      if (version === listVersion && panel.isConnected) showDays(days);
    } catch {
      if (version === listVersion && panel.isConnected) mount(choices,
        h("button", { type: "button", class: "btn", onclick: loadDays }, "빈 날짜 다시 불러오기"));
    }
  }
  async function loadTimes({ keepError = false } = {}) {
    const version = ++dayVersion;
    if (!keepError) mount(error);
    mount(summary);
    options = [];
    slots.replaceChildren(h("option", { value: "" }, "시간을 선택하세요"));
    slots.disabled = true;
    for (const button of choices.querySelectorAll("[data-date]")) {
      button.setAttribute("aria-pressed", String(day.value === button.dataset.date));
    }
    if (!day.validity.valid || !Number.isFinite(isoDayNumber(day.value)) || day.value < today) {
      status.textContent = "오늘 이후의 날짜를 선택하세요.";
      return;
    }
    status.textContent = "빈 시간을 확인하고 있습니다.";
    try {
      const rows = await get(`/api/slots?start=${day.value}&days=1`);
      if (!panel.isConnected || version !== dayVersion) return;
      options = rows.filter(s => s.id !== b.slot.id && canRegisterAt(s));
      for (const s of options) {
        slots.append(h("option", { value: s.id }, `${fmtTime(s.start_at)}–${fmtTime(s.end_at)}`,
          s.kind === "group" ? ` · 단체 · 남은 ${s.remaining}명` : " · 개인", s.location ? " · " + s.location : ""));
      }
      slots.disabled = !options.length;
      status.textContent = slots.disabled ? "이 날짜에 빈 시간이 없습니다." : "";
    } catch {
      if (panel.isConnected && version === dayVersion) mount(status,
        h("button", { type: "button", class: "btn", onclick: () => loadTimes() }, "빈 시간 다시 불러오기"));
    }
  }
  const selected = () => options.find(s => String(s.id) === slots.value && kstParts(s.start_at).date === day.value);
  slots.addEventListener("change", () => {
    const slot = selected();
    mount(error);
    mount(summary, slot ? [
      h("strong", {}, fmtAppointment(slot.start_at, slot.end_at)),
      h("div", {}, slot.location || "장소 미지정"),
      slot.note ? h("div", { class: "pre" }, slot.note) : null,
    ] : null);
  });
  day.addEventListener("input", () => loadTimes());

  const dialog = modal("기존 예약 시간 변경", panel, [
    { label: "닫기", value: null },
    { label: "시간 변경", primary: true, handler: async () => {
      const target = selected();
      if (!target) {
        error.textContent = "변경할 날짜와 시간을 선택하세요.";
        (slots.disabled ? day : slots).focus();
        return false;
      }
      panel.inert = true;
      try {
        await saveBooking({ new_slot_id: target.id, expected_slot_id: b.slot.id,
          expected_new_slot_revision: target.revision, reason: reason.value }, b.id, "reschedule");
        return true;
      } catch (e) {
        if (!panel.isConnected) return null;
        if (["unknown_booking", "booking_changed", "bad_transition"].includes(e.code)) return e;
        error.textContent = e.message;
        if (["slot_full", "slot_past", "slot_changed", "not_found"].includes(e.code)) {
          await Promise.all([loadDays(), loadTimes({ keepError: true })]);
        }
        error.scrollIntoView({ block: "nearest" });
        return false;
      } finally { panel.inert = false; }
    } },
  ], { focusDialog: true });
  choices.textContent = "빈 날짜를 확인하고 있습니다.";
  loadDays();
  loadTimes();
  const result = await dialog;
  if (result instanceof Error) throw result;
  if (result) toast("기존 예약의 시간을 변경했습니다", "success");
}
