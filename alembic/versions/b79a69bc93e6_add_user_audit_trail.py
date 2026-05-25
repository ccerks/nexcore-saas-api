"""Add user audit trail

Revision ID: b79a69bc93e6
Revises: 0734ee93074f
Create Date: 2026-05-25 05:47:59.704407

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision: str = 'b79a69bc93e6'
down_revision: Union[str, None] = '0734ee93074f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop old foreign key if it exists
    op.drop_constraint('users_tenant_id_fkey', 'users', type_='foreignkey', schema='public')

    # Add audit columns
    op.add_column('users', sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True), schema='public')
    op.add_column('users', sa.Column('created_by', UUID(as_uuid=True), nullable=True), schema='public')
    op.add_column('users', sa.Column('updated_by', UUID(as_uuid=True), nullable=True), schema='public')

    # Re-add tenant_id foreign key with public schema explicit
    op.create_foreign_key('users_tenant_id_fkey', 'users', 'tenants', ['tenant_id'], ['id'], source_schema='public', referent_schema='public', ondelete='CASCADE')
    
    # Add new foreign keys
    op.create_foreign_key('users_created_by_fkey', 'users', 'users', ['created_by'], ['id'], source_schema='public', referent_schema='public', ondelete='SET NULL')
    op.create_foreign_key('users_updated_by_fkey', 'users', 'users', ['updated_by'], ['id'], source_schema='public', referent_schema='public', ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('users_updated_by_fkey', 'users', type_='foreignkey', schema='public')
    op.drop_constraint('users_created_by_fkey', 'users', type_='foreignkey', schema='public')
    op.drop_constraint('users_tenant_id_fkey', 'users', type_='foreignkey', schema='public')
    
    op.drop_column('users', 'updated_by', schema='public')
    op.drop_column('users', 'created_by', schema='public')
    op.drop_column('users', 'updated_at', schema='public')

    op.create_foreign_key('users_tenant_id_fkey', 'users', 'tenants', ['tenant_id'], ['id'], source_schema='public', referent_schema='public', ondelete='CASCADE')
