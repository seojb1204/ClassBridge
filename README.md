# ClassBridge

교수자 1명, 최고 관리자 1명, 다수 학생을 위한 **상담 예약 · 강의 설문 · 익명 건의함** 통합 웹서비스.

개발 기준 브랜치는 `staging`입니다. 별도 브랜치에서 검증하고 PR로 검토합니다. 2026년 12월 인수인계상 이전 Render 환경은 중지됐습니다. 병합과 실제 배포는 별개이며 현재 접속 정보와 승인 범위는 운영 인수인계에서 확인합니다.

최근 개선 내용, 가상 데이터 검증 결과와 통합 시 주의사항은 [품질 검토 보고서](QUALITY_REVIEW.md)를 참고하세요.

| 학생 · 모바일 상담 예약 | 교수자 · PC 주간 시간표 |
|---|---|
| <img src="docs/screens/readme_student_mobile_booking.png" width="260" alt="학생 모바일 상담 예약 화면"> | <img src="docs/screens/readme_professor_pc_timetable.png" width="520" alt="교수자 PC 주간 시간표"> |
| **교수자 · 상담 기록·통계** | **관리자 · 작업 이력** |
| <img src="docs/screens/readme_professor_pc_insights.png" width="420" alt="상담 통계 화면"> | <img src="docs/screens/readme_admin_pc_audit.png" width="420" alt="관리 작업 이력 화면"> |

<sub>화면은 가상 데이터(`scripts/seed_demo.py`)로 캡처했습니다.</sub>

## 주요 기능

| 역할 | 할 수 있는 일 |
|---|---|
| 학생 | 예약 공지 · 신청 가능한 시간 확인(모바일 기본 목록형) · 신청·변경·취소 · 내 달력(.ics) 추가 · 설문 응답 · 익명 건의와 확인 링크 |
| 교수자 | 상담·강의 등록과 반복 날짜 제외 · 대리 예약 · 예약 검색과 조정 · 공지 관리 · 상담 결과·비공개 기록 · 통계·다운로드 · 알림 · 설문 관리 · 건의 답변과 내부 메모 |
| 관리자 | 계정·역할 관리(검색·필터) · 운영 설정 · 관리 작업 이력 · 개발자 문의함 |

## 기술 스택과 설계 요점

- 백엔드: FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL(운영, Neon) / SQLite(개발)
- 프론트엔드: 빌드 없는 ES 모듈 (PC 주간 시간표 / 모바일 주간·목록 보기, PWA)
- 인증: Google OpenID Connect, 서버 세션 + CSRF 토큰, 스테이징 계정 허용 목록
- 동시 예약 무결성: 원자적 좌석 차감 + PostgreSQL 경쟁 테스트(일부러 버그를 넣으면 실패하는지 확인한 변이 검증 포함)
- 익명성: 참여 기록과 응답을 분리 저장, 소수 응답 보호, 접근 로그 차단 — **보장 범위와 한계**는 [anonymity.md](docs/anonymity.md)
- 보안 헤더: CSP(`script-src 'self'`), HSTS, `X-Frame-Options: DENY`, nosniff

> ⚠️ 실제 학생 개인정보를 받기 전에 [docs/pre-launch-checklist.md](docs/pre-launch-checklist.md)를 완료해야 합니다.

## 빠른 실행 (개발)

Python 3.12와 개발용 새 디렉터리에서 실행합니다. 로컬 SQLite로 연결하고 실제 계정·비밀값과 알림 설정은 사용하지 마세요. `DATABASE_URL_DIRECT`가 있으면 마이그레이션에서 우선하므로 두 DB 주소를 함께 확인합니다.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
set -a && source .env.example && set +a
export DATABASE_URL_DIRECT="$DATABASE_URL"
export GMAIL_NOTIFICATIONS_ENABLED=false PUSH_ENABLED=false AI_MODE=demo
alembic upgrade head
python scripts/seed_demo.py   # 비어 있는 개발 DB에 가상 자료를 한 번만 생성 (선택)
uvicorn app.main:create_app --factory --reload
```

http://localhost:8000 에서 개발용 로그인을 사용합니다.
- `admin@example.ac.kr` → 관리자, `professor@example.ac.kr` → 교수자 (`.env`의 목록 기준)
- 그 외 이메일 → 학생 (`seed_demo.py`를 실행했다면 `student1@test.ac.kr`~`student5@test.ac.kr`)

## 테스트

PostgreSQL 검사는 **전용 임시 로컬 클러스터**에서만 실행합니다. `classbridge_test`의 `public` 스키마를 삭제·재생성하고 테스트용 역할을 만들 수 있습니다. 다른 작업과 공유하거나 운영 DB를 포워딩한 환경에서는 실행하지 마세요.

```bash
python -m pytest tests/unit tests/integration tests/test_*.py   # SQLite 등
TEST_PG_URL=postgresql+psycopg://postgres@127.0.0.1:5433/classbridge_test python -m pytest tests/postgres
python -m playwright install chromium && RUN_E2E=1 pytest tests/e2e        # 브라우저 E2E (PC·모바일)
for check in scripts/test*.mjs; do node "$check" || exit 1; done
ruff check app tests migrations scripts   # Ruff 별도 설치
```

## 문서

| 문서 | 내용 |
|---|---|
| [architecture.md](docs/architecture.md) | 계층 구조, 의존 관계, 폴더 구조, 무결성 보장 방식 |
| [permissions.md](docs/permissions.md) | 학생·교수자·관리자 권한표 |
| [database.md](docs/database.md) | 스키마, 제약, 마이그레이션, DB 계정 권한 |
| [api.md](docs/api.md) | API 명세 (코드에서 자동 생성, `scripts/gen_api_doc.py`) |
| [anonymity.md](docs/anonymity.md) | 익명성 설계, 건의 남용 방지와 **남은 한계** |
| [deployment.md](docs/deployment.md) | 이전 Render 구성의 배포·복구 기록 |
| [operations-runbook.md](docs/operations-runbook.md) | 이전 스테이징의 유지보수 기록 |
| [test-report.md](docs/test-report.md) | 이전 버전 테스트 보고서 |
| [pre-launch-checklist.md](docs/pre-launch-checklist.md) | 공개 배포 전 사용자 작업 목록 |
| [releases/](docs/releases/) | 날짜별 변경 기록(릴리스 메모) |

운영 점검: `python scripts/retention_report.py` — 개인정보처리방침의 보관기간(365일)을 넘긴 기록 **건수만** 조회합니다(삭제하지 않음).

### 상담 우선 표시와 예약

등록된 상담은 겹치는 강의보다 우선합니다. 강의가 겹쳐도 상담의 예약·시간 변경·대리 예약 및 예약 가능 날짜 조회에는 강의 차단을 적용하지 않습니다. 정원, 예약 마감, 주말 제한과 권한 검사는 유지합니다. 기존 예약을 침범하는 새 강의 등록은 계속 거부합니다.

학생 상담 예약·변경 작성창에서 휴대폰/브라우저 뒤로가기는 창만 닫습니다. 시간표 URL과 선택 주차는 유지하며, 창을 닫은 다음 뒤로가기는 원래 페이지 이동으로 동작합니다.

학생 시간표는 로그인 사용자 전용 조회 API로 강의명·시간·강의실을 표시합니다. 강의 수정·삭제 및 관리용 조회 권한은 확대하지 않습니다. 겹치는 구간은 상담을 우선 표시합니다. 화면 알림은 터치/클릭 또는 키보드 Enter·Space·Escape로 즉시 닫을 수 있습니다.
