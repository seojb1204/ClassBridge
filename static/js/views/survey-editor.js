// 교수자·관리자: 구글폼형 설문 편집기 (초안에서만 문항 편집, 게시 후 잠금)
import { get, patch, post } from "../api.js";
import { go } from "../router.js";
import { isoToKstInput, kstInputToIso } from "../time.js";
import { STATUS_LABEL, badge, busy, confirmAction, errorToast, field, h, mount, select, toast } from "../ui.js";
import { renderForm } from "./survey-form.js";
import { AGREEMENT_SCALE, scaleLabels } from "../survey-scale.js";
import { showSurveyQr, surveyUrl } from "../components/survey-share.js";
import { guardDraft } from "../components/unsaved.js";

const TYPES = [["long", "직접 입력 (소감형)"], ["scale5", "5점 척도"], ["single", "선택지 고르기 (1개)"]];
const LEGACY_TYPES = {short: "기존 단답형", multi: "기존 복수 선택", dropdown: "기존 드롭다운"};
const CHOICE = new Set(["single", "multi", "dropdown"]);

export async function render(root, { id }, updated = null) {
  const s = id === "new" ? { id: null, title: "", description: "", course_name: "", semester: "",
    status: "draft", questions: [], min_results: (await get("/api/surveys/defaults")).min_results, access_mode: "login",
    opens_at: null, closes_at: null } : updated || await get(`/api/surveys/${id}`);
  if (!root.isConnected) return;
  const model = structuredClone(s);
  const locked = s.status !== "draft";
  const conflict = h("div", { class: "survey-conflict" });
  const removed = [];
  const access = select([["login", "로그인 필요 (Google 계정당 1회)"], ["anonymous", "익명 참여 (로그인 없음)"]], model.access_mode);
  access.disabled = locked;
  let preview = false;

  const title = h("input", { type: "text", class: "title-input", maxlength: 200, placeholder: "설문 제목",
    "aria-label": "설문 제목", required: true, value: model.title });
  const desc = h("textarea", { rows: 2, maxlength: 5000, placeholder: "설명 (선택)", "aria-label": "설문 설명" });
  desc.value = model.description;
  const course = h("input", { type: "text", maxlength: 120, value: model.course_name || "", disabled: locked,
    placeholder: "교과목 (예: 항공서비스 실무)" });
  const semester = h("input", { type: "text", maxlength: 40, value: model.semester || "", disabled: locked,
    placeholder: "학기 (예: 2026-2)" });
  const opens = h("input", { type: "datetime-local", value: isoToKstInput(model.opens_at), disabled: locked });
  const closes = h("input", { type: "datetime-local", value: isoToKstInput(model.closes_at), disabled: s.status === "closed" });
  const minRes = h("input", { type: "number", min: 1, max: 50, required: true, value: model.min_results, disabled: locked });
  const qBox = h("div", { class: "questions" });
  const body = h("div", {});
  const reminder = h("span", { role: "status" });
  // Compare the editor itself, not the responses typed into a preview.
  const snapshot = () => JSON.stringify([title.value, desc.value, course.value, semester.value,
    access.value, opens.value, closes.value, minRes.value, model.questions]);
  let original = snapshot();
  const draft = guardDraft(body, () => snapshot() !== original,
    "저장하지 않은 설문 변경 사항을 버리고 이동할까요? 취소하면 계속 편집할 수 있습니다.",
    dirty => mount(reminder, dirty ? badge("저장 전", "new") : null));

  function drawQuestions() {
    const cards = model.questions.map((q, i) => questionCard(q, i));
    if (removed.length) {
      const { question, index } = removed.at(-1);
      const restore = h("button", { class: "btn", disabled: cards.length >= 50, onclick: () => {
        removed.pop();
        const at = Math.min(index, model.questions.length);
        model.questions.splice(at, 0, question);
        drawQuestions();
        qBox.querySelectorAll(".q-title")[at]?.focus();
      } }, "삭제 되돌리기");
      cards.splice(index, 0, h("div", { class: "notice question-undo" },
        h("span", { role: "status" }, `${index + 1}번 문항을 삭제했습니다. 저장 전까지 되돌릴 수 있습니다.`), restore));
    }
    qBox.replaceChildren(...cards);
    if (!locked) qBox.append(h("div", { class: "question-actions" },
      h("button", { class: "btn add-q", disabled: model.questions.length >= 50, onclick: () => {
        model.questions.push({ qtype: "long", title: "", required: false, options: [] });
        drawQuestions();
        qBox.querySelectorAll(".q-title")[model.questions.length - 1]?.focus();
      } }, "+ 문항 추가"),
      model.questions.length ? h("button", { class: "btn primary", onclick: () => saveBtn.click() },
        "입력한 내용 저장") : null));
    draft.update();
  }

  function questionCard(q, i) {
    const t = h("input", { type: "text", class: "q-title", maxlength: 500, placeholder: `${i + 1}번 문항`, value: q.title, disabled: locked });
    t.setAttribute("aria-label", `${i + 1}번 문항 제목`);
    t.addEventListener("input", () => { q.title = t.value; });
    const type = select(LEGACY_TYPES[q.qtype] ? [...TYPES, [q.qtype, LEGACY_TYPES[q.qtype]]] : TYPES, q.qtype);
    type.setAttribute("aria-label", `${i + 1}번 문항 유형`);
    type.disabled = locked;
    type.addEventListener("change", () => {
      q.qtype = type.value;
      q.options = q.qtype === "scale5" ? [...AGREEMENT_SCALE] : CHOICE.has(q.qtype) ? ["선택지 1", "선택지 2"] : [];
      drawQuestions();
    });
    const req = h("input", { type: "checkbox", checked: q.required, disabled: locked });
    req.addEventListener("change", () => { q.required = req.checked; });
    const move = (d) => {
      const j = i + d;
      if (j < 0 || j >= model.questions.length) return;
      [model.questions[i], model.questions[j]] = [model.questions[j], model.questions[i]];
      drawQuestions();
      qBox.querySelectorAll(".q-title")[j]?.focus();
    };
    return h("div", { class: "q-card" },
      h("div", { class: "q-row" }, t, type),
      CHOICE.has(q.qtype) ? optionsEditor(q) : h("p", { class: "muted" },
        q.qtype === "scale5" ? scaleLabels(q).map((label, index) => `${index + 1} ${label}`).join(" / ") +
          " · 예: 강의 설명이 이해하기 쉬웠다. 한 문항에는 한 가지 내용만 질문하세요."
          : q.qtype === "long" ? "학생이 직접 소감을 입력합니다. 예: 이번 강의에서 개선할 점을 적어 주세요." : "기존 단답 응답"),
      h("div", { class: "q-foot" },
        h("label", { class: "check" }, req, "필수"),
        locked ? null : h("span", { class: "q-tools" },
          h("button", { class: "link", disabled: i === 0, onclick: () => move(-1), "aria-label": `${i + 1}번 문항 위로` }, "▲"),
          h("button", { class: "link", disabled: i === model.questions.length - 1,
            onclick: () => move(1), "aria-label": `${i + 1}번 문항 아래로` }, "▼"),
          h("button", { class: "link danger", "aria-label": `${i + 1}번 문항 삭제`, onclick: () => {
            removed.push({ question: model.questions.splice(i, 1)[0], index: i });
            drawQuestions();
            qBox.querySelector(".question-undo button")?.focus();
          } }, "삭제"))));
  }

  function optionsEditor(q) {
    const box = h("div", { class: "options" });
    q.options.forEach((o, k) => {
      const inp = h("input", { type: "text", value: o, maxlength: 200, disabled: locked,
        "aria-label": `${model.questions.indexOf(q) + 1}번 문항 선택지 ${k + 1}` });
      inp.addEventListener("input", () => { q.options[k] = inp.value; });
      box.append(h("div", { class: "opt" }, h("span", { class: "dot" }, q.qtype === "multi" ? "☐" : "○"), inp,
        locked || q.options.length <= 2 ? null : h("button", { class: "link danger", "aria-label": `선택지 ${k + 1} 삭제`,
          onclick: () => { q.options.splice(k, 1); drawQuestions(); } }, "✕")));
    });
    if (!locked && q.options.length < 20) {
      box.append(h("button", { class: "link", onclick: () => { q.options.push(`옵션 ${q.options.length + 1}`); drawQuestions(); } }, "+ 선택지 추가"));
    }
    return box;
  }

  function payload() {
    const p = { title: title.value, description: desc.value, expected_revision: model.revision };
    // Closed surveys only accept title/description. Avoid truncating seconds
    // on a previously published deadline when only the wording was edited.
    if (!locked || (!closes.disabled && closes.value !== isoToKstInput(model.closes_at))) {
      p.closes_at = kstInputToIso(closes.value);
    }
    if (!locked) {
      Object.assign(p, { questions: model.questions, opens_at: kstInputToIso(opens.value),
        min_results: +minRes.value, course_name: course.value, semester: semester.value, access_mode: access.value });
    }
    return p;
  }

  async function report(error) {
    if (!root.isConnected) return;
    if (error.code !== "stale_survey") { errorToast(error); return; }
    try {
      const latest = await get(`/api/surveys/${model.id}`);
      if (!conflict.isConnected) return;
      // Do not rebase unseen questions over a colleague's work.
      mount(conflict, h("section", { class: "notice", role: "alert", tabindex: -1 },
        h("strong", {}, "다른 화면에서 설문이 바뀌어 요청을 중단했습니다."),
        h("p", {}, `최신 설문 · ${latest.title} · ${STATUS_LABEL[latest.status]} · 문항 ${latest.questions.length}개`),
        h("details", {}, h("summary", {}, "최신 문항 확인"), h("ol", {}, latest.questions.map(q => h("li", {}, q.title)))),
        h("p", { class: "hint" }, "아래 입력은 유지됩니다. 최신 설문을 불러오면 저장하지 않은 내용이 사라집니다."),
        h("button", { class: "btn", onclick: async () => {
          try {
            const current = await get(`/api/surveys/${model.id}`);
            if (!body.isConnected) return;
            draft.release();
            await render(root, { id: model.id }, current);
          } catch (e) { errorToast(e); }
        } }, "최신 설문 불러오기")));
      conflict.firstChild.focus();
    } catch (err) { errorToast(err); }
  }

  function invalid(input, message) {
    if (preview) { preview = false; draw(); }
    requestAnimationFrame(() => { if (input?.isConnected) input.focus(); });
    toast(message, "error");
    return null;
  }

  async function save(publishing = false) {
    if (!title.value.trim()) return invalid(title, "제목을 입력하세요");
    if (!locked && !minRes.checkValidity()) return invalid(minRes, "결과 공개 최소 응답 수는 1~50 사이 정수로 입력하세요.");
    if (!locked && opens.value && closes.value && opens.value >= closes.value) {
      return invalid(closes, "마감은 시작보다 나중으로 설정해 주세요.");
    }
    if (!locked) {
      const blank = model.questions.findIndex(q => !q.title.trim());
      if (blank >= 0) {
        if (preview) { preview = false; draw(); }
        return invalid(qBox.querySelectorAll(".q-title")[blank], `${blank + 1}번 문항 제목을 입력해 주세요.`);
      }
    }
    try {
      const saved = model.id ? await patch(`/api/surveys/${model.id}`, payload()) : await post("/api/surveys", payload());
      if (!root.isConnected) return null;
      model.revision = saved.revision;
      original = snapshot();
      draft.release();
      if (!publishing) toast("저장했습니다", "success");
      if (!model.id) { go(`/surveys/edit/${saved.id}`); return null; }
      return saved;
    } catch (e) { await report(e); return null; }
  }

  // Lock this editor only while writing. An older result cannot replace the
  // fields in a newer editor or redirect a user who has already navigated away.
  async function editing(action) {
    if (!body.isConnected || body.inert) return;
    const toolbar = root.querySelector(".toolbar");
    toolbar.inert = body.inert = true;
    body.setAttribute("aria-busy", "true");
    try { await action(); }
    catch (e) { await report(e); }
    finally {
      toolbar.inert = body.inert = false;
      body.removeAttribute("aria-busy");
    }
  }

  const saveBtn = h("button", { class: "btn primary" }, locked ? "변경 저장" : "초안 저장");
  saveBtn.addEventListener("click", busy(saveBtn, () => editing(async () => {
    const r = await save();
    if (r) await render(root, { id: r.id }, r);
  })));
  const previewBtn = h("button", { class: "btn", onclick: () => { preview = !preview; draw(); } }, "미리보기");
  const pubBtn = h("button", { class: "btn primary" }, "게시");
  pubBtn.addEventListener("click", busy(pubBtn, async () => {
    if (!model.questions.length) { toast("문항을 한 개 이상 추가해 주세요.", "error"); return; }
    const mode = access.value === "anonymous" ? "로그인 없는 익명 참여" : "로그인 후 계정당 1회";
    if (!(await confirmAction("설문 게시", `‘${title.value}’ · ${mode} · 결과 공개 ${minRes.value}건 이상. 저장 후 게시하며 게시된 문항은 수정할 수 없습니다. 게시할까요?`, "게시"))) return;
    await editing(async () => {
      const r = await save(true);
      if (!r) return;
      const published = await post(`/api/surveys/${r.id}/publish`, { expected_revision: r.revision });
      if (root.isConnected) { toast("게시했습니다", "success"); await render(root, { id: r.id }, published); }
    });
  }));
  const closeBtn = h("button", { class: "btn danger" }, "설문 종료");
  closeBtn.addEventListener("click", busy(closeBtn, async () => {
    const message = draft.dirty() ? "저장하지 않은 변경 사항이 사라지고 응답 접수가 끝납니다. 종료할까요?"
      : "더 이상 응답을 받지 않습니다. 종료할까요?";
    if (!(await confirmAction("설문 종료", message, "종료", true))) return;
    await editing(async () => {
      const closed = await post(`/api/surveys/${model.id}/close`, { expected_revision: model.revision });
      draft.release();
      await render(root, { id: model.id }, closed);
    });
  }));
  const dupBtn = h("button", { class: "btn" }, "복제(새 버전)");
  dupBtn.addEventListener("click", busy(dupBtn, async () => {
    if (draft.dirty() && !await confirmAction("설문 복제",
      "저장하지 않은 변경 사항은 사라집니다. 마지막으로 저장된 설문을 복제할까요?", "저장된 설문 복제")) return;
    await editing(async () => {
      const d = await post(`/api/surveys/${model.id}/duplicate`);
      draft.release();
      if (root.isConnected) go(`/surveys/edit/${d.id}`);
    });
  }));
  const linkBtn = h("button", { class: "btn", onclick: async () => {
    const url = surveyUrl(model);
    try { await navigator.clipboard.writeText(url); toast("링크를 복사했습니다", "success"); } catch { toast(url); }
  } }, "링크 복사");

  function draw() {
    if (preview) {
      body.replaceChildren(h("div", { class: "preview-banner" }, "미리보기 — 실제로 제출되지 않습니다"),
        renderForm({ title: title.value, description: desc.value, access_mode: access.value, questions: model.questions.map((q, i) => ({ ...q, id: q.id ?? `p${i}` })) },
          () => toast("미리보기에서는 제출되지 않습니다"), { preview: true }));
      previewBtn.textContent = "편집으로";
      return;
    }
    previewBtn.textContent = "미리보기";
    drawQuestions();
    mount(body,
      h("div", { class: "panel survey-settings" }, title, desc,
        field("참여 방식", access, "로그인형도 답변 작성자는 결과에 표시되지 않습니다. 익명형은 쿠키 삭제·다른 기기로 다시 참여할 수 있습니다. 게시 후 방식은 변경할 수 없습니다."),
        h("div", { class: "grid-form" }, field("교과목", course), field("학기", semester),
          field("시작(한국 시간)", opens, "비우면 게시 즉시"), field("마감(한국 시간)", closes),
          field("결과 공개 최소 응답 수", minRes, "이보다 적으면 결과·원문을 숨겨 개인 식별을 막습니다"))),
      locked ? h("p", { class: "notice" }, "게시된 설문입니다. 문항을 바꾸려면 '복제(새 버전)'를 사용하세요. 기존 응답은 보호됩니다.") : null,
      qBox);
  }

  mount(root,
    h("div", { class: "page-head" }, h("h1", {}, model.id ? "설문 편집" : "새 설문"),
      h("div", { class: "survey-editor-state" }, reminder, badge(STATUS_LABEL[s.status], s.status))),
    h("div", { class: "toolbar" }, saveBtn, previewBtn,
      model.id ? h("button", { class: "btn danger", onclick: async () => {
        if (!await confirmAction("설문 삭제", "설문을 휴지통으로 옮기고 응답 접수를 중단합니다. 기존 답변은 보존하며 복원해도 자동으로 다시 공개되지 않습니다. 저장하지 않은 편집 내용은 사라집니다.", "삭제", true)) return;
        await editing(async () => {
          await post(`/api/surveys/${model.id}/trash`, { expected_revision: model.revision });
          draft.release();
          if (root.isConnected) { go("/surveys"); toast("휴지통으로 옮겼습니다", "success"); }
        });
      } }, "삭제") : null,
      s.status === "draft" && model.id ? pubBtn : null,
      s.status === "published" ? closeBtn : null,
      model.id ? dupBtn : null, model.id && s.status !== "draft" ? linkBtn : null,
      s.status === "published" ? h("button", { class: "btn", onclick: () => showSurveyQr(model) }, "QR 공유") : null,
      model.id && s.status !== "draft" ? h("a", { class: "btn", href: `#/surveys/results/${model.id}` }, "결과") : null),
    conflict, body);
  draw();
}
