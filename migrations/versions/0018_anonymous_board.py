"""Add an opt-in namespace for new anonymous posts. Never republish older posts."""
import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    for name, kind in (
        ("board_number", sa.String(8)), ("title", sa.String(100)),
        ("pin_hash", sa.String(64)), ("pin_failures", sa.Integer()),
        ("locked_until", sa.DateTime(timezone=True)), ("revision", sa.Integer()),
        ("withdrawn", sa.Boolean()),
    ):
        op.add_column("suggestions", sa.Column(name, kind, nullable=True))
    op.create_index("ix_suggestions_board_number", "suggestions", ["board_number"], unique=True)


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("LOCK TABLE suggestions IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT 1 FROM suggestions WHERE board_number IS NOT NULL LIMIT 1")):
        raise RuntimeError("새 건의의 비밀번호와 공개 범위를 보호하기 위해 이전 버전으로 되돌릴 수 없습니다.")
    op.drop_index("ix_suggestions_board_number", table_name="suggestions")
    for field in ("board_number", "title", "pin_hash", "pin_failures", "locked_until", "revision", "withdrawn"):
        op.drop_column("suggestions", field)
