"""Personal técnico con años, meses o los dos."""

import pytest

from contratacion.aplicacion.casos_uso.gestionar_perfil import _validar_fila
from contratacion.dominio.errores import DatoInvalido
from contratacion.dominio.tiempo_experiencia import tiempo_de_experiencia


@pytest.mark.parametrize(
    ("anios", "meses", "esperado"),
    [
        (None, 3, "3 meses"),
        (1, None, "1 año"),
        (1, 2, "1 año y 2 meses"),
        (2, 1, "2 años y 1 mes"),
        (0, 0, ""),
        ("x", None, ""),
    ],
)
def test_tiempo_legible(anios, meses, esperado):
    assert tiempo_de_experiencia(anios, meses) == esperado


def test_meses_fuera_de_rango_o_en_otra_coleccion():
    with pytest.raises(DatoInvalido):
        _validar_fila("personal", {"perfil": "Técnico", "meses": 12})
    campos = {"nombre": "Taladro", "meses": 3}
    _validar_fila("equipo", campos)
    assert "meses" not in campos
    _validar_fila("personal", {"perfil": "Técnico", "anios": 1, "meses": 11})
