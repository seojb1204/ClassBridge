// The compact timetable stays focused on scheduling. This is the staff editing route.
import { get, put } from "../api.js";
import { fmtDateTime } from "../time.js";
import { busy, errorToast, field, h, mount, select, toast } from "../ui.js";

export async function render(root) {
  let current = (await get("/api/announcement")).announcement;
  if (!root.isConnected) return;
  const title = h("input", { type: "text", maxlength: 100, value: current.title, "aria-label": "공지 제목" });
  const body = h("textarea", { rows: 6, maxlength: 2000, "aria-label": "공지 내용" });
  body.value = current.body;
  const published = select([["false", "숨김 (초안 저장)"], ["true", "게시 (학생에게 표시)"]], String(current.published));
  const save = h("button", { type: "submit", class: "btn primary" });
  const feedback = h("span", { class: "save-status", role: "status" });
  const state = h("span", { class: "badge", role: "status" });
  const updated = h("small", { class: "muted" });
  const preview = h("div", { class: "announcement-panel" });
  const message = h("p", { class: "hint" });
  const conflict = h("div", { class: "notice", hidden: true, tabindex: -1 });
  const sync = () => {
    const publish = published.value === "true";
    state.textContent = current.published ? "게시 중" : current.revision ? "숨김" : "등록 전";
    state.className = "badge " + (current.published ? "published" : "draft");
    updated.textContent = current.updated_at ? `마지막 저장 · ${fmtDateTime(current.updated_at)}` : "";
    save.textContent = publish ? "공지 게시" : "숨김으로 저장";
    message.textContent = publish ? "저장하면 모든 학생의 상담 예약 화면에 표시됩니다."
      : current.published ? "저장하면 현재 게시된 공지가 학생 화면에서 사라집니다." : "숨긴 공지는 교수자와 관리자만 볼 수 있습니다.";
    mount(preview, h("strong", {}, title.value.trim() || "공지 제목"),
      h("p", { class: "announcement-body" }, body.value.trim() || "입력한 내용이 여기에 표시됩니다."));
  };
  const form = h("form", { class: "panel announcement-edit" },
    field("공지 제목", title), field("공지 내용", body, "최대 2,000자 · 학생 이름이나 개인 상담 내용은 적지 마세요."),
    field("공개 상태", published), message, conflict, h("div", { class: "announcement-actions" }, save, feedback));
  form.addEventListener("input", () => { feedback.textContent = ""; sync(); });
  form.addEventListener("submit", busy(save, async event => {
    event.preventDefault();
    if (!conflict.hidden) { conflict.focus(); return; }
    const publish = published.value === "true";
    if (publish && (!title.value.trim() || !body.value.trim())) {
      toast("게시하려면 제목과 내용을 입력하세요.", "error");
      (title.value.trim() ? body : title).focus();
      return;
    }
    title.disabled = body.disabled = published.disabled = true;
    try {
      current = (await put("/api/announcement", { title: title.value, body: body.value,
        published: publish, revision: current.revision })).announcement;
      sync();
      feedback.textContent = publish ? "공지를 게시했습니다." : "공지를 숨김 상태로 저장했습니다.";
    } catch (error) {
      if (error.status !== 409) { errorToast(error); return; }
      try {
        const latest = (await get("/api/announcement")).announcement;
        mount(conflict, h("strong", { role: "alert" }, "다른 담당자가 먼저 저장했습니다."),
          h("p", {}, `최신 공지 · ${latest.published ? "게시 중" : "숨김"} · ${latest.title}`),
          h("p", { class: "announcement-body" }, latest.body),
          h("button", { class: "btn", type: "button", onclick: () => {
            current = latest; conflict.hidden = true; sync(); title.focus();
          } }, "최신 공지 확인 후 편집 계속"));
        conflict.hidden = false;
        conflict.focus();
      } catch (e) { errorToast(e); }
    } finally {
      title.disabled = body.disabled = published.disabled = false;
    }
  }));
  sync();
  mount(root, h("div", { class: "page-head" }, h("h1", {}, "예약 공지 관리"), h("div", { class: "announcement-actions" }, state, updated)),
    h("div", { class: "announcement-workspace" }, form,
      h("section", { class: "panel" }, h("h2", {}, "학생 화면 미리보기"), preview,
        h("p", { class: "hint" }, "상담 예약 화면에 공지 한 건이 표시됩니다. 제목을 누르면 본문이 열립니다."))));
}
