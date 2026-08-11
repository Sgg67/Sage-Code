"""drop hashed_password from users

Revision ID: 126da2644424
Revises: c0bfdc66f4eb
Create Date: 2026-08-11 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '126da2644424'
down_revision: Union[str, Sequence[str], None] = 'c0bfdc66f4eb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Password auth is fully delegated to Firebase (see backend/firebase_auth.py);
    # this column was always written as NULL and never read anywhere.
    op.drop_column('users', 'hashed_password')


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column('users', sa.Column('hashed_password', sa.String(), nullable=True))
