import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync('static/js/components/week-calendar.js','utf8')
  .replace(/^import .*;\r?\n/gm,'').replace(/export /g,'');
const c={window:{matchMedia:()=>({matches:false})}};
vm.runInNewContext(source+'\nthis.label=slotLabel; this.count=dayCount;',c);
assert.equal(c.label({staffBookingNames:'방민서',reason:'마감'}),'방민서');
assert.equal(c.label({staffBookingNames:'가, 나',reason:'마감'}),'가, 나');
assert.equal(c.label({staffBookingNames:'방민서',reason:'강의 시간'}),'방민서 · 강의 시간');
assert.equal(c.label({staffBookingNames:'방민서',reason:''}),'방민서 · 예약');
assert.equal(c.label({reason:'마감'}),'마감 · 개인');
assert.equal(c.label({event_type:'lecture',title:'강의',reason:'마감'}),'강의');
assert.equal(c.label({status:'cancelled'}),'취소됨');
const slots=fs.readFileSync('static/js/views/prof-slots.js','utf8');
assert.ok(!slots.includes('showCancelled'));
assert.ok(!slots.includes('취소된 상담 시간 보기'));
assert.ok(slots.includes('enhanced.filter(s => s.status !== "cancelled")'));
console.log('10 slot-label and cancellation regressions passed');

// A group appointment is one available time for students, but several people
// for staff. Lectures and cancelled consultation times never add to either total.
const counts = c;
const day=[
  {status:'open',bookable:true,bookingCount:0},
  {status:'open',kind:'group',bookable:true,bookingCount:3},
  {status:'open',bookable:false,bookingCount:1},
  {status:'cancelled',bookable:false,bookingCount:2},
  {event_type:'lecture',bookable:false},
];
assert.equal(counts.count({dayCountMode:'booked'},day),4);
assert.equal(counts.count({},day),2);
assert.equal(counts.count({dayCountMode:'booked'},[]),0);
assert.equal(counts.count({},[]),0);
assert.ok(slots.includes('dayCountMode: "booked"'));
console.log('5 role-specific day-count regressions passed');

const [filled,empty] = c.staffCalendarSlots([{id:1}, {id:2,bookable:true}], [
  {slot:{id:1}, status:'booked', applicant_name:'신청자'},
  {slot:{id:1}, status:'completed', student_name:'완료자'},
  {slot:{id:2}, status:'cancelled', applicant_name:'취소자'},
]);
assert.equal(filled.staffBookingNames, '신청자, 완료자');
assert.equal(filled.bookingCount, 1);
assert.equal(filled.managerState, 'reserved');
assert.equal(empty.staffBookingNames, '');
assert.equal(empty.managerState, 'free');
console.log('5 shared calendar roster checks passed');
