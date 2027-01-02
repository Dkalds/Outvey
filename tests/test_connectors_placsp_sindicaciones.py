"""Conectores de las sindicaciones 1143 (contratos menores) y 1044 (agregadas) de PLACSP.

- Contratos menores (encendido): pasan la misma puerta tecnológica que PLACSP,
  pero **nunca entran como licitación abierta** —cerrados, sin plazo, fuera de
  Radar, listado y superficie pública—; sí con sus adjudicaciones, y sin ningún dato
  de un adjudicatario persona física. La clave es el número de la entrada: el de
  expediente se repite entre órganos y puede llevar un NIF.
- Agregadas (encendido): entran como oportunidades del universo tecnológico, con
  su namespace, y el dedupe las marca cuando el contrato ya entra por otra fuente.

El encendido, la URL y el ``--check`` comunes se prueban aquí también para la
1403 (``tests/test_connectors_placsp_consultas.py``). Las fixtures son recortes
reales de los feeds (``tests/fixtures/placsp_sindicaciones/README.md``).
"""

from __future__ import annotations

import re
import zipfile
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from lxml import etree

from config import settings
from db.repositories.aggregates import AggregateRepository
from db.repositories.licitaciones import LicitacionRepository
from db.repositories.ml_dataset import filas_pendientes_ml_tecnologias
from db.repositories.publico import PublicoRepository
from db.sql_fragments import UNIVERSO_CONTRATOS_MENORES, UNIVERSOS_TECNOLOGICOS
from db.upsert import Licitacion
from scraper import bulk_downloader
from scraper.atom_live import _is_allowed_url, _parse_feed_links
from scraper.codice_parser import parse_entry_unfiltered
from scraper.connectors import (
    FUERA_DE_ALCANCE,
    REGISTERED_SOURCES_BY_ID,
    sindicacion_placsp,
)
from scraper.connectors import placsp_agregadas as agregadas
from scraper.connectors import placsp_consultas as consultas
from scraper.connectors import placsp_menores as menores
from scraper.connectors.base import RawNotice, run_connector
from scraper.puerta_tecnologica import MOTIVO_CPV_TI, SenalTecnologica
from services.dedupe import natural_expediente
from shared.normalization import PERSONA_FISICA, SIN_IDENTIFICAR
from tests.conectores_comun import SINDICACIONES, entradas_atom, servir_feed

_FEED_MENORES = "contratos_menores_1143.atom"
_FEED_AGREGADAS = "agregadas_1044.atom"
_ATOM_NS = "{http://www.w3.org/2005/Atom}"
_NS = {
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cacext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2",
    "cbcext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2",
}


def _menores() -> menores.PlacspContratosMenoresConnector:
    return menores.PlacspContratosMenoresConnector(menores.URL_SINDICACION_1143)


def _agregadas() -> agregadas.PlacspAgregadasConnector:
    return agregadas.PlacspAgregadasConnector(agregadas.URL_SINDICACION_1044)


def _parsear(conector: Any, fichero: str) -> tuple[Any, list[Any]]:
    return conector, [conector.parse(raw) for raw in entradas_atom(fichero)]


# ── Contratos menores ────────────────────────────────────────────────────────

# Entradas de contratos_menores_1143.atom, por posición: 0 desarrollo evolutivo
# (keyword), 1 suscripción Gartner (CPV 72), 2 mantenimiento de Madrid (CPV 72,
# adjudicataria con NIF enmascarado), 3 ortoprótesis (sin señal) y 4-5 dos órganos
# distintos con el mismo ContractFolderID «1/2026» (sin señal).
_ID_PROMETEO = "placsp_menores:20774386"
_TITULO_FIJO = "Contrato menor de tecnología"


def test_un_contrato_menor_entra_cerrado_sin_plazo_y_fuera_del_universo_de_licitaciones():
    _, parseados = _parsear(_menores(), _FEED_MENORES)
    lic = parseados[0].licitacion

    assert lic.id_externo == _ID_PROMETEO
    assert lic.fuente == "placsp_menores"
    assert lic.analysis_universe == UNIVERSO_CONTRATOS_MENORES
    assert UNIVERSO_CONTRATOS_MENORES not in UNIVERSOS_TECNOLOGICOS
    assert lic.estado == "RES"
    assert lic.fecha_limite is None
    # La etiqueta normalizada es la columna que mete una fila en el listado, la
    # superficie pública y los KPIs: va vacía. La evidencia queda en keywords.
    assert lic.tecnologia is None
    assert "desarrollo evolutivo" in (lic.raw_keywords or "")
    assert lic.inclusion_reason == "contrato_menor_keyword"
    assert lic.filter_version
    assert [(a.licitacion_id, a.nif, a.nombre) for a in parseados[0].adjudicaciones] == [
        (_ID_PROMETEO, "B74197708", "PROMETEO INNOVATIONS S.L.")
    ]


def test_contratos_menores_pasan_la_misma_puerta_tecnologica_que_placsp():
    conector, parseados = _parsear(_menores(), _FEED_MENORES)

    assert parseados[3] is None  # suministro de ortoprótesis
    lic = parseados[1].licitacion
    assert lic.cpv == "72000000"
    assert lic.inclusion_reason == "contrato_menor_cpv_ti"
    assert lic.raw_keywords is None
    # La ortoprótesis y los dos «1/2026» (obras de un parque) no tienen señal.
    assert conector.contadores_de_descarte()["placsp_menores_sin_senal_tecnologica"] == 3


def _menor_adjudicado_a(
    nombre: str | None, nif: str | None, titulo: str | None = None
) -> RawNotice:
    """La primera entrada real con otro adjudicatario (y, si se da, otro título)."""
    raw = entradas_atom(_FEED_MENORES)[0]
    entry, _ = raw.payload
    [ganador] = entry.iter("{*}WinningParty")
    ganador.find("cac:PartyName/cbc:Name", _NS).text = nombre
    if nif is None:
        ganador.remove(ganador.find("cac:PartyIdentification", _NS))
    else:
        ganador.find("cac:PartyIdentification/cbc:ID", _NS).text = nif
    if titulo is not None:
        entry.find(f"{_ATOM_NS}title").text = titulo
        entry.find(".//cac:ProcurementProject/cbc:Name", _NS).text = titulo
    return raw


def test_una_sociedad_con_el_nif_enmascarado_se_guarda_sin_el():
    """``***3418**`` no identifica a nadie: el maestro fundiría empresas sin relación."""
    _, parseados = _parsear(_menores(), _FEED_MENORES)

    assert [(a.nombre, a.nif) for a in parseados[2].adjudicaciones] == [("GURETRUCK S.L.", None)]


@pytest.mark.parametrize(
    ("nombre", "nif", "guardado"),
    [
        ("INVENTADA PRUEBA, ANA", "12345678Z", PERSONA_FISICA),
        ("INVENTADA PRUEBA, ANA", "ES12345678Z", PERSONA_FISICA),
        ("INVENTADA PRUEBA, ANA", "X1234567L", PERSONA_FISICA),
        # Sin un DNI o un NIE enteros no se sabe, aunque lo parezca.
        ("INVENTADA PRUEBA, ANA", "12345678", SIN_IDENTIFICAR),
        ("INVENTADA PRUEBA, ANA", "***4567**", SIN_IDENTIFICAR),
        ("INVENTADA PRUEBA, ANA", "***4567*Z", SIN_IDENTIFICAR),
        ("INVENTADA PRUEBA, ANA", "K1234567L", SIN_IDENTIFICAR),
        ("INVENTADA PRUEBA, ANA", "0", SIN_IDENTIFICAR),
        ("INVENTADA PRUEBA, ANA", None, SIN_IDENTIFICAR),
        # Una comunidad de bienes se llama como sus comuneros, y una UTE puede ser de personas.
        ("ANA INVENTADA Y LUIS PRUEBA CB", "E12345674", SIN_IDENTIFICAR),
        ("UTE ANA INVENTADA PRUEBA - LUIS INVENTADO LOPEZ", "U67792143", SIN_IDENTIFICAR),
    ],
)
def test_de_quien_no_es_una_sociedad_no_sale_nada_del_conector(nombre, nif, guardado):
    conector = _menores()
    parsed = conector.parse(_menor_adjudicado_a(nombre, nif))

    [adj] = parsed.adjudicaciones
    assert (adj.nombre, adj.nif, adj.provincia, adj.nuts_code) == (guardado, None, None, None)
    # El contrato, su CPV y su importe, sí.
    assert (parsed.licitacion.titulo, parsed.licitacion.cpv) == (_TITULO_FIJO, "72000000")
    assert adj.importe_adjudicado == 12857.0
    contadores = conector.contadores_de_descarte()
    assert contadores["placsp_menores_persona_fisica"] == (guardado == PERSONA_FISICA)
    assert contadores["placsp_menores_sin_identificar"] == (guardado == SIN_IDENTIFICAR)
    assert "inventad" not in f"{parsed}".lower()


@pytest.mark.parametrize(
    "titulo",
    [
        "Desarrollo web. Ana Mª Inventada",
        "Desarrollo web. D. A. Inventada",
        "Desarrollo web. Li Bo",
        "Desarrollo web de DNI12345678Z",
        "Desarrollo web de 12 34 56 78 Z",
        "Desarrollo web",
    ],
)
@pytest.mark.parametrize("nif", ["12345678Z", "***4567**", None])
def test_el_titulo_de_una_persona_no_se_guarda(nif, titulo):
    """Tapar el nombre y el NIF siempre deja alguna forma de escribirlos."""
    parsed = _menores().parse(_menor_adjudicado_a("Ana María Inventada Prueba", nif, titulo))

    assert parsed.licitacion.titulo == _TITULO_FIJO
    # La evidencia son palabras del diccionario, no del título.
    assert parsed.licitacion.raw_keywords == "desarrollo web"


@pytest.mark.parametrize(
    ("otro", "quedan"),
    [
        ({"nombre": "Ana Inventada", "nif": "12345678Z"}, ["ACME S.L.", PERSONA_FISICA]),
        # Al que va sin nombre el parser no lo lee, y puede ser una persona.
        ({"nombre": None, "nif": "12345678Z"}, ["ACME S.L."]),
        (None, []),
    ],
)
def test_el_titulo_se_guarda_solo_si_todos_los_adjudicatarios_son_sociedades(otro, quedan):
    # «Uma» no está entre los nombres de pila que se reconocen.
    raw = _menor_adjudicado_a("ACME S.L.", "B12345674", "Desarrollo web. Uma Inventada")
    assert _menores().parse(raw).licitacion.titulo == "Desarrollo web. Uma Inventada"

    [ganador] = raw.payload[0].iter("{*}WinningParty")
    if otro is None:
        ganador.getparent().remove(ganador)
    else:
        segundo = deepcopy(ganador)
        segundo.find("cac:PartyName/cbc:Name", _NS).text = otro["nombre"]
        segundo.find("cac:PartyIdentification/cbc:ID", _NS).text = otro["nif"]
        ganador.addnext(segundo)
    parsed = _menores().parse(raw)

    assert [a.nombre for a in parsed.adjudicaciones] == quedan
    assert parsed.licitacion.titulo == _TITULO_FIJO


@pytest.mark.parametrize(
    "escrito",
    [
        "12345678Z",
        "12.345.678 Z",
        "12.345.678 - Z",
        "12 34 56 78 Z",
        "DNI12345678Z",
        "NIF12.345.678-Z",
        "nº12345678Z",
        "CM_12345678Z_26",
        "ES12345678Z",
        "1234567L",
        "X-1.234.567-L",
        "NIEX1234567L",
        "X 1 23 45 67 L",
    ],
)
def test_el_titulo_de_una_sociedad_no_lleva_el_nif_de_una_persona(escrito):
    titulo = f"Desarrollo web ({escrito}) 2026"
    parsed = _menores().parse(_menor_adjudicado_a("ACME S.L.", "B12345674", titulo))

    guardado = parsed.licitacion.titulo
    assert "[NIF]" in guardado
    assert "34567" not in re.sub(r"[\W_]", "", guardado)
    # Lo que no es un NIF se queda.
    assert guardado.startswith("Desarrollo web (")
    assert guardado.endswith(") 2026")


def test_el_titulo_de_una_sociedad_conserva_sus_numeros():
    """Un número de expediente no es un DNI."""
    titulo = "Desarrollo web 20260012, expediente 2026/001 y 12.345.678 Y OTROS"
    parsed = _menores().parse(_menor_adjudicado_a("ACME S.L.", "B12345674", titulo))

    assert parsed.licitacion.titulo == titulo


@pytest.mark.parametrize(
    "titulo",
    [
        "inscripción ana inventada prueba al eurobee congresso api 2026",
        "inscrip. esse 2026 ana inventada prueba",
        "inscripciones al congreso sec/26 para ana inventada y luis",
        "matricula de ana inventada prueba en el curso virtual, 60 horas lectivas,",
        "Matri\u0301cula de Ana Inventada en un curso",
        "Inscripció al curs de comptabilitat per a Ana Inventada",
        "Inscrición de Ana Inventada nas xornadas",
        "Ana Inventadaren izen-ematea ikastaroan",
        "Ana Inventadaren matrikula ikastaroan",
        "Lector de matrículas y matrícula de Ana Inventada en su curso",
        # Lo que necesita una persona concreta, aunque no se la nombre.
        "Material auditivo para alumno con necesidades auditivas especiales del IES Inventado",
        "Programa de lectura para alumna sorda",
        "Comunicador para un menor con TEA",
        "Tauleta per a un alumne amb necessitats de suport",
        "Comunicador para unha persoa con discapacidade",
        "Tableta behar bereziak dituen ikasle batentzat",
        "Desgaitasuna duen ikaslearentzako tableta",
        "Gafas para el paciente con número de expediente 0000",
        "Férula para paciente de Villainventada",
        "Tratamiento de la usuaria A.I.P. del centro",
        "Tablet para alumna con parálisis cerebral",
        "Audífonos para alumna hipoacúsica",
        "Tablet adaptada para alumno con baja visión",
        "Ordenador portátil para alumno con movilidad reducida",
        "Ordenador adaptado para empleada con discapacidad visual",
        "Equipo informático para funcionario con discapacidad",
        "Comunicador para alumno con TDAH",
        "Lector ocular para paciente con ELA",
        "Ordenador para alumno en silla de ruedas",
        # Sin el «para» delante, lo dice la necesidad.
        "Apoyo informático del alumno con parálisis cerebral",
        "Programari de suport: alumne amb baixa visió",
        "Ordenador do alumno con mobilidade reducida",
        "Puesto de trabajo de la empleada en silla de ruedas",
        "Equipo del menor en situación de desamparo",
        # Y con él, no hace falta decir cuál.
        "Carné de conducir para trabajador de la brigada",
        "Ordinador per a l'alumna de l'institut",
        "Ordenagailua ikasle batentzat",
        # Con su nombre: con tratamiento, o un nombre de pila y el apellido.
        "Ordenador portátil para D. Uma Inventada",
        "Servicios informáticos prestados por Dª Uma Inventada",
        "Portátil de la Sra. Inventada",
        "Licencia de ofimática para DOÑA UMA INVENTADA",
        "Licencia de ofimática para Juan Inventado Prueba",
        "Portal web para la concejala Ana Inventada",
        "suscripción a un asistente de ia 29/6/2026 ana mª inventada",
        "Formación en la nube de Francisco J. Inventado",
        "Licencia de ofimática, INVENTADA PRUEBA, ANA",
    ],
)
def test_el_titulo_que_habla_de_alguien_no_se_guarda_aunque_gane_una_sociedad(titulo):
    parsed = _menores().parse(_menor_adjudicado_a("ACME S.L.", "B12345674", titulo))

    assert parsed.licitacion.titulo == _TITULO_FIJO
    # Quién gana qué a quién se sigue viendo.
    assert [(a.nombre, a.nif) for a in parsed.adjudicaciones] == [("ACME S.L.", "B12345674")]


@pytest.mark.parametrize(
    "titulo",
    [
        "Aplicación para la inscripción registral de bienes",
        "Adquisición de lector de matrículas para garaje subterráneo",
        "Tres cámaras de lectura automática de matrículas (LPR/ANPR)",
        "Suscripción a una base de datos y transcripción de actas",
        "Portal para alumnado con necesidades educativas especiales",
        "Aplicación para los pacientes del hospital",
        "Portal del paciente y app para el paciente crónico",
        "Monitores de habitaciones de paciente sala B24",
        "Licencias de usuario con soporte y estudio de usuario, necesidades y costes",
        "Contrato menor que necesita el servicio para personas con discapacidad",
        "Observatorio de la persona con discapacidad",
        "Plataforma per a alumnes amb necessitats educatives",
        "Web para persoas con discapacidade",
        "Desgaitasuna duten ikasleak eta ikasle batzuk",
        "Certificados electrónicos de empleado público",
        "Servicio de alerta al funcionario a través de whatsapp",
        "Portátiles para alumnos, para alumno/as y para el alumnado con movilidad reducida",
        "Ordenagailuak ikasleentzat eta ikasle batzuentzat",
        "Jornada de paciente experto y licencias de usuario en la nube",
        "Luminarias para un menor consumo",
        "Licencias al amparo de la Disposición Adicional Novena, del 1 de julio al 1 de agosto",
        "Programari en el marc del projecte i acord marc per al manteniment",
        "Sistemas de I+D Avanzada para la D.T. de Comercio, a través de la D. A. 9ª",
    ],
)
def test_el_titulo_que_no_habla_de_nadie_se_conserva(titulo):
    parsed = _menores().parse(_menor_adjudicado_a("ACME S.L.", "B12345674", titulo))

    assert parsed.licitacion.titulo == titulo


def test_de_un_menor_no_se_guarda_mas_texto_libre_que_el_titulo():
    """El resumen, la prórroga, los criterios, el contacto y el resultado los escribe el órgano."""
    suyo, telefono = "Ana Inventada Prueba, DNI 12345678Z", "955 00 00 01"
    raw = _menor_adjudicado_a("ACME S.L.", "B12345674")
    entry, _ = raw.payload
    entry.find(f"{_ATOM_NS}summary").text += f"; {suyo}"
    [carpeta] = entry.xpath("./cacext:ContractFolderStatus", namespaces=_NS)

    def _texto(padre, *ruta):
        for nombre in ruta[:-1]:
            padre = etree.SubElement(padre, etree.QName(_NS["cac"], nombre))
        etree.SubElement(padre, etree.QName(_NS["cbc"], ruta[-1])).text = suyo

    proyecto = carpeta.find("cac:ProcurementProject", _NS)
    _texto(proyecto, "ContractExtension", "OptionValidityPeriod", "Description")
    _texto(carpeta, "TenderingTerms", "AwardingTerms", "AwardingCriteria", "Description")
    _texto(carpeta, "TenderingTerms", "FundingProgram")
    _texto(carpeta, "TenderingTerms", "AllowedSubcontractTerms", "Description")
    for nodo in carpeta.iterfind(".//cac:Contact", _NS):
        nodo.getparent().remove(nodo)
    parte = carpeta.find("cacext:LocatedContractingParty/cac:Party", _NS)
    contacto = etree.SubElement(parte, etree.QName(_NS["cac"], "Contact"))
    etree.SubElement(contacto, etree.QName(_NS["cbc"], "Telephone")).text = telefono
    for nodo in carpeta.iterfind("cac:TenderResult/cbc:Description", _NS):
        nodo.getparent().remove(nodo)
    _texto(carpeta.find("cac:TenderResult", _NS), "Description")
    desierto = etree.SubElement(carpeta, etree.QName(_NS["cac"], "TenderResult"))
    etree.SubElement(desierto, etree.QName(_NS["cbc"], "ResultCode")).text = "3"
    _texto(desierto, "Description")
    # El parser los lee: lo que se prueba es que el conector no los deja pasar.
    leida = parse_entry_unfiltered(entry)
    assert leida.prorroga_descripcion == suyo
    assert leida.condiciones is not None
    assert leida.condiciones.criterios[0].descripcion == suyo
    assert leida.fondos_programa == leida.subcontratacion == suyo
    assert leida.contacto is not None
    assert leida.contacto.telefono == telefono

    parsed = _menores().parse(raw)

    assert parsed.adjudicaciones[0].nombre == "ACME S.L."
    assert [r.motivo for r in parsed.sin_adjudicar] == ["desierto"]
    todo = f"{parsed}".lower()
    assert "inventada" not in todo
    assert "12345678" not in todo
    assert telefono not in todo


@pytest.mark.parametrize("nif", ["***4567**", None, "B12345674"])
def test_el_numero_de_expediente_no_sale_del_conector(nif, monkeypatch):
    """Puede llevar el NIF de quien cobra, aunque el feed lo enmascare, o el de un tercero."""
    registro = MagicMock()
    monkeypatch.setattr("scraper.codice_parser.log", registro)
    raw = _menor_adjudicado_a("Inventada Prueba, Ana", nif)
    raw.payload[0].find(".//cbc:ContractFolderID", _NS).text = "CM/2026/12345678Z"
    # Una fecha imposible es lo que el parser de adjudicaciones escribe en el log con la clave.
    raw.payload[0].find(".//cac:TenderResult/cbc:AwardDate", _NS).text = "0025-07-18"
    parsed = _menores().parse(raw)

    assert parsed.licitacion.id_externo == _ID_PROMETEO
    registro.warning.assert_called_once()
    assert registro.warning.call_args.kwargs["licitacion_id"] == _ID_PROMETEO
    assert "12345678" not in f"{parsed} {registro.mock_calls}"


@pytest.mark.parametrize(
    ("nombre", "nif", "guardado"),
    [
        ("PROMETEO INNOVATIONS S.L.", "B74197708", "B74197708"),
        # Un CIF válido basta: hay asociaciones y cooperativas sin forma en el nombre.
        ("Asturias Forestal", "F33462326", "F33462326"),
        ("Amazon EU SARL", "LU20260743", None),
    ],
)
def test_una_sociedad_conserva_el_nombre(nombre, nif, guardado):
    [adj] = _menores().parse(_menor_adjudicado_a(nombre, nif)).adjudicaciones

    assert adj.nombre == nombre
    if guardado:
        assert adj.nif == guardado


@pytest.mark.parametrize(
    ("estado", "guardado", "por_defecto"), [(None, "RES", 1), ("PUB", "RES", 1), ("ADJ", "ADJ", 0)]
)
def test_un_contrato_menor_con_plazo_vivo_se_guarda_cerrado_y_sin_plazo(
    estado, guardado, por_defecto
):
    """Lo que lo mantiene fuera del Radar no puede depender de que el feed lo diga.

    El feed real los trae todos cerrados y sin plazo; el caso que el conector debe
    resistir se fabrica sobre una entrada real.
    """
    raw = entradas_atom(_FEED_MENORES)[0]
    entry, _ = raw.payload
    [carpeta] = entry.xpath("./cacext:ContractFolderStatus", namespaces=_NS)
    codigo = carpeta.find("cbcext:ContractFolderStatusCode", _NS)
    if estado is None:
        carpeta.remove(codigo)
        # El parser cae al «Estado: …» del resumen cuando falta el código.
        resumen = entry.find(f"{_ATOM_NS}summary")
        resumen.text = resumen.text.split("; Estado:")[0]
    else:
        codigo.text = estado
    periodo = etree.SubElement(
        carpeta.find("cac:TenderingProcess", _NS),
        etree.QName(_NS["cac"], "TenderSubmissionDeadlinePeriod"),
    )
    etree.SubElement(periodo, etree.QName(_NS["cbc"], "EndDate")).text = "2099-11-15"
    etree.SubElement(periodo, etree.QName(_NS["cbc"], "EndTime")).text = "12:00:00"

    conector = _menores()
    lic = conector.parse(raw).licitacion

    assert (lic.estado, lic.fecha_limite) == (guardado, None)
    contadores = conector.contadores_de_descarte()
    assert contadores["placsp_menores_estado_cerrado_por_defecto"] == por_defecto


@pytest.mark.parametrize("id_atom", ["", "https://contrataciondelestado.es/sindicacion/otra/x"])
def test_una_entrada_sin_su_numero_se_descarta_y_se_cuenta(id_atom):
    raw = entradas_atom(_FEED_MENORES)[0]
    raw.payload[0].find(f"{_ATOM_NS}id").text = id_atom

    conector = _menores()
    assert conector.parse(raw) is None
    assert conector.contadores_de_descarte()["placsp_menores_sin_id_de_entrada"] == 1


@pytest.mark.parametrize(
    ("id_externo", "expediente"),
    [
        # Con el número de la entrada, o con el órgano, el dedupe no casa un menor o
        # una consulta con la licitación de otro órgano de igual expediente.
        (_ID_PROMETEO, "20774386"),
        ("placsp_consultas:21261630169923:1/2026", "21261630169923:1/2026"),
        # Sin él, casa la agregada con la misma fila de otra fuente.
        ("placsp_agregadas:935078:EXP-2026-77", "EXP-2026-77"),
        ("placsp_agregadas:EXP-2026-77", "EXP-2026-77"),
    ],
)
def test_el_expediente_natural_de_cada_sindicacion(id_externo, expediente):
    assert natural_expediente(id_externo) == expediente


# ── Agregadas ────────────────────────────────────────────────────────────────

# Entradas de agregadas_1044.atom, por posición: 0 equipos informáticos de los
# Mercados de Abastecimientos de Barcelona (adjudicada, pliegos en
# contractaciopublica.cat), 1 desarrollo del Ajuntament de Blanes (abierta,
# pliegos en contractaciopublica.cat), 2 consultoría ENS de Bilbao (pliegos en
# contratacion.euskadi.eus), 3 mantenimiento de aplicaciones (3 lotes) y 4
# renovación de parques infantiles (sin señal).
_ID_BLANES = "placsp_agregadas:935078:2026/15089Q"
_URL_PLIEGOS_BLANES = [
    "https://contractaciopublica.cat/portal-api/descarrega-document/"
    "302714374/40DCD47D23683DB60DC13F15ABFA3B76",
    "https://contractaciopublica.cat/portal-api/descarrega-document/"
    "302716409/A83F34003DF26B0BF9387936F0C09BE3",
]


def test_una_licitacion_agregada_entra_como_oportunidad_con_su_namespace():
    _, parseadas = _parsear(_agregadas(), _FEED_AGREGADAS)
    lic = parseadas[1].licitacion

    # Acotada por el órgano de agregadas (`ID_OC_PLAT`), como la del feed principal.
    assert lic.id_externo == _ID_BLANES
    assert lic.organo_ref_fuente == "935078"
    assert lic.fuente == "placsp_agregadas"
    assert lic.analysis_universe == "technology_observed"
    assert lic.estado == "PUB"
    assert lic.fecha_limite is not None and lic.fecha_limite.startswith("2026-11-09")
    assert lic.tecnologia == "DESARROLLO"


def test_de_una_agregada_se_guardan_los_pliegos_de_las_plataformas_autonomicas():
    """En el feed real **ninguna** referencia apunta a PLACSP."""
    conector, parseadas = _parsear(_agregadas(), _FEED_AGREGADAS)
    blanes, bilbao = parseadas[1], parseadas[2]

    assert [d.uri for d in blanes.documentos] == _URL_PLIEGOS_BLANES
    assert len(bilbao.documentos) == 2
    assert all(d.uri.startswith("https://www.contratacion.euskadi.eus/") for d in bilbao.documentos)
    assert conector.contadores_de_descarte()["placsp_agregadas_documentos_de_otro_host"] == 0


def test_de_una_agregada_no_se_guardan_los_pliegos_de_un_host_fuera_de_la_allowlist(monkeypatch):
    """El descargador los rechazaría en cada pasada."""
    monkeypatch.setattr(settings, "DOCUMENT_ALLOWED_HOSTS", "contractaciopublica.cat")
    conector, parseadas = _parsear(_agregadas(), _FEED_AGREGADAS)

    assert parseadas[2].documentos == []
    assert conector.contadores_de_descarte()["placsp_agregadas_documentos_de_otro_host"] == 2


def test_las_agregadas_pasan_el_filtro_de_tecnologia_de_placsp():
    conector, parseadas = _parsear(_agregadas(), _FEED_AGREGADAS)

    assert parseadas[4] is None  # parques infantiles
    assert all(p is not None for p in parseadas[:4])
    assert parseadas[0].licitacion.id_externo == "placsp_agregadas:16191149:AM2024.01ACM_BAM1L2"
    contadores = conector.contadores_de_descarte()
    assert contadores["placsp_agregadas_fuera_de_universo"] == 1
    # Todas traen `ID_OC_PLAT`: ningún descarte ni respaldo por el órgano.
    assert contadores["placsp_agregadas_sin_identificador_de_organo"] == 0
    assert contadores["placsp_agregadas_organo_por_respaldo_dir3"] == 0

    con_lotes = parseadas[3]
    assert [lote.licitacion_id for lote in con_lotes.lotes] == [con_lotes.licitacion.id_externo] * 3


# ── Encendido, URL y --check de las tres sindicaciones ───────────────────────


@pytest.mark.parametrize(
    ("variable", "por_defecto"),
    [
        # `config/` no importa `scraper/`: el literal se copia y aquí se ata.
        ("PLACSP_MENORES_ATOM_URL", menores.URL_SINDICACION_1143),
        ("PLACSP_CONSULTAS_ATOM_URL", consultas.URL_SINDICACION_1403),
        ("PLACSP_AGREGADAS_ATOM_URL", agregadas.URL_SINDICACION_1044),
    ],
)
def test_las_tres_estan_encendidas_por_defecto(variable, por_defecto):
    assert type(settings).model_fields[variable].default == por_defecto


@pytest.mark.parametrize(
    ("modulo", "variable", "valor"),
    [
        (menores, "PLACSP_MENORES_ATOM_URL", ""),
        (consultas, "PLACSP_CONSULTAS_ATOM_URL", ""),
        (agregadas, "PLACSP_AGREGADAS_ATOM_URL", ""),
        # El workflow rellena la variable vacía con la URL: `off` es como se apaga allí.
        (agregadas, "PLACSP_AGREGADAS_ATOM_URL", "off"),
        (consultas, "PLACSP_CONSULTAS_ATOM_URL", "off"),
        (menores, "PLACSP_MENORES_ATOM_URL", "off"),
    ],
)
def test_apagada_la_fuente_se_declara_disabled_y_no_descarga(modulo, variable, valor, monkeypatch):
    llamadas = servir_feed(monkeypatch, _FEED_AGREGADAS)
    apagar = MagicMock()
    monkeypatch.setattr("scraper.connectors.base.record_source_disabled", apagar)
    monkeypatch.setattr(settings, variable, valor)

    assert modulo.ejecutar() is None

    apagar.assert_called_once()
    assert apagar.call_args.args == (modulo.SOURCE_ID,)
    assert variable in apagar.call_args.kwargs["motivo"]
    assert llamadas == []


@pytest.mark.parametrize("modulo", [menores, consultas, agregadas])
def test_estan_registradas_como_opcionales(modulo):
    fuente = REGISTERED_SOURCES_BY_ID[modulo.SOURCE_ID]

    assert fuente.estado == "opcional"
    assert fuente.modulo == modulo.__name__
    # El alcance se publica en `/cobertura`: encendida, no puede decir que no ingiere.
    assert "apagad" not in fuente.alcance.lower()


def test_los_contratos_menores_siguen_fuera_de_alcance_como_oportunidad():
    [excluidos] = [a for a in FUERA_DE_ALCANCE if "menores" in a.ambito.lower()]
    assert "placsp_menores" in excluidos.motivo


@pytest.mark.parametrize(
    ("url", "ruta", "fichero"),
    [
        (
            menores.URL_SINDICACION_1143,
            "sindicacion_1143/contratosMenoresPerfilesContratantes",
            _FEED_MENORES,
        ),
        (
            agregadas.URL_SINDICACION_1044,
            "sindicacion_1044/PlataformasAgregadasSinMenores",
            _FEED_AGREGADAS,
        ),
        (
            consultas.URL_SINDICACION_1403,
            "sindicacion_1403/CPM_SectorPublico",
            "consultas_1403.atom",
        ),
    ],
)
def test_la_url_documentada_y_la_siguiente_pagina_pasan_la_guarda_de_hosts(url, ruta, fichero):
    assert url == f"https://contrataciondelsectorpublico.gob.es/sindicacion/{ruta}.atom"
    assert _is_allowed_url(url)

    # El feed pagina con ``rel="next"`` hacia el host histórico.
    siguiente = _parse_feed_links(etree.fromstring((SINDICACIONES / fichero).read_bytes()))
    assert siguiente is not None
    assert siguiente.startswith(f"https://contrataciondelestado.es/sindicacion/{ruta}_")
    assert _is_allowed_url(siguiente)


@pytest.mark.parametrize(
    "url",
    ["https://evil.example/sindicacion.atom", "ftp://contrataciondelsectorpublico.gob.es/x.atom"],
)
def test_una_url_fuera_de_placsp_se_rechaza(url):
    with pytest.raises(ValueError, match="PLACSP"):
        agregadas.PlacspAgregadasConnector(url)


def test_el_fetch_lee_la_url_configurada_desde_el_cursor(monkeypatch):
    """Con el etag guardado, un 304 termina la pasada sin descargar la primera página."""
    llamadas = servir_feed(monkeypatch, _FEED_MENORES)
    conector = _menores()
    cursor = {
        "last_seen_updated": "2026-10-10T00:00:00+02:00",
        "etag": '"e0"',
        "last_modified": "Mon, 10 Nov 2026 08:00:00 GMT",
    }

    assert len(list(conector.fetch(cursor))) == 6

    assert llamadas == [
        {
            **cursor,
            "start_url": menores.URL_SINDICACION_1143,
            "presupuesto_s": sindicacion_placsp.PRESUPUESTO_ATOM_S,
        }
    ]
    assert conector.new_cursor() == {
        "last_seen_updated": "2026-10-24T02:06:27.847+02:00",
        "etag": '"e1"',
        "last_modified": None,
    }


@pytest.mark.parametrize(
    ("modulo", "url", "fichero", "admitidas"),
    [
        (agregadas, agregadas.URL_SINDICACION_1044, _FEED_AGREGADAS, 4),
        (consultas, consultas.URL_SINDICACION_1403, "consultas_1403.atom", 3),
    ],
)
def test_check_valida_la_primera_pagina_sin_escribir(
    modulo, url, fichero, admitidas, monkeypatch, tmp_path
):
    contenido = (SINDICACIONES / fichero).read_bytes()
    registro = MagicMock()
    descarga = MagicMock(return_value=MagicMock(content=contenido))
    monkeypatch.setattr(sindicacion_placsp, "log", registro)
    monkeypatch.setattr("scraper.atom_live.fetch_atom_page", descarga)
    monkeypatch.setattr(
        "scraper.connectors.base.run_connector",
        lambda *a, **k: pytest.fail("--check no puede ingerir"),
    )
    volcado = tmp_path / "muestra.atom"

    assert modulo.main(["--check", "--dump", str(volcado)]) == 0

    descarga.assert_called_once()
    assert descarga.call_args.args == (url,)
    [informe] = [c.kwargs for c in registro.info.call_args_list if c.args == ("sindicacion_check",)]
    assert (informe["entradas"], informe["admitidas"]) == (5, admitidas)
    assert volcado.read_bytes() == contenido


def test_check_cuenta_la_entry_que_falla_y_sigue(monkeypatch):
    """Sin base de datos falla la de otro sector, y la URL se valida igual."""
    contenido = (SINDICACIONES / "consultas_1403.atom").read_bytes()
    registro = MagicMock()
    monkeypatch.setattr(sindicacion_placsp, "log", registro)
    monkeypatch.setattr(
        "scraper.atom_live.fetch_atom_page", MagicMock(return_value=MagicMock(content=contenido))
    )
    parse = MagicMock(side_effect=[RuntimeError("sin DATABASE_URL"), None, None, None, MagicMock()])
    monkeypatch.setattr(consultas.PlacspConsultasConnector, "parse", parse)

    assert consultas.main(["--check"]) == 0
    [informe] = [c.kwargs for c in registro.info.call_args_list if c.args == ("sindicacion_check",)]
    assert (informe["entradas"], informe["admitidas"], informe["errores"]) == (5, 1, 1)


# ── Recorrido real contra Postgres ───────────────────────────────────────────


def test_integration_los_menores_no_aparecen_como_licitaciones_y_si_como_adjudicaciones(
    db, monkeypatch
):
    servir_feed(monkeypatch, _FEED_MENORES)
    resultado = run_connector(_menores())

    assert (resultado.parsed, resultado.descartadas, resultado.errores) == (3, 3, 0)
    with db.connect_read() as c:
        filas = c.execute(
            "SELECT id_externo, estado, fecha_limite, tecnologia FROM licitaciones "
            "WHERE fuente = 'placsp_menores' ORDER BY id_externo"
        ).fetchall()
        adjudicaciones = c.execute(
            "SELECT licitacion_id, nif, empresa_id IS NOT NULL FROM adjudicaciones "
            "ORDER BY licitacion_id"
        ).fetchall()
    assert all(f[1] in ("RES", "ADJ") and f[2] is None and f[3] is None for f in filas)
    # Entran enlazadas a su empresa; la primera, por el nombre: su NIF viene enmascarado.
    assert [tuple(a) for a in adjudicaciones] == [
        ("placsp_menores:20762833", None, True),
        (_ID_PROMETEO, "B74197708", True),
        ("placsp_menores:20774806", "B84184217", True),
    ]
    assert [f[0] for f in filas] == [a[0] for a in adjudicaciones]

    ids = {f[0] for f in filas}
    radar = AggregateRepository().scoring_candidates(hoy_iso=date.today().isoformat())
    assert not ids & {str(r["id_externo"]) for r in radar}
    listado, _ = LicitacionRepository().list_paginated(limit=100)
    assert not ids & {str(r["id_externo"]) for r in listado}
    assert [PublicoRepository().ficha(id_externo) for id_externo in ids] == [None] * 3
    # Sin exigir etiqueta es como busca la tool del MCP.
    buscado, _ = LicitacionRepository().search_advanced(solo_con_tecnologia=False, estado=["RES"])
    assert not ids & {str(r["id_externo"]) for r in buscado}
    # Los pasos que ponen etiqueta no los ven: con una, entrarían en el radar.
    assert filas_pendientes_ml_tecnologias() == []


def _ingerir_menor(monkeypatch, dia: int, nombre: str | None, nif: str | None, titulo: str) -> None:
    """Una pasada que trae la versión de ese día del mismo contrato."""
    raw = _menor_adjudicado_a(nombre, nif, titulo)
    entry, _ = raw.payload
    entry.find(".//cbc:ContractFolderID", _NS).text = "CM/2026/12345678Z"
    raw.payload = (entry, f"2026-12-{dia:02}T10:00:00+01:00")
    conector = _menores()
    monkeypatch.setattr(conector, "fetch", lambda cursor: iter([raw]))
    resultado = run_connector(conector)
    assert (resultado.parsed, resultado.errores) == (1, 0)


def _enlace_e_historial(db) -> tuple[object, list[str]]:
    with db.connect_read() as c:
        adjudicacion = c.execute("SELECT empresa_id FROM adjudicaciones").fetchone()
        historial = c.execute("SELECT snapshot_json FROM licitaciones_history ORDER BY id")
        return adjudicacion and adjudicacion[0], [str(f[0]) for f in historial.fetchall()]


@pytest.mark.parametrize("corregida", [False, True], ids=["primera", "correccion"])
@pytest.mark.parametrize(
    ("publicado", "guardado"), [("12345678Z", PERSONA_FISICA), ("***4567**", SIN_IDENTIFICAR)]
)
def test_integration_de_una_persona_fisica_no_queda_rastro_en_ninguna_tabla(
    db, monkeypatch, publicado, guardado, corregida
):
    """Ni al entrar, ni al corregir un contrato que figuraba a nombre de una sociedad."""
    nif, apellido = "12345678Z", "Inventada"
    if corregida:
        # «Uma» no está entre los nombres de pila que se reconocen: el título se guardó.
        _ingerir_menor(monkeypatch, 1, "ACME S.L.", None, f"Desarrollo web. Uma {apellido}")
        _ingerir_menor(monkeypatch, 2, "ACME S.L.", None, f"Desarrollo web de Uma {apellido}")
        empresa_id, historial = _enlace_e_historial(db)
        assert empresa_id is not None
        assert [apellido in h for h in historial] == [True]
    titulo = f"Desarrollo evolutivo de A. {apellido} (DNI{nif})"
    _ingerir_menor(monkeypatch, 3, f"{apellido} Prueba, Ana", publicado, titulo)

    with db.connect_read() as c:
        tablas = [
            str(f[0])
            for f in c.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'"
            ).fetchall()
        ]
        con_rastro = [
            t
            for t in tablas
            if c.execute(
                # El nombre sale del catálogo de la propia base.
                f'SELECT 1 FROM "{t}" f WHERE f::text ILIKE %s OR f::text ILIKE %s LIMIT 1',  # noqa: S608
                (f"%{apellido}%", f"%{nif}%"),
            ).fetchone()
        ]
        adjudicacion = c.execute(
            "SELECT nombre, nif, importe_adjudicado, empresa_id FROM adjudicaciones"
        ).fetchone()
    assert {"failed_extractions", "licitaciones", "empresas"} <= set(tablas)
    assert con_rastro == []
    # El contrato queda con su importe, y quien lo cobra no es ninguna empresa: tampoco la
    # que figuraba antes, con la misma clave (sin NIF y por el mismo importe).
    assert adjudicacion is not None
    assert tuple(adjudicacion) == (guardado, None, 12857.0, None)


def test_integration_si_el_ganador_llega_sin_nombre_la_sociedad_anterior_no_se_queda(
    db, monkeypatch
):
    _ingerir_menor(monkeypatch, 1, "ACME S.L.", "B12345674", "Desarrollo web")
    _ingerir_menor(monkeypatch, 2, None, "B12345674", "Desarrollo web")

    with db.connect_read() as c:
        titulos = [f[0] for f in c.execute("SELECT titulo FROM licitaciones").fetchall()]
        adjudicaciones = c.execute("SELECT nombre FROM adjudicaciones").fetchall()
    assert (titulos, adjudicaciones) == ([_TITULO_FIJO], [])


def test_integration_dos_menores_con_el_mismo_expediente_de_distinto_organo_conviven(
    db, monkeypatch
):
    """327 de 9.563 ContractFolderID los usan varios órganos: ``ON CONFLICT(id_externo)`` no los funde."""
    # Ninguno de los dos «1/2026» pasa la puerta: se abre, que lo probado es la clave.
    monkeypatch.setattr(
        "scraper.puerta_tecnologica.senal_tecnologica",
        lambda *a, **k: SenalTecnologica(motivo=MOTIVO_CPV_TI),
    )
    servir_feed(monkeypatch, _FEED_MENORES)
    for _ in range(2):
        run_connector(_menores())

    with db.connect_read() as c:
        filas = c.execute(
            "SELECT l.id_externo, a.nif FROM licitaciones l "
            "JOIN adjudicaciones a ON a.licitacion_id = l.id_externo "
            "WHERE l.id_externo = ANY(%s) ORDER BY 1",
            (["placsp_menores:20721136", "placsp_menores:20762861"],),
        ).fetchall()
        total = c.execute("SELECT count(*) FROM licitaciones").fetchone()
    # Cada adjudicación cuelga de la suya, y la segunda pasada no duplica nada.
    assert [tuple(f) for f in filas] == [
        ("placsp_menores:20721136", "B95970810"),
        ("placsp_menores:20762861", "F33462326"),
    ]
    assert total[0] == 6


def test_integration_una_agregada_que_ya_entra_por_pscp_queda_marcada_como_duplicada(
    db, monkeypatch
):
    # La de Blanes es la abierta con pareja; la del mantenimiento de aplicaciones
    # (3 lotes), abierta también, no la tiene.
    blanes = _parsear(_agregadas(), _FEED_AGREGADAS)[1][1].licitacion
    db.upsert_licitaciones_with_history(
        [
            Licitacion(
                id_externo="pscp:2026/15089Q",
                titulo=blanes.titulo,
                organo_contratacion=blanes.organo_contratacion,
                cpv=blanes.cpv,
                estado="PUB",
                fuente="pscp",
                tecnologia="DESARROLLO",
                # Sin importe ni descripción larga no se publicaría, y no puede tapar a la otra.
                importe=blanes.importe,
                # La canónica entre dos fuentes no PLACSP es la publicada antes.
                fecha_publicacion="2020-01-01",
            )
        ],
        source="pscp",
    )
    servir_feed(monkeypatch, _FEED_AGREGADAS)

    resultado = run_connector(_agregadas())

    assert (resultado.parsed, resultado.descartadas) == (4, 1)
    with db.connect_read() as c:
        marca = c.execute(
            "SELECT canonical_id, status FROM licitaciones_duplicados WHERE licitacion_id = %s",
            (_ID_BLANES,),
        ).fetchone()
        documentos = c.execute(
            "SELECT uri FROM documentos WHERE licitacion_id = %s ORDER BY uri", (_ID_BLANES,)
        ).fetchall()
    assert marca is not None
    assert tuple(marca) == ("pscp:2026/15089Q", "confirmed")
    assert [d[0] for d in documentos] == _URL_PLIEGOS_BLANES
    # La que no tiene pareja es una oportunidad del Radar; la duplicada, no. El
    # plazo de las dos es de noviembre de 2026: se mira el día de la muestra.
    radar = {
        str(r["id_externo"]) for r in AggregateRepository().scoring_candidates(hoy_iso="2026-10-24")
    }
    assert "placsp_agregadas:207:09-7-9.02-0016/2026" in radar
    assert _ID_BLANES not in radar


# ── Histórico de agregadas desde los ZIP mensuales ───────────────────────────


@pytest.fixture()
def zip_1044(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """``download_month`` sirve un ZIP con la fixture de la 1044."""
    destino = tmp_path / "placsp_agregadas_202610.zip"
    with zipfile.ZipFile(destino, "w") as zf:
        zf.writestr("agregadas.atom", (SINDICACIONES / _FEED_AGREGADAS).read_bytes())
    descarga = MagicMock(return_value=destino)
    monkeypatch.setattr("scraper.bulk_downloader.download_month", descarga)
    return descarga


def test_el_historico_lee_el_zip_de_la_1044_y_no_toca_el_cursor(zip_1044, monkeypatch):
    monkeypatch.setattr("db.repositories.dedupe.filas_por_id", lambda ids: [])
    conector = agregadas.PlacspAgregadasHistorico(2026, 10)

    parseadas = [conector.parse(raw) for raw in conector.fetch(None)]

    zip_1044.assert_called_once_with(
        2026, 10, url_template=agregadas.URL_ZIP_1044, prefijo="placsp_agregadas"
    )
    # Lo mismo que el feed: cuatro admitidas y los parques infantiles fuera.
    assert [p and p.licitacion.fuente for p in parseadas] == ["placsp_agregadas"] * 4 + [None]
    assert conector.new_cursor() is None


def test_el_historico_no_pisa_lo_que_ya_existe(zip_1044, monkeypatch):
    """El ZIP no trae ``<updated>``: su versión puede ser más vieja que la del feed."""
    monkeypatch.setattr(
        "db.repositories.dedupe.filas_por_id", lambda ids: [{"id_externo": i} for i in ids]
    )
    conector = agregadas.PlacspAgregadasHistorico(2026, 10)

    assert [conector.parse(raw) for raw in conector.fetch(None)] == [None] * 5
    assert conector.contadores_de_descarte()["placsp_agregadas_ya_existian"] == 4


def test_el_historico_recorre_los_meses_del_mas_nuevo_al_mas_viejo(monkeypatch):
    vistos: list[tuple[int, int]] = []
    monkeypatch.setattr(
        "scraper.connectors.base.run_connector",
        lambda conector: vistos.append((conector.year, conector.month)),
    )

    agregadas.ejecutar_historico("2026-08", "2026-10")

    assert vistos == [(2026, 10), (2026, 9), (2026, 8)]


def test_download_month_descarga_la_plantilla_que_se_le_da(tmp_path, monkeypatch):
    pedidas: list[tuple[str, str]] = []
    monkeypatch.setattr(settings, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(bulk_downloader.time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        bulk_downloader, "_download", lambda url, dest: pedidas.append((url, dest.name)) or dest
    )

    bulk_downloader.download_month(
        2026, 9, url_template=agregadas.URL_ZIP_1044, prefijo="placsp_agregadas"
    )

    # El mismo patrón de URL que la 643.
    assert pedidas == [
        (
            "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1044/"
            "PlataformasAgregadasSinMenores_202609.zip",
            "placsp_agregadas_202609.zip",
        )
    ]


def test_integration_el_historico_escribe_lo_que_falta_y_respeta_lo_que_hay(db, zip_1044):
    # La de Blanes ya la trajo el feed, con un título que el ZIP no tiene.
    db.upsert_licitaciones_with_history(
        [Licitacion(id_externo=_ID_BLANES, titulo="Versión del feed", fuente="placsp_agregadas")],
        source="placsp_agregadas",
    )

    resultado = run_connector(agregadas.PlacspAgregadasHistorico(2026, 10))

    assert resultado.parsed == 3
    with db.connect_read() as c:
        titulos = dict(c.execute("SELECT id_externo, titulo FROM licitaciones").fetchall())
    assert titulos[_ID_BLANES] == "Versión del feed"
    assert len(titulos) == 4
    assert db.get_cursor("placsp_agregadas") is None
