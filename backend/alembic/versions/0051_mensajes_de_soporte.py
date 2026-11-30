"""Mensajes de soporte: cada empresa conversa solo con el superadministrador.

- `mensaje_soporte` guarda la conversación de **una** empresa con la plataforma. Lleva `negocio_id`
  y RLS forzada como el resto: una empresa no puede leer ni escribir la conversación de otra, ni por
  un fallo de la aplicación.
- `de_plataforma` dice quién habla: `false` la empresa, `true` el superadministrador.
- `leido_en` es cuándo lo leyó **el otro lado**: lo que escribe la empresa se marca al abrirlo el
  superadministrador, y al revés.
- `bandeja_soporte()` es la lista de conversaciones para el superadministrador: una fila por
  empresa con el último mensaje y cuántos le faltan por leer. Es `SECURITY DEFINER` porque mira a
  todas las empresas a la vez; solo el rol de la aplicación puede ejecutarla, y el endpoint que la
  usa exige superadministrador.
- `suscripciones_push_de_plataforma()`: a quién avisar con una notificación cuando escribe una
  empresa. Para leer o responder una conversación concreta no hace falta: se
  entra con el contexto de esa empresa.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0051"
down_revision: str | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONTEXTO = "NULLIF(current_setting('app.negocio_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS mensaje_soporte (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            negocio_id uuid NOT NULL REFERENCES negocio(id) ON DELETE CASCADE,
            usuario_id uuid REFERENCES usuario(id) ON DELETE SET NULL,
            de_plataforma boolean NOT NULL,
            texto text NOT NULL,
            creado_en timestamptz NOT NULL DEFAULT now(),
            leido_en timestamptz,
            CONSTRAINT mensaje_soporte_largo CHECK (length(btrim(texto)) BETWEEN 1 AND 4000)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_mensaje_soporte_negocio "
        "ON mensaje_soporte (negocio_id, creado_en DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_mensaje_soporte_sin_leer "
        "ON mensaje_soporte (negocio_id, de_plataforma) WHERE leido_en IS NULL"
    )
    op.execute("ALTER TABLE mensaje_soporte ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE mensaje_soporte FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY aislamiento_mensaje_soporte ON mensaje_soporte
            USING (negocio_id = {CONTEXTO})
            WITH CHECK (negocio_id = {CONTEXTO})
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION bandeja_soporte()
            RETURNS TABLE (
                id_negocio            uuid,
                nombre_empresa        text,
                ruc_empresa           text,
                ultimo_texto          text,
                ultimo_en             timestamptz,
                ultimo_de_plataforma  boolean,
                sin_leer              integer,
                total                 integer
            )
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
            AS $cuerpo$
                SELECT n.id,
                       coalesce(nullif(btrim(n.razon_social), ''), n.nombre),
                       n.ruc,
                       ultimo.texto,
                       ultimo.creado_en,
                       ultimo.de_plataforma,
                       (SELECT count(*)::integer FROM mensaje_soporte m
                         WHERE m.negocio_id = n.id AND NOT m.de_plataforma
                           AND m.leido_en IS NULL),
                       (SELECT count(*)::integer FROM mensaje_soporte m
                         WHERE m.negocio_id = n.id)
                FROM negocio n
                JOIN LATERAL (
                    SELECT m.texto, m.creado_en, m.de_plataforma
                    FROM mensaje_soporte m
                    WHERE m.negocio_id = n.id
                    ORDER BY m.creado_en DESC
                    LIMIT 1
                ) ultimo ON true
                ORDER BY ultimo.creado_en DESC
            $cuerpo$
        """
    )
    # Navegadores con notificaciones de los superadministradores, para avisarles de un mensaje de
    # una empresa. Sus suscripciones son de la empresa de la plataforma, no de la que escribe, así
    # que hace falta saltar RLS; solo devuelve lo necesario para enviar el aviso.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION suscripciones_push_de_plataforma()
            RETURNS TABLE (endpoint text, p256dh text, auth text)
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
            AS $cuerpo$
                SELECT s.endpoint, s.p256dh, s.auth
                FROM suscripcion_push s
                JOIN usuario u ON u.id = s.usuario_id
                WHERE u.rol = 'super_admin' AND u.estado = 'activo'
            $cuerpo$
        """
    )
    op.execute("REVOKE EXECUTE ON FUNCTION suscripciones_push_de_plataforma() FROM PUBLIC")
    op.execute("REVOKE EXECUTE ON FUNCTION bandeja_soporte() FROM PUBLIC")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'contratacion_app') THEN
                GRANT EXECUTE ON FUNCTION bandeja_soporte() TO contratacion_app;
                GRANT EXECUTE ON FUNCTION suscripciones_push_de_plataforma()
                    TO contratacion_app;
                GRANT SELECT, INSERT, UPDATE, DELETE ON mensaje_soporte TO contratacion_app;
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS suscripciones_push_de_plataforma()")
    op.execute("DROP FUNCTION IF EXISTS bandeja_soporte()")
    op.execute("DROP TABLE IF EXISTS mensaje_soporte")
