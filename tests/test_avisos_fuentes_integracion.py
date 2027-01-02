"""Una fuente se para y vuelve, de su registro de salud al correo. Con Postgres.

CU-04 — el resumen dice si le faltan datos, y un parón no se queda en silencio.

La lección que protege: en diciembre de 2026 PLACSP pasó días sin traer nada y el correo
no decía nada, que se lee como un día sin concursos. Solo el transporte es un doble.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from db.database import connect, set_cursor
from db.events import get_events_by_type
from db.repositories import notification_preferences as prefs
from db.repositories.organizations import OrganizationRepository
from db.repositories.source_health import SourceHealthRepository
from db.repositories.user_profiles import upsert_user_profile
from scheduler.jobs import event_dispatch
from scheduler.watchlist_alerts import send_pending_digests
from services.avisos_fuentes import emitir_avisos_de_fuentes
from services.email_html import fecha_legible
from shared.dates import ahora_peninsular, hoy_peninsular
from shared.events import FUENTE_PARADA
from tests.escenarios import sembrar_licitacion
from tests.recorridos import insertar
from tests.usuarios import crear_miembro, crear_organizacion, crear_usuario_con_organizacion

pytestmark = pytest.mark.usefixtures("tmp_db")

ANA = "ana@example.test"
#: Sus cuatro días hábiles ocupan hasta diez naturales en el peor puente.
_PARADA_SIEMPRE = timedelta(days=12)


def _placsp_hasta(hace: timedelta) -> str:
    """Deja el último dato de PLACSP en ese momento, y dice qué día fue."""
    ultimo = datetime.now(UTC) - hace
    set_cursor("placsp", last_seen_updated=ultimo.isoformat())
    SourceHealthRepository().mark_completed(
        source="placsp",
        status="success",
        fetched=0,
        parsed=0,
        discarded=0,
        errors=0,
        cursor_value=None,
    )
    return fecha_legible(ahora_peninsular(ultimo).date(), hoy_peninsular())


def _llega(id_externo: str, cierra_en: int, **campos: Any) -> None:
    ahora = datetime.now(UTC)
    sembrar_licitacion(
        id_externo,
        f"Contrato {id_externo}",
        estado="PUB",
        fecha_limite=(hoy_peninsular() + timedelta(days=cierra_en)).isoformat(),
        fecha_extraccion_ts=ahora,
        primera_extraccion_ts=ahora,
        **campos,
    )


def _avisos() -> list[dict[str, Any]]:
    return [e["payload"] for e in get_events_by_type(FUENTE_PARADA)]


@pytest.fixture()
def correos(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    envio = MagicMock(return_value=True)
    monkeypatch.setattr("scheduler.watchlist_alerts.enviar_email_transaccional", envio)
    monkeypatch.setattr("observability.alerts.enviar_email_transaccional", envio)
    monkeypatch.setattr(event_dispatch, "_canal_cache", lambda: None)
    return envio


@pytest.fixture()
def ana() -> int:
    """Ana busca SAP y nada más que eso; su compañero no espera licitaciones."""
    persona, org = crear_usuario_con_organizacion(ANA)
    crear_miembro(org, "luis@example.test")
    upsert_user_profile({"afinidad_keywords": ["SAP"]}, org, user_id=persona)
    return persona


def test_un_paron_se_cuenta_al_empezar_y_al_volver(ana: int, correos: MagicMock) -> None:
    _placsp_hasta(timedelta(days=1))
    assert emitir_avisos_de_fuentes() == 0

    desde = _placsp_hasta(_PARADA_SIEMPRE)
    assert emitir_avisos_de_fuentes() == 1
    assert [s["user_id"] for s in _avisos()[0]["seguidores"]] == [ana]
    # Sigue parada: otra pasada no lo repite.
    assert emitir_avisos_de_fuentes() == 0

    event_dispatch.dispatch_pending()
    assert send_pending_digests("daily") == 1
    correo = correos.call_args.kwargs
    assert correo["to_addr"] == ANA
    assert correo["subject"] == f"Outvey · PLACSP, sin datos nuevos desde el {desde}"
    assert f"Los datos de PLACSP llegan hasta el {desde}." in correo["texto"]
    assert "0 licitaciones" not in correo["texto"]
    assert correo["unsubscribe_url"] in correo["texto"]
    assert send_pending_digests("daily") == 0

    _llega("V-PRONTO", 3)
    _llega("V-LEJOS", 20)
    _llega("V-CERRADA", -2)
    _llega("V-TED", 20, fuente="ted")
    _placsp_hasta(timedelta(hours=1))
    assert emitir_avisos_de_fuentes() == 1
    assert emitir_avisos_de_fuentes() == 0
    event_dispatch.dispatch_pending()
    send_pending_digests("daily")
    correo = correos.call_args.kwargs
    assert correo["subject"] == "Outvey · Vuelven a llegar datos de PLACSP"
    assert (
        f"Llevaban parados desde el {desde}. La vuelta trae 2 licitaciones en plazo; "
        "1 cierra en una semana o menos." in correo["texto"]
    )
    # El siguiente parón es otro, y se vuelve a contar.
    _placsp_hasta(_PARADA_SIEMPRE)
    assert emitir_avisos_de_fuentes() == 1


def test_una_opcional_que_no_se_lee_tambien_avisa_y_apagarla_no_es_que_vuelva(
    ana: int, correos: MagicMock
) -> None:
    def _pasada(status: str) -> None:
        SourceHealthRepository().mark_completed(
            source="pscp",
            status=status,
            fetched=0,
            parsed=0,
            discarded=0,
            errors=0,
            cursor_value=None,
        )

    _pasada("success")
    ultima = datetime.now(UTC) - _PARADA_SIEMPRE
    with connect() as c:
        c.execute(
            "UPDATE source_ingestion_health SET last_success_at = %s WHERE source = 'pscp'",
            (ultima.isoformat(),),
        )
    _pasada("failed")
    assert emitir_avisos_de_fuentes() == 1
    desde = fecha_legible(ahora_peninsular(ultima).date(), hoy_peninsular())
    assert _avisos()[0]["aviso_titulo"] == f"Catalunya, sin datos nuevos desde el {desde}"

    _pasada("disabled")
    assert emitir_avisos_de_fuentes() == 0

    _llega("V-PSCP", 20, fuente="pscp")
    _pasada("success")
    assert emitir_avisos_de_fuentes() == 1
    vuelta = _avisos()[-1]
    assert vuelta["aviso_titulo"] == "Vuelven a llegar datos de Catalunya"
    assert "La vuelta trae 1 licitación en plazo." in vuelta["detalle"]


def test_con_la_fuente_parada_lo_dice_cualquier_resumen(ana: int, correos: MagicMock) -> None:
    desde = _placsp_hasta(_PARADA_SIEMPRE)
    sembrar_licitacion("R-1", "Soporte SAP")
    regla = insertar("watchlist_rules", user_key="clave-ana", user_id=ana, nombre="Mi SAP")
    insertar(
        "pending_digests",
        user_key="clave-ana",
        user_id=ana,
        recipient_email=ANA,
        entry_id=regla,
        licitacion_id="R-1",
        frequency="weekly",
        matched_at="2026-12-28",
    )

    assert send_pending_digests("weekly") == 1
    correo = correos.call_args.kwargs
    assert "1 licitación nueva" in correo["subject"]
    assert correo["texto"].startswith(f"Los datos de PLACSP llegan hasta el {desde}.")
    assert "== Mi SAP (1) ==" in correo["texto"]


def test_quien_lo_apaga_no_recibe_el_correo_y_a_una_persona_le_llega_uno(
    ana: int, correos: MagicMock
) -> None:
    otra = crear_organizacion("otra")
    OrganizationRepository().add_membership(otra, ana, "member")
    upsert_user_profile({"cpvs": ["72"]}, otra, user_id=ana)
    _placsp_hasta(_PARADA_SIEMPRE)
    assert emitir_avisos_de_fuentes() == 1
    assert emitir_avisos_de_fuentes() == 0

    prefs.guardar_varias(ana, [(FUENTE_PARADA, "email", "off", None)])
    event_dispatch.dispatch_pending()
    assert send_pending_digests("daily") == 0
    correos.assert_not_called()


def test_la_ficha_dice_cuanto_tardo_en_llegar(client: TestClient, auth: dict[str, str]) -> None:
    hoy = datetime.now(UTC)
    for id_externo, hace in (("T-1", 8), ("T-2", 1)):
        _llega(
            id_externo,
            20,
            fecha_publicacion=(hoy - timedelta(days=hace)).date().isoformat(),
            primera_extraccion=hoy.replace(hour=12).isoformat(),
        )
    tardes = [
        client.get(f"/api/v1/licitaciones/{i}", headers=auth).json()["llego_dias_tarde"]
        for i in ("T-1", "T-2")
    ]
    assert tardes == [8, None]


def test_al_momento_sale_solo_y_con_su_baja(ana: int, correos: MagicMock) -> None:
    prefs.guardar_varias(ana, [(FUENTE_PARADA, "email", "immediate", None)])
    desde = _placsp_hasta(_PARADA_SIEMPRE)
    emitir_avisos_de_fuentes()
    event_dispatch.dispatch_pending()

    correo = correos.call_args.kwargs
    assert f"PLACSP, sin datos nuevos desde el {desde}" in correo["subject"]
    assert f"Los datos de PLACSP llegan hasta el {desde}." in correo["texto"]
    assert "Dejar de recibir este aviso por correo" in correo["texto"]
