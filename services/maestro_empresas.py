"""El grupo y el nombre de cada empresa del maestro, al día en cada pasada.

Los dos los decide quien compite hoy, no quien ganó el contrato entonces: la resolución
(``services.entity_resolution``) da de alta una ficha con el primer nombre que ve, y
hasta el 2027-01-02 ahí se quedaba. NTT DATA figuraba como «EVERIS SPAIN», e Indra o
Telefónica competían contra sí mismas, cada sociedad por su lado.

Idempotente: :func:`poner_al_dia` corre tras cada resolución y solo escribe lo que cambia.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import timedelta
from itertools import groupby
from types import MappingProxyType

from db.empresas import NombreVisto, aplicar_grupos, en_transaccion, nombres_recientes, renombrar
from observability.logging import get_logger
from shared.dates import hoy_peninsular
from shared.normalization import normalize_company, parse_ute_members

log = get_logger(__name__)

#: Las sociedades de cada grupo, por NIF. Regla para añadir una: el NIF y el nombre salen
#: de nuestra base, y que es del grupo lo dice su razón social o una fuente pública, que
#: se deja al lado. Ante la duda, fuera: sumar de más no se ve. Una UTE no es de ningún
#: grupo aunque su NIF aparezca aquí. Comprobado el 2027-01-02.
#:
#: Cuenta el grupo de hoy: lo que ganó una sociedad antes de que la compraran suma con él.
_SOCIEDADES: Mapping[str, tuple[str, ...]] = {
    "Accenture": (
        "B79217790",  # Accenture, S.L.
        "A80949175",  # Accenture Outsourcing Services
        # Tecnilógica Ecosistemas, comprada en 2016:
        # telecomtv.com/content/iot/accenture-acquires-tecnil-gica-to-scale-its-open-source-digital-skills-in-spain-22911
        "A28963767",
    ),
    "Atos": (
        "B85908093",  # Atos IT Solutions and Services Iberia
        "B44676799",  # Atos Holding Iberia
        "A28240752",  # Atos Spain
        "A38616579",  # Atos Consulting Canarias
    ),
    "Ayesa": (
        # Ayesa Advanced Technologies, hoy ATECH Advanced Solutions: la certifica Ayesa junto
        # a las otras dos en ayesa.com/wp-content/uploads/2026/01/AAS_ENS_ALTO_12_2027.pdf
        "A41132036",
        "A20038915",  # Ibermática, hoy Ayesa Ibermática
        "B90361312",  # Proxya, hoy Ayesa Servicios Digitales Avanzados
    ),
    "Babel": (
        "B83603191",  # Babel Sistemas de Información
        "B88540240",  # Babel AG Digital
    ),
    "Capgemini": (
        "B08377715",  # Capgemini España
        "B80428972",  # Altran Innovación, absorbida por la anterior: BORME-C-2022-7202
    ),
    "Cegid": (
        "A80125065",  # Meta4 Spain, hoy Cegid Spain
        "A08147811",  # Ekon Cloud Computing Solutions, hoy Cegid SMB
    ),
    "Deloitte": (
        "B81690471",  # Deloitte Consulting
        "B16436099",  # Deloitte Technology & Transformation
        "B86466448",  # Deloitte Advisory
        "B79104469",  # Deloitte
        "B83504043",  # Deloitte Strategy, Risk & Transactions
        "B83916668",  # Deloitte Asesores Tributarios
    ),
    "DXC Technology": (
        "B87615100",  # IT Corporate Solutions Spain, hoy DXC Technology Servicios España
        "A59425546",  # DXC Technology Spain
    ),
    "Econocom": (
        "A63319008",  # Econocom Products & Solutions
        "A25027145",  # Servicios Microinformática, hoy Econocom Semic
        "B83593194",  # Avanzia Aplicaciones, hoy Econocom Avanzia
        "A28816379",  # Econocom Servicios
        "B61125712",  # Econocom Cloud, antes Econocom Nexica
    ),
    "Entelgy": (
        "A83456202",  # Entelgy Consulting
        "A95288221",  # Entelgy Ibai
    ),
    "EY": (
        "B88428404",  # EY Transforma Servicios de Consultoría
        "B78970506",  # Ernst & Young
        "B28246163",  # Ernst & Young Servicios Corporativos
        "B28266526",  # Ernst & Young Abogados
    ),
    "GMV": (
        "A83057034",  # GMV Soluciones Globales Internet
        "A79197356",  # GMV Aerospace and Defence
        "A83135111",  # Grupo Mecánica del Vuelo Sistemas (GMV Sistemas)
    ),
    "Hiberus": (
        "B99344319",  # Hiberus Tecnologías de la Información
        "B99537854",  # Hiberus IT Development Services
        "B99045379",  # Hiberus Sistemas Informáticos
        "B66865833",  # Hiberus Tecnología Serveis i Solucions
        "B06917595",  # Hiberus IKT
        "B99500167",  # Hiberus Media Labs
        "B99537847",  # Hiberus Tecnologías Diferenciales
    ),
    "IBM": (
        "A28010791",  # International Business Machines
        "A80599459",  # IBM Global Services España
        # Viewnext, filial de IBM: es.newsroom.ibm.com/2016-02-27-IBM-anuncia-la-creacion-de-Viewnext-nuevo-lider-en-Espana-de-servicios-de-gestion-de-aplicaciones-e-infraestructuras
        "A80157746",
    ),
    "Indra": (
        "B88018098",  # Indra Soluciones Tecnologías de la Información
        "A28599033",  # Indra Sistemas
        "A58624958",  # Indra Sistemas de Seguridad
        "B09932898",  # Indra Gestión de Usuarios
        "B84871607",  # Indra Sistemas de Comunicaciones Seguras
        "B55437891",  # Indra Espacio
        "B82627019",  # Indra Business Consulting (Minsait)
        "B60096435",  # Indra BPO Servicios
    ),
    "Inetum": (
        "A28855260",  # Informática El Corte Inglés, hoy Inetum España
        "A82206400",  # Grupo Corporativo GFI Informática, absorbida por ella: BORME-C-2020-6361
        "A82673542",  # Inetum Cataluña
        "B48301865",  # Inetum Norte
        "A02781904",  # Inetum Electronic Security
    ),
    "KPMG": (
        "B82498650",  # KPMG Asesores
        "B78503778",  # KPMG Abogados
        "B19912112",  # KPMG Transformación y Tecnología
    ),
    "NTT DATA": (
        "B82387770",  # Everis Spain, hoy NTT DATA Spain
        "B62174842",  # NTT Spain Intelligent Technologies and Services
        "B86272499",  # NTT DATA Spain Infrastructures Engineering
        "B91251082",  # NTT DATA Spain BPO
    ),
    # MasOrange, desde septiembre de 2026 Orange España, con Euskaltel y R:
    # mobileworldlive.com/spanish/masorange-desaparece-y-el-grupo-adopta-oficialmente-la-denominacion-orange-espana
    "Orange": (
        "A82009812",  # Orange Espagne
        "A86341286",  # Orange Spain
        "A48766695",  # Euskaltel
        "A15474281",  # R Cable y Telecomunicaciones Galicia
    ),
    "PwC": (
        "B78016375",  # PricewaterhouseCoopers Asesores de Negocios
        "B79031290",  # PricewaterhouseCoopers Auditores
        "B80909278",  # PricewaterhouseCoopers Tax & Legal
    ),
    "Ricoh": (
        "B82080177",  # Ricoh España
        "B66068081",  # Ricoh Spain IT Services
    ),
    "Seidor": (
        "B61172219",  # Seidor Solutions
        "A61172219",  # Saytel Servicios Informáticos: la misma cuando era S.A.
        "B62076740",  # Seidor Consulting
        "B63446470",  # Opentrends, hoy Seidor Opentrends
        "A08854929",  # Seidor, S.A.
        "B99125296",  # Saytel, hoy Seidor Soluciones Globales
        "A33204306",  # Dispal Astur, hoy Seidor Tech
        "B61519765",  # SBS Seidor
        "A95191300",  # Deusto Seidor
        "B58864984",  # MSS Seidor
        "A59375956",  # Grupo Seidor
        "B83668913",  # Seidor Iberia
        "B20984613",  # Seidor One Services  # pragma: allowlist secret -- NIF público
        "B17731456",  # Seidor Delsys
    ),
    "Sopra Steria": (
        "A79329108",  # Sopra Steria España
        "B01101732",  # Sopra Steria Euskadi
        "B84149459",  # Sopra HR Software
    ),
    "Telefónica": (
        "A78053147",  # Telefónica Soluciones de Informática y Comunicaciones de España
        "A82018474",  # Telefónica de España
        "A78923125",  # Telefónica Móviles España
        "A80568645",  # Telefónica Servicios Audiovisuales
        "A28980910",  # Telefónica Ingeniería de Seguridad
        "A87050423",  # Telefónica Soluciones de Criptografía
        "B82857053",  # Telefónica Educación Digital
        "A78423480",  # Telefónica Investigación y Desarrollo
        "A05362645",  # Telefónica Seguros y Reaseguros
    ),
    "Vodafone": (
        "A80907397",  # Vodafone España
        "A62186556",  # Vodafone Ono
        "B87539284",  # Vodafone Servicios
    ),
}

#: ``{nif: grupo}``.
GRUPO_POR_NIF: Mapping[str, str] = MappingProxyType(
    {nif: grupo for grupo, nifs in _SOCIEDADES.items() for nif in nifs}
)

#: Ventana y mínimo de contratos con los que un nombre nuevo desplaza al de la ficha.
_DIAS_NOMBRE = 365
_CONTRATOS_MINIMOS = 3


def nombre_vigente(canonico: str, vistos: Iterable[tuple[str, int]]) -> str | None:
    """El nombre con el que la empresa firma ahora, si ya no es el de su ficha.

    ``vistos`` son sus nombres del último año con cuántos contratos llevan cada uno. Hace
    falta que el nuevo esté en :data:`_CONTRATOS_MINIMOS` y que doble al de la ficha: una
    errata no la renombra, y dos nombres que conviven no se turnan. Solo cambia si cambia
    el nombre normalizado, no la grafía ni la forma jurídica.
    """
    por_clave: dict[str, Counter[str]] = {}
    for nombre, contratos in vistos:
        clave = normalize_company(nombre)
        if clave and not parse_ute_members(nombre):
            por_clave.setdefault(clave, Counter())[nombre.strip()] += contratos
    if not por_clave:
        return None
    actual = normalize_company(canonico) or ""
    clave, grafias = min(por_clave.items(), key=lambda par: (-par[1].total(), par[0]))
    de_la_ficha = por_clave.get(actual, Counter()).total()
    if clave == actual or grafias.total() < max(_CONTRATOS_MINIMOS, 2 * de_la_ficha + 1):
        return None
    return min(grafias, key=lambda nombre: (-grafias[nombre], nombre))


def _cambios_de_nombre(vistos: Iterable[NombreVisto]) -> list[tuple[int, str]]:
    return [
        (empresa_id, nuevo)
        for (empresa_id, canonico), suyos in groupby(vistos, lambda v: (v.empresa_id, v.canonico))
        if (nuevo := nombre_vigente(canonico, [(v.nombre, v.contratos) for v in suyos]))
    ]


def poner_al_dia() -> None:
    """Pone a cada ficha su grupo y el nombre con el que firma. Lo que ya está, no lo toca."""
    hoy = hoy_peninsular()
    desde = (hoy - timedelta(days=_DIAS_NOMBRE)).isoformat()
    agrupadas = en_transaccion(lambda conn: aplicar_grupos(conn, GRUPO_POR_NIF))
    cambios = _cambios_de_nombre(
        en_transaccion(
            lambda conn: nombres_recientes(
                conn, desde=desde, hasta=hoy.isoformat(), minimo=_CONTRATOS_MINIMOS
            )
        )
    )
    en_transaccion(lambda conn: renombrar(conn, cambios))
    if agrupadas or cambios:
        log.info("maestro_empresas_al_dia", grupos=agrupadas, renombradas=len(cambios))
