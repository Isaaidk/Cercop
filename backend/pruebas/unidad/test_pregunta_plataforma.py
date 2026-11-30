"""«¿Qué es esta plataforma?» se contesta hablando de CercoApp, no de la empresa del usuario."""

import pytest

from contratacion.dominio.intencion import TipoIntencion, detectar


@pytest.mark.parametrize(
    "texto",
    ["que es esta plataforma", "¿Para qué sirve CercoApp?", "como funciona la app", "qué es esto"],
)
def test_preguntas_por_la_plataforma_van_a_la_ayuda(texto):
    assert detectar(texto).tipo is TipoIntencion.AYUDA


@pytest.mark.parametrize("texto", ["para que sirve el RUP", "que es una infima cuantia"])
def test_otras_preguntas_no_se_confunden_con_la_plataforma(texto):
    assert detectar(texto).tipo is not TipoIntencion.AYUDA
