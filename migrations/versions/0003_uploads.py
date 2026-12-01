"""uploads: session uploads table, books.owner / books.uploaded, upload book id sequence"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UPLOAD_BOOK_ID_BASE = 1_000_000_000      # folio.contracts.UPLOAD_BOOK_ID_BASE, copied: migrations never import app code
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("books", sa.Column("owner", sa.String(32)))
    op.add_column("books", sa.Column("uploaded", sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_index("ix_books_owner", "books", ["owner"])
    op.create_table(
        "uploads",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("owner", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text),
        sa.Column("book_id", sa.Integer),
        sa.Column("title", sa.Text),
        sa.Column("author", sa.Text),
        sa.Column("bytes", sa.Integer),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
    )
    op.create_index("ix_uploads_owner", "uploads", ["owner"])
    op.create_index("ix_uploads_expires_at", "uploads", ["expires_at"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"CREATE SEQUENCE upload_book_id_seq START WITH {UPLOAD_BOOK_ID_BASE}")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP SEQUENCE IF EXISTS upload_book_id_seq")
    op.drop_table("uploads")
    op.drop_index("ix_books_owner", "books")
    op.drop_column("books", "uploaded")
    op.drop_column("books", "owner")
