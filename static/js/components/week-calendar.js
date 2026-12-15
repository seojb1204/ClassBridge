// PC·모바일 주간 시간표 / 모바일 일별 목록 공용 컴포넌트.
import { addDays, fmtDate, fmtTime, kstParts, mondayOf, todayKst } from "../time.js";
import { h, errorToast, modal } from "../ui.js";

const MOBILE = window.matchMedia("(max-width: 720px)");
const DAYS = ["월", "화", "수", "목", "금", "토", "일"];
const visitedCalendarRoutes = new Set();
const STEP = 15; // 분 단위 행 높이
let hintSequence = 0;

export function isMobile() { return MOBILE.matches; }

export function revealSelectedDay(root) {
  if (!isMobile()) return;
  const title = (root.querySelector(".daily-title") || root.querySelector(".week-nav strong")), path = location.hash;
  if (!title) return;
  requestAnimationFrame(() => {
    if (!title.isConnected || location.hash !== path) return;
    const headerHeight = document.querySelector(".topbar")?.getBoundingClientRect().height || 0;
    title.focus({ preventScroll: true });
    window.scrollTo({ top: Math.max(0, window.scrollY + title.getBoundingClientRect().top - headerHeight - 12),
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  });
}

function dayCount(o, slots) {
  return o.dayCountMode === "booked"
    ? slots.filter(s => s.event_type !== "lecture" && s.status !== "cancelled").reduce((sum, s) => sum + (s.bookingCount || 0), 0)
    : slots.filter(s => s.bookable === true).length;
}

// Both the timetable and notification calendar use the same active headcount
// and retain completed attendees for record lookup.
export function staffCalendarSlots(slots, bookings) {
  const bySlot = new Map();
  for (const b of bookings) {
    if (b.status === "cancelled") continue;
    if (!bySlot.has(b.slot.id)) bySlot.set(b.slot.id, []);
    bySlot.get(b.slot.id).push(b);
  }
  return slots.map(slot => {
    const related = bySlot.get(slot.id) || [];
    const count = related.filter(b => b.status === "booked").length;
    return { ...slot, bookingCount: count,
      managerState: slot.status === "cancelled" ? null : count ? "reserved" : slot.bookable ? "free" : null,
      staffBookingNames: related.map(b => b.applicant_name || b.student_name || "이름 미입력").join(", ") };
  });
}

export function onLayoutChange(cb) {
  const route = location.hash;
  const update = () => { if (location.hash === route) cb(); };
  const detach = () => {
    MOBILE.removeEventListener("change", update);
    window.removeEventListener("hashchange", detach);
  };
  MOBILE.addEventListener("change", update);
  window.addEventListener("hashchange", detach, { once: true });
  return detach;
}

// Display-only interval subtraction. Keep original events for detail/edit actions.
export function consultationFirstEvents(events) {
  const consultations = events.filter(s => s.event_type !== "lecture" && s.status !== "cancelled");
  return events.flatMap(event => {
    if (event.event_type !== "lecture") return [event];
    let parts = [[Date.parse(event.start_at), Date.parse(event.end_at)]];
    for (const consultation of consultations) {
      const from = Date.parse(consultation.start_at), to = Date.parse(consultation.end_at);
      parts = parts.flatMap(([start, end]) => {
        if (to <= start || from >= end) return [[start, end]];
        return [...(start < from ? [[start, from]] : []), ...(to < end ? [[to, end]] : [])];
      });
    }
    if (parts.length === 1 && parts[0][0] === Date.parse(event.start_at)
        && parts[0][1] === Date.parse(event.end_at)) return [event];
    return parts.map(([start, end]) => ({...event, originalSlot: event,
      start_at: new Date(start).toISOString(), end_at: new Date(end).toISOString()}));
  });
}

function slotClass(s) {
  if (s.event_type === "lecture") return "slot lecture";
  if (s.managerState === "reserved") return "slot reserved";
  if (s.status === "cancelled") return "slot cancelled";
  if (s.mine) return "slot mine";
  if (s.bookable === false && s.reason) return "slot closed";
  return "slot open";
}

function slotLabel(s) {
  if (s.event_type === "lecture") return s.title;
  if (s.staffBookingNames) return s.reason === "마감"
    ? s.staffBookingNames : `${s.staffBookingNames} · ${s.reason || "예약"}`;
  if (s.managerState === "reserved") return `예약 ${s.bookingCount}/${s.capacity}명`;
  if (s.managerState === "free") return "상담 가능";
  const kind = s.kind === "group" ? `단체 · 남은 ${s.remaining}/${s.capacity}` : "개인";
  if (s.status === "cancelled") return "취소됨";
  if (s.mine) return `내 예약 · ${kind}`;
  if (s.reason) return `${s.reason} · ${kind}`;
  return `예약 가능 · ${kind}`;
}

/**
 * @param {object} o
 * @param {string} o.weekStart 월요일 (YYYY-MM-DD, KST)
 * @param {Array} o.slots 서버 SlotOut 배열
 * @param {(slot)=>void} o.onSlot 클릭 핸들러
 * @param {string} [o.selectedDay] 모바일에서 선택한 날짜
 * @param {(day)=>void} [o.onDay]
 * @param {(slot)=>Node|null} [o.extra] 슬롯 카드에 추가로 붙일 노드
 * @param {boolean} [o.mobileListOnly] 모바일에서 목록만 표시
 * @param {"week"|"list"|"timeline"} [o.mobileView] 모바일 보기
 * @param {(week:string)=>Promise<void>|void} [o.onWeekChange] 주 이동
 * @param {(mode:string)=>void} [o.onViewChange] 모바일 보기 전환
 */
function isWeekend(day) {
  return ["토", "일"].includes(kstParts(`${day}T12:00:00+09:00`).weekday);
}

function legacyWeekendEvents(o) {
  const events = o.slots.filter(s => isWeekend(kstParts(s.start_at).date));
  if (!events.length) return null;
  return h("section", { class: "legacy-weekend-events", "aria-label": "기존 주말 일정" },
    h("h3", {}, "기존 주말 일정"),
    h("p", { class: "hint" }, "새 주말 예약·강의 등록은 제한됩니다. 기존 일정은 확인하거나 취소할 수 있습니다."),
    ...events.map(s => h("button", { type: "button", class: "btn legacy-weekend-event",
      onclick: () => o.onSlot(s.originalSlot || s), dataset: { slotId: s.id, eventType: s.event_type === "lecture" ? "lecture" : "consultation" } },
      `${fmtDate(kstParts(s.start_at).date)} ${fmtTime(s.start_at)}–${fmtTime(s.end_at)} · ${slotLabel(s)}`)));
}

export function calendarLegend(student = false) {
  const items = student
    ? [["open", "예약 가능"], ["mine", "내 예약"], ["closed", "마감·불가"], ["lecture", "강의"]]
    : [["open", "상담 가능"], ["reserved", "예약됨"], ["closed", "마감·불가"], ["lecture", "강의"]];
  return h("div", { class: "legend", role: "group", "aria-label": "달력 상태 색상 안내" },
    ...items.map(([kind, label]) => h("span", { class: `lg ${kind}` }, label)));
}

export function renderCalendar(o) {
  const byDay = {};
  for (const s of o.slots) (byDay[kstParts(s.start_at).date] ||= []).push(s);
  const visible = { ...o, slots: o.slots.filter(s => !isWeekend(kstParts(s.start_at).date)) };
  return h("div", { class: "week-surface" }, isMobile() ? renderMobile(visible, byDay) : h("div", {}, o.navigation, renderWeekly(visible, byDay)), legacyWeekendEvents(o));
}

// Keep the same event data and detail handlers in every view. Mobile defaults
// to the role-specific choice; list mode provides readable event details.
function renderMobile(o, byDay) {
  const mode = ["week", "list", "timeline"].includes(o.mobileView) ? o.mobileView : "week";
  const toggle = o.simplified ? null : h("div", { class: "mobile-view-toggle calendar-view-switch", role: "group", "aria-label": "일정 보기 방식" },
    ...[["week", "달력형"], ["list", "목록형"]].map(([value, label]) =>
      h("button", { type: "button", class: mode === value ? "btn primary" : "btn",
        "aria-pressed": String(mode === value), onclick: () => o.onViewChange?.(value) }, label)));
  if (mode === "list" || mode === "timeline") {
    return h("div", { class: "mobile-calendar" }, toggle, o.navigation,
      renderDaily({ ...o, mobileListOnly: mode === "list", hideViewToggle: true }, byDay));
  }
  const days = Array.from({ length: 5 }, (_, i) => addDays(o.weekStart, i));
  return h("div", { class: "mobile-calendar calendar-week" }, toggle, o.navigation,
    o.navigation ? null : h("h3", { class: "daily-title calendar-grid-title", tabindex: "-1" }, `${fmtDate(o.weekStart)} – ${fmtDate(days[4])}`),
    o.simplified ? null : h("details", { class: "calendar-help" }, h("summary", {}, "시간표 사용 안내"), h("p", {}, "좌우로 밀어 주 이동 · 작은 일정은 목록형에서 크게 볼 수 있어요.")),
    renderWeekly({ ...o, gridDays: days, compactGrid: true }, byDay));
}

const minutes = s => (Date.parse(s.end_at) - Date.parse(s.start_at)) / 60000;

// Keep the exact time axis. One button for consecutive short appointments opens
// a list of their original IDs. Never include a gap, lecture or cancelled time.
function calendarRuns(events) {
  const runs = [];
  const short = s => s.event_type !== "lecture" && s.status !== "cancelled" && minutes(s) < 20;
  for (const slot of [...events].sort((a, b) => Date.parse(a.start_at) - Date.parse(b.start_at))) {
    const run = runs.at(-1), last = run?.at(-1);
    if (last && short(last) && short(slot) && Date.parse(last.end_at) === Date.parse(slot.start_at)) {
      run.push(slot);
    } else runs.push([slot]);
  }
  return runs;
}

async function chooseTime(o, day, items, archived = []) {
  const route = location.hash;
  const selection = await modal(`${fmtDate(day)} 일정`, close => {
    const row = s => h("button", { type: "button", class: `day-option ${slotClass(s)}`,
      dataset: { slotId: s.id, eventType: s.event_type === "lecture" ? "lecture" : "consultation" },
      disabled: o.studentBooking && !s.bookable && !s.mine && s.event_type !== "lecture",
      onclick: () => close(s) },
      h("span", { class: "slot-time" }, `${fmtTime(s.start_at)}–${fmtTime(s.end_at)}`),
      h("span", { class: "slot-meta" },
        s.event_type === "lecture" ? "강의 · " : "", slotLabel(s),
        s.location ? h("small", {}, s.location) : null));
    const overlap = items.some(l => l.event_type === "lecture" && items.some(s =>
      s.event_type !== "lecture" && s.status !== "cancelled" && Date.parse(l.start_at) < Date.parse(s.end_at)
        && Date.parse(l.end_at) > Date.parse(s.start_at)));
    return h("div", { class: "day-picker" },
      overlap ? h("p", { class: "hint" }, "강의와 겹치는 시간은 시간표에 상담이 우선 표시됩니다.") : null,
      items.map(row),
      archived.length ? h("details", {}, h("summary", {}, `취소한 빈 시간 ${archived.length}건`),
        h("p", { class: "hint" }, "예약 이력이 없는 시간만 선택해 삭제할 수 있습니다."),
        archived.map(row)) : null);
  }, [{ label: "닫기", value: null }], { focusDialog: true, closeOnBack: true });
  if (selection && location.hash === route) await o.onSlot(selection);
}

function runButton(o, run, a, b) {
  const booked = dayCount(o, run);
  const mine = run.find(s => s.mine);
  const sample = mine || run.find(s => s.managerState === "reserved") || run.find(s => s.bookable) || run[0];
  const piece = minutes(run[0]);
  const count = run.every(s => minutes(s) === piece) ? `${piece}분 × ${run.length}` : `상담 ${run.length}건`;
  const state = o.dayCountMode === "booked" ? `예약 ${booked}명` : mine ? "내 예약" : `${booked}건 가능`;
  const time = `${a.time}–${b.time}`;
  return h("button", { type: "button", class: `${slotClass(sample)} compact-group`,
    "aria-haspopup": "dialog", "aria-label": `${fmtDate(a.date)} ${time} ${count} · ${state} · 시간 선택`,
    onclick: () => chooseTime(o, a.date, run).catch(errorToast),
    dataset: { slotId: run[0].id, slotIds: run.map(s => s.id).join(" "), eventType: "consultation" } },
    h("span", { class: "slot-time" }, a.time, h("span", { class: "slot-time-end" }, `–${b.time}`)),
    h("strong", { class: "group-size" }, count),
    h("span", { class: "slot-meta" }, state));
}

// One tab stop for the blank part of the timetable. Real events and day
// selectors remain normal buttons, without 25–120 empty stops in front of them.
function blankTimeKeys() {
  const cells = [];
  let active;
  return {
    add(cell, column, hour) {
      const index = cells.length;
      cells.push({ cell, column, hour });
      cell.tabIndex = index ? -1 : 0;
      active ||= cell;
      cell.onfocus = () => {
        active.tabIndex = -1;
        active = cell;
        cell.tabIndex = 0;
      };
      cell.onkeydown = event => {
        if (event.altKey || event.ctrlKey || event.metaKey) return;
        let next = index;
        switch (event.key) {
          case "Home": next = 0; break;
          case "End": next = cells.length - 1; break;
          case "ArrowRight": if (cells[next + 1]?.hour === hour) next++; break;
          case "ArrowLeft": if (cells[next - 1]?.hour === hour) next--; break;
          case "ArrowUp": case "ArrowDown": {
            const step = event.key === "ArrowUp" ? -1 : 1;
            do { next += step; } while (cells[next] && cells[next].column !== column);
            break;
          }
          default: return;
        }
        event.preventDefault();
        cells[next]?.cell.focus();
      };
    },
  };
}

function renderWeekly(o, byDay) {
  const displayByDay = {};
  const occupied = new Map();
  for (const slot of consultationFirstEvents(o.slots)) {
    const start = kstParts(slot.start_at), end = kstParts(slot.end_at);
    (displayByDay[start.date] ||= []).push(slot);
    if (!o.onTimeSelect) continue;
    const from = start.hour * 60 + start.minute;
    const until = end.date !== start.date ? 1440 : end.hour * 60 + end.minute;
    const busy = occupied.get(start.date) || new Set();
    for (let t = Math.ceil(from / STEP) * STEP; t < until; t += STEP) busy.add(t);
    occupied.set(start.date, busy);
  }
  const days = o.gridDays || Array.from({ length: 5 }, (_, d) => addDays(o.weekStart, d));
  const rowPx = o.compactGrid ? 24 : 18;
  // The pixel size of a 15-minute interval must NOT change with the
  // consultation duration or the number of slots in the displayed week.
  // Keep 11:00–16:00 visible even for an empty or sparsely populated week.
  let minH = 11, maxH = 16;
  if (o.slots.length) {
    const starts = o.slots.map((s) => kstParts(s.start_at).hour);
    const ends = o.slots.map((s) => {
      const p = kstParts(s.end_at);
      return p.hour + (p.minute ? 1 : 0);
    });
    minH = Math.max(0, Math.min(11, Math.min(...starts) - 1));
    maxH = Math.min(24, Math.max(16, Math.max(...ends) + 1));
  }
  const rows = ((maxH - minH) * 60) / STEP;
  // This CSS layout contains overlapping intervals and independent buttons,
  // not a table of cells with the ARIA grid interaction model.
  const grid = h("div", { class: "week-grid", role: "group", "aria-label": "달력형 주간 시간표" });
  const blankKeys = blankTimeKeys();
  const dayLabels = days.map(fmtDate);
  const hintId = `calendar-keys-${++hintSequence}`;
  const clock = n => `${String(Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}`;
  grid.style.gridTemplateRows = `auto repeat(${rows}, ${rowPx}px)`;
  grid.style.gridTemplateColumns = `${o.compactGrid ? 36 : 56}px repeat(${days.length}, minmax(0, 1fr))`;
  grid.append(h("div", { class: "corner" }));
  for (let d = 0; d < days.length; d++) {
    const day = days[d];
    const weekday = kstParts(`${day}T12:00:00+09:00`).weekday;
    const items = byDay[day] || [];
    const archived = (o.cleanupSlots || []).filter(s => kstParts(s.start_at).date === day);
    const hasEvents = items.length || archived.length;
    const summary = o.dayCountMode === "booked" ? `예약 ${dayCount(o, items)}명` : "";
    const head = h(hasEvents ? "button" : "div", { class: `day-head${day === todayKst() ? " is-today" : ""}`,
      ...(hasEvents ? { type: "button", "aria-haspopup": "dialog", dataset: { day },
        title: `${fmtDate(day)} 일정 보기`, "aria-label": [fmtDate(day), summary, "일정 보기"].filter(Boolean).join(" "),
        onclick: () => chooseTime(o, day, items, archived).catch(errorToast) } : {}) },
    h("strong", {}, weekday), " ", day.slice(5).replace("-", "/"));
    if (summary) head.append(h("small", { class: "reserved-day-count" }, summary));
    head.style.gridColumn = String(d + 2);
    grid.append(head);
  }
  for (let hr = minH; hr < maxH; hr++) {
    const label = h("div", { class: "hour" }, `${String(hr).padStart(2, "0")}:00`);
    label.style.gridRow = `${((hr - minH) * 60) / STEP + 2} / span ${60 / STEP}`;
    grid.append(label);
    for (let d = 0; d < days.length; d++) {
      const free = [0, 15, 30, 45].filter(minute => !occupied.get(days[d])?.has(hr * 60 + minute));
      const selectable = o.onTimeSelect && free.length;
      const selectTime = (event) => {
        const rect = event.currentTarget.getBoundingClientRect();
        // Keyboard activation selects the first visible quarter, never an
        // obscured appointment underneath the original hour button.
        const minute = event.detail && rect.height
          ? Math.max(0, Math.min(3, Math.floor((event.clientY - rect.top) / rect.height * 4))) * STEP : free[0];
        if (!free.includes(minute)) return;
        const start = hr * 60 + minute, end = Math.min(23 * 60 + 59, start + 30);
        o.onTimeSelect?.({ date: days[d], start: clock(start), end: clock(end), duration: end - start });
      };
      const cell = h(selectable ? "button" : "div", { class: "cell calendar-time-cell",
        ...(selectable ? { type: "button", onclick: selectTime, "aria-describedby": hintId,
          "aria-label": `${dayLabels[d]} ${clock(hr * 60 + free[0])} ${o.studentBooking ? "빈 시간 안내" : "시간 선택"}` }
          : { "aria-hidden": "true" }) });
      if (selectable) blankKeys.add(cell, d, hr);
      cell.style.gridRow = `${((hr - minH) * 60) / STEP + 2} / span ${60 / STEP}`;
      cell.style.gridColumn = String(d + 2);
      grid.append(cell);
    }
  }
  for (let d = 0; d < days.length; d++) {
    for (const run of calendarRuns(displayByDay[days[d]] || [])) {
      const s = run[0];
      const a = kstParts(s.start_at), b = kstParts(run.at(-1).end_at);
      const start = (a.hour - minH) * 60 + a.minute;
      const end = (b.hour - minH) * 60 + b.minute;
      const shortConsultation = s.event_type !== "lecture" && end - start <= 30;
      const btn = run.length > 1 ? runButton(o, run, a, b) : h("button", { class: `${slotClass(s)}${shortConsultation ? " compact-short" : ""}${shortConsultation && end - start < 20 ? " compact-tiny" : ""}`, onclick: () => o.onSlot(s.originalSlot || s),
        "aria-label": `${fmtDate(a.date)} ${a.time}-${b.time} ${s.event_type === "lecture" ? "강의 · " : ""}${slotLabel(s)}`, dataset: { slotId: s.id, eventType: s.event_type === "lecture" ? "lecture" : "consultation" } },
        h("span", { class: "slot-time" }, a.time, h("span", { class: "slot-time-end" }, `–${b.time}`)),
        h("span", { class: "slot-meta" }, o.compactGrid
          ? (s.staffBookingNames ? slotLabel(s) : s.event_type === "lecture" ? s.title : s.status === "cancelled" ? "취소"
            : s.mine ? "내 예약" : (s.reason?.includes("지난") ? "지남" : s.reason) || (s.managerState === "reserved" ? `예약 ${s.bookingCount}명`
              // Same words as the legend: staff "상담 가능", students "예약 가능".
              : s.managerState === "free" ? "상담 가능" : "예약 가능"))
          : slotLabel(s)),
        o.extra && !o.compactGrid ? o.extra(s) : null);
      // CSS grid line numbers must be integers (e.g. a 09:05 lecture).
      btn.style.gridRow = `${Math.floor(start / STEP) + 2} / ${Math.ceil(end / STEP) + 2}`;
      btn.style.marginTop = `${1 + (start % STEP) * rowPx / STEP}px`;
      btn.style.marginBottom = `${1 + ((STEP - end % STEP) % STEP) * rowPx / STEP}px`;
      btn.style.gridColumn = String(d + 2);
      if (s.originalSlot || end - start < 20) {
        btn.style.minHeight = "0";
        btn.style.paddingTop = "0";
        btn.style.paddingBottom = "0";
      }
      grid.append(btn);
    }
  }
  const wrap = h("div", { class: `week-wrap${o.compactGrid ? " mobile-grid-wrap" : ""}`,
    ...(o.compactGrid ? { tabindex: "0", role: "region", "aria-label": "시간표 스크롤 영역" } : {}) }, grid);
  if (o.onTimeSelect) wrap.append(h("span", { class: "sr-only", id: hintId },
    "방향키로 빈 시간을 이동하고 Tab 키로 등록된 일정으로 넘어갑니다."));
  wrap.dataset.weekStart = o.weekStart;
  wrap.dataset.route = globalThis.location?.hash || "";
  if (o.compactGrid) {
    const route = location.hash;
    const previous = [...document.querySelectorAll('.week-wrap')].find(el => el.dataset.route === route);
    const firstVisit = !visitedCalendarRoutes.has(route);
    const firstHour = o.slots.length ? Math.min(...o.slots.map(s => kstParts(s.start_at).hour)) : minH;
    const scroll = previous?.scrollTop ?? (firstVisit ? Math.max(0, firstHour - minH) * 4 * rowPx : 0);
    requestAnimationFrame(() => {
      if (!wrap.isConnected || location.hash !== route) return;
      wrap.scrollTop = scroll;
      visitedCalendarRoutes.add(route);
    });
  }
  if (o.compactGrid && o.onWeekChange) enableWeekSwipe(wrap, grid, o);
  return wrap;
}

// Own only clearly horizontal touch/pen gestures. The browser retains vertical
// scrolling (including chaining), pinch zoom, and ordinary event-card taps.
function enableWeekSwipe(wrap, grid, o) {
  wrap.classList.add("week-swipe");
  const hint = h("div", { class: "week-swipe-hint", "aria-hidden": "true", hidden: true },
    h("span", { class: "week-swipe-arrow" }), h("span", { class: "week-swipe-label" }));
  wrap.prepend(hint);
  // Product tuning, not a universal research threshold. Retain axis locking,
  // pinch/vertical scrolling. A short flick still needs 25px plus real elapsed time.
  const threshold = () => 50;
  const ready = (g) => {
    const elapsed = performance.now() - g.startedAt;
    return Math.abs(g.dx) >= threshold() || (Math.abs(g.dx) >= 25 && elapsed > 0 && Math.abs(g.dx) / elapsed >= .4);
  };
  let gesture = null, busy = false, suppressUntil = 0;
  // Chromium can latch an edge-start drag to the inner calendar on narrow
  // screens. Hand off only outward vertical movement; never horizontal/pinch.
  let edgeTouch = null;
  wrap.addEventListener("touchstart", e => {
    const t = e.touches.length === 1 ? e.touches[0] : null;
    edgeTouch = t ? { x: t.clientX, y: t.clientY, lastY: t.clientY } : null;
  }, { passive: true });
  wrap.addEventListener("touchmove", e => {
    if (!edgeTouch || e.touches.length !== 1) { edgeTouch = null; return; }
    const t = e.touches[0], dx = t.clientX - edgeTouch.x, dy = t.clientY - edgeTouch.y;
    const delta = edgeTouch.lastY - t.clientY;
    edgeTouch.lastY = t.clientY;
    const outward = (delta < 0 && wrap.scrollTop <= 1) ||
      (delta > 0 && wrap.scrollTop + wrap.clientHeight >= wrap.scrollHeight - 1);
    if (Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx) * 1.3 && outward && e.cancelable) {
      e.preventDefault();
      suppressUntil = performance.now() + 250;
      window.scrollBy(0, delta);
    }
  }, { passive: false });
  const endEdgeTouch = () => { edgeTouch = null; };
  wrap.addEventListener("touchend", endEdgeTouch, { passive: true });
  wrap.addEventListener("touchcancel", endEdgeTouch, { passive: true });
  const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const settle = () => {
    hint.hidden = true;
    grid.style.transition = reduced() ? "none" : "transform 200ms cubic-bezier(.16,1,.3,1)";
    grid.style.transform = "";
  };
  wrap.addEventListener("pointerdown", e => {
    if (e.pointerType === "mouse" || busy) return;
    if (!e.isPrimary || gesture) { gesture = null; settle(); return; }
    const rect = wrap.getBoundingClientRect();
    gesture = { id: e.pointerId, x: e.clientX, y: e.clientY, dx: 0, axis: null, startedAt: performance.now(),
      runwayLeft: Math.max(0, e.clientX - rect.left),
      runwayRight: Math.max(0, rect.right - e.clientX) };
  });
  wrap.addEventListener("pointermove", e => {
    const g = gesture;
    if (!g || e.pointerId !== g.id) return;
    const dx = e.clientX - g.x, dy = e.clientY - g.y;
    if (!g.axis && Math.max(Math.abs(dx), Math.abs(dy)) >= 10) {
      // A small diagonal wobble is undecided, not permanently vertical.
      // Clearly vertical movement stays native; pointercancel still cancels.
      if (Math.abs(dx) > Math.abs(dy) * 1.3) g.axis = "x";
      else if (Math.abs(dy) > Math.abs(dx) * 1.3) g.axis = "y";
      if (g.axis === "x") wrap.setPointerCapture(e.pointerId);
    }
    if (g.axis !== "x") return;
    g.dx = dx;
    suppressUntil = performance.now() + 250;
    // Follow the finger more generously while keeping a bounded elastic pull.
    // Visual travel is independent of the deliberate week-change threshold.
    const offset = Math.sign(dx) * Math.min(Math.abs(dx), wrap.clientWidth * .95);
    g.offset = offset;
    const previous = dx > 0;
    hint.hidden = false;
    hint.dataset.direction = previous ? "previous" : "next";
    hint.dataset.ready = String(ready(g));
    hint.classList.toggle("is-reduced", reduced());
    hint.classList.toggle("is-narrow", !reduced() && Math.abs(offset) < 60);
    hint.style.width = `${reduced() ? 86 : Math.abs(offset)}px`;
    // Position in the visible scroll viewport, even after vertical scrolling.
    hint.style.top = `${wrap.scrollTop + wrap.clientHeight / 2}px`;
    hint.querySelector(".week-swipe-arrow").textContent = previous ? "←" : "→";
    hint.querySelector(".week-swipe-label").textContent = previous ? "이전 주로" : "다음 주로";
    grid.style.transition = "none";
    grid.style.transform = reduced() ? "" : `translateX(${offset}px)`;
  });
  wrap.addEventListener("click", e => {
    if (busy || performance.now() < suppressUntil) { e.preventDefault(); e.stopImmediatePropagation(); }
  }, true);
  const finish = (e, cancelled = false) => {
    const g = gesture;
    if (!g || e.pointerId !== g.id) return;
    gesture = null;
    if (g.axis !== "x" || cancelled) { settle(); return; }
    suppressUntil = performance.now() + 250;
    // Follow the finger through release. Only animate real destination data,
    // never reuse old appointments under a new date or invent an empty week.
    if (!ready(g)) { settle(); return; }
    busy = true;
    const target = addDays(o.weekStart, g.dx < 0 ? 7 : -7);
    const host = wrap.closest?.(".view");
    const path = typeof location !== "undefined" ? location.hash : null;
    const oldScroll = wrap.scrollTop;
    const snapshot = !reduced() ? grid.cloneNode?.(true) : null;
    hint.hidden = false;
    hint.querySelector(".week-swipe-label").textContent = "불러오는 중…";
    wrap.setAttribute?.("aria-busy", "true");
    setTimeout(async () => {
      if (!wrap.isConnected) { busy = false; return; }
      try {
        await o.onWeekChange(target);
        const nextWrap = host?.isConnected ? host.querySelector('.week-wrap') : null;
        const nextGrid = nextWrap?.querySelector('.week-grid');
        if (!snapshot || reduced() || !nextGrid || nextWrap === wrap ||
            location.hash !== path || nextWrap.dataset.weekStart !== target || !nextGrid.animate) return;
        const width = nextWrap.clientWidth, direction = g.dx < 0 ? -1 : 1;
        // Non-interactive outgoing visual, hidden from assistive technology.
        snapshot.inert = true;
        snapshot.setAttribute('aria-hidden', 'true');
        snapshot.removeAttribute('role');
        snapshot.classList.add('week-slide-outgoing');
        Object.assign(snapshot.style, { position: 'absolute', left: '0', top: `${nextWrap.scrollTop-oldScroll}px`,
          width: `${width}px`, zIndex: '6', pointerEvents: 'none', transition: 'none', transform: '' });
        nextWrap.append(snapshot);
        const timing = { duration: 280, easing: 'cubic-bezier(.22,.61,.36,1)' };
        const outgoing = snapshot.animate([
          { transform: `translateX(${g.offset || 0}px)` }, { transform: `translateX(${direction * width}px)` }
        ], timing);
        const incoming = nextGrid.animate([
          { transform: `translateX(${-direction * width + (g.offset || 0)}px)` }, { transform: 'translateX(0)' }
        ], timing);
        nextWrap.setAttribute('aria-busy', 'true');
        nextWrap.inert = true;
        try { await Promise.all([outgoing.finished, incoming.finished]); }
        catch { /* Detached/interrupted animations are not navigation failures. */ }
        finally {
          outgoing.cancel(); incoming.cancel(); snapshot.remove();
          nextWrap.inert = false; nextWrap.removeAttribute('aria-busy');
        }
      } catch (error) { if (wrap.isConnected) { settle(); errorToast(error); } }
      finally { busy = false; wrap.removeAttribute?.('aria-busy'); if (wrap.isConnected) settle(); }
    }, 0);
  };
  wrap.addEventListener("pointerup", e => finish(e));
  wrap.addEventListener("pointercancel", e => finish(e, true));
  // Ignore bubbled loss of a card's implicit capture when taking over its drag.
  wrap.addEventListener("lostpointercapture", e => { if (e.target === wrap) finish(e, true); });
}

function renderDaily(o, byDay) {
  const sel = o.selectedDay && o.selectedDay >= o.weekStart && o.selectedDay <= addDays(o.weekStart, 4)
    ? o.selectedDay : o.weekStart;
  const chips = h("div", { class: "day-chips", role: "tablist" });
  for (let d = 0; d < 5; d++) {
    const day = addDays(o.weekStart, d);
    const n = dayCount(o, byDay[day] || []);
    const reserved = o.dayCountMode === "booked";
    const label = reserved ? "예약" : "예약 가능", unit = reserved ? "명" : "건";
    chips.append(h("button", { class: `chip ${day === sel ? "active" : ""}`, role: "tab",
      "aria-label": `${fmtDate(day)}, ${label} ${n}${unit}`,
      "aria-selected": String(day === sel), onclick: () => o.onDay?.(day) },
    h("span", {}, DAYS[d]), h("strong", {}, day.slice(8)), h("em", {}, reserved ? `${n}명` : String(n))));
  }
  const list = (byDay[sel] || []);
  const mode = !o.mobileListOnly && o.mobileView === "timeline" ? "timeline" : "list";
  const changeView = (value) => o.onViewChange?.(value);
  const toggle = h("div", { class: "mobile-view-toggle", role: "group", "aria-label": "일정 보기 방식" },
    h("button", { type: "button", class: mode === "list" ? "btn primary" : "btn",
      "aria-pressed": String(mode === "list"), onclick: () => changeView("list") }, "목록형 보기"),
    h("button", { type: "button", class: mode === "timeline" ? "btn primary" : "btn",
      "aria-pressed": String(mode === "timeline"), onclick: () => changeView("timeline") }, "일간 시간표 보기"));
  const card = (s) =>
    h("button", { class: `card ${slotClass(s)}`, "aria-label": `${fmtTime(s.start_at)}–${fmtTime(s.end_at)} ${s.event_type === "lecture" ? "강의 · " : ""}${slotLabel(s)}`, onclick: () => o.onSlot(s.originalSlot || s), dataset: { slotId: s.id, eventType: s.event_type === "lecture" ? "lecture" : "consultation" } },
      h("span", { class: "slot-time" }, `${fmtTime(s.start_at)} – ${fmtTime(s.end_at)}`),
      h("span", { class: "slot-meta" }, slotLabel(s)),
      s.location ? h("span", { class: "slot-loc" }, `장소: ${s.location}`) : null,
      o.studentBooking && s.bookable ? h("strong", {class: "slot-select"}, "선택 ›") : null,
      o.extra ? o.extra(s) : null);
  const primary = o.studentBooking ? list.filter(s => s.bookable || s.mine) : list;
  const other = o.studentBooking ? list.filter(s => !s.bookable && !s.mine) : [];
  const noAvailability = "현재 예약 가능한 상담 시간이 없습니다. 새 시간이 등록되면 이곳에서 확인할 수 있습니다.";
  const cards = h("div", {class: "cards"}, primary.map(card),
    o.studentBooking && !primary.length && !o.changesClosed ? h("p", {class: "notice"},
      o.noAvailability ? noAvailability : "이 날은 예약 가능한 상담이 없습니다. 다른 날짜를 선택해 주세요.") : null,
    other.length ? h("details", {class: "other-events"}, h("summary", {}, `다른 일정 보기 ${other.length}건`), h("div", {class: "cards"}, other.map(card))) : null);
  return h("div", { class: "daily" },
    h("p", { class: "day-count-hint hint" }, o.dayCountMode === "booked"
      ? "날짜 숫자: 예약된 학생 수 (취소·완료 제외)"
      : "날짜 숫자: 예약 가능한 상담 시간 수"), chips,
    h("h3", { class: "daily-title", tabindex: "-1" }, `${fmtDate(sel)} · 일정`),
    o.mobileListOnly || o.hideViewToggle ? null : toggle,
    list.length ? (mode === "timeline" ? renderDailyTimeline(o, list, sel) : cards)
      : h("p", { class: "empty" }, o.changesClosed ? "이 날은 등록된 일정이 없습니다."
        : o.noAvailability ? noAvailability : "이 날은 등록된 일정이 없습니다. 다른 날짜를 선택해 주세요."));
}

// On narrow screens display one day on a true time axis instead of squeezing
// the seven-column desktop calendar into a phone-width viewport.
function renderDailyTimeline(o, slots, day) {
  const starts = slots.map((s) => kstParts(s.start_at));
  const ends = slots.map((s) => kstParts(s.end_at));
  const minH = Math.max(0, Math.min(...starts.map((v) => v.hour)) - 1);
  const maxH = Math.min(24, Math.max(...ends.map((v) => v.hour + (v.minute ? 1 : 0))) + 1);
  const pxPerMinute = 1.6; // 30 min = 48 px; 60 min = 96 px
  const height = (maxH - minH) * 60 * pxPerMinute;
  const axis = h("div", { class: "day-timeline", role: "group",
    "aria-label": `${fmtDate(day)} 일간 시간표` });
  axis.style.height = `${height}px`;
  for (let hour = minH; hour <= maxH; hour++) {
    const line = h("div", { class: "day-timeline-hour" },
      h("span", {}, `${String(hour).padStart(2, "0")}:00`));
    line.style.top = `${(hour - minH) * 60 * pxPerMinute}px`;
    axis.append(line);
  }
  for (const s of consultationFirstEvents(slots)) {
    const start = kstParts(s.start_at), end = kstParts(s.end_at);
    const from = (start.hour - minH) * 60 + start.minute;
    const to = (end.hour - minH) * 60 + end.minute;
    const button = h("button", { type: "button",
      class: `day-timeline-slot ${slotClass(s)}`,
      onclick: () => o.onSlot(s.originalSlot || s), dataset: { slotId: s.id, eventType: s.event_type === "lecture" ? "lecture" : "consultation" },
      "aria-label": `${fmtDate(day)} ${start.time}부터 ${end.time}까지 ${s.event_type === "lecture" ? "강의 · " : ""}${slotLabel(s)}` },
    h("span", { class: "slot-time" }, `${start.time}–${end.time}`),
    h("span", { class: "slot-meta" }, slotLabel(s)));
    button.style.top = `${from * pxPerMinute}px`;
    button.style.height = `${Math.max(44, (to - from) * pxPerMinute - 2)}px`;
    if (s.originalSlot) {
      button.style.minHeight = "0";
      button.style.height = `${Math.max(0, (to - from) * pxPerMinute - 2)}px`;
      button.style.paddingTop = "0";
      button.style.paddingBottom = "0";
    }
    axis.append(button);
  }
  return axis;
}

export function weekNav(weekStart, onChange) {
  return h("div", { class: "week-nav" },
    h("button", { class: "btn", onclick: () => onChange(addDays(weekStart, -7)), "aria-label": "이전 주" }, "‹ 이전"),
    h("strong", { tabindex: "-1", role: "heading", "aria-level": "2",
      "aria-label": `${fmtDate(weekStart)} – ${fmtDate(addDays(weekStart, 6))}` },
      `${weekStart.slice(5).replace("-", ".")}–${addDays(weekStart, 6).slice(5).replace("-", ".")}${weekStart.slice(0,4) !== addDays(weekStart,6).slice(0,4) ? ` (${weekStart.slice(0,4)}–${addDays(weekStart,6).slice(0,4)})` : ""}`),
    h("button", { class: "btn", onclick: () => onChange(mondayOf(todayKst())), "aria-label": "이번 주로 이동" }, "오늘"),
    h("button", { class: "btn", onclick: () => onChange(addDays(weekStart, 7)), "aria-label": "다음 주" }, "다음 ›"));
}
