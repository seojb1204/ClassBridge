"""Record explicit reply recipients without inferring intent from old private notes."""
import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    # No data rewrite. Old public replies remain public. Unlabelled private text
    # was written under an "internal memo" label and stays staff-only.
    op.add_column("suggestion_replies", sa.Column("audience", sa.String(12), nullable=True))


def downgrade():
    # Older code would serve every private note to the receipt holder, including
    # notes in the trash if restored. Never discard this distinction silently.
    if op.get_bind().scalar(sa.text(
        "SELECT 1 FROM suggestion_replies r JOIN suggestions s ON s.id = r.suggestion_id "
        "WHERE NOT s.is_public LIMIT 1"
    )):
        raise RuntimeError("비공개 건의 기록의 전달 범위를 보호하기 위해 다운그레이드를 중단합니다.")
    op.drop_column("suggestion_replies", "audience")
