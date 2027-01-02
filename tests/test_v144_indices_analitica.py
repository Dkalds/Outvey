"""Las agregaciones de Mercado sin filtros solo leen columnas de ``idx_lic_analitica``.

Si una de esas consultas empieza a leer otra columna, el planificador deja el
Index Only Scan y vuelve al Seq Scan de la tabla entera —~15 s en producción—
sin que falle nada. El índice nació en ``v144`` y su lista vigente es la de ``v200``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from db.alembic.versions.v144_lic_indices_analitica import (
    COLUMNAS_CUBIERTAS as COLUMNAS_CON_TECNOLOGIA,
)
from db.alembic.versions.v200_lic_analitica_fuente import COLUMNAS_CUBIERTAS
from db.repositories.aggregates import AggregateRepository, LicitacionesFilters
from tests.dobles_aggregates import connect_read_de_aggregates

_ESQUEMA = Path(__file__).resolve().parents[1] / "docs" / "database-schema.md"


def _columnas_de_licitaciones() -> set[str]:
    """Columnas de ``licitaciones`` según ``docs/database-schema.md``.

    CI comprueba que está al día con la base migrada, así que trae también las
    que el modelo SQLAlchemy no declara (``organo_id``, ``primera_extraccion``).
    """
    texto = _ESQUEMA.read_text(encoding="utf-8")
    seccion = texto.split("### `licitaciones`", 1)[1].split("\n### ", 1)[0]
    return set(re.findall(r"^\| `([a-z0-9_]+)` \|", seccion, flags=re.MULTILINE))


class _Cursor:
    description: tuple[tuple[str], ...] = ()

    def fetchone(self) -> None:
        return None

    def fetchall(self) -> list[tuple[object, ...]]:
        return []


class _Conexion:
    def __init__(self) -> None:
        self.sql: list[str] = []

    def execute(self, sql: str, params: list[object] | None = None) -> _Cursor:
        self.sql.append(sql)
        return _Cursor()

    def __enter__(self) -> _Conexion:
        return self

    def __exit__(self, *_: object) -> None:
        return None


_SIN_FILTROS = LicitacionesFilters()

#: Las agregaciones que sirven las vistas de Mercado y el Resumen. Quedan fuera las que leen
#: filas y no agregan (``tecnologia_detalle_items``) y las de
#: módulos SAP, que evalúan expresiones regulares sobre ``titulo``: una columna
#: de ~67 bytes de media que doblaría el índice.
_AGREGACIONES: dict[str, Callable[[AggregateRepository], object]] = {
    "organos_totales": lambda r: r.organos_totales(_SIN_FILTROS, q_folded=None),
    "organos_ranking": lambda r: r.organos_ranking(_SIN_FILTROS, q_folded=None, limit=50),
    "organos_treemap": lambda r: r.organos_treemap(_SIN_FILTROS, q_folded=None, top_organos=30),
    "trends_daily": lambda r: r.trends_daily(_SIN_FILTROS),
    "trends_heatmap": lambda r: r.trends_heatmap(_SIN_FILTROS),
    "trends_yoy": lambda r: r.trends_yoy(_SIN_FILTROS, hoy=datetime(2026, 9, 25, tzinfo=UTC)),
    "trends_histogram": lambda r: r.trends_histogram(_SIN_FILTROS),
    "trends_cpv_series": lambda r: r.trends_cpv_series(_SIN_FILTROS, top_n=15),
    "geography_by_ccaa": lambda r: r.geography_by_ccaa(_SIN_FILTROS),
    "geography_by_provincia": lambda r: r.geography_by_provincia(_SIN_FILTROS),
    "forecast_count": lambda r: r.forecast_monthly(_SIN_FILTROS, metric="count"),
    "forecast_sum": lambda r: r.forecast_monthly(_SIN_FILTROS, metric="sum"),
    "tecnologias_total": lambda r: r.tecnologias_total_y_sin_clasificar(_SIN_FILTROS),
    "tecnologias_entries": lambda r: r.tecnologias_entries(_SIN_FILTROS),
    "tecnologias_organo": lambda r: r.tecnologias_cross_organo(
        _SIN_FILTROS, top_organos=10, top_techs=8
    ),
    "tecnologias_geo": lambda r: r.tecnologias_cross_geo(_SIN_FILTROS, top_ccaa=10, top_techs=8),
    "tecnologias_evolucion": lambda r: r.tecnologias_evolucion(_SIN_FILTROS, top_techs=8),
    # Repartos del Resumen: esconden duplicados, así que leen también `id_externo`.
    "overview_por_ccaa": lambda r: r.overview_por_ccaa(_SIN_FILTROS),
    "overview_por_mes": lambda r: r.overview_por_mes(_SIN_FILTROS),
    "overview_por_estado": lambda r: r.overview_por_estado_y_embudo(_SIN_FILTROS),
}


_SAP = LicitacionesFilters(tecnologia="SAP")

#: Con una tecnología —la del filtro o la que ya exige la consulta— el índice es
#: ``idx_lic_tecnologia_cubriente``, que no lleva ``id_externo``.
_AGREGACIONES_CON_TECNOLOGIA: dict[str, Callable[[AggregateRepository], object]] = {
    "organos_totales": lambda r: r.organos_totales(_SAP, q_folded=None),
    "organos_ranking": lambda r: r.organos_ranking(_SAP, q_folded=None, limit=50),
    "trends_daily": lambda r: r.trends_daily(_SAP),
    "trends_cpv_series": lambda r: r.trends_cpv_series(_SAP, top_n=15),
    "geography_by_ccaa": lambda r: r.geography_by_ccaa(_SAP),
    "forecast_sum": lambda r: r.forecast_monthly(_SAP, metric="sum"),
    "tecnologias_total": lambda r: r.tecnologias_total_y_sin_clasificar(_SAP),
    "tecnologia_detalle_kpis": lambda r: r.tecnologia_detalle_kpis(
        _SIN_FILTROS, tech_codes=["SAP"]
    ),
    **{
        nombre: _AGREGACIONES[nombre]
        for nombre in (
            "tecnologias_entries",
            "tecnologias_organo",
            "tecnologias_geo",
            "tecnologias_evolucion",
        )
    },
}


def _columnas_leidas(consulta: Callable[[AggregateRepository], object]) -> set[str]:
    columnas = _columnas_de_licitaciones()
    assert {"fecha_publicacion", "organo_id", "titulo", "importe"} <= columnas, (
        "el parseo del esquema falla y el resto del test no miraría nada"
    )
    conexion = _Conexion()
    with connect_read_de_aggregates(return_value=conexion):
        consulta(AggregateRepository())

    assert conexion.sql
    return columnas & set(re.findall(r"[a-z_][a-z0-9_]*", "\n".join(conexion.sql).lower()))


@pytest.mark.parametrize("nombre", sorted(_AGREGACIONES))
def test_las_agregaciones_de_mercado_solo_leen_columnas_del_indice(nombre: str) -> None:
    leidas = _columnas_leidas(_AGREGACIONES[nombre])
    fuera = leidas - {"fecha_publicacion", *COLUMNAS_CUBIERTAS}
    assert not fuera, (
        f"{nombre} lee {sorted(fuera)}, que no está en idx_lic_analitica: "
        "añadirla al índice (revisión nueva) o sacarla de la consulta"
    )


@pytest.mark.parametrize("nombre", sorted(_AGREGACIONES_CON_TECNOLOGIA))
def test_con_una_tecnologia_solo_leen_columnas_de_su_indice(nombre: str) -> None:
    leidas = _columnas_leidas(_AGREGACIONES_CON_TECNOLOGIA[nombre])
    fuera = leidas - {"tecnologia", "fecha_publicacion", *COLUMNAS_CON_TECNOLOGIA}
    assert not fuera, f"{nombre} lee {sorted(fuera)}, que no está en idx_lic_tecnologia_cubriente"
