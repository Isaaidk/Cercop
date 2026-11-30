"""Soporte: cada empresa habla solo con el superadministrador, con su propio `negocio_id`."""

import asyncio
from uuid import uuid4

import pytest

from contratacion.aplicacion.actor import Actor
from contratacion.aplicacion.casos_uso import soporte
from contratacion.dominio.errores import DatoInvalido, SinPermiso


class RepoFalso:
    def __init__(self):
        self.enviados = []
        self.leidos = []

    async def enviar(self, **datos):
        self.enviados.append(datos)
        return datos

    async def mensajes(self, *, negocio_id):
        return [m for m in self.enviados if m["negocio_id"] == negocio_id]

    async def marcar_leidos(self, **datos):
        self.leidos.append(datos)

    async def sin_leer_de_empresa(self, *, negocio_id):
        return 0

    async def bandeja(self):
        return [{"sin_leer": 2}, {"sin_leer": 3}]


def _correr(corrutina):
    return asyncio.run(corrutina)


def test_la_empresa_escribe_siempre_en_su_propia_conversacion():
    repo = RepoFalso()
    actor = Actor(uuid4(), uuid4(), "consultor")
    _correr(soporte.escribir_a_soporte(actor, repositorio=repo, texto="  Hola  "))
    assert repo.enviados == [
        {
            "negocio_id": actor.negocio_id,
            "usuario_id": actor.usuario_id,
            "de_plataforma": False,
            "texto": "Hola",
        }
    ]


def test_solo_el_super_admin_ve_la_bandeja_y_responde():
    repo = RepoFalso()
    empresa = Actor(uuid4(), uuid4(), "admin_negocio")
    with pytest.raises(SinPermiso):
        _correr(soporte.bandeja(empresa, repositorio=repo))
    with pytest.raises(SinPermiso):
        _correr(
            soporte.responder_a_empresa(empresa, repositorio=repo, negocio_id=uuid4(), texto="x")
        )
    with pytest.raises(SinPermiso):
        _correr(soporte.conversacion_con_empresa(empresa, repositorio=repo, negocio_id=uuid4()))


def test_super_admin_responde_a_la_empresa_elegida_y_marca_leido():
    repo = RepoFalso()
    jefe = Actor(uuid4(), uuid4(), "super_admin")
    destino = uuid4()
    _correr(soporte.responder_a_empresa(jefe, repositorio=repo, negocio_id=destino, texto="Hola"))
    assert repo.enviados[0]["negocio_id"] == destino
    assert repo.enviados[0]["de_plataforma"] is True
    _correr(soporte.conversacion_con_empresa(jefe, repositorio=repo, negocio_id=destino))
    assert repo.leidos == [{"negocio_id": destino, "lector_es_plataforma": True}]
    assert _correr(soporte.sin_leer(jefe, repositorio=repo)) == {"sin_leer": 5}


def test_mensaje_vacio_o_largo():
    with pytest.raises(DatoInvalido):
        soporte.limpiar_texto("   ")
    with pytest.raises(DatoInvalido):
        soporte.limpiar_texto("x" * (soporte.LARGO_MAXIMO + 1))
