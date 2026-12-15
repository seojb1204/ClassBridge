// Keep a conflicting draft in the dialog, never in storage or in the URL.
import { get, put } from "../api.js";
import { h, mount } from "../ui.js";

const hasRevision = result => /^[a-f0-9]{64}$/.test(result?.note_revision);

export function noteEditor(id, original = "", revision) {
  const note = h("textarea", { rows: 5, maxlength: 10000 });
  note.value = original;
  const comparison = h("div", { class: "notice note-comparison", hidden: true, tabindex: -1 });
  const dirty = () => note.value !== original;
  const discard = () => !dirty() || window.confirm("저장하지 않은 상담 기록을 버릴까요? 취소하면 계속 작성할 수 있습니다.");
  const save = async () => {
    if (!comparison.hidden) { comparison.focus(); return null; }
    note.disabled = true;
    const path = `/api/bookings/${id}/note`;
    const text = note.value;
    try {
      try {
        const saved = await put(path, { note: text, expected_note_revision: revision });
        if (saved?.id === id && saved.professor_note === text && hasRevision(saved)) {
          return { text, revision: saved.note_revision };
        }
      } catch (error) {
        if (error.code !== "note_changed" && error.status !== 0 && !(error.status >= 500)) throw error;
      }
      // Check for a committed write before handling a conflict or a lost response.
      // Never refresh the revision from a malformed reply or repeat a write here.
      if (!comparison.isConnected) return null;
      const latest = await get(path);
      if (!comparison.isConnected) return null;
      if (!hasRevision(latest) || typeof latest.note !== "string" ||
          (latest.note !== text && latest.note === original)) {
        throw new Error("상담 기록 저장을 확인할 수 없습니다. 작성한 내용은 입력란에 남아 있습니다.");
      }
      if (latest.note === text) return { text, revision: latest.note_revision };
      mount(comparison,
        h("strong", { role: "alert" }, "다른 화면에서 저장한 기록이 있습니다."),
        h("p", {}, "작성 중인 내용은 입력란에 남아 있습니다. 아래 최신 기록과 비교한 뒤 계속 작성하세요."),
        h("p", { class: "pre" }, latest.note || "기록이 비어 있습니다."),
        h("button", { class: "btn", type: "button", onclick: () => {
          original = latest.note;
          revision = latest.note_revision;
          comparison.hidden = true;
          note.focus();
        } }, "확인 후 계속 작성"));
      comparison.hidden = false;
      comparison.focus();
      return null;
    } finally {
      note.disabled = false;
    }
  };
  return { note, comparison, dirty, discard, save };
}
