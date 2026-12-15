import { get, saveBooking } from "../api.js";
import { addDays, fmtDateTimeRange, kstInputToIso, kstParts, nextWeekday } from "../time.js";
import { busy, confirmAction, errorToast, field, h, mount, toast } from "../ui.js";
import { studentLookup } from "./student-lookup.js";

// Staff may register until the start, even outside the student booking window.
export function canRegisterAt(slot) {
  if (slot.status !== "open" || !slot.revision || !slot.remaining || !(Date.parse(slot.start_at) > Date.now())) return false;
  const { date } = kstParts(slot.start_at);
  return nextWeekday(date) === date;
}

function slotSummary(slot) {
  return [
    h("strong", {}, fmtDateTimeRange(slot.start_at, slot.end_at)),
    h("div", {}, slot.kind === "group" ? `단체 · 남은 자리 ${slot.remaining}/${slot.capacity}명` : "개인 상담",
      slot.location ? ` · ${slot.location}` : ""),
    slot.note ? h("details", {}, h("summary", {}, "학생 안내"), h("div", { class: "pre" }, slot.note)) : null,
  ];
}

// Account linkage is optional; an unlinked reservation always requires a name.
export function staffBookingForm(onSaved = () => {}, seed = null) {
  let slot = seed?.slot;
  const selectedTime = slot ? h("div", { class: "selected-slot", tabindex: -1 }, slotSummary(slot)) : null;
  const name = h("input", { type: "text", required: true, maxlength: 100, autocomplete: "off" });
  const hint = h("p", { class: "hint" }, "계정 미연결 예약은 학생의 내 예약에 표시되지 않아요.");
  const feedback = h("div", { class: "registration-error" });
  let autoName = "";
  const account = studentLookup({
    label: "학생 계정 연결 (선택)", placeholder: "이름·이메일 검색",
    onSelect(student) {
      if (student && (!name.value.trim() || name.value === autoName)) name.value = autoName = student.name;
      hint.textContent = student ? "연결한 학생의 내 예약에 표시됩니다." : "계정 미연결 예약은 학생의 내 예약에 표시되지 않아요.";
      mount(feedback);
    },
  });
  const now = kstParts(new Date().toISOString());
  const defaultDay = nextWeekday(now.time < "14:00" ? now.date : addDays(now.date, 1));
  const date = h("input", { type: "date", required: true, min: now.date, value: seed?.date || defaultDay });
  const start = h("input", { type: "time", required: true, value: seed?.start || "14:00" });
  const end = h("input", { type: "time", required: true, value: seed?.end || "14:30" });
  const place = h("input", { type: "text", maxlength: 200, placeholder: "예: 상담실" });
  const topic = h("textarea", { rows: 2, maxlength: 500 });
  const save = h("button", { type: "submit", class: "btn primary" }, "예약 등록");
  const review = h("div", { class: "registration-error" });
  const form = h("form", { class: "staff-booking-form" },
    selectedTime, field("학생 이름 *", name), account.panel,
    slot ? null : [field("날짜", date), h("div", { class: "booking-time-fields" }, field("시작", start), field("종료", end)),
      field("장소 (선택)", place)],
    h("details", {}, h("summary", {}, "상담 주제 (선택)"), field("상담 주제", topic)),
    hint, feedback, review, save);

  function checkBeforeRetry(error) {
    save.hidden = true;
    const unknown = error.code === "unknown_booking";
    if (slot) mount(selectedTime, h("strong", {}, fmtDateTimeRange(slot.start_at, slot.end_at)));
    const refresh = h("button", { type: "button", class: "btn" }, "최신 일정 확인");
    const message = h("p", { class: "error-box", role: "alert" }, error.message);
    refresh.addEventListener("click", busy(refresh, async () => {
      try {
        const rows = await get(`/api/slots?start=${seed.date}&days=1`);
        if (!form.isConnected) return;
        const latest = rows.find(item => item.id === slot.id);
        if (!latest || !canRegisterAt(latest)) {
          message.textContent = "이 시간은 예약할 수 없습니다. 시간표에서 다른 시간을 선택하세요.";
          return;
        }
        slot = latest;
        mount(selectedTime, h("div", { role: "status" }, "최신 일정을 확인한 뒤 등록하세요."), slotSummary(slot));
        mount(review);
        save.hidden = false;
        selectedTime.focus();
      } catch (e) { errorToast(e); }
    }));
    mount(review, message, h("div", { class: "registration-next" },
      unknown ? h("a", { class: "btn", href: "#/bookings" }, "예약 목록 확인") :
        [refresh, h("a", { class: "btn", href: "#/slots" }, "시간표로 돌아가기")]));
    review.scrollIntoView({ block: "nearest" });
  }

  function invalid(text, input) {
    mount(feedback, h("p", { class: "error-box", role: "alert" }, text));
    if (input) {
      input.setCustomValidity(text);
      input.reportValidity();
      // A different field (e.g. start time) or a selected account can resolve this error.
      input.setCustomValidity("");
    }
    else feedback.scrollIntoView({ block: "nearest" });
  }
  form.addEventListener("input", () => mount(feedback));
  form.addEventListener("submit", busy(save, async event => {
    event.preventDefault();
    if (save.hidden) return;
    mount(feedback);
    if (!name.value.trim()) return invalid("학생 이름을 입력하세요.", name);
    if (account.unresolved) {
      return invalid("연결할 학생을 선택하거나 계정을 연결하지 않으려면 검색어를 지워 주세요.", account.input);
    }
    const who = account.selected;
    try {
      let timing;
      if (slot) {
        timing = { slot_id: slot.id, expected_slot_revision: slot.revision };
      } else {
        const startAt = kstInputToIso(`${date.value}T${start.value}`);
        const endAt = kstInputToIso(`${date.value}T${end.value}`);
        const minutes = (Date.parse(endAt) - Date.parse(startAt)) / 60000;
        if (nextWeekday(date.value) !== date.value) return invalid("평일 날짜를 선택하세요.", date);
        if (Date.parse(startAt) <= Date.now()) return invalid("아직 지나지 않은 시간으로 지정해 주세요.", start);
        if (minutes < 5 || minutes > 240) return invalid("종료 시간을 시작 후 5분에서 240분 사이로 정해 주세요.", end);
        timing = { start_at: startAt, end_at: endAt, location: place.value };
      }
      if (who && who.name.trim() !== name.value.trim()) {
        const approved = await confirmAction("연결할 계정 확인",
          `입력한 이름 ‘${name.value.trim()}’이 계정 이름과 다릅니다. 이 상담이 ${who.name} (${who.email}) 학생의 내 예약에 표시됩니다.`,
          "이 계정에 등록");
        if (!approved || !form.isConnected) return;
      }
      form.inert = true;
      const result = await saveBooking({ ...timing, student_id: who?.id ?? null,
        applicant_name: name.value.trim(), topic: topic.value });
      if (!form.isConnected) return;
      toast("예약을 등록했습니다", "success");
      await onSaved(result);
    } catch (error) {
      if (!form.isConnected) return;
      if (error.code === "unknown_booking" ||
          (slot && ["slot_changed", "slot_past", "slot_full", "not_found"].includes(error.code))) {
        checkBeforeRetry(error);
      } else invalid(error.message);
    } finally {
      form.inert = false;
    }
  }));
  return form;
}
