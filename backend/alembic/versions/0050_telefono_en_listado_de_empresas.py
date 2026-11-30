"""Teléfono de cada empresa en el listado del superadministrador.

El panel de plataforma ya recibía `negocio.telefono`, pero muchas empresas lo dejan vacío y ponen el
número solo en sus contactos (representante legal, comercial, técnico) del «Perfil y RUP». Para que
el superadministrador pueda llamarlas, `listar_negocios()` devuelve el teléfono de la empresa y, si
no tiene, el del contacto principal (primero el marcado como principal, luego el representante
legal).

Misma firma y mismas columnas: `CREATE OR REPLACE` conserva el dueño y los permisos que dejó 0043
(solo el rol de la aplicación puede ejecutarla). El endpoint que la usa exige superadministrador.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _funcion(telefono: str) -> str:
    return f"""
    CREATE OR REPLACE FUNCTION listar_negocios()
        RETURNS TABLE (
            id_negocio          uuid,
            nombre_empresa      text,
            ruc_empresa         text,
            estado_empresa      text,
            plan_empresa        text,
            limite_cuentas      integer,
            correo_contacto     text,
            telefono_contacto   text,
            direccion_empresa   text,
            ciudad_empresa      text,
            creada_en           timestamptz,
            cuentas             integer,
            cuentas_activas     integer
        )
        LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
        AS $cuerpo$
            SELECT n.id,
                   n.nombre,
                   n.ruc,
                   n.estado,
                   n.plan,
                   n.limite_usuarios,
                   n.email_contacto,
                   {telefono},
                   n.direccion,
                   n.ciudad,
                   n.creado_en,
                   count(u.id)::integer,
                   count(u.id) FILTER (WHERE u.estado = 'activo')::integer
            FROM negocio n
            LEFT JOIN usuario u ON u.negocio_id = n.id
            GROUP BY n.id
            ORDER BY n.creado_en DESC
        $cuerpo$;
    """


_CON_CONTACTOS = """coalesce(
                       nullif(btrim(n.telefono), ''),
                       (SELECT btrim(c.telefono)
                          FROM negocio_contacto c
                         WHERE c.negocio_id = n.id
                           AND nullif(btrim(c.telefono), '') IS NOT NULL
                         ORDER BY c.principal DESC,
                                  (c.tipo = 'representante_legal') DESC
                         LIMIT 1)
                   )"""


def upgrade() -> None:
    op.execute(_funcion(_CON_CONTACTOS))


def downgrade() -> None:
    op.execute(_funcion("n.telefono"))
