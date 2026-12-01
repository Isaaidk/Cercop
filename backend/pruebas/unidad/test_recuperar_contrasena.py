"""Recuperar la contraseña con un código por correo."""

import asyncio
import re
from types import SimpleNamespace
from uuid import uuid4

import pytest

from contratacion.aplicacion.casos_uso import recuperar_contrasena as rc
from contratacion.dominio.errores import DatoInvalido, ServicioNoDisponible

SECRETO = "s" * 40
CLAVE_BUENA = "Una-Clave-Nueva-2026!"


class CacheMemoria:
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
        self.datos[clave] = str(int(self.datos.get(clave, 0)) + 1)
        return int(self.datos[clave])


class Correo:
    activo = True

    def __init__(self):
        self.enviados = []

    async def enviar(self, *, destino, asunto, texto, html=""):
        self.enviados.append({"destino": destino, "asunto": asunto, "texto": texto})
        return True

    def codigo(self):
        return re.search(r"\b(\d{6})\b", self.enviados[-1]["texto"]).group(1)


class Cuentas:
    def __init__(self, estado="activo"):
        self.cuenta = SimpleNamespace(
            usuario_id=uuid4(),
            negocio_id=uuid4(),
            email="ana@empresa.ec",
            nombre="Ana",
            estado=estado,
        )
        self.huella = None
        self.desbloqueada = False
        self.auditadas = []

    async def resolver(self, email):
        if email == self.cuenta.email:
            return self.cuenta.usuario_id, self.cuenta.negocio_id
        return None

    async def obtener(self, *, negocio_id, usuario_id):
        return self.cuenta if usuario_id == self.cuenta.usuario_id else None

    async def fijar_contrasena_propia(self, *, negocio_id, usuario_id, huella):
        self.huella = huella

    async def registrar_acceso_correcto(self, *, negocio_id, usuario_id, momento):
        self.desbloqueada = True

    async def auditar(self, **datos):
        self.auditadas.append(datos["accion"])


class Sesiones:
    def __init__(self):
        self.revocadas = 0

    async def revocar_todas(self, **_):
        self.revocadas += 1
        return 2


class Contrasenas:
    def hash(self, texto):
        return f"h:{texto}"


def _correr(c):
    return asyncio.run(c)


def _pedir(cuentas, cache, correo, email="ana@empresa.ec"):
    return _correr(
        rc.pedir_codigo(email, cuentas=cuentas, cache=cache, correo=correo, secreto=SECRETO)
    )


def _restablecer(cuentas, cache, codigo, clave=CLAVE_BUENA, sesiones=None):
    return _correr(
        rc.restablecer(
            "  ANA@empresa.ec ",
            codigo,
            clave,
            cuentas=cuentas,
            sesiones=sesiones or Sesiones(),
            contrasenas=Contrasenas(),
            cache=cache,
            secreto=SECRETO,
        )
    )


def test_el_codigo_llega_y_cambia_la_contrasena_una_sola_vez():
    cuentas, cache, correo, sesiones = Cuentas(), CacheMemoria(), Correo(), Sesiones()
    assert _pedir(cuentas, cache, correo)
    codigo = correo.codigo()
    assert codigo not in "".join(cache.datos.values())  # nunca en claro
    _restablecer(cuentas, cache, codigo, sesiones=sesiones)
    assert cuentas.huella == f"h:{CLAVE_BUENA}"
    assert cuentas.desbloqueada and sesiones.revocadas == 1
    with pytest.raises(DatoInvalido):
        _restablecer(cuentas, cache, codigo)


def test_correo_desconocido_o_cuenta_inactiva_no_envia_nada():
    cache, correo = CacheMemoria(), Correo()
    assert not _pedir(Cuentas(), cache, correo, email="otro@x.ec")
    assert not _pedir(Cuentas(estado="inactivo"), CacheMemoria(), correo)
    assert correo.enviados == []


def test_no_se_mandan_dos_codigos_seguidos():
    cuentas, cache, correo = Cuentas(), CacheMemoria(), Correo()
    assert _pedir(cuentas, cache, correo)
    assert not _pedir(cuentas, cache, correo)
    assert len(correo.enviados) == 1


def test_cinco_fallos_anulan_el_codigo():
    cuentas, cache, correo = Cuentas(), CacheMemoria(), Correo()
    _pedir(cuentas, cache, correo)
    bueno = correo.codigo()
    malo = "000000" if bueno != "000000" else "111111"
    for _ in range(rc.INTENTOS_MAXIMOS - 1):
        with pytest.raises(DatoInvalido, match="no es correcto"):
            _restablecer(cuentas, cache, malo)
    with pytest.raises(DatoInvalido, match="Demasiados"):
        _restablecer(cuentas, cache, malo)
    with pytest.raises(DatoInvalido):
        _restablecer(cuentas, cache, bueno)
    assert cuentas.huella is None


def test_contrasena_debil_no_gasta_el_codigo():
    cuentas, cache, correo = Cuentas(), CacheMemoria(), Correo()
    _pedir(cuentas, cache, correo)
    codigo = correo.codigo()
    with pytest.raises(DatoInvalido):
        _restablecer(cuentas, cache, codigo, clave="123")
    _restablecer(cuentas, cache, codigo)
    assert cuentas.huella == f"h:{CLAVE_BUENA}"


def test_sin_correo_configurado_se_avisa():
    correo = Correo()
    correo.activo = False
    with pytest.raises(ServicioNoDisponible):
        rc.comprobar_servicio(cache=CacheMemoria(), correo=correo)
