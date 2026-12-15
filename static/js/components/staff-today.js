import { bookingPage, get } from '../api.js';
import { supportCounts } from '../support-counts.js';
import { can, feature } from '../state.js';
import { todayKst } from '../time.js';
import { h } from '../ui.js';

export function staffToday(onRefresh = () => {}) {
  const box = h('section', { class: 'panel staff-today', 'aria-label': '오늘 할 일' });
  let version = 0;
  async function draw() {
    const current = ++version;
    const entries = [
      ['오늘 예약', '#/bookings/today', `/api/bookings?start=${todayKst()}&limit=1&days=1&status=booked`, null],
    ];
    if (feature('suggestions') && can('suggestion:read'))
      entries.push(['새 건의', '#/suggestions', '/api/suggestions/stats', data => data.by_status.new || 0]);
    if (feature('surveys') && can('survey:manage'))
      entries.push(['진행 중 설문', '#/surveys', '/api/surveys', rows => rows.filter(s => s.status === 'published' &&
        (!s.opens_at || new Date(s.opens_at) <= new Date()) && (!s.closes_at || new Date(s.closes_at) > new Date())).length]);
    entries.push([can('support:manage') ? '미확인 문의' : '내 문의 새 답변',
      can('support:manage') ? '#/help/inbox' : '#/help/mine', '/api/support/counts',
      data => can('support:manage') ? data.inbox : data.mine]);
    const results = await Promise.allSettled(entries.map(async ([label, href, url, count]) => {
      const value = count ? count(await (url === '/api/support/counts' ? supportCounts() : get(url))) : (await bookingPage(url)).total;
      if (!Number.isInteger(value) || value < 0) throw new Error('잘못된 집계 응답');
      return { label, href, count: value };
    }));
    if (current !== version) return;
    const failed = results.some(r => r.status === 'rejected');
    const active = results.filter(r => r.status === 'fulfilled' && r.value.count > 0).map(r => r.value);
    const link = ({label, href, count}) => h('a', { class: 'btn small', href }, `${label} ${count}건`);
    const today = active.find(item => item.href === '#/bookings/today');
    const other = active.filter(item => item !== today);
    box.replaceChildren(h('div', { class: 'staff-today-summary' },
      h('span', {}, failed ? '일부 항목 확인 필요' : active.length ? '오늘 할 일' : '오늘 확인할 항목 없음'),
      today ? link(today) : null,
      h('button', { class: 'btn small', onclick: () => { draw(); onRefresh(); }, 'aria-label': '오늘 할 일 다시 확인' }, '갱신')));
    if (other.length) box.append(h('details', {class: 'staff-other-tasks'}, h('summary', {}, `다른 할 일 ${other.reduce((sum, item) => sum + item.count, 0)}건`), h('div', {class: 'actions'}, other.map(link))));
    if (failed) box.append(h('details', {}, h('summary', {}, '확인하지 못한 항목'),
      ...results.flatMap((result, i) => result.status === 'rejected'
        ? [h('p', {class: 'muted'}, `${entries[i][0]} · 확인 불가`)] : [])));

  }
  box.append(h('p', {}, '오늘 할 일 불러오는 중…'));
  draw();
  return box;
}
