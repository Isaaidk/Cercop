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
        return 1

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


class CacheFalsa:
    habilitada = True

    def __init__(self):
        self.datos = {}

    async def obtener(self, clave):
        return self.datos.get(clave)

    async def guardar(self, clave, valor, ttl_seg):
        self.datos[clave] = valor

    async def eliminar(self, clave):
        self.datos.pop(clave, None)

    async def incrementar(self, clave):
        self.datos[clave] = str(int(self.datos.get(clave) or 0) + 1)
        return int(self.datos[clave])


def test_la_espera_vuelve_en_cuanto_llega_un_mensaje():
    repo, cache = RepoFalso(), CacheFalsa()
    empresa = Actor(uuid4(), uuid4(), "consultor")

    async def escenario():
        inicial = await soporte.esperar_cambios(
            empresa, cache=cache, version="x", escribiendo=False, espera_seg=1
        )
        espera = asyncio.create_task(
            soporte.esperar_cambios(
                empresa, cache=cache, version=inicial["version"], escribiendo=False, espera_seg=10
            )
        )
        await asyncio.sleep(0.1)
        jefe = Actor(uuid4(), uuid4(), "super_admin")
        await soporte.responder_a_empresa(
            jefe, repositorio=repo, negocio_id=empresa.negocio_id, texto="Hola", cache=cache
        )
        return await asyncio.wait_for(espera, 3)

    resultado = _correr(escenario())
    assert resultado["cambio"] is True


def test_escribiendo_se_ve_del_otro_lado():
    cache = CacheFalsa()
    empresa = Actor(uuid4(), uuid4(), "consultor")
    jefe = Actor(uuid4(), uuid4(), "super_admin")
    _correr(soporte.marcar_escribiendo(empresa, cache=cache))
    visto = _correr(
        soporte.esperar_cambios(
            jefe,
            cache=cache,
            version="",
            escribiendo=False,
            negocio_id=empresa.negocio_id,
            espera_seg=1,
        )
    )
    assert visto["escribiendo"] is True
    # La propia empresa no se ve a sí misma escribiendo.
    propio = _correr(
        soporte.esperar_cambios(empresa, cache=cache, version="", escribiendo=False, espera_seg=1)
    )
    assert propio["escribiendo"] is False


def test_push_va_a_la_plataforma_cuando_escribe_la_empresa():
    class Repo(RepoFalso):
        async def suscripciones_de_plataforma(self):
            return [{"endpoint": "https://a"}]

        async def suscripciones_de_empresa(self, *, negocio_id):
            raise AssertionError("no debe avisar a la empresa de su propio mensaje")

        async def nombre_empresa(self, *, negocio_id):
            return "Ferretería Uno"

    class Enviador:
        activo = True

        def __init__(self):
            self.cargas = []

        async def enviar(self, suscripcion, carga):
            self.cargas.append(carga)

            class R:
                ok = True

            return R()

    enviador = Enviador()
    enviadas = _correr(
        soporte.avisar_por_push(
            repositorio=Repo(),
            enviador=enviador,
            negocio_id=uuid4(),
            de_plataforma=False,
            texto="Necesito ayuda",
        )
    )
    assert enviadas == 1
    assert enviador.cargas[0]["titulo"] == "Mensaje de Ferretería Uno"
    assert enviador.cargas[0]["url"] == "/#mensajes"


def test_una_empresa_suspendida_solo_conserva_el_chat_de_soporte():
    from types import SimpleNamespace

    from contratacion.infraestructura.adaptadores.entrada.http.dependencias import (
        _abierta_a_suspendidas,
    )

    def peticion(ruta):
        return SimpleNamespace(scope={"path": ruta})

    assert _abierta_a_suspendidas(peticion("/v1/soporte/mensajes"))
    assert _abierta_a_suspendidas(peticion("/v1/soporte/esperar"))
    for cerrada in ("/v1/registros", "/v1/documentos/generar", "/v1/soporte", "/v1/perfil"):
        assert not _abierta_a_suspendidas(peticion(cerrada)), cerrada


class RepoComunicados(RepoFalso):
    def __init__(self):
        super().__init__()
        self.comunicados = []
        self.confirmados = []

    async def enviar_comunicado(self, *, negocios, titulo, texto):
        self.comunicados.append({"negocios": negocios, "titulo": titulo, "texto": texto})
        return 7

    async def comunicados_pendientes(self, *, negocio_id, usuario_id):
        return [{"id": "c1", "titulo": "Hola", "texto": "Texto"}]

    async def confirmar_comunicado(self, *, negocio_id, usuario_id, aviso_id):
        self.confirmados.append((negocio_id, usuario_id, aviso_id))
        return True


def test_solo_el_super_admin_manda_comunicados():
    repo = RepoComunicados()
    empresa = Actor(uuid4(), uuid4(), "admin_negocio")
    with pytest.raises(SinPermiso):
        _correr(
            soporte.enviar_comunicado(
                empresa, repositorio=repo, titulo="x", texto="y", negocios=None
            )
        )
    assert repo.comunicados == []


def test_comunicado_a_todas_o_a_las_elegidas_sin_repetidas():
    repo = RepoComunicados()
    jefe = Actor(uuid4(), uuid4(), "super_admin")
    resultado = _correr(
        soporte.enviar_comunicado(
            jefe,
            repositorio=repo,
            titulo="  Mantenimiento   hoy ",
            texto=" Volvemos a las 8 ",
            negocios=None,
        )
    )
    assert resultado == {"personas": 7}
    assert repo.comunicados[0] == {
        "negocios": None,
        "titulo": "Mantenimiento hoy",
        "texto": "Volvemos a las 8",
    }
    una = uuid4()
    _correr(
        soporte.enviar_comunicado(
            jefe, repositorio=repo, titulo="T", texto="X", negocios=[una, una]
        )
    )
    assert repo.comunicados[1]["negocios"] == [una]
    with pytest.raises(DatoInvalido):
        _correr(
            soporte.enviar_comunicado(jefe, repositorio=repo, titulo=" ", texto="X", negocios=None)
        )
    with pytest.raises(DatoInvalido):
        _correr(
            soporte.enviar_comunicado(jefe, repositorio=repo, titulo="T", texto="X", negocios=[])
        )


def test_la_empresa_recibe_sus_comunicados_con_la_insignia_y_los_cierra():
    repo = RepoComunicados()
    actor = Actor(uuid4(), uuid4(), "consultor")
    respuesta = _correr(soporte.sin_leer(actor, repositorio=repo))
    assert respuesta["comunicados"][0]["titulo"] == "Hola"
    aviso = uuid4()
    assert _correr(soporte.confirmar_comunicado(actor, repositorio=repo, aviso_id=aviso)) == {
        "ok": True
    }
    assert repo.confirmados == [(actor.negocio_id, actor.usuario_id, aviso)]
