import { preference, savePreference } from "../preferences.js";
import { prefetchWeeks } from "../calendar-prefetch.js";
import { availableDaysPanel, loadAvailableDays } from "../components/available-days.js";
// 학생: 상담 시간표 보기 · 예약 · 변경
import { calendarGet as get, clearCalendarCache, saveBooking } from "../api.js";
import { announcementPanel, loadAnnouncement } from "../components/announcement.js";
import { bookingDeadline } from "../components/booking-deadline.js";
import { updateButton } from "../components/booking-updates.js";
import { isMobile, onLayoutChange, calendarLegend, renderCalendar, revealSelectedDay, weekNav } from "../components/week-calendar.js";
import { fmtDateTime, fmtAppointment, kstParts, mondayOf, todayKst } from "../time.js";
import { errorToast, field, h, modal, mount, select, toast } from "../ui.js";
import { state } from "../state.js";
import { watchRefresh } from "../live-refresh.js";

let weekStart = null;
let selectedDay = null;
let detach = null;
let drawVersion = 0;
let mobileView = "list";
// Only the current view retains a failed attempt, never Web Storage or another account.
const pendingDraft = new WeakMap();
const staleCodes = new Set(["slot_full", "slot_changed", "booking_changed", "cancel_deadline",
  "booking_deadline", "active_booking_exists", "slot_past", "not_found", "bad_transition"]);

export function selectNextAvailable() { weekStart = null; }

export async function render(root) {
  mobileView = preference("student-calendar-view", "list");
  clearCalendarCache(); // Fresh route entry; week-to-week draws still reuse prefetch.
  if (!weekStart) {
    // Use server dates, including configured windows >30 days and unrestricted moves.
    const [days, mine] = await Promise.all([loadAvailableDays(), get("/api/bookings/mine")]);
    if (!root.isConnected) return;
    const active = mine.find(b => b.status === "booked");
    selectedDay = days?.[0]?.[0] || (active ? kstParts(active.slot.start_at).date : todayKst());
    weekStart = mondayOf(selectedDay);
  }
  detach?.();
  detach = onLayoutChange(() => draw(root));
  await draw(root);
  watchRefresh(root, () => {
    clearCalendarCache();
    return draw(root, false, true);
  });
}

async function draw(root, revealDay = false, background = false) {
  if (!root.isConnected || location.hash !== "#/booking") return;
  const version = ++drawVersion, path = location.hash;
  // Do not let a quick tap select a slot from the previous date while loading.
  if (!background) root.querySelectorAll("button[data-slot-id], button.day-head").forEach(button => { button.disabled = true; });
  let data;
  try {
    data = await Promise.all([
      get(`/api/slots?start=${weekStart}&days=7`),
      get("/api/bookings/mine"), get("/api/booking-policy"),
      loadAnnouncement(), loadAvailableDays(),
      get(`/api/lectures/calendar?start=${weekStart}&days=7`),
    ]);
  } catch (error) {
    if (version !== drawVersion || !root.isConnected || location.hash !== path) return;
    const retry = h("button", { class: "btn", onclick: () => {
      clearCalendarCache();
      draw(root, revealDay);
    } }, "다시 시도");
    const status = h("div", { class: "refresh-status error-box", role: "alert" },
      h("p", {}, "최신 예약 현황을 불러오지 못했습니다. " + error.message), retry);
    const previous = root.querySelector(".refresh-status");
    if (previous) previous.replaceWith(status);
    else mount(root, h("h1", {}, "상담 예약"), status);
    if (!background) retry.focus();
    return;
  }
  if (version !== drawVersion || !root.isConnected || location.hash !== path) return;
  if (background && document.querySelector('#modal-root [role="dialog"]')) return;
  const [slots, mine, policy, announcement, availableDays, lectures] = data;
  const active = mine.find((b) => b.status === "booked");
  const unread = mine.filter(b => b.unread_update && b.latest_update_id);
  const review = booking => updateButton(root, booking, () => {
    clearCalendarCache();
    return draw(root);
  }, "예약 알림 확인");
  if (active) pendingDraft.delete(root);
  // Calendar first: the page refreshes itself (30s, focus, tab return), so no
  // manual refresh row; the booking guide moves below the calendar.
  const compactList = isMobile() && mobileView === 'list';
  const closed = active?.can_change === false;
  const previousOpen = [...root.querySelectorAll("details[open]:not(.announcement-panel)")].map(el => el.className);
  const focusId = background && root.contains(document.activeElement) ? document.activeElement.dataset.slotId : null;
  const dates = availableDaysPanel(availableDays, (day) => { weekStart = mondayOf(day); selectedDay = day; draw(root, true); });
  mount(root,
    h("div", { class: "page-head" }, h("h1", {}, "상담 예약")),
    h("p", { class: "muted refresh-status", role: "status", hidden: true }),
    pendingDraft.has(root) ? h("div", { class: "notice booking-draft", role: "status", tabindex: -1 },
      h("span", {}, "다른 시간을 선택하면 입력한 내용을 이어서 쓸 수 있습니다."),
      h("button", { class: "btn small", onclick: () => { pendingDraft.delete(root); draw(root); } }, "입력 지우기")) : null,
    unread.length > 1 ? h("div", { class: "notice booking-alert", role: "status" },
      h("strong", {}, `확인할 예약 알림 ${unread.length}건`),
      h("a", { class: "btn", href: "#/my-bookings" }, "내 예약에서 확인")) :
    unread.length === 1 && unread[0] !== active ? h("div", { class: "notice booking-alert", role: "status" },
      h("strong", {}, unread[0].status === "cancelled" ? "취소된 예약 · " : "지난 예약 · ",
        fmtAppointment(unread[0].slot.start_at, unread[0].slot.end_at)), review(unread[0])) : null,
    announcementPanel(announcement, root.querySelector(".announcement-panel")),
    active ? h("div", { class: "notice booking-active", role: "status", tabindex: -1 },
      h("div", { class: "booking-confirmed" }, h("strong", {}, "예약 확정 · ", fmtAppointment(active.slot.start_at, active.slot.end_at)),
        h("a", { href: "#/my-bookings" }, "예약 내역")),
      bookingDeadline(active),
      active.unread_update && unread.length === 1 ? h("div", { class: "booking-alert" },
        h("strong", {}, "새 알림이 있습니다"), review(active)) : null,
      !closed && availableDays?.length ? h("span", {}, "다른 시간을 선택하면 취소 없이 변경할 수 있습니다.") : null) : null,
    compactList || closed ? null : dates,
    compactList ? null : calendarLegend(true),
    renderCalendar({ navigation: weekNav(weekStart, (w) => { weekStart = w; selectedDay = w; draw(root); }),
      studentBooking: true, changesClosed: closed, noAvailability: availableDays?.length === 0, weekStart,
      slots: [...slots, ...lectures].sort((a, b) => a.start_at.localeCompare(b.start_at)), selectedDay, mobileView,
      onTimeSelect: () => toast("이 시간에는 예약 가능한 상담이 없습니다. 등록된 상담 시간을 선택해 주세요."),
      onWeekChange: (w) => { weekStart = w; selectedDay = w; return draw(root); },
      onViewChange: (mode) => { mobileView = mode; savePreference("student-calendar-view", mode); draw(root); },
      onDay: (d) => { selectedDay = d; draw(root, true); },
      onSlot: (s) => openSlot(root, s, active, policy) }),
    compactList && !closed && availableDays?.length !== 0 ? (availableDays?.length
      ? h("details", {class: "other-available-days"}, h("summary", {}, "다른 예약 가능 날짜"), dates)
      : dates) : null,
    h("details", { class: "booking-guide" }, h("summary", {}, "예약 방법·마감 시간"),
      h("p", {}, `‘예약 가능’ 시간을 눌러 예약하세요. 앞으로 ${policy.booking_window_days}일 이내 상담을 ` +
        `시작 ${policy.booking_deadline_minutes}분 전까지 신규 예약할 수 있습니다. 기존 예약의 시간 변경에는 이 ${policy.booking_window_days}일 범위 제한이 없습니다. 취소·변경은 시작 ${policy.booking_deadline_minutes}분 전까지 가능합니다. 변경할 때는 기존 상담과 새 상담 모두 이 마감을 충족해야 합니다.`)),
  );
  if (background) {
    root.querySelectorAll("details").forEach(el => { if (previousOpen.includes(el.className)) el.open = true; });
    if (focusId) root.querySelector(`[data-slot-id="${CSS.escape(focusId)}"]`)?.focus({ preventScroll: true });
  }
  if (revealDay) revealSelectedDay(root);
  prefetchWeeks(weekStart, ['slots', 'lectures/calendar']);
  return mine;
}

// When a response is lost the write may already have committed. Report only
// the current state from a fresh read, never an assumed outcome or an automatic retry.
export function reportBookingCheck(latest, slotId, cancelledId = null) {
  if (!latest) return; // The current view has its own retry action if reading also failed.
  if (cancelledId != null) {
    const row = latest.find(b => b.id === cancelledId);
    if (row?.status === "cancelled") toast("예약 내역에서 취소를 확인했습니다.");
    else toast(row?.status === "booked" ? "취소가 확인되지 않았습니다. 현재 내역에는 예약이 남아 있습니다."
      : "취소 여부를 확인하지 못했습니다. 최신 예약 내역을 확인해 주세요.", "error");
    return;
  }
  const current = latest.find(b => b.status === "booked");
  if (current?.slot.id === slotId) toast("예약 내역에서 선택한 시간의 예약을 확인했습니다.");
  else toast(current ? "선택한 시간이 아닌 다른 시간에 예약되어 있습니다. 현재 예약을 확인하세요."
    : "예약이 확인되지 않았습니다. 현재 내역에 예약이 없습니다.", "error");
}

async function openSlot(root, s, active, policy) {
  if (s.event_type === "lecture") {
    await modal("강의 시간", h("div", {}, h("p", {}, s.title),
      h("p", {}, `${fmtDateTime(s.start_at)} ~ ${kstParts(s.end_at).time}`),
      s.location ? h("p", {}, `강의실: ${s.location}`) : null,
      h("p", { class: "muted" }, "강의 일정은 조회만 가능합니다. 상담은 등록된 상담 시간을 선택해 주세요.")),
    [{ label: "닫기", value: null }], { closeOnBack: true });
    return;
  }
  if (s.mine) {
    if (active?.slot.id !== s.id) {
      toast("예약 정보가 바뀌었습니다. 최신 예약을 확인하세요.", "error");
      clearCalendarCache();
      await draw(root);
      return;
    }
    const closed = active.can_change === false;
    const result = await modal("내 상담 예약", h("div", { class: "booking-detail" },
      h("p", {}, h("strong", {}, fmtAppointment(s.start_at, s.end_at))),
      h("p", { class: "muted" }, "예약 확정 · " + (s.kind === "group" ? "단체 상담" : "개인 상담")),
      s.location ? h("p", {}, "장소 · ", s.location) : null,
      s.note ? h("p", { class: "pre student-instructions" }, s.note) : null,
      bookingDeadline(active),
      closed ? null : h("p", {}, "이 예약을 취소하시겠습니까?")), [
      { label: closed ? "닫기" : "예약 유지", value: null },
      ...(closed ? [] : [{ label: "예약 취소", danger: true, handler: async () => {
        try {
          await saveBooking({ expected_slot_id: s.id }, active.id, "cancel");
          return true;
        } catch (e) {
          if (e.code === "unknown_booking") return "check";
          errorToast(e);
          return staleCodes.has(e.code) || e.status === 0 ? "refresh" : false;
        }
      } }]),
    ]);
    if (result === true) toast("예약을 취소했습니다.", "success");
    if (result) {
      const latest = await draw(root);
      if (result === "check") reportBookingCheck(latest, s.id, active.id);
    }
    return;
  }
  if (!s.bookable) { toast(s.reason || "예약할 수 없는 시간입니다", "error"); return; }
  const topic = h("textarea", { rows: 2, maxlength: 500, placeholder: "상담 받고 싶은 내용 (선택)" });
  const applicantName = h("input", { type: "text", maxlength: 100, placeholder: "학생 이름",
    value: state.me?.name || "" });
  const studentNumber = h("input", { type: "text", maxlength: 30, placeholder: "학번 입력", autocomplete: "off" });
  const grade = select([["", "선택 안 함"], ["1", "1학년"], ["2", "2학년"], ["3", "3학년"], ["4", "4학년"]]);
  const consultationType = select([["career", "진로"], ["employment", "취업"], ["academics", "학업"],
    ["campus", "학교생활"], ["other", "기타"]]);
  const consultationMode = select([["in_person", "대면"], ["online", "온라인"]]);
  const draft = pendingDraft.get(root);
  if (draft && !active) {
    applicantName.value = draft.applicant_name;
    studentNumber.value = draft.student_number;
    grade.value = draft.grade ?? "";
    topic.value = draft.topic;
    consultationMode.value = draft.consultation_mode;
    consultationType.value = draft.consultation_type;
  }
  const info = h("div", { class: "student-booking-form" },
    active ? null : h("strong", {}, fmtAppointment(s.start_at, s.end_at)),
    h("p", { class: "booking-location" },
      s.kind === "group" ? `단체 상담 · 남은 자리 ${s.remaining}` : "개인 상담", s.location ? " · " + s.location : ""),
    s.note ? h("p", { class: "pre student-instructions" }, s.note) : null,
    active ? h("div", { class: "notice" },
      h("p", {}, `변경 전: ${fmtAppointment(active.slot.start_at, active.slot.end_at)}`),
      h("p", {}, `변경 후: ${fmtAppointment(s.start_at, s.end_at)}`),
      h("p", {}, "예약을 취소하거나 새로 만들지 않고 기존 예약의 시간만 변경합니다. 상담 내용은 유지됩니다."),
      h("p", { class: "muted" }, `기존 상담과 새 상담 모두 시작 ${policy.booking_deadline_minutes}분 전까지 변경할 수 있습니다.`))
      : h("div", { class: "student-booking-fields" }, field("이름", applicantName), field("학번 (선택)", studentNumber),
        field("학년", grade), field("상담 유형", consultationType),
        field("상담 방식", consultationMode), field("상담 내용", topic),
        h("p", { class: "muted privacy-hint" }, "건강·심리 상태 등 민감한 개인정보는 입력하지 마세요.")));
  const result = await modal(active ? "예약 변경" : "상담 예약", info, [
    { label: "닫기", value: null },
    { label: active ? "이 시간으로 변경" : "예약하기", primary: true, handler: async () => {
      const values = { topic: topic.value, applicant_name: applicantName.value,
        student_number: studentNumber.value, grade: grade.value ? +grade.value : null,
        consultation_type: consultationType.value, consultation_mode: consultationMode.value };
      try {
        if (active) await saveBooking({
          new_slot_id: s.id, expected_slot_id: active.slot.id, expected_new_slot_revision: s.revision,
        }, active.id, "reschedule");
        else await saveBooking({
          slot_id: s.id, expected_slot_revision: s.revision, ...values,
        });
        pendingDraft.delete(root);
        return true;
      } catch (e) {
        if (e.code === "slot_full") toast("다른 학생이 먼저 예약했습니다. 가능한 시간을 다시 선택해 주세요.", "error");
        else if (e.code !== "unknown_booking") errorToast(e);
        if (staleCodes.has(e.code) || e.status === 0) {
          if (!active) pendingDraft.set(root, values);
          return e.code === "unknown_booking" ? "check" : "refresh";
        }
        return false;
      }
    } },
  ], { closeOnBack: true, focusDialog: true });
  if (result === "refresh" || result === "check") {
    const latest = await draw(root);
    if (result === "check") reportBookingCheck(latest, s.id);
    const draftNotice = root.querySelector(".booking-draft, .booking-active");
    if (draftNotice?.isConnected) {
      draftNotice.focus({ preventScroll: true });
      window.scrollTo({ top: 0, behavior: "instant" });
    }
    return;
  }
  if (result === true) {
    toast(active ? "예약이 변경되었습니다." : "예약이 완료되었습니다.", "success");
    await draw(root);
    const confirmed = root.querySelector(".booking-active");
    if (confirmed?.isConnected) {
      confirmed.focus({ preventScroll: true });
      window.scrollTo({ top: 0, behavior: "instant" });
    }
  }
}

