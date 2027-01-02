"""Ministerio y sector de un organismo comprador, desde su jerarquía publicada.

PLACSP publica de quién cuelga cada organismo (``ParentLocatedParty``) y a qué se
dedica (``ActivityCode``); PSCP, su departamento y su ámbito. Aquí se decide qué
significa eso. La cadena va **de abajo arriba**: el superior inmediato primero.

La actividad sola no basta: un ayuntamiento declara diez a la vez, o ninguna, y es
administración general. Pero si declara una concreta, sabe más que su jerarquía: el
servicio de empleo de Extremadura cuelga de Educación. Quien no se aclara así se busca en
la lista revisada de ``config/organismos_sector.py``; y si tampoco está, el sector queda en
``None``: sin clasificar es distinto de clasificado mal.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from config.organismos_sector import NOMBRES_POR_SECTOR, SIN_SECTOR_CLARO
from shared.texto import sin_tildes

#: Cambios de nombre del mismo ministerio. Uno nuevo se guarda tal cual.
_ALIAS_MINISTERIO = {"ministerio de hacienda y funcion publica": "Ministerio de Hacienda"}

#: Lista oficial ``ContractingAuthorityActivityCode-2.10``.
_SECTOR_POR_ACTIVIDAD = {
    1: "administracion_general",
    2: "defensa",
    3: "seguridad",
    4: "economia",
    5: "medio_ambiente",
    6: "vivienda",
    7: "sanidad",
    8: "cultura",
    9: "educacion",
    10: "proteccion_social",
    101: "transporte",
    102: "energia",
    103: "energia",
    104: "energia",
    105: "transporte",
    106: "correos",
    107: "energia",
    108: "transporte",
    109: "transporte",
    110: "agua",
}
SECTORES: tuple[str, ...] = tuple(dict.fromkeys(_SECTOR_POR_ACTIVIDAD.values()))

_SANIDAD_RE = re.compile(
    r"\b(?:salud|sanidad|sanitari[oa]?s?|salut|sanitat|hospital(?:es|s|ari[oa]?s?)?"
    r"|osakidetza|osasunbidea)\b"
)
_EDUCACION_RE = re.compile(
    r"\b(?:universidad|universidades|universitat|universitats|unibertsitatea"
    r"|educacion|educacio|ensenanza)\b"
)
#: Por el nombre se conoce también a quien presta un servicio: Metro, una autoridad portuaria,
#: las aguas de una ciudad. Solo sobre el nombre: en la cadena saldría la consejería entera.
#: Contrastado el 2027-01-02 con los 6.550 organismos guardados. Las mutuas no están: unas
#: declaran sanidad y otras, protección social.
_SERVICIO_RE = {
    "transporte": re.compile(
        r"\b(?:renfe|adif|aena|metro|euskotren|ferrocarril(?:es|s)?|ferroviari[ao]s?"
        r"|tranvias?|tramvies|tramvia|aeropuertos?|aeroports?|portuari[ao]s?|puertos del estado"
        r"|ports de la generalitat|autobus(?:es|os)?|transportes?|transports?)\b"
    ),
    "correos": re.compile(r"\bcorreos\b"),
    "agua": re.compile(r"\b(?:aguas?|aigua|aigues|augas?|canal de isabel ii)\b"),
    "energia": re.compile(r"\b(?:energia|electricas?)\b"),
    "seguridad": re.compile(r"\b(?:guardia civil|policia|penitenciari[ao]s?|bombero?s)\b"),
}
#: Quien lleva varias cosas a la vez («Consejería de Agua, Agricultura y Pesca») o investiga
#: sobre una («Institut Català de Recerca de l'Aigua»).
_VARIOS_TEMAS_RE = re.compile(
    r"\b(?:(?:vice)?consejeria(?! delegada)|conselleria|consejer[oa](?! delegad[oa])"
    r"|departamento?|ministerio|concejal(?:ia)?|area de gobierno|ayuntamiento|ajuntament|concello"
    r"|alcaldia|junta de gobierno|diputacion|cabildo|medio ?ambiente|medi ambient|residuos|residus"
    r"|serveis|recerca|investigacion(?:es)?|universitari[ao])\b"
)
#: Departamentos que juntan investigación y universidades: de ellos cuelgan centros
#: que no son educación (el CSIC, los institutos de «Recerca i Universitats»).
_NODO_SIN_SECTOR_RE = re.compile(
    r"ministerio\b(?! de sanidad$)|departament de recerca i universitats$"
)
_NOMBRE_LOCAL_RE = re.compile(r"(?:ayuntamiento|ajuntament|alcaldia)\b")
#: Una administración local o su gobierno: lleva de todo, que es lo que dice «servicios generales».
_ADMINISTRACION_LOCAL_RE = re.compile(
    r"\b(?:ayuntamientos?|ajuntament|concello|alcaldia|diputaci(?:on|o)|deputacion|cabildo"
    r"|conse(?:ll|jo) (?:comarcal|insular)|area metropolitana|mancomuni(?:dad|tat)|comarca"
    r"|entitat municipal descentralitzada)\b|^junta de (?:gobierno|govern) local\b"
)
#: Lo que depende de ella tiene su propio cometido: «Patronat de Turisme de la Diputació».
_ENTE_DEPENDIENTE_RE = re.compile(
    r"\b(?:institut[oe]?|organism[eo]|patronato?|gerencia|epe|empres[ae]s?|empresarial|sociedad"
    r"|fundacion?|consorcio?|agencia|conservatorio?|escuela|escola|museo|museu|teatr[eo]"
    r"|residencia|residuos|residus)\b|^(?:servicios|serveis)\b|\bs\.?[al]\.?(?:u\.?)?$"
)
#: Del trozo de nombre al sector, para quien nada de lo anterior aclara.
_LISTA = {trozo: sector for sector, trozos in NOMBRES_POR_SECTOR.items() for trozo in trozos}
_LISTA_RE = re.compile(rf"\b(?:{'|'.join(map(re.escape, _LISTA))})\b")
_SIN_SECTOR_CLARO_RE = re.compile(rf"\b(?:{'|'.join(map(re.escape, SIN_SECTOR_CLARO))})\b")


def _plegado(texto: str) -> str:
    return sin_tildes(texto).lower().replace("\u2019", "'")  # El apóstrofo tipográfico.


def ministerio_de(cadena: Sequence[str]) -> str | None:
    """El ministerio del que cuelga: el nodo más alto que lo es."""
    for nodo in reversed(cadena):
        plegado = _plegado(nodo)
        if plegado.startswith("ministerio"):
            return _ALIAS_MINISTERIO.get(plegado, nodo)
    return None


def _es_local(nombre: str, cadena: Sequence[str]) -> bool:
    return bool(_NOMBRE_LOCAL_RE.match(_plegado(nombre))) or any(
        _plegado(nodo) == "entidades locales" for nodo in cadena
    )


def _sector_por_palabra(textos: Sequence[str]) -> str | None:
    texto = " | ".join(t for t in map(_plegado, textos) if not _NODO_SIN_SECTOR_RE.match(t))
    texto = texto.replace("seguridad y salud", "")
    if _SANIDAD_RE.search(texto):
        return "sanidad"
    return "educacion" if _EDUCACION_RE.search(texto) else None


def _sector_por_servicio(nombre: str) -> str | None:
    """El del servicio que dice su nombre, si dice uno solo."""
    plegado = _plegado(nombre)
    if _VARIOS_TEMAS_RE.search(plegado):
        return None
    dichos = [sector for sector, patron in _SERVICIO_RE.items() if patron.search(plegado)]
    return dichos[0] if len(dichos) == 1 else None


def _sector_de_la_lista(nombre: str) -> str | None:
    """El de los trozos que contiene su nombre, si todos son del mismo."""
    dichos = {_LISTA[trozo] for trozo in _LISTA_RE.findall(_plegado(nombre))}
    return dichos.pop() if len(dichos) == 1 else None


def sin_sector_claro(nombre: str) -> bool:
    """Ya se miró, y no le encaja ninguno."""
    return bool(_SIN_SECTOR_CLARO_RE.search(_plegado(nombre)))


def _es_administracion_local(nombre: str) -> bool:
    plegado = _plegado(nombre)
    return bool(
        _ADMINISTRACION_LOCAL_RE.search(plegado) and not _ENTE_DEPENDIENTE_RE.search(plegado)
    )


def sector_de(nombre: str, cadena: Sequence[str], actividades: Sequence[int]) -> str | None:
    """El sector del organismo, o ``None`` si no se sabe.

    Manda lo que publica. Si no lo aclara, una administración local es administración
    general, y los demás salen de la lista revisada a mano.
    """
    return (
        _sector_publicado(nombre, cadena, actividades)
        or ("administracion_general" if _es_administracion_local(nombre) else None)
        or _sector_de_la_lista(nombre)
    )


def _sector_publicado(nombre: str, cadena: Sequence[str], actividades: Sequence[int]) -> str | None:
    """Lo que dice su anuncio, de lo más concreto a lo menos.

    Primero su nombre, luego la única actividad que declara, luego de quién cuelga y, al
    final, «servicios generales».
    """
    if ministerio_de(cadena) == "Ministerio de Defensa":
        return "defensa"
    unica = _SECTOR_POR_ACTIVIDAD.get(actividades[0]) if len(actividades) == 1 else None
    servicio = _sector_por_servicio(nombre)
    # Un municipio puede llamarse «Hospital de Órbigo» y además hace de todo.
    if _es_local(nombre, cadena):
        return servicio or unica
    # (1, 9) es como se declara la investigación: una universidad ya sale por su nombre.
    concretas = [] if set(actividades) == {1, 9} else [a for a in actividades if a != 1]
    concreta = _SECTOR_POR_ACTIVIDAD.get(concretas[0]) if len(concretas) == 1 else None
    return (
        _sector_por_palabra([nombre])
        or servicio
        or concreta
        or _sector_por_palabra(cadena)
        or unica
    )
