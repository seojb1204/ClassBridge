import { post } from "../api.js";
import { addDays, kstInputToIso, kstParts, nextWeekday } from "../time.js";
import { busy, confirmAction, field, h, mount, toast } from "../ui.js";
import { studentLookup } from "./student-lookup.js";

// Account linkage is optional; an unlinked reservation always requires a name.
export function staffBookingForm(onSaved = () => {}, seed = null) {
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
  const form = h("form", { class: "staff-booking-form" },
    field("학생 이름 *", name), account.panel,
    field("날짜", date), h("div", { class: "booking-time-fields" }, field("시작", start), field("종료", end)),
    field("장소 (선택)", place),
    h("details", {}, h("summary", {}, "상담 주제 (선택)"), field("상담 주제", topic)),
    hint, feedback, save);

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
    mount(feedback);
    if (!name.value.trim()) return invalid("학생 이름을 입력하세요.", name);
    if (account.unresolved) {
      return invalid("연결할 학생을 선택하거나 계정을 연결하지 않으려면 검색어를 지워 주세요.", account.input);
    }
    const who = account.selected;
    try {
      const startAt = kstInputToIso(`${date.value}T${start.value}`);
      const endAt = kstInputToIso(`${date.value}T${end.value}`);
      const minutes = (Date.parse(endAt) - Date.parse(startAt)) / 60000;
      if (nextWeekday(date.value) !== date.value) return invalid("평일 날짜를 선택하세요.", date);
      if (Date.parse(startAt) <= Date.now()) return invalid("아직 지나지 않은 시간으로 지정해 주세요.", start);
      if (minutes < 5 || minutes > 240) return invalid("종료 시간을 시작 후 5분에서 240분 사이로 정해 주세요.", end);
      if (who && who.name.trim() !== name.value.trim()) {
        const approved = await confirmAction("연결할 계정 확인",
          `입력한 이름 ‘${name.value.trim()}’이 계정 이름과 다릅니다. 이 상담이 ${who.name} (${who.email}) 학생의 내 예약에 표시됩니다.`,
          "이 계정에 등록");
        if (!approved || !form.isConnected) return;
      }
      form.inert = true;
      const result = await post("/api/bookings", { student_id: who?.id ?? null,
        applicant_name: name.value.trim(), start_at: startAt, end_at: endAt, location: place.value, topic: topic.value });
      if (!form.isConnected) return;
      toast("예약을 등록했습니다", "success");
      await onSaved(result);
    } catch (error) {
      if (form.isConnected) invalid(error.message);
    } finally {
      form.inert = false;
    }
  }));
  return form;
}
