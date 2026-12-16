import { copySiteLink, siteQrButton } from "../components/site-share.js";
// 로그인 화면. 개발 환경에서만 이메일 개발용 로그인이 표시된다.
import { get, post } from "../api.js";
import { busy, errorToast, field, h, mount } from "../ui.js";

export async function render(root, reason) {
  const cfg = await get("/api/auth/config");
  const survey = location.hash.match(/^#\/surveys\/take\/([1-9][0-9]{0,9})$/)?.[1];
  if (cfg.dongseol && !new URLSearchParams(location.search).has('ds') && Date.now()-Number(sessionStorage.dsAttempt||0)>15000) {
    sessionStorage.dsAttempt = String(Date.now());
    location.replace('/auth/google/login?passive=1' + (survey ? '&survey=' + survey : ''));
    return;
  }
  const parts = [h("h1", {}, "ClassBridge")];
  if (reason === "expired" || reason === "changed") {
    parts.push(h("p", { class: "notice", role: "status" }, "로그인이 만료되었거나 계정 정보가 변경됐습니다. 다시 로그인해 주세요."));
  } else if (reason === "other-tab") {
    parts.push(h("p", { class: "notice", role: "status" }, "다른 탭에서 로그아웃했습니다."));
  }
  if (survey) parts.push(h("p", { class: "notice" }, "로그인하면 설문이 열립니다."));
  const remember = h("input", { type: "checkbox", name: "remember" });
  const keep = h("label", { class: "login-remember" }, remember, cfg.dongseol ? " 동설과 세 서비스 30일간 로그인 유지" : " 이 기기에서 30일간 로그인 유지");
  if (cfg.google) {
    const params = new URLSearchParams();
    if (survey) params.set("survey", survey);
    const link = h("a", { class: "btn primary big" }, "Google 계정으로 로그인");
    const updateLink = () => {
      if (remember.checked) params.set("remember", "true");
      else params.delete("remember");
      link.href = "/auth/google/login" + (params.size ? "?" + params : "");
    };
    updateLink();
    remember.addEventListener("change", updateLink);
    parts.push(link);
  }
  if (cfg.google || cfg.dev_login) parts.push(keep);
  if (cfg.suggestions) parts.push(h("a", { class: "btn big board-entry", href: "/static/suggest.html", rel: "noreferrer" }, "익명 건의함"));
  if (cfg.dev_login) {
    const email = h("input", { type: "email", required: true, placeholder: "student1@test.ac.kr", name: "email" });
    const btn = h("button", { class: "btn", type: "submit" }, "개발용 로그인");
    const form = h("form", { class: "dev-login" }, h("p", { class: "warn" }, "개발 환경 전용 — 운영에서는 비활성화됩니다"),
      field("이메일", email), btn);
    form.addEventListener("submit", busy(btn, async (e) => {
      e.preventDefault();
      try { await post("/auth/dev/login", { email: email.value, remember: remember.checked }); location.hash = survey ? `#/surveys/take/${survey}` : "#/"; location.reload(); }
      catch (err) { errorToast(err); }
    }));
    parts.push(form);
  }
  if (!cfg.google && !cfg.dev_login) parts.push(h("p", { class: "error-box" }, "로그인 방식이 설정되지 않았습니다. 관리자에게 문의하세요."));
  parts.push(h("div", { class: "login-links" },
    cfg.notice ? h("a", { href: cfg.notice.url, target: "_blank", rel: "noopener" }, "개인정보처리방침") : null,
    h("a", { href: "/static/terms.html" }, "이용약관"), h("a", { href: "/static/about.html" }, "서비스 소개")),
    h("div", { class: "actions login-tools" },
      h("a", { class: "ds-return", href: "https://dongseol.whimsicalhake16.chatgpt.site/" }, "← 동설 홈"),
      h("details", { class: "login-share" }, h("summary", {}, "공유"), h("div", { class: "actions" }, siteQrButton(), copySiteLink()))));
  document.body.classList.add("login-page");
  mount(root, h("div", { class: "login-box panel" }, parts));
}
