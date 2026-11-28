"""add revoked_at, revoked_reason, family_id and family_created_at to refresh_tokens

Revision ID: 7d3f9a1c2b44
Revises: 5f56e42a1362
Create Date: 2026-11-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '7d3f9a1c2b44'
down_revision: Union[str, Sequence[str], None] = '5f56e42a1362'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    op.add_column(
        'refresh_tokens',
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        'refresh_tokens',
        sa.Column('revoked_reason', sa.String(length=255), nullable=True),
    )

    # family_id добавляем в три шага: nullable -> заполнить старые строки ->
    # NOT NULL. Одним ALTER на непустой таблице так нельзя: Postgres не знает,
    # что положить в существующие строки.
    op.add_column(
        'refresh_tokens',
        sa.Column('family_id', sa.UUID(), nullable=True),
    )
    # gen_random_uuid() вызывается для каждой строки отдельно, поэтому старые
    # токены получат разные family_id. Это и нужно: каждый старый токен
    # становится отдельной цепочкой.
    op.execute(
        "UPDATE refresh_tokens SET family_id = gen_random_uuid() "
        "WHERE family_id IS NULL"
    )
    op.alter_column('refresh_tokens', 'family_id', nullable=False)
    # Семья — это одна строка (текущая голова). Уникальный индекс не даёт
    # случайно создать вторую голову для той же сессии.
    op.create_index(
        op.f('ix_refresh_tokens_family_id'),
        'refresh_tokens',
        ['family_id'],
        unique=True,
    )

    # family_created_at — момент начала семьи. При ротации он не меняется,
    # поэтому обычный DEFAULT now() и запрет на NULL: старые строки получат
    # время миграции, новые — время вставки.
    op.add_column(
        'refresh_tokens',
        sa.Column(
            'family_created_at',
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Убрать поля аудита отзыва сессии, family_id и family_created_at."""
    op.drop_column('refresh_tokens', 'family_created_at')
    op.drop_index(
        op.f('ix_refresh_tokens_family_id'),
        table_name='refresh_tokens',
    )
    op.drop_column('refresh_tokens', 'family_id')
    op.drop_column('refresh_tokens', 'revoked_reason')
    op.drop_column('refresh_tokens', 'revoked_at')
