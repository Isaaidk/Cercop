"""Puerto de los mensajes de soporte (implementado en `salida/bd/soporte.py`)."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID


class RepositorioSoporte(Protocol):
    async def mensajes(self, *, negocio_id: UUID, limite: int = 300) -> list[dict[str, Any]]: ...

    async def enviar(
        self, *, negocio_id: UUID, usuario_id: UUID, de_plataforma: bool, texto: str
    ) -> dict[str, Any]: ...

    async def marcar_leidos(self, *, negocio_id: UUID, lector_es_plataforma: bool) -> int:
        """Devuelve cuántos mensajes pasaron a leídos."""
        ...

    async def sin_leer_de_empresa(self, *, negocio_id: UUID) -> int: ...

    async def bandeja(self) -> list[dict[str, Any]]: ...

    async def nombre_empresa(self, *, negocio_id: UUID) -> str | None: ...

    async def suscripciones_de_empresa(self, *, negocio_id: UUID) -> list[dict[str, Any]]: ...

    async def suscripciones_de_plataforma(self) -> list[dict[str, Any]]: ...

    async def comunicados_pendientes(
        self, *, negocio_id: UUID, usuario_id: UUID
    ) -> list[dict[str, Any]]:
        """Comunicados de la plataforma a esta persona que todavía no cerró con «OK»."""
        ...

    async def confirmar_comunicado(
        self, *, negocio_id: UUID, usuario_id: UUID, aviso_id: UUID
    ) -> bool: ...

    async def enviar_comunicado(
        self, *, negocios: list[UUID] | None, titulo: str, texto: str
    ) -> int:
        """Crea el comunicado para cada persona de esas empresas (todas si es `None`)."""
        ...
