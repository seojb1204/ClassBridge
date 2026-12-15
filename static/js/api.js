// 서버 API 통신. CSRF 토큰을 모든 변경 요청에 붙인다.
let csrfToken = "";
let onInvalidSession = null;
// Calendar-only, in-memory cache. Never persist student data to browser storage.
const calendarCache = new Map();
let calendarEpoch = 0;
export function clearCalendarCache() { calendarEpoch++; calendarCache.clear(); }
export function calendarGet(path) {
  const hit = calendarCache.get(path);
  if (hit && hit.until > Date.now()) return hit.promise;
  const epoch = calendarEpoch;
  const entry = { until: Date.now() + 15000 };
  entry.promise = get(path).then(value => {
    if (epoch !== calendarEpoch) return get(path); // mutation/auth changed while fetching
    return value;
  }).catch(error => {
    if (calendarCache.get(path) === entry) calendarCache.delete(path);
    throw error;
  });
  calendarCache.set(path, entry);
  // Bound memory even when navigating many weeks.
  if (calendarCache.size > 40) calendarCache.delete(calendarCache.keys().next().value);
  return entry.promise;
}

export function setCsrf(token, onInvalid = null) {
  clearCalendarCache();
  csrfToken = token || "";
  onInvalidSession = onInvalid;
}

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function api(path, { method = "GET", body, onHeaders } = {}) {
  if (method !== "GET") clearCalendarCache();
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const session = csrfToken;
  if (session && (path.startsWith("/api/") || path === "/auth/logout")) headers["X-CSRF-Token"] = session;
  let res;
  try {
    res = await fetch(path, { method, headers, credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "network", "네트워크 오류입니다. 연결을 확인한 뒤 다시 시도하세요.");
  }
  if (method !== "GET") clearCalendarCache();
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch { /* 본문 없음 */ }
  if (!res.ok) {
    if (session && session === csrfToken && (res.status === 401 || (res.status === 403 && data?.error === "csrf"))) {
      onInvalidSession?.(res.status === 401 ? "expired" : "changed");
    }
    throw new ApiError(res.status, data?.error || "error", data?.message || `요청 실패 (${res.status})`);
  }
  onHeaders?.(res.headers);
  return data;
}

export const get = (p) => api(p);
export const post = (p, body = {}) => api(p, { method: "POST", body });
export const put = (p, body = {}) => api(p, { method: "PUT", body });
export const patch = (p, body = {}) => api(p, { method: "PATCH", body });
export const del = (p) => api(p, { method: "DELETE" });

// The booking API keeps its array response for existing calendar clients.
export async function bookingPage(path, body) {
  let total;
  const rows = await api(path, { method: body ? "POST" : "GET", body, onHeaders: headers => {
    if (headers.has("X-Total-Count")) total = Number(headers.get("X-Total-Count"));
  } });
  return { rows, total: total ?? rows.length };
}
