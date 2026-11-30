"""Factoría de la aplicación HTTP.

Concentra el armado del adaptador de entrada: middleware, enrutadores, traducción de errores y ciclo
de vida. No contiene reglas de negocio.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from contratacion.dominio.errores import (
    CambioDeContrasenaPendiente,
    ConsentimientoPendiente,
    DatoInvalido,
    EmpresaSuspendida,
    ErrorDominio,
    EstadoInvalido,
    NoEncontrado,
    ServicioNoDisponible,
    SesionRevocada,
    SinCreditos,
    SinPermiso,
    TokenCaducado,
)
from contratacion.infraestructura.adaptadores.entrada.http.proteccion import (
    LimiteDeCuerpo,
    crear_proteccion,
)
from contratacion.infraestructura.adaptadores.entrada.http.routers import (
    accesos,
    asistente,
    autenticacion,
    busqueda,
    cpc,
    documentos,
    ingestas,
    mercado,
    negocios,
    notificaciones,
    perfil,
    plantilla,
    plataforma,
    politicas,
    presencia,
    procesos,
    radar,
    salud,
    seguimiento,
    soporte,
    tdr,
    terminos,
    usuarios,
)

# El enrutador de registro se importa con otro nombre a propósito: este módulo tiene una variable
# `registro` que es el registro de sucesos, y `from ... import registro` la sobrescribiría con el
# módulo del enrutador. El resultado no sería un error de importación sino algo peor: las llamadas a
# `registro.info(...)` de este archivo dejarían de escribir en el registro, en silencio, y se
# convertirían en un acceso a un atributo de un módulo de rutas.
from contratacion.infraestructura.adaptadores.entrada.http.routers import (
    ia as ia_router,
)
from contratacion.infraestructura.adaptadores.entrada.http.routers import (
    registro as registro_router,
)
from contratacion.infraestructura.adaptadores.salida.bd.saturacion import es_saturacion
from contratacion.infraestructura.adaptadores.salida.bd.sesion import (
    calentar_pool,
    cerrar_bd,
    rol_de_bd,
    verificar_bd,
)
from contratacion.infraestructura.adaptadores.salida.cache.cliente import (
    cerrar_cache,
    verificar_cache,
)
from contratacion.infraestructura.adaptadores.salida.ia import cerrar_modelo
from contratacion.infraestructura.adaptadores.salida.presencia.fabrica import cerrar_presencia
from contratacion.infraestructura.config.ajustes import Ajustes, obtener_ajustes

TITULO = "API Contratación Pública — Plataforma Multi-Tenant"
VERSION = "0.3.0"

registro = logging.getLogger(__name__)

# Traducción de las reglas de negocio a códigos HTTP. El dominio no conoce HTTP, así que la decisión
# de «qué código corresponde a este error» vive aquí, en un solo sitio y a la vista.
CODIGOS_POR_ERROR: tuple[tuple[type[ErrorDominio], int], ...] = (
    # Los dos son 403, y el código del cuerpo es lo que los distingue: uno pide permiso al
    # administrador y el otro pide aceptar los términos. Sin esa distinción, la interfaz mostraría
    # el mismo mensaje para las dos cosas y mandaría al usuario a resolver el problema equivocado.
    (ConsentimientoPendiente, status.HTTP_403_FORBIDDEN),
    (CambioDeContrasenaPendiente, status.HTTP_403_FORBIDDEN),
    (SinPermiso, status.HTTP_403_FORBIDDEN),
    # 403 y no 401: la sesión es válida y la contraseña también; lo que está cerrado es la empresa.
    # Volver a entrar no arregla nada y el aviso lo dice, así que mandar un 401 solo serviría para
    # que el cliente intentara renovar y reintentar en un bucle.
    (EmpresaSuspendida, status.HTTP_403_FORBIDDEN),
    (SinCreditos, status.HTTP_402_PAYMENT_REQUIRED),
    (NoEncontrado, status.HTTP_404_NOT_FOUND),
    # Antes que `EstadoInvalido`, del que hereda: un servicio caído no es un conflicto con el estado
    # del recurso, es «reintenta en unos minutos», y eso es un 503.
    (ServicioNoDisponible, status.HTTP_503_SERVICE_UNAVAILABLE),
    (EstadoInvalido, status.HTTP_409_CONFLICT),
    (DatoInvalido, status.HTTP_422_UNPROCESSABLE_ENTITY),
    # 401 y no 403, aunque el mensaje sea el mismo que el de un token manipulado. Es la diferencia
    # entre «vuelve a entrar» y «renueva y sigue»: el panel solo reintenta ante un 401, así que con
    # el 403 la renovación silenciosa no llegaba a ejecutarse y una sesión de quince minutos acababa
    # en «no tienes permiso» sin que el usuario hubiera hecho nada.
    (TokenCaducado, status.HTTP_401_UNAUTHORIZED),
    # 401 y no 403: la sesión no está y hay que volver a entrar. El 401 además hace que el cliente
    # sepa que reintentar con el mismo token no sirve de nada.
    (SesionRevocada, status.HTTP_401_UNAUTHORIZED),
)


@asynccontextmanager
async def _ciclo_vida(app: FastAPI) -> AsyncIterator[None]:
    """Comprueba las dependencias al arrancar y libera recursos al apagar."""
    hay_bd = await verificar_bd()
    hay_cache = await verificar_cache()
    registro.info("Arranque: postgres=%s redis=%s", hay_bd, hay_cache)
    if hay_bd:
        registro.info("Pool de conexiones calentado: %s abiertas.", await calentar_pool())
        rol, salta_rls = await rol_de_bd()
        if salta_rls:
            registro.warning(
                "Rol de base %s: superusuario o BYPASSRLS. El aislamiento entre empresas depende "
                "solo de las consultas (docs/38 S-01).",
                rol,
            )
        else:
            registro.info("Rol de base %s: sin superusuario; RLS aplicado entre empresas.", rol)
    if not hay_bd:
        registro.warning("Postgres no responde; /listo devolverá 503 hasta que esté disponible.")
    elif not hay_cache:
        # Puede ser intencional (sin REDIS_URL) o una caída: en los dos casos el API sirve leyendo
        # de la base, y `/listo` lo informa como `degradado` sin sacar la instancia de la rotación.
        registro.warning("El caché no responde o no está configurado; se sirve sin caché.")
    yield
    await cerrar_modelo()
    await cerrar_presencia()
    await cerrar_cache()
    await cerrar_bd()


async def _manejador_de_dominio(peticion: Request, exc: Exception) -> JSONResponse:
    """Convierte un error de negocio en una respuesta HTTP.

    El mensaje del dominio se devuelve tal cual porque está escrito para que lo lea una persona: los
    errores de este sistema explican qué pasó y qué hacer, no exponen detalles internos.

    Se añade además el `codigo` del error. El mensaje es para mostrar y puede reescribirse; el
    código es para decidir, y hay casos en los que dos errores comparten el mismo estado HTTP.
    """
    codigo = status.HTTP_400_BAD_REQUEST
    for tipo, candidato in CODIGOS_POR_ERROR:
        if isinstance(exc, tipo):
            codigo = candidato
            break
    if type(exc) is SinPermiso:
        # Un permiso denegado es un suceso de seguridad, no un error más: va como aviso, con el
        # método y la ruta, para poder seguir a quien prueba puertas (auditoría, doc 38). Solo el
        # tipo exacto: los tokens caducados heredan de otros errores y son rutina.
        registro.warning("Permiso denegado en %s %s: %s", peticion.method, peticion.url.path, exc)
    else:
        registro.info("Error de dominio en %s: %s", peticion.url.path, exc)
    cuerpo: dict[str, Any] = {"detail": str(exc), "codigo": getattr(exc, "codigo", "error")}
    # El motivo de la revocación solo lo lleva `SesionRevocada`, y la interfaz lo necesita para
    # contar bien lo que pasó: no es lo mismo «cerraste la sesión» que «otra persona entró con tu
    # cuenta». Se añade cuando existe en vez de mandar siempre un campo nulo.
    motivo = getattr(exc, "motivo", None)
    if motivo:
        cuerpo["motivo"] = motivo
    # El encolador dice cuándo reintentar (`Saturado`): va en el cuerpo y en `Retry-After`.
    reintentar = getattr(exc, "reintentar_en", None)
    if reintentar:
        cuerpo["reintentar_en"] = reintentar
        return JSONResponse(
            status_code=codigo, content=cuerpo, headers={"Retry-After": str(reintentar)}
        )
    return JSONResponse(status_code=codigo, content=cuerpo)


# El mensaje que ve la persona cuando la base no da paso. Dice qué pasa y qué hacer, y no menciona
# ni el agrupador ni el conjunto de conexiones: eso es vocabulario de quien administra el sistema.
MENSAJE_BASE_SATURADA = (
    "La base de datos no tiene conexiones libres en este momento. "
    "Vuelve a intentarlo en unos segundos."
)


async def _manejador_de_base_de_datos(peticion: Request, exc: Exception) -> JSONResponse:
    """Separa «la base está saturada» de «el programa está roto».

    Sin este manejador, las dos cosas salían como un 500 y el panel las contaba igual: «La API
    respondió 500.», que no dice nada a quien lo lee y manda a buscar el fallo en el sitio
    equivocado. Pasó el 2026-10-06, con el agrupador de conexiones al tope: setenta y seis
    peticiones seguidas devolvieron 500 y todas eran el mismo «no hay conexiones».

    La saturación se responde **503**, que es lo que ya usa `/listo` para «estoy vivo, pero una
    dependencia no responde»: el panel lo enseña con el mensaje del cuerpo, y el mensaje explica que
    basta con volver a intentarlo.

    Cualquier otro fallo de base de datos **sí** es un defecto del programa, y ahí se mantiene el
    500. El cuerpo no lleva el texto de la excepción a propósito: un error de SQL trae la consulta y
    sus parámetros —es decir, datos de negocio— y eso no se enseña en una respuesta HTTP. La traza
    queda en el registro, que es donde se puede mirar.
    """
    if es_saturacion(exc):
        # `warning` y sin traza: es un hecho del entorno, no un defecto, y con veinte paneles
        # abiertos una traza por petición llenaría el registro de ruido que oculta lo demás.
        registro.warning("Base de datos saturada en %s (%s)", peticion.url.path, type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": MENSAJE_BASE_SATURADA, "codigo": "bd_saturada"},
        )

    registro.exception("Fallo de base de datos en %s", peticion.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": "No se pudo consultar los datos. El fallo quedó registrado.",
            "codigo": "error_bd",
        },
    )


def crear_app(ajustes: Ajustes | None = None) -> FastAPI:
    """Construye la aplicación. Acepta ajustes explícitos para facilitar las pruebas."""
    configuracion = ajustes or obtener_ajustes()

    # En producción no se publica el mapa de rutas: es un inventario listo para quien busca huecos.
    sin_docs = configuracion.es_produccion
    aplicacion = FastAPI(
        title=TITULO,
        version=VERSION,
        lifespan=_ciclo_vida,
        docs_url=None if sin_docs else "/docs",
        redoc_url=None if sin_docs else "/redoc",
        openapi_url=None if sin_docs else "/openapi.json",
    )
    aplicacion.state.ajustes = configuracion
    aplicacion.middleware("http")(
        crear_proteccion(produccion=configuracion.es_produccion, saltos=configuracion.proxy_saltos)
    )

    # Orígenes exactos desde configuración. Nunca comodín con credenciales (vulnerabilidad V1).
    aplicacion.add_middleware(
        CORSMiddleware,
        allow_origins=configuracion.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        # Sin esto, el navegador deja leer la respuesta pero **no** sus cabeceras, y las dos que
        # importan para la exportación son cabeceras: `Content-Disposition` trae el nombre del
        # archivo y `X-Contenido-Filas` cuántas contrataciones lleva. Con un origen distinto al de
        # la API —que es como se despliega— el panel descargaría un archivo llamado «descarga» y no
        # podría decir cuántas filas se llevó. Se listan una a una en lugar de usar `*` porque la
        # lista es la documentación de qué se expone.
        expose_headers=["Content-Disposition", "X-Contenido-Filas", "X-Firmante", "X-Firmas"],
    )
    # El último en añadirse es el primero en ejecutarse: el tope de cuerpo corta antes que nada,
    # incluso antes de que CORS o la protección lean la petición.
    aplicacion.add_middleware(
        LimiteDeCuerpo, maximo_bytes=configuracion.max_cuerpo_mb * 1024 * 1024
    )

    aplicacion.add_exception_handler(ErrorDominio, _manejador_de_dominio)
    aplicacion.add_exception_handler(SQLAlchemyError, _manejador_de_base_de_datos)

    aplicacion.include_router(salud.router)
    aplicacion.include_router(autenticacion.router)
    # El registro va antes que los demás y sin autenticación: es la puerta de entrada a todo lo
    # demás. No lleva la comprobación de consentimiento, porque aceptar los términos es justo lo que
    # se hace después de entrar por primera vez.
    aplicacion.include_router(registro_router.router)
    aplicacion.include_router(politicas.router)
    aplicacion.include_router(presencia.router)
    aplicacion.include_router(busqueda.router)
    aplicacion.include_router(plantilla.router)
    aplicacion.include_router(terminos.router)
    aplicacion.include_router(cpc.router)
    aplicacion.include_router(documentos.router)
    aplicacion.include_router(ia_router.router)
    aplicacion.include_router(perfil.router)
    aplicacion.include_router(radar.router)
    aplicacion.include_router(notificaciones.router)
    aplicacion.include_router(seguimiento.router)
    aplicacion.include_router(soporte.router)
    aplicacion.include_router(asistente.router)
    aplicacion.include_router(mercado.router)
    aplicacion.include_router(tdr.router)
    aplicacion.include_router(procesos.router)
    aplicacion.include_router(ingestas.router)
    aplicacion.include_router(accesos.router)
    aplicacion.include_router(usuarios.router)
    aplicacion.include_router(negocios.router)
    aplicacion.include_router(plataforma.router)
    return aplicacion
