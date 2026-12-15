// 한국 시간 표시 유틸. 서버는 UTC ISO 문자열을 준다.
const TZ = "Asia/Seoul";
const fmt = (opts) => new Intl.DateTimeFormat("ko-KR", { timeZone: TZ, ...opts });
const partsFmt = fmt({ year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  hourCycle: "h23", weekday: "short" });

export function kstParts(iso) {
  const p = Object.fromEntries(partsFmt.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, hour: +p.hour, minute: +p.minute, time: `${p.hour}:${p.minute}`,
    weekday: p.weekday };
}

export const fmtDateTime = (iso) => fmt({ month: "long", day: "numeric", weekday: "short", hour: "2-digit",
  minute: "2-digit", hourCycle: "h23" }).format(new Date(iso));
export const fmtTime = (iso) => kstParts(iso).time;
export const fmtDate = (isoDate) => fmt({ month: "long", day: "numeric", weekday: "short" })
  .format(new Date(`${isoDate}T12:00:00+09:00`));

export function todayKst() { return kstParts(new Date().toISOString()).date; }

// The date control can be a plain text field (including in Windows WebKit).
// Use civil days, independent of local DST, and reject normalized overflows.
export function isoDayNumber(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000")) return NaN;
  const ms = Date.parse(value + "T00:00:00Z");
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 10) === value ? ms / 86400000 : NaN;
}

export function addDays(isoDate, n) {
  const d = new Date(`${isoDate}T12:00:00+09:00`);
  d.setUTCDate(d.getUTCDate() + n);
  return kstParts(d.toISOString()).date;
}

export function mondayOf(isoDate) {
  const wd = new Date(`${isoDate}T12:00:00+09:00`).getUTCDay(); // 0=일
  return addDays(isoDate, wd === 0 ? -6 : 1 - wd);
}

export function nextWeekday(isoDate) {
  const weekday = new Date(`${isoDate}T12:00:00+09:00`).getUTCDay();
  return weekday === 6 ? addDays(isoDate, 2) : weekday === 0 ? addDays(isoDate, 1) : isoDate;
}

export function kstInputToIso(localValue) {
  // <input type=datetime-local> 값(한국 시간)을 UTC ISO로
  if (!localValue) return null;
  // Browsers can return HH:mm or HH:mm:ss, including fractional seconds.
  const instant = new Date(`${localValue}+09:00`);
  if (!Number.isFinite(isoDayNumber(localValue.slice(0, 10))) ||
      !/^.{10}T(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d+)?)?$/.test(localValue) ||
      !Number.isFinite(instant.getTime())) {
    throw new Error("날짜와 한국 시간을 확인해 주세요.");
  }
  return instant.toISOString();
}

export function isoToKstInput(iso) {
  if (!iso) return "";
  const p = kstParts(iso);
  return `${p.date}T${p.time}`;
}

// Some historical or partial responses omit the end time; keep the rest readable.
export const fmtDateTimeRange = (start, end) => fmtDateTime(start)
  + (end && Number.isFinite(Date.parse(end)) ? `–${fmtTime(end)}` : "");

// An appointment in another year can share its month and day with a visible option.
export function fmtAppointment(start, end) {
  const year = kstParts(start).date.slice(0, 4);
  return (year === todayKst().slice(0, 4) ? "" : year + "년 ") + fmtDateTimeRange(start, end);
}
