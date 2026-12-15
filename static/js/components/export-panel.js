import { saveExport } from "../api.js";
import { can } from "../state.js";
import { h, field, mount } from "../ui.js";
import { addDays, isoDayNumber, todayKst } from "../time.js";
import { studentLookup } from "./student-lookup.js";

export function exportPanel(staff = false) {
  if (!can("data:export") || !can("booking:manage")) return null;
  const start = h("input", { type: "date", value: addDays(todayKst(), -90), required: true });
  const end = h("input", { type: "date", value: todayKst(), required: true });
  const notice = h("div", { class: "export-notice" });
  const clear = () => mount(notice);
  const student = staff ? studentLookup({
    label: "학생 계정 검색", placeholder: "전체 학생 · 이름 또는 이메일로 찾기", onSelect: clear,
  }) : null;
  const numbers = h("input", { type: "checkbox" });
  const contacts = h("input", { type: "checkbox" });
  const notes = h("input", { type: "checkbox" });
  const periods = h("div", { class: "actions" }, [[1, "오늘"], [7, "최근 7일"], [30, "최근 30일"]].map(
    ([days, title]) => h("button", { type: "button", class: "btn", onclick: () => {
      start.value = addDays(todayKst(), 1 - days);
      end.value = todayKst();
      clear();
    } }, title)));
  function error(message) {
    mount(notice, h("p", { class: "error-box", role: "alert", tabindex: -1 }, message));
    notice.firstChild.focus();
  }
  const links = [
    ["xlsx", "Excel 다운로드"], ["csv", "CSV 다운로드"], ["print", "PDF 저장 / 인쇄"],
  ].map(([format, title]) => h("a", {
    class: format === "xlsx" ? "btn primary" : "btn", target: format === "print" ? "_blank" : "_self",
    rel: "noopener noreferrer", href: "#", onclick: async event => {
      const link = event.currentTarget;
      const days = isoDayNumber(end.value) - isoDayNumber(start.value) + 1;
      if (!Number.isFinite(days) || days < 1 || days > 366) {
        event.preventDefault();
        error("시작일과 종료일을 확인해 주세요. 한 번에 최대 366일입니다.");
        return;
      }
      if (student?.unresolved) {
        event.preventDefault();
        error("학생을 선택하거나, 전체 학생 자료를 받으려면 검색어를 지워 주세요.");
        return;
      }
      clear();
      const params = new URLSearchParams({ start: start.value, end: end.value, format,
        include_numbers: numbers.checked, include_contacts: contacts.checked, include_notes: staff && notes.checked });
      if (student?.selected) params.set("student_id", student.selected.id);
      const url = `/api/exports/consultations?${params}`;
      if (format === "print") {
        link.href = url;
        setTimeout(() => { link.href = "#"; }, 0);
        return;
      }
      event.preventDefault();
      if (panel.inert) return;
      panel.inert = true;
      link.textContent = "준비 중…";
      try {
        await saveExport(link, url, format);
        if (panel.isConnected) mount(notice, h("p", { role: "status", class: "hint" }, "다운로드를 요청했습니다. 기기의 다운로드 목록을 확인해 주세요."));
      } catch (err) {
        panel.inert = false;
        if (panel.isConnected) error(err.message);
      } finally {
        link.textContent = title;
        panel.inert = false;
      }
    },
  }, title));
  const panel = h("details", { class: "panel export-panel", oninput: clear },
    h("summary", {}, "상담 자료 다운로드"),
    h("p", { class: "muted" }, "한국 시간 기준 · 최대 366일, 2,000건. 학생 계정을 선택하지 않으면 기간 내 전체 상담을 포함합니다."),
    periods, h("div", { class: "export-dates" }, field("시작일", start), field("종료일", end)),
    student?.panel,
    h("div", { class: "checks" }, h("label", { class: "check" }, numbers, "학번·학년 포함"),
      h("label", { class: "check" }, contacts, "이메일 포함"),
      staff ? h("label", { class: "check" }, notes, "교수자 전용 상담 기록 포함") : null),
    h("p", { class: "hint" }, "필요한 항목만 선택하세요. 이 기기에 저장한 파일의 보관과 공유에 주의해 주세요."),
    h("div", { class: "toolbar" }, links), notice);
  return panel;
}
