"""Meses de experiencia del personal técnico.

Hasta aquí solo había años enteros, y hay personal con «3 meses» o «1 año y 2 meses». Se añade
`meses` (0 a 11) junto a `anios`: el tiempo es la suma de los dos.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE negocio_personal ADD COLUMN IF NOT EXISTS meses integer")
    op.execute(
        "ALTER TABLE negocio_personal ADD CONSTRAINT negocio_personal_meses "
        "CHECK (meses IS NULL OR meses BETWEEN 0 AND 11)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE negocio_personal DROP CONSTRAINT IF EXISTS negocio_personal_meses")
    op.execute("ALTER TABLE negocio_personal DROP COLUMN IF EXISTS meses")
