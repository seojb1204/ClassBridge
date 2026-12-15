// 익명 건의함: 학생 제출 / 교수자·관리자 열람
import { get, post, put } from "../api.js";
import { can, feature } from "../state.js";
import { fmtDate } from "../time.js";
import { STATUS_LABEL, badge, busy, empty, errorToast, field, h, mount, select, confirmAction, modal } from "../ui.js";
import { renderAnalysis } from "./analysis.js";

import { CATS } from "../suggestion-categories.js";
const CAT_LABEL = Object.fromEntries(CATS);
let filter = { status: "", category: "", query: "", order: "newest" };
let trash = false;
let pageOffset = 0;
const PAGE_SIZE = 50;
let inboxVersion = 0;

async function confirmPermanent(title, message) {
  return (await modal(title, h("p", {}, message), [
    { label: "아니요", value: false }, { label: "예, 영구 삭제", value: true, danger: true },
  ])) === true;
}

export async function render(root) {
  if (can("suggestion:read")) return inbox(root);
  // Page title matches the menu label; the board is a section below the write action.
  mount(root, h("div", { class: "page-head" }, h("h1", {}, "익명 건의"),
    h("p", { class: "muted" }, "수업·과제·시설에 관한 의견을 계정과 연결하지 않고 전달합니다."),
    h("a", { class: "btn primary", href: "/static/suggest.html" }, "익명 건의하기")));
  const board = h("section", { class: "public-board" });
  root.append(board);
  await loadPublic(board);
}

async function inbox(root) {
  const version = ++inboxVersion;
  const path = location.hash;
  const isCurrent = () => version === inboxVersion && location.hash === path && root.isConnected;
  const q = new URLSearchParams({ trash, limit: PAGE_SIZE + 1, offset: pageOffset, order: filter.order });
  if (filter.status) q.set("status", filter.status);
  if (filter.category) q.set("category", filter.category);
  const listRequest = filter.query ? post("/api/suggestions/search", {
    query: filter.query, status: filter.status || null, category: filter.category || null,
    order: filter.order, trash, limit: PAGE_SIZE + 1, offset: pageOffset,
  }) : get(`/api/suggestions?${q}`);
  let list, stats;
  try { [list, stats] = await Promise.all([listRequest, get("/api/suggestions/stats")]); }
  catch (e) { if (isCurrent()) throw e; else return; }
  if (!isCurrent()) return;
  if (!list.length && pageOffset) { pageOffset -= PAGE_SIZE; return inbox(root); }
  const hasNext = list.length > PAGE_SIZE;
  list = list.slice(0, PAGE_SIZE);
  const st = select([["", "전체 상태"], ["new", "새 건의"], ["reviewed", "검토 중"], ["archived", "보관"]], filter.status);
  const ct = select([["", "전체 유형"], ...CATS], filter.category);
  st.setAttribute("aria-label", "건의 상태");
  ct.setAttribute("aria-label", "건의 유형");
  const order = select([["newest", "최근 접수일 먼저"], ["oldest", "오래된 접수일 먼저"]], filter.order);
  order.setAttribute("aria-label", "건의 정렬");
  const search = h("input", { type: "search", value: filter.query, maxlength: 200, autocomplete: "off",
    placeholder: "건의 내용 검색", "aria-label": "건의 내용 검색" });
  const reload = async () => { if (location.hash !== path || !root.isConnected) return; try { await inbox(root); } catch (e) { errorToast(e); } };
  const apply = () => { pageOffset = 0; filter = { ...filter, status: st.value, category: ct.value, order: order.value }; reload(); };
  order.addEventListener("change", apply);
  const searchForm = h("form", { class: "toolbar suggestion-search", role: "search" }, search,
    h("button", { type: "submit", class: "btn" }, "검색"),
    h("button", { type: "button", class: "btn", onclick: () => { filter.query = ""; pageOffset = 0; reload(); } }, "검색 지우기"));
  searchForm.addEventListener("submit", e => { e.preventDefault(); filter.query = search.value.trim(); pageOffset = 0; reload(); });
  const statusTabs = h("div", { class: "toolbar", "aria-label": "건의 상태 빠른 필터" },
    ...[["", "전체"], ["new", "새 건의"], ["reviewed", "검토 중"], ["archived", "보관"]].map(([value, label]) =>
      h("button", { type: "button", class: filter.status === value ? "btn primary" : "btn",
        "aria-pressed": String(filter.status === value), onclick: () => { filter.status = value; pageOffset = 0; reload(); } },
      `${label} ${value ? stats.by_status[value] || 0 : stats.total}`)));
  st.addEventListener("change", apply);
  ct.addEventListener("change", apply);
  const analysisBox = h("div", {});
  const aBtn = h("button", { class: "btn" }, "반복 의견 분석");
  aBtn.addEventListener("click", busy(aBtn, async () => {
    try { analysisBox.replaceChildren(renderAnalysis(await post("/api/analysis", { source: "suggestions" }))); }
    catch (e) { errorToast(e); }
  }));
  const emptyTrash = h("button", { class: "btn danger", type: "button" }, "휴지통 비우기");
  emptyTrash.onclick = busy(emptyTrash, async () => {
    try {
      const snapshot = await get("/api/suggestions/trash/preview");
      if (!isCurrent()) return;
      if (!snapshot.count) { await reload(); return; }
      const confirmed = await confirmPermanent("휴지통 비우기",
        `현재 휴지통 전체 ${snapshot.count}건과 모든 답변·내부 메모를 영구 삭제할까요? 검색 조건이나 현재 페이지와 관계없이 포함하며 복원할 수 없습니다. 확인 목록에 없는 다른 건의는 삭제하지 않습니다.`);
      if (!confirmed || !isCurrent()) return;
      await post("/api/suggestions/trash/empty", { confirmation: "영구 삭제", ids: snapshot.ids });
      if (isCurrent()) { pageOffset = 0; await reload(); }
    } catch (e) { errorToast(e); }
  });
  // Selection is scoped to the visible page and resets on navigation/filter/reload.
  const selected = new Set();
  const boxes = [];
  const allBox = h("input", { type: "checkbox", disabled: !list.length,
    "aria-label": "현재 페이지 전체 선택" });
  const selectionCount = h("span", { "aria-live": "polite" });
  const deleteSelected = h("button", { type: "button", class: "btn danger", disabled: true }, "선택 삭제");
  const syncSelection = () => {
    allBox.checked = list.length > 0 && selected.size === list.length;
    allBox.indeterminate = selected.size > 0 && selected.size < list.length;
    selectionCount.textContent = `${selected.size}건 선택 / 현재 페이지 ${list.length}건`;
    deleteSelected.disabled = selected.size === 0;
    boxes.forEach(({ id, checkbox }) => { checkbox.checked = selected.has(id); });
  };
  allBox.onchange = () => {
    selected.clear();
    if (allBox.checked) list.forEach(s => selected.add(s.id));
    syncSelection();
  };
  deleteSelected.onclick = busy(deleteSelected, async () => {
    const ids = [...selected];
    if (!ids.length) return;
    try {
      const confirmed = await confirmPermanent("선택한 건의 영구 삭제",
        `선택한 ${ids.length}건과 해당 답변·내부 메모를 영구 삭제할까요? 선택하지 않은 건의는 남으며, 삭제 후에는 복원할 수 없습니다.`);
      if (!confirmed || !isCurrent()) return;
      await post("/api/suggestions/trash/delete-selected", { confirmation: "영구 삭제", ids });
      if (isCurrent()) await reload();
    } catch (e) { errorToast(e); if (isCurrent()) await reload(); }
  });
  const cards = list.map(s => {
    if (!trash) return card(root, s);
    const checkbox = h("input", { type: "checkbox", "aria-label": `건의 선택: ${s.content.slice(0, 45)}` });
    checkbox.onchange = () => {
      if (checkbox.checked) selected.add(s.id); else selected.delete(s.id);
      syncSelection();
    };
    boxes.push({ id: s.id, checkbox });
    return card(root, s, h("label", { class: "trash-selection-label" }, checkbox, "선택"));
  });
  syncSelection();
  mount(root,
    h("div", { class: "page-head" }, h("h1", {}, "건의함"), h("span", { class: "muted" }, `전체 ${stats.total}건`)),
    h("div", { class: "toolbar" },
      h("button", { class: trash ? "btn" : "btn primary", onclick: () => { trash = false; pageOffset = 0; reload(); } }, "건의 목록"),
      h("button", { class: trash ? "btn primary" : "btn", onclick: () => { trash = true; pageOffset = 0; reload(); } }, "휴지통"), trash ? emptyTrash : null),
    // Counts only (not buttons): filtering uses the status tabs and the type selector below.
    h("p", { class: "muted suggestion-counts" }, "유형별 건수 · ", CATS.map(([k, label]) => `${label} ${stats.by_category[k] || 0}`).join(" · ")),
    trash ? null : statusTabs,
    searchForm,
    h("p", { class: "hint" }, "접수일 기준으로 정렬합니다. 익명성 보호를 위해 같은 날의 접수 순서는 표시하지 않습니다."),
    // Status already has quick tabs outside the trash; avoid a second status control there.
    h("div", { class: "filters" }, trash ? st : null, ct, order, can("ai:analyze") && ["demo", "external"].includes(feature("ai")) ? aBtn : null),
    analysisBox,
    trash ? h("section", { class: "trash-selection", "aria-label": "휴지통 선택 삭제" },
      h("div", { class: "toolbar" }, h("label", { class: "trash-selection-label" }, allBox, "현재 페이지 전체 선택"), selectionCount, deleteSelected),
      h("p", { class: "hint" }, "전체 선택 후 남길 항목의 체크를 해제하세요. 페이지 이동·검색·필터 변경 시 선택은 초기화됩니다.")) : null,
    list.length ? h("div", { class: "cards suggestion-queue" }, cards) : empty(trash ? "휴지통이 비어 있습니다." : "건의가 없습니다."), pager(reload, hasNext));
}

function card(root, s, selection = null) {
  const path = location.hash;
  const version = inboxVersion;
  let changing = false;
  const setStatus = async (status) => {
    if (changing || version !== inboxVersion) return;
    changing = true;
    try {
      await put(`/api/suggestions/${s.id}/status`, { status, expected_status: s.status });
    } catch (e) {
      errorToast(e);
      if (e.code !== "stale_suggestion") return;
    } finally { changing = false; }
    if (location.hash === path && version === inboxVersion) await inbox(root).catch(errorToast);
  };
  const notes = s.internal_notes || [];
  return h("div", { class: "card" }, selection,
    h("div", { class: "row" }, h("span", {}, h("span", { class: "suggestion-meta" }, CAT_LABEL[s.category]), " ", h("span", { class: "muted" }, fmtDate(s.submitted_on))),
      badge(s.status === "reviewed" ? "검토 중" : STATUS_LABEL[s.status], s.status)),
    h("div", { class: "suggestion-meta suggestion-scope" },
      h("strong", {}, s.is_public ? "로그인 이용자 공개" : "비공개"),
      s.is_public || s.can_reply_to_receipt ? h("span", {}, s.replies.length ? `답변 ${s.replies.length}개` : "미답변") : null,
      !s.is_public ? h("span", {}, notes.length ? `내부 메모 ${notes.length}개` : "내부 메모 없음") : null),
    s.content.length > 160 ? h("div", {}, h("p", { class: "pre" }, s.content.slice(0, 160) + "…"),
      h("details", {}, h("summary", {}, "건의 내용 전체 보기"), h("p", { class: "pre" }, s.content)))
      : h("p", { class: "pre" }, s.content), s.replies.length ? replyList(s) : null,
    notes.map(note => h("section", { class: "staff-suggestion-note" },
      h("strong", {}, "내부 메모 · 교수자·관리자 전용"), h("small", {}, " · " + fmtDate(note.created_on)),
      note.legacy ? h("p", { class: "hint" }, "이전 기록은 전달 여부를 구분할 수 없어 현재 확인 링크에 표시하지 않습니다.") : null,
      h("p", { class: "pre" }, note.content))),
    managementButtons(root, s),
    trash ? null : h("div", { class: "actions" },
      s.status !== "reviewed" ? h("button", { class: "btn small", onclick: () => setStatus("reviewed") }, "검토 중으로") : null,
      s.status !== "archived" ? h("button", { class: "btn small", onclick: () => setStatus("archived") }, "보관") : null,
      s.status !== "new" ? h("button", { class: "btn small", onclick: () => setStatus("new") }, "새 건의로") : null));
}


function pager(refresh, hasNext) {
  if (pageOffset === 0 && !hasNext) return null;
  const currentOffset = pageOffset;
  const move = delta => { pageOffset = Math.max(0, currentOffset + delta); refresh(); };
  return h("div", { class: "toolbar" },
    h("button", { class: "btn", disabled: pageOffset === 0, onclick: () => move(-PAGE_SIZE) }, "이전 건의"),
    h("span", {}, `${Math.floor(pageOffset / PAGE_SIZE) + 1} 페이지`),
    h("button", { class: "btn", disabled: !hasNext, onclick: () => move(PAGE_SIZE) }, "다음 건의"));
}

function replyList(s) {
  return h("div", { class: "suggestion-replies" }, s.replies.map((r) => h("section", { class: "notice" },
    h("strong", {}, s.is_public ? "교수자 답변" : "확인 링크에 표시되는 답변"), h("small", { class: "muted" }, ` · ${fmtDate(r.created_on)}`),
    h("p", { class: "pre" }, r.content))));
}

function composeButton(root, s, audience) {
  const [title, explanation, submit] = {
    public: ["답변 달기", "모든 로그인 이용자에게 공개됩니다. 개인 상담 정보는 적지 마세요.", "공개 답변 등록"],
    receipt: ["확인 링크로 답변", "확인 링크를 가진 사람은 누구나 이 답변을 볼 수 있습니다. 개인 상담 정보는 적지 마세요.", "답변 등록"],
    staff: ["내부 메모", "교수자·관리자만 볼 수 있습니다. 확인 링크에 표시되지 않습니다.", "메모 저장"],
  }[audience];
  const path = location.hash, version = inboxVersion;
  const current = () => root.isConnected && version === inboxVersion && path === location.hash;
  const button = h("button", { class: "btn", type: "button" }, title);
  button.onclick = busy(button, async () => {
    if (!current()) return;
    const input = h("textarea", { rows: 5, maxlength: 2000, autocomplete: "off" });
    const error = h("p", { class: "error-box", role: "alert", hidden: true });
    const saved = await modal(title, h("div", {},
      h("p", { class: "pre suggestion-context" }, s.content), h("p", {}, explanation),
      field(audience === "staff" ? "메모 내용" : "답변 내용", input, "최대 2,000자"), error), [
      { label: "취소", value: false }, { label: submit, primary: true, handler: async () => {
        if (!current()) return false;
        const content = input.value.trim();
        if (content) {
          try {
            await post(`/api/suggestions/${s.id}/replies`, { content, audience });
            return true;
          } catch (err) { error.textContent = err.message; }
        } else error.textContent = "내용을 입력해 주세요.";
        error.hidden = false;
        input.focus();
        return false;
      } },
    ], { closeOnBack: true });
    if (saved && current()) await inbox(root).catch(errorToast);
  });
  return button;
}

function managementButtons(root, s) {
  const path = location.hash, version = inboxVersion;
  let pending = false;
  const action = async (name) => {
    if (pending) return;
    pending = true;
    try {
      let body = {};
      if (name === "purge") {
        if (!(await confirmPermanent("건의 영구 삭제", "이 건의 1건과 모든 답변·내부 메모를 영구 삭제할까요? 복원할 수 없습니다."))) return;
        body = { confirmation: "영구 삭제" };
      } else if (!(await confirmAction(name === "trash" ? "휴지통 이동" : "건의 복원",
        name === "trash" ? "게시판에서 숨깁니다. 휴지통에서 복원할 수 있습니다." : "기존 공개 범위로 복원합니다.", "확인", name === "trash"))) return;
      if (location.hash !== path || !root.isConnected || inboxVersion !== version) return;
      await post(`/api/suggestions/${s.id}/${name}`, body);
      if (location.hash === path) await inbox(root);
    } catch (e) { errorToast(e); }
    finally { pending = false; }
  };
  return h("div", { class: "actions" }, trash ? [
    h("button", { class: "btn", onclick: () => action("restore") }, "복원"),
    h("button", { class: "btn danger", onclick: () => action("purge") }, "영구 삭제"),
  ] : [
    s.is_public ? composeButton(root, s, "public") : composeButton(root, s, "staff"),
    !s.is_public && s.can_reply_to_receipt ? composeButton(root, s, "receipt") : null,
    h("button", { class: "btn danger", onclick: () => action("trash") }, "휴지통으로"),
  ]);
}

async function loadPublic(root) {
  try {
    const offset = pageOffset;
    const rows = await get(`/api/suggestions/public?limit=${PAGE_SIZE + 1}&offset=${offset}`);
    if (!root.isConnected || offset !== pageOffset) return;
    if (!rows.length && offset) { pageOffset -= PAGE_SIZE; return loadPublic(root); }
    const list = rows.slice(0, PAGE_SIZE);
    mount(root, h("h2", {}, "공개 건의 게시판"), h("p", { class: "muted" }, "작성자가 공개를 선택한 건의입니다. 모든 로그인 이용자가 볼 수 있으며 교수자·관리자만 답변합니다."),
      list.length ? h("div", { class: "cards" }, list.map((s) => h("article", { class: "card" },
        h("div", { class: "row" }, h("span", { class: "suggestion-meta" }, CAT_LABEL[s.category]), badge(s.replies.length ? "답변 완료" : "접수")),
        h("p", { class: "pre" }, s.content), replyList(s)))) : empty("공개된 건의가 없습니다."),
      pager(() => loadPublic(root), rows.length > PAGE_SIZE));
  } catch (e) { mount(root, h("p", { class: "error-box" }, e.message)); }
}
