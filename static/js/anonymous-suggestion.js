import { busy, errorToast, field, h, mount, select, toast } from "./ui.js";
import { CATS } from "./suggestion-categories.js";
import { announceLogout } from "./session.js";
import { guestJSON } from "./api.js";

async function writerConfig() {
  const { response, data } = await guestJSON("/api/auth/config", { credentials: "omit", cache: "no-store",
    referrerPolicy: "no-referrer", headers: { "X-Anonymous-Check": "1" } });
  if (!response.ok) throw new Error("건의함을 열지 못했습니다.");
  return data;
}

// A logged-in student may publish to the board (account-required, per-account rate
// limit). Guests can only send private suggestions; the server enforces this too.
async function signedInStudent() {
  try {
    const { response, data: me } = await guestJSON("/api/me", { credentials: "same-origin", cache: "no-store" });
    if (!response.ok) return null;
    return (me.permissions || []).includes("suggestion:submit") ? me : null;
  } catch { return null; }
}

async function submitForm(root, revision, config) {
  const me = await signedInStudent();
  if (revision !== viewRevision) return;
  const cat = select(CATS, "lecture");
  const content = h("textarea", { rows: 6, maxlength: 2000, required: true, autocomplete: "off", placeholder: "자유롭게 의견을 남겨 주세요." });
  const visibility = me ? select([["private", "교수자·관리자에게만 전달"], ["public", "로그인한 이용자에게 공개"]], "private") : null;
  const counter = h("small", { class: "hint" }, "0 / 2000");
  content.addEventListener("input", () => { counter.textContent = `${content.value.length} / 2000`; });
  const btn = h("button", { class: "btn primary", type: "submit" }, "익명으로 제출");
  const fields = h("div", {}, field("유형", cat), field("내용", content), h("div", { class: "writer-actions" }, counter, btn));
  const signOut = h("button", { type: "button", class: "btn" }, "로그아웃하고 비공개로 작성");
  const privateHint = "로그인 없이 보낸 건의는 교수자·관리자에게만 전달되며 게시판에 공개되지 않습니다. 다른 학생에게 공개하려면 로그인 후 작성해 주세요. 제출 후 받는 확인 링크로 본인 글과 답변을 다시 볼 수 있으며, 링크를 다른 사람에게 공유하지 마세요.";
  const scopeHint = h("p", { class: "hint guest-visibility" }, visibility
    ? "공개 선택 시 모든 로그인 이용자가 내용과 교수자 답변을 봅니다. 공개 글은 로그인한 계정으로만 올릴 수 있지만, 작성자 계정은 건의에 저장되지 않습니다. 제출 후 받는 확인 링크를 다른 사람에게 공유하지 마세요."
    : privateHint);
  const heading = h("strong");
  const recheck = h("button", { type: "button", class: "btn" }, "다시 확인");
  const blocked = h("section", { class: "notice", role: "status", tabindex: -1 },
    heading,
    h("p", {}, "이 브라우저는 로그인 정보도 함께 보냅니다. 로그아웃하거나 로그인하지 않은 비공개 창에서 열어 주세요."),
    me ? h("p", { class: "hint" }, "로그아웃하면 이 브라우저의 다른 탭도 함께 로그아웃됩니다.") : null,
    h("div", { class: "actions" }, me ? signOut : null, recheck));
  let ready = config.private_suggestions_ready === true;
  const updateScope = () => {
    const mustStop = !ready && visibility?.value !== "public";
    blocked.hidden = !mustStop;
    fields.hidden = mustStop;
    scopeHint.hidden = mustStop;
    heading.textContent = content.value ? "보내지 않았습니다. 작성한 글은 이 창에 남아 있습니다." : "비공개로 작성하려면 로그인 정보를 분리해 주세요.";
  };
  visibility?.addEventListener("change", updateScope);
  updateScope();
  async function checkAgain() {
    ready = (await writerConfig()).private_suggestions_ready === true;
    if (revision !== viewRevision) return;
    if (!ready) throw new Error("로그인 정보가 아직 전송됩니다. 새 비공개 창에서 열어 주세요.");
    if (visibility) { visibility.value = "private"; visibility.closest("label")?.remove(); }
    scopeHint.textContent = privateHint;
    updateScope();
    content.focus();
  }
  recheck.onclick = busy(recheck, () => checkAgain().catch(errorToast));
  signOut.onclick = busy(signOut, async () => {
    try {
      const { response, data } = await guestJSON("/auth/logout", { method: "POST", credentials: "same-origin",
        headers: { "X-CSRF-Token": me.csrf_token } }, true);
      if (!response.ok || data?.ok !== true) throw new Error("로그인 상태를 다시 확인하거나 새 비공개 창에서 열어 주세요.");
      announceLogout();
      if (revision !== viewRevision) return;
      await checkAgain();
      if (revision === viewRevision) toast("로그아웃했습니다. 비공개로 작성할 수 있습니다.");
    } catch (e) { errorToast(e); }
  });
  const form = h("form", { class: "panel" },
    h("p", { class: "muted" }, "이 건의는 Google 계정과 연결되지 않습니다."),
    config.notice ? h("a", { href: "/privacy", target: "_blank", rel: "noopener" }, "개인정보처리방침") : null,
    visibility ? field("공개 범위", visibility) : null,
    scopeHint, blocked, fields);
  form.addEventListener("submit", busy(btn, async (e) => {
    e.preventDefault();
    if (fields.hidden) return;
    if (!content.value.trim()) { content.focus(); toast("건의 내용을 입력해 주세요.", "error"); return; }
    fields.inert = true;
    if (visibility) visibility.disabled = true;
    try {
      const isPublic = visibility?.value === "public";
      if (!isPublic) {
        const check = await writerConfig();
        if (revision !== viewRevision || !form.isConnected) return;
        if (!check.suggestions) throw new Error("현재 건의 접수가 중지되었습니다.");
        ready = check.private_suggestions_ready === true;
        if (!ready) { updateScope(); blocked.focus(); return; }
      }
      const { response, data: r } = isPublic
        ? await guestJSON("/api/suggestions", {
          method: "POST", credentials: "same-origin", referrerPolicy: "no-referrer",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": me.csrf_token },
          body: JSON.stringify({ category: cat.value, content: content.value, is_public: true }),
        }, true)
        : await guestJSON("/api/suggestions/anonymous", {
          method: "POST", credentials: "omit", referrerPolicy: "no-referrer",
          headers: { "Content-Type": "application/json", "X-Anonymous-Submit": "1" },
          body: JSON.stringify({ category: cat.value, content: content.value, is_public: false }),
        }, true);
      if (revision !== viewRevision || !form.isConnected) return;
      if (!response.ok) throw new Error(r.message || "건의를 제출하지 못했습니다.");
      if (r?.ok !== true || !/^[A-Za-z0-9_-]{43}$/.test(r.receipt_token || "")) {
        throw new Error("확인 링크를 받지 못했습니다. 입력은 유지됩니다. 중복으로 제출하지 않도록 주의하세요.");
      }
      toast(r.message || "건의가 접수되었습니다.", "success");
      showReceipt(root, r.receipt_token);
      content.value = "";
      counter.textContent = "0 / 2000";
      if (visibility) visibility.value = "private";
    } catch (err) {
      if (revision === viewRevision) errorToast(err instanceof TypeError || err instanceof SyntaxError || err.code === "timeout"
        ? "접수 여부를 확인하지 못했습니다. 입력은 유지됩니다. 중복으로 제출하지 않도록 주의하세요." : err);
    } finally {
      fields.inert = false;
      if (visibility) visibility.disabled = false;
    }
  }));
  mount(root, h("section", { class: "suggestion-writer", "aria-label": "익명 건의 작성" },
    h("div", { class: "page-head" }, h("h1", {}, "익명 건의함")),
    h("p", { class: "privacy-summary" },
      "계정과 연결되지 않지만, 제출 시각이나 상황으로 작성자가 추측될 수 있습니다. 민감한 내용 작성에 유의하세요."),
    h("details", { class: "help-details" }, h("summary", {}, "익명성·알림 안내 자세히"),
      h("p", {}, "새 건의 접수 즉시 교수자·관리자 알림을 생성합니다. 알림에 작성자나 건의 내용은 포함하지 않지만, 알림 시각이 저장·표시되므로 제출 시점을 추정할 수 있습니다."),
      h("p", {}, "실제 확인·휴대폰 수신은 앱 접속·기기 연결 상태에 따라 늦어질 수 있습니다.")),
    form, h("a", { class: "btn", href: "/#/suggestions" }, "공개 건의 게시판 (로그인 필요)")));

}

const root = document.getElementById("view");
let viewRevision = 0;
async function display() {
  const revision = ++viewRevision;
  const hash = location.hash;
  // Clear private content immediately, including Back, invalid links and refresh
  // after a staff member has trashed the suggestion. Ignore late requests.
  mount(root, h("p", { class: "muted page-loading", role: "status" }, "익명 건의함을 불러오는 중입니다…"));
  try {
    const config = await writerConfig();
    if (revision !== viewRevision || hash !== location.hash) return;
    if (!config.suggestions) mount(root, h("p", {}, "현재 건의 접수가 중지되었습니다."));
    else if (hash.startsWith("#receipt=")) {
      if (config.private_suggestions_ready !== true) {
        throw new Error("로그인 정보와 확인 링크를 함께 보내지 않도록 조회를 중단했습니다. 로그아웃한 뒤 다시 시도하거나 새 비공개 창에서 이 링크를 열어 주세요.");
      }
      await readReceipt(root, hash, revision);
    } else await submitForm(root, revision, config);
  } catch (error) {
    if (revision !== viewRevision) return;
    mount(root, h("p", { role: "alert", class: "error-box" }, error instanceof TypeError || error instanceof SyntaxError
      ? "건의함에 연결하지 못했습니다. 인터넷 연결을 확인한 후 다시 시도해 주세요." : error.message),
    h("button", { class: "btn", onclick: display }, "다시 시도"),
    h("a", { class: "btn", href: "/static/suggest.html" }, "새 건의 작성"));
  }
}


function showReceipt(root, token) {
  const url = `${location.origin}/static/suggest.html#receipt=${token}`;
  const link = h("input", { value: url, readonly: true, autocomplete: "off", "aria-label": "내 건의 확인 링크" });
  mount(root, h("h1", {}, "건의가 접수되었습니다"),
    h("p", {}, "답변 담당: 교수자·관리자. 아래 링크에서 접수·검토·답변 상태를 확인하세요."),
    h("p", { class: "warn" }, "링크를 가진 사람은 비공개 글과 답변도 볼 수 있습니다. 본인만 보관하세요. 링크를 잃어버리면 계정으로 복구할 수 없습니다."),
    link, h("div", { class: "actions receipt-actions" }, h("button", { class: "btn", onclick: async () => {
      try { await navigator.clipboard.writeText(url); toast("확인 링크를 복사했습니다", "success"); }
      catch { link.focus(); link.select(); toast("링크를 선택했습니다. 길게 눌러 복사해 주세요."); }
    } }, "확인 링크 복사"), h("a", { class: "btn primary", href: url }, "내 건의 확인"),
    h("a", { class: "btn", href: "/static/suggest.html" }, "새 건의 작성"),
    h("a", { class: "btn", href: "/#/suggestions" }, "공개 건의 게시판 (로그인 필요)")));
}
async function readReceipt(root, hash, revision) {
  const token = hash.slice("#receipt=".length);
  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) throw new Error("확인 링크가 올바르지 않습니다. 복사한 주소 전체를 확인해 주세요.");
  const { response, data } = await guestJSON("/api/suggestions/receipt", { method: "POST", credentials: "omit", cache: "no-store",
    referrerPolicy: "no-referrer", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }) });
  if (revision !== viewRevision || hash !== location.hash) return;
  if (!response.ok) throw new Error(data.message || "확인 링크가 올바르지 않습니다.");
  const status = data.replies.length ? "답변 완료" : ({new: "접수", reviewed: "검토 중", archived: "처리 완료"})[data.status];
  mount(root, h("h1", {}, "내 건의 확인"), h("p", {}, `처리 상태: ${status}`),
    h("p", { class: "hint" }, data.is_public ? "로그인한 이용자에게 공개된 건의입니다." : "교수자·관리자와 확인 링크를 가진 사람만 볼 수 있는 비공개 건의입니다."),
    h("section", { class: "panel" }, h("h2", {}, "보낸 내용"), h("p", { class: "pre" }, data.content)),
    ...data.replies.map(reply => h("section", { class: "panel" }, h("h2", {}, "답변"), h("p", { class: "pre" }, reply.content))),
    h("div", { class: "actions receipt-actions" },
      h("button", { class: "btn", onclick: display }, "답변 새로고침"),
      h("a", { class: "btn", href: "/static/suggest.html" }, "새 건의 작성")),
    h("a", { class: "btn", href: "/#/suggestions" }, "공개 건의 게시판 (로그인 필요)"));
}
window.addEventListener("hashchange", display);
window.addEventListener("pagehide", () => { viewRevision++; root.replaceChildren(); });
window.addEventListener("pageshow", event => { if (event.persisted) display(); });
await display();
