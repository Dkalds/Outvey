"""SLA por fuente: frescura, latencia observada y degradación."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from db.repositories.source_health import SourceHealthRepository
from services.source_health import (
    FuenteParada,
    SourceFreshness,
    fuentes_paradas,
    get_source_freshness,
)

#: Horas que dan PLACSP por parada en cualquier fecha: sus cuatro días hábiles ocupan
#: hasta diez naturales en el peor puente.
_PARADA_SIEMPRE = 24 * 12


def _hace(horas: float) -> str:
    return (datetime.now(UTC) - timedelta(hours=horas)).isoformat()


def _fila(
    source: str, status: str, exito_hace_h: float | None, **campos: object
) -> dict[str, object]:
    return {
        "source": source,
        "status": status,
        "last_started_at": _hace(0),
        "last_success_at": None if exito_hace_h is None else _hace(exito_hace_h),
        "fetched": 0,
        "parsed": 0,
        "discarded": 0,
        "errors": 0,
        **campos,
    }


def _con_dato(source: str, dato_hace_h: float) -> dict[str, object]:
    """Pasadas en verde hace un rato, con el último dato de hace ``dato_hace_h``."""
    return _fila(source, "success", 1, last_seen_updated=_hace(dato_hace_h))


def _frescura(*filas: dict[str, object], latencia: dict[str, tuple[int, int]] | None = None):
    with (
        patch.object(SourceHealthRepository, "list_health", return_value=list(filas)),
        patch("services.source_health.LATENCIA") as precalculo,
    ):
        precalculo.obtener.return_value = latencia or {}
        return get_source_freshness()


def _por_id(*filas: dict[str, object]) -> dict[str, SourceFreshness]:
    return {s.source: s for s in _frescura(*filas).sources}


def test_source_freshness_exposes_latency_and_stale_cursor():
    result = _frescura(
        _fila("placsp", "success", 2, last_seen_updated=_hace(0)),
        _fila("pscp_cat", "failed", 80, last_seen_updated="2026-06-19T00:00:00+00:00", errors=1),
        latencia={"placsp": (1, 1)},
    )

    por_id = {s.source: s for s in result.sources}
    assert por_id["placsp"].detected_within_24h_pct == 100.0
    assert por_id["placsp"].sample_size == 1
    assert not por_id["placsp"].is_degraded
    assert por_id["pscp_cat"].is_degraded
    assert por_id["pscp_cat"].warning is not None
    assert result.healthy_sources_pct == 50.0


def test_los_lotes_historicos_no_cuentan_como_fuentes():
    """Un ``bulk_YYYYMM`` es la carga de un mes: contarlo dejaba un aviso que no se apaga."""
    lotes = {
        "bulk_202607": ("failed", None),
        "bulk_202608": ("running", None),
        "placsp_watched_company_awards_bulk_202606": ("success", 300),
    }
    result = _frescura(
        _fila("placsp", "success", 2),
        *(_fila(lote, status, exito) for lote, (status, exito) in lotes.items()),
    )

    por_id = {s.source: s for s in result.sources}
    assert not por_id["placsp"].is_backfill
    for lote, (status, _) in lotes.items():
        assert por_id[lote].is_backfill, lote
        assert not por_id[lote].is_degraded, lote
        assert por_id[lote].status == status, "no cuenta, pero tampoco se esconde"
    assert (result.healthy_sources, result.total_sources) == (1, 1)
    assert result.healthy_sources_pct == 100.0

    solo_lotes = _frescura(_fila("bulk_202607", "failed", None))
    assert (solo_lotes.healthy_sources, solo_lotes.total_sources) == (0, 0)


def test_cada_fuente_se_mide_contra_el_sla_de_su_registro():
    """Las RSS regionales son semanales: 60 h sin run no es una degradación."""
    por_id = _por_id(
        *(_fila(s, "success", 60) for s in ("galicia_rss", "placsp", "conector_sin_registrar"))
    )

    assert not por_id["galicia_rss"].is_degraded
    assert por_id["placsp"].is_degraded
    # Sin registro no hay SLA propio: se queda con el umbral del carril diario.
    assert por_id["conector_sin_registrar"].is_degraded


def test_una_fuente_retirada_no_deja_el_panel_degradado():
    """Su última fila sigue en la tabla: contarla sería un aviso que no se apaga."""
    result = _frescura(_fila("placsp", "success", 1), _fila("tacrc", "success", 9000))

    assert [s.source for s in result.sources] == ["placsp"]
    assert (result.healthy_sources, result.total_sources) == (1, 1)


def test_una_fuente_apagada_a_proposito_ni_se_degrada_ni_cuenta():
    """El panel decía «9 de 10 fuentes» por una fuente sin su variable de entorno."""
    apagada = _con_dato("placsp_agregadas", 24 * 60) | {"status": "disabled"}
    result = _frescura(_fila("placsp", "success", 1), apagada)

    por_id = {s.source: s for s in result.sources}
    assert por_id["placsp_agregadas"].is_disabled
    assert not por_id["placsp_agregadas"].is_degraded
    assert (result.healthy_sources, result.total_sources) == (1, 1)


def test_una_fuente_congelada_se_degrada_aunque_sus_pasadas_vayan_bien():
    """PLACSP del 2026-12-14 al 21: `success` cada 4 h con cero avisos leídos."""
    por_id = _por_id(_con_dato("placsp", 24 * 7), _con_dato("ted", 24))

    assert por_id["placsp"].is_degraded
    assert (por_id["placsp"].warning or "").startswith("Las pasadas van bien, pero los datos")
    assert not por_id["ted"].is_degraded


@pytest.mark.parametrize(
    ("cambios", "exito_hace_h", "empieza_por"),
    [
        # El cursor también se queda quieto cuando la que falla es la ingesta.
        (
            {"status": "failed"},
            72,
            "La última ingesta exitosa fue hace 72.0 horas. Los datos llegan hasta el ",
        ),
        ({"status": "failed"}, 1, "Los datos llegan hasta el "),
        (
            {"status": "partial", "parsed": 120, "errors": 3},
            1,
            "La última pasada terminó con 3 avisos sin leer. Los datos llegan hasta el ",
        ),
    ],
    ids=["atrasada", "fallida", "parcial"],
)
def test_con_la_pasada_mal_no_se_dice_que_va_bien(
    cambios: dict[str, object], exito_hace_h: float, empieza_por: str
):
    """La causa va delante y la fecha hasta la que hay datos, siempre."""
    # La hora se calcula aquí y no en los parámetros, que se evalúan al recoger la suite.
    exito = {"last_success_at": _hace(exito_hace_h)}
    placsp = _por_id(_con_dato("placsp", 24 * 7) | exito | cambios)["placsp"]

    assert placsp.is_degraded
    assert (placsp.warning or "").startswith(empieza_por)


def _paradas(*filas: dict[str, object]) -> list[FuenteParada]:
    with patch.object(SourceHealthRepository, "list_health", return_value=list(filas)):
        return fuentes_paradas()


def test_un_fin_de_semana_sin_publicar_no_es_una_parada():
    filas = [
        _con_dato("placsp", _PARADA_SIEMPRE),
        _con_dato("ted", 24 * 3),
        _con_dato("bulk_202610", 24 * 60),
    ]
    (parada,) = _paradas(*filas)

    assert "PLACSP" in parada.nombre
    assert parada.ultimo_dato == filas[0]["last_seen_updated"]


#: Las que traen licitaciones en plazo, y cuántos días hábiles aguanta cada una. Las tres
#: últimas no miden la antigüedad del dato: cuenta desde la última pasada buena.
_HABILES = {
    "placsp": 4,
    "ted": 7,
    "placsp_agregadas": 4,
    "pscp": 3,
    "galicia_rss": 7,
    "euskadi_rss": 7,
}
_SIN_ANTIGUEDAD = ("pscp", "galicia_rss", "euskadi_rss")


def test_avisa_de_cualquiera_que_traiga_licitaciones_en_plazo():
    """Que se paren las agregadas, la PSCP o un RSS también deja huecos en el Radar."""
    de_otra_cosa = ("placsp_watched_company_awards", "placsp_menores", "placsp_consultas")
    filas = [
        _fila(source, "failed", 24 * 40, last_seen_updated=_hace(24 * 40))
        for source in (*_HABILES, *de_otra_cosa)
    ]

    assert [p.nombre for p in _paradas(*filas)] == [
        "PLACSP",
        "TED",
        "Plataformas autonómicas",
        "Catalunya",
        "Galicia",
        "Euskadi",
    ]
    assert _paradas(*(fila | {"status": "disabled"} for fila in filas)) == []


@pytest.mark.parametrize("source", _SIN_ANTIGUEDAD)
def test_sin_medir_el_dato_solo_avisa_si_no_se_consigue_leer(source: str):
    viejo = {"last_seen_updated": _hace(24 * 40)}
    # Se lee bien y no hay nada nuevo: no se sabe cuánto es normal.
    assert _paradas(_fila(source, "success", 1, **viejo)) == []
    # Un tropiezo no es un parón, ni que la pasada no termine si el cursor avanza.
    assert _paradas(_fila(source, "failed", 30, **viejo)) == []
    assert _paradas(_fila(source, "running", 24 * 40, last_seen_updated=_hace(20))) == []
    # Nunca ha terminado bien: hasta donde llegó el cursor, si hay.
    (parada,) = _paradas(_fila(source, "failed", None, **viejo))
    assert parada.ultimo_dato == viejo["last_seen_updated"]
    assert _paradas(_fila(source, "failed", None)) == []


@pytest.mark.parametrize("source", _HABILES)
@pytest.mark.parametrize(
    ("ultimo", "vencen"),
    [
        # Semana Santa: el Jueves Santo es el 25 y el Viernes Santo no cuenta. Con las
        # 96 h naturales avisaba el domingo, o el lunes 29, sin que nadie publicara.
        ("2027-03-24T18:18", {3: "2027-03-30", 4: "2027-03-31", 7: "2027-04-05"}),
        ("2027-03-25T18:18", {3: "2027-03-31", 4: "2027-04-01", 7: "2027-04-06"}),
        ("2026-12-11T18:18", {3: "2026-12-16", 4: "2026-12-17", 7: "2026-12-22"}),
        # El puente de diciembre: el 8 es martes.
        ("2026-12-04T18:18", {3: "2026-12-10", 4: "2026-12-11", 7: "2026-12-16"}),
        # Navidad, Año Nuevo y Reyes caen en viernes, viernes y miércoles.
        ("2026-12-24T12:00", {3: "2026-12-30", 4: "2026-12-31", 7: "2027-01-07"}),
        # El parón de verdad del 14 de diciembre, lunes: las mismas 96 h en PLACSP.
        ("2026-12-14T12:00", {3: "2026-12-17", 4: "2026-12-18", 7: "2026-12-23"}),
    ],
    ids=["semana_santa", "jueves_santo", "fin_de_semana", "puente", "navidad", "semana_normal"],
)
def test_el_plazo_para_dar_una_fuente_por_parada_no_cuenta_los_dias_sin_publicar(
    monkeypatch: pytest.MonkeyPatch, source: str, ultimo: str, vencen: dict[int, str]
):
    vence = datetime.fromisoformat(f"{vencen[_HABILES[source]]}{ultimo[10:]}+00:00")
    marca = {"last_seen_updated": f"{ultimo}+00:00"}
    fila = _con_dato(source, 1) | marca
    if source in _SIN_ANTIGUEDAD:
        fila = _fila(source, "failed", 1, **marca) | {"last_success_at": f"{ultimo}+00:00"}

    def paradas_a(momento: datetime) -> int:
        class Reloj(datetime):
            @classmethod
            def now(cls, tz=None):
                return momento

        monkeypatch.setattr("services.source_health.datetime", Reloj)
        return len(fuentes_paradas())

    with patch.object(SourceHealthRepository, "list_health", return_value=[fila]):
        antes, despues = paradas_a(vence), paradas_a(vence + timedelta(minutes=1))
    assert (antes, despues) == (0, 1)


# Un `partial` (algún aviso no se pudo leer) que ingirió está al día. Mientras sólo
# `success` renovaba `last_success_at`, una fuente con un aviso ilegible por pasada
# salía atrasada para siempre.


def test_un_parcial_solo_degrada_si_no_ingirio():
    con_ingesta = _por_id(_fila("placsp", "partial", 2, parsed=120, errors=1))["placsp"]
    assert not con_ingesta.is_degraded
    assert con_ingesta.errors == 1
    assert con_ingesta.warning == "La última pasada terminó con 1 aviso sin leer."

    assert _por_id(_fila("placsp", "partial", 2, parsed=0, errors=40))["placsp"].is_degraded


def test_un_parcial_solo_renueva_last_success_at_si_ingirio(tmp_db):
    repo = SourceHealthRepository()

    def exito_tras_un_parcial(parsed: int) -> object:
        repo.mark_completed(
            source="placsp",
            status="partial",
            fetched=parsed,
            parsed=parsed,
            discarded=0,
            errors=1,
            cursor_value=None,
        )
        (fila,) = repo.list_health()
        return fila["last_success_at"]

    assert exito_tras_un_parcial(parsed=0) is None
    renovado = exito_tras_un_parcial(parsed=120)
    assert renovado is not None
    assert exito_tras_un_parcial(parsed=0) == renovado
