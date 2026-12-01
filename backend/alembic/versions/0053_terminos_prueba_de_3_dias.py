"""Términos de uso con la prueba gratuita de 3 días (antes 7).

Una versión publicada no se reescribe: quien la aceptó tiene que poder ver exactamente lo que leyó.
Por eso se publica una versión **nueva** de `terminos_uso`, copia literal de la vigente con un solo
cambio —«7 días de acceso» pasa a «3 días de acceso»— y se marca como pendiente en todas las cuentas,
que la aceptan con un clic al entrar.

Se parte del texto que haya en la base (en producción, la versión 2; los textos LOPDP de la 0044
siguen sin publicar) en lugar de llevarlo copiado aquí, para no publicar por error otra redacción.
La próxima publicación de términos (la de la 0044, cuando tenga los datos del responsable) tiene que
usar el número siguiente al que deje esta migración.

Si la versión vigente ya no habla de 7 días, no se hace nada (idempotente).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIPO = "terminos_uso"
ANTES = "esta empieza con 7 días de acceso"
DESPUES = "esta empieza con 3 días de acceso"


def _normalizar(texto: str) -> str:
    """La misma normalización que el dominio aplica antes de la huella (copiada, ver la 0006)."""
    unificado = texto.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(linea.rstrip() for linea in unificado.strip().split("\n"))


def _huella(texto: str) -> str:
    return hashlib.sha256(_normalizar(texto).encode("utf-8")).hexdigest()


def upgrade() -> None:
    conexion = op.get_bind()
    vigente = conexion.execute(
        sa.text(
            "SELECT version, texto FROM politica_version WHERE tipo = :tipo "
            "ORDER BY version DESC LIMIT 1"
        ),
        {"tipo": TIPO},
    ).first()
    if vigente is None or ANTES not in vigente.texto:
        print("0053: los términos vigentes no dicen «7 días»; no se publica nada.")
        return

    nueva = int(vigente.version) + 1
    texto = vigente.texto.replace(ANTES, DESPUES)
    conexion.execute(
        sa.text(
            """
            INSERT INTO politica_version (tipo, version, texto, hash, vigente_desde)
            VALUES (:tipo, :version, :texto, :hash, now())
            """
        ),
        {"tipo": TIPO, "version": nueva, "texto": texto, "hash": _huella(texto)},
    )
    conexion.execute(
        sa.text(
            """
            UPDATE usuario
            SET debe_aceptar_politica_version = :version
            WHERE debe_aceptar_politica_version IS NULL
               OR debe_aceptar_politica_version < :version
            """
        ),
        {"version": nueva},
    )
    print(f"0053: publicados los términos v{nueva} (prueba de 3 días).")


def downgrade() -> None:
    """Retira la versión publicada aquí, salvo que alguien ya la haya aceptado."""
    conexion = op.get_bind()
    fila = conexion.execute(
        sa.text(
            "SELECT version, texto FROM politica_version WHERE tipo = :tipo "
            "ORDER BY version DESC LIMIT 1"
        ),
        {"tipo": TIPO},
    ).first()
    if fila is None or DESPUES not in fila.texto:
        return
    aceptaciones = conexion.execute(
        sa.text(
            "SELECT count(*) FROM consentimiento WHERE tipo = :tipo AND version_texto = :version"
        ),
        {"tipo": TIPO, "version": str(fila.version)},
    ).scalar_one()
    if aceptaciones:
        raise RuntimeError(
            f"Hay {aceptaciones} aceptaciones de los términos v{fila.version}: no se retiran."
        )
    conexion.execute(
        sa.text("DELETE FROM politica_version WHERE tipo = :tipo AND version = :version"),
        {"tipo": TIPO, "version": fila.version},
    )
