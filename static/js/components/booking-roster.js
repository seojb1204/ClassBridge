// Staff roster. Keep private searches in this route's memory and in POST bodies.
import { bookingPage } from "../api.js";
import { watchRefresh } from "../live-refresh.js";
import { addDays, fmtDateTimeRange, kstParts, todayKst } from "../time.js";
import { STATUS_LABEL, badge, empty, errorToast, field, h, mount, select } from "../ui.js";
import { isMobile, onLayoutChange } from "./week-calendar.js";

const PAGE_SIZE = 50;
let filter = { period: "all", status: "booked" };

export async function bookingRoster(root, open, { today = false, changed = () => {} } = {}) {
  const status = select([["", "전체"], ["booked", "예약됨"], ["completed", "완료"], ["no_show", "미참석"],
    ["expired", "기간 종료·결과 미확인"], ["cancelled", "취소됨"]], filter.status);
  status.setAttribute("aria-label", "예약 상태");
  const period = select([["all", "전체 기간"], ["future", "오늘 이후"], ["recent", "최근 90일·오늘"]], filter.period);
  period.setAttribute("aria-label", "기간");
  const search = h("input", { type: "search", autocomplete: "off", maxlength: 100,
    placeholder: "이름·학번·이메일 검색", "aria-label": "예약 학생 검색" });
  const results = h("div", { class: "table-wrap roster-results" });
  const count = h("p", { class: "muted roster-count", role: "status" });
  const warning = h("div", { class: "roster-warning" });
  let list = [], offset = 0, timer, version = 0, loading = false, loaded = false;
  const prev = h("button", { class: "btn", onclick: () => load(offset - PAGE_SIZE, { scroll: true }) }, "이전");
  const next = h("button", { class: "btn", onclick: () => load(offset + PAGE_SIZE, { scroll: true }) }, "다음");
  const navigation = h("div", { class: "actions roster-pages", hidden: true }, prev, next);
  const reset = h("button", { class: "btn", onclick: () => {
    search.value = ""; status.value = "booked"; period.value = "all"; search.focus(); apply();
  } }, "조건 초기화");

  function showList() {
    const expanded = new Set([...results.querySelectorAll("details[open]")].map(el => el.dataset.bookingId));
    const focus = document.activeElement;
    const target = focus?.closest("[data-booking-id]")?.dataset.bookingId;
    const detail = b => open(b, () => load(offset, { afterEdit: true })).catch(errorToast);
    if (list.length) {
      mount(results, today || isMobile() ? mobileList(list, detail) : table(list, detail));
    } else {
      const unfiltered = !search.value.trim() && (today || (status.value === "booked" && period.value === "all"));
      mount(results, empty(today && unfiltered ? "오늘 예약이 없습니다." : "해당 조건의 예약이 없습니다."),
        !unfiltered ? reset : null);
    }
    for (const row of results.querySelectorAll("[data-booking-id]")) {
      if (expanded.has(row.dataset.bookingId) && row.tagName === "DETAILS") row.open = true;
      if (target === row.dataset.bookingId) {
        row.querySelector(focus.tagName === "BUTTON" ? "button" : "summary, button")?.focus({ preventScroll: true });
      }
    }
  }

  async function load(target = offset, { background = false, scroll = false, afterEdit = false } = {}) {
    if (!root.isConnected || (background && (loading || timer))) return;
    clearTimeout(timer);
    timer = null;
    const current = ++version;
    const params = { limit: PAGE_SIZE, offset: target };
    if (today) Object.assign(params, { start: todayKst(), days: 1, status: "booked" });
    else {
      if (period.value === "future") params.from_date = todayKst();
      if (period.value === "recent") Object.assign(params, { start: addDays(todayKst(), -90), days: 91 });
      if (status.value) params.status = status.value;
    }
    const query = search.value.trim();
    loading = true;
    if (!background) {
      results.inert = true;
      prev.disabled = next.disabled = true;
      count.textContent = "예약을 불러오는 중…";
      results.setAttribute("aria-busy", "true");
    }
    try {
      const { rows, total } = query
        ? await bookingPage("/api/bookings/search", { ...params, q: query })
        : await bookingPage(`/api/bookings?${new URLSearchParams(params)}`);
      if (version !== current || !root.isConnected) return;
      if (background && (document.querySelector("#modal-root [role=dialog]") || root.querySelector("input:focus, select:focus"))) return;
      if (!rows.length && target > 0) return load(Math.max(0, Math.ceil(total / PAGE_SIZE) - 1) * PAGE_SIZE);
      const periodLabel = today ? "오늘" : period.selectedOptions[0].textContent;
      const label = today || status.value === "booked" ? "현재 예약 " : "";
      const range = total > PAGE_SIZE ? ` · ${target + 1}–${target + rows.length}번째` : "";
      count.textContent = `${periodLabel} · ${label}${total}건${range} (한국시간)`;
      offset = target;
      navigation.hidden = total <= PAGE_SIZE;
      prev.disabled = !offset;
      next.disabled = offset + rows.length >= total;
      mount(warning);
      const different = !loaded || JSON.stringify(list) !== JSON.stringify(rows);
      if (!background || different) {
        results.inert = false;
        list = rows;
        showList();
        if (afterEdit || (loaded && background && different)) changed();
      }
      loaded = true;
      if (scroll) { search.focus({ preventScroll: true }); search.scrollIntoView({ block: "center" }); }
    } catch (error) {
      if (version !== current || !root.isConnected) return;
      if (!background) {
        list = []; loaded = false; navigation.hidden = true;
        count.textContent = "";
        mount(results);
      }
      mount(warning, h("p", { role: "alert", class: "hint" },
        background ? "최신 정보를 확인하지 못했습니다. 이전 목록입니다." : error.message),
        h("button", { class: "btn small", onclick: () => load(target) }, "다시 시도"));
    } finally {
      if (version === current) {
        loading = false;
        results.inert = false;
        results.removeAttribute("aria-busy");
      }
    }
  }
  function apply() {
    if (!today) filter = { period: period.value, status: status.value };
    return load(0);
  }
  period.addEventListener("change", apply);
  status.addEventListener("change", apply);
  search.addEventListener("input", () => {
    version++;
    clearTimeout(timer);
    results.inert = true;
    prev.disabled = next.disabled = true;
    timer = setTimeout(apply, 200);
  });
  search.addEventListener("keydown", e => { if (e.key === "Enter" && !e.isComposing) apply(); });
  mount(root, h("div", { class: "filters roster-filters" },
    today ? null : [field("기간", period), field("상태", status)], search),
    count, warning, results, navigation);
  const resize = onLayoutChange(() => { if (loaded && root.isConnected) showList(); });
  const refresh = () => load();
  root.addEventListener("refresh", refresh);
  const stop = watchRefresh(root, () => load(offset, { background: true }), undefined, 0);
  await load();
  return () => { clearTimeout(timer); resize(); root.removeEventListener("refresh", refresh); stop?.(); };
}

function mobileList(list, open) {
  const cards = h("div", { class: "cards mobile-bookings" });
  const clocks = [];
  for (const b of list) {
    const time = h("small", { class: "muted" });
    if (b.status === "booked") clocks.push({ start: b.slot.start_at, time });
    const summary = h("summary", {},
      h("strong", {}, b.applicant_name || b.student_name, " · ", b.student_number || "학번 미입력"),
      h("span", {}, fmtDateTimeRange(b.slot.start_at, b.slot.end_at), time),
      badge(STATUS_LABEL[b.status], b.status));
    cards.append(h("details", { class: "card", dataset: { bookingId: b.id } }, summary,
      h("p", {}, bookingType(b)),
      h("p", { class: "muted" }, [b.grade && b.grade + "학년", b.student_email].filter(Boolean).join(" · ")),
      h("p", {}, b.topic || "상담 내용 미입력"),
      h("div", { class: "actions" }, actions(open, b))));
  }
  const update = () => {
    const today = todayKst();
    for (const { start, time } of clocks) {
      const minutes = Math.ceil((Date.parse(start) - Date.now()) / 60000);
      const hours = Math.floor(minutes / 60);
      let label = "";
      if (minutes > 0 && kstParts(start).date === today) {
        const parts = [hours && hours + "시간", minutes % 60 && minutes % 60 + "분"];
        label = " · " + parts.filter(Boolean).join(" ") + " 후";
      }
      time.textContent = label;
    }
  };
  update();
  if (clocks.length) {
    const timer = setInterval(() => {
      if (cards.isConnected) update();
      else clearInterval(timer);
    }, 30000);
  }
  return cards;
}

export function bookingType(b) {
  const topic = { career: "진로", employment: "취업", academics: "학업", campus: "학교생활", other: "기타" };
  return [b.slot.kind === "group" ? "단체" : "개인", topic[b.consultation_type] || "기타",
    b.consultation_mode === "online" ? "온라인" : "대면"].join(" · ");
}

function table(list, open) {
  return h("table", { class: "table" },
    h("thead", {}, h("tr", {}, ["일시", "학생", "유형", "상담 내용", "상태", "작업"].map((t) => h("th", {}, t)))),
    h("tbody", {}, list.map((b) => h("tr", { dataset: { bookingId: b.id } },
      h("td", { "data-label": "일시" }, fmtDateTimeRange(b.slot.start_at, b.slot.end_at)),
      h("td", { "data-label": "학생" }, `${b.applicant_name || b.student_name} `,
        h("small", { class: "muted" }, [b.student_number, b.grade ? `${b.grade}학년` : "", b.student_email]
          .filter(Boolean).join(" · "))),
      h("td", { "data-label": "유형" }, bookingType(b)),
      h("td", { "data-label": "상담 내용" }, b.topic || "-"),
      h("td", { "data-label": "상태" }, badge(STATUS_LABEL[b.status], b.status)),
      h("td", { "data-label": "작업", class: "actions" }, actions(open, b))))));
}

function actions(open, booking) {
  return [h("button", { class: "btn small primary", onclick: () => open(booking) }, "예약·상담 상세")];
}
