import { state } from "./state.js";

// Only two non-sensitive display choices may persist. The server supplies an
// opaque, account-scoped namespace independent of the session and CSRF token.
const valid = {
  "student-calendar-view": value => ["week", "list", "timeline"].includes(value),
  "announcement-read": value => /^(?:\d{1,16}|\d{4}-\d\d-\d\dT[\d:.+-]+Z?)$/.test(value) && value.length <= 40,
};
const key = (me, name) => /^[a-f0-9]{32}$/.test(me?.preference_key) && Object.hasOwn(valid, name)
  ? `classbridge:${me.preference_key}:${name}` : null;

export function migratePreferences(me) {
  try {
    for (const name of Object.keys(valid)) {
      const target = key(me, name);
      if (!target) continue;
      for (const old of [me.id, me.email]) {
        if (!old) continue;
        const source = `classbridge:${old}:${name}`;
        const value = localStorage.getItem(source);
        if (!valid[name](value)) continue;
        if (!valid[name](localStorage.getItem(target))) localStorage.setItem(target, value);
        if (valid[name](localStorage.getItem(target))) localStorage.removeItem(source);
      }
    }
  } catch { /* Storage may be blocked or full. */ }
}

export function preference(name, fallback = null) {
  try {
    const target = key(state.me, name);
    const value = target && localStorage.getItem(target);
    if (target && valid[name](value)) return value;
  } catch { /* Storage may be blocked. */ }
  return fallback;
}

export function savePreference(name, value) {
  try {
    const target = key(state.me, name);
    if (target && valid[name](String(value))) localStorage.setItem(target, String(value));
  } catch { /* Storage may be blocked or full. */ }
}
