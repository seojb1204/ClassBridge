"""OpenAPI 스키마에서 docs/api.md 를 생성한다 (라우트 권한은 코드에서 직접 추출).

실행: python scripts/gen_api_doc.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.routing import APIRoute  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
# Router-specific keys keep "create", "read", "listing" and "submit" distinct.
KO = {
    "main.index": "웹 화면",
    "main.service_worker": "웹 앱 서비스 워커",
    "main.healthz": "프로세스 상태 확인",
    "main.readyz": "DB 연결 가능 여부 확인",
    "auth.auth_config": "로그인 방식·처리방침 표시 설정과 선택적 익명 전송 사전 확인",
    "auth.google_login": "Google 로그인 시작",
    "auth.google_callback": "Google 로그인 콜백",
    "auth.dev_login": "로컬 개발 로그인. 운영에서는 사용할 수 없음",
    "auth.me": "현재 사용자·권한·세션 잔여 시간·CSRF 토큰",
    "auth.logout": "현재 세션 종료",
    "auth.privacy_notice": "개인정보처리방침. 표시 설정이 꺼져 있으면 404",
    "site_share.site_qr_png": "사이트 공유용 PNG QR 코드",
    "site_share.site_qr": "사이트 공유용 SVG QR 코드",
    "admin.list_users": "사용자 목록",
    "admin.search_users": "이름·이메일과 역할 조건으로 계정 검색 및 페이징",
    "admin.change_active": "계정 활성화·비활성화",
    "admin.change_role": "역할 변경. 자신과 마지막 활성 관리자 보호",
    "admin.deletion_preview": "학생 계정 삭제 가능 여부와 관련 기록 확인",
    "admin.delete_user": "삭제 조건을 충족한 학생 계정 삭제",
    "admin.get_settings": "운영 설정값과 허용 범위",
    "admin.put_settings": "운영 설정 변경 및 기존 값 대조",
    "admin.audit": "작업 이력과 작업자 조회. 종류 및 이전 기록 필터 지원",
    "bookings.booking_events": "상담 예약 활동 내역 및 이전 기록 조회",
    "bookings.booking_policy": "신청 가능 기간과 공통 마감 시간. 일정 관리자는 기본 휴식 시간 포함",
    "bookings.available_days": "예약 가능한 날짜와 시간 수. 교수자·관리자만 `staff_move_from`으로 기존 시간을 제외해 일정 조정 후보 조회",
    "bookings.list_slots": "기간별 상담 시간과 현재 계정의 예약 가능 여부",
    "bookings.preview_slots": "반복·휴식·제외 날짜를 반영한 생성 시간 및 충돌 확인",
    "bookings.create_slots": "평일 상담 시간 일괄 생성",
    "bookings.replace_unbooked_slots": "확인한 빈 시간만 교체하고 새 일정 생성",
    "bookings.update_slot": "상담 시간 수정 및 정원·충돌 검사",
    "bookings.cancel_slot": "상담 시간 취소. 예약이 있으면 명시적 확인과 사유 필요",
    "bookings.delete_empty_slot": "예약 이력이 없는 취소된 시간 삭제",
    "bookings.my_bookings": "본인 예약·마감·미확인 변경. 교수자 상담 기록 제외",
    "bookings.create_booking": "학생 본인 예약 또는 교수자·관리자 대리 예약",
    "bookings.cancel_booking": "학생은 본인 예약을 공통 마감까지 취소. 교수자·관리자는 사유 필수",
    "bookings.reschedule_booking": "같은 예약 번호로 시간 변경. 실패 시 기존 예약 유지",
    "bookings.student_updates": "본인 예약 변경 내역. `include_current=true`이면 같은 시점의 상태·시간·장소 포함",
    "bookings.read_student_update": "본인이 확인한 변경 기록까지 읽음 처리",
    "bookings.staff_overview": "상담 기록·통계 요약",
    "bookings.staff_notes": "상담 기록 조회",
    "bookings.search_notes": "요청 본문으로 비공개 상담 기록 검색",
    "bookings.search_bookings": "기간·상태별 예약 현황. 선택적으로 페이지 조회",
    "bookings.find_student_bookings": "학생 이름·학번·이메일로 예약 검색",
    "bookings.set_outcome": "상담 시작 후 완료·미참석 처리와 정정",
    "bookings.get_note": "교수자 전용 상담 기록과 변경 확인값",
    "bookings.set_note": "비공개 상담 기록 저장",
    "bookings.history": "예약별 변경 이력",
    "bookings.list_students": "활성 학생 목록",
    "bookings.find_students": "대리 예약·내려받기 대상 학생 검색 및 페이징",
    "exports.export_consultations": "선택 열·기간의 상담 자료를 엑셀 또는 CSV로 내려받기",
    "lectures.listing": "관리용 강의 일정",
    "lectures.student_calendar": "읽기 전용 강의 일정. 작성자와 반복 묶음 정보 제외",
    "lectures.create": "평일 강의 등록. 반복 및 제외 날짜 지원",
    "lectures.update": "강의 한 건 수정",
    "lectures.series_preview": "반복 묶음에서 삭제 대상인 강의 목록 조회",
    "lectures.cancel": "강의 한 건 또는 반복 묶음 삭제",
    "announcement.get_announcement": "예약 공지 조회. 학생은 게시된 공지만 조회",
    "announcement.put_announcement": "이전 판과 대조하여 예약 공지 작성·수정·게시·숨김",
    "analysis.analyze": "허용된 설문·건의의 의견 분석. 기능 및 결과 공개 조건 적용",
    "surveys.survey_qr_png": "학생 참여용 PNG QR 코드",
    "surveys.survey_qr": "학생 참여용 SVG QR 코드",
    "surveys.staff_list": "관리용 설문 목록과 응답 수",
    "surveys.survey_defaults": "새 설문의 결과 공개 최소 응답 수 기본값",
    "surveys.create": "설문 초안 생성",
    "surveys.get_one": "설문 편집용 상세 정보",
    "surveys.update": "설문 수정. 게시 후 문항 잠금",
    "surveys.publish": "설문 게시",
    "surveys.close": "설문 종료",
    "surveys.duplicate": "저장된 설문을 별도 초안으로 복제",
    "surveys.delete": "설문을 휴지통으로 이동하는 기존 경로",
    "surveys.trash_survey": "설문을 휴지통으로 이동",
    "surveys.restore_survey": "삭제한 설문 복원",
    "surveys.purge_survey": "휴지통 설문과 관련 자료 영구 삭제",
    "surveys.results": "설문 결과. 최소 응답 수 미만이면 숨김",
    "surveys.export": "공개 기준을 충족한 설문 결과 엑셀 다운로드",
    "surveys.student_list": "학생용 설문 목록과 참여 여부",
    "surveys.student_get": "학생용 설문 상세",
    "surveys.submit": "로그인형 설문 응답. 참여 여부와 답변 분리",
    "public_surveys.read": "익명 설문 문항·참여 여부와 설문용 CSRF 토큰",
    "public_surveys.submit": "링크형 익명 설문 응답. 전용 쿠키와 헤더 필요",
    "suggestions.submit_anonymous": "로그인 없이 6자리 비밀번호로 공개글 또는 비밀글 등록",
    "suggestions.board_list": "새 게시판 · 비밀글 제목과 본문은 제외",
    "suggestions.read_post": "공개글 또는 비밀번호를 확인한 비밀글 조회",
    "suggestions.change_post": "글 번호와 비밀번호 확인 후 수정 또는 삭제",
    "suggestions.search": "관리용 건의 목록과 필터",
    "suggestions.search_content": "요청 본문으로 건의 검색",
    "suggestions.stats": "건의 통계",
    "suggestions.set_status": "건의 상태 변경",
    "suggestions.public_board": "공개 건의와 공개 답변만 조회",
    "suggestions.preview_trash": "건의 휴지통 처리 대상 확인",
    "suggestions.empty_trash": "확인한 건의 휴지통 비우기",
    "suggestions.delete_selected_trash": "휴지통에서 선택한 건의 영구 삭제",
    "suggestions.add_reply": "범위를 지정해 공개 답변·확인 링크 답변·내부 메모 등록",
    "suggestions.trash_suggestion": "건의를 휴지통으로 이동",
    "suggestions.restore_suggestion": "건의 복원",
    "suggestions.purge_suggestion": "휴지통 건의 영구 삭제",
    "suggestions.receipt": "본문에 제출한 토큰으로 한 건의 상태와 전달 대상 답변 조회",
    "support.counts": "본인 문의 및 접근 가능한 문의함의 미확인 건수",
    "support.tickets": "본인이 작성한 문의 목록 또는 관리자 문의함",
    "support.create": "계정에 연결된 개발자 문의 작성",
    "support.detail": "허용된 문의의 대화 상세",
    "support.mark_read": "확인한 문의를 읽음 처리",
    "support.respond": "본인 추가 문의 또는 관리자 답변",
    "support.status": "개발자 문의 처리 상태 변경",
    "notifications.notification_summary": "개인 알림 수신 상태와 요약",
    "notifications.push_config": "웹 푸시 사용 가능 여부와 공개 설정",
    "notifications.subscribe": "현재 세션의 푸시 구독 등록",
    "notifications.unsubscribe": "현재 세션의 푸시 구독 해제",
    "notifications.read_preferences": "개인 알림 설정 조회",
    "notifications.save_preferences": "개인 알림 수신·요약 설정 변경",
    "notifications.device_state": "현재 기기의 푸시 등록 상태",
    "notifications.remove_device": "현재 기기의 푸시 등록 해제",
    "notifications.test_device": "등록한 기기로 테스트 알림 요청",
    "notifications.email_delivery": "예약 알림 이메일 발송 중지·재개",
    "notifications.notifications": "예약 알림 처리 현황",
    "notifications.resolve_notification": "예약 알림 처리 결과 조정 또는 재시도",
    "inbox.listing": "본인에게 도착한 알림과 미확인 건수",
    "inbox.read_all": "도착한 본인 알림을 모두 읽음 처리",
    "inbox.read": "본인 알림 한 건 읽음 처리",
    "inbox.target": "알림 소유권을 확인하고 대상 상세 조회",
    "staff_reminders.create": "교직원 개인 알림 예약",
    "staff_reminders.listing": "교직원 개인 알림 예약 목록",
    "staff_reminders.cancel": "미발송 교직원 개인 알림 예약 취소",
}

# Never infer public access from the absence of a role dependency.
SPECIAL_ACCESS = {
    "main.index": "공개", "main.service_worker": "공개", "main.healthz": "공개", "main.readyz": "공개",
    "auth.google_login": "공개", "auth.google_callback": "OAuth 상태 확인", "auth.dev_login": "개발 설정",
    "auth.privacy_notice": "표시 설정", "auth.auth_config": "공개",
    "site_share.site_qr": "공개", "site_share.site_qr_png": "공개",
    "suggestions.board_list": "비로그인", "suggestions.read_post": "비밀글 비밀번호",
    "suggestions.change_post": "글 비밀번호", "suggestions.submit_anonymous": "비로그인", "suggestions.receipt": "확인 토큰",
    "public_surveys.read": "설문 토큰", "public_surveys.submit": "설문 토큰·전용 쿠키",
}


HEADER = """# API 명세

이 문서는 [생성 스크립트](../scripts/gen_api_doc.py)로 라우트를 수집해 만든다. 요청과 응답의 세부 정보는 [OpenAPI 스키마](openapi.json)를 참고한다. 표에는 스키마에서 제외한 개발용 로그인과 상태 확인 등도 포함한다.

- 표의 권한은 경로 진입 조건이다. 서비스는 [역할](permissions.md), 기능 설정, 소유권과 상태를 추가로 확인한다. 예약 변경에는 학생 본인 또는 관리 권한이 필요하다. 다른 이용자의 개발자 문의를 다루는 `inbox=true`는 관리자만 사용할 수 있다.
- 로그인 세션을 사용하는 변경·검색 요청에는 `GET /api/me`가 반환한 `csrf_token`을 `X-CSRF-Token`으로 보낸다. 로그아웃도 포함한다. 읽기 요청에 이 헤더가 있으면 현재 세션과 대조한다.
- 익명 설문은 설문 전용 쿠키와 조회 결과의 `csrf_token`을 `X-Survey-CSRF`에 사용한다. 비로그인 건의는 세션 쿠키 없이 `X-Anonymous-Submit: 1`로 전송한다. 확인 링크 토큰은 조회 본문에만 넣는다. [저장 및 공개 범위](anonymity.md)를 참조한다.
- 학생의 신규 예약·변경·취소 마감은 `GET /api/booking-policy`의 `booking_deadline_minutes`로 결정한다. 변경은 기존 시간과 새 시간에 모두 적용한다. `booking_window_days`는 신규 예약에만 적용한다. 시각 표시는 한국 시간 기준이다.
- 화면에서 조회한 버전·예약 번호·상태를 비교하는 `expected_*` 필드는 해당 작업의 요청 스키마를 따른다. 충돌 시 최신 내역과 비교하고 임의로 덮어쓰지 않는다. 개인정보를 포함하는 검색은 본문을 사용하는 `POST` 경로를 권장한다.
- 애플리케이션 오류는 보통 `error`와 `message`를 담은 JSON으로 응답한다. 입력 오류는 `fields`가 추가될 수 있다. 파일·리디렉션·본문 없는 응답을 구분한다.

| 메서드 | 경로 | 필요 권한·조건 | 설명 |
|---|---|---|---|"""


def perm_of(dependant) -> str:
    for d in dependant.dependencies:
        p = getattr(d.call, "required_permission", None)
        if p is not None:
            return getattr(p, "value", p)
        inner = perm_of(d)
        if inner:
            return inner
    return ""


def generate() -> tuple[str, dict]:
    """Build both documents without opening a live DB or reading deployment credentials."""
    app = create_app(Settings(env="test", database_url="sqlite://", dev_login_enabled=True))
    routes = []
    for registered in app.routes:
        sub = getattr(registered, "original_router", None)
        for route in (sub.routes if sub else [registered]):
            if isinstance(route, APIRoute):
                routes.append(route)
    lines = HEADER.splitlines()
    seen = set()
    for route in sorted(routes, key=lambda x: (x.path, sorted(x.methods)[0])):
        key = f"{route.endpoint.__module__.rsplit('.', 1)[-1]}.{route.endpoint.__name__}"
        seen.add(key)
        perm = perm_of(route.dependant) or SPECIAL_ACCESS.get(key)
        if not perm or key not in KO:
            raise ValueError(f"API 설명 또는 접근 조건이 누락되었습니다. {key}")
        for method in sorted(route.methods - {"HEAD"}):
            lines.append(f"| {method} | `{route.path}` | {perm} | {KO[key]} |")
    if unused := (set(KO) | set(SPECIAL_ACCESS)) - seen:
        raise ValueError(f"삭제된 API의 설명이 남아 있습니다. {sorted(unused)}")
    return "\n".join(lines) + "\n", app.openapi()


def main() -> None:
    markdown, schema = generate()
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs/api.md").write_text(markdown, encoding="utf-8", newline="\n")
    (ROOT / "docs/openapi.json").write_text(
        json.dumps(schema, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n",
    )
    print(f"{len(schema['paths'])} OpenAPI paths")


if __name__ == "__main__":
    main()
