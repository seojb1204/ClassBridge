// 공통 UI. 모든 텍스트는 textContent로 넣는다 (innerHTML 사용 금지 → XSS 방지).

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  if (tag === "input" && el.type === "text" && !el.placeholder) {
    const hint = { date: "YYYY-MM-DD", time: "HH:MM", "datetime-local": "YYYY-MM-DDTHH:MM" }[attrs?.type];
    if (hint) el.placeholder = hint;
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function mount(root, ...nodes) {
  root.replaceChildren(...nodes.flat(Infinity).filter((node) =>
    node !== null && node !== undefined && node !== false));
}

const currentToasts = new Map();
export function toast(message, kind = "info") {
  const key = kind + "\n" + message;
  currentToasts.get(key)?.();
  const box = document.getElementById("toasts");
  const t = h("div", { class: `toast toast-${kind}`, role: kind === "error" ? "alert" : "status" }, message);
  t.tabIndex = 0;
  t.setAttribute("aria-label", `${message} · 알림 닫기`);
  t.style.cursor = "pointer";
  let timer;
  // Removing the next toast on pointerdown moves the one being clicked
  // before pointerup. Leave the stack still until the chosen toast closes.
  const dismissOutside = event => {
    if (!event.composedPath().includes(box)) dismiss();
  };
  const dismiss = () => {
    clearTimeout(timer);
    currentToasts.delete(key);
    document.removeEventListener("pointerdown", dismissOutside);
    document.removeEventListener("keydown", dismissOutside);
    t.remove();
  };
  t.addEventListener("click", dismiss);
  t.addEventListener("keydown", event => {
    if (["Enter", " ", "Escape"].includes(event.key)) { event.preventDefault(); event.stopPropagation(); dismiss(); }
  });
  box.append(t);
  currentToasts.set(key, dismiss);
  if (kind !== "error") {
    document.addEventListener("pointerdown", dismissOutside);
    document.addEventListener("keydown", dismissOutside);
  }
  timer = setTimeout(dismiss, kind === "error" ? 6000 : 3500);
}

export function errorToast(e) { toast(e?.message || String(e), "error"); }

// window.confirm 대신 자체 모달 (브라우저 차단 대화상자 회피)
export function modal(title, body, actions, { closeOnBack = true, beforeClose = () => true, focusDialog = false } = {}) {
  return new Promise((resolve) => {
    const root = document.getElementById("modal-root");
    const returnFocus = document.activeElement;
    let pending = false;
    let closed = false;
    let box;
    const historyKey = closeOnBack ? `modal-${Date.now()}-${Math.random()}` : null;
    const originalUrl = location.href;
    let closing = false;
    let closeValue = null;
    const ownsHistory = () => historyKey && history.state?.classbridgeModal === historyKey;
    const finish = (value) => {
      if (closed) return;
      if (!beforeClose(value)) {
        closing = false;
        if (historyKey && !ownsHistory() && location.href === originalUrl)
          history.pushState({ ...history.state, classbridgeModal: historyKey }, "", originalUrl);
        return;
      }
      closed = true;
      document.removeEventListener("keydown", handleKeys);
      window.removeEventListener("hashchange", handleNavigation);
      window.removeEventListener("popstate", handleBack);
      root.replaceChildren();
      if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
      // A confirmed action can immediately issue a request. Let the browser
      // finish traversing the dialog history entry before starting that work.
      if (closing && historyKey) setTimeout(() => resolve(value), 0);
      else resolve(value);
    };
    const close = (value) => {
      if (closed || closing) return;
      if (ownsHistory() && location.href === originalUrl) {
        closing = true;
        closeValue = value;
        history.back();
      } else finish(value);
    };
    const handleBack = () => {
      if (ownsHistory()) return;
      // Do not abandon an in-flight reservation or permit duplicate submissions.
      if (pending && !closing && location.href === originalUrl) {
        history.pushState({ ...history.state, classbridgeModal: historyKey }, "", originalUrl);
        return;
      }
      finish(closing ? closeValue : null);
    };
    const handleNavigation = () => { if (!pending) finish(null); };
    const focusables = () => [...box.querySelectorAll(
      'button:not([disabled]), a[href], summary, input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    )].filter((el) => el.getClientRects().length > 0);
    const handleKeys = (event) => {
      if (closed) return;
      if (event.key === "Escape") {
        event.preventDefault();
        if (!pending) close(null);
      }
      if (event.key !== "Tab") return;
      const els = focusables();
      if (!els.length) { event.preventDefault(); box.focus(); return; }
      const first = els[0], last = els[els.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === box || !box.contains(document.activeElement))) {
        event.preventDefault(); last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !box.contains(document.activeElement))) {
        event.preventDefault(); first.focus();
      }
    };
    box = h("div", { class: "modal", role: "dialog", "aria-modal": "true", "aria-label": title,
      tabindex: -1 },
      h("h2", {}, title),
      h("div", { class: "modal-body" }, typeof body === "function" ? body(close) : body),
      h("div", { class: "modal-actions" },
        ...actions.map((action) => h("button", {
          class: action.primary ? "btn primary" : action.danger ? "btn danger" : "btn",
          onclick: async () => {
            if (pending || closed) return;
            if (!action.handler) { close(action.value); return; }
            pending = true;
            const buttons = box.querySelectorAll(".modal-actions button");
            buttons.forEach((btn) => { btn.disabled = true; });
            try {
              const result = await action.handler();
              if (result !== false) { close(result ?? action.value); return; }
            } catch (e) {
              errorToast(e);
            } finally {
              pending = false;
              if (!closed) buttons.forEach((btn) => { btn.disabled = false; });
            }
          },
        }, action.label))));
    const backdrop = h("div", { class: "backdrop", onclick: (e) => {
      if (e.target === backdrop && !pending) close(null);
    } }, box);
    root.replaceChildren(backdrop);
    if (closeOnBack) {
      // Same URL: Back consumes only this dialog entry, leaving the calendar intact.
      history.pushState({ ...history.state, classbridgeModal: historyKey }, "", originalUrl);
      window.addEventListener("popstate", handleBack);
    }
    document.addEventListener("keydown", handleKeys);
    window.addEventListener("hashchange", handleNavigation);
    (focusDialog ? box : focusables()[0] || box).focus({ preventScroll: true });
  });
}

export async function confirmAction(title, message, label = "확인", danger = false) {
  const r = await modal(title, h("p", {}, message), [
    { label: "취소", value: false }, { label, value: true, primary: !danger, danger },
  ]);
  return r === true;
}

export function field(label, input, hint) {
  return h("label", { class: "field" }, h("span", { class: "label" }, label), input,
    hint ? h("small", { class: "hint" }, hint) : null);
}

export function select(options, value) {
  const s = h("select", {});
  for (const [v, text] of options) s.append(h("option", { value: v }, text));
  if (value !== undefined) s.value = value;
  return s;
}

export function badge(text, kind = "") { return h("span", { class: `badge ${kind}` }, text); }

export function empty(text) { return h("p", { class: "empty" }, text); }

export function busy(btn, fn) {
  // 중복 클릭 방지: 처리 중 버튼 비활성화
  return async (...args) => {
    if (args[0]?.type === "submit") args[0].preventDefault();
    if (btn.disabled) return;
    btn.disabled = true;
    try { return await fn(...args); } finally { btn.disabled = false; }
  };
}

export const STATUS_LABEL = {
  expired: "기간 종료·결과 미확인", booked: "예약됨", cancelled: "취소됨", completed: "완료", no_show: "미참석",
  draft: "초안", published: "게시 중", closed: "종료", new: "새 건의", reviewed: "확인함", archived: "보관",
};
