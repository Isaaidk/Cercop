"""Tiempo de experiencia del personal: años, meses o los dos («1 año y 2 meses»)."""

from __future__ import annotations

from typing import Any

MESES_MAXIMOS = 11
ANIOS_MAXIMOS = 70


def _entero(valor: Any) -> int:
    try:
        return max(0, int(valor or 0))
    except (TypeError, ValueError):
        return 0


def tiempo_de_experiencia(anios: Any, meses: Any = None) -> str:
    """«3 meses», «1 año», «2 años y 1 mes». Vacío si no hay ninguno de los dos."""
    a, m = _entero(anios), _entero(meses)
    partes = []
    if a:
        partes.append(f"{a} {'año' if a == 1 else 'años'}")
    if m:
        partes.append(f"{m} {'mes' if m == 1 else 'meses'}")
    return " y ".join(partes)
