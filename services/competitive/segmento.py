"""Por qué le toca a una organización que una empresa vigilada haya ganado un contrato.

Lo dicen el correo de empresas vigiladas (``scheduler/competitor_alerts.py``) y las
novedades de Competidores (``services/competitive/movimientos.py``), con las mismas palabras.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache

from db.repositories.cuentas import MotivoSegmento, SegmentoRepository
from db.sql_fragments import plegar_organo
from observability import get_logger

log = get_logger(__name__)


def en_mi_segmento(organo: str | None, cpv: str | None) -> list[tuple[int, MotivoSegmento]]:
    """Qué organizaciones tienen un contrato de ese órgano y CPV en su terreno.

    Devuelve `(organization_id, motivo)`. La alerta de competidor sin este
    cruce es un boletín de todo lo que hace una empresa: quien vigila a tres
    grandes recibe veinte adjudicaciones al día y ninguna le toca. Con él, el
    aviso puede decir **por qué** le importa —«en un órgano que sigues», «en un
    CPV donde tienes ofertas abiertas»—, que es lo que hace que se abra.

    Una consulta por adjudicación, no una por organización: la inversa la
    resuelve el repositorio. Si falla, la novedad sale sin su motivo.
    """
    try:
        return SegmentoRepository().organizaciones_en_segmento(
            organo_norm=plegar_organo(organo), cpv=cpv
        )
    except Exception as exc:
        log.warning("competitor_segmento_error", error=str(exc)[:200])
        return []


def motivo_legible(motivo: MotivoSegmento) -> str:
    """El «por qué te importa» que acompaña a una adjudicación."""
    referencia = str(motivo.get("referencia") or "").strip()
    if motivo.get("motivo") == "cuenta":
        return f"en {referencia}, que sigues" if referencia else "en un órgano que sigues"
    if referencia:
        return f"mismo CPV que «{referencia[:60]}», que tienes abierta"
    return "en un CPV donde tienes ofertas abiertas"


def motivos_para(organization_id: int) -> Callable[[str | None, str | None], str | None]:
    """El motivo de un ``(órgano, cpv)`` para esa organización, sin repetir la consulta."""

    @cache
    def motivo_de(organo: str | None, cpv: str | None) -> str | None:
        motivo = dict(en_mi_segmento(organo, cpv)).get(organization_id)
        return motivo_legible(motivo) if motivo else None

    return motivo_de
