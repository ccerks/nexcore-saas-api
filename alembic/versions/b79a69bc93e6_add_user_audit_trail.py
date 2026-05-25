"""Add user audit trail

Revision ID: b79a69bc93e6
Revises: 0734ee93074f
Create Date: 2026-05-25 05:47:59.704407

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.engine.reflection import Inspector

# revision identifiers, used by Alembic.
revision: str = 'b79a69bc93e6'
down_revision: Union[str, None] = '0734ee93074f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = Inspector.from_engine(conn)
    
    # Se a tabela users não existir, significa que o banco começou do zero e o create_all() já a criou 
    # (ou vai criar), então não precisamos fazer nada para não quebrar.
    if not inspector.has_table('users', schema='public'):
        return
        
    columns = [c['name'] for c in inspector.get_columns('users', schema='public')]
    
    # Drop old foreign key if it exists
    constraints = inspector.get_foreign_keys('users', schema='public')
    if any(c['name'] == 'users_tenant_id_fkey' for c in constraints):
        op.drop_constraint('users_tenant_id_fkey', 'users', type_='foreignkey', schema='public')

    if 'updated_at' not in columns:
        op.add_column('users', sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True), schema='public')
    if 'created_by' not in columns:
        op.add_column('users', sa.Column('created_by', UUID(as_uuid=True), nullable=True), schema='public')
    if 'updated_by' not in columns:
        op.add_column('users', sa.Column('updated_by', UUID(as_uuid=True), nullable=True), schema='public')

    # Re-add tenant_id foreign key with public schema explicit
    if not any(c['name'] == 'users_tenant_id_fkey' for c in constraints):
        op.create_foreign_key('users_tenant_id_fkey', 'users', 'tenants', ['tenant_id'], ['id'], source_schema='public', referent_schema='public', ondelete='CASCADE')
    
    # Add new foreign keys
    if not any(c['name'] == 'users_created_by_fkey' for c in constraints):
        op.create_foreign_key('users_created_by_fkey', 'users', 'users', ['created_by'], ['id'], source_schema='public', referent_schema='public', ondelete='SET NULL')
    if not any(c['name'] == 'users_updated_by_fkey' for c in constraints):
        op.create_foreign_key('users_updated_by_fkey', 'users', 'users', ['updated_by'], ['id'], source_schema='public', referent_schema='public', ondelete='SET NULL')


def downgrade() -> None:
    pass
