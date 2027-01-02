"""Lo que se publicó hace días y nos llegó hoy se reconoce; una carga de histórico, no."""

from __future__ import annotations

from datetime import timedelta

import pytest

from services.avisos import dias_de_retraso, texto_llegada
from services.email_digest import BloqueDigest, render_digest
from shared.dates import hoy_peninsular


@pytest.mark.parametrize(
    ("publicada", "llego", "cierra", "dias"),
    [
        ("2026-12-15", "2026-12-23T08:00:00+00:00", "2026-12-30", 8),
        ("2026-12-20", "2026-12-23T08:00:00+00:00", "2026-12-30", 3),
        ("2026-12-21", "2026-12-23T08:00:00+00:00", "2026-12-30", None),  # lo normal
        # Las 23:30 UTC del 22 ya son el 23 en la península.
        ("2026-12-20", "2026-12-22T23:30:00+00:00", "2026-12-30", 3),
        ("2026-12-15", "2026-12-23T08:00:00+00:00", "2026-12-23", 8),  # cierra el día que llega
        # Histórico: publicada hace más de un mes, ya cerrada al llegar o sin plazo.
        ("2026-10-15", "2026-12-23T08:00:00+00:00", "2026-12-30", None),
        ("2026-12-15", "2026-12-23T08:00:00+00:00", "2026-12-22", None),
        ("2026-12-15", "2026-12-23T08:00:00+00:00", None, None),
        (None, "2026-12-23T08:00:00+00:00", "2026-12-30", None),
        ("2026-12-15", None, "2026-12-30", None),
    ],
)
def test_solo_cuenta_el_retraso_que_quita_plazo(
    publicada: str | None, llego: str | None, cierra: str | None, dias: int | None
) -> None:
    assert dias_de_retraso(publicada, llego, cierra) == dias


def _licitacion(publicada_hace: int, llego_hace: int) -> dict[str, object]:
    hoy = hoy_peninsular()
    return {
        "id_externo": "L-1",
        "titulo": "Soporte SAP",
        "fecha_publicacion": (hoy - timedelta(days=publicada_hace)).isoformat(),
        "primera_extraccion": f"{hoy - timedelta(days=llego_hace)}T09:00:00+00:00",
        "fecha_limite": (hoy + timedelta(days=4)).isoformat(),
    }


@pytest.mark.parametrize(
    ("publicada_hace", "llego_hace", "dice"),
    [
        (8, 0, "Publicada hace 8 días, llegó hoy"),
        (8, 1, "Publicada hace 8 días, llegó ayer"),
        (8, 3, "Publicada hace 8 días, llegó hace 3 días"),
        (2, 0, ""),
        (8, 7, ""),
    ],
)
def test_el_correo_lo_dice_junto_a_la_licitacion(
    publicada_hace: int, llego_hace: int, dice: str
) -> None:
    licitacion = _licitacion(publicada_hace, llego_hace)
    assert texto_llegada(licitacion) == dice

    texto, html = render_digest(
        bloques=[BloqueDigest(etiqueta="Mi SAP", licitaciones=[licitacion])],
        frecuencia="daily",
        base_url=None,
        baja_url=None,
    )
    assert ("llegó" in texto, "llegó" in html) == (bool(dice), bool(dice))
    assert dice in texto and dice in html
