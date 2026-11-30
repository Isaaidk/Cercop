"""Soporte: conversación de cada empresa con el superadministrador."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from contratacion.aplicacion.casos_uso.soporte import (
    LARGO_MAXIMO,
    bandeja,
    conversacion_con_empresa,
    conversacion_de_mi_empresa,
    escribir_a_soporte,
    responder_a_empresa,
    sin_leer,
)
from contratacion.dominio.serializacion import cuerpo_json
from contratacion.infraestructura.adaptadores.entrada.http.dependencias import ActorDep
from contratacion.infraestructura.adaptadores.entrada.http.limites import LimitePorUsuario
from contratacion.infraestructura.adaptadores.salida.bd.sesion import obtener_motor
from contratacion.infraestructura.adaptadores.salida.bd.soporte import RepositorioSoporte

router = APIRouter(prefix="/v1/soporte", tags=["Soporte"])


def repositorio_soporte() -> RepositorioSoporte:
    return RepositorioSoporte(obtener_motor())


SoporteDep = Annotated[RepositorioSoporte, Depends(repositorio_soporte)]

# Escribir es barato, pero un bucle o alguien insistiendo llenaría la bandeja: 20 por 10 minutos es
# muy por encima de una conversación normal. Leer se consulta cada pocos segundos con la pantalla
# abierta: 120 por minuto.
_LIMITE_ESCRIBIR = Depends(LimitePorUsuario("soporte.escribir", 20, 600))
_LIMITE_LEER = Depends(LimitePorUsuario("soporte.leer", 120, 60))


class Mensaje(BaseModel):
    texto: str = Field(min_length=1, max_length=LARGO_MAXIMO)


@router.get("/sin-leer", summary="Mensajes nuevos para la insignia del menú")
async def contar_sin_leer(
    actor: ActorDep, repositorio: SoporteDep, _: None = _LIMITE_LEER
) -> dict[str, Any]:
    return await sin_leer(actor, repositorio=repositorio)


@router.get("/mensajes", summary="La conversación de mi empresa con CercoApp")
async def mis_mensajes(
    actor: ActorDep, repositorio: SoporteDep, _: None = _LIMITE_LEER
) -> dict[str, Any]:
    return cuerpo_json(await conversacion_de_mi_empresa(actor, repositorio=repositorio))


@router.post("/mensajes", status_code=201, summary="Escribir a CercoApp")
async def escribir(
    cuerpo: Mensaje, actor: ActorDep, repositorio: SoporteDep, _: None = _LIMITE_ESCRIBIR
) -> dict[str, Any]:
    return cuerpo_json(await escribir_a_soporte(actor, repositorio=repositorio, texto=cuerpo.texto))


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
        await conversacion_con_empresa(actor, repositorio=repositorio, negocio_id=negocio_id)
    )


@router.post("/empresas/{negocio_id}", status_code=201, summary="Responder a una empresa")
async def responder(
    negocio_id: UUID,
    cuerpo: Mensaje,
    actor: ActorDep,
    repositorio: SoporteDep,
    _: None = _LIMITE_ESCRIBIR,
) -> dict[str, Any]:
    return cuerpo_json(
        await responder_a_empresa(
            actor, repositorio=repositorio, negocio_id=negocio_id, texto=cuerpo.texto
        )
    )
