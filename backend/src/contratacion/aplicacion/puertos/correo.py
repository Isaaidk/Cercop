"""Envío de correo transaccional (códigos de recuperación de contraseña)."""

from __future__ import annotations

from typing import Protocol


class EnviadorCorreo(Protocol):
    @property
    def activo(self) -> bool:
        """¿Hay un servicio de correo configurado?"""
        ...

    async def enviar(self, *, destino: str, asunto: str, texto: str, html: str = "") -> bool:
        """Devuelve True solo si el mensaje salió."""
        ...
