"""Cuántas páginas admite el pliego para un apartado de la memoria técnica (ADR-057).

Un máximo equivocado deja fuera la oferta o la deja corta, así que ante la duda no hay
ninguno: el número tiene que ir unido a la palabra que lo hace máximo y a su unidad, y el
nombre del apartado o de la memoria, pegado a ese máximo. Si el pliego da dos cifras
distintas no se elige, y lo que no es de la oferta entera o lo entrega quien ya tiene el
contrato no cuenta.

shortcut: solo la cantidad en cifra y en castellano, subirlo si los pliegos de la base
traen muchas en letra o en otra lengua oficial.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict

from shared.texto import sin_tildes


class LimitePaginas(BaseModel):
    """El máximo de páginas que el pliego pone a la memoria, con su cita."""

    model_config = ConfigDict(extra="forbid")

    cantidad: int
    #: Como la escribe el pliego: «páginas», «folios», «hojas».
    unidad: str
    cita: str
    documento_id: int
    page_number: int
    #: ``True``: es de este apartado. ``False``: es de la memoria entera.
    del_apartado: bool


_MAX_CITA: Final = 300
_UNIDAD = r"(?:p[áa]ginas?|folios?|hojas?)\b"
#: Entre el máximo y su número no hay otro número, ni un «mínimo», ni otra unidad: en «no
#: superará las cincuenta páginas, letra Arial 11», el 11 es de la letra.
_TOPE = re.compile(
    r"(?:\b(?:m[áa]xim[oa]s?|l[íi]mite|limitad[oa]s?|limitar[áa]n?"
    r"|no\s+(?:\w+\s+){0,4}?(?:exced|super|sobrepas|rebas|m[áa]s\s+de)\w*)\b"
    rf"((?:(?!m[íi]nim|{_UNIDAD}|caras?\b)[^\d.;]){{0,60}}?)(\d{{1,3}})\s*\)?\s*({_UNIDAD})"
    rf"|(?<![\d.,])(\d{{1,3}})\s*\)?\s*({_UNIDAD})\s*,?\s*\(?"
    r"(?:como\s+m[áa]ximo|m[áa]ximo(?=\s*(?:[.,;)]|$))))"
    # «Un máximo de 3 páginas para el resumen», «3 páginas resumen + 50 descripción»: es de
    # una parte.
    r"(?![^.;()]{0,60}\+\s*\d)(?!\s+(?:del?|para)\b(?!\s+(?:extensi[óo]n|longitud|formato|tama[ñn]o|texto)\b))",
    re.IGNORECASE,
)
#: Lo que no es el máximo de la memoria de la oferta. Sobre la frase plegada.
_NO_CUENTA = re.compile(
    # «10 páginas por lote», «para cada apartado».
    r"\bcada un[oa]\b|\b(?:cada|por) (?:(?:sub)?(?:apartado|criterio)|lote|persona|perfil)"
    r"|\b(?:paginas?|folios?|hojas?)\b[^.,;:()]{0,60}?(?:\bcada\b|\bpor\b|/)"
    # Lo que se entrega al ejecutar el contrato.
    r"|\b(?:adjudicatari|contratista|entreg|durante|finaliz|semanal|quincenal|mensual"
    r"|(?:bi|tri|cuatri|se)mestral|anual|recib|responsable del contrato)"
    r"|\bcada (?:dia|semana|quincena|mes|(?:bi|tri|cuatri|se)mestre|ano|anualidad)\b"
    r"|\b(?:al|tras|una vez|despues de) (?:la |el )?(?:acab|adjudic|cerr|cierre|conclu|ejecu|firma"
    r"|formaliz|termin)"
)
#: «Una memoria» a secas puede ser la del contrato: cuenta si la frase habla de la oferta.
_UNA_MEMORIA = re.compile(r"\buna memoria$")
_DE_LA_OFERTA = re.compile(r"\b(?:licita|ofert|propuesta|proposicion|sobre (?:n|\d|[a-c]\b))")
#: Lo que puede ir entre el nombre y su máximo. Sobre texto plegado.
_RELLENO = re.compile(
    r"(?:\W|\b(?:a|al|caso|con|constara|de|debera|deberan|debe|del|el|en|es|extension|hasta|la|las"
    r"|lo|longitud|los|maxim[oa]|ningun|no|ocupara|podra|podran|que|se|sera|seran|su|sus|tendra"
    r"|tendran|tener|total|un|una|y|ser|superior|superar|exceder|excedera"
    r"|minim[oa] de \d+ (?:pagina|folio|hoja)s?)\b)+$"
)
#: «treinta (» de «treinta (30)».
_EN_LETRA = re.compile(r"\w+(?: y \w+)? ?\($")
_MEMORIA: Final = (
    r"memoria(?: (?:tecnica|descriptiva|justificativa))?|proyecto tecnico"
    r"|(?:oferta|propuesta|proposicion|documentacion) tecnica|documentacion .{0,60}juicios? de valor"
)
_ARTICULOS = re.compile(r"(?:\W|\b(?:el|la|los|las|su|un|una)\b)+$")
#: «El resumen de la memoria», «metodología y plan de trabajo», «un anexo a la memoria»: el
#: máximo es de otra cosa.
_DE_OTRA_COSA = re.compile(
    r"\b(?!(?:extension|longitud|total)\b)\w+\W+(?:y|e|o|u|ni|del?|a|al|en|con|para)$"
)
#: Delante del nombre del apartado, si el máximo es suyo: nada, su número, «la extensión del»,
#: «el documento del», «en el sobre 2, el». «Sin contar el», «incluido el» o una lista, no.
_ABRE_EL_APARTADO = re.compile(
    r"(?:^|[.:;)•] )(?:\W|\d|\b[a-z]\b)*(?:(?:en|para) [^,;:()]{1,60}, )?(?:(?:en|para|del?) )?"
    r"(?:(?:el |la )?(?:extension|longitud|redaccion|documento|apartado|epigrafe|criterio)\b"
    r"(?: maxim[oa])?(?: del?)? ?)*(?:(?:el|la|los|las|su|un|una) )*$"
)
_SE_PRESENTA = re.compile(r"\b(?:present|aport|inclu|adjunt|elabor)\w+ (?:el|la|su|un|una)? ?$")


def _plegado(texto: str) -> str:
    return " ".join(sin_tildes(texto).casefold().split())


def _antes_de(etiqueta: str, nombre: str) -> str | None:
    """Lo que va delante de ``nombre``, si ``etiqueta`` acaba en él."""
    caso = re.search(rf"(?:^|(?<=\W))(?:{nombre})$", etiqueta)
    return None if caso is None else etiqueta[: caso.start()]


def _es_de_la_memoria(etiqueta: str, cita: str) -> bool:
    antes = _antes_de(etiqueta, _MEMORIA)
    if antes is None or _DE_OTRA_COSA.search(_ARTICULOS.sub("", antes)):
        return False
    return not _UNA_MEMORIA.search(etiqueta) or bool(_DE_LA_OFERTA.search(_plegado(cita)))


def _es_del_apartado(etiqueta: str, nombre: str, tras: str, *, exacta: bool) -> bool:
    """``tras`` es lo que hay entre el nombre y su máximo."""
    antes = _antes_de(etiqueta, nombre)
    if antes is None or (exacta and re.search(r"\w{4,}", antes)):
        return False
    if antes.count("(") > antes.count(")") and ")" in tras:
        return False
    if _ABRE_EL_APARTADO.search(antes):
        return True
    # «Criterios Plan de trabajo (máximo 10 páginas)»: pegado al nombre, es suyo. Al final de
    # una lista («metodología, equipo, plan de trabajo (máximo…»), no se sabe.
    if re.match(r"\W*[(:]", tras):
        return "," not in antes[-6:] and not _DE_OTRA_COSA.search(_ARTICULOS.sub("", antes))
    # «Presentarán un plan de trabajo, con un máximo…», pero no «la memoria, que incluirá el
    # plan de trabajo, tendrá…».
    de_la_memoria = re.match(r"\W*,", tras) and re.search(_MEMORIA, antes)
    return bool(
        _SE_PRESENTA.search(antes) and re.match(r",? (?:con|de)\b", tras) and not de_la_memoria
    )


def _recortada(frase: str, fin: int) -> str:
    """La frase del máximo, que acaba en ``fin``; si es larga, solo lo que lleva hasta él."""
    if len(frase) <= _MAX_CITA:
        return frase
    antes = frase[:fin]
    if fin > _MAX_CITA:
        antes = "…" + antes[-_MAX_CITA:].partition(" ")[2]
    return f"{antes}…"


def _partida(texto: str) -> tuple[str, str]:
    """A qué se refiere un máximo y lo que los separa, plegados."""
    plano = _plegado(texto)[-200:]
    etiqueta = _RELLENO.sub("", plano)
    return etiqueta, plano[len(etiqueta) :]


def _topes(texto: str) -> Iterator[tuple[int, str, tuple[str, str], str]]:
    """Cada máximo de una página: cantidad, unidad, a qué se refiere y la cita."""
    previa = ""
    for frase in re.split(r"(?<=[.;])\s+", texto):
        if _NO_CUENTA.search(_plegado(frase)):
            previa = ""
            continue
        fin = 0
        for caso in _TOPE.finditer(frase):
            cita = frase
            # «La extensión máxima de la memoria será de 50 páginas»: el nombre va después.
            etiqueta = _partida(_EN_LETRA.sub("", _plegado(caso[1] or "")))
            if not etiqueta[0]:
                etiqueta = _partida(frase[fin : caso.start()])
            if not etiqueta[0] and not fin:
                # «Plan de trabajo. Máximo 10 páginas.»: el nombre era el título.
                etiqueta, cita = _partida(previa), f"{previa} {frase}"
            fin = caso.end()
            cita = _recortada(cita, len(cita) - len(frase) + fin)
            yield int(caso[2] or caso[4]), (caso[3] or caso[5]).lower(), etiqueta, cita
        previa = "" if fin else frase


def limite_de_paginas(
    criterio: str, paginas: Sequence[Mapping[str, object]]
) -> LimitePaginas | None:
    """El máximo de ese apartado o, si el pliego no se lo pone, el de la memoria entera."""
    palabras = [re.escape(p) for p in re.findall(r"\w{4,}", _plegado(criterio))]
    union = r"\W+(?:\w{1,3}\W+)*"
    # «Plan de implantación y equipo de trabajo Plan de implantación y equipo (máximo 20…»:
    # tras el título, el pliego repite el nombre acortado.
    cortos = "|".join(union.join(palabras[:n]) for n in range(len(palabras) - 1, 1, -1))
    nombre = union.join(palabras) + (rf"(?:\W+(?:{cortos}))?" if cortos else "")
    suyos: list[LimitePaginas] = []
    de_todo: list[LimitePaginas] = []
    for pagina in paginas:
        for cantidad, unidad, (etiqueta, tras), cita in _topes(
            " ".join(str(pagina.get("texto") or "").split())
        ):
            suyo = bool(palabras) and _es_del_apartado(
                etiqueta, nombre, tras, exacta=len(palabras) == 1
            )
            if suyo or _es_de_la_memoria(etiqueta, cita):
                (suyos if suyo else de_todo).append(
                    LimitePaginas(
                        cantidad=cantidad,
                        unidad=unidad,
                        cita=cita,
                        documento_id=int(str(pagina["documento_id"])),
                        page_number=int(str(pagina["page_number"])),
                        del_apartado=suyo,
                    )
                )
    candidatos = suyos or de_todo
    return candidatos[0] if len({(c.cantidad, c.unidad[:4]) for c in candidatos}) == 1 else None
