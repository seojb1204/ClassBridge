import { preference, savePreference } from "../preferences.js";
import { prefetchWeeks } from "../calendar-prefetch.js";
import { availableDaysPanel, loadAvailableDays } from "../components/available-days.js";
// 학생: 상담 시간표 보기 · 예약 · 변경
import { calendarGet as get, clearCalendarCache, post } from "../api.js";
import { announcementPanel, loadAnnouncement } from "../components/announcement.js";
import { isMobile, onLayoutChange, calendarLegend, renderCalendar, revealSelectedDay, weekNav } from "../components/week-calendar.js";
import { fmtDateTime, fmtDateTimeRange, kstParts, mondayOf, todayKst } from "../time.js";
import { errorToast, field, h, modal, mount, select, toast } from "../ui.js";
import { state } from "../state.js";
import { watchRefresh } from "../live-refresh.js";

let weekStart = null;
let selectedDay = null;
let detach = null;
let drawVersion = 0;
let mobileView = "list";

export async function render(root) {
  mobileView = preference("student-calendar-view", "list");
  clearCalendarCache(); // Fresh route entry; week-to-week draws still reuse prefetch.
  if (!weekStart) {
    weekStart = mondayOf(todayKst());
    selectedDay = todayKst();
    // On the first visit, show the earliest actually available appointment.
    const upcoming = await get(`/api/slots?start=${todayKst()}&days=30`);
    const first = upcoming.find((s) => s.bookable);
    if (first) {
      selectedDay = kstParts(first.start_at).date;
      weekStart = mondayOf(selectedDay);
    }
  }
  detach?.();
  detach = onLayoutChange(() => draw(root));
  await draw(root);
  watchRefresh(root, () => draw(root), () => {
    const label = root.querySelector('.refresh-status');
    if (label) { label.hidden = false; label.textContent = '예약 현황을 자동으로 갱신하지 못했습니다. 연결을 확인한 뒤 화면을 새로고침해 주세요.'; }
  });
}

async function draw(root, revealDay = false) {
  if (location.hash !== "#/booking") return;
  const version = ++drawVersion, path = location.hash;
  // Do not let a quick tap select a slot from the previous date while loading.
  root.querySelectorAll("button[data-slot-id]").forEach((button) => { button.disabled = true; });
  const [slots, mine, policy, announcement, availableDays, lectures] = await Promise.all([
    get(`/api/slots?start=${weekStart}&days=7`),
    get("/api/bookings/mine"),
    get("/api/booking-policy"),
    loadAnnouncement(), loadAvailableDays(),
    get(`/api/lectures/calendar?start=${weekStart}&days=7`),
  ]);
  if (version !== drawVersion || location.hash !== path) return;
  const active = mine.find((b) => b.status === "booked");
  // Calendar first: the page refreshes itself (30s, focus, tab return), so no
  // manual refresh row; the booking guide moves below the calendar.
  const compactList = isMobile() && mobileView === 'list';
  const dates = availableDaysPanel(availableDays, (day) => { weekStart = mondayOf(day); selectedDay = day; draw(root, true); });
  mount(root,
    h("div", { class: "page-head" }, h("h1", {}, "상담 예약")),
    h("p", { class: "muted refresh-status", role: "status", hidden: true }),
    announcementPanel(announcement),
    compactList ? null : dates,
    active ? h("div", { class: "notice booking-active", role: "status" }, "예약 확정: ",
      h("strong", {}, fmtDateTimeRange(active.slot.start_at, active.slot.end_at)),
      " · 다른 ‘예약 가능’ 시간을 누르면 취소 없이 변경됩니다. ",
      h("a", { href: "#/my-bookings" }, "예약 내역")) : null,
    compactList ? null : calendarLegend(true),
    renderCalendar({ navigation: weekNav(weekStart, (w) => { weekStart = w; selectedDay = w; draw(root); }), studentBooking: true, weekStart, slots: [...slots, ...lectures].sort((a, b) => a.start_at.localeCompare(b.start_at)), selectedDay, mobileView,
      onTimeSelect: () => toast("이 시간에는 예약 가능한 상담이 없습니다. 등록된 상담 시간을 선택해 주세요."),
      onWeekChange: (w) => { weekStart = w; selectedDay = w; return draw(root); },
      onViewChange: (mode) => { mobileView = mode; savePreference("student-calendar-view", mode); draw(root); },
      onDay: (d) => { selectedDay = d; draw(root, true); },
      onSlot: (s) => openSlot(root, s, active, policy) }),
    compactList ? h("details", {class: "other-available-days"}, h("summary", {}, "다른 예약 가능 날짜"), dates) : null,
    h("details", { class: "booking-guide" }, h("summary", {}, "예약 방법·마감 시간"),
      h("p", {}, `‘예약 가능’ 시간을 눌러 예약하세요. 앞으로 ${policy.booking_window_days}일 이내 상담을 ` +
        `시작 ${policy.booking_deadline_minutes}분 전까지 신규 예약할 수 있습니다. 기존 예약의 시간 변경에는 이 ${policy.booking_window_days}일 범위 제한이 없습니다. 취소·변경은 시작 ${policy.booking_deadline_minutes}분 전까지 가능합니다. 변경할 때는 기존 상담과 새 상담 모두 이 마감을 충족해야 합니다.`)),
  );
  if (revealDay) revealSelectedDay(root);
  prefetchWeeks(weekStart, ['slots', 'lectures/calendar']);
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
    const result = await modal("내 상담 예약", h("div", { class: "booking-detail" },
      h("p", {}, h("strong", {}, fmtDateTimeRange(s.start_at, s.end_at))),
      h("p", { class: "muted" }, "예약 확정 · " + (s.kind === "group" ? "단체 상담" : "개인 상담")),
      h("p", {}, `예약 취소는 상담 시작 ${policy.booking_deadline_minutes}분 전까지 가능합니다. 이 예약을 취소하시겠습니까?`)), [
      { label: "돌아가기", value: null },
      { label: "예약 취소", danger: true, handler: async () => {
        try {
          await post(`/api/bookings/${active.id}/cancel`, { expected_slot_id: s.id });
          return true;
        } catch (e) { errorToast(e); return false; }
      } },
    ]);
    if (result === true) {
      toast("예약을 취소했습니다.", "success");
      await draw(root);
    }
    return;
  }
  if (!s.bookable) { toast(s.reason || "예약할 수 없는 시간입니다", "error"); return; }
  const topic = h("textarea", { rows: 3, maxlength: 500, placeholder: "상담 받고 싶은 내용 (선택)" });
  const applicantName = h("input", { type: "text", maxlength: 100, placeholder: "학생 이름",
    value: state.me?.name || "" });
  const studentNumber = h("input", { type: "text", maxlength: 30, placeholder: "학번 (별도 확인하지 않음)" });
  const grade = select([["", "선택 안 함"], ["1", "1학년"], ["2", "2학년"], ["3", "3학년"], ["4", "4학년"]]);
  const consultationType = select([["career", "진로"], ["employment", "취업"], ["academics", "학업"],
    ["campus", "학교생활"], ["other", "기타"]]);
  const consultationMode = select([["in_person", "대면"], ["online", "온라인"]]);
  const info = h("div", {},
    h("p", {}, h("strong", {}, fmtDateTimeRange(s.start_at, s.end_at)), ` (${s.kind === "group" ? `단체 · 남은 자리 ${s.remaining}` : "개인 상담"})`),
    s.location ? h("p", { class: "muted" }, `장소: ${s.location}`) : null,
    s.note ? h("p", { class: "muted" }, s.note) : null,
    active ? h("div", { class: "notice" },
      h("p", {}, `변경 전: ${fmtDateTimeRange(active.slot.start_at, active.slot.end_at)}`),
      h("p", {}, `변경 후: ${fmtDateTimeRange(s.start_at, s.end_at)}`),
      h("p", {}, "예약을 취소하거나 새로 만들지 않고 기존 예약의 시간만 변경합니다. 상담 내용은 유지됩니다."),
      h("p", { class: "muted" }, `기존 상담과 새 상담 모두 시작 ${policy.booking_deadline_minutes}분 전까지 변경할 수 있습니다.`))
      : h("div", {}, field("이름", applicantName), field("학번", studentNumber),
        field("학년", grade), field("상담 유형", consultationType),
        field("상담 방식", consultationMode), field("상담 내용", topic),
        h("p", { class: "muted" }, "학업·진로·취업 상담에 필요한 내용만 입력해 주세요. 건강·심리 상태 등 민감한 개인정보는 입력하지 마세요.")));
  const result = await modal(active ? "예약 변경" : "상담 예약", info, [
    { label: "닫기", value: null },
    { label: active ? "이 시간으로 변경" : "예약하기", primary: true, handler: async () => {
      try {
        if (active) await post(`/api/bookings/${active.id}/reschedule`, {
          new_slot_id: s.id, expected_slot_id: active.slot.id, expected_new_slot_revision: s.revision,
        });
        else await post("/api/bookings", {
          slot_id: s.id, expected_slot_revision: s.revision, topic: topic.value, applicant_name: applicantName.value,
          student_number: studentNumber.value, grade: grade.value ? +grade.value : null,
          consultation_type: consultationType.value, consultation_mode: consultationMode.value,
        });
        return true;
      } catch (e) {
        if (e.code === "slot_full") toast("다른 학생이 먼저 예약했습니다. 가능한 시간을 다시 선택해 주세요.", "error");
        else errorToast(e);
        if (["slot_full", "slot_changed", "booking_changed", "cancel_deadline", "booking_deadline",
          "active_booking_exists", "slot_past", "not_found"].includes(e.code) || e.status === 0) {
          await draw(root); return null;
        }
        return false;
      }
    } },
  ], { closeOnBack: true });
  if (result === true) {
    toast(active ? "예약이 변경되었습니다." : "예약이 완료되었습니다.", "success");
    await draw(root);
  }
}

