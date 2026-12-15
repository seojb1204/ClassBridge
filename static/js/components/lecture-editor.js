import { calendarGet, get, post, patch } from '../api.js';
import { h, field, modal, errorToast, select, busy, toast, mount } from '../ui.js';
import { fmtDateTimeRange, kstParts, nextWeekday, todayKst } from '../time.js';
import { repeatDates } from './repeat-dates.js';

export function loadLectures(start) { return calendarGet(`/api/lectures?start=${start}&days=7`); }
function editorFields(refresh, row = null, seed = null) {
  const a = row ? kstParts(row.start_at) : null, b = row ? kstParts(row.end_at) : null;
  const title = h('input', { value: row?.title || '', maxlength: 120, required: true });
  const location = h('input', { value: row?.location || '', maxlength: 200 });
  const date = h('input', { type: 'date', value: a?.date || seed?.date || nextWeekday(todayKst()), required: true });
  const start = h('input', { type: 'time', value: a?.time || seed?.start || '09:00', required: true });
  const end = h('input', { type: 'time', value: b?.time || seed?.end || '10:00', required: true });
  const weeks = h('input', { type: 'number', min: 1, max: 26, value: 1, required: true });
  const dates = repeatDates(date, weeks);
  const comparison = h("div", { class: "lecture-conflict" });
  let expected = row?.revision;
  async function compare() {
    const rows = await get(`/api/lectures/${row.id}/series`);
    const current = rows.find(item => item.id === row.id);
    if (!current) return;
    const apply = reset => {
      if (reset) {
        title.value = current.title;
        location.value = current.location;
        date.value = kstParts(current.start_at).date;
        start.value = kstParts(current.start_at).time;
        end.value = kstParts(current.end_at).time;
      }
      expected = current.revision;
      mount(comparison);
      title.focus();
    };
    mount(comparison, h("p", { role: "alert" }, "다른 화면에서 수정한 강의입니다. 아직 저장하지 않았습니다."),
      h("p", {}, h("strong", {}, current.title), " · ", fmtDateTimeRange(current.start_at, current.end_at),
        current.location ? " · " + current.location : ""),
      h("div", { class: "actions" },
        h("button", { type: "button", class: "btn small", onclick: () => apply(true) }, "최신 값 불러오기"),
        h("button", { type: "button", class: "btn small", onclick: () => apply(false) }, "내 입력 유지하고 검토")));
    comparison.scrollIntoView({ block: "center" });
  }
  const cancelScope = select([['once', '이번 강의만'], ['series', '반복 강의 전체']]);
  const body = h('div', {}, field('강의명', title), field('날짜', date),
    field('시작 (한국 시간)', start), field('종료 (한국 시간)', end), field('강의실 (선택)', location),
    row ? h('p', { class: 'muted' }, '수정은 이번 강의에만 적용됩니다.') : field('같은 요일로 총 몇 주', weeks, '이번 주 포함 · 1~26주'),
    row ? null : dates.element,
    h('p', { class: 'notice' }, '강의는 상담과 같은 시간표에 표시됩니다. 겹치는 시간에 등록된 상담이 있으면 상담 표시와 예약이 우선합니다. 기존 예약과 겹치는 강의는 저장되지 않습니다.'),
    row ? field('삭제 범위', cancelScope) : null, comparison);
  const save = async () => {
    try {
      if (!title.reportValidity() || !date.reportValidity() || !start.reportValidity() || !end.reportValidity() || !weeks.reportValidity()) return false;
      const value = { title: title.value, location: location.value, date: date.value, start_time: start.value, end_time: end.value, weeks: row ? 1 : Number(weeks.value) };
      const saved = row ? await patch(`/api/lectures/${row.id}`, { ...value, expected_revision: expected })
        : await post('/api/lectures', { ...value, excluded_dates: dates.values() });
      const first = !row && saved?.[0]?.start_at;
      try { await refresh(first ? { ...value, date: kstParts(first).date } : value); }
      catch { toast("강의는 저장했습니다. 최신 시간표를 다시 불러오세요.", "error"); }
      return true;
    } catch (e) {
      if (row && e.code === "lecture_changed") {
        try { await compare(); } catch (error) { errorToast(error); }
      } else errorToast(e);
      return false;
    }
  };
  return { body, save, cancelScope };
}

export function lectureCreateForm(refresh, seed = null) {
  const { body, save } = editorFields(refresh, null, seed);
  const button = h('button', { class: 'btn primary', type: 'submit' }, '강의 저장');
  const form = h('form', { class: 'lecture-create-form' }, body, button);
  form.addEventListener('submit', busy(button, async (event) => {
    event.preventDefault();
    if (await save()) toast('강의를 시간표에 등록했습니다.', 'success');
  }));
  return form;
}

export async function lectureEditor(refresh, row = null) {
  const { body, save, cancelScope } = editorFields(refresh, row);
  const actions = [{ label: '닫기', value: null }, { label: '강의 저장', primary: true, handler: save }];
  // Close the editor before opening confirmation: the shared modal has one root.
  if (row) actions.push({ label: '강의 삭제', danger: true, value: 'delete' });
  const result = await modal(row ? '강의 수정' : '강의 추가', body, actions);
  if (result !== 'delete') return result;
  const series = cancelScope.value === 'series';
  const path = location.hash;
  let affected;
  try { affected = series ? await get(`/api/lectures/${row.id}/series`) : [row]; }
  catch (error) { errorToast(error); await refresh().catch(errorToast); return false; }
  if (!affected.length || location.hash !== path) return false;
  const confirmation = h("div", { class: "lecture-confirm" },
    h("p", {}, series ? `반복 강의 ${affected.length}건을 모두 시간표에서 지울까요?` : "이번 강의를 시간표에서 지울까요?"),
    h("ul", {}, affected.map(item => h("li", {},
      h("strong", {}, item.title), h("br"), fmtDateTimeRange(item.start_at, item.end_at),
      item.location ? " · " + item.location : ""))),
    h("p", { class: "muted" }, "상담 예약은 유지됩니다."));
  return modal('강의 삭제', confirmation, [
    { label: '아니오', value: false },
    { label: '예, 삭제', danger: true, handler: async () => {
      try {
        const revisions = affected.map(item => item.revision);
        await post(`/api/lectures/${row.id}/cancel?series=${series}`, {
          expected_revisions: revisions.every(Boolean) ? revisions : undefined,
        });
      } catch (error) {
        errorToast(error);
        if (error.code !== "lecture_changed") return false;
        await refresh().catch(errorToast);
        return "changed";
      }
      try { await refresh(); }
      catch { toast("강의는 삭제했습니다. 최신 시간표를 다시 불러오세요.", "error"); }
      return true;
    } },
  ], { focusDialog: true });
}
