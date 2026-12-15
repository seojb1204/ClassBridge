// Account data belongs only in the active selector. Empty forms do not
// download the directory. A typed query never silently changes the scope.
import { post } from "../api.js";
import { errorToast, field, h, mount } from "../ui.js";

export function studentLookup({ label, placeholder, onSelect = () => {} }) {
  const input = h("input", {
    type: "search", placeholder, autocomplete: "off", maxlength: 320,
    enterkeyhint: "search", "aria-label": label,
  });
  const browse = h("button", { type: "button", class: "btn", "aria-label": "학생 목록 보기" }, "목록");
  const lookup = h("div", { class: "student-search" }, field(label, input), browse);
  const results = h("div", { class: "student-results" });
  const status = h("small", { class: "hint", role: "status" });
  const panel = h("div", { class: "student-lookup" }, lookup, status, results);
  let selected = null;
  let version = 0;
  let timer;

  function labelButton() {
    const searching = input.value.trim();
    browse.textContent = searching ? "검색" : status.textContent ? "닫기" : "목록";
    browse.setAttribute("aria-label", searching ? "학생 검색" : status.textContent ? "학생 목록 닫기" : "학생 목록 보기");
  }

  function reset() {
    ++version;
    clearTimeout(timer);
    selected = null;
    input.value = "";
    status.textContent = "";
    labelButton();
    mount(results);
    mount(panel, lookup, status, results);
    onSelect(null);
    input.focus();
  }

  function choose(student) {
    ++version;
    clearTimeout(timer);
    selected = student;
    const clear = h("button", { class: "btn", type: "button", onclick: reset }, "선택 해제");
    mount(results);
    mount(panel, h("div", { class: "selected-account" },
      h("div", { role: "status" }, h("strong", {}, student.name || "이름 없음"), h("small", {}, student.email)), clear));
    onSelect(student);
    clear.focus({ preventScroll: true });
    panel.scrollIntoView({ block: "nearest" });
  }

  function search(offset = 0, debounce = false, focusResult = false) {
    const seq = ++version;
    clearTimeout(timer);
    const q = input.value.trim();
    mount(results);
    if (!q && debounce) { status.textContent = ""; labelButton(); return; }
    status.textContent = "학생 계정을 찾고 있습니다…";
    labelButton();
    const run = async () => {
      try {
        const { items, has_more: more } = await post("/api/students/search", { q, offset });
        if (seq !== version) return;
        status.textContent = items.length
          ? `${offset + 1}–${offset + items.length}명 · 이메일을 확인하고 선택하세요.`
          : "일치하는 활성 학생 계정이 없습니다.";
        const options = items.map(student => h("button", { class: "student-option", type: "button",
          onclick: () => choose(student) }, h("strong", {}, student.name || "이름 없음"), h("small", {}, student.email)));
        mount(results, options, more || offset > 0 ? h("div", { class: "actions" },
          h("button", { type: "button", class: "btn", disabled: !offset, onclick: () => search(offset - 20, false, true) }, "이전 학생"),
          h("button", { type: "button", class: "btn", disabled: !more, onclick: () => search(offset + items.length, false, true) }, "다음 학생")) : null);
        if (focusResult) options[0]?.focus();
      } catch (error) {
        if (seq !== version) return;
        status.textContent = "학생을 불러오지 못했습니다.";
        mount(results, h("button", { type: "button", class: "btn", onclick: () => search(offset) }, "다시 시도"));
        if (panel.isConnected) errorToast(error);
      }
    };
    if (debounce) timer = setTimeout(run, 280);
    else run();
  }

  input.addEventListener("input", e => {
    if (!e.isComposing) search(0, true);
    else { ++version; clearTimeout(timer); mount(results); status.textContent = ""; }
  });
  input.addEventListener("compositionend", () => search(0, true));
  input.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "Enter") { event.preventDefault(); search(0, false, true); }
    if (event.key === "ArrowDown" && results.firstElementChild) {
      event.preventDefault();
      results.querySelector("button")?.focus();
    }
  });
  panel.addEventListener("keydown", event => {
    if (event.key === "Escape" && !selected && (input.value || results.childElementCount || status.textContent)) {
      event.stopPropagation();
      event.preventDefault();
      reset();
    }
  });
  browse.onclick = () => {
    if (status.textContent && !input.value) reset();
    else search(0, false, true);
  };
  return { panel, input, get selected() { return selected; },
    get unresolved() { return !selected && !!input.value.trim(); } };
}
