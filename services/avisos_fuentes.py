"""Por correo: una fuente de licitaciones en plazo se ha parado, o ha vuelto (ADR-027).

Un día sin correo porque PLACSP no trae nada se lee como un día sin concursos. Qué es
«parada» lo decide lo mismo que la franja de la consola
(:func:`services.source_health.fuentes_paradas`, en días hábiles), y se dice de dos maneras:

- En cualquier resumen que salga mientras dura, una línea (:func:`avisos_del_correo`).
- Aunque no haya nada más que contar, un aviso al pararse y otro al volver, con lo que
  trajo la vuelta. Va por el outbox: respeta la pausa, los días y la baja de cada persona.

A quién se le ha dicho ya sale de sus propios eventos, sin otra tabla.
"""

from __future__ import annotations

import json
from datetime import timedelta

from db.events import EventoDominio, append_domain_event, eventos_de_agregados
from db.repositories.organizations import OrganizationRepository
from db.repositories.source_health import SourceHealthRepository
from db.repositories.watchlist_rules import reglas_que_recibe
from observability.logging import get_logger
from services.avisos_perfil import tiene_perfil
from services.email_digest import DIAS_CIERRE_PROXIMO, AvisoDeFuente
from services.email_html import contar, fecha_legible
from services.source_health import FuenteParada, fuentes_paradas
from shared.dates import ahora_peninsular, hoy_peninsular, instante_utc
from shared.events import FUENTE_PARADA
from shared.fuentes import ESTADO_FUENTE_APAGADA, REGISTERED_SOURCES, RegisteredSource
from shared.types import JsonDict

log = get_logger(__name__)


def _dia(instante: object) -> str:
    return fecha_legible(ahora_peninsular(instante_utc(instante)).date(), hoy_peninsular())


def _aviso_de_parada(parada: FuenteParada) -> AvisoDeFuente:
    hasta = _dia(parada.ultimo_dato)
    return AvisoDeFuente(
        f"{parada.nombre}, sin datos nuevos desde el {hasta}",
        f"Los datos de {parada.nombre} llegan hasta el {hasta}. "
        "Pueden faltar licitaciones y cambios posteriores.",
    )


def _sin_avisar(avisadas: set[int]) -> dict[int, list[int]]:
    """Por organización, quién recibe licitaciones nuevas y aún no lo sabe. Cada persona, una vez.

    Las recibe por una regla o por su perfil; a los demás el silencio no les dice nada.
    """
    personas: dict[int, list[int]] = {}
    vistas = set(avisadas)
    for organization_id, user_id in OrganizationRepository().membresias_con_cuenta_activa():
        if user_id in vistas:
            continue
        if tiene_perfil(organization_id, user_id) or any(
            regla["active"] for regla in reglas_que_recibe(user_id)
        ):
            vistas.add(user_id)
            personas.setdefault(organization_id, []).append(user_id)
    return personas


def _aviso_de_vuelta(fuente: RegisteredSource, parada: EventoDominio) -> AvisoDeFuente:
    """Con lo que ha entrado desde que se avisó del parón: hasta entonces no llegaba nada."""
    hoy = hoy_peninsular()
    avisado = instante_utc(parada["created_at"])
    en_plazo = cierran = 0
    if avisado is not None:
        en_plazo, cierran = SourceHealthRepository().llegadas_en_plazo(
            fuente.source_id,
            desde=avisado,
            hoy=hoy,
            pronto=hoy + timedelta(days=DIAS_CIERRE_PROXIMO),
        )
    frases = [f"Llevaban parados desde el {_dia(parada['payload']['desde'])}."]
    if en_plazo:
        trae = f"La vuelta trae {contar(en_plazo, 'licitación', 'licitaciones')} en plazo"
        pronto = f"; {contar(cierran, 'cierra', 'cierran')} en una semana o menos"
        frases.append(f"{trae}{pronto if cierran else ''}.")
    return AvisoDeFuente(f"Vuelven a llegar datos de {fuente.nombre_corto}", " ".join(frases))


def emitir_avisos_de_fuentes() -> int:
    """Un evento por organización cuando una fuente se para, y el que lo cierra cuando vuelve.

    La vuelta se le cuenta a quien se le contó el parón. Devuelve cuántos escribió.
    """
    # Apagar una fuente parada no es que vuelva: su parón sigue abierto hasta que traiga datos.
    apagadas = {
        fila["source"]
        for fila in SourceHealthRepository().list_health()
        if fila["status"] == ESTADO_FUENTE_APAGADA
    }
    fuentes = {
        f.nombre_corto: f
        for f in REGISTERED_SOURCES
        if f.trae_convocatorias and f.source_id not in apagadas
    }
    paradas = {p.nombre: p for p in fuentes_paradas()}
    eventos = eventos_de_agregados(FUENTE_PARADA, "fuente", list(fuentes))
    emitidos = 0
    for nombre, fuente in fuentes.items():
        previos = eventos.get(nombre, [])
        cerrados = {e["payload"].get("cierra") for e in previos}
        abiertos = [e for e in previos if e["payload"]["parada"] and e["id"] not in cerrados]
        if parada := paradas.get(nombre):
            avisadas = {s["user_id"] for e in abiertos for s in e["payload"]["seguidores"]}
            aviso = _aviso_de_parada(parada)
            for organization_id, personas in _sin_avisar(avisadas).items():
                seguidores = [
                    {"user_id": persona, "organization_id": organization_id} for persona in personas
                ]
                _emitir(nombre, aviso, parada.ultimo_dato, organization_id, seguidores)
                emitidos += 1
        elif abiertos:
            aviso = _aviso_de_vuelta(fuente, abiertos[0])
            for abierto in abiertos:
                previo = abierto["payload"]
                _emitir(
                    nombre,
                    aviso,
                    previo["desde"],
                    previo["organization_id"],
                    previo["seguidores"],
                    cierra=abierto["id"],
                )
                emitidos += 1
    return emitidos


def _emitir(
    fuente: str,
    aviso: AvisoDeFuente,
    desde: str,
    organization_id: int,
    seguidores: list[dict[str, int]],
    *,
    cierra: int | None = None,
) -> None:
    """``cierra`` es el evento del parón que termina; sin él, empieza uno."""
    append_domain_event(
        FUENTE_PARADA,
        fuente,
        "fuente",
        {
            "fuente": fuente,
            "parada": cierra is None,
            "cierra": cierra,
            "desde": desde,
            "aviso_titulo": aviso.titulo,
            "detalle": aviso.detalle,
            "organization_id": organization_id,
            "seguidores": seguidores,
        },
        organization_id=organization_id,
    )


def paradas_para_el_correo() -> list[FuenteParada]:
    """Las paradas ahora. Si no se pueden leer, el correo sale sin la línea."""
    try:
        return fuentes_paradas()
    except Exception:
        log.warning("correo_sin_estado_de_fuentes", exc_info=True)
        return []


def avisos_del_correo(filas: list[JsonDict], paradas: list[FuenteParada]) -> list[AvisoDeFuente]:
    """Un aviso por fuente: que sigue parada o, si no, lo último que cuenta la cola.

    ``filas`` son las de la cola que traen un ``fuente.parada``.
    """
    ahora = {p.nombre: _aviso_de_parada(p) for p in paradas}
    en_cola: dict[str, AvisoDeFuente] = {}
    # `entry_id` lleva el id del evento en negativo: de mayor a menor, el último gana.
    for fila in sorted(filas, key=lambda f: -int(f["entry_id"])):
        payload = json.loads(fila["evento_payload"])
        en_cola[payload["fuente"]] = AvisoDeFuente(payload["aviso_titulo"], payload["detalle"])
    return list({**en_cola, **ahora}.values())
