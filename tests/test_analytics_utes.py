"""Analítica de UTE (``services.analytics.utes``) sobre adjudicaciones reales."""

from __future__ import annotations

from datetime import date
from itertools import zip_longest

import pytest

from services.analytics.competitors import CompetitorFilters, get_competitors
from services.analytics.utes import UTEFilters, get_utes
from services.entity_resolution import resolve_all_unlinked
from tests.analitica_comun import NO_COMPITEN, sembrar, sembrar_adjudicaciones

pytestmark = pytest.mark.usefixtures("tmp_db")

_UTE = "UTE CONSTRUCCIONES ALFA - OBRAS BETA"
_ENERO = (_UTE, 1000.0, "2025-01-10", "Madrid")
_FEBRERO = (_UTE, 2000.0, "2025-02-10", "Cataluña")
_INDIVIDUAL = ("EMPRESA SOLA SL", 300.0, "2025-01-15", "Madrid")


def _sembrar(*filas: tuple[str, float, str, str], tecnologias: tuple[str, ...] = ()) -> None:
    """Una licitación por adjudicación ``(nombre, importe, fecha, ccaa del contrato)``.

    La sede de quien gana va en otra comunidad: filtrar por ella no da el ámbito.
    """
    campos = ("nombre", "importe_adjudicado", "fecha_adjudicacion")
    sembrar(
        *(
            {"id_externo": f"UTE-LIC-{i}", "ccaa": fila[3], "tecnologia": tecnologia}
            for i, (fila, tecnologia) in enumerate(zip_longest(filas, tecnologias))
        )
    )
    sembrar_adjudicaciones(
        *(
            {
                "licitacion_id": f"UTE-LIC-{i}",
                "ccaa": "Galicia",
                **dict(zip(campos, fila[:3], strict=True)),
            }
            for i, fila in enumerate(filas)
        )
    )


def test_kpis_comparativa_socios_y_evolucion():
    _sembrar(_ENERO, _FEBRERO, _INDIVIDUAL)

    res = get_utes(UTEFilters())

    assert res.kpis.total_ute == 2
    assert res.kpis.importe_ute == 3000.0
    assert res.kpis.ticket_medio_ute == 1500.0
    assert res.kpis.ticket_medio_individual == 300.0
    assert res.kpis.empresas_distintas == 1  # el nombre completo de la UTE

    comparativa = res.tabla_comparativa
    assert (comparativa.ute.count, comparativa.ute.importe_total) == (2, 3000.0)
    assert (comparativa.individual.count, comparativa.individual.importe_total) == (1, 300.0)

    (par,) = res.socios_frecuentes
    assert (par.contratos, par.importe) == (2, 3000.0)
    assert [(m.nombre, m.count, m.importe) for m in res.top_miembros] == [(_UTE, 2, 3000.0)]
    assert [(e.period, e.contratos, e.importe) for e in res.evolucion] == [
        ("2025-01", 1, 1000.0),
        ("2025-02", 1, 2000.0),
    ]


@pytest.mark.parametrize("campos", NO_COMPITEN)
def test_lo_que_no_cuenta_en_el_ranking_no_cuenta_aqui(campos):
    """444 M€ de un acuerdo marco hacían de una UTE la cuarta adjudicataria de 2026."""
    _sembrar(_ENERO, _INDIVIDUAL)
    sembrar({"id_externo": "UTE-FUERA", **campos})
    sembrar_adjudicaciones(
        {
            "licitacion_id": "UTE-FUERA",
            "nombre": _UTE,
            "importe_adjudicado": 444e6,
            "fecha_adjudicacion": "2025-03-01",
        }
    )

    res = get_utes(UTEFilters())

    assert (res.kpis.total_ute, res.kpis.importe_ute) == (1, 1000.0)
    assert [(m.count, m.importe) for m in res.top_miembros] == [(1, 1000.0)]
    assert [e.period for e in res.evolucion] == ["2025-01"]
    assert [par.importe for par in res.socios_frecuentes] == [1000.0]
    ranking = {c.nombre: c.importe for c in get_competitors(CompetitorFilters()).competitors}
    assert ranking[_UTE] == res.kpis.importe_ute


def test_una_ute_con_dos_nif_en_un_contrato_suma_una_vez():
    sembrar({"id_externo": "UTE-DOS"})
    fila = {"licitacion_id": "UTE-DOS", "nombre": _UTE, "importe_adjudicado": 1000.0}
    sembrar_adjudicaciones({**fila, "nif": "U30000012"}, {**fila, "nif": "U-30000012"})
    resolve_all_unlinked()

    res = get_utes(UTEFilters())

    assert (res.kpis.total_ute, res.kpis.importe_ute) == (1, 1000.0)


@pytest.mark.parametrize(
    ("filtros", "importe_ute", "individuales", "periodo"),
    [
        ({"fecha_desde": date(2025, 2, 1)}, 2000.0, 0, "2025-02"),
        ({"ccaa": "Madrid"}, 1000.0, 1, "2025-01"),
        ({"ccaa": "Madrid,Galicia"}, 1000.0, 1, "2025-01"),
        ({"tecnologia": "SAP"}, 2000.0, 1, "2025-02"),
        ({"tecnologia": "SAP,SAGE", "ccaa": "Cataluña"}, 2000.0, 0, "2025-02"),
    ],
    ids=["fecha_desde", "ccaa", "dos-ccaa", "una-de-sus-tecnologias", "tecnologia-y-ccaa"],
)
def test_filtros(filtros, importe_ute, individuales, periodo):
    _sembrar(_ENERO, _FEBRERO, _INDIVIDUAL, tecnologias=("ORACLE", "ORACLE,SAP", "SAP"))

    res = get_utes(UTEFilters(**filtros))

    assert res.kpis.total_ute == 1
    assert res.kpis.importe_ute == importe_ute
    assert res.tabla_comparativa.individual.count == individuales
    assert [e.period for e in res.evolucion] == [periodo]
    assert [(m.count, m.importe) for m in res.top_miembros] == [(1, importe_ute)]
    assert [par.importe for par in res.socios_frecuentes] == [importe_ute]


def test_sin_utes_no_hay_socios():
    _sembrar(_INDIVIDUAL)
    res = get_utes(UTEFilters())
    assert res.socios_frecuentes == []
    assert res.kpis.total_ute == 0


def test_union_temporal_tambien_es_una_ute():
    _sembrar(("UNIÓN TEMPORAL DE EMPRESAS GAMMA Y DELTA", 500.0, "2025-03-01", "Madrid"))
    assert get_utes(UTEFilters()).kpis.total_ute == 1
