# 아키텍처

## 최초 구축 기록

| 항목 | 변경 전 | 변경 후 |
|---|---|---|
| 저장소 상태 | `README.md` 1개 (커밋 `c43023e`, 코드 없음) | 새로 구축 |
| 지시서가 우려한 문제 (`main.py`·`app.js` 집중, 세션 권한 갱신, 마이그레이션 부재 등) | 해당 코드가 없어 재평가 불가 | 처음부터 그 문제를 피하는 구조로 설계 (아래 표) |

지시서가 우려한 항목은 다음과 같이 반영했다.

| 지시서 우려 | 대응 |
|---|---|
| `app/main.py` 기능 집중 | `main.py`는 앱 조립만 담당 (약 80줄). 도메인별 router/service/repository로 분리 |
| `static/app.js` 집중 | `js/` 아래 api·router·state·ui 공통 모듈과 화면별 `views/*.js`, 공용 `components/week-calendar.js` |
| 역할 변경 시 세션 권한 | 역할을 세션에 저장하지 않고 매 요청마다 DB에서 읽음 + 역할 변경 시 세션 삭제 |
| 마이그레이션 부재 | Alembic `0001` + 모델과 차이 없음 자동 검증 (SQLite·PostgreSQL) |
| 익명 처리 검증 부족 | 스키마·API·로그 수준 테스트와 [anonymity.md](anonymity.md) |
| PostgreSQL 동시성 테스트 부족 | 실제 PostgreSQL 16 대상 경쟁 테스트 7종 + 변이 검증 |

## 현재 구조

2026년 12월 기준의 역할별 진입점과 검증 결과는 [품질 검토](../QUALITY_REVIEW.md)에서, 공개 경로와 입력 조건은 [API 명세](api.md)에서 확인한다. 서버는 라우터와 백그라운드 작업을 한 앱에서 조립한다. 운영 DB에 대한 동시성 보장은 PostgreSQL을 기준으로 한다.

```
HTTP ─▶ routers/      입력 검증(pydantic), 권한 선언 require(P.X), 상태 코드
          │
          ▼
        services/     업무 규칙: 예약 정책, 상태 전이, 설문 잠금, 익명 제출, 역할 관리
          │   └──▶ infra/  Google OIDC, 외부 AI(기본 비활성), 엑셀
          ▼
        repositories/ SQL 조회·저장, 원자적 좌석 증감
          │
          ▼
        models/       SQLAlchemy 모델 + DB 제약(CHECK, 부분 유니크 인덱스)

core/  권한표·세션·CSRF·보안 헤더·요청 제한·로그 필터·도메인 예외 (모든 계층이 사용)
```

최초 구축 시점의 패키지 의존 관계는 다음과 같다.

```
core          -> db, models
infra         -> config, core
repositories  -> models
services      -> config, core, db, infra, models, repositories, timeutil
routers       -> core, db, infra, repositories, schemas, services
main          -> config, core, db, infra, routers
모듈 순환 의존: 없음
```

- 서비스는 HTTP를 모른다. 도메인 예외(`core/errors.py`)만 던지고, `main.py`가 이를 상태 코드로 바꾼다. 그래서 서비스는 DB 세션만 있으면 단위·동시성 테스트를 할 수 있다(`tests/postgres`가 서비스를 직접 호출).
- 예약과 설문은 각 도메인의 서비스에서 처리한다. 인증·설정·저장소와 작업 이력 등 여러 경로에 공통으로 쓰이는 코드를 변경하면 두 경로 모두 회귀 검증한다.
- 외부 AI는 `analysis_service`를 통해서만 호출되고, 이 서비스에는 상담 기록(`professor_note`)을 읽는 코드가 없다.

## 권한: 기본 거부

- `core/permissions.py`의 표가 유일한 권한 원천이다. 알 수 없는 역할에는 빈 권한 집합을 준다.
- 로그인 경로는 `require(P.X)`나 `require_login`으로 진입 권한을 선언한다. 세션 없이 동작하는 `/api` 경로는 로그인 설정, 사이트 QR, 비로그인 건의, 건의 확인 링크, 익명 설문이다. 각 경로의 토큰·기능 설정·헤더 조건은 다르다. [접근 제어 검사](../tests/integration/test_access_control.py)가 예외 목록을 검증한다.
- 객체 단위 권한(남의 예약)은 서비스에서 검사하고, 남의 예약은 404로 응답해 존재 여부도 숨긴다.

## 예약 무결성 (DB가 최종 판정)

| 규칙 | 보장 수단 |
|---|---|
| 정원 초과 금지 | `UPDATE slots SET booked_count=booked_count+1 WHERE id=? AND booked_count<capacity AND status='open'` 결과가 0행이면 마감. `CHECK (booked_count <= capacity)` |
| 1인 1활성 예약 | `CREATE UNIQUE INDEX ... ON bookings(student_id) WHERE status='booked'` |
| 예약 변경 실패 시 기존 예약 보존 | 예약 번호를 유지하고 이전·새 시간의 행을 같은 순서로 잠근다. 좌석 증감, 예약의 시간 참조와 이력을 함께 반영하고 실패 시 전체 롤백한다. |
| 서로 다른 상담의 동시 예약 | 기존 시간을 이용하는 예약은 PostgreSQL의 공유 트랜잭션 자문 잠금과 행 잠금을 사용한다. 새 시간 생성·시간표 변경·강의 수정은 같은 키의 배타 잠금으로 직렬화한다. |
| 마지막 관리자 보호 | 활성 관리자 행을 번호순으로 `FOR NO KEY UPDATE`로 잠근 뒤 작업자의 권한과 활성 관리자 수를 다시 확인한다. |

동시에 편집하는 화면은 조회 당시의 일정 버전, 예약 상태 또는 내용의 비교값을 보낸다. 강의와 상담의 우선순위는 [예약 정책 설명](../README.md)에 따른다. 예약·알림에 영향이 있는 변경이 성공하면 해당 작업자에게 다음 실행 시각을 다시 계산하도록 알린다.

## 프론트엔드

빌드 도구 없는 ES 모듈로 FastAPI가 그대로 서빙한다. CSP가 `script-src 'self'`라서 인라인 스크립트와 스타일을 쓰지 않는다. 모든 텍스트는 `textContent`로 넣는다(`ui.js`의 `h()`). 화면의 권한 분기는 표시용일 뿐이고, 실제 판정은 서버가 한다.

```
static/js/
  main.js            시작·메뉴·라우트 등록
  api.js session.js  요청·응답 검증, CSRF, 세션 만료와 다른 탭의 로그아웃 처리
  router.js state.js ui.js time.js
  components/        주간 시간표·일별 카드·예약 관리 목록·학생 선택·기록 편집 등
  views/             학생 예약·교수자 일정·공지·설문·건의·문의·알림·관리자 화면 등
```

## 폴더 구조 예시

```
app/
  main.py config.py db.py timeutil.py
  core/        auth.py permissions.py identity.py errors.py middleware.py rate_limit.py
  models/      user.py booking.py survey.py suggestion.py audit.py
  schemas/     users.py bookings.py surveys.py
  repositories/ users.py bookings.py surveys.py suggestions.py audit.py settings.py
  services/    user_service.py booking_policy.py booking_service.py survey_service.py
               suggestion_service.py analysis_service.py settings_service.py
  routers/     auth.py admin.py bookings.py surveys.py suggestions.py analysis.py
  infra/       google_oauth.py ai_client.py excel.py
migrations/    Alembic (versions/0001~0017)
static/        index.html css/app.css js/...
tests/         unit/ integration/ postgres/ e2e/
scripts/       seed_demo.py gen_api_doc.py
docs/          이 문서들
```
