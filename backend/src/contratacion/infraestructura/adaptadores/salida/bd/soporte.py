"""Mensajes de soporte entre cada empresa y el superadministrador.

Toda lectura o escritura de una conversación entra con el contexto de **esa** empresa: la RLS de
`mensaje_soporte` garantiza que nunca se mezclen. La única consulta que mira a todas las empresas es
la bandeja del superadministrador, y va por la función `bandeja_soporte()` (migración 0051).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from contratacion.dominio.errores import NoEncontrado
from contratacion.infraestructura.adaptadores.salida.bd.contexto import (
    contexto_negocio,
    sin_contexto,
)

_MENSAJES = """
SELECT m.id, m.de_plataforma, m.texto, m.creado_en, m.leido_en,
       CASE WHEN m.de_plataforma THEN NULL
            ELSE coalesce(nullif(btrim(u.nombre), ''), u.email) END AS autor
FROM mensaje_soporte m
LEFT JOIN usuario u ON u.id = m.usuario_id
WHERE m.negocio_id = :negocio_id
ORDER BY m.creado_en DESC
LIMIT :limite
"""


class RepositorioSoporte:
    def __init__(self, motor: AsyncEngine) -> None:
        self._motor = motor

    async def mensajes(self, *, negocio_id: UUID, limite: int = 300) -> list[dict[str, Any]]:
        """Los últimos mensajes de la conversación, del más antiguo al más nuevo."""
        async with contexto_negocio(self._motor, negocio_id) as conexion:
            filas = (
                (
                    await conexion.execute(
                        text(_MENSAJES), {"negocio_id": negocio_id, "limite": limite}
                    )
                )
                .mappings()
                .all()
            )
        return [dict(fila) for fila in reversed(filas)]

    async def enviar(
        self, *, negocio_id: UUID, usuario_id: UUID, de_plataforma: bool, texto: str
    ) -> dict[str, Any]:
        try:
            return await self._insertar(negocio_id, usuario_id, de_plataforma, texto)
        except IntegrityError as error:
            # La empresa ya no existe (o nunca existió): la clave foránea lo rechaza.
            raise NoEncontrado("Esa empresa no existe.") from error

    async def _insertar(
        self, negocio_id: UUID, usuario_id: UUID, de_plataforma: bool, texto: str
    ) -> dict[str, Any]:
        async with contexto_negocio(self._motor, negocio_id) as conexion:
            fila = (
                (
                    await conexion.execute(
                        text(
                            """
                            INSERT INTO mensaje_soporte
                                (negocio_id, usuario_id, de_plataforma, texto)
                            VALUES (:negocio_id, :usuario_id, :de_plataforma, :texto)
                            RETURNING id, de_plataforma, texto, creado_en, leido_en
                            """
                        ),
                        {
                            "negocio_id": negocio_id,
                            "usuario_id": usuario_id,
                            "de_plataforma": de_plataforma,
                            "texto": texto,
                        },
                    )
                )
                .mappings()
                .one()
            )
        return dict(fila)

    async def marcar_leidos(self, *, negocio_id: UUID, lector_es_plataforma: bool) -> int:
        """Marca como leído lo que escribió **el otro lado**. Devuelve cuántos cambió."""
        async with contexto_negocio(self._motor, negocio_id) as conexion:
            resultado = await conexion.execute(
                text(
                    """
                    UPDATE mensaje_soporte SET leido_en = now()
                    WHERE negocio_id = :negocio_id AND leido_en IS NULL
                      AND de_plataforma = :del_otro
                    """
                ),
                {"negocio_id": negocio_id, "del_otro": not lector_es_plataforma},
            )
        return int(resultado.rowcount or 0)

    async def nombre_empresa(self, *, negocio_id: UUID) -> str | None:
        async with contexto_negocio(self._motor, negocio_id) as conexion:
            valor = await conexion.scalar(
                text(
                    "SELECT coalesce(nullif(btrim(razon_social), ''), nombre) "
                    "FROM negocio WHERE id = :negocio_id"
                ),
                {"negocio_id": negocio_id},
            )
        return str(valor) if valor else None

    async def suscripciones_de_empresa(self, *, negocio_id: UUID) -> list[dict[str, Any]]:
        """Los navegadores con notificaciones de las personas de esa empresa."""
        async with contexto_negocio(self._motor, negocio_id) as conexion:
            filas = (
                (
                    await conexion.execute(
                        text(
                            "SELECT endpoint, p256dh, auth FROM suscripcion_push "
                            "WHERE negocio_id = :negocio_id"
                        ),
                        {"negocio_id": negocio_id},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(fila) for fila in filas]

    async def suscripciones_de_plataforma(self) -> list[dict[str, Any]]:
        """Los navegadores con notificaciones de los superadministradores (función de 0051)."""
        async with sin_contexto(self._motor) as conexion:
            filas = (
                (await conexion.execute(text("SELECT * FROM suscripciones_push_de_plataforma()")))
                .mappings()
                .all()
            )
        return [dict(fila) for fila in filas]

    async def sin_leer_de_empresa(self, *, negocio_id: UUID) -> int:
        """Respuestas del superadministrador que la empresa aún no ha visto."""
        async with contexto_negocio(self._motor, negocio_id) as conexion:
            valor = await conexion.scalar(
                text(
                    "SELECT count(*) FROM mensaje_soporte "
                    "WHERE negocio_id = :negocio_id AND de_plataforma AND leido_en IS NULL"
                ),
                {"negocio_id": negocio_id},
            )
        return int(valor or 0)

    async def bandeja(self) -> list[dict[str, Any]]:
        """Una fila por empresa con conversación: último mensaje y cuántos faltan por leer."""
        async with sin_contexto(self._motor) as conexion:
            filas = (
                (await conexion.execute(text("SELECT * FROM bandeja_soporte()"))).mappings().all()
            )
        return [
            {
                "negocio_id": fila["id_negocio"],
                "empresa": fila["nombre_empresa"],
                "ruc": fila["ruc_empresa"],
                "ultimo_texto": fila["ultimo_texto"],
                "ultimo_en": fila["ultimo_en"],
                "ultimo_de_plataforma": fila["ultimo_de_plataforma"],
                "sin_leer": int(fila["sin_leer"]),
                "total": int(fila["total"]),
            }
            for fila in filas
        ]

    # --- Comunicados (ventanas emergentes del superadministrador) ---------------------------------

    async def comunicados_pendientes(
        self, *, negocio_id: UUID, usuario_id: UUID
    ) -> list[dict[str, Any]]:
        async with contexto_negocio(self._motor, negocio_id) as conexion:
            filas = (
                (
                    await conexion.execute(
                        text(
                            """
                            SELECT id, titulo, detalle AS texto, creado_en
                            FROM aviso
                            WHERE usuario_id = :usuario_id AND negocio_id = :negocio_id
                              AND origen = 'comunicado' AND leido_en IS NULL
                            ORDER BY creado_en
                            LIMIT 5
                            """
                        ),
                        {"negocio_id": negocio_id, "usuario_id": usuario_id},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(fila) for fila in filas]

    async def confirmar_comunicado(
        self, *, negocio_id: UUID, usuario_id: UUID, aviso_id: UUID
    ) -> bool:
        async with contexto_negocio(self._motor, negocio_id) as conexion:
            resultado = await conexion.execute(
                text(
                    """
                    UPDATE aviso
                    SET leido_en = now(), notificado_en = coalesce(notificado_en, now())
                    WHERE id = :id AND usuario_id = :usuario_id AND negocio_id = :negocio_id
                      AND origen = 'comunicado'
                    """
                ),
                {"id": aviso_id, "usuario_id": usuario_id, "negocio_id": negocio_id},
            )
        return bool(resultado.rowcount)

    async def enviar_comunicado(
        self, *, negocios: list[UUID] | None, titulo: str, texto: str
    ) -> int:
        async with sin_contexto(self._motor) as conexion:
            valor = await conexion.scalar(
                text("SELECT enviar_comunicado(CAST(:negocios AS uuid[]), :titulo, :texto)"),
                {"negocios": negocios, "titulo": titulo, "texto": texto},
            )
        return int(valor or 0)
