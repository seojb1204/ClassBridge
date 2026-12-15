"""Keep accepted move reasons together with both locations and timestamps."""
import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def _resize(before, after):
    # No other table has an FK to this event table. SQLite copies IDs and indexes
    # with batch mode. PostgreSQL widens the column in place.
    with op.batch_alter_table("booking_events") as batch:
        batch.alter_column("detail", existing_type=sa.String(before), type_=sa.String(after),
                           existing_nullable=False)


def upgrade():
    _resize(500, 1200)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Prevent a longer event from arriving between the guard and ALTER TYPE.
        bind.exec_driver_sql("LOCK TABLE booking_events IN ACCESS EXCLUSIVE MODE")
    if bind.scalar(sa.text("SELECT 1 FROM booking_events WHERE length(detail) > 500 LIMIT 1")):
        raise RuntimeError("예약 변경 이력 손실을 막기 위해 다운그레이드를 중단합니다.")
    _resize(1200, 500)
