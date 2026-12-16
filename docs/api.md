# API 명세

이 문서는 [생성 스크립트](../scripts/gen_api_doc.py)로 라우트를 수집해 만든다. 요청과 응답의 세부 정보는 [OpenAPI 스키마](openapi.json)를 참고한다. 표에는 스키마에서 제외한 개발용 로그인과 상태 확인 등도 포함한다.

- 표의 권한은 경로 진입 조건이다. 서비스는 [역할](permissions.md), 기능 설정, 소유권과 상태를 추가로 확인한다. 예약 변경에는 학생 본인 또는 관리 권한이 필요하다. 다른 이용자의 개발자 문의를 다루는 `inbox=true`는 관리자만 사용할 수 있다.
- 로그인 세션을 사용하는 변경·검색 요청에는 `GET /api/me`가 반환한 `csrf_token`을 `X-CSRF-Token`으로 보낸다. 로그아웃도 포함한다. 읽기 요청에 이 헤더가 있으면 현재 세션과 대조한다.
- 익명 설문은 설문 전용 쿠키와 조회 결과의 `csrf_token`을 `X-Survey-CSRF`에 사용한다. 비로그인 건의는 세션 쿠키 없이 `X-Anonymous-Submit: 1`로 전송한다. 확인 링크 토큰은 조회 본문에만 넣는다. [저장 및 공개 범위](anonymity.md)를 참조한다.
- 학생의 신규 예약·변경·취소 마감은 `GET /api/booking-policy`의 `booking_deadline_minutes`로 결정한다. 변경은 기존 시간과 새 시간에 모두 적용한다. `booking_window_days`는 신규 예약에만 적용한다. 시각 표시는 한국 시간 기준이다.
- 화면에서 조회한 버전·예약 번호·상태를 비교하는 `expected_*` 필드는 해당 작업의 요청 스키마를 따른다. 충돌 시 최신 내역과 비교하고 임의로 덮어쓰지 않는다. 개인정보를 포함하는 검색은 본문을 사용하는 `POST` 경로를 권장한다.
- 애플리케이션 오류는 보통 `error`와 `message`를 담은 JSON으로 응답한다. 입력 오류는 `fields`가 추가될 수 있다. 파일·리디렉션·본문 없는 응답을 구분한다.

| 메서드 | 경로 | 필요 권한·조건 | 설명 |
|---|---|---|---|
| GET | `/` | 공개 | 웹 화면 |
| GET | `/api/admin/audit` | audit:view | 작업 이력과 작업자 조회. 종류 및 이전 기록 필터 지원 |
| PUT | `/api/admin/email-delivery` | settings:manage | 예약 알림 이메일 발송 중지·재개 |
| GET | `/api/admin/notification-summary` | booking:manage | 개인 알림 수신 상태와 요약 |
| GET | `/api/admin/notifications` | settings:manage | 예약 알림 처리 현황 |
| POST | `/api/admin/notifications/{notification_id}/resolve` | settings:manage | 예약 알림 처리 결과 조정 또는 재시도 |
| GET | `/api/admin/personal-alerts` | booking:manage | 개인 알림 설정 조회 |
| PUT | `/api/admin/personal-alerts` | booking:manage | 개인 알림 수신·요약 설정 변경 |
| GET | `/api/admin/push-config` | booking:manage | 웹 푸시 사용 가능 여부와 공개 설정 |
| POST | `/api/admin/push-device-remove` | booking:manage | 현재 기기의 푸시 등록 해제 |
| POST | `/api/admin/push-device-state` | booking:manage | 현재 기기의 푸시 등록 상태 |
| DELETE | `/api/admin/push-subscription` | booking:manage | 현재 세션의 푸시 구독 해제 |
| POST | `/api/admin/push-subscription` | booking:manage | 현재 세션의 푸시 구독 등록 |
| POST | `/api/admin/push-test` | booking:manage | 등록한 기기로 테스트 알림 요청 |
| GET | `/api/admin/settings` | settings:manage | 운영 설정값과 허용 범위 |
| PUT | `/api/admin/settings` | settings:manage | 운영 설정 변경 및 기존 값 대조 |
| GET | `/api/admin/staff-reminders` | settings:manage | 교직원 개인 알림 예약 목록 |
| POST | `/api/admin/staff-reminders` | settings:manage | 교직원 개인 알림 예약 |
| PUT | `/api/admin/staff-reminders/{identifier}/cancel` | settings:manage | 미발송 교직원 개인 알림 예약 취소 |
| GET | `/api/admin/users` | user:manage | 사용자 목록 |
| POST | `/api/admin/users/search` | user:manage | 이름·이메일과 역할 조건으로 계정 검색 및 페이징 |
| DELETE | `/api/admin/users/{user_id}` | user:manage | 삭제 조건을 충족한 학생 계정 삭제 |
| PUT | `/api/admin/users/{user_id}/active` | user:manage | 계정 활성화·비활성화 |
| GET | `/api/admin/users/{user_id}/deletion-preview` | user:manage | 학생 계정 삭제 가능 여부와 관련 기록 확인 |
| PUT | `/api/admin/users/{user_id}/role` | role:manage | 역할 변경. 자신과 마지막 활성 관리자 보호 |
| POST | `/api/analysis` | ai:analyze | 허용된 설문·건의의 의견 분석. 기능 및 결과 공개 조건 적용 |
| GET | `/api/announcement` | slot:view | 예약 공지 조회. 학생은 게시된 공지만 조회 |
| PUT | `/api/announcement` | announcement:manage | 이전 판과 대조하여 예약 공지 작성·수정·게시·숨김 |
| GET | `/api/auth/config` | 공개 | 로그인 방식·처리방침 표시 설정과 선택적 익명 전송 사전 확인 |
| GET | `/api/booking-policy` | slot:view | 신청 가능 기간과 공통 마감 시간. 일정 관리자는 기본 휴식 시간 포함 |
| GET | `/api/bookings` | booking:manage | 기간·상태별 예약 현황. 선택적으로 페이지 조회 |
| POST | `/api/bookings` | slot:view | 학생 본인 예약 또는 교수자·관리자 대리 예약 |
| GET | `/api/bookings/mine` | booking:self | 본인 예약·마감·미확인 변경. 교수자 상담 기록 제외 |
| POST | `/api/bookings/search` | booking:manage | 학생 이름·학번·이메일로 예약 검색 |
| POST | `/api/bookings/{booking_id}/cancel` | slot:view | 학생은 본인 예약을 공통 마감까지 취소. 교수자·관리자는 사유 필수 |
| GET | `/api/bookings/{booking_id}/history` | booking:manage | 예약별 변경 이력 |
| GET | `/api/bookings/{booking_id}/note` | booking:note | 교수자 전용 상담 기록과 변경 확인값 |
| PUT | `/api/bookings/{booking_id}/note` | booking:note | 비공개 상담 기록 저장 |
| POST | `/api/bookings/{booking_id}/outcome` | booking:manage | 상담 시작 후 완료·미참석 처리와 정정 |
| POST | `/api/bookings/{booking_id}/reschedule` | slot:view | 같은 예약 번호로 시간 변경. 실패 시 기존 예약 유지 |
| GET | `/api/bookings/{booking_id}/updates` | booking:self | 본인 예약 변경 내역. `include_current=true`이면 같은 시점의 상태·시간·장소 포함 |
| POST | `/api/bookings/{booking_id}/updates/{event_id}/read` | booking:self | 본인이 확인한 변경 기록까지 읽음 처리 |
| GET | `/api/exports/consultations` | data:export | 선택 열·기간의 상담 자료를 엑셀 또는 CSV로 내려받기 |
| GET | `/api/inbox` | booking:manage | 본인에게 도착한 알림과 미확인 건수 |
| PUT | `/api/inbox/read-all` | booking:manage | 도착한 본인 알림을 모두 읽음 처리 |
| PUT | `/api/inbox/{notification_id}/read` | booking:manage | 본인 알림 한 건 읽음 처리 |
| GET | `/api/inbox/{notification_id}/target` | booking:manage | 알림 소유권을 확인하고 대상 상세 조회 |
| GET | `/api/lectures` | slot:manage | 관리용 강의 일정 |
| POST | `/api/lectures` | slot:manage | 평일 강의 등록. 반복 및 제외 날짜 지원 |
| GET | `/api/lectures/calendar` | login | 읽기 전용 강의 일정. 작성자와 반복 묶음 정보 제외 |
| PATCH | `/api/lectures/{identifier}` | slot:manage | 강의 한 건 수정 |
| POST | `/api/lectures/{identifier}/cancel` | slot:manage | 강의 한 건 또는 반복 묶음 삭제 |
| GET | `/api/lectures/{identifier}/series` | slot:manage | 반복 묶음에서 삭제 대상인 강의 목록 조회 |
| GET | `/api/me` | login | 현재 사용자·권한·세션 잔여 시간·CSRF 토큰 |
| GET | `/api/public-surveys/{token}` | 설문 토큰 | 익명 설문 문항·참여 여부와 설문용 CSRF 토큰 |
| POST | `/api/public-surveys/{token}/responses` | 설문 토큰·전용 쿠키 | 링크형 익명 설문 응답. 전용 쿠키와 헤더 필요 |
| GET | `/api/site/qr.png` | 공개 | 사이트 공유용 PNG QR 코드 |
| GET | `/api/site/qr.svg` | 공개 | 사이트 공유용 SVG QR 코드 |
| GET | `/api/slots` | slot:view | 기간별 상담 시간과 현재 계정의 예약 가능 여부 |
| POST | `/api/slots` | slot:manage | 평일 상담 시간 일괄 생성 |
| GET | `/api/slots/available-days` | slot:view | 예약 가능한 날짜와 시간 수. 교수자·관리자만 `staff_move_from`으로 기존 시간을 제외해 일정 조정 후보 조회 |
| POST | `/api/slots/preview` | slot:manage | 반복·휴식·제외 날짜를 반영한 생성 시간 및 충돌 확인 |
| POST | `/api/slots/replace` | slot:manage | 확인한 빈 시간만 교체하고 새 일정 생성 |
| DELETE | `/api/slots/{slot_id}` | slot:manage | 예약 이력이 없는 취소된 시간 삭제 |
| PATCH | `/api/slots/{slot_id}` | slot:manage | 상담 시간 수정 및 정원·충돌 검사 |
| POST | `/api/slots/{slot_id}/cancel` | slot:manage | 상담 시간 취소. 예약이 있으면 명시적 확인과 사유 필요 |
| GET | `/api/staff/booking-events` | booking:manage | 상담 예약 활동 내역 및 이전 기록 조회 |
| GET | `/api/staff/notes` | booking:note | 상담 기록 조회 |
| POST | `/api/staff/notes/search` | booking:note | 요청 본문으로 비공개 상담 기록 검색 |
| GET | `/api/staff/overview` | booking:manage | 상담 기록·통계 요약 |
| GET | `/api/students` | booking:manage | 활성 학생 목록 |
| POST | `/api/students/search` | booking:manage | 대리 예약·내려받기 대상 학생 검색 및 페이징 |
| GET | `/api/suggestions` | suggestion:read | 관리용 건의 목록과 필터 |
| POST | `/api/suggestions/anonymous` | 비로그인 | 로그인 없이 6자리 비밀번호로 공개글 또는 비밀글 등록 |
| GET | `/api/suggestions/board` | 비로그인 | 새 게시판 · 비밀글 제목과 본문은 제외 |
| POST | `/api/suggestions/board/change` | 글 비밀번호 | 글 번호와 비밀번호 확인 후 수정 또는 삭제 |
| POST | `/api/suggestions/board/read` | 비밀글 비밀번호 | 공개글 또는 비밀번호를 확인한 비밀글 조회 |
| GET | `/api/suggestions/public` | slot:view | 공개 건의와 공개 답변만 조회 |
| POST | `/api/suggestions/receipt` | 확인 토큰 | 본문에 제출한 토큰으로 한 건의 상태와 전달 대상 답변 조회 |
| POST | `/api/suggestions/search` | suggestion:read | 요청 본문으로 건의 검색 |
| GET | `/api/suggestions/stats` | suggestion:read | 건의 통계 |
| POST | `/api/suggestions/trash/delete-selected` | suggestion:read | 휴지통에서 선택한 건의 영구 삭제 |
| POST | `/api/suggestions/trash/empty` | suggestion:read | 확인한 건의 휴지통 비우기 |
| GET | `/api/suggestions/trash/preview` | suggestion:read | 건의 휴지통 처리 대상 확인 |
| POST | `/api/suggestions/{sid}/purge` | suggestion:read | 휴지통 건의 영구 삭제 |
| POST | `/api/suggestions/{sid}/replies` | suggestion:read | 범위를 지정해 공개 답변·확인 링크 답변·내부 메모 등록 |
| POST | `/api/suggestions/{sid}/restore` | suggestion:read | 건의 복원 |
| POST | `/api/suggestions/{sid}/trash` | suggestion:read | 건의를 휴지통으로 이동 |
| PUT | `/api/suggestions/{suggestion_id}/status` | suggestion:read | 건의 상태 변경 |
| GET | `/api/support/counts` | slot:view | 본인 문의 및 접근 가능한 문의함의 미확인 건수 |
| GET | `/api/support/tickets` | slot:view | 본인이 작성한 문의 목록 또는 관리자 문의함 |
| POST | `/api/support/tickets` | slot:view | 계정에 연결된 개발자 문의 작성 |
| GET | `/api/support/tickets/{tid}` | slot:view | 허용된 문의의 대화 상세 |
| POST | `/api/support/tickets/{tid}/messages` | slot:view | 본인 추가 문의 또는 관리자 답변 |
| POST | `/api/support/tickets/{tid}/read` | slot:view | 확인한 문의를 읽음 처리 |
| PUT | `/api/support/tickets/{tid}/status` | support:manage | 개발자 문의 처리 상태 변경 |
| GET | `/api/surveys` | survey:manage | 관리용 설문 목록과 응답 수 |
| POST | `/api/surveys` | survey:manage | 설문 초안 생성 |
| GET | `/api/surveys/defaults` | survey:manage | 새 설문의 결과 공개 최소 응답 수 기본값 |
| GET | `/api/surveys/student/list` | survey:respond | 학생용 설문 목록과 참여 여부 |
| GET | `/api/surveys/student/{survey_id}` | survey:respond | 학생용 설문 상세 |
| POST | `/api/surveys/{sid}/purge` | survey:manage | 휴지통 설문과 관련 자료 영구 삭제 |
| POST | `/api/surveys/{sid}/restore` | survey:manage | 삭제한 설문 복원 |
| POST | `/api/surveys/{sid}/trash` | survey:manage | 설문을 휴지통으로 이동 |
| DELETE | `/api/surveys/{survey_id}` | survey:manage | 설문을 휴지통으로 이동하는 기존 경로 |
| GET | `/api/surveys/{survey_id}` | survey:manage | 설문 편집용 상세 정보 |
| PATCH | `/api/surveys/{survey_id}` | survey:manage | 설문 수정. 게시 후 문항 잠금 |
| POST | `/api/surveys/{survey_id}/close` | survey:manage | 설문 종료 |
| POST | `/api/surveys/{survey_id}/duplicate` | survey:manage | 저장된 설문을 별도 초안으로 복제 |
| GET | `/api/surveys/{survey_id}/export.xlsx` | data:export | 공개 기준을 충족한 설문 결과 엑셀 다운로드 |
| POST | `/api/surveys/{survey_id}/publish` | survey:manage | 설문 게시 |
| GET | `/api/surveys/{survey_id}/qr.png` | survey:manage | 학생 참여용 PNG QR 코드 |
| GET | `/api/surveys/{survey_id}/qr.svg` | survey:manage | 학생 참여용 SVG QR 코드 |
| POST | `/api/surveys/{survey_id}/responses` | survey:respond | 로그인형 설문 응답. 참여 여부와 답변 분리 |
| GET | `/api/surveys/{survey_id}/results` | survey:results | 설문 결과. 최소 응답 수 미만이면 숨김 |
| POST | `/auth/dev/login` | 개발 설정 | 로컬 개발 로그인. 운영에서는 사용할 수 없음 |
| GET | `/auth/google/callback` | OAuth 상태 확인 | Google 로그인 콜백 |
| GET | `/auth/google/login` | 공개 | Google 로그인 시작 |
| POST | `/auth/logout` | login | 현재 세션 종료 |
| GET | `/healthz` | 공개 | 프로세스 상태 확인 |
| GET | `/privacy` | 표시 설정 | 개인정보처리방침. 표시 설정이 꺼져 있으면 404 |
| GET | `/readyz` | 공개 | DB 연결 가능 여부 확인 |
| GET | `/sw.js` | 공개 | 웹 앱 서비스 워커 |
