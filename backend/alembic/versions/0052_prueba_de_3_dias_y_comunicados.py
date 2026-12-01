"""Prueba de 3 días y comunicados del superadministrador.

- **Plazo «3d»**: la prueba gratuita y el primer plazo del catálogo pasan de 7 a 3 días. Se añade
  el código a la restricción de `acceso_vista.plazo_codigo`; «7d» se queda admitido porque hay
  concesiones antiguas con ese código y el historial no se reescribe.
- **Comunicados**: el superadministrador escribe un mensaje que sale como ventana emergente (con un
  solo botón «OK») a todas las empresas o a las que elija. No hay tabla nueva: cada comunicado es un
  `aviso` con `origen = 'comunicado'` para cada persona destinataria, así queda en la misma bandeja
  de avisos que ya existe, «OK» es marcarlo leído y el aviso por push sale solo con el worker de
  notificaciones que ya corre. `enviar_comunicado()` es `SECURITY DEFINER` porque escribe en varias
  empresas a la vez; solo la ejecuta el rol de la aplicación y el endpoint exige superadministrador.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLAZOS = ("3d", "7d", "30d", "3m", "6m", "1a")
PLAZOS_ANTES = ("7d", "30d", "3m", "6m", "1a")


def _restriccion(plazos: Sequence[str]) -> None:
    lista = ", ".join(f"'{p}'" for p in plazos)
    # La 0003 no le dio nombre propio: se quita cualquier CHECK sobre `plazo_codigo`, se llame como
    # se llame en cada base, para no dejar viva una restricción vieja que rechace «3d».
    op.execute(
        """
        DO $$
        DECLARE r record;
        BEGIN
            FOR r IN
                SELECT conname FROM pg_constraint
                WHERE conrelid = 'acceso_vista'::regclass AND contype = 'c'
                  AND pg_get_constraintdef(oid) LIKE '%plazo_codigo%'
            LOOP
                EXECUTE format('ALTER TABLE acceso_vista DROP CONSTRAINT %I', r.conname);
            END LOOP;
        END
        $$
        """
    )
    op.execute(
        "ALTER TABLE acceso_vista ADD CONSTRAINT acceso_vista_plazo_codigo_check "
        f"CHECK (plazo_codigo IN ({lista}))"
    )


def upgrade() -> None:
    _restriccion(PLAZOS)

    # Lo que pregunta el panel cada 20 s: los comunicados de una persona que aún no pulsó «OK».
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_aviso_comunicado_pendiente ON aviso (usuario_id) "
        "WHERE origen = 'comunicado' AND leido_en IS NULL"
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION enviar_comunicado(negocios uuid[], t text, d text)
            RETURNS integer
            LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
            AS $cuerpo$
                WITH nuevos AS (
                    INSERT INTO aviso (negocio_id, usuario_id, titulo, detalle, origen)
                    SELECT u.negocio_id, u.id, t, d, 'comunicado'
                    FROM usuario u
                    WHERE u.rol <> 'super_admin'
                      AND u.estado IN ('activo', 'pendiente')
                      AND (negocios IS NULL OR u.negocio_id = ANY(negocios))
                    RETURNING 1
                )
                SELECT count(*)::integer FROM nuevos
            $cuerpo$
        """
    )
    op.execute("REVOKE EXECUTE ON FUNCTION enviar_comunicado(uuid[], text, text) FROM PUBLIC")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'contratacion_app') THEN
                GRANT EXECUTE ON FUNCTION enviar_comunicado(uuid[], text, text)
                    TO contratacion_app;
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS enviar_comunicado(uuid[], text, text)")
    op.execute("DROP INDEX IF EXISTS ix_aviso_comunicado_pendiente")
    op.execute("UPDATE acceso_vista SET plazo_codigo = '7d' WHERE plazo_codigo = '3d'")
    _restriccion(PLAZOS_ANTES)
