"""Alembic migration. Models are the schema source; create_all keeps the migration aligned."""

# Import models so metadata is populated.
import app.models.entities  # noqa: F401
from alembic import op
from app.db.base import Base

revision = "001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
