"""El cableado de ``services.competitive.mercado`` hasta su repositorio, contra Postgres.

El servicio entrega cada filtro como argumento con nombre. Uno que se pierda por el
camino no rompe nada visible: la consulta sigue siendo válida y devuelve filas de otro
alcance. Por eso cada test construye datos en los que el filtro, la ventana, el tope de
paginación o la exclusión de duplicados **sí** cambian la cifra, y comprueba la cifra.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from db.database import connect
from db.kpi_precompute import compute_and_persist_snapshots
from db.repositories.adjudicaciones import AdjudicacionRepository
from db.repositories.aggregates import AggregateRepository
from db.repositories.competencia_esperada import (
    Segmento,
    rivales_del_segmento,
    segmentos_grandes,
)
from db.repositories.empresas import EmpresasReadRepository, refrescar_agregados_empresas
from db.repositories.mercado import concentracion_hhi, cuota_mercado
from services.analytics.competitors import CompetitorFilters, get_competitors
from services.competitive.mercado import (
    IMPORTE_POR_EMPRESA,
    listar_adjudicaciones_empresa,
    metric_scope,
    perfil_empresa,
)
from services.competitive.renovaciones import (
    proximas_renovaciones,
    resumen_renovaciones,
    totales_renovaciones,
)
from services.competitive.socios import socios_del_segmento
from services.entity_resolution import resolve_all_unlinked
from services.precalculo import filas_precalculadas
from shared.cache import reset_cache
from shared.sistema_contratacion import MARCOS
from tests.analitica_comun import NO_COMPITEN, dia, sembrar, sembrar_adjudicaciones


@pytest.fixture(autouse=True)
def _cache_de_respuestas_vacia():
    """``/competitive/hhi`` se sirve de una caché de proceso, y cada test tiene su corpus."""
    reset_cache("analytics")
    yield
    reset_cache("analytics")


def _adjudicar(
    lic_id: str,
    empresa: str,
    nif: str,
    adjudicado: float,
    *,
    fecha: str = "2025-06-01",
    ccaa: str = "Madrid",
    **licitacion: Any,
) -> None:
    """Una licitación con una adjudicación, sin resolver aún contra el maestro."""
    sembrar(
        {
            "id_externo": lic_id,
            "organo_contratacion": "Ministerio X",
            "importe": adjudicado * 1.25,
            "cpv": "72000000",
            "ccaa": ccaa,
            "fecha_publicacion": "2025-05-01",
            **licitacion,
        }
    )
    sembrar_adjudicaciones(
        {
            "licitacion_id": lic_id,
            "nombre": empresa,
            "nif": nif,
            "importe_adjudicado": adjudicado,
            "fecha_adjudicacion": fecha,
            "n_ofertas_recibidas": 3,
            "ccaa": ccaa,
        }
    )


def _empresas(*nifs: str) -> list[int]:
    """Resuelve las adjudicaciones contra el maestro y da el id de cada NIF."""
    resolve_all_unlinked()
    with connect() as c:
        ids = dict(c.execute("SELECT nif_canonico, empresa_id FROM empresas").fetchall())
    return [ids[nif] for nif in nifs]


def _licitaciones(listado: dict[str, Any]) -> list[str]:
    return [item["licitacion_id"] for item in listado["items"]]


def _segmentos(filas: list[dict[str, Any]]) -> list[tuple[str, int, int, float]]:
    return [(s["segmento"], s["empresas"], s["contratos"], s["hhi"]) for s in filas]


def test_dossier_agrupado_suma_las_identidades_antes_de_rankear(tmp_db):
    """Dos identidades del mismo competidor compiten como una sola frente al rival.

    Por separado cada una tiene 300k y el rival 500k; juntas suman 600k y pasan
    a ser las primeras.
    """
    _adjudicar("G-UNO", "Grupo Uno SL", "B30000012", 300_000)
    _adjudicar("G-DOS", "Grupo Dos SL", "B30000020", 300_000)
    _adjudicar("G-RIVAL", "Rival Grupo SA", "B30000038", 500_000)
    uno, dos = _empresas("B30000012", "B30000020")
    assert uno != dos

    perfil = perfil_empresa(uno, empresa_ids=[dos])

    assert perfil["totales"]["contratos"] == 2
    assert perfil["posicion_mercado"] == {
        "rank": 1,
        "empresas": 2,
        "cuota_pct": pytest.approx(54.55, abs=0.005),
        "importe_segmento": 1_100_000,
    }
    listado = listar_adjudicaciones_empresa(uno, empresa_ids=[dos])
    assert listado["total"] == 2
    assert set(_licitaciones(listado)) == {"G-UNO", "G-DOS"}


@pytest.fixture
def grupo_frente_a_rival(tmp_db) -> list[int]:
    """Dos sociedades de Indra suman 600k; por separado, las dos van detrás del rival (500k)."""
    _adjudicar("S-UNO", "Indra Sistemas SA", "A28599033", 350_000)
    _adjudicar("S-DOS", "Indra Soluciones TI SLU", "B88018098", 250_000)
    _adjudicar("S-RIVAL", "Rival SA", "B30000038", 500_000)
    return _empresas("A28599033", "B88018098", "B30000038")


def test_las_sociedades_de_un_grupo_suman_juntas(grupo_frente_a_rival):
    """Cuota, HHI, ranking y posición: el grupo es un competidor, con sus sociedades a la vista."""
    uno, dos, rival = grupo_frente_a_rival

    primera, segunda = cuota_mercado()
    assert (primera["empresa"], primera["importe"], primera["cuota_pct"]) == (
        "Indra",
        600_000,
        pytest.approx(54.55, abs=0.005),
    )
    assert (primera["empresa_id"], primera["empresa_ids"]) == (None, sorted([uno, dos]))
    assert (segunda["empresa_id"], segunda["empresa_ids"]) == (rival, [rival])

    (segmento,) = concentracion_hhi(segment_by="cpv", min_contratos=1)
    assert segmento["empresas"] == 2
    assert segmento["hhi"] == pytest.approx(5041, abs=1)

    ranking = get_competitors(CompetitorFilters())
    assert [(c.nombre, c.importe) for c in ranking.competitors] == [
        ("Indra", 600_000),
        ("Rival SA", 500_000),
    ]
    assert perfil_empresa(rival)["posicion_mercado"]["rank"] == 2


def test_la_ficha_de_varias_sociedades_lleva_el_nombre_de_su_grupo(grupo_frente_a_rival):
    """Con las cifras de todas, el nombre de una sola le atribuiría lo de las demás."""
    uno, dos, rival = grupo_frente_a_rival

    juntas = perfil_empresa(uno, empresa_ids=[uno, dos])
    assert (juntas["empresa"]["nombre"], juntas["totales"]["importe_total"]) == ("Indra", 600_000)
    sola = perfil_empresa(uno)
    assert (sola["empresa"]["nombre"], sola["empresa"]["grupo"]) == ("Indra Sistemas SA", "Indra")
    # Con una de fuera no hay un nombre que valga para todas: manda la pedida.
    assert perfil_empresa(uno, empresa_ids=[uno, rival])["empresa"]["nombre"] == "Indra Sistemas SA"


def test_abrir_un_grupo_es_abrir_todas_sus_sociedades(grupo_frente_a_rival):
    """La tercera no ganó en el órgano, en el CPV ni en el periodo de la pantalla que enlaza.

    Con solo las dos que sí, la ficha se titulaba «Indra» y sumaba 600k de 1,5 M€.
    """
    uno, dos, rival = grupo_frente_a_rival
    _adjudicar(
        "S-TRES",
        "Indra BPO Servicios SL",
        "B60096435",
        900_000,
        fecha="2024-03-01",
        organo_contratacion="Otro órgano",
        cpv="48000000",
    )
    (tres,) = _empresas("B60096435")
    desde = "2025-01-01"
    del_segmento = {
        "desde_rivales": desde,
        "desde_ofertas": desde,
        "limite": 5,
        "min_adjudicaciones": 1,
    }
    por_pantalla = {
        "cuota": cuota_mercado(cpv_prefix="72"),
        "ranking": [
            c.model_dump()
            for c in get_competitors(CompetitorFilters(fecha_desde=date(2025, 1, 1))).competitors
        ],
        "órgano": AdjudicacionRepository().mayores_adjudicatarios_por_organo("Ministerio X"),
        "competencia esperada": rivales_del_segmento(
            Segmento(cpv4="7200"), "cpv4", excluir="", desde_iso=desde, limite=5
        )["rivales"],
        "la misma, precalculada": segmentos_grandes(**del_segmento)["7200"]["cpv4"]["rivales"],
        "la misma, en su comunidad": segmentos_grandes(**del_segmento)["7200"]["por_ccaa"][
            "Madrid"
        ]["rivales"],
    }

    for pantalla, (grupo, suelta) in por_pantalla.items():
        # Las que ganaron ahí van primero: la web sigue a la primera.
        assert (sorted(grupo["empresa_ids"][:2]), grupo["empresa_ids"][2:]) == (
            sorted([uno, dos]),
            [tres],
        ), pantalla
        assert (suelta["empresa_id"], suelta["empresa_ids"]) == (rival, [rival]), pantalla
        ficha = perfil_empresa(grupo["empresa_ids"][0], empresa_ids=grupo["empresa_ids"])
        assert (ficha["empresa"]["nombre"], ficha["totales"]["importe_total"]) == (
            "Indra",
            1_500_000,
        ), pantalla
    # Una sociedad abierta por su cuenta sigue siendo solo ella.
    assert perfil_empresa(tres)["totales"]["importe_total"] == 900_000


def _adjudicar_a_varios(
    lic_id: str, adjudicado: float, *socios: tuple[str, str], **licitacion: Any
) -> None:
    """Una licitación con una fila por socio, todas con el importe entero, como PLACSP."""
    _adjudicar(lic_id, *socios[0], adjudicado, **licitacion)
    sembrar_adjudicaciones(
        *(
            {
                "licitacion_id": lic_id,
                "nombre": nombre,
                "nif": nif,
                "importe_adjudicado": adjudicado,
                "fecha_adjudicacion": "2025-06-01",
            }
            for nombre, nif in socios
        )
    )
    _empresas()


def test_una_ute_entre_sociedades_de_un_grupo_suma_una_vez(grupo_frente_a_rival):
    uno, dos, rival = grupo_frente_a_rival
    _adjudicar_a_varios(
        "S-UTE",
        100_000,
        ("Indra Sistemas SA", "A28599033"),
        ("Indra Soluciones TI SLU", "B88018098"),
        # El socio de fuera es otro competidor: suma lo suyo.
        ("Rival SA", "B30000038"),
        fecha_fin=dia(60),
    )

    cuotas = cuota_mercado()
    assert [(f["empresa"], f["importe"], f["contratos"]) for f in cuotas] == [
        ("Indra", 700_000, 3),
        ("Rival SA", 600_000, 2),
    ]
    assert sum(f["cuota_pct"] for f in cuotas) == pytest.approx(100, abs=0.01)
    scope = metric_scope()
    assert (scope.denominator_amount_eur, scope.denominator_records) == (1_300_000, 5)
    (segmento,) = concentracion_hhi(segment_by="cpv", min_contratos=1)
    assert (segmento["contratos"], segmento["hhi"]) == (5, pytest.approx(5030, abs=1))
    ranking = get_competitors(CompetitorFilters()).competitors
    assert [(c.nombre, c.importe, c.count) for c in ranking] == [
        ("Indra", 700_000, 3),
        ("Rival SA", 600_000, 2),
    ]
    mandan = socios_del_segmento(cpv="72")
    assert [(e.empresa, e.importe_total, e.n_contratos) for e in mandan.lideres] == [
        ("Indra", 700_000, 3),
        ("Rival SA", 600_000, 2),
    ]
    assert mandan.n_adjudicaciones == 5
    indicadores = AggregateRepository().overview_adjudicaciones_indicadores()
    assert indicadores["hhi"] == pytest.approx(5030, abs=1)
    # Lo que vence: una fila de Indra y otra del rival, no tres.
    en_juego = {f["empresa"]: f["importe_en_juego"] for f in resumen_renovaciones()}
    assert en_juego == {"Indra": 100_000, "Rival SA": 100_000}
    vencen = totales_renovaciones()
    assert (vencen["contratos_venciendo"], vencen["importe_en_juego"]) == (2, 200_000)

    # Cada puesto, consultado y luego leído de lo que guarda la ingesta. Una sociedad
    # suelta tiene el de su grupo; sus cifras, con la UTE entera, son suyas.
    def puestos() -> list[tuple[Any, ...]]:
        return [
            (
                p["totales"]["importe_total"],
                p["posicion_mercado"]["cuota_pct"],
                p["posicion_mercado"]["rank"],
                p["posicion_mercado"]["empresas"],
                p["posicion_mercado"]["importe_segmento"],
            )
            for p in (
                perfil_empresa(uno, empresa_ids=[dos]),
                perfil_empresa(uno),
                perfil_empresa(dos),
                perfil_empresa(rival),
            )
        ]

    en_vivo = puestos()
    assert en_vivo == [
        (700_000, 53.85, 1, 2, 1_300_000),
        (450_000, 34.62, 1, 2, 1_300_000),
        (350_000, 26.92, 1, 2, 1_300_000),
        (600_000, 46.15, 2, 2, 1_300_000),
    ]
    compute_and_persist_snapshots(filas_precalculadas([IMPORTE_POR_EMPRESA]))
    assert puestos() == en_vivo


def test_la_misma_empresa_con_dos_nif_en_un_contrato_suma_una_vez(tmp_db):
    """Firma con su NIF y con el de la UTE, o con él escrito de dos maneras."""
    _adjudicar_a_varios(
        "R-1",
        100_000,
        ("Repetida SL", "B30000012"),
        ("Repetida SL", "B-30000012"),
        fecha_fin=dia(60),
    )
    with connect() as c:
        filas = c.execute("SELECT COUNT(*), COUNT(DISTINCT empresa_id) FROM adjudicaciones")
        assert tuple(filas.fetchone()) == (2, 1)
    (empresa,) = _empresas("B30000012")

    assert [f["importe"] for f in cuota_mercado()] == [100_000]
    assert metric_scope().denominator_amount_eur == 100_000
    assert [c.importe for c in get_competitors(CompetitorFilters()).competitors] == [100_000]
    assert perfil_empresa(empresa)["totales"]["importe_total"] == 100_000
    assert perfil_empresa(empresa)["posicion_mercado"]["importe_segmento"] == 100_000
    assert [c["importe_en_juego"] for c in resumen_renovaciones()] == [100_000]
    for vista_poblada in (False, True):
        if vista_poblada:
            refrescar_agregados_empresas()
        ((fila,), _total) = EmpresasReadRepository().list_empresas(None, 10, 0)
        assert (fila["n_adjudicaciones"], fila["importe_total"]) == (1, 100_000)


@pytest.mark.parametrize(
    ("campos", "cuenta"),
    [
        pytest.param({"sistema_contratacion": "marco"}, False, id="lo-dice-la-fuente"),
        pytest.param({"sistema_contratacion": "sda"}, False, id="sda"),
        pytest.param({"titulo": "ACUERDO MARCO para servicios TI"}, False, id="lo-dice-el-titulo"),
        pytest.param(
            {"titulo": "2023/113. Acuerdo marco de servicios"}, False, id="tras-su-codigo"
        ),
        pytest.param(
            {"titulo": "EXP 12/2024 - Acuerdo marco de servicios"}, False, id="tras-su-expediente"
        ),
        pytest.param({"titulo": "Acuerdo  marco de servicios"}, False, id="con-dos-espacios"),
        pytest.param({"titulo": "Acord marc de serveis"}, False, id="en-catalan"),
        pytest.param(
            {"titulo": "Acuerdo marco de servicios", "sistema_contratacion": "basado_marco"},
            True,
            id="basado",
        ),
        pytest.param(
            {"titulo": "Acuerdo Marco 02/2023: portátiles"}, True, id="pedido-de-un-marco"
        ),
        pytest.param({"titulo": "Pedido 50: Acuerdo Marco de portátiles"}, True, id="un-pedido"),
        pytest.param({"titulo": "Basado en el acuerdo marco 5"}, True, id="lo-menciona"),
    ],
)
def test_el_techo_de_un_marco_no_es_de_nadie(tmp_db, campos, cuenta):
    """La misma respuesta en la cuota, su denominador, el HHI, el ranking y el dossier."""
    _adjudicar("M-VENTA", "Vendedora SL", "B30000012", 100_000)
    _adjudicar("M-DUDA", "Del marco SL", "B30000020", 900_000, fecha_fin=dia(60), **campos)
    vendedora, _ = _empresas("B30000012", "B30000020")
    empresas = 2 if cuenta else 1

    assert len(cuota_mercado()) == empresas
    assert metric_scope().denominator_amount_eur == (1_000_000 if cuenta else 100_000)
    assert concentracion_hhi(segment_by="cpv", min_contratos=1)[0]["empresas"] == empresas
    assert len(get_competitors(CompetitorFilters()).competitors) == empresas
    assert perfil_empresa(vendedora)["posicion_mercado"]["empresas"] == empresas
    # Cuando vence, la web dice «lo tiene» o «acuerdo marco» según este campo.
    (vence,) = proximas_renovaciones(months_ahead=6)
    assert (vence["sistema_contratacion"] in MARCOS) is not cuenta


@pytest.mark.parametrize("campos", NO_COMPITEN)
def test_el_directorio_suma_lo_mismo_que_la_ficha(tmp_db, campos):
    """Las dos cifras se ven a la vez: el directorio al lado y el análisis al abrirla."""
    _adjudicar("N-UNO", "Directorio SL", "B30000012", 500_000)
    _adjudicar("N-FUERA", "Directorio SL", "B30000012", 900_000, **campos)
    (empresa,) = _empresas("B30000012")
    totales = perfil_empresa(empresa)["totales"]
    assert (totales["contratos"], totales["importe_total"]) == (1, 500_000)

    for vista_poblada in (False, True):
        if vista_poblada:
            refrescar_agregados_empresas()
            with connect() as c:
                orden = c.execute("SELECT n_adjudicaciones, importe_total FROM empresas_ventas")
                assert [tuple(f) for f in orden.fetchall()] == [(1, 500_000)]
        for sort in ("importe", "nombre"):
            ((fila,), _total) = EmpresasReadRepository().list_empresas(None, 10, 0, sort)
            assert (fila["n_adjudicaciones"], fila["importe_total"]) == (1, 500_000)


def test_la_base_de_comparacion_llega_fuera_de_la_ventana(tmp_db):
    """La actividad del dossier solo trae la ventana: reutilizarla vaciaría el periodo anterior."""
    _adjudicar("C-ANTERIOR", "Comparada SL", "B30000103", 100_000, fecha=dia(-500))
    _adjudicar("C-ACTUAL", "Comparada SL", "B30000103", 250_000, fecha=dia(-30))
    (empresa,) = _empresas("B30000103")

    perfil = perfil_empresa(
        empresa, fecha_desde=date.today() - timedelta(days=364), fecha_hasta=date.today()
    )

    assert perfil["totales"]["contratos"] == 1
    comparacion = perfil["comparacion"]
    assert (comparacion["contratos"], comparacion["contratos_anterior"]) == (1, 1)
    assert (comparacion["importe"], comparacion["importe_anterior"]) == (250_000, 100_000)
    assert comparacion["variacion_importe_pct"] == 150.0
    # Lo que se lee en pantalla lleva la coma decimal española.
    assert [m["detail"] for m in perfil["movimientos"] if m["kind"] == "growth"] == [
        "El importe adjudicado crece un 150,0% frente al periodo comparable anterior."
    ]


def test_un_duplicado_confirmado_no_cuenta_en_ninguna_superficie(client, auth):
    """``/hhi`` (segmentos y denominador), dossier y listado excluyen el duplicado confirmado.

    Contada ``D-COPIA``, la empresa duplicada pasaría de 100k a 200k en todas ellas.
    """
    _adjudicar("D-ORIGINAL", "Duplicada SL", "B30000202", 100_000)
    _adjudicar("D-COPIA", "Duplicada SL", "B30000202", 100_000)
    _adjudicar("D-RIVAL", "Rival Dup SA", "B30000210", 150_000)
    (duplicada,) = _empresas("B30000202")
    with connect() as c:
        c.execute(
            "INSERT INTO licitaciones_duplicados "
            "(licitacion_id, canonical_id, confianza, status, clave_match) "
            "VALUES ('D-COPIA', 'D-ORIGINAL', 1.0, 'confirmed', 'test')"
        )

    respuesta = client.get(
        "/api/v1/competitive/hhi", params={"segment_by": "cpv", "min_contratos": 1}, headers=auth
    )
    assert respuesta.status_code == 200, respuesta.text
    hhi = respuesta.json()
    # 40 % y 60 % del segmento: 1600 + 3600. Con la copia serían 3 contratos.
    assert _segmentos(hhi["items"]) == [("72", 2, 2, 5200)]
    assert hhi["items"][0]["importe_total"] == 250_000
    assert hhi["scope"]["denominator_records"] == 2
    assert hhi["scope"]["denominator_amount_eur"] == 250_000

    perfil = perfil_empresa(duplicada)
    assert perfil["totales"]["contratos"] == 1
    assert perfil["actividad_historica"]["contratos"] == 1
    assert perfil["posicion_mercado"]["importe_segmento"] == 250_000
    assert perfil["posicion_mercado"]["rank"] == 2

    listado = listar_adjudicaciones_empresa(duplicada)
    assert listado["total"] == 1
    assert _licitaciones(listado) == ["D-ORIGINAL"]


def test_el_listado_aplica_offset_y_acota_limit_y_offset(tmp_db):
    """La respuesta devuelve los límites efectivos, ya acotados.

    Sin acotar, ``limit=0`` daría una página vacía y Postgres rechazaría el ``OFFSET``
    negativo.
    """
    for sufijo, importe in (("A", 10_000), ("B", 30_000), ("C", 20_000)):
        _adjudicar(f"L-{sufijo}", "Paginada SL", "B20000030", importe)
    (empresa,) = _empresas("B20000030")

    segunda = listar_adjudicaciones_empresa(empresa, sort="importe_desc", limit=1, offset=1)
    assert (segunda["total"], segunda["limit"], segunda["offset"]) == (3, 1, 1)
    assert _licitaciones(segunda) == ["L-C"]

    minima = listar_adjudicaciones_empresa(empresa, sort="importe_desc", limit=0, offset=-5)
    assert (minima["limit"], minima["offset"]) == (1, 0)
    assert _licitaciones(minima) == ["L-B"]

    maxima = listar_adjudicaciones_empresa(empresa, sort="importe_asc", limit=10_000)
    assert (maxima["limit"], maxima["offset"]) == (500, 0)
    assert _licitaciones(maxima) == ["L-A", "L-C", "L-B"]


def test_el_listado_filtra_por_organo_y_combina_todos_los_filtros(tmp_db):
    hacienda = {"organo_contratacion": "Ministerio de Hacienda"}
    xunta = {"organo_contratacion": "Xunta de Galicia", "tecnologia": "SAP"}
    _adjudicar("O-HACIENDA", "Organica SL", "B30000509", 50_000, **hacienda)
    _adjudicar("O-XUNTA", "Organica SL", "B30000509", 60_000, titulo="Sistema SAP", **xunta)
    (empresa,) = _empresas("B30000509")

    assert listar_adjudicaciones_empresa(empresa)["total"] == 2
    por_organo = listar_adjudicaciones_empresa(empresa, organo="xunta")
    assert (por_organo["total"], _licitaciones(por_organo)) == (1, ["O-XUNTA"])
    con_todos = listar_adjudicaciones_empresa(
        empresa,
        q="sistema",
        organo="xunta",
        cpv_prefix="7200",
        ccaas=["Madrid"],
        tecnologias=["SAP"],
        importe_min=1000.0,
    )
    assert _licitaciones(con_todos) == ["O-XUNTA"]


def test_hhi_cuenta_contratos_solo_del_universo_observado(tmp_db):
    """Con las tres adjudicaciones de empresas vigiladas se alcanzaría ``min_contratos=5``."""
    for i in range(3):
        _adjudicar(f"H-OBS-{i}", "Observada SA", "B30000707", 10_000, cpv="48000000")
        _adjudicar(
            f"H-VIG-{i}",
            "Vigilada SA",
            "B20000071",
            10_000,
            cpv="48000000",
            analysis_universe="watched_company_awards_observed",
        )
    resolve_all_unlinked()

    assert concentracion_hhi(segment_by="cpv", min_contratos=5) == []
    segmentos = concentracion_hhi(segment_by="cpv", min_contratos=3)
    assert _segmentos(segmentos) == [("48", 1, 3, 10000)]


def test_hhi_no_cuenta_como_una_empresa_lo_que_no_tiene_identificada(tmp_db):
    """Sin enlazar, varias adjudicaciones sumarían una empresa fantasma dominante."""
    for i, nif in enumerate(("B30001002", "B30001010")):
        _adjudicar(f"H-ID-{i}", f"Identificada {i} SL", nif, 10_000, cpv="48000000")
    resolve_all_unlinked()
    for i in range(3):
        _adjudicar(f"H-SIN-{i}", f"Desconocida {i}", None, 90_000, cpv="48000000")

    segmentos = concentracion_hhi(segment_by="cpv", min_contratos=1)

    assert _segmentos(segmentos) == [("48", 2, 2, 5000)]


@pytest.fixture
def tres_segmentos(tmp_db) -> list[int]:
    """Tres empresas que ``cpv_prefix``, ``ccaa`` y ``desde`` separan de forma distinta."""
    galicia = {"ccaa": "Galicia"}
    _adjudicar("T-A", "Segmento A SL", "B30000905", 400_000, fecha="2025-06-01")
    _adjudicar(
        "T-B", "Segmento B SL", "B30000913", 300_000, fecha="2025-03-01", cpv="48000000", **galicia
    )
    _adjudicar("T-C", "Segmento C SL", "B30000921", 100_000, fecha="2024-01-15", **galicia)
    return _empresas("B30000905", "B30000913", "B30000921")


def test_cuota_mercado_filtra_y_respeta_limit(tres_segmentos):
    a, b, c = tres_segmentos

    def ranking(**filtros: Any) -> list[tuple[int, float, float]]:
        return [(f["empresa_id"], f["importe"], f["cuota_pct"]) for f in cuota_mercado(**filtros)]

    assert ranking() == [(a, 400_000, 50.0), (b, 300_000, 37.5), (c, 100_000, 12.5)]
    assert ranking(cpv_prefix="72") == [(a, 400_000, 80.0), (c, 100_000, 20.0)]
    assert ranking(ccaa="Galicia") == [(b, 300_000, 75.0), (c, 100_000, 25.0)]
    assert ranking(desde="2025-04-01") == [(a, 400_000, 100.0)]
    assert ranking(cpv_prefix="72", ccaa="Galicia", desde="2024-01-01") == [(c, 100_000, 100.0)]
    assert ranking(limit=1) == [(a, 400_000, 50.0)]


@pytest.mark.parametrize(
    ("filtros", "contratos", "importe"),
    [
        ({}, 3, 800_000),
        ({"cpv_prefix": "72"}, 2, 500_000),
        ({"ccaa": "Galicia"}, 2, 400_000),
        ({"desde": "2025-01-01"}, 2, 700_000),
    ],
    ids=["sin_filtros", "cpv", "ccaa", "desde"],
)
def test_metric_scope_filtra_el_denominador(tres_segmentos, filtros, contratos, importe):
    """Cada filtro llega al denominador, no solo a ``filters``."""
    alcance = metric_scope(**filtros)

    assert alcance.filters == filtros
    assert alcance.window_from == filtros.get("desde")
    assert (alcance.denominator_records, alcance.denominator_amount_eur) == (contratos, importe)


def test_metric_scope_declara_universo_y_linaje(tmp_db):
    linaje = {"filter_version": "keywords-v1", "classifier_model_version": "model-v2"}
    _adjudicar(
        "SCOPE-1",
        "Empresa A",
        "B30000400",
        250_000,
        fecha="2026-01-02",
        analysis_universe="technology_observed",
        **linaje,
    )

    alcance = metric_scope(cpv_prefix="72", ccaa="Madrid", desde="2026-01-01")

    assert (alcance.denominator_records, alcance.denominator_amount_eur) == (1, 250_000)
    assert alcance.sources == ["placsp"]
    assert alcance.filter_versions == ["keywords-v1"]
    assert alcance.model_versions == ["model-v2"]
    assert "no representa todo el mercado" in alcance.universe
    # El ranking sí suma lo que solo publica PSCP: sin decirlo, las dos cuotas se contradicen.
    assert "PSCP" in alcance.caveat


def test_hhi_segmenta_por_ccaa(tmp_db):
    """Las tres son del CPV 72: segmentadas por CPV serían un único segmento."""
    _adjudicar("H-MAD-1", "Madrid Uno SL", "B30001002", 100_000)
    _adjudicar("H-MAD-2", "Madrid Dos SL", "B30001010", 100_000)
    _adjudicar("H-GAL-1", "Galicia Uno SL", "B30001028", 100_000, ccaa="Galicia")
    resolve_all_unlinked()

    segmentos = concentracion_hhi(segment_by="ccaa", min_contratos=1)

    assert _segmentos(segmentos) == [("Galicia", 1, 1, 10000), ("Madrid", 2, 2, 5000)]


def test_el_dossier_aplica_cpv_ccaas_y_tecnologias_a_actividad_y_mercado(tmp_db):
    """Los tres filtros llegan al alcance de la actividad y al del mercado.

    Cada fila de fuera del alcance difiere de la de dentro solo en su filtro. Sin uno de
    ellos en la actividad saldrían 2 contratos; sin ``cpv_prefix`` en el mercado, una cuota
    del 77,8 %; sin ``ccaas`` o sin ``tecnologias``, un rival mayor. La historia no filtra.
    """
    galicia = {"ccaa": "Galicia"}
    # Nombres bien distintos: con nombres parecidos la resolución deja a los rivales
    # en revisión, sin empresa, y no entrarían en el mercado.
    for lic_id, empresa, nif, importe, fuera in (
        ("P-DENTRO", "Filtrada SL", "B30001101", 300_000, {}),
        ("P-CPV", "Filtrada SL", "B30001101", 50_000, {"cpv": "48000000"}),
        ("P-CCAA", "Filtrada SL", "B30001101", 70_000, galicia),
        ("P-TEC", "Filtrada SL", "B30001101", 30_000, {"tecnologia": "SALESFORCE"}),
        ("R-DENTRO", "Hermanos Ruiz SA", "B30001119", 100_000, {}),
        ("R-CCAA", "Consultora Atlantica SA", "B30001127", 900_000, galicia),
        ("R-TEC", "Nubes Integradas SA", "B20000113", 800_000, {"tecnologia": "SALESFORCE"}),
    ):
        _adjudicar(lic_id, empresa, nif, importe, **{"tecnologia": "SAP", **fuera})
    (filtrada,) = _empresas("B30001101")

    perfil = perfil_empresa(filtrada, cpv_prefix="72", ccaas=["Madrid"], tecnologias=["SAP"])

    assert (perfil["totales"]["contratos"], perfil["totales"]["importe_total"]) == (1, 300_000)
    assert perfil["actividad_historica"]["contratos"] == 4
    assert perfil["posicion_mercado"] == {
        "rank": 1,
        "empresas": 2,
        "cuota_pct": 75.0,
        "importe_segmento": 400_000,
    }
