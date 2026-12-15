import { mountCalendarPreservingScroll } from "../components/calendar-scroll.js";
import { showStaffSlot } from "./prof-bookings.js";
import { canRegisterAt, staffBookingForm } from "../components/book-for-student.js";
import { prefetchWeeks } from "../calendar-prefetch.js";
import { lectureEditor, lectureCreateForm } from "../components/lecture-editor.js";
import { staffWeek } from "../components/staff-week.js";
import { schedulePreview } from "../components/schedule-preview.js";
import { repeatDates } from "../components/repeat-dates.js";
import { availableDaysPanel, loadAvailableDays } from "../components/available-days.js";
import { parseDate, parseSchedule, parseTime, timeLabel } from "../schedule-input.js";
// 교수자·관리자: 등록된 상담 시간으로 예약 가능 여부 관리
import { del, calendarGet as get, clearCalendarCache, patch, post } from "../api.js";
import { watchRefresh } from "../live-refresh.js";
import { isMobile, onLayoutChange, calendarLegend, renderCalendar, revealSelectedDay, staffCalendarSlots, weekNav } from "../components/week-calendar.js";
import { addDays, fmtDate, fmtDateTime, isoToKstInput, kstInputToIso, kstParts, mondayOf, nextWeekday, todayKst } from "../time.js";
import { busy, confirmAction, errorToast, field, h, modal, mount, promptText, select, toast } from "../ui.js";

let weekStart = null;
let selectedDay = null;
let mobileView = "week";
let detach = null;
let drawVersion = 0;
let showForm = null;

let revealCreated = false;
let registrationKind = "consultation";
let registrationSeed = null;

export function startRegistrationAt(seed) {
  registrationSeed = seed;
  registrationKind = "consultation";
  location.hash = "#/slots/new";
}

function bookAtSlot(slot) {
  const { date, time: start } = kstParts(slot.start_at);
  const { time: end } = kstParts(slot.end_at);
  registrationSeed = { date, start, end, slot };
  registrationKind = "booking";
  location.hash = "#/slots/new";
}

export async function renderRegistration(root) {
  const seed = registrationSeed;
  registrationSeed = null;
  weekStart ||= mondayOf(todayKst());
  selectedDay ||= todayKst();
  const [, policy] = await Promise.all([
    draw(root, false, { registration: true }), get("/api/booking-policy").catch(() => null),
  ]);
  if (!root.isConnected || location.hash !== "#/slots/new") return;
  const consultation = createForm(seed, policy?.default_break_minutes);
  const saved = (day) => {
    if (!panel.isConnected || location.hash !== "#/slots/new") return;
    weekStart = mondayOf(day); selectedDay = day; revealCreated = true; showForm = false;
    location.hash = "#/slots";
  };
  const lecture = lectureCreateForm(value => saved(value.date), seed);
  let booking;
  const panel = h("section", {id: "slot-create-panel"});
  const kinds = [["consultation", "상담 시간"], ["lecture", "강의"], ["booking", "예약 등록"]];
  const buttons = kinds.map(([kind, label]) => h("button", {type: "button", class: "btn",
    "aria-pressed": String(registrationKind === kind), onclick: () => choose(kind)}, label));
  const choose = kind => {
    if (panel.querySelector('button[type="submit"]:disabled')) return;
    if (kind === "booking") booking ||= staffBookingForm(value => saved(kstParts(value.slot.start_at).date), seed);
    registrationKind = kind;
    buttons.forEach((button, i) => {
      button.setAttribute("aria-pressed", String(kinds[i][0] === kind));
      button.classList.toggle("primary", kinds[i][0] === kind);
    });
    mount(panel, kind === "lecture" ? lecture : kind === "booking" ? booking : consultation);
  };
  choose(registrationKind);
  const close = () => {
    if (!panel.querySelector('button[type="submit"]:disabled:not([data-previewing])')) location.hash = "#/slots";
  };
  const sheet = h("section", {class: "registration-sheet", role: "dialog", "aria-modal": "true",
    "aria-label": "일정 등록", tabindex: -1},
    h("div", {class: "registration-heading"}, h("h1", {}, "일정 등록"),
      h("button", {class: "btn registration-close", type: "button", "aria-label": "등록 창 닫기", onclick: close}, "×")),
    h("div", {class: "calendar-toggle registration-tabs", role: "group", "aria-label": "등록할 일정 종류"}, buttons), panel);
  sheet.addEventListener('keydown', event => {
    if (document.querySelector('#modal-root [role="dialog"]')) return;
    if (event.key === 'Escape') { event.preventDefault(); close(); }
    if (event.key !== 'Tab') return;
    const controls = [...sheet.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, a[href]')].filter(el => el.getClientRects().length);
    const first = controls[0], last = controls.at(-1);
    if (event.shiftKey && (document.activeElement === first || document.activeElement === sheet)) { event.preventDefault(); last?.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
  });
  [...root.children].forEach(el => { el.inert = true; });
  root.append(h("div", {class: "registration-backdrop", onclick: event => { if (event.target.classList.contains('registration-backdrop')) close(); }}, sheet));
  // A user can press Escape as soon as the sheet appears.
  sheet.focus({preventScroll: true});
}

export async function render(root) {
  clearCalendarCache(); // Fresh route entry; week-to-week draws still reuse prefetch.
  weekStart ||= mondayOf(todayKst());
  selectedDay ||= todayKst();
  if (showForm === null) {
    // One registration path for every screen: "+ 일정 등록" opens the dedicated page.
    showForm = false;
    if (isMobile()) {
      const upcoming = await get(`/api/slots?start=${todayKst()}&days=30`);
      const first = upcoming.find((slot) => slot.status === "open");
      if (first) {
        selectedDay = kstParts(first.start_at).date;
        weekStart = mondayOf(selectedDay);
      }
    }
  }
  detach?.();
  detach = onLayoutChange(() => draw(root));
  const reveal = revealCreated;
  revealCreated = false;
  await draw(root, reveal);
  watchRefresh(root, () => {
    clearCalendarCache();
    return draw(root, false, { background: true });
  }, () => toast("시간표를 갱신할 수 없습니다. 연결 후 다시 확인하세요.", "error"));
}

async function draw(root, revealDay = false, { registration = false, background = false } = {}) {
  if (location.hash !== (registration ? "#/slots/new" : "#/slots")) return;
  root.classList.add("minimal-timetable");
  const version = ++drawVersion, path = location.hash;
  const current = () => version === drawVersion && root.isConnected && location.hash === path;
  const navigate = week => { weekStart = week; selectedDay = week; return draw(root); };
  const data = await staffWeek(root, weekStart, { current, navigate, retry: () => draw(root, revealDay), background });
  if (!data || !current()) return;
  const [slots, lectures, bookings] = data;
  const enhanced = staffCalendarSlots(slots, bookings);
  mountCalendarPreservingScroll(root, () => [
    h("div", { class: "page-head slots-head" }, h("h1", {}, "시간표"),
      h("div", { class: "head-actions" },
        h("a", { class: "btn primary schedule-fab", href: "#/slots/new" }, "+ 일정 등록"))),
    // The minimal timetable hides this legacy panel. Do not fetch hidden resources.
    h("details", { class: "calendar-support", ontoggle: async event => {
      const panel = event.currentTarget;
      if (!panel.open || panel.querySelector(".available-days")) return;
      const days = await loadAvailableDays();
      if (panel.isConnected) panel.append(availableDaysPanel(days, day => {
        weekStart = mondayOf(day); selectedDay = day; draw(root, true);
      }));
    } }, h("summary", {}, "공지 · 예약 가능한 날짜"), h("a", { href: "#/announcement" }, "예약 공지 관리")),
    h("div", { class: "calendar-tools" }, calendarLegend(), isMobile() ? null : refreshButton(root)),
    renderCalendar({ navigation: weekNav(weekStart, navigate), weekStart, slots: [...enhanced.filter(s => s.status !== "cancelled"), ...lectures].sort((a,b) => a.start_at.localeCompare(b.start_at)), selectedDay, mobileView: "week", simplified: true,
      dayCountMode: "booked", cleanupSlots: enhanced.filter(s => s.status === "cancelled" && s.can_delete),
      onTimeSelect: startRegistrationAt,
      onWeekChange: navigate,
      onViewChange: (mode) => { mobileView = mode; draw(root); },
      onDay: (d) => { selectedDay = d; draw(root, true); },
      onSlot: (s) => s.event_type === "lecture" ? lectureEditor(() => draw(root), s) : openSlot(root, s, bookings),
      extra: (s) => s.event_type === "lecture" ? null : h("span", { class: "slot-count" }, `${s.capacity - s.remaining}/${s.capacity}명`) }),
    isMobile() ? h("div", { class: "calendar-tools" }, refreshButton(root)) : null,
  ]);
  if (revealDay) revealSelectedDay(root);
  prefetchWeeks(weekStart, ['slots', 'bookings', 'lectures']);
}

function refreshButton(root) {
  return h("button", { class: "btn small", onclick: () => { clearCalendarCache(); draw(root).catch(errorToast); } }, "예약 현황 새로고침");
}

function createForm(seed, defaultBreak) {
  const date = h("input", { type: "date", "aria-label": "날짜(시작일)", required: true, value: seed?.date || nextWeekday(addDays(todayKst(), 1)) });
  // Keep the platform calendar and keyboard support; tapping anywhere opens it where supported.
  date.addEventListener("click", () => {
    try { date.showPicker?.(); } catch { /* Native date input remains usable when unavailable. */ }
  });
  const start = h("input", { type: "text", placeholder: "예: 10 00", required: true, value: seed?.start || "10:00" });
  const end = h("input", { type: "text", placeholder: "예: 3시", required: true, value: seed?.end || "12:00" });
  const dur = h("input", { type: "number", min: 5, max: 240, required: true, value: seed?.duration || 30 });
  const brk = h("input", { type: "number", min: 0, max: 120, placeholder: "기본값", value: defaultBreak });
  const kind = select([["individual", "개인 상담"], ["group", "단체 상담"]], "individual");
  kind.setAttribute("aria-label", "유형");
  const cap = h("input", { type: "number", min: 2, max: 100, required: true, value: 1, disabled: true });
  kind.addEventListener("change", () => {
    cap.disabled = kind.value === "individual";
    cap.value = kind.value === "individual" ? 1 : Math.max(2, +cap.value);
  });
  const weeks = h("input", { type: "number", min: 1, max: 26, value: 1 });
  const repeat = select([["once", "이번 날짜만"], ["weekly", "매주 반복"]], "once");
  repeat.setAttribute("aria-label", "반복 방식");
  weeks.setAttribute("aria-label", "총 몇 주");
  const repeatWeeks = field("총 몇 주", weeks, "이번 날짜 포함 · 같은 요일과 시간 · 최대 26주");
  repeatWeeks.hidden = true;
  weeks.disabled = true;
  weeks.required = true;
  repeat.addEventListener("change", () => { repeatWeeks.hidden = weeks.disabled = repeat.value !== "weekly"; });
  const dates = repeatDates(date, weeks, repeat);
  const sentence = h("input", { type: "text", placeholder: "예: 내일 오후 두시~네시반 30분씩", maxlength: 300 });
  const interpreted = h("p", { class: "notice", role: "status" }, "8~11시는 오전, 12시는 낮, 1~6시는 오후로 해석합니다.");
  const readInputs = () => {
    // A timetable cell is already a 24-hour value. Only typed shorthand may infer PM.
    const parsed = { date: parseDate(date.value, todayKst()),
      start: parseTime(start.value, { fromCalendar: start.value === seed?.start }),
      end: parseTime(end.value, { fromCalendar: end.value === seed?.end }) };
    if (parsed.end <= parsed.start) throw new Error("종료 시간은 시작 시간보다 늦어야 합니다.");
    return parsed;
  };
  const describe = (v) => `${v.date} · ${timeLabel(v.start)}~${timeLabel(v.end)}`;
  const updateInterpretation = () => {
    try { interpreted.textContent = describe(readInputs()); }
    catch (error) { interpreted.textContent = error.message; }
  };
  for (const input of [date, start, end]) input.addEventListener("blur", updateInterpretation);
  date.addEventListener("change", updateInterpretation);
  if (seed) updateInterpretation();
  let edited = 0, applied = "";
  const applySentence = h("button", { class: "btn", type: "button", onclick: () => {
    try {
      const parsed = parseSchedule(sentence.value, todayKst());
      date.value = parsed.date; start.value = parsed.start; end.value = parsed.end;
      if (parsed.durationMinutes !== undefined) dur.value = parsed.durationMinutes;
      if (parsed.breakMinutes !== undefined) brk.value = parsed.breakMinutes;
      if (parsed.location !== undefined) loc.value = parsed.location;
      if (parsed.repeatWeeks !== undefined) {
        repeat.value = "weekly"; weeks.value = parsed.repeatWeeks; repeatWeeks.hidden = weeks.disabled = false;
      }
      dates.refresh();
      applied = sentence.value.trim();
      edited++;
      interpreted.textContent = `${describe(parsed)} · 아래 설정을 확인하고 미리보기를 눌러 주세요.`;
    } catch (error) { interpreted.textContent = error.message; errorToast(error); }
  } }, "입력 내용 적용");
  sentence.addEventListener("keydown", e => {
    if (e.key !== "Enter" || e.isComposing || !sentence.value.trim()) return;
    e.preventDefault();
    applySentence.click();
  });
  const loc = h("input", { type: "text", maxlength: 200, value: "m205", placeholder: "예: m205" });
  const note = h("textarea", { rows: 2, maxlength: 500, "aria-label": "학생 안내",
    placeholder: "예: 포트폴리오를 준비해 주세요." });
  const noteLabel = h("summary", {}, "학생 안내 (선택)");
  note.addEventListener("input", () => {
    noteLabel.textContent = note.value.trim() ? "학생 안내 · 입력됨" : "학생 안내 (선택)";
  });
  const instructions = h("details", { class: "slot-guidance wide" }, noteLabel,
    field("학생 안내", note, "새로 등록하는 모든 시간에 공개됩니다. 이름·연락처나 개인 상담 기록을 적지 마세요."));
  const btn = h("button", { class: "btn primary", type: "submit" }, "등록 미리보기");
  const progress = h("div", { class: "registration-error", role: "status" });
  const form = h("form", { class: "grid-form" },
    h("div", { class: "field wide" }, field("한 문장으로 입력", sentence), applySentence, interpreted),
    field("날짜(시작일)", date, "달력에서 날짜를 선택하세요. 주말에는 등록할 수 없습니다."), field("시작", start), field("종료", end),
    field("1회 시간(분)", dur), field("휴식(분)", brk), field("유형", kind), field("정원", cap),
    field("반복 방식", repeat), repeatWeeks, dates.element,
    field("장소", loc), instructions, h("div", { class: "field wide" }, progress, btn));
  const current = () => form.isConnected && location.hash === "#/slots/new";
  form.addEventListener("input", () => { edited++; });
  form.addEventListener("change", () => { edited++; });
  form.addEventListener("submit", busy(btn, async (e) => {
    e.preventDefault();
    try {
      if (sentence.value.trim() && applied !== sentence.value.trim()) {
        interpreted.textContent = "입력한 문장을 적용하거나 비운 뒤 미리보기를 눌러 주세요.";
        sentence.focus();
        return;
      }
      const parsed = readInputs();
      interpreted.textContent = describe(parsed);
      const spec = {
        start_date: parsed.date, start_time: parsed.start, end_time: parsed.end, duration_minutes: +dur.value,
        break_minutes: brk.value === "" ? null : +brk.value, kind: kind.value, capacity: +cap.value,
        repeat_weeks: repeat.value === "weekly" ? +weeks.value : 1,
        weekdays: null, location: loc.value, note: note.value.trim(), excluded_dates: dates.values(),
      };
      const version = edited;
      btn.dataset.previewing = "true";
      progress.textContent = "기존 일정과 비교하고 있습니다…";
      const preview = await post("/api/slots/preview", spec);
      if (!current()) return;
      if (version !== edited) {
        progress.textContent = "입력이 바뀌어 이전 미리보기를 닫았습니다. 다시 미리보기를 눌러 주세요.";
        return;
      }
      delete btn.dataset.previewing;
      progress.textContent = "";
      const warning = preview.protected_ids.length;
      const first = kstParts(preview.planned_slots[0].start_at).date;
      const last = kstParts(preview.planned_slots.at(-1).start_at).date;
      const dayCount = new Set(preview.planned_slots.map(slot => kstParts(slot.start_at).date)).size;
      const period = first === last ? first : `${first} ~ ${last} · ${dayCount}일`;
      const reserved = preview.conflicting_slots?.filter(s => s.booked_count > 0) || [];
      const confirmed = await modal("상담 시간 등록 미리보기", h("div", { class: "schedule-preview-body" },
        h("strong", {}, period),
        h("p", {}, `${timeLabel(parsed.start)}~${timeLabel(parsed.end)} · ${spec.duration_minutes}분씩`),
        h("p", {}, spec.kind === "group" ? `단체 상담 · 정원 ${spec.capacity}명` : "개인 상담"),
        h("p", {}, `휴식 ${spec.break_minutes === null ? "기본값" : spec.break_minutes + "분"} · 장소 ${spec.location || "미지정"}`),
        spec.note ? h("p", { class: "pre student-instructions" },
          h("strong", {}, "학생에게 공개되는 안내"), "\n", spec.note) : null,
        h("p", {}, h("strong", {}, `생성할 새 상담 ${preview.created}건`),
          preview.replaced ? ` · 겹치는 기존 상담 ${preview.replaced}건` : ""),
        spec.excluded_dates.length ? h("p", { class: "notice" },
          `등록에서 제외 · ${spec.excluded_dates.map(fmtDate).join(", ")}`) : null,
        warning ? h("div", { class: "notice" },
          h("strong", {}, `예약된 상담 ${warning}건이 있어 자동 교체할 수 없습니다.`),
          ...reserved.slice(0, 3).map(s => h("p", {}, fmtDateTime(s.start_at), ` · ${s.booked_count}명 예약`)),
          reserved.length > 3 ? h("p", {}, `외 ${reserved.length - 3}건`) : null,
          spec.repeat_weeks > 1 ? h("p", {}, "돌아가서 겹치는 날짜를 제외하거나 시간을 바꿔 주세요.") : null) : null,
        schedulePreview(preview.planned_slots),
        preview.replaced && !warning
          ? h("p", {}, "기존 미예약 상담을 취소 상태로 보존한 뒤 새 상담으로 교체합니다.") : null), [
        { label: "돌아가기", value: false },
        ...(warning ? [] : [{ label: preview.replaced ? "미예약 상담 교체·등록" : "등록 확정",
          primary: true, value: true }]),
      ], { closeOnBack: true, focusDialog: true });
      if (!confirmed || !current() || version !== edited) {
        if (current()) requestAnimationFrame(() => btn.focus({ preventScroll: true }));
        return;
      }
      form.inert = true;
      progress.textContent = "상담 시간을 등록하고 있습니다…";
      spec.expected_plan_revision = preview.plan_revision;
      const r = preview.replaced
        ? await post("/api/slots/replace", { ...spec, expected_overlap_ids: preview.overlap_ids })
        : await post("/api/slots", spec);
      toast(`${r.created}개 등록${r.replaced ? ` · 기존 미예약 상담 ${r.replaced}개 교체` : ""}`, "success");
      if (!current()) return;
      selectedDay = first;
      weekStart = mondayOf(selectedDay);
      showForm = false;
      revealCreated = true;
      location.hash = "#/slots";
    } catch (err) {
      if (current()) { progress.textContent = ""; errorToast(err); }
    } finally {
      form.inert = false;
      delete btn.dataset.previewing;
    }
  }));
  return form;
}

async function editSlot(root, s, bookings) {
  if (s.status === "cancelled") {
    if (!s.can_delete) { toast("예약 이력이 있거나 다른 교수자가 등록한 시간입니다. 삭제하지 않고 보관합니다."); return; }
    if (!(await confirmAction("빈 상담 시간 삭제", `${fmtDateTime(s.start_at)}의 취소된 빈 시간을 영구 삭제할까요? 예약 이력은 없으며 삭제 후 복원할 수 없습니다.`, "삭제", true))) return;
    try { await del(`/api/slots/${s.id}`); await draw(root); toast("빈 상담 시간을 삭제했습니다", "success"); }
    catch (error) { errorToast(error); }
    return;
  }
  const cap = h("input", { type: "number", min: 1, max: 100, value: s.capacity, disabled: s.kind === "individual" });
  const kind = select([["individual", "개인"], ["group", "단체"]], s.kind);
  kind.addEventListener("change", () => {
    cap.disabled = kind.value === "individual";
    cap.value = kind.value === "individual" ? 1 : Math.max(2, +cap.value);
  });
  const loc = h("input", { type: "text", value: s.location, maxlength: 200 });
  const note = h("textarea", { rows: 2, maxlength: 500, "aria-label": "학생 안내" });
  note.value = s.note || "";
  const booked = s.capacity - s.remaining;
  const startAt = h("input", { type: "datetime-local", value: isoToKstInput(s.start_at), disabled: booked > 0, required: true });
  const endAt = h("input", { type: "datetime-local", value: isoToKstInput(s.end_at), disabled: booked > 0, required: true });
  const fields = [startAt, endAt, kind, cap, loc, note];
  const before = new Map(fields.map(control => [control, control.value]));
  const modified = control => control.value !== before.get(control);
  const dirty = () => fields.some(modified);
  const register = canRegisterAt(s) ? h("button", { class: "btn slot-register", type: "button" }, "이 시간에 예약 등록") : null;
  const registerHint = h("p", { class: "hint", role: "status", hidden: true }, "수정 내용을 저장한 뒤 예약하세요.");
  if (register) {
    const sync = () => {
      register.disabled = dirty();
      registerHint.hidden = !register.disabled;
    };
    fields.forEach(control => {
      control.addEventListener("input", sync);
      control.addEventListener("change", sync);
    });
  }
  const panel = h("div", { class: "slot-edit" },
    h("p", {}, h("strong", {}, fmtDateTime(s.start_at)), ` · 예약 ${booked}명`),
    register, registerHint,
    booked ? h("p", { class: "warn" }, "예약자가 있는 상담은 시작·종료 시각을 변경할 수 없습니다.") : null,
    field("시작 시각 (한국시간)", startAt), field("종료 시각 (한국시간)", endAt),
    h("div", { class: "booking-time-fields" }, field("유형", kind), field("정원", cap)), field("장소", loc),
    field("학생 안내", note, "이 시간을 보는 모든 학생에게 공개됩니다."));
  const r = await modal("상담 시간 수정", close => {
    register?.addEventListener("click", () => { if (!dirty()) close("register"); });
    return panel;
  }, [
    { label: "닫기", value: null },
    { label: "이 시간 취소", danger: true, value: "cancel" },
    { label: "저장", primary: true, handler: async () => {
      if (fields.some(control => !control.reportValidity())) return false;
      try {
        panel.inert = true;
        await patch(`/api/slots/${s.id}`, { kind: kind.value, capacity: +cap.value,
          location: loc.value, note: note.value, expected_revision: s.revision,
          ...(!booked && modified(startAt) ? { start_at: kstInputToIso(startAt.value) } : {}),
          ...(!booked && modified(endAt) ? { end_at: kstInputToIso(endAt.value) } : {}) });
        toast("저장했습니다", "success");
        return true;
      } catch (e) { errorToast(e); return false; }
      finally { panel.inert = false; }
    } },
  ], { focusDialog: true, beforeClose: value => value === true || !dirty() ||
    window.confirm("저장하지 않은 상담 시간 수정 내용을 버릴까요?") });
  if (r === "register") return bookAtSlot(s);
  if (r === "cancel") {
    let reason = "";
    if (booked > 0) {
      reason = await promptText("상담 시간 취소", `예약된 학생 ${booked}명의 예약도 함께 취소됩니다. 사유를 입력하세요.`, { required: true });
      if (reason === null) return;
    } else if (!(await confirmAction("상담 시간 취소", "이 상담 시간을 취소할까요?", "취소하기", true))) return;
    try {
      const ids = bookings.filter(b => b.slot.id === s.id && b.status === "booked").map(b => b.id);
      if (ids.length !== booked) {
        toast("예약 인원이 변경되어 취소하지 않았습니다. 최신 명단을 확인하세요.", "error");
        await draw(root);
        return;
      }
      const res = await post(`/api/slots/${s.id}/cancel`, {
        force: booked > 0, reason, expected_revision: s.revision, expected_booking_ids: ids,
      });
      toast(`취소했습니다${res.cancelled_bookings ? ` (예약 ${res.cancelled_bookings}건 취소)` : ""}`, "success");
    } catch (e) { errorToast(e); }
  }
  const reveal = revealCreated;
  revealCreated = false;
  await draw(root, reveal);
}


async function openSlot(root, slot, bookings) {
  if (!bookings.some(b => b.slot.id === slot.id)) return editSlot(root, slot, bookings);
  const choice = await modal("상담 일정", h("p", {}, `${fmtDateTime(slot.start_at)} · 예약 ${slot.capacity - slot.remaining}명`), [
    { label: "닫기", value: null }, { label: "시간·장소 설정", value: "slot" },
    ...(canRegisterAt(slot) ? [{ label: "이 시간에 예약 등록", value: "register" }] : []),
    { label: "예약 상세", primary: true, value: "booking" },
  ]);
  if (choice === "register") return bookAtSlot(slot);
  if (choice === "slot") await editSlot(root, slot, bookings);
  if (choice === "booking") await showStaffSlot(root, slot, bookings, false, () => { clearCalendarCache(); return draw(root); });
}
