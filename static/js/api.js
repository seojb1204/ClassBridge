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

// Include the response body in the deadline. A stalled connection can leave
// fetch pending even after a server commit. Never replay a mutation here.
async function withinDeadline(run, write, limit = 20_000) {
  const controller = new AbortController();
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => {
      reject(new ApiError(0, "timeout", write
        ? "응답이 늦어 처리 결과를 확인하지 못했습니다. 다시 보내기 전에 최신 내역을 확인해 주세요."
        : "응답이 늦어 연결을 중단했습니다. 잠시 후 다시 시도해 주세요."));
      controller.abort();
    }, limit);
  });
  try { return await Promise.race([timeout, run(controller.signal)]); }
  finally { clearTimeout(timer); }
}

// Guest endpoints choose their own credentials and CSRF headers. Do not
// inherit the logged-in session, including when reading a private receipt.
export function guestJSON(path, options, write = false) {
  return withinDeadline(async signal => {
    const response = await fetch(path, { ...options, signal });
    return { response, data: await response.json() };
  }, write);
}

export async function api(path, options = {}) {
  const { method = "GET", fileType } = options;
  const changesData = method !== "GET" && !path.endsWith("/search");
  if (changesData) clearCalendarCache();
  try {
    return await withinDeadline(signal => request(path, options, signal, changesData),
      changesData, fileType ? 120_000 : path === "/api/analysis" ? 60_000 : undefined);
  } finally {
    if (changesData) clearCalendarCache();
  }
}

async function request(path, { method = "GET", body, onHeaders, fileType }, signal, changesData) {
  const headers = { Accept: fileType || "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const session = csrfToken;
  if (session && (path.startsWith("/api/") || path === "/auth/logout")) headers["X-CSRF-Token"] = session;
  let res;
  try {
    res = await fetch(path, { method, headers, signal, credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "network", "네트워크 오류입니다. 연결을 확인한 뒤 다시 시도하세요.");
  }
  if (path === "/api/me" && res.ok && res.headers?.get?.("X-Window-Stamp")) {
    watchWindow(res.headers.get("X-Window-Stamp"));
  }
  if (res.status === 204 && method !== "GET") return null;
  if (fileType && res.ok) {
    if (res.headers.get("Content-Type")?.split(";")[0] !== fileType) {
      throw new ApiError(res.status, "invalid_file", "파일 형식을 확인할 수 없습니다. 다시 시도해 주세요.");
    }
    const name = res.headers.get("Content-Disposition")?.match(/filename="([a-z0-9-]+\.(?:xlsx|csv))"/i)?.[1];
    try {
      const blob = await res.blob();
      if (!blob.size || !name) throw new Error();
      return { name, blob };
    } catch {
      throw new ApiError(0, "network", "파일을 모두 받지 못했습니다. 연결을 확인하고 다시 시도해 주세요.");
    }
  }
  let data = null;
  try { data = await res.json(); } catch { /* Invalid or interrupted JSON is never a success. */ }
  if (signal.aborted) return;
  if (!res.ok) {
    if (session && session === csrfToken && (res.status === 401 || (res.status === 403 && data?.error === "csrf"))) {
      onInvalidSession?.(res.status === 401 ? "expired" : "changed");
    }
    throw new ApiError(res.status, data?.error || "error", data?.message || `요청 실패 (${res.status})`);
  }
  if (!data || typeof data !== "object") {
    throw new ApiError(0, "invalid_response", changesData
      ? "서버 응답을 확인할 수 없습니다. 같은 작업을 다시 하기 전에 최신 내역을 확인해 주세요."
      : "서버 응답을 확인할 수 없습니다. 연결을 확인하고 다시 시도해 주세요.");
  }
  onHeaders?.(res.headers);
  return data;
}

export const get = (p) => api(p);
export const post = (p, body = {}) => api(p, { method: "POST", body });
export const put = (p, body = {}) => api(p, { method: "PUT", body });
export const patch = (p, body = {}) => api(p, { method: "PATCH", body });
export const del = (p) => api(p, { method: "DELETE" });

// A portal, proxy or interrupted connection may return a 2xx without a
// booking. Never retry a write automatically. Readers can reconcile by ID.
export async function saveBooking(body, id = null, action = null) {
  const path = id == null ? "/api/bookings" : `/api/bookings/${id}/${action}`;
  const expectedSlot = body.new_slot_id ?? body.slot_id ?? body.expected_slot_id;
  const expectedStatus = action === "cancel" ? "cancelled" : body.outcome ?? "booked";
  try {
    const result = await post(path, body);
    if (Number.isSafeInteger(result?.id) && result.id > 0 && (id == null || result.id === id) &&
        result.status === expectedStatus && Number.isSafeInteger(result.slot?.id) &&
        (expectedSlot == null || result.slot.id === expectedSlot)) return result;
  } catch (error) {
    if (!(error instanceof ApiError) || (error.status !== 0 && error.status < 500)) throw error;
  }
  clearCalendarCache();
  throw new ApiError(0, "unknown_booking", "예약 처리 결과를 확인할 수 없습니다. 다시 시도하기 전에 최신 예약 내역을 확인해 주세요.");
}

export async function saveExport(link, path, format = "xlsx") {
  if (link.hasAttribute("aria-busy")) return;
  link.setAttribute("aria-busy", "true");
  const session = csrfToken;
  try {
    const fileType = format === "csv" ? "text/csv" : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    const { name, blob } = await api(path, { fileType });
    if (!link.isConnected || csrfToken !== session) return;
    const a = document.createElement("a");
    const url = URL.createObjectURL(blob);
    a.href = url;
    a.download = name;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } finally {
    link.removeAttribute("aria-busy");
  }
}

// The booking API keeps its array response for existing calendar clients.
export async function bookingPage(path, body) {
  let total;
  const rows = await api(path, { method: body ? "POST" : "GET", body, onHeaders: headers => {
    if (headers.has("X-Total-Count")) total = Number(headers.get("X-Total-Count"));
  } });
  return { rows, total: total ?? rows.length };
}

let watching = false, ended = false;
function endWindow() {
  if (ended) return;
  ended = true;
  clearCalendarCache();
  document.body.replaceChildren();
  location.replace('/?ds=expired');
}
function watchWindow(stamp) {
  if (watching) return;
  watching = true;
  let pending = false;
  async function check() {
    if (pending || ended || document.hidden) return;
    pending = true;
    try {
      const res = await fetch('/api/session-window', {cache:'no-store',signal:AbortSignal.timeout(7000)});
      if (res.status === 401 || (res.ok && (await res.json()).stamp !== stamp)) endWindow();
    } catch { /* temporary connection loss leaves the form intact */ }
    finally { pending = false; }
  }
  window.addEventListener('pageshow',check);
  window.addEventListener('focus',check);
  document.addEventListener('visibilitychange',check);
  setInterval(check,15000);
}
