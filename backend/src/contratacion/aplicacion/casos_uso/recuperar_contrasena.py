"""Recuperar la contraseña con un código enviado por correo.

1. La persona escribe su correo y pide un código. La respuesta es **siempre la misma**, exista o no
   la cuenta: si cambiara, esta pantalla serviría para averiguar qué correos están registrados.
2. Si la cuenta existe y puede entrar, recibe un código de 6 cifras que vale 15 minutos.
3. Con el código y una contraseña nueva, la cambia. Se cierran todas sus sesiones y se le quita el
   bloqueo por intentos fallidos, si lo tenía.

El código vive solo en Redis, con caducidad, y nunca en claro: se guarda su HMAC con el secreto del
servidor. No hace falta tabla: un código que se pierde se vuelve a pedir. Cada código admite 5
intentos; al quinto fallo se anula y hay que pedir otro. Entre dos códigos al mismo correo pasa
como mínimo un minuto, para que nadie use esto para llenar el buzón de otra persona.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
from datetime import UTC, datetime
from uuid import UUID

from contratacion.aplicacion.puertos.cache import Cache
from contratacion.aplicacion.puertos.correo import EnviadorCorreo
from contratacion.aplicacion.puertos.cuentas import RepositorioCuentas
from contratacion.aplicacion.puertos.seguridad import ServicioContrasenas
from contratacion.aplicacion.puertos.usuarios import CierreDeSesiones
from contratacion.dominio.credenciales import validar_contrasena
from contratacion.dominio.errores import DatoInvalido, ServicioNoDisponible
from contratacion.dominio.sesiones import MotivoRevocacion

registro = logging.getLogger(__name__)

MINUTOS_VALIDEZ = 15
INTENTOS_MAXIMOS = 5
SEGUNDOS_ENTRE_CODIGOS = 60
ESTADOS_QUE_PUEDEN_RECUPERAR = frozenset({"activo", "pendiente"})

MENSAJE_ENVIADO = (
    "Si ese correo tiene una cuenta en CercoApp, te llegará un código de 6 cifras en unos "
    "minutos. Revisa también la carpeta de spam."
)
MENSAJE_CODIGO_INVALIDO = "El código no es correcto o ya venció. Pide uno nuevo."


def _normalizar(email: str) -> str:
    return (email or "").strip().lower()


def _clave(email: str, secreto: str) -> str:
    # El correo no aparece en claro en Redis: la clave es un HMAC suyo.
    resumen = hmac.new(secreto.encode(), _normalizar(email).encode(), hashlib.sha256)
    return f"recuperar:{resumen.hexdigest()[:40]}"


def _huella(codigo: str, email: str, secreto: str) -> str:
    mensaje = f"{_normalizar(email)}:{codigo.strip()}".encode()
    return hmac.new(secreto.encode(), mensaje, hashlib.sha256).hexdigest()


def comprobar_servicio(*, cache: Cache, correo: EnviadorCorreo) -> None:
    """Sin Redis o sin correo, se avisa en vez de prometer un código que no llegará."""
    if not correo.activo:
        raise ServicioNoDisponible(
            "La recuperación por correo todavía no está disponible. Escribe al administrador de "
            "tu empresa para que te ponga una contraseña temporal."
        )
    if not cache.habilitada:
        raise ServicioNoDisponible("No podemos enviar códigos ahora. Inténtalo en unos minutos.")


def _textos(codigo: str, nombre: str) -> tuple[str, str]:
    saludo = f"Hola {nombre}," if nombre else "Hola,"
    texto = (
        f"{saludo}\n\n"
        f"Tu código para restablecer la contraseña de CercoApp es: {codigo}\n\n"
        f"Vale {MINUTOS_VALIDEZ} minutos. Si no lo pediste tú, ignora este correo: tu contraseña "
        "sigue igual.\n\nCercoApp"
    )
    html = f"""<div style="font-family:Arial,sans-serif;max-width:480px;margin:auto;color:#131c33">
<h2 style="color:#0B2E4F;margin-bottom:4px">Restablecer tu contraseña</h2>
<p>{saludo}</p>
<p>Usa este código en CercoApp para elegir una contraseña nueva:</p>
<p style="font-size:32px;font-weight:700;letter-spacing:8px;background:#f0f5ff;border-radius:10px;
padding:16px;text-align:center;color:#1D6FB0">{codigo}</p>
<p style="color:#56617e;font-size:13px">Vale {MINUTOS_VALIDEZ} minutos. Si no lo pediste tú,
ignora este correo: tu contraseña sigue igual.</p>
<p style="color:#8a94ac;font-size:12px">CercoApp</p></div>"""
    return texto, html


async def pedir_codigo(
    email: str,
    *,
    cuentas: RepositorioCuentas,
    cache: Cache,
    correo: EnviadorCorreo,
    secreto: str,
) -> bool:
    """Envía el código si la cuenta existe. Devuelve si se envió (solo para el registro y pruebas).

    Quien llama responde siempre lo mismo (`MENSAJE_ENVIADO`), haya salido el correo o no.
    """
    direccion = _normalizar(email)
    if "@" not in direccion or len(direccion) > 320:
        return False
    clave = _clave(direccion, secreto)
    if await cache.obtener(f"{clave}:espera"):
        return False
    await cache.guardar(f"{clave}:espera", "1", SEGUNDOS_ENTRE_CODIGOS)

    referencia = await cuentas.resolver(direccion)
    if referencia is None:
        return False
    usuario_id, negocio_id = referencia
    cuenta = await cuentas.obtener(negocio_id=negocio_id, usuario_id=usuario_id)
    if cuenta is None or cuenta.estado not in ESTADOS_QUE_PUEDEN_RECUPERAR:
        return False

    codigo = f"{secrets.randbelow(1_000_000):06d}"
    await cache.eliminar(f"{clave}:intentos")
    await cache.guardar(
        clave,
        json.dumps(
            {"u": str(usuario_id), "n": str(negocio_id), "h": _huella(codigo, direccion, secreto)}
        ),
        MINUTOS_VALIDEZ * 60,
    )
    texto, html = _textos(codigo, (cuenta.nombre or "").strip())
    enviado = await correo.enviar(
        destino=cuenta.email,
        asunto=f"{codigo} es tu código para restablecer la contraseña de CercoApp",
        texto=texto,
        html=html,
    )
    await cuentas.auditar(
        accion="recuperacion_codigo",
        negocio_id=negocio_id,
        usuario_id=usuario_id,
        entidad="usuario",
        entidad_id=str(usuario_id),
        resultado="ok" if enviado else "error",
    )
    return enviado


async def restablecer(
    email: str,
    codigo: str,
    contrasena_nueva: str,
    *,
    cuentas: RepositorioCuentas,
    sesiones: CierreDeSesiones,
    contrasenas: ServicioContrasenas,
    cache: Cache,
    secreto: str,
    momento: datetime | None = None,
) -> dict[str, str]:
    """Cambia la contraseña si el código es bueno. Cierra todas las sesiones y quita el bloqueo."""
    direccion = _normalizar(email)
    clave = _clave(direccion, secreto)
    guardado = await cache.obtener(clave)
    if not guardado:
        raise DatoInvalido(MENSAJE_CODIGO_INVALIDO)

    datos = json.loads(guardado)
    limpio = "".join(c for c in (codigo or "") if c.isdigit())
    if not hmac.compare_digest(datos["h"], _huella(limpio, direccion, secreto)):
        intentos = await cache.incrementar(f"{clave}:intentos")
        if intentos == 1:
            await cache.guardar(f"{clave}:intentos", "1", MINUTOS_VALIDEZ * 60)
        if intentos >= INTENTOS_MAXIMOS:
            await cache.eliminar(clave)
            await cache.eliminar(f"{clave}:intentos")
            raise DatoInvalido("Demasiados intentos con este código. Pide uno nuevo.")
        quedan = INTENTOS_MAXIMOS - intentos
        raise DatoInvalido(
            f"El código no es correcto. Te {'queda' if quedan == 1 else 'quedan'} {quedan} "
            f"{'intento' if quedan == 1 else 'intentos'}."
        )

    usuario_id, negocio_id = UUID(datos["u"]), UUID(datos["n"])
    cuenta = await cuentas.obtener(negocio_id=negocio_id, usuario_id=usuario_id)
    if cuenta is None or cuenta.estado not in ESTADOS_QUE_PUEDEN_RECUPERAR:
        await cache.eliminar(clave)
        raise DatoInvalido(MENSAJE_CODIGO_INVALIDO)

    texto = contrasena_nueva or ""
    validar_contrasena(texto, email=cuenta.email)

    instante = momento or datetime.now(UTC)
    # El código se gasta antes de cambiar nada: no se puede usar dos veces.
    await cache.eliminar(clave)
    await cache.eliminar(f"{clave}:intentos")
    await cuentas.fijar_contrasena_propia(
        negocio_id=negocio_id, usuario_id=usuario_id, huella=contrasenas.hash(texto)
    )
    await cuentas.registrar_acceso_correcto(
        negocio_id=negocio_id, usuario_id=usuario_id, momento=instante
    )
    cerradas = await sesiones.revocar_todas(
        negocio_id=negocio_id,
        usuario_id=usuario_id,
        motivo=MotivoRevocacion.ADMIN,
        momento=instante,
    )
    await cuentas.auditar(
        accion="recuperacion_contrasena",
        negocio_id=negocio_id,
        usuario_id=usuario_id,
        entidad="usuario",
        entidad_id=str(usuario_id),
        resultado="ok",
        detalle={"sesiones_cerradas": cerradas},
    )
    registro.info("Contraseña restablecida por correo: usuario=%s", usuario_id)
    return {"mensaje": "Listo: tu contraseña cambió. Ya puedes iniciar sesión con la nueva."}
