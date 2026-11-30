"""Soporte: cada empresa conversa solo con el superadministrador, y él con todas por separado.

Reglas:
- Una persona de empresa solo ve y escribe en la conversación de **su** empresa: el `negocio_id`
  sale del actor (token), nunca de la petición.
- El superadministrador no tiene conversación propia: ve la bandeja de todas las empresas y abre o
  responde la de una concreta por su id.
- Abrir una conversación marca como leído lo que escribió el otro lado.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from contratacion.aplicacion.actor import Actor
from contratacion.dominio.errores import DatoInvalido, SinPermiso
from contratacion.dominio.roles import es_de_plataforma
from contratacion.infraestructura.adaptadores.salida.bd.soporte import RepositorioSoporte

LARGO_MAXIMO = 4000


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


# --- Lado de la empresa ---------------------------------------------------------------------------


async def conversacion_de_mi_empresa(
    actor: Actor, *, repositorio: RepositorioSoporte
) -> dict[str, Any]:
    _exigir_empresa(actor)
    await repositorio.marcar_leidos(negocio_id=actor.negocio_id, lector_es_plataforma=False)
    return {"mensajes": await repositorio.mensajes(negocio_id=actor.negocio_id)}


async def escribir_a_soporte(
    actor: Actor, *, repositorio: RepositorioSoporte, texto: str
) -> dict[str, Any]:
    _exigir_empresa(actor)
    return await repositorio.enviar(
        negocio_id=actor.negocio_id,
        usuario_id=actor.usuario_id,
        de_plataforma=False,
        texto=limpiar_texto(texto),
    )


async def sin_leer(actor: Actor, *, repositorio: RepositorioSoporte) -> dict[str, int]:
    """Para la insignia del menú: respuestas nuevas (empresa) o mensajes nuevos (plataforma)."""
    if es_de_plataforma(actor.rol):
        bandeja = await repositorio.bandeja()
        return {"sin_leer": sum(fila["sin_leer"] for fila in bandeja)}
    return {"sin_leer": await repositorio.sin_leer_de_empresa(negocio_id=actor.negocio_id)}


# --- Lado del superadministrador ------------------------------------------------------------------


async def bandeja(actor: Actor, *, repositorio: RepositorioSoporte) -> dict[str, Any]:
    _exigir_plataforma(actor)
    return {"conversaciones": await repositorio.bandeja()}


async def conversacion_con_empresa(
    actor: Actor, *, repositorio: RepositorioSoporte, negocio_id: UUID
) -> dict[str, Any]:
    _exigir_plataforma(actor)
    await repositorio.marcar_leidos(negocio_id=negocio_id, lector_es_plataforma=True)
    return {"mensajes": await repositorio.mensajes(negocio_id=negocio_id)}


async def responder_a_empresa(
    actor: Actor, *, repositorio: RepositorioSoporte, negocio_id: UUID, texto: str
) -> dict[str, Any]:
    _exigir_plataforma(actor)
    return await repositorio.enviar(
        negocio_id=negocio_id,
        usuario_id=actor.usuario_id,
        de_plataforma=True,
        texto=limpiar_texto(texto),
    )
