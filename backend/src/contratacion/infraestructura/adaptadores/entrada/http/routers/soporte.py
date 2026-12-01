"""Soporte: conversación de cada empresa con el superadministrador, en vivo."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import BaseModel, Field

from contratacion.aplicacion.casos_uso.soporte import (
    LARGO_MAXIMO,
    LARGO_MAXIMO_TITULO,
    avisar_por_push,
    bandeja,
    confirmar_comunicado,
    conversacion_con_empresa,
    conversacion_de_mi_empresa,
    enviar_comunicado,
    escribir_a_soporte,
    esperar_cambios,
    marcar_escribiendo,
    responder_a_empresa,
    sin_leer,
)
from contratacion.dominio.serializacion import cuerpo_json
from contratacion.infraestructura.adaptadores.entrada.http.dependencias import ActorDep
from contratacion.infraestructura.adaptadores.entrada.http.limites import LimitePorUsuario
from contratacion.infraestructura.adaptadores.salida.bd.sesion import obtener_motor
from contratacion.infraestructura.adaptadores.salida.bd.soporte import RepositorioSoporte
from contratacion.infraestructura.adaptadores.salida.cache.cliente import obtener_cache
from contratacion.infraestructura.adaptadores.salida.push import EnviadorPush
from contratacion.infraestructura.config.ajustes import obtener_ajustes

router = APIRouter(prefix="/v1/soporte", tags=["Soporte"])


def repositorio_soporte() -> RepositorioSoporte:
    return RepositorioSoporte(obtener_motor())


@lru_cache(maxsize=1)
def _enviador() -> EnviadorPush:
    ajustes = obtener_ajustes()
    return EnviadorPush(clave_privada=ajustes.vapid_privada, contacto=ajustes.vapid_contacto)


SoporteDep = Annotated[RepositorioSoporte, Depends(repositorio_soporte)]

# Escribir es barato, pero un bucle o alguien insistiendo llenaría la bandeja: 40 por 10 minutos es
# muy por encima de una conversación normal. Leer y esperar se repiten solos mientras el chat está
# abierto: los topes dejan margen de sobra a eso y cortan un bucle desbocado.
_LIMITE_ESCRIBIR = Depends(LimitePorUsuario("soporte.escribir", 40, 600))
_LIMITE_LEER = Depends(LimitePorUsuario("soporte.leer", 120, 60))
_LIMITE_ESPERAR = Depends(LimitePorUsuario("soporte.esperar", 90, 60))
_LIMITE_TECLEO = Depends(LimitePorUsuario("soporte.escribiendo", 40, 60))


class Mensaje(BaseModel):
    texto: str = Field(min_length=1, max_length=LARGO_MAXIMO)


class Comunicado(BaseModel):
    titulo: str = Field(min_length=1, max_length=LARGO_MAXIMO_TITULO)
    texto: str = Field(min_length=1, max_length=LARGO_MAXIMO)
    # Vacío o ausente: todas las empresas. Con ids: solo esas.
    negocios: list[UUID] | None = Field(default=None, max_length=1000)


class Tecleo(BaseModel):
    negocio_id: UUID | None = None


@router.get("/sin-leer", summary="Mensajes nuevos para la insignia del menú")
async def contar_sin_leer(
    actor: ActorDep, repositorio: SoporteDep, _: None = _LIMITE_LEER
) -> dict[str, Any]:
    return await sin_leer(actor, repositorio=repositorio)


@router.get("/esperar", summary="Espera hasta que haya algo nuevo en la conversación (en vivo)")
async def esperar(
    actor: ActorDep,
    version: Annotated[str, Query(max_length=80)] = "",
    escribiendo: bool = False,
    negocio_id: UUID | None = None,
    _: None = _LIMITE_ESPERAR,
) -> dict[str, Any]:
    return await esperar_cambios(
        actor,
        cache=obtener_cache(),
        version=version,
        escribiendo=escribiendo,
        negocio_id=negocio_id,
    )


@router.post("/escribiendo", status_code=204, summary="Avisar «escribiendo…» a la otra parte")
async def escribiendo(cuerpo: Tecleo, actor: ActorDep, _: None = _LIMITE_TECLEO) -> None:
    await marcar_escribiendo(actor, cache=obtener_cache(), negocio_id=cuerpo.negocio_id)


@router.get("/mensajes", summary="La conversación de mi empresa con CercoApp")
async def mis_mensajes(
    actor: ActorDep, repositorio: SoporteDep, _: None = _LIMITE_LEER
) -> dict[str, Any]:
    return cuerpo_json(
        await conversacion_de_mi_empresa(actor, repositorio=repositorio, cache=obtener_cache())
    )


@router.post("/mensajes", status_code=201, summary="Escribir a CercoApp")
async def escribir(
    cuerpo: Mensaje,
    actor: ActorDep,
    repositorio: SoporteDep,
    tareas: BackgroundTasks,
    _: None = _LIMITE_ESCRIBIR,
) -> dict[str, Any]:
    mensaje = await escribir_a_soporte(
        actor, repositorio=repositorio, texto=cuerpo.texto, cache=obtener_cache()
    )
    tareas.add_task(
        avisar_por_push,
        repositorio=repositorio,
        enviador=_enviador(),
        negocio_id=actor.negocio_id,
        de_plataforma=False,
        texto=mensaje["texto"],
    )
    return cuerpo_json(mensaje)


@router.get("/empresas", summary="Bandeja del superadministrador: una conversación por empresa")
async def ver_bandeja(
    actor: ActorDep, repositorio: SoporteDep, _: None = _LIMITE_LEER
) -> dict[str, Any]:
    return cuerpo_json(await bandeja(actor, repositorio=repositorio))


@router.get("/empresas/{negocio_id}", summary="Conversación con una empresa")
async def ver_conversacion(
    negocio_id: UUID, actor: ActorDep, repositorio: SoporteDep, _: None = _LIMITE_LEER
) -> dict[str, Any]:
    return cuerpo_json(
        await conversacion_con_empresa(
            actor, repositorio=repositorio, negocio_id=negocio_id, cache=obtener_cache()
        )
    )


@router.post("/empresas/{negocio_id}", status_code=201, summary="Responder a una empresa")
async def responder(
    negocio_id: UUID,
    cuerpo: Mensaje,
    actor: ActorDep,
    repositorio: SoporteDep,
    tareas: BackgroundTasks,
    _: None = _LIMITE_ESCRIBIR,
) -> dict[str, Any]:
    mensaje = await responder_a_empresa(
        actor,
        repositorio=repositorio,
        negocio_id=negocio_id,
        texto=cuerpo.texto,
        cache=obtener_cache(),
    )
    tareas.add_task(
        avisar_por_push,
        repositorio=repositorio,
        enviador=_enviador(),
        negocio_id=negocio_id,
        de_plataforma=True,
        texto=mensaje["texto"],
    )
    return cuerpo_json(mensaje)


@router.post("/comunicados", status_code=201, summary="Comunicado emergente para las empresas")
async def comunicar(
    cuerpo: Comunicado, actor: ActorDep, repositorio: SoporteDep, _: None = _LIMITE_ESCRIBIR
) -> dict[str, Any]:
    return await enviar_comunicado(
        actor,
        repositorio=repositorio,
        titulo=cuerpo.titulo,
        texto=cuerpo.texto,
        negocios=cuerpo.negocios or None,
    )


@router.post("/comunicados/{aviso_id}/ok", summary="Cerrar un comunicado con «OK»")
async def cerrar_comunicado(
    aviso_id: UUID, actor: ActorDep, repositorio: SoporteDep, _: None = _LIMITE_LEER
) -> dict[str, Any]:
    return await confirmar_comunicado(actor, repositorio=repositorio, aviso_id=aviso_id)
