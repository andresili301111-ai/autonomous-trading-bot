"""Create the durable engine schema, including the hosted runtime state row."""
from alembic import op

from autotrader.persistence.models import Base

revision = "0001_initial_engine_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    # The event/order/fill/position tables may predate this integration and
    # contain durable trading history. Never drop those shared tables on
    # rollback; this integration only owns the runtime-state table.
    op.drop_table("engine_runtime_state")
