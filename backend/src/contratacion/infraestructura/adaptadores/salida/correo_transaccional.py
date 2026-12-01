"""Correo transaccional: Brevo por HTTP si está configurado; si no, SMTP; si no, nada.

Railway solo deja salir conexiones SMTP en el plan Pro: en los demás, el puerto 587 no responde y
el correo nunca sale. Por eso el camino principal es la API HTTP de Brevo (puerto 443).
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage

import httpx

from contratacion.infraestructura.config.ajustes import Ajustes

registro = logging.getLogger(__name__)

URL_BREVO = "https://api.brevo.com/v3/smtp/email"


def _dominio(correo: str) -> str:
    # Solo el dominio en el registro: el correo completo es un dato personal.
    return correo.rpartition("@")[2] or "?"


class CorreoTransaccional:
    def __init__(self, ajustes: Ajustes) -> None:
        self._ajustes = ajustes

    @property
    def activo(self) -> bool:
        a = self._ajustes
        return bool((a.brevo_clave and a.correo_remitente) or a.smtp_host)

    async def enviar(self, *, destino: str, asunto: str, texto: str, html: str = "") -> bool:
        a = self._ajustes
        if not destino:
            return False
        if a.brevo_clave and a.correo_remitente:
            return await self._brevo(destino, asunto, texto, html)
        if a.smtp_host:
            return await asyncio.to_thread(self._smtp, destino, asunto, texto, html)
        registro.warning("Correo sin configurar: no se envió el mensaje a %s", _dominio(destino))
        return False

    async def _brevo(self, destino: str, asunto: str, texto: str, html: str) -> bool:
        a = self._ajustes
        cuerpo = {
            "sender": {"email": a.correo_remitente, "name": a.correo_remitente_nombre},
            "to": [{"email": destino}],
            "subject": asunto,
            "textContent": texto,
            **({"htmlContent": html} if html else {}),
        }
        try:
            async with httpx.AsyncClient(timeout=15) as cliente:
                respuesta = await cliente.post(
                    URL_BREVO,
                    json=cuerpo,
                    headers={"api-key": a.brevo_clave, "accept": "application/json"},
                )
        except httpx.HTTPError:
            registro.exception("Brevo no respondió al enviar a %s", _dominio(destino))
            return False
        if respuesta.status_code >= 300:
            registro.error(
                "Brevo rechazó el correo a %s: %s %s",
                _dominio(destino),
                respuesta.status_code,
                respuesta.text[:300],
            )
            return False
        return True

    def _smtp(self, destino: str, asunto: str, texto: str, html: str) -> bool:
        a = self._ajustes
        mensaje = EmailMessage()
        mensaje["Subject"] = asunto
        mensaje["From"] = a.smtp_desde or a.smtp_usuario
        mensaje["To"] = destino
        mensaje.set_content(texto)
        if html:
            mensaje.add_alternative(html, subtype="html")
        try:
            with smtplib.SMTP(a.smtp_host, a.smtp_puerto, timeout=20) as cliente:
                cliente.starttls()
                if a.smtp_usuario:
                    cliente.login(a.smtp_usuario, a.smtp_clave)
                cliente.send_message(mensaje)
        except OSError:
            registro.exception("No se pudo enviar el correo a %s por SMTP", _dominio(destino))
            return False
        return True
