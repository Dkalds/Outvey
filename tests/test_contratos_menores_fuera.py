"""Un contrato menor de PLACSP no cambia nada de lo que lista, cuenta o mide licitaciones.

Lo que filtra por universo (``universo_*_sql``) los aparta solo; lo demás lleva
``db.sql_fragments.excluir_contratos_menores_sql``. Aquí se siembra un menor que solo se
distingue de una licitación por su fuente y se exige que cada consulta responda lo mismo
que sin él. Después se siembra esa misma fila como licitación, y entonces sí tiene que
cambiar: si no, la comprobación de antes no diría nada.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from db import contrato_eventos, monitorizacion, watchlist_empresas
from db.database import connect
from db.repositories import adjudicaciones as adj_repo
from db.repositories import (
    cobertura,
    competencia_esperada,
    investigador,
    investigador_ficha,
    marcos,
    muestra_etiquetado,
    relanzamientos,
    relicitacion,
    renovaciones,
    resultados,
    similares,
    tasas_anulacion,
)
from db.repositories.aggregates import AggregateRepository, LicitacionesFilters
from db.repositories.busqueda import BusquedaRepository
from db.repositories.cuentas import CuentasRepository
from db.repositories.empresas import EmpresasReadRepository
from db.repositories.licitaciones import LicitacionRepository
from db.repositories.tecnologia_pliego import TecnologiaPliegoRepository
from db.repositories.tecnologias_keywords import TecnologiasKeywordsRepository
from db.repositories.watchlist import WatchlistRepository
from db.search_backend import hybrid_search_docs
from db.sql_fragments import UNIVERSO_CONTRATOS_MENORES, plegar_organo
from services.watchlist_rules import (
    WatchlistRule,
    count_matches,
    count_matches_bounded,
    serie_semanal,
)
from shared.dto import Ficha
from tests.escenarios import sembrar_licitacion
from tests.recorridos import insertar, sembrar_adjudicacion
from tests.semilla_ficha import FIRMES
from tests.usuarios import crear_usuario_con_organizacion

_HOY = datetime.now(UTC).date()
_ORGANO = "Diputación de Pruebas"
_ORGANO_ID = 55
_TITULO = "Mantenimiento de la sede electrónica"
_MARCO = "placsp:1:L/0"
_MENOR = "placsp_menores:20774386"
_DE_MENORES = {"fuente": "placsp_menores", "analysis_universe": UNIVERSO_CONTRATOS_MENORES}
_SIN_FILTROS = LicitacionesFilters()


def _dia(dias: int) -> str:
    return (_HOY + timedelta(days=dias)).isoformat()


def _sembrar(
    id_externo: str, *, importe: float, empresa_id: int | None = None, hace: int = 0, **campos: Any
) -> None:
    """Un contrato recién adjudicado que vence en tres meses, sin tecnología ni pliego.

    Con ``hace``, adjudicado y leído ese número de días antes.
    """
    sembrar_licitacion(
        id_externo,
        _TITULO,
        organo_contratacion=_ORGANO,
        ccaa="Galicia",
        importe=importe,
        importe_base_sin_iva=importe,
        importe_tipo="sin_iva",
        fecha_publicacion=_dia(0),
        fecha_limite=None,
        fecha_fin=_dia(90),
        procedimiento="6",
        fecha_extraccion=f"{_dia(0)}T08:00:00+00:00",
        fecha_extraccion_ts=f"{_dia(0)}T08:00:00+00:00",
        **{"estado": "RES", **campos},
    )
    sembrar_adjudicacion(
        id_externo,
        f"Empresa de {id_externo} SL",
        empresa_id=empresa_id,
        importe_adjudicado=importe,
        fecha_adjudicacion=_dia(1 - hace),
        primera_extraccion=f"{_dia(-hace)}T08:00:00+00:00",
        n_ofertas_recibidas=1,
        es_pyme=1,
    )
    insertar("contrato_eventos", licitacion_id=id_externo, tipo="adjudicacion", fecha=_dia(0))


def _sembrar_marco_desierto(importe: float) -> None:
    """De hace más de 180 días: lo de después con ese importe puede ser su nueva convocatoria.

    Y por ser un marco, un basado del mismo órgano puede colgar de él.
    """
    with connect() as c:
        c.execute(
            "INSERT INTO organos (organo_id, nombre_canonico, nombre_normalizado, "
            "created_at, updated_at) VALUES (%s, %s, %s, now(), now())",
            (_ORGANO_ID, _ORGANO, plegar_organo(_ORGANO)),
        )
    sembrar_licitacion(
        _MARCO,
        _TITULO,
        organo_contratacion=_ORGANO,
        organo_id=_ORGANO_ID,
        sistema_contratacion="marco",
        importe=importe,
        estado="RES",
        fecha_publicacion=_dia(-200),
        fecha_limite=_dia(-170),
    )
    resultado = resultados.ResultadoSinAdjudicar(licitacion_id=_MARCO, motivo="desierto")
    resultados.reemplazar_de_expedientes({_MARCO: [resultado]})


def _tasas() -> object:
    tasas_anulacion.recalcular(desde_iso=_dia(-365))
    return tasas_anulacion.tasas_por_organos([_ORGANO.lower()])


def _para_hoy(**rapido: Any) -> object:
    return AggregateRepository().overview_para_hoy(
        _SIN_FILTROS,
        hoy_iso=_dia(0),
        limite_48h_iso=_dia(2),
        hace_24h_iso=_dia(-1),
        **rapido,
    )


def _muestra_etiquetado() -> object:
    tamanos = muestra_etiquetado.tamanos_estratos(anio_desde=2023)
    filas = muestra_etiquetado.seleccionar(
        cuotas=dict.fromkeys(tamanos, 50), semilla="s", anio_desde=2023
    )
    return tamanos, {f["id_externo"] for f in filas}


def _muestra_llm() -> object:
    repo = TecnologiaPliegoRepository()
    tamanos = repo.tamanos_estratos_muestra()
    filas = repo.list_muestra_pending_llm_signal(
        cuotas=dict.fromkeys(tamanos, 50), semilla="s", prefijo_version="v"
    )
    return tamanos, {f["id_externo"] for f in filas}


def _vigilada() -> tuple[int, dict[str, Callable[[], Any]]]:
    """Una empresa, y lo que se cuenta de ella a quien la vigila y a quien es ella."""
    with connect() as c:
        fila = c.execute(
            "INSERT INTO empresas (nombre_canonico, created_at, updated_at) "
            "VALUES ('VIGILADA', '2026-09-01', '2026-09-01') RETURNING empresa_id"
        ).fetchone()
    empresa_id = int(fila[0])
    user_id, org = crear_usuario_con_organizacion("vigila@example.test")
    watchlist_empresas.add_entry(
        watchlist_empresas.WatchlistEmpresaEntry(
            user_id=user_id, empresa_id=empresa_id, organization_id=org
        )
    )
    return empresa_id, {
        "movimientos_de_la_vigilada": lambda: watchlist_empresas.movimientos_vigiladas(
            user_id, org, desde_iso=_dia(-7)
        ),
        "aviso_de_la_vigilada": lambda: watchlist_empresas.nuevas_adjudicaciones_de_empresa(
            empresa_id, _dia(-7)
        ),
        "tu_historial": lambda: competencia_esperada.historial_propio(
            competencia_esperada.Segmento(cpv4="7200", organo_norm=plegar_organo(_ORGANO)),
            organization_id=org,
            empresa_ids=[empresa_id],
            nifs=[],
            excluir="otra",
        ),
        "referencias_sugeridas": lambda: competencia_esperada.adjudicaciones_propias_desde(
            empresa_ids=[empresa_id], nifs=[], desde=_dia(-7)
        ),
    }


#: Las consultas que recorren ``licitaciones`` o ``adjudicaciones`` sin acotar por universo.
#: La lista es a mano: una nueva se añade aquí (las de una empresa vigilada, arriba).
_CONSULTAS: dict[str, Callable[[], object]] = {
    "export": lambda: LicitacionRepository().fetch_for_pdf(),
    "novedades_en_directo": lambda: LicitacionRepository().fetch_recent(
        since_extraccion=_dia(-1), since_actualizacion=_dia(-1), limit=50
    ),
    "busqueda_avanzada": lambda: LicitacionRepository().search_advanced(solo_con_tecnologia=False),
    "busqueda_por_palabras": lambda: LicitacionRepository().search_fts_docs("mantenimiento"),
    "busqueda_hibrida": lambda: hybrid_search_docs("mantenimiento", [1.0] + [0.0] * 383),
    "paleta_expedientes": lambda: BusquedaRepository().expedientes("mantenimiento", 50),
    "paleta_organos": lambda: BusquedaRepository().organos("diputacion", 50),
    "alta_de_cuenta": lambda: CuentasRepository().buscar_organos(0, "diputacion", 50),
    "investigador_listado": lambda: investigador.anuncios_del_ambito(
        investigador.Ambito(), limit=50
    ),
    "investigador_recuento": lambda: investigador.contar_del_ambito(investigador.Ambito()),
    "investigador_ficha": lambda: investigador_ficha.contar(
        Ficha(texto=("mantenimiento",)), FIRMES, hoy=_HOY
    ),
    "predecesor": lambda: similares.candidatos_a_predecesor(
        id_externo="otra",
        organo_id=None,
        organo_contratacion=_ORGANO,
        cpv4="7200",
        antes_de=_dia(30),
    ),
    "similares": lambda: similares.candidatos_a_similar(id_externo="otra", cpv4="7200"),
    "tasa_de_anulacion": _tasas,
    "kpis": lambda: AggregateRepository().overview_kpis(_SIN_FILTROS),
    "indicadores": lambda: AggregateRepository().overview_adjudicaciones_indicadores(),
    "para_hoy": _para_hoy,
    "para_hoy_precalculado": lambda: _para_hoy(p75=1.0, total_activas=0),
    "importe_p75": lambda: AggregateRepository().importe_p75(),
    "importe_percentiles": lambda: AggregateRepository().importe_percentiles(),
    "completitud": lambda: AggregateRepository().quality_completitud(),
    "completitud_mensual": lambda: AggregateRepository().quality_completitud_mensual(
        desde_iso=_dia(-40)
    ),
    "codigos_de_lista": lambda: AggregateRepository().codigos_codelist(),
    "movimientos": contrato_eventos.eventos_recientes,
    "movimientos_por_tipo": contrato_eventos.eventos_por_tipo,
    "adjudicaciones": lambda: adj_repo.AdjudicacionRepository().list_paginated(),
    "directorio_de_empresas": lambda: EmpresasReadRepository().list_empresas(
        None, 50, 0, sort="nombre"
    ),
    "relanzamientos": relanzamientos.candidatas,
    "relicitacion": relicitacion.load_expedientes,
    "negocio_del_marco": lambda: marcos.negocio(
        [_MARCO], desde=_HOY, hasta=_HOY + timedelta(days=2)
    ),
    "ultimos_basados_del_organo": lambda: marcos.ultimos_del_organo(
        _MARCO, desde=_HOY, hasta=_HOY + timedelta(days=2), limite=50
    ),
    "retencion": lambda: adj_repo.AdjudicacionRepository().load_para_retencion(),
    "lead_time": lambda: adj_repo.lead_time_por_organo([_ORGANO], desde_iso=_dia(-30), n_minimo=1),
    "renovaciones": renovaciones.proximas_renovaciones,
    "renovaciones_por_empresa": renovaciones.resumen_por_empresa,
    "importes_del_organo": lambda: monitorizacion.importes_del_organo(_ORGANO, 12),
    "anomalias_licitaciones": monitorizacion.licitaciones_ultimas_24h,
    "anomalias_adjudicaciones": monitorizacion.adjudicaciones_ultimas_24h,
    "publicadas": lambda: monitorizacion.publicadas_en_los_ultimos_dias(7),
    "cobertura": lambda: cobertura.solape_por_ccaa(desde=_HOY - timedelta(days=7)),
    "impacto_de_keyword": lambda: TecnologiasKeywordsRepository().impacto("mantenimiento"),
    "prefijos_vigilados": lambda: WatchlistRepository().query_licitaciones_batch(
        [{"id": 1, "cpv_prefix": "72"}], _dia(-7)
    ),
    "muestra_etiquetado": _muestra_etiquetado,
    "muestra_llm": _muestra_llm,
    "etiquetado_cola": lambda: LicitacionRepository().get_unlabelled_candidates(),
    "etiquetado_azar": lambda: sorted(
        f["id_externo"] for f in LicitacionRepository().get_unlabelled_random(50)
    ),
    "deriva_del_modelo": lambda: LicitacionRepository().load_drift_window(_dia(-7), _dia(7)),
}


def test_un_contrato_menor_no_cambia_ninguna_consulta(tmp_db: Any) -> None:
    empresa_id, suyas = _vigilada()
    consultas = {**_CONSULTAS, **suyas}

    def responder() -> dict[str, object]:
        return {nombre: consulta() for nombre, consulta in consultas.items()}

    _sembrar_marco_desierto(9_000.0)
    suyo: dict[str, Any] = {
        "empresa_id": empresa_id,
        "organo_id": _ORGANO_ID,
        "sistema_contratacion": "basado_marco",
    }
    _sembrar("placsp:1:L/1", importe=100_000.0, **suyo)
    sin_el = responder()

    _sembrar(_MENOR, importe=9_000.0, **suyo, **_DE_MENORES)
    con_el = responder()
    assert {n for n in consultas if con_el[n] != sin_el[n]} == set()

    _sembrar("placsp:1:L/2", importe=9_000.0, **suyo)
    con_otra = responder()
    assert {n for n in consultas if con_otra[n] == sin_el[n]} == set()


def test_un_contrato_menor_no_es_historial_de_la_empresa_vigilada(tmp_db: Any) -> None:
    """Con uno viejo en Galicia, la primera licitación que gana allí sigue siendo novedad."""
    empresa_id, suyas = _vigilada()
    _sembrar(_MENOR, importe=9_000.0, empresa_id=empresa_id, hace=90, **_DE_MENORES)
    _sembrar("placsp:1:L/1", importe=100_000.0, empresa_id=empresa_id)

    novedades = [
        *suyas["movimientos_de_la_vigilada"]()["adjudicaciones"],
        *suyas["aviso_de_la_vigilada"](),
    ]
    assert [(f["licitacion_id"], f["ccaa_nueva"], f["cpv_nuevo"]) for f in novedades] == [
        ("placsp:1:L/1", True, True)
    ] * 2


def test_una_alerta_no_casa_con_un_contrato_menor(tmp_db: Any) -> None:
    """Las alertas no acotan por universo: lo aparta que llegue siempre cerrado y sin plazo."""
    regla = WatchlistRule(cpv="72")

    def casan() -> list[int]:
        semanas = sum(s["n"] for s in serie_semanal(regla))
        return [count_matches(regla), *count_matches_bounded([regla]), semanas]

    _sembrar(_MENOR, importe=9_000.0, **_DE_MENORES)
    assert casan() == [0, 0, 0]
    _sembrar("placsp:1:L/1", importe=9_000.0, estado="PUB")
    assert casan() == [1, 1, 1]


def test_quien_lo_busca_por_su_identificador_lo_encuentra(tmp_db: Any) -> None:
    _sembrar(_MENOR, importe=9_000.0, fuente="placsp_menores")

    assert [f["id"] for f in BusquedaRepository().expedientes(_MENOR, 5)] == [_MENOR]
    adjudicaciones, total = adj_repo.AdjudicacionRepository().list_paginated(licitacion_id=_MENOR)
    assert (total, adjudicaciones[0]["licitacion_id"]) == (1, _MENOR)
    # Un órgano que solo tiene contratos menores existe, y no suma ninguno.
    [organo] = BusquedaRepository().organos("diputacion", 5)
    assert (organo["titulo"], organo["subtitulo"]) == (_ORGANO, "0")
