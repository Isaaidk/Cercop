"""Qué es CercoApp, en las palabras con que lo explican los asistentes.

Un solo texto para los dos asistentes (el general y el del TDR): si alguien pregunta «qué es esta
plataforma» o «cómo hago tal cosa», contestan con esto en vez de adivinar. Antes, sin esta
descripción, el asistente del TDR confundía «plataforma» con el nombre de la empresa del usuario.
"""

from __future__ import annotations

DESCRIPCION_CERCOAPP = (
    "CercoApp es una plataforma ecuatoriana para proveedores del Estado: ayuda a las empresas a "
    "encontrar compras públicas del SERCOP (portal de Compras Públicas) y a prepararse para "
    "ofertar. Qué se puede hacer en ella:\n"
    "• Buscar ínfimas cuantías publicadas, por palabra, CPC, provincia o fecha, y descargarlas a "
    "Excel.\n"
    "• Ver procesos con oferta y subastas inversas (secciones en versión beta).\n"
    "• «Oportunidades para ti»: propuestas, radar y precios de mercado según el perfil de la "
    "empresa (sus CPC, productos y provincias).\n"
    "• «Preparar oferta»: traer el TDR de un proceso, leerlo, armar la proforma (con o sin IA), "
    "revisarla y firmarla electrónicamente; y «Mis ofertas» para seguir cada proforma.\n"
    "• «Perfil y RUP»: los datos de la empresa que se llenan solos en cada oferta.\n"
    "• Alertas y notificaciones de oportunidades nuevas, el asistente con IA y el chat de soporte "
    "para escribir al equipo de CercoApp.\n"
    "La IA usa créditos: cada empresa empieza con créditos de regalo y puede comprar más."
)

REGLA_PLATAFORMA = (
    "Si preguntan qué es «esta plataforma», «la app», «el sistema», «CercoApp» o cómo se usa, "
    "habla de CercoApp con la descripción de arriba; no la confundas con la empresa del usuario "
    "ni con una entidad. Para un problema o un error, sugiere escribir en «Mi empresa → Soporte»."
)
