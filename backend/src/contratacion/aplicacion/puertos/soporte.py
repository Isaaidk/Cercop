"""Puerto de los mensajes de soporte (implementado en `salida/bd/soporte.py`)."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID


class RepositorioSoporte(Protocol):
    async def mensajes(self, *, negocio_id: UUID, limite: int = 300) -> list[dict[str, Any]]: ...

    async def enviar(
        self, *, negocio_id: UUID, usuario_id: UUID, de_plataforma: bool, texto: str
    ) -> dict[str, Any]: ...

    async def marcar_leidos(self, *, negocio_id: UUID, lector_es_plataforma: bool) -> None: ...

    async def sin_leer_de_empresa(self, *, negocio_id: UUID) -> int: ...

    async def bandeja(self) -> list[dict[str, Any]]: ...
