import { busy, field, h, mount, select, toast } from "./ui.js";
import { CATS } from "./suggestion-categories.js";
import { guestJSON } from "./api.js";

const root = document.getElementById("view");
const anonymous = { credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer" };
const label = Object.fromEntries(CATS);
const backLink = () => h("a", { class: "btn", href: "#list" }, "목록");
const numberPattern = /^[1-9][0-9]{7}$/;
let viewRevision = 0;
let offset = 0;
let pending = false;
let dirty = false;

async function config() {
  const { response, data } = await guestJSON("/api/auth/config", {
    ...anonymous, headers: { "X-Anonymous-Check": "1" },
  });
  if (!response.ok) throw new Error("건의함을 열지 못했습니다.");
  if (!data.suggestions) throw new Error("현재 건의 접수가 중지되었습니다.");
  if (data.private_suggestions_ready !== true) {
    throw new Error("로그인 정보가 함께 전송되어 중단했습니다. 로그아웃하거나 새 비공개 창에서 열어 주세요.");
  }
  return data;
}

function message(error, write = false) {
  if (error instanceof TypeError || error instanceof SyntaxError || error.code === "timeout") {
    return write ? "처리 결과를 확인하지 못했습니다. 다시 보내기 전에 목록을 확인해 주세요." : "연결을 확인하고 다시 시도해 주세요.";
  }
  return error.message;
}

async function send(path, body, rev) {
  await config();
  if (viewRevision !== rev) return null;
  const { response, data } = await guestJSON("/api/suggestions/" + path, {
    ...anonymous, method: "POST", headers: { "Content-Type": "application/json", "X-Anonymous-Submit": "1" },
    body: JSON.stringify(body),
  }, path !== "board/read");
  if (!response.ok) throw new Error(data.message || "요청을 처리하지 못했습니다.");
  return data;
}

function status(row) {
  const done = row.answered || row.replies?.length;
  return h("span", { class: done ? "board-state answered" : "board-state" },
    done ? "답변 완료" : ({new: "접수", reviewed: "검토 중", archived: "처리 완료"})[row.status]);
}

function numberInput() {
  const input = h("input", { type: "text", inputmode: "numeric", autocomplete: "off", required: true,
    maxlength: 8, pattern: "[1-9][0-9]{7}", placeholder: "글 번호 8자리", "aria-label": "글 번호" });
  const form = h("form", { class: "board-find" }, input, h("button", { type: "submit", class: "btn" }, "조회"));
  form.onsubmit = event => {
    event.preventDefault();
    if (numberPattern.test(input.value)) location.hash = "post=" + input.value;
  };
  return form;
}

async function list(rev, cfg) {
  const { response, data } = await guestJSON("/api/suggestions/board?offset=" + offset, anonymous);
  if (rev !== viewRevision) return;
  if (!response.ok || !Array.isArray(data.items)) throw new Error("목록을 불러오지 못했습니다.");
  if (!data.items.length && offset) { offset = 0; return list(rev, cfg); }
  const rows = data.items.map(row => h("a", { class: "board-row", href: "#post=" + row.number },
    h("span", { class: "board-number" }, "#" + row.number),
    h("span", { class: "board-title" }, row.is_public ? row.title : "🔒 비밀글입니다"),
    status(row), h("time", { dateTime: row.submitted_on }, row.submitted_on)));
  function page(by) { offset += by; display(); }
  mount(root, h("div", { class: "page-head" }, h("h1", {}, "익명 건의함"),
    h("a", { class: "btn primary", href: "#write" }, "건의 작성")),
    numberInput(), rows.length ? h("section", { class: "board-list", "aria-label": "건의 목록" }, rows)
      : h("p", { class: "empty" }, "등록된 건의가 없습니다."),
    offset || data.more ? h("div", { class: "actions board-pages" },
      h("button", { class: "btn", disabled: !offset, onclick: () => page(-20) }, "이전"),
      h("span", {}, (offset / 20 + 1) + " 페이지"),
      h("button", { class: "btn", disabled: !data.more, onclick: () => page(20) }, "다음")) : null,
    cfg.notice ? h("a", { class: "board-privacy", href: "/privacy", target: "_blank", rel: "noreferrer" }, "개인정보처리방침") : null);
}

function password() {
  return h("input", { type: "password", inputmode: "numeric", autocomplete: "off", required: true,
    minlength: 6, maxlength: 6, pattern: "[0-9]{6}", placeholder: "숫자 6자리", "aria-label": "비밀번호" });
}

function operation(text, children, action, write = false) {
  const button = h("button", { type: "submit", class: "btn primary" }, text);
  const error = h("p", { class: "error-box", hidden: true, role: "alert", tabindex: -1 });
  const form = h("form", { class: "panel board-form", autocomplete: "off" }, children, error,
    h("div", { class: "actions" }, backLink(), button));
  form.onsubmit = busy(button, async () => {
    if (pending) return;
    pending = true;
    form.inert = true;
    error.hidden = true;
    try { await action(); }
    catch (e) {
      error.textContent = message(e, write);
      error.hidden = false;
    } finally {
      form.inert = false;
      pending = false;
      if (!error.hidden && form.isConnected) error.focus();
    }
  });
  return form;
}

function success(number, heading, secret) {
  dirty = false;
  offset = 0;
  history.replaceState(null, "", "#list");
  mount(root, h("section", {class: "panel board-success"},
    h("h1", {}, heading), h("p", {}, secret ? "비밀글" : "공개글"),
    h("strong", {class: "board-code"}, "#" + number),
    h("p", {}, "답변을 확인하려면 글 번호를 보관하세요."),
    h("div", { class: "actions" }, h("button", { class: "btn", onclick: async () => {
      try { await navigator.clipboard.writeText(number); toast("글 번호를 복사했습니다."); }
      catch { toast("글 번호를 길게 눌러 복사하세요."); }
    } }, "번호 복사"), h("button", { class: "btn primary", onclick: display }, "목록 보기"))));
  root.focus();
}

function editor(rev, item = null) {
  const category = select(CATS, item?.category || "lecture");
  const title = h("input", { required: true, maxlength: 100, autocomplete: "off", value: item?.title || "" });
  const content = h("textarea", { required: true, rows: 5, maxlength: 2000, autocomplete: "off" });
  content.value = item?.content || "";
  const pin = password();
  const secret = h("input", { type: "checkbox", checked: item && !item.is_public, disabled: !!item });
  const scope = h("p", { class: "board-scope", role: "status" });
  const describe = () => {
    scope.textContent = secret.checked ? "교수자·관리자와 비밀번호를 아는 사람만 볼 수 있습니다."
      : "제목·내용·답변을 누구나 볼 수 있습니다.";
  };
  secret.onchange = describe;
  describe();
  const form = operation(item ? "수정 저장" : "등록", [
    h("label", { class: "board-secret" }, secret, "비밀글 설정"), scope,
    field("유형", category), field("제목", title), field("내용", content),
    field("비밀번호", pin, item ? null : "연속·동일 숫자 제외 · 분실 시 복구 불가"),
    h("details", { class: "help-details" }, h("summary", {}, "익명성·알림 안내"),
      h("p", {}, "접수 즉시 교수자·관리자에게 알림이 갑니다. 글 내용이나 알림 시각으로 작성자가 추정될 수 있습니다.")),
    h("small", { class: "hint" }, "이름·학번·연락처 등 개인정보를 적지 마세요."),
  ], async () => {
    const body = { category: category.value, title: title.value.trim(), content: content.value.trim(), pin: pin.value };
    if (!body.title || !body.content) throw new Error("제목과 내용을 입력해 주세요.");
    if (item) Object.assign(body, { action: "edit", number: item.number, revision: item.revision });
    else body.is_public = !secret.checked;
    const result = await send(item ? "board/change" : "anonymous", body, rev);
    if (rev !== viewRevision) return;
    if (!result?.ok || (!item && !numberPattern.test(result.number))) throw new Error("결과를 확인하지 못했습니다. 목록을 확인해 주세요.");
    pin.value = "";
    success(item?.number || result.number, item ? "수정 완료" : "건의 접수 완료", secret.checked);
  }, true);
  form.addEventListener("input", () => { dirty = true; });
  mount(root, h("section", { class: "suggestion-writer", "aria-label": "익명 건의 작성" },
    h("h1", {}, item ? "건의 수정" : "건의 작성"), form));
}

function unlock(number, rev) {
  const pin = password();
  mount(root, h("h1", {}, "비밀글 #" + number), operation("확인", [field("비밀번호", pin)], async () => {
    const data = await send("board/read", { number, pin: pin.value }, rev);
    pin.value = "";
    if (viewRevision === rev) detail(data, rev);
  }));
  pin.focus();
}

function detail(item, rev) {
  const remove = () => {
    const pin = password();
    mount(root, h("h1", {}, "건의 삭제"), operation("삭제", [
      h("strong", {}, item.title), h("p", {}, "글과 답변이 목록에서 사라지며 복원할 수 없습니다."),
      field("비밀번호", pin),
    ], async () => {
      const data = await send("board/change", { action: "delete", number: item.number, revision: item.revision, pin: pin.value }, rev);
      if (rev !== viewRevision) return;
      if (!data?.ok) throw new Error("삭제 결과를 확인하지 못했습니다.");
      pin.value = "";
      offset = 0;
      location.replace("#list");
      toast("삭제 완료");
    }, true));
    pin.focus();
  };
  mount(root, h("div", { class: "page-head" }, h("h1", {}, "건의 #" + item.number), status(item)),
    h("article", { class: "panel" }, h("small", {}, label[item.category] + " · " + item.submitted_on),
      h("h2", { class: "board-subject" }, item.title), h("p", { class: "pre" }, item.content)),
    ...item.replies.map(r => h("section", { class: "panel" }, h("h2", {}, "답변"),
      h("small", {}, r.created_on), h("p", { class: "pre" }, r.content))),
    h("div", { class: "actions" }, backLink(), !item.replies.length ?
      h("button", { class: "btn", onclick: () => editor(rev, item) }, "수정") : null,
      h("button", { class: "btn danger", onclick: remove }, "삭제")));
  root.focus();
}

let previous = location.hash;
async function display() {
  const hash = location.hash;
  if (dirty && (pending || !window.confirm("작성 중인 건의를 버릴까요?"))) {
    history.replaceState(null, "", previous);
    return;
  }
  previous = hash;
  dirty = false;
  const rev = ++viewRevision;
  mount(root, h("p", { role: "status" }, "불러오는 중…"));
  try {
    const cfg = await config();
    if (rev !== viewRevision) return;
    if (hash.startsWith("#receipt=")) await readReceipt(root, hash, rev);
    else if (hash === "#write") editor(rev);
    else if (hash.startsWith("#post=")) {
      const number = hash.slice(6);
      if (!numberPattern.test(number)) throw new Error("글 번호를 확인해 주세요.");
      const { response, data } = await guestJSON("/api/suggestions/board/read", {
        ...anonymous, method: "POST", headers: { "Content-Type": "application/json", "X-Anonymous-Submit": "1" },
        body: JSON.stringify({ number }),
      });
      if (rev !== viewRevision) return;
      if (response.status === 403 && data.error === "private_post") return unlock(number, rev);
      if (!response.ok) throw new Error(data.message || "글을 열 수 없습니다.");
      detail(data, rev);
    } else await list(rev, cfg);
  } catch (error) {
    if (rev !== viewRevision) return;
    mount(root, h("p", { role: "alert", class: "error-box" }, message(error)),
      h("div", {class: "actions"}, h("button", {class: "btn", onclick: display}, "다시 시도"),
        h("a", {class: "btn", href: "/static/suggest.html"}, "목록")));
  }
}

window.addEventListener("beforeunload", event => {
  if (dirty) { event.preventDefault(); event.returnValue = true; }
});
window.addEventListener("hashchange", display);
window.addEventListener("pagehide", () => { viewRevision++; dirty = false; root.replaceChildren(); });
window.addEventListener("pageshow", event => { if (event.persisted) display(); });
await display();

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
      h("a", { class: "btn", href: "#write" }, "새 건의 작성")),
    backLink());
}
