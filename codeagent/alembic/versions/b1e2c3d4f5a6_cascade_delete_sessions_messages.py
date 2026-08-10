"""cascade delete sessions/messages when their owner is deleted

Revision ID: b1e2c3d4f5a6
Revises: adc351f52d80
Create Date: 2026-08-10 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b1e2c3d4f5a6'
down_revision: Union[str, Sequence[str], None] = 'adc351f52d80'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint('sessions_user_fkey', 'sessions', type_='foreignkey')
    op.create_foreign_key(
        'sessions_user_fkey', 'sessions', 'users', ['user'], ['id'], ondelete='CASCADE'
    )
    op.drop_constraint('messages_session_id_fkey', 'messages', type_='foreignkey')
    op.create_foreign_key(
        'messages_session_id_fkey', 'messages', 'sessions', ['session_id'], ['id'], ondelete='CASCADE'
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('messages_session_id_fkey', 'messages', type_='foreignkey')
    op.create_foreign_key(
        'messages_session_id_fkey', 'messages', 'sessions', ['session_id'], ['id']
    )
    op.drop_constraint('sessions_user_fkey', 'sessions', type_='foreignkey')
    op.create_foreign_key(
        'sessions_user_fkey', 'sessions', 'users', ['user'], ['id']
    )
