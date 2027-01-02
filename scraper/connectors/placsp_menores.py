"""Contratos menores de PLACSP (sindicación 1143): quién está ya dentro de un órgano.

Un contrato menor se adjudica sin concurrencia y se publica después del hecho:
no hay convocatoria a la que presentarse, así que **no es una oportunidad**. Lo
que aporta es quién gana qué y a quién, y se enseña aparte y rotulado en la ficha
del órgano (``services.ficha_organo``). Encendida desde el 2027-01-02, igual que
agregadas y consultas (``PLACSP_MENORES_ATOM_URL``; ver
``scraper.connectors.sindicacion_placsp``).

**Cómo se modela para que nunca se lea como licitación abierta.** Se guarda en
``licitaciones`` —las adjudicaciones cuelgan de ella por clave foránea y la
resolución de empresas recorre por fuente—, pero con cuatro decisiones que la
mantienen fuera de toda superficie de oportunidad sin tocar ningún predicado ni
la vista ``licitaciones_canonicas`` (ADR-026), y por tanto sin migración:

1. **Estado cerrado siempre.** El del feed si ya es terminal
   (``shared.estados.ESTADOS_CERRADOS``); si no trae ninguno, o trae uno
   abierto, ``RES``. No es un dato inventado sino la definición legal: un
   contrato menor está adjudicado cuando se publica. Se cuenta
   (``placsp_menores_estado_cerrado_por_defecto``) para que se vea si pasa.
2. **Sin plazo** (``fecha_limite = NULL``). El Radar (``scoring_candidates``)
   exige estado abierto **y** plazo vivo; con las dos cosas negadas no hay
   camino de entrada aunque el feed trajera un plazo.
3. **Universo propio** (``analysis_universe = placsp_contratos_menores_observed``),
   que no está en ``UNIVERSOS_TECNOLOGICOS``: fuera de la cuota de mercado y de
   la población del clasificador (no son convocatorias, y entrenar con ellas
   enseñaría al modelo otra cosa). Está en ``db.sql_fragments.UNIVERSOS_SIN_ETIQUETA``:
   ningún paso posterior les pone ``ml_tecnologias``, que anularía el punto 4.
4. **Sin etiqueta ``tecnologia``** y con ``inclusion_reason =
   contrato_menor_*``. ``universo_tecnologico_sql`` (superficie pública y KPIs)
   admite cualquier fila con ``tecnologia``, y ``universo_producto_sql``
   (listado) además las de ``inclusion_reason = 'cpv_ti_universe'``. La
   evidencia del filtro no se pierde: las keywords que casaron van a
   ``raw_keywords`` y el motivo a ``inclusion_reason``.

Lo que sí alimenta: el bloque «Contratos menores» de la ficha del órgano,
``adjudicaciones`` y, vía la resolución de empresas que ``run_connector`` lanza
acotada a la fuente, el maestro de empresas. Todo lo demás que lista, cuenta, mide o avisa
las aparta con ``db.sql_fragments.excluir_contratos_menores_sql``, también la ficha de la
empresa que los gana.

**Filtro TI igual que PLACSP**: la misma puerta
(``scraper.puerta_tecnologica.senal_tecnologica``) sobre el título y todos los
CPV del proyecto; entra por keyword o por CPV 48/72. Sin el rescate por
clasificador ML que PLACSP aplica a las entries CPV TI: puntúa oportunidades, y
esto no lo es.

**Identidad.** ``id_externo`` es ``placsp_menores:<número>``, el del ``<id>`` Atom de
la entrada (``…/datosAbiertosMenores/<número>``). No lleva el número de expediente: lo
teclea el órgano, lo repiten órganos distintos («1/2026») y puede traer el NIF de una
persona («CM/2026/12345678Z»). El de la entrada es estable y uno por contrato: en las
22.663 del 17 al 31 de diciembre de 2026 hay 22.572 pares (órgano, expediente) y otros
tantos números, uno a uno, y las 88 actualizaciones conservan el suyo. Sin él, la entrada
se descarta y se cuenta.

Así el expediente natural (``services.dedupe.natural_expediente``) no casa con ninguna
otra fuente, que es lo que se quiere: el 2026-10-24 solo 5 de 9.951 menores estaban
también en el feed principal.

**De una persona física no se guarda nada que la señale** (decisión del
2027-01-02, la más protectora de las posibles): ni nombre, ni NIF, ni localidad, ni
título. Quedan el contrato, su CPV y su importe. Va por lista blanca: conservan el
nombre, y el contrato su título, solo los adjudicatarios que son una sociedad
(``shared.normalization.es_sociedad``). Los demás se guardan como «Persona física», si
su NIF es un DNI o un NIE, o como «Adjudicatario sin identificar»; y si hay alguno, o no
hay adjudicatario, el título es ``shared.normalization.TITULO_SIN_PUBLICAR``. También,
aunque gane una sociedad, si se reconoce en él una inscripción o una matrícula, que suele
nombrar a quien asiste, lo que se compra para una persona concreta o esta necesita («alumno
con necesidades auditivas»), o un nombre de persona, que también pierde el de un colegio. En
esa muestra pasa en 97 de los 623 admitidos: 89 por su adjudicatario, tres por una
inscripción, uno por una necesidad y cuatro por el nombre de un sitio.

Los demás títulos se guardan sin los NIF de persona que traigan
(``shared.normalization.titulo_publicable``); un nombre de pila poco corriente y sin
tratamiento sí queda. Pasa en ``parse``, antes de que nada llegue a la base, a la
DLQ o a un log. Y si una corrección lleva al título fijo, ``db.upsert`` quita del historial
los títulos anteriores de ese contrato.

Uso::

    python -m scraper.connectors.placsp_menores --check --dump muestra.atom
    python -m scraper.connectors.placsp_menores        # pasada incremental
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING

from db.sql_fragments import UNIVERSO_CONTRATOS_MENORES
from observability import get_logger
from scraper.connectors.base import ParsedTender, RawNotice
from scraper.connectors.sindicacion_placsp import (
    URL_BASE_SINDICACION,
    FeedSindicacionPlacsp,
    ejecutar_sindicacion,
    main_sindicacion,
)
from shared.estados import ESTADOS_CERRADOS
from shared.normalization import (
    ADJUDICATARIOS_SIN_NOMBRE,
    PERSONA_FISICA,
    SIN_IDENTIFICAR,
    TITULO_SIN_PUBLICAR,
    clasificar_nif,
    es_sociedad,
    nif_de_persona,
    nif_identificador,
    titulo_publicable,
)

if TYPE_CHECKING:
    from db.upsert import Adjudicacion, Licitacion
    from scraper.connectors.base import ConnectorRunResult

log = get_logger(__name__)

SOURCE_ID = "placsp_menores"
#: Estado con el que se guarda un contrato menor cuyo feed no trae uno terminal.
ESTADO_POR_DEFECTO = "RES"
#: URL del feed (página de datos abiertos del Ministerio de Hacienda). Verificada
#: el 2026-10-24: responde 200 ``application/atom+xml`` a un GET (a un HEAD, la
#: conexión se cierra), 500 entradas por página, ``rel="next"`` hacia
#: ``..._AAAAMMDD_HHMMSS[_N].atom`` y contenido CODICE como el del feed principal.
URL_SINDICACION_1143 = (
    f"{URL_BASE_SINDICACION}sindicacion_1143/contratosMenoresPerfilesContratantes.atom"
)
VARIABLE = "PLACSP_MENORES_ATOM_URL"

_CPVS_XPATH = (
    "./cacext:ContractFolderStatus/cac:ProcurementProject"
    "/cac:RequiredCommodityClassification/cbc:ItemClassificationCode/text()"
)
_ADJUDICATARIOS_XPATH = "./cacext:ContractFolderStatus/cac:TenderResult/cac:WinningParty"

_ID_DE_ENTRADA = re.compile(r"/datosAbiertosMenores/(\d+)\s*$")


def _adjudicatario(nombre: str, nif: str | None) -> tuple[str, str | None]:
    """El nombre y el NIF que se guardan: solo los de una sociedad."""
    if es_sociedad(nombre, nif):
        return nombre, None if nif_de_persona(nif) else nif_identificador(nif)
    de_persona = clasificar_nif(nif_identificador(nif)) in ("dni", "nie")
    return (PERSONA_FISICA if de_persona else SIN_IDENTIFICAR), None


class PlacspContratosMenoresConnector(FeedSindicacionPlacsp):
    """Contratos menores TI de la sindicación 1143, como adjudicaciones cerradas."""

    source_id = SOURCE_ID
    variable = VARIABLE
    url_documentada = URL_SINDICACION_1143

    def __init__(self, url: str) -> None:
        super().__init__(url)
        self._sin_senal = 0
        self._ambigua_sin_cpv_ti = 0
        self._estado_por_defecto = 0
        self._sin_id_de_entrada = 0
        self._adjudicatarios_sin_nombre = dict.fromkeys(ADJUDICATARIOS_SIN_NOMBRE, 0)

    def parse(self, raw: RawNotice) -> ParsedTender | None:
        from scraper.codice_parser import (
            NS,
            parse_adjudicaciones,
            parse_entry_unfiltered,
            parse_resultados_sin_adjudicar,
        )
        from scraper.lineage import current_filter_version
        from scraper.puerta_tecnologica import (
            MOTIVO_AMBIGUA_SIN_CPV_TI,
            MOTIVO_SIN_SENAL,
            senal_tecnologica,
        )

        entry, updated = raw.payload
        lic = parse_entry_unfiltered(entry)
        if lic is None:
            return None
        cpvs = " ".join(str(c) for c in entry.xpath(_CPVS_XPATH, namespaces=NS))
        senal = senal_tecnologica(lic.titulo, cpvs or lic.cpv)
        if not senal.admitida:
            if senal.motivo == MOTIVO_AMBIGUA_SIN_CPV_TI:
                self._ambigua_sin_cpv_ti += 1
            elif senal.motivo == MOTIVO_SIN_SENAL:
                self._sin_senal += 1
            return None

        numero = _ID_DE_ENTRADA.search(entry.findtext("atom:id", "", NS))
        if numero is None:
            # No se cae al expediente: se repite entre órganos y puede traer un NIF.
            self._sin_id_de_entrada += 1
            return None
        lic.id_externo = f"{SOURCE_ID}:{numero[1]}"
        lic.fuente = SOURCE_ID
        lic.analysis_universe = UNIVERSO_CONTRATOS_MENORES
        lic.inclusion_reason = f"contrato_menor_{senal.motivo}"
        lic.filter_version = current_filter_version()
        # Punto 4 del docstring: la evidencia, no la etiqueta.
        lic.raw_keywords = ",".join(senal.keywords) or None
        lic.tecnologia = None
        # Puntos 1 y 2: cerrado y sin plazo, diga lo que diga el feed.
        lic.fecha_limite = None
        if lic.estado not in ESTADOS_CERRADOS:
            self._estado_por_defecto += 1
            lic.estado = ESTADO_POR_DEFECTO
        if updated:
            lic.fecha_actualizacion_fuente = updated

        adjudicaciones = parse_adjudicaciones(entry, lic.id_externo)
        # El parser se salta al adjudicatario sin nombre, y puede ser una persona.
        publicados = len(entry.xpath(_ADJUDICATARIOS_XPATH, namespaces=NS))
        self._proteger_personas(lic, adjudicaciones, publicados)
        # Si la corrección trae al ganador sin nombre, el que se guardó antes ya no vale.
        return ParsedTender(
            licitacion=lic,
            adjudicaciones=adjudicaciones,
            borrar_adjudicaciones=True,
            # Como `result_description`: la explicación es texto libre y puede nombrar a alguien.
            sin_adjudicar=[
                replace(resultado, descripcion=None)
                for resultado in parse_resultados_sin_adjudicar(entry, lic.id_externo)
            ],
        )

    def _proteger_personas(
        self, lic: Licitacion, adjudicaciones: list[Adjudicacion], publicados: int
    ) -> None:
        """Quita los datos de las personas físicas antes de que nada salga del conector.

        Ni el upsert ni la DLQ los ven: parten de lo que devuelve ``parse``. Del historial,
        que copia la versión anterior, los quita ``db.upsert`` al ver el título fijo.
        """
        # De texto libre solo queda el título: el resumen repite las columnas, y las
        # prórrogas, los criterios, la solvencia, los fondos y la subcontratación no van con
        # un contrato sin concurrencia. El correo para preguntar puede ser el de alguien.
        lic.descripcion = lic.prorroga_descripcion = lic.condiciones = None
        lic.fondos_programa = lic.subcontratacion = lic.contacto = None
        sociedades = 0
        for adj in adjudicaciones:
            adj.nombre, adj.nif = _adjudicatario(adj.nombre, adj.nif)
            adj.result_description = None
            if adj.nombre not in self._adjudicatarios_sin_nombre:
                sociedades += 1
                continue
            self._adjudicatarios_sin_nombre[adj.nombre] += 1
            # Su localidad también la señala.
            adj.provincia = adj.ccaa = adj.nuts_code = None
        solo_sociedades = 0 < sociedades == publicados
        lic.titulo = titulo_publicable(lic.titulo) if solo_sociedades else TITULO_SIN_PUBLICAR

    def contadores_de_descarte(self) -> dict[str, int]:
        """Descartes y correcciones de este run, por motivo (como PSCP, C4.1)."""
        return {
            "placsp_menores_sin_senal_tecnologica": self._sin_senal,
            "placsp_menores_keyword_ambigua_sin_cpv_ti": self._ambigua_sin_cpv_ti,
            "placsp_menores_estado_cerrado_por_defecto": self._estado_por_defecto,
            "placsp_menores_sin_id_de_entrada": self._sin_id_de_entrada,
            "placsp_menores_persona_fisica": self._adjudicatarios_sin_nombre[PERSONA_FISICA],
            "placsp_menores_sin_identificar": self._adjudicatarios_sin_nombre[SIN_IDENTIFICAR],
        }


def ejecutar() -> ConnectorRunResult | None:
    """La pasada del carril diario del worker (``scheduler/jobs/daily_atom.py``)."""
    return ejecutar_sindicacion(PlacspContratosMenoresConnector)


def main(argv: list[str] | None = None) -> int:
    return main_sindicacion(PlacspContratosMenoresConnector, argv)


if __name__ == "__main__":
    raise SystemExit(main())
