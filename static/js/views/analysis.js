// 의견 분석 결과 표시 (로컬 키워드 분석 / 외부 AI)
import { post } from "../api.js";
import { can, feature } from "../state.js";
import { busy, confirmAction, errorToast, h } from "../ui.js";

const KIND = { positive: "긍정", improvement: "개선", other: "기타", keyword: "키워드" };

export function analysisButton(box, body) {
  const mode = feature("ai");
  if (!can("ai:analyze") || !["demo", "external"].includes(mode)) return null;
  const survey = body.source === "survey";
  const scope = survey ? "이 설문의 자유응답" : "검색·필터와 관계없이 보관함과 휴지통을 제외한 전체 건의";
  const label = survey ? "자유응답 분석" : "반복 의견 분석";
  const btn = h("button", { type: "button", class: "btn", title: scope }, label);
  box.setAttribute("aria-live", "polite");
  btn.onclick = busy(btn, async () => {
    if (mode === "external" && !await confirmAction("외부 AI 분석",
      `${scope} 원문을 외부 서비스에 보냅니다. 이메일·전화번호·긴 숫자를 가리지만 개인정보가 남을 수 있습니다. 전송하시겠어요?`, "전송 후 분석")) return;
    if (!btn.isConnected) return;
    btn.textContent = "분석 중…";
    try {
      const result = await post("/api/analysis", body);
      if (btn.isConnected) box.replaceChildren(renderAnalysis(result));
    } catch (e) { if (btn.isConnected) errorToast(e); }
    finally { btn.textContent = label; }
  });
  return btn;
}

function renderAnalysis(r) {
  return h("section", { class: "panel analysis" },
    h("h3", {}, "의견 분석"),
    r.notice ? h("p", { class: "muted" }, r.notice) : null,
    h("p", {}, r.summary),
    r.classification ? h("p", { class: "muted" },
      `긍정 ${r.classification.positive} · 개선 ${r.classification.improvement} · 기타 ${r.classification.other}`) : null,
    r.themes?.length ? h("ul", { class: "themes" }, r.themes.map((t) => h("li", {},
      h("strong", {}, t.title), ` (${KIND[t.kind] || t.kind}, ${t.count}건)`,
      h("ul", {}, t.examples.map((e) => h("li", { class: "quote" }, `“${e}”`)))))) : h("p", { class: "muted" }, "반복되는 주제가 없습니다."),
    r.actions?.length ? h("div", {}, h("h4", {}, "제안 (AI 생성, 확인 필요)"), h("ul", {}, r.actions.map((a) => h("li", {}, a)))) : null);
}
