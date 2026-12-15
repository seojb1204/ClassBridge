# 데이터베이스

[Alembic 이전 이력](../migrations/versions)은 `0001`부터 `0017`까지다. SQLite와 PostgreSQL에서 모델과 이전 결과를 대조한다. 일부 역방향 이전은 자료가 없는 경우에만 허용된다.

```
users ─┬─< auth_sessions ─< push_subscriptions (로그인 토큰은 해시로 저장, 세션별 기기)
       ├─< slots (created_by)
       ├─< bookings (student_id, created_by_id) >─ slots
       │      └─< booking_events     (예약 변경 이력)
       ├─< blackouts (이전 자료 보존용)
       ├─< lectures (강의)
       ├─< support_tickets ─< support_messages
       ├─< inbox_notifications, staff_reminders
       ├─< surveys (created_by) ─< survey_questions
       │      ├─< survey_participations (survey_id, user_id)   ← 참여 사실만, 시각 없음
       │      ├─< survey_guest_participations (브라우저별 참여 확인)
       │      └─< survey_responses (UUID) ─< survey_answers (UUID)   ← user_id·시각 없음
       └─< audit_logs (actor_id)
suggestions ─< suggestion_replies (작성자 계정과 연결하지 않음)
notification_outbox (외부 알림)
app_settings (key, JSON value)
```

## 주요 제약

| 테이블 | 제약 | 목적 |
|---|---|---|
| slots | `CHECK booked_count BETWEEN 0 AND capacity` | 정원 초과 최종 차단 |
| slots | `CHECK kind='group' OR capacity=1` | 개인 상담 정원 1 |
| slots | `CHECK end_at > start_at` | 시간 순서 |
| bookings | `UNIQUE (student_id) WHERE status='booked'` | 학생 1명당 활성 예약 1건 |
| survey_participations | `PK (survey_id, user_id)` | 중복 참여 방지 |
| users | `UNIQUE google_sub`, `UNIQUE email`, `CHECK role IN (...)` | 신원 고정 |

## 시간

상담 시각은 UTC로 저장하고 입력과 표시는 Asia/Seoul 기준으로 한다. 건의 제출일은 한국 날짜(`DATE`)만 저장한다. `blackouts`는 이전 자료 보존용이며 현재 예약 가능 여부에 사용하지 않는다. 반복 등록의 제외 날짜는 새 일정 생성에만 적용한다.

## 후속 마이그레이션 및 운영 주의

- `0003`: PostgreSQL GiST exclusion constraint로 **동시 상담 시간 생성의 겹침**을 데이터베이스에서 차단한다. 기존에 겹친 활성 슬롯이 있으면 삭제하지 않고 마이그레이션을 중단한다.
- `0004`: 상담 신청 정보(이름·학번·학년·상담 유형·대면/온라인)와 설문 과목·학기 레이블을 추가한다. 기존 행은 기본값 또는 NULL로 보존한다.
- `0004`를 다운그레이드하면 새로 추가한 데이터가 삭제된다. 운영 DB에서 사전 승인 및 백업 검증 없이 수행하면 안 된다.
- 학번은 학생이 입력한 값이므로 **학교에서 검증한 신원 정보가 아니다.**
- 과목명·학기명은 설문 분류용 레이블이며 실제 수강 자격 검증을 제공하지 않는다.
- `0005`부터 `0015`까지 건의·문의·설문 공개 방식, 알림, 결과 미확인, 강의, 학생 변경 내역과 확인 링크, 계정 미연결 예약을 순차적으로 추가했다.
- [0016](../migrations/versions/0016_suggestion_reply_audience.py)은 `suggestion_replies.audience`를 추가한다. 과거 값은 NULL로 남긴다. 비공개 건의의 확인 링크에는 `receipt`로 지정한 답변만 표시한다. 비공개 글의 메모나 답변이 있는 상태에서는 수신 범위를 잃는 역방향 이전을 차단한다. [이전 자료 처리와 적용 조건](anonymity.md)을 참고한다.
- [0017](../migrations/versions/0017_booking_event_detail.py)은 `booking_events.detail`을 500자에서 1,200자로 늘린다. 변경 전후 장소·시간과 입력한 사유를 함께 보존하기 위한 변경으로, 사용자 입력 한도는 유지한다. 기존에 잘린 문구는 복구할 수 없다. 500자를 초과하는 기록이 있으면 역방향 이전을 중단한다. SQLite의 테이블 재생성과 PostgreSQL의 테이블 잠금 영향을 통합 환경에서 확인한 뒤 반영한다.

## 새 마이그레이션 만들기

임시 개발 DB에만 연결한다. 이전용 환경변수 `DATABASE_URL_DIRECT`가 다른 DB를 가리키지 않도록 같은 연결을 명시한다.

```bash
export DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5433/classbridge_dev
export DATABASE_URL_DIRECT="$DATABASE_URL"
alembic revision --autogenerate -m "설명"
# 생성된 파일을 사람이 검토 (특히 drop/alter) → 테스트 → 커밋
alembic upgrade head
```

운영 데이터가 있는 상태에서 컬럼 삭제나 타입 변경 같은 **파괴적 마이그레이션**은 사용자 승인을 받는다. "새 컬럼 추가 → 코드 전환 → 이전 컬럼 제거"처럼 단계를 나눠 진행한다.

## DB 계정 (FastAPI 직접 접속 구조)

이 서비스는 Supabase Data API(PostgREST)를 **사용하지 않는다**. FastAPI가 PostgreSQL에 직접 접속한다. **스테이징은 Neon PostgreSQL로 전환**하며, RLS와 기본 DB 계정 권한은 실제 Neon 연결 계정의 소유권·최소 권한을 기준으로 확인해야 한다. 다음은 기존 Supabase 대비 보안 정책 설명을 유지한 것이다.

1. **자동 적용됨 (마이그레이션 `0002_lock_down_public_api`)**: 배포 시 `alembic upgrade head`가 다음을 실행한다. Neon에서 Supabase 역할이 없다면 RLS 활성화만 수행하며, 해당 DB 사용자는 테이블 소유자 권한을 검증해야 한다.
   - public의 모든 테이블에 RLS(행 수준 보안)를 켠다. 정책이 없어서 anon·authenticated는 아무 행도 못 본다. 앱은 테이블 소유자로 접속하므로 영향이 없다(FORCE 미사용).
   - anon·authenticated의 테이블·시퀀스·함수 권한을 회수하고, 앞으로 만들 객체의 기본 권한도 회수한다.
   - 이 두 역할이 없는 일반 PostgreSQL(로컬·CI)에서는 RLS만 켠다.
   - 검증: Supabase와 같은 역할·기본 권한을 흉내 낸 PostgreSQL 16에서 테스트 5개(`tests/postgres`)로 확인했다. 마이그레이션을 빼면 이 테스트들이 실패하는 것도 확인했다.
   - **새 테이블을 추가하는 마이그레이션은 RLS를 직접 켜야 한다.** 빠뜨리면 `test_every_public_table_has_rls`가 실패한다.
   - 추가로 Supabase 대시보드에서 Data API를 끄는 것은 선택이다. 위 조치만으로 REST 경로가 막힌다.
2. 앱 전용 계정은 DML 권한만 갖고, 마이그레이션 계정은 따로 분리한다(권장):
   ```sql
   CREATE ROLE classbridge_app LOGIN PASSWORD '...';
   GRANT USAGE ON SCHEMA public TO classbridge_app;
   GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO classbridge_app;
   GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO classbridge_app;
   ```
3. 연결 문자열에는 `sslmode=require`를 사용한다.

1번은 Supabase를 흉내 낸 환경에서 검증했지만, **실제 Supabase 프로젝트에서는 아직 확인하지 않았다.** 첫 배포 후 [deployment.md](deployment.md) 3장의 확인 쿼리를 실행해야 한다. 2번(앱 전용 계정 분리)은 선택 사항이며 아직 적용하지 않았다.
