"""Soporte: cada empresa conversa solo con el superadministrador, y él con todas por separado.

Reglas:
- Una persona de empresa solo ve y escribe en la conversación de **su** empresa: el `negocio_id`
  sale del actor (token), nunca de la petición.
- El superadministrador no tiene conversación propia: ve la bandeja de todas las empresas y abre o
  responde la de una concreta por su id.
- Abrir una conversación marca como leído lo que escribió el otro lado.

En vivo, como un chat de mensajería
-----------------------------------
Cada conversación tiene una **versión** en Redis que sube con cada mensaje y con cada «leído». El
panel deja abierta una petición (`esperar_cambios`) que vuelve en cuanto la versión cambia o la otra
parte empieza a escribir —o a los ~25 s si no pasa nada—, y entonces pide los mensajes. Así el
mensaje aparece al instante sin que cada pantalla abierta pregunte a la base de datos cada pocos
segundos: la espera solo lee una clave pequeña de Redis.

Sin Redis (desarrollo) la espera vuelve a los pocos segundos y el panel relee: funciona igual, solo
que con unos segundos de retraso.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Protocol
from uuid import UUID

from contratacion.aplicacion.actor import Actor
from contratacion.aplicacion.puertos.cache import Cache
from contratacion.aplicacion.puertos.soporte import RepositorioSoporte
from contratacion.dominio.errores import DatoInvalido, SinPermiso
from contratacion.dominio.roles import es_de_plataforma

registro = logging.getLogger(__name__)

LARGO_MAXIMO = 4000
ESPERA_MAXIMA_SEG = 25.0
PAUSA_ENTRE_LECTURAS_SEG = 0.8
ESPERA_SIN_CACHE_SEG = 4.0
ESCRIBIENDO_TTL_SEG = 6

_VERSION = "soporte:v:{}"
_VERSION_BANDEJA = "soporte:v:bandeja"
_ESCRIBE = "soporte:esc:{}:{}"  # negocio, lado: «e» empresa, «p» plataforma


def limpiar_texto(texto: str) -> str:
    limpio = (texto or "").strip()
    if not limpio:
        raise DatoInvalido("Escribe un mensaje.")
    if len(limpio) > LARGO_MAXIMO:
        raise DatoInvalido(f"El mensaje no puede pasar de {LARGO_MAXIMO} caracteres.")
    return limpio


def _exigir_empresa(actor: Actor) -> None:
    if es_de_plataforma(actor.rol):
        raise SinPermiso("Como superadministrador, responde desde «Mensajes de empresas».")


def _exigir_plataforma(actor: Actor) -> None:
    if not es_de_plataforma(actor.rol):
        raise SinPermiso("Solo el superadministrador ve los mensajes de las empresas.")


# --- Señales en vivo ------------------------------------------------------------------------------


async def _subir_version(cache: Cache | None, negocio_id: UUID, *, bandeja: bool) -> None:
    """Avisa a quien espera que la conversación cambió. Si Redis falla, solo se pierde rapidez."""
    if cache is None or not cache.habilitada:
        return
    try:
        await cache.incrementar(_VERSION.format(negocio_id))
        if bandeja:
            await cache.incrementar(_VERSION_BANDEJA)
    except Exception as error:  # noqa: BLE001 - el mensaje ya está guardado
        registro.warning("Soporte: no se pudo avisar el cambio: %s", error)


async def _leer(cache: Cache, clave: str) -> str:
    try:
        return await cache.obtener(clave) or "0"
    except Exception:  # noqa: BLE001
        return "0"


async def _firma(cache: Cache, negocio_id: UUID | None, *, plataforma: bool) -> str:
    partes = []
    if negocio_id is not None:
        partes.append(await _leer(cache, _VERSION.format(negocio_id)))
    if plataforma:
        partes.append(await _leer(cache, _VERSION_BANDEJA))
    return ".".join(partes) or "0"


async def _escribe_el_otro(cache: Cache, negocio_id: UUID | None, *, plataforma: bool) -> bool:
    if negocio_id is None:
        return False
    lado = "e" if plataforma else "p"
    return (await _leer(cache, _ESCRIBE.format(negocio_id, lado))) != "0"


async def esperar_cambios(
    actor: Actor,
    *,
    cache: Cache | None,
    version: str,
    escribiendo: bool,
    negocio_id: UUID | None = None,
    espera_seg: float = ESPERA_MAXIMA_SEG,
) -> dict[str, Any]:
    """Vuelve cuando hay algo nuevo en la conversación (o en la bandeja) o se acaba la espera.

    `version` y `escribiendo` es lo último que sabe el panel; la respuesta trae lo nuevo y
    `cambio` dice si hay que volver a pedir los mensajes.
    """
    plataforma = es_de_plataforma(actor.rol)
    if not plataforma:
        negocio_id = actor.negocio_id
    if cache is None or not cache.habilitada:
        await asyncio.sleep(ESPERA_SIN_CACHE_SEG)
        return {"version": str(time.time()), "cambio": True, "escribiendo": False}

    limite = time.monotonic() + max(1.0, min(espera_seg, ESPERA_MAXIMA_SEG))
    while True:
        firma = await _firma(cache, negocio_id, plataforma=plataforma)
        escribe = await _escribe_el_otro(cache, negocio_id, plataforma=plataforma)
        if firma != version or escribe != escribiendo or time.monotonic() >= limite:
            return {"version": firma, "cambio": firma != version, "escribiendo": escribe}
        await asyncio.sleep(PAUSA_ENTRE_LECTURAS_SEG)


async def marcar_escribiendo(
    actor: Actor, *, cache: Cache | None, negocio_id: UUID | None = None
) -> None:
    """«Escribiendo…»: dura unos segundos; el panel lo repite mientras se sigue tecleando."""
    if es_de_plataforma(actor.rol):
        if negocio_id is None:
            raise DatoInvalido("Falta la empresa.")
        lado = "p"
    else:
        negocio_id, lado = actor.negocio_id, "e"
    if cache is None or not cache.habilitada:
        return
    try:
        await cache.guardar(_ESCRIBE.format(negocio_id, lado), "1", ESCRIBIENDO_TTL_SEG)
    except Exception:  # noqa: BLE001 - es un adorno: si falla, no pasa nada
        return


async def _dejar_de_escribir(cache: Cache | None, negocio_id: UUID, lado: str) -> None:
    if cache is None or not cache.habilitada:
        return
    try:
        await cache.eliminar(_ESCRIBE.format(negocio_id, lado))
    except Exception:  # noqa: BLE001
        return


# --- Lado de la empresa ---------------------------------------------------------------------------


async def conversacion_de_mi_empresa(
    actor: Actor, *, repositorio: RepositorioSoporte, cache: Cache | None = None
) -> dict[str, Any]:
    _exigir_empresa(actor)
    leidos = await repositorio.marcar_leidos(
        negocio_id=actor.negocio_id, lector_es_plataforma=False
    )
    if leidos:
        # Para que el superadministrador vea el ✓✓ en vivo.
        await _subir_version(cache, actor.negocio_id, bandeja=False)
    return {"mensajes": await repositorio.mensajes(negocio_id=actor.negocio_id)}


async def escribir_a_soporte(
    actor: Actor, *, repositorio: RepositorioSoporte, texto: str, cache: Cache | None = None
) -> dict[str, Any]:
    _exigir_empresa(actor)
    mensaje = await repositorio.enviar(
        negocio_id=actor.negocio_id,
        usuario_id=actor.usuario_id,
        de_plataforma=False,
        texto=limpiar_texto(texto),
    )
    await _dejar_de_escribir(cache, actor.negocio_id, "e")
    await _subir_version(cache, actor.negocio_id, bandeja=True)
    return mensaje


async def sin_leer(actor: Actor, *, repositorio: RepositorioSoporte) -> dict[str, Any]:
    """Para la insignia del menú: respuestas nuevas (empresa) o mensajes nuevos (plataforma)."""
    if es_de_plataforma(actor.rol):
        bandeja_actual = await repositorio.bandeja()
        return {"sin_leer": sum(fila["sin_leer"] for fila in bandeja_actual)}
    # Los comunicados pendientes viajan en la misma pregunta que ya hace el panel cada 20 s: así las
    # ventanas emergentes no cuestan una petición más.
    return {
        "sin_leer": await repositorio.sin_leer_de_empresa(negocio_id=actor.negocio_id),
        "comunicados": await repositorio.comunicados_pendientes(
            negocio_id=actor.negocio_id, usuario_id=actor.usuario_id
        ),
    }


# --- Lado del superadministrador ------------------------------------------------------------------


async def bandeja(actor: Actor, *, repositorio: RepositorioSoporte) -> dict[str, Any]:
    _exigir_plataforma(actor)
    return {"conversaciones": await repositorio.bandeja()}


async def conversacion_con_empresa(
    actor: Actor,
    *,
    repositorio: RepositorioSoporte,
    negocio_id: UUID,
    cache: Cache | None = None,
) -> dict[str, Any]:
    _exigir_plataforma(actor)
    leidos = await repositorio.marcar_leidos(negocio_id=negocio_id, lector_es_plataforma=True)
    if leidos:
        await _subir_version(cache, negocio_id, bandeja=True)
    return {"mensajes": await repositorio.mensajes(negocio_id=negocio_id)}


async def responder_a_empresa(
    actor: Actor,
    *,
    repositorio: RepositorioSoporte,
    negocio_id: UUID,
    texto: str,
    cache: Cache | None = None,
) -> dict[str, Any]:
    _exigir_plataforma(actor)
    mensaje = await repositorio.enviar(
        negocio_id=negocio_id,
        usuario_id=actor.usuario_id,
        de_plataforma=True,
        texto=limpiar_texto(texto),
    )
    await _dejar_de_escribir(cache, negocio_id, "p")
    await _subir_version(cache, negocio_id, bandeja=True)
    return mensaje


# --- Notificación push al otro lado ---------------------------------------------------------------


class Enviador(Protocol):
    @property
    def activo(self) -> bool: ...
    async def enviar(self, suscripcion: dict[str, Any], carga: dict[str, Any]) -> Any: ...


def _corto(texto: str, maximo: int = 140) -> str:
    limpio = " ".join(str(texto or "").split())
    return limpio if len(limpio) <= maximo else limpio[: maximo - 1].rstrip() + "…"


async def avisar_por_push(
    *,
    repositorio: RepositorioSoporte,
    enviador: Enviador,
    negocio_id: UUID,
    de_plataforma: bool,
    texto: str,
) -> int:
    """Notificación del sistema para quien recibe el mensaje. Se corre después de responder.

    - Mensaje de una empresa: les llega a los superadministradores.
    - Respuesta de la plataforma: les llega a las personas de esa empresa con notificaciones.
    Devuelve cuántas se enviaron. Un fallo aquí nunca afecta al mensaje, que ya está guardado.
    """
    if not enviador.activo:
        return 0
    try:
        if de_plataforma:
            suscripciones = await repositorio.suscripciones_de_empresa(negocio_id=negocio_id)
            carga = {
                "titulo": "CercoApp te respondió",
                "cuerpo": _corto(texto),
                "url": "/#soporte",
                "tag": "cercoapp-chat",
                "tipo": "chat",
            }
        else:
            suscripciones = await repositorio.suscripciones_de_plataforma()
            empresa = await repositorio.nombre_empresa(negocio_id=negocio_id)
            carga = {
                "titulo": f"Mensaje de {_corto(empresa or 'una empresa', 60)}",
                "cuerpo": _corto(texto),
                "url": "/#mensajes",
                "tag": f"cercoapp-chat-{negocio_id}",
                "tipo": "chat",
            }
        enviadas = 0
        for suscripcion in suscripciones:
            resultado = await enviador.enviar(suscripcion, carga)
            enviadas += 1 if getattr(resultado, "ok", False) else 0
        return enviadas
    except Exception as error:  # noqa: BLE001 - la notificación es un extra
        registro.warning("Soporte: no se pudo enviar la notificación: %s", error)
        return 0


# --- Comunicados: ventanas emergentes del superadministrador ---------------------------------

LARGO_MAXIMO_TITULO = 120


async def enviar_comunicado(
    actor: Actor,
    *,
    repositorio: RepositorioSoporte,
    titulo: str,
    texto: str,
    negocios: list[UUID] | None,
) -> dict[str, Any]:
    """Manda un comunicado a todas las empresas (`negocios=None`) o solo a las elegidas.

    Cada persona lo ve una vez como ventana emergente con «OK» y queda en su bandeja de avisos.
    """
    _exigir_plataforma(actor)
    titulo_limpio = " ".join((titulo or "").split())
    if not titulo_limpio:
        raise DatoInvalido("Escribe un título para el comunicado.")
    if len(titulo_limpio) > LARGO_MAXIMO_TITULO:
        raise DatoInvalido(f"El título no puede pasar de {LARGO_MAXIMO_TITULO} caracteres.")
    cuerpo = limpiar_texto(texto)
    if negocios is not None:
        negocios = list(dict.fromkeys(negocios))
        if not negocios:
            raise DatoInvalido("Elige al menos una empresa.")
    personas = await repositorio.enviar_comunicado(
        negocios=negocios, titulo=titulo_limpio, texto=cuerpo
    )
    registro.info(
        "Comunicado enviado: %s personas, %s",
        personas,
        "todas las empresas" if negocios is None else f"{len(negocios)} empresas",
    )
    return {"personas": personas}


async def confirmar_comunicado(
    actor: Actor, *, repositorio: RepositorioSoporte, aviso_id: UUID
) -> dict[str, bool]:
    """La persona pulsó «OK»: deja de salir como ventana y queda leído en la bandeja."""
    ok = await repositorio.confirmar_comunicado(
        negocio_id=actor.negocio_id, usuario_id=actor.usuario_id, aviso_id=aviso_id
    )
    return {"ok": ok}
