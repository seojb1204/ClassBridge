// 관리자: 계정·역할, 운영 설정, 감사 기록
import { del, get, post, put } from "../api.js";
import { state } from "../state.js";
import { notificationStatus } from "../components/notification-status.js";
import { fmtDateTime, kstParts } from "../time.js";
import { badge, busy, confirmAction, empty, errorToast, field, h, modal, mount, select, toast } from "../ui.js";

const ROLES = [["student", "학생"], ["professor", "교수자"], ["admin", "관리자"]];

const PAGE_SIZE = 50;

function timestamp(iso) {
  const { date, time } = kstParts(iso);
  return h("time", { datetime: iso }, date + " " + time + ":" + String(new Date(iso).getUTCSeconds()).padStart(2, "0"));
}

export async function renderUsers(root) {
  const tbody = h("tbody");
  const count = h("small", { class: "muted", role: "status" });
  const search = h("input", { type: "search", maxlength: 80, autocomplete: "off", "aria-label": "이름·이메일 검색",
    placeholder: "이름·이메일 검색" });
  const role = select([["", "전체 역할"], ...ROLES], "");
  role.setAttribute("aria-label", "역할 필터");
  const reset = h("button", { class: "btn small", onclick: () => {
    search.value = ""; role.value = ""; load(0); search.focus();
  } }, "초기화");
  const table = h("div", { class: "table-wrap" }, h("table", { class: "table user-table" },
    h("thead", {}, h("tr", {}, ["이름", "이메일", "역할", "상태", "최근 로그인"].map((t) => h("th", {}, t)))), tbody));
  const message = h("div");
  let offset = 0, version = 0, timer;
  const prev = h("button", { class: "btn small", onclick: () => load(offset - PAGE_SIZE, true) }, "이전");
  const next = h("button", { class: "btn small", onclick: () => load(offset + PAGE_SIZE, true) }, "다음");
  const nav = h("div", { class: "actions account-pages" }, prev, next);
  async function load(target = offset, scroll = false) {
    clearTimeout(timer);
    const current = ++version;
    table.inert = true;
    table.setAttribute("aria-busy", "true");
    prev.disabled = next.disabled = true;
    count.textContent = "계정을 찾는 중…";
    try {
      const { items, total } = await post("/api/admin/users/search", {
        q: search.value.trim(), role: role.value || null, offset: target, limit: PAGE_SIZE,
      });
      if (version !== current || !root.isConnected) return;
      if (!items.length && target > 0) return load(0);
      offset = target;
      mount(tbody, items.map(u => row(u, () => load())));
      table.hidden = !items.length;
      mount(message, !items.length ? empty("조건에 맞는 계정이 없습니다. 이름이나 역할을 다시 확인해 주세요.") : null);
      count.textContent = total > PAGE_SIZE ? `${offset + 1}–${offset + items.length}명 / 총 ${total}명` : `총 ${total}명`;
      nav.hidden = total <= PAGE_SIZE;
      prev.disabled = offset === 0;
      next.disabled = offset + items.length >= total;
      if (scroll) {
        search.focus({ preventScroll: true });
        search.scrollIntoView({ block: "center" });
      }
    } catch (error) {
      if (version !== current) return;
      mount(tbody);
      nav.hidden = table.hidden = true;
      count.textContent = "계정을 불러오지 못했습니다.";
      mount(message, h("p", { class: "error-box" }, error.message),
        h("button", { class: "btn", onclick: () => load(target) }, "다시 시도"));
    } finally {
      if (version === current) { table.inert = false; table.removeAttribute("aria-busy"); }
    }
  }
  search.addEventListener("input", () => {
    version++;
    clearTimeout(timer);
    table.inert = true;
    prev.disabled = next.disabled = true;
    timer = setTimeout(() => load(0), 180);
  });
  search.addEventListener("keydown", event => { if (event.key === "Enter" && !event.isComposing) load(0); });
  role.addEventListener("change", () => load(0));
  nav.hidden = table.hidden = true;
  mount(root, h("div", { class: "page-head" }, h("h1", {}, "계정·권한 관리")),
    h("p", { class: "muted" }, "역할을 바꾸거나 계정을 비활성화하면 해당 사용자는 즉시 로그아웃됩니다. 본인 권한은 변경할 수 없습니다."),
    h("div", { class: "filters user-filters" }, search, role, reset, count), message, table, nav);
  await load();
}

function row(u, reload) {
  const self = u.id === state.me.id;
  const expected = { expected_role: u.role, expected_active: u.is_active };
  const role = select(ROLES, u.role);
  role.setAttribute("aria-label", `${u.name || u.email} 역할`);
  role.disabled = self;
  role.addEventListener("change", async () => {
    const nextRole = role.value;
    const label = ROLES.find((r) => r[0] === nextRole)[1];
    const before = ROLES.find((r) => r[0] === u.role)[1];
    role.value = u.role;
    if (!(await confirmAction("역할 변경", `${u.email}의 역할을 ${before}에서 ${label}(으)로 변경할까요? 기존 로그인은 해제됩니다.`, "변경"))) return;
    role.disabled = true;
    try {
      await put(`/api/admin/users/${u.id}/role`, { role: nextRole, ...expected });
      toast("변경했습니다", "success");
    } catch (e) { errorToast(e); }
    await reload();
  });
  const action = u.is_active ? "비활성화" : "활성화";
  const toggle = h("button", { class: u.is_active ? "btn small" : "btn small primary", disabled: self }, action);
  toggle.addEventListener("click", busy(toggle, async () => {
    if (!(await confirmAction("계정 상태", `${u.email} 계정을 ${action}할까요?`, "확인", u.is_active))) return;
    try {
      await put(`/api/admin/users/${u.id}/active`, { is_active: !u.is_active, ...expected });
      toast(`계정을 ${action}했습니다.`, "success");
    } catch (e) { errorToast(e); }
    await reload();
  }));
  let remove;
  if (!self && u.role === "student") {
    remove = h("button", { class: "btn small danger" }, "계정 삭제");
    remove.addEventListener("click", busy(remove, async () => {
      try {
        const preview = await get(`/api/admin/users/${u.id}/deletion-preview`);
        if (!remove.isConnected) return;
        if (!preview.can_delete) {
          const records = Object.entries(preview.records).map(([k, v]) => `${k} ${v}건`).join(" · ");
          await modal("삭제할 수 없는 계정", h("p", {}, `${records}이 연결되어 있습니다. 기록과 계정은 보존합니다.`),
            [{ label: "확인", value: null }]);
          return;
        }
        if (!await confirmAction("학생 계정 삭제", `${preview.name} (${preview.email}) 계정을 삭제합니다. 연결된 활동 기록은 없으며 로그인은 해제됩니다. 계정 삭제는 복원할 수 없지만, 다시 Google 로그인하면 새로 가입할 수 있습니다.`, "삭제", true)) return;
        await del(`/api/admin/users/${u.id}`);
        await reload();
        toast("학생 계정을 삭제했습니다", "success");
      } catch (e) { errorToast(e); }
    }));
  }
  return h("tr", { dataset: { userEmail: u.email } },
    h("td", { "data-label": "이름" }, u.name || "이름 미입력", self ? " (나)" : ""), h("td", { "data-label": "이메일" }, u.email),
    h("td", { "data-label": "역할" }, role), h("td", { "data-label": "상태" },
      h("div", { class: "user-state-actions" }, badge(u.is_active ? "활성" : "비활성", u.is_active ? "completed" : "cancelled"),
        self ? null : toggle, remove)),
    h("td", { "data-label": "최근 로그인" }, u.last_login_at ? timestamp(u.last_login_at) : "기록 없음"));
}

export async function renderSettings(root) {
  const [{ values, specs }, notifications] = await Promise.all([
    get("/api/admin/settings"), notificationStatus(),
  ]);
  const inputs = {};
  const btn = h("button", { class: "btn primary", type: "submit" }, "저장");
  const form = h("form", { class: "panel grid-form admin-settings" },
    specs.map((s) => {
      inputs[s.key] = h("input", { type: "number", name: s.key, required: true,
        min: s.min, max: s.max, value: values[s.key] });
      return field(s.label, inputs[s.key], `기본값 ${s.default} (범위 ${s.min}~${s.max})`);
    }), h("div", { class: "wide" }, btn));
  function sync(latest, drafts = {}) {
    Object.assign(values, latest);
    for (const [key, input] of Object.entries(inputs)) input.value = drafts[key] ?? latest[key];
  }
  form.addEventListener("submit", busy(btn, async (e) => {
    e.preventDefault();
    const changes = {};
    for (const [k, el] of Object.entries(inputs)) if (+el.value !== values[k]) changes[k] = +el.value;
    if (!Object.keys(changes).length) { toast("변경된 값이 없습니다"); return; }
    Object.values(inputs).forEach(el => { el.readOnly = true; });
    try {
      const saved = await put("/api/admin/settings", { ...changes, expected_values: values });
      sync(saved.values);
      toast("저장했습니다", "success");
    } catch (err) {
      if (err.code !== "settings_changed") { errorToast(err); return; }
      try {
        const { values: latest } = await get("/api/admin/settings");
        if (!root.isConnected) return;
        const changed = specs.filter(s => s.key in changes && values[s.key] !== latest[s.key]);
        const keep = await modal("운영 설정이 변경되었습니다", h("div", {},
          h("p", {}, "아직 저장하지 않았습니다. 다른 관리자가 바꾼 값과 입력한 값을 비교해 주세요."),
          changed.map(s => h("p", {}, h("strong", {}, s.label), h("br"),
            `현재 ${latest[s.key]} · 내 입력 ${changes[s.key]}`))), [
          { label: "최신 값으로 되돌리기", value: "reset" },
          { label: "입력 유지하고 검토", primary: true, value: "keep" },
        ]);
        if (keep === "reset") sync(latest);
        if (keep === "keep") sync(latest, changes);
      } catch (error) { errorToast(error); }
    } finally {
      Object.values(inputs).forEach(el => { el.readOnly = false; });
    }
  }));
  mount(root, h("div", { class: "page-head" }, h("h1", {}, "운영 설정")),
    h("p", { class: "muted" }, "신청·취소·변경에 같은 마감 시간이 적용됩니다. 예약 가능 범위는 새 예약에 적용됩니다."),
    form, notifications);
}

const ACTIONS = {
  "announcement.update": "공지 수정", "booking.auto_completed": "상담 자동 완료 처리", "booking.cancel_by_staff": "교수자 예약 취소",
  "booking.create_for_student": "학생 대신 예약", "booking.expired": "결과 미확인으로 종료", "booking.reschedule_by_staff": "교수자 예약 변경",
  "email.pause": "예약 이메일 중지", "email.resume": "예약 이메일 재개", "lecture.cancel": "강의 취소", "lecture.create": "강의 등록",
  "lecture.update": "강의 수정", "settings.update": "운영 설정 변경", "slot.booking_moved": "예약 시간 이동", "slot.cancel": "상담 시간 취소",
  "slot.create": "상담 시간 등록", "slot.delete_empty_cancelled": "빈 상담 시간 삭제", "slot.replace_unbooked": "미예약 상담 시간 교체",
  "slot.update": "상담 시간 수정", "staff_reminder.cancelled": "교수자 알림 취소", "staff_reminder.created": "교수자 알림 예약",
  "audit.read": "감사 이력 조회", "consultation.read": "상담 자료 조회", "consultation.export": "상담 자료 내보내기",
  "survey.results.read": "설문 결과 조회", "survey.export": "설문 결과 내보내기", "suggestion.status_change": "건의 처리 상태 변경",
  "suggestion.reply": "건의 답변", "suggestion.memo": "건의 내부 메모", "suggestion.status": "건의 상태 변경",
  "suggestion.trash": "건의 휴지통 이동", "suggestion.restore": "건의 복원",
  "suggestion.delete_selected": "건의 영구 삭제", "suggestion.empty_trash": "건의 휴지통 비우기", "support.reply": "개발자 문의 답변",
  "support.status": "개발자 문의 상태 변경", "survey.close": "설문 마감", "survey.create": "설문 생성", "survey.delete": "설문 삭제",
  "survey.duplicate": "설문 복제", "survey.publish": "설문 게시", "survey.update": "설문 수정", "user.activate": "계정 활성화",
  "user.bootstrap_role": "초기 역할 부여", "user.deactivate": "계정 비활성화", "user.delete_empty_student": "학생 계정 삭제",
  "user.role_change": "역할 변경", "user.staging_identity_rebind": "테스트 계정 재연결",
};
const TARGETS = { announcement: "공지", booking: "예약", lecture: "강의", lecture_series: "반복 강의", settings: "운영 설정",
  slot: "상담 시간", slot_series: "반복 상담 묶음", staff_reminder: "교수자 알림", suggestion: "건의", survey: "설문",
  user: "계정", support_ticket: "개발자 문의" };
const DETAIL_KEYS = {
  count: "건수", kind: "유형", capacity: "정원", reason: "사유", role: "역할", from: "이전", to: "이후",
  cancelled_bookings: "취소된 예약", changes: "변경 항목", title: "제목", created: "등록", replaced_ids: "교체한 시간",
  excluded_dates: "제외한 날짜", email: "이메일", student_id: "학생 번호", booking_id: "예약 번호",
  slot_id: "상담 시간 번호", from_slot: "기존 시간 번호", to_slot: "변경 시간 번호", start_at: "시작", end_at: "종료",
  booking_window_days: "예약 가능 범위(일)", booking_deadline_minutes: "신청·취소·변경 마감(분)",
  default_break_minutes: "기본 휴식(분)", survey_min_results: "결과 공개 최소 응답 수", source: "경로",
};
const DETAIL_VALUES = {
  individual: "개인", group: "단체", student: "학생", professor: "교수자", admin: "관리자",
  env_allowlist: "초기 허용 목록", env_allowlist_recovery: "허용 목록 복구",
};

function detailValue(key, value) {
  if (value == null || value === "") return "없음";
  if (Array.isArray(value)) return value.join(", ") || "없음";
  if (typeof value === "object") {
    if ("from" in value && "to" in value) return `${value.from} → ${value.to}`;
    return JSON.stringify(value);
  }
  if (["start_at", "end_at"].includes(key) && Number.isFinite(Date.parse(value))) return fmtDateTime(value);
  if (["role", "kind", "from", "to", "source"].includes(key) && Object.hasOwn(DETAIL_VALUES, value)) return DETAIL_VALUES[value];
  return value;
}

function detailText(detail) {
  const entries = Object.entries(detail || {}).filter(([k, v]) => k !== "excluded_dates" || v?.length);
  if (!entries.length) return "—";
  return entries.map(([k, v]) => `${DETAIL_KEYS[k] || k} ${detailValue(k, v)}`).join(" · ");
}

function auditRow(log) {
  const id = log.target_id;
  const shortId = id?.length > 12 ? `${id.slice(0, 8)}…` : id;
  return h("tr", {},
    h("td", { "data-label": "시각" }, timestamp(log.at)),
    h("td", { "data-label": "작업자", class: "audit-actor" }, log.actor_id == null ? "시스템 자동" : log.actor_name || `계정 #${log.actor_id}`),
    h("td", { "data-label": "작업" }, ACTIONS[log.action] || log.action, h("small", { class: "muted audit-code" }, log.action)),
    h("td", { "data-label": "대상", title: id }, log.target_type ? `${TARGETS[log.target_type] || log.target_type}${id ? ` #${shortId}` : ""}` : "—"),
    h("td", { "data-label": "내용" }, detailText(log.detail)));
}

export async function renderAudit(root) {
  const action = select([["", "전체 작업"], ...Object.entries(ACTIONS).sort((a, b) => a[1].localeCompare(b[1], "ko"))], "");
  action.setAttribute("aria-label", "작업 유형");
  const count = h("small", { class: "muted", role: "status" });
  const tbody = h("tbody");
  const table = h("div", { class: "table-wrap" }, h("table", { class: "table audit-table" },
    h("thead", {}, h("tr", {}, ["시각", "작업자", "작업", "대상", "내용"].map((t) => h("th", {}, t)))), tbody));
  const more = h("button", { class: "btn audit-more", onclick: () => load(true) }, "이전 기록 더 보기");
  let version = 0, lastId = null;
  async function load(append = false) {
    const current = ++version;
    const q = new URLSearchParams({ limit: PAGE_SIZE + 1 });
    if (action.value) q.set("action", action.value);
    if (append) q.set("before_id", lastId);
    else { mount(tbody); table.hidden = more.hidden = true; }
    count.textContent = "기록을 불러오는 중…";
    more.disabled = true;
    try {
      const logs = await get(`/api/admin/audit?${q}`);
      if (current !== version) return;
      const page = logs.slice(0, PAGE_SIZE);
      tbody.append(...page.map(auditRow));
      const shown = tbody.rows.length;
      count.textContent = shown ? `${shown}건 표시` : "해당하는 기록이 없습니다.";
      lastId = page.at(-1)?.id;
      table.hidden = !shown;
      more.hidden = logs.length <= PAGE_SIZE;
      if (append && page.length) {
        const first = tbody.rows[shown - page.length];
        first.tabIndex = -1;
        first.focus({ preventScroll: true });
        first.scrollIntoView({ block: "center" });
      }
    } catch (err) {
      if (current !== version) return;
      count.textContent = "기록을 불러오지 못했습니다. 다시 시도하세요.";
      errorToast(err);
    } finally { if (current === version) more.disabled = false; }
  }
  action.addEventListener("change", () => load());
  mount(root, h("div", { class: "page-head" }, h("h1", {}, "관리 작업 이력")),
    h("p", { class: "muted" }, "한국 시간 기준입니다. 익명 설문 응답·건의 제출은 기록되지 않습니다. 오류 문의 시 작업 코드를 함께 알려주세요."),
    h("div", { class: "filters audit-filters" }, action,
      h("button", { class: "btn small", onclick: () => load() }, "새로고침"), count), table, more);
  await load();
}
