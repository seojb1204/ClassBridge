import { guardDraft } from "../components/unsaved.js";
import { copySiteLink, siteQrButton } from "../components/site-share.js";
import { api, get, post, put } from "../api.js";
import { can, feature } from "../state.js";
import { go, supportSource } from "../router.js";
import { supportCounts } from "../support-counts.js";
import { fmtDateTime } from "../time.js";
import { badge, busy, errorToast, field, h, mount, select, toast } from "../ui.js";

const categories = [["bug", "오류 신고"], ["feature", "기능 제안"], ["help", "사용 방법"]];
const labels = Object.fromEntries(categories);
const statuses = [["received", "접수"], ["reviewing", "검토 중"], ["completed", "완료"]];
const statusLabels = Object.fromEntries(statuses);
let sourcePath = "/";

export function rememberSource() {
  const path = location.hash.replace(/^#/, "") || "/";
  sourcePath = supportSource(path) ?? sourcePath;
}

export function helpLink(className = "") {
  return h("a", { class: className, href: "#/help" }, "도움말 · 문의",
    h("span", { class: "badge support-count", hidden: true }));
}

export async function renderHome(root) {
  listStates.clear();
  mount(root, h("div", { class: "page-head" }, h("h1", {}, "도움말 · 문의")),
    h("p", { class: "muted" }, "ClassBridge 사용 중 불편한 점이나 개선 아이디어를 개발자에게 알려 주세요."),
    h("div", { class: "cards" },
      h("section", { class: "card" }, h("h2", {}, "사이트 공유"),
        h("p", {}, "ClassBridge 접속 QR을 다시 보거나 내려받아 공유하세요."), h("div", { class: "actions" }, siteQrButton(), copySiteLink())),
      h("section", { class: "card" }, h("h2", {}, "개발자에게 문의"),
        h("p", {}, "오류 신고 · 기능 제안 · 사용 방법. 작성자와 개발자(관리자)만 확인하는 비공개 문의입니다."),
        h("a", { class: "btn primary", href: "#/help/new" }, "문의 작성"),
        h("a", { class: "btn", href: "#/help/mine" }, "내 문의"))),
    h("section", { class: "panel support-guide" }, h("h2", {}, "문의 전에 확인해 주세요"),
      h("p", {}, can("suggestion:submit") && feature("suggestions")
        ? h("span", {}, "수업·상담 운영에 관한 의견은 ", h("a", { href: "#/suggestions" }, "익명 건의함"), "을 이용해 주세요. ") : null,
        "개발자 문의에는 작성자 계정이 표시됩니다. 개발자가 계정 이름·이메일과 문의 내용을 확인합니다."),
      h("p", {}, "비밀번호, 인증번호, 다른 사람의 개인정보나 상담 기록은 보내지 마세요. 답변과 처리 상태는 ‘내 문의’에서 확인할 수 있습니다."),
      feature("public_notice") ? h("a", { href: "/privacy", target: "_blank", rel: "noopener" }, "개인정보처리방침") : null),
    // Operator tooling is kept apart from the help cards every user sees.
    can("support:manage") ? h("section", { class: "panel support-operator", "aria-label": "개발자 전용 관리" },
      h("h2", {}, "개발자 전용 · 문의 관리"),
      h("p", { class: "muted" }, "개발자 역할 계정에만 보입니다. 받은 문의에 답변하고 처리 상태를 관리합니다."),
      h("div", { class: "actions" }, h("span", { class: "badge support-inbox-count" }),
        h("a", { class: "btn", href: "#/help/inbox" }, "개발자 문의함"))) : null);
  supportCounts().catch(() => {});
}

export function renderNew(root) {
  const category = select(categories, "bug");
  category.setAttribute("aria-label", "문의 종류");
  const title = h("input", { required: true, maxlength: 120 });
  const content = h("textarea", { required: true, maxlength: 4000, rows: 7,
    placeholder: "어떤 화면에서 무엇을 하다가 문제가 생겼는지 알려 주세요." });
  const submit = h("button", { class: "btn primary", type: "submit" }, "문의 보내기");
  const pagePath = sourcePath;
  const form = h("form", { class: "panel" },
    h("p", { class: "notice" }, "익명 문의가 아닙니다. 개발자(관리자)가 계정 이름·이메일과 문의 내용을 확인합니다. 다른 이용자나 교수자에게는 공개되지 않습니다."),
    field("문의 종류", category), field("제목", title), field("내용", content),
    h("p", { class: "hint" }, "비밀번호·인증번호·개인 상담 기록은 입력하지 마세요. 내용은 최대 4,000자입니다."),
    h("p", { class: "muted" }, "첨부할 화면: ", h("code", {}, `#${pagePath}`), " (서비스 내부 경로만 첨부)"),
    h("div", { class: "toolbar" }, submit, h("a", { class: "btn", href: "#/help" }, "취소")));
  const draft = guardDraft(form, () => Boolean(title.value || content.value), "작성 중인 문의를 버리고 이동할까요?");
  form.addEventListener("submit", busy(submit, async (e) => {
    e.preventDefault();
    try {
      const item = await post("/api/support/tickets", { category: category.value, title: title.value,
        content: content.value, page_path: pagePath });
      draft.release();
      if (!root.isConnected) return;
      listStates.delete("/help/tickets");
      toast("문의가 접수되었습니다. 내 문의에서 답변을 확인하세요.", "success");
      go(`/help/tickets/${item.id}`);
    } catch (err) { errorToast(err); }
  }));
  mount(root, h("div", { class: "page-head" }, h("h1", {}, "개발자에게 문의")), form);
}

const listStates = new Map();
export async function renderList(root, inbox = false) {
  const base = inbox ? "/help/inbox" : "/help/tickets";
  const initial = listStates.get(base) || { offset: 0, status: "", unread: false };
  const status = select([["", "전체 상태"], ...statuses], initial.status);
  status.setAttribute("aria-label", "처리 상태 필터");
  const unread = h("input", { type: "checkbox", checked: initial.unread });
  const results = h("div", { class: "support-results" });
  let version = 0;
  async function show(offset) {
    const attempt = ++version;
    const filter = { offset, status: status.value, unread: unread.checked };
    const params = new URLSearchParams({ inbox, offset, unread_only: filter.unread });
    if (filter.status) params.set("status", filter.status);
    let more = false;
    results.setAttribute("aria-busy", "true");
    mount(results, h("p", { class: "muted", role: "status" }, "문의를 불러오는 중…"));
    try {
      const items = await api(`/api/support/tickets?${params}`, {
        onHeaders: headers => { more = headers.get("X-Has-More") === "true"; },
      });
      if (!results.isConnected || version !== attempt) return;
      if (!items.length && offset > 0) return show(0);
      listStates.set(base, filter);
      const filtered = filter.status || filter.unread;
      const pages = h("div", { class: "toolbar support-pages" },
        h("button", { class: "btn", disabled: offset === 0, onclick: () => show(offset - 50) }, "이전"),
        h("span", {}, `${Math.floor(offset / 50) + 1} 페이지`),
        h("button", { class: "btn", disabled: !more, onclick: () => show(offset + 50) }, "다음"));
      mount(results, h("p", { class: "muted", role: "status" }, items.length
        ? `${offset + 1}–${offset + items.length}건 표시 · 최근 변경순`
        : filtered ? "조건에 맞는 문의가 없습니다." : "문의가 없습니다."),
      items.length ? h("div", { class: "cards support-list" }, items.map(item => h("article", { class: "card" },
        h("div", { class: "row" }, badge(labels[item.category]), badge(statusLabels[item.status], item.status)),
        h("a", { href: `#${base}/${item.id}`, class: "support-title" }, item.title),
        item.unread ? h("span", { class: "badge booked" }, inbox ? "미확인" : "새 답변·변경") : null,
        h("small", { class: "muted" }, fmtDateTime(item.updated_at))))) : null,
      more || offset > 0 ? pages : null);
      if (attempt > 1) root.querySelector(".support-filters").scrollIntoView({ block: "nearest" });
    } catch (err) {
      if (version === attempt) mount(results, h("p", { class: "error-box", role: "alert" }, err.message),
        h("button", { class: "btn", onclick: () => show(offset) }, "다시 시도"));
    } finally {
      if (version === attempt) {
        results.removeAttribute("aria-busy");
      }
    }
  }
  for (const control of [status, unread]) control.addEventListener("change", () => show(0));
  mount(root, h("div", { class: "page-head" }, h("h1", {}, inbox ? "개발자 문의함" : "내 문의"),
    h("a", { class: "btn", href: "#/help" }, "도움말 · 문의")),
    inbox ? h("p", { class: "muted" }, "미확인 수는 관리자가 아직 확인하지 않은 문의 수입니다. 처리 상태와는 별개입니다.") :
      h("a", { class: "btn primary", href: "#/help/new" }, "문의 작성"),
    h("div", { class: "toolbar support-filters" }, status, h("label", { class: "check" }, unread, "미확인만"),
      h("button", { class: "btn", onclick: () => {
        status.value = ""; unread.checked = false; show(0);
      } }, "전체 보기")), results);
  supportCounts().catch(() => {});
  await show(initial.offset);
}

export async function renderDetail(root, { id }, inbox = false) {
  const path = `/api/support/tickets/${id}`;
  const query = `?inbox=${inbox}`;
  const destination = location.hash;
  const active = () => root.isConnected && location.hash === destination;
  let item = await get(path + query);
  if (!active()) return;
  const feedback = h("div", { class: "support-feedback" });
  const readError = h("div", {});
  const thread = h("div", { class: "support-thread" });
  const jump = h("button", { class: "btn", onclick: () => {
    const last = thread.lastElementChild;
    if (!last) return;
    last.tabIndex = -1;
    last.focus({ preventScroll: true });
    last.scrollIntoView({ block: "start" });
  } }, "최근 메시지로");
  const jumpArea = h("div", {});
  const statusBadge = h("span", {});
  const reopen = h("p", { class: "hint" }, "추가 내용을 보내면 다시 접수됩니다.");
  const content = h("textarea", { required: true, rows: 4, maxlength: 4000 });
  const send = h("button", { class: "btn primary", type: "submit" }, inbox ? "답변 보내기" : "추가 내용 보내기");
  const statusSelect = select(statuses, item.status);
  statusSelect.setAttribute("aria-label", "처리 상태");
  const saveStatus = h("button", { class: "btn" }, "상태 저장");
  const form = h("form", { class: "panel" }, field(inbox ? "개발자 답변" : "추가 내용", content),
    h("p", { class: "hint" }, "최대 4,000자. 비밀번호·인증번호·개인 상담 기록은 보내지 마세요."),
    reopen, send);
  const draft = guardDraft(form, () => Boolean(content.value), "작성 중인 답변을 버리고 이동할까요?");
  const current = () => form.isConnected && active();
  let writing = false;
  let mustReload = false;
  function updateControls() {
    send.disabled = saveStatus.disabled = statusSelect.disabled = writing || mustReload;
    content.readOnly = writing;
  }

  async function markRead() {
    if (!current()) return;
    if (document.hidden) {
      document.addEventListener("visibilitychange", markRead, { once: true });
      return;
    }
    mount(readError);
    const seen = item;
    try {
      if (seen.unread) {
        await post(path + "/read" + query, { updated_at: seen.updated_at });
        seen.unread = false;
        supportCounts(true).catch(() => {});
      } else supportCounts().catch(() => {});
    } catch {
      if (!current() || seen !== item) return;
      mount(readError, h("p", { role: "alert" }, "문의는 열렸지만 읽음 표시를 저장하지 못했습니다."),
        h("button", { class: "btn", onclick: markRead }, "읽음 표시 다시 시도"));
    }
  }

  function paint() {
    mount(statusBadge, badge(statusLabels[item.status], item.status));
    mount(jumpArea, item.messages.length > 3 ? jump : null);
    statusSelect.value = item.status;
    reopen.hidden = inbox || item.status !== "completed";
    mount(thread, item.messages.map(message => h("section", { class: "panel" + (message.is_developer ? " developer-reply" : "") },
      h("strong", {}, message.is_developer ? "개발자 답변" : "문의 작성자"),
      h("small", { class: "muted" }, ` · ${fmtDateTime(message.created_at)}`),
      h("p", { class: "pre" }, message.content))));
  }

  async function reload(message, changed) {
    if (!current()) return;
    try {
      const latest = await get(path + query);
      if (!current()) return;
      item = latest;
      mustReload = false;
      updateControls();
      paint();
      mount(feedback, h("p", {
        class: "notice " + (changed ? "support-changed" : "success"),
        role: changed ? "alert" : "status", tabindex: -1,
      }, message));
      if (changed) feedback.firstChild.focus();
      else if (!content.value) thread.lastElementChild?.scrollIntoView({ block: "nearest" });
      await markRead();
    } catch {
      if (!current()) return;
      // A successful send followed by a failed read must not offer to submit the same message twice.
      mustReload = true;
      updateControls();
      const retry = h("button", { class: "btn" }, "대화 다시 불러오기");
      retry.addEventListener("click", busy(retry, () => reload(message, changed)));
      mount(feedback, h("p", { class: "error-box", role: "alert" },
        message + " 최신 대화를 불러오지 못했습니다. 다시 확인해 주세요."),
      retry);
      retry.focus();
    }
  }

  async function write(reply) {
    if (writing || mustReload || !current()) return;
    if (reply && !content.value.trim()) {
      toast("내용을 입력하세요.", "error");
      content.focus();
      return;
    }
    writing = true;
    updateControls();
    const checked = { expected_updated_at: item.updated_at };
    try {
      if (reply) {
        await post(path + "/messages" + query, { ...checked, content: content.value });
        content.value = "";
        draft.release();
      } else await put(path + "/status", { ...checked, status: statusSelect.value });
      await reload(reply ? "메시지를 보냈습니다." : "처리 상태를 저장했습니다.", false);
    } catch (err) {
      if (!current()) return;
      if (err.code === "stale_ticket") {
        await reload("새로운 내용이 있어 요청을 중단했습니다. 작성 중인 내용은 유지됩니다. 최신 대화를 확인한 뒤 다시 시도해 주세요.", true);
      } else errorToast(err);
    } finally {
      writing = false;
      updateControls();
    }
  }
  form.addEventListener("submit", event => { event.preventDefault(); write(true); });
  saveStatus.addEventListener("click", () => write(false));
  paint();
  mount(root, h("div", { class: "page-head" }, h("h1", { class: "support-title" }, item.title),
    h("a", { class: "btn", href: inbox ? "#/help/inbox" : "#/help/mine" }, "목록으로")),
    h("div", { class: "panel support-meta" }, badge(labels[item.category]), " ", statusBadge,
      h("p", { class: "muted" }, `접수 ${fmtDateTime(item.created_at)} · 첨부 화면 #${item.page_path || "/"}`),
      inbox ? h("p", {}, `작성자: ${item.owner.name} (${item.owner.email})`) : null,
      inbox ? h("div", { class: "toolbar" }, field("처리 상태", statusSelect), saveStatus) : null, readError, jumpArea),
    feedback, thread, form);
  await markRead();
}
