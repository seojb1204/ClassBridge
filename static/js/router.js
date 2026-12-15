// 해시 라우터. 화면 접근성만 제어한다. API 권한은 서버에서도 검사한다.
import { can } from "./state.js";
import { h, mount } from "./ui.js";

const routes = [];
let resolution = 0;
let renderedPath = null;
const visits = new Map();
let visit;
function navigation(path) {
  if (visit && visit.path !== path) visit.y = window.scrollY;
  let key = history.state?.cbVisit;
  const previous = visit;
  if (!visits.has(key) || visits.get(key).path !== path) {
    key = crypto.randomUUID();
    visits.set(key, {path, y: 0, previous: previous?.path, order:(previous?.order??-1)+1});
    history.replaceState({...history.state, cbVisit:key}, "");
  }
  visit = visits.get(key);
  const parent = path.startsWith("/surveys/") ? "/surveys"
    : path === "/slots/new" ? "/slots"
    : path.startsWith("/help/inbox/") ? "/help/inbox"
    : path.startsWith("/help/tickets/") ? "/help/mine"
    : path.startsWith("/help/") ? "/help"
    : path.startsWith("/inbox/") ? "/inbox" : null;
  document.getElementById("ds-return")?.remove();
  const back = visit.previous || parent;
  const control = back ? h("button", {type:"button", onclick: () => {
    if (visit.previous) history.back();
    else location.replace("#"+parent);
  }}, "← 이전") : h("a", {href:"https://dongseol.whimsicalhake16.chatgpt.site/"}, "← 동설 홈");
  control.className = "ds-return";
  control.id = "ds-return";
  document.querySelector(".brand")?.after(control);
  return visit.y;
}

// Avoid identifying information (ticket titles, consultation notes) in tab history.
const titles = {
  "/slots/new": "일정 등록", "/bookings/today": "오늘의 예약",
  "/surveys/take/:id": "설문 참여", "/surveys/edit/:id": "설문 편집", "/surveys/results/:id": "설문 결과",
  "/help": "도움말 · 문의", "/help/new": "문의 작성", "/help/mine": "내 문의", "/help/tickets/:id": "문의 내용",
  "/help/inbox": "개발자 문의함", "/help/inbox/:id": "문의 관리",
  "/personal": "개인 설정", "/inbox": "내 알림", "/inbox/:id": "알림 상세",
};

export function route(pattern, perm, render, navLabel) {
  const keys = [];
  const re = new RegExp("^" + pattern.replace(/:(\w+)/g, (_, k) => { keys.push(k); return "([^/]+)"; }) + "$");
  routes.push({ pattern, re, keys, perm, render, navLabel });
}

export function navItems() {
  return routes.filter((r) => r.navLabel && (!r.perm || can(r.perm)));
}

export function go(path) { location.hash = "#" + path; }

function lookup(path) {
  for (const r of routes) {
    const match = path.match(r.re);
    if (!match) continue;
    // All generated route parameters use an ASCII alphabet. Decode neither
    // incomplete escape sequences nor separators into the subsequent API path.
    const params = Object.fromEntries(r.keys.map((key, i) => [key, match[i + 1]]));
    if (params.id && !(r.pattern === "/surveys/edit/:id" && params.id === "new") &&
        (!/^[1-9]\d{0,9}$/.test(params.id) || +params.id > 2147483647)) return null;
    if (params.token && !/^[A-Za-z0-9_-]{32}$/.test(params.token)) return null;
    return { r, params };
  }
  return null;
}

export function supportSource(path) {
  if (path.startsWith("/help")) return null;
  const match = lookup(path);
  if (!match || match.params.token || (match.r.perm && !can(match.r.perm))) return "/";
  return path;
}

function selectSection(path) {
  const section = "/" + path.split("/")[1];
  document.querySelectorAll("#nav a, #mobile-tabs a, #userbox a").forEach(link => {
    const active = link.getAttribute("href") === "#" + section;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  document.querySelectorAll("#nav .nav-group").forEach(group => {
    group.querySelector("summary").classList.toggle("active", !!group.querySelector("a.active"));
  });
}

export async function resolve() {
  const path = location.hash.replace(/^#/, "") || "/";
  const version = ++resolution;
  history.scrollRestoration = "manual";
  const top = navigation(path);
  // Each navigation has its own mount target. Older requests may complete out of order.
  const previous = document.getElementById("view");
  const view = previous.cloneNode(false);
  view.classList.remove("minimal-timetable");
  previous.replaceWith(view);
  document.body.dataset.ready = "";
  const match = lookup(path);
  const allowed = match && (!match.r.perm || can(match.r.perm));
  selectSection(allowed ? path : "/");
  if (!allowed) {
    document.title = "화면 안내 · ClassBridge";
    mount(view, h("p", { class: "error-box", role: "alert" }, match
      ? "접근 권한이 없는 화면입니다." : "화면을 찾을 수 없습니다. 링크가 정확한지 확인해 주세요."),
      h("a", { class: "btn", href: "#/" }, "첫 화면으로"));
  } else {
    const { r, params } = match;
    const label = r.navLabel || titles[r.pattern];
    document.title = label ? label + " · ClassBridge" : "ClassBridge";
    mount(view, h("p", { class: "loading", role: "status" }, "불러오는 중…"));
    try {
      await r.render(view, params);
    } catch (e) {
      mount(view, h("p", { class: "error-box", role: "alert" }, e.message || "오류가 발생했습니다"),
        h("div", { class: "actions" },
          h("button", { class: "btn", onclick: () => resolve() }, "다시 시도"),
          h("a", { class: "btn", href: "#/" }, "첫 화면으로")));
    }
  }
  if (version !== resolution || !view.isConnected || (location.hash.replace(/^#/, "") || "/") !== path) return;
  if (!view.contains(document.activeElement)) view.focus({ preventScroll: true });
  // New destinations start at their heading; in-page calendar redraws keep scroll.
  if (renderedPath !== path) window.scrollTo({ top, left: 0, behavior: "instant" });
  renderedPath = path;
  document.body.dataset.ready = path;
}
