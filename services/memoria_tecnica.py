"""El borrador de la memoria técnica de una oportunidad (CU-66, ADR-057).

Un apartado por criterio de juicio de valor de la ficha. El texto lo redacta la cola
(:func:`redactar_siguiente`) con el pliego y nada más: ningún documento de la organización
sale hacia el proveedor del modelo (ADR-040 §C). Nada de esto se envía a ningún sitio.
"""

from __future__ import annotations

import contextvars
from datetime import datetime
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from db.repositories import pursuit_memoria
from db.repositories.pursuit_memoria import ApartadoRow, EstadoApartado
from db.repositories.pursuits import PursuitRepository
from observability.logging import get_logger
from services.organizations import alcance_resuelto
from services.pursuits_reglas import PursuitNotFoundError, PursuitValidationError
from services.rag.borrador_memoria import (
    AvisoBorrador,
    Borrador,
    FuentePliego,
    RespuestaVacia,
    SinTextoDelPliego,
    criterios_de_juicio,
    redactar,
)
from shared.tenant_context import tenant_scope
from shared.tender_facts import WeightedCriterion

log = get_logger(__name__)

_pursuits = PursuitRepository()

_SIN_FICHA: Final = (
    "Falta la ficha del pliego: de ella salen los apartados de la memoria. Extráela primero."
)
_SIN_CRITERIOS: Final = (
    "La ficha de este pliego no trae criterios de juicio de valor, así que no hay apartados que "
    "redactar. Si el pliego pide una memoria, su estructura hay que leerla en él."
)
_FALLO: Final = "No se pudo redactar este apartado. Vuelve a pedirlo en unos minutos."
_CRITERIO_RETIRADO: Final = "El pliego ya no trae este criterio. Vuelve a pedir el borrador."


class ApartadoMemoria(BaseModel):
    """Un apartado: lo que pide el pliego y el borrador de la IA."""

    model_config = ConfigDict(extra="forbid")

    id: int
    criterio: str
    #: Lo que dice la ficha del criterio, solo si otro lote lo repite y así se distinguen.
    descripcion: str | None = None
    #: El de la ficha de hoy, no el de cuando se pidió.
    peso_pct: float | None = None
    estado: EstadoApartado
    #: Por qué está en error o por qué se paró antes de redactarlo.
    motivo: str | None = None
    #: El borrador de la IA, tal cual quedó tras la comprobación.
    texto_ia: str | None = None
    generado_at: datetime | None = None
    avisos: list[AvisoBorrador] = Field(default_factory=list)
    fuentes: list[FuentePliego] = Field(default_factory=list)


class MemoriaTecnica(BaseModel):
    """El borrador entero y en qué punto está."""

    model_config = ConfigDict(extra="forbid")

    pursuit_id: int
    licitacion_id: str
    apartados: list[ApartadoMemoria] = Field(default_factory=list)
    #: Hay un trabajo redactando ahora mismo.
    en_marcha: bool = False
    #: Por qué no hay apartados que redactar; ``None`` si los hay.
    sin_estructura: str | None = None
    #: Los criterios de la ficha ya no son los de este borrador.
    pliego_cambiado: bool = False


class PedirMemoria(BaseModel):
    """Qué se redacta: lo que falte o, con ``apartado_id``, ese apartado otra vez."""

    model_config = ConfigDict(extra="forbid")

    apartado_id: int | None = Field(default=None, ge=1)


# ── Lectura ─────────────────────────────────────────────────────────────────


def _licitacion_de(organization_id: int, pursuit_id: int) -> str:
    fila = _pursuits.get(organization_id, pursuit_id)
    if fila is None:
        raise PursuitNotFoundError("La oportunidad no existe en esta organización.")
    return str(fila["licitacion_id"])


def _criterios(licitacion_id: str) -> tuple[dict[str, WeightedCriterion], str | None]:
    """Los criterios que son apartado y, si no hay ninguno, por qué.

    shortcut: los de todos los lotes, aunque la oportunidad sea de uno. La ficha no dice de
    qué lote es cada criterio: quedarse con los suyos cuando lo diga.
    """
    from services.rag.fact_sheet import get_fact_sheet

    ficha = get_fact_sheet(licitacion_id)
    if ficha is None or ficha.facts is None:
        return {}, _SIN_FICHA
    criterios = criterios_de_juicio(ficha.facts)
    return criterios, None if criterios else _SIN_CRITERIOS


def _en_marcha(pursuit_id: int) -> bool:
    from services.jobs import TIPO_BORRADOR_MEMORIA, job_activo

    return job_activo(TIPO_BORRADOR_MEMORIA, campo="pursuit_id", valor=str(pursuit_id)) is not None


def _apartado(fila: ApartadoRow, criterios: dict[str, WeightedCriterion]) -> ApartadoMemoria:
    criterio = criterios.get(fila["clave"])
    dicen = [c.description for c in criterios.values() if criterio and c.name == criterio.name]
    suya = criterio.description if criterio and len(dicen) > 1 else None
    return ApartadoMemoria(
        id=fila["id"],
        criterio=fila["criterio"],
        descripcion=suya if dicen.count(suya or "") == 1 else None,
        peso_pct=criterio.weight_pct if criterio else None,
        estado=fila["estado"],
        motivo=fila["motivo"],
        texto_ia=fila["texto_ia"],
        generado_at=fila["generado_at"],
        avisos=[AvisoBorrador.model_validate(a) for a in fila["avisos"]],
        fuentes=[FuentePliego.model_validate(f) for f in fila["fuentes"]],
    )


def _leer(organization_id: int, pursuit_id: int) -> MemoriaTecnica:
    """El borrador dentro de un ámbito ya abierto."""
    licitacion_id = _licitacion_de(organization_id, pursuit_id)
    filas = pursuit_memoria.listar(organization_id, pursuit_id)
    criterios, sin_estructura = _criterios(licitacion_id)
    return MemoriaTecnica(
        pursuit_id=pursuit_id,
        licitacion_id=licitacion_id,
        apartados=[_apartado(fila, criterios) for fila in filas],
        en_marcha=_en_marcha(pursuit_id),
        sin_estructura=sin_estructura,
        pliego_cambiado=bool(filas) and {f["clave"] for f in filas} != set(criterios),
    )


def leer_memoria(
    user_id: int, pursuit_id: int, *, organization_id: int | None = None
) -> MemoriaTecnica:
    """El borrador como está. No llama al modelo."""
    with alcance_resuelto(user_id, organization_id) as (org, _):
        return _leer(org, pursuit_id)


# ── Pedir ───────────────────────────────────────────────────────────────────


def pedir_borrador(
    user_id: int,
    pursuit_id: int,
    *,
    apartado_id: int | None = None,
    organization_id: int | None = None,
) -> MemoriaTecnica:
    """Deja en la cola lo que falta por redactar, o un apartado que se quiere rehacer.

    Cada apartado guarda quién lo pidió: su gasto va a su nombre aunque lo redacte el
    trabajo que lanzó otra persona. El presupuesto se mira ya, para decirlo a quien lo pide
    y no al sondear; el trabajo lo vuelve a mirar en cada apartado.
    """
    from llm.budget import get_budget_guard
    from services.jobs import TIPO_BORRADOR_MEMORIA, CuotaDeJobsExcedida, enqueue

    with alcance_resuelto(user_id, organization_id, write=True) as (org, _):
        licitacion_id = _licitacion_de(org, pursuit_id)
        criterios, sin_estructura = _criterios(licitacion_id)
        if sin_estructura is not None:
            raise PursuitValidationError(sin_estructura)
        get_budget_guard().check(str(user_id), str(org))
        if apartado_id is None:
            estructura = {clave: c.name for clave, c in criterios.items()}
            pursuit_memoria.encargar(org, pursuit_id, estructura, user_id=user_id)
        elif not pursuit_memoria.volver_a_pedir(org, pursuit_id, apartado_id, user_id=user_id):
            raise PursuitNotFoundError("Ese apartado no existe en esta memoria.")
        hay_trabajo = pursuit_memoria.siguiente_en_cola(org, pursuit_id) is not None
    # La cola no es dato de la organización: fuera de su ámbito.
    if hay_trabajo:
        try:
            enqueue(TIPO_BORRADOR_MEMORIA, {"pursuit_id": pursuit_id}, organization_id=org)
        except CuotaDeJobsExcedida as exc:
            # El trabajo en marcha de esta memoria sigue con lo que quede. Sin ninguno que lo
            # redacte, no puede quedar como si esperara turno.
            if not _en_marcha(pursuit_id):
                with tenant_scope(org):
                    pursuit_memoria.parar(org, pursuit_id, user_id, str(exc))
                raise
    with tenant_scope(org):
        return _leer(org, pursuit_id)


# ── El trabajo de la cola ───────────────────────────────────────────────────


def redactar_siguiente(organization_id: int, pursuit_id: int) -> bool:
    """Redacta el primer apartado en cola y dice si quedan más.

    Uno y no todos: con un solo consumidor, doce apartados seguidos tendrían parada la cola
    de las demás organizaciones. Sin presupuesto, sale de la cola lo de quien lo pidió, con
    el porqué. Cualquier otro fallo es de ese apartado. No lanza por ninguno de los dos.

    shortcut: no reserva el apartado, así que se puede redactar (y pagar) dos veces: con
    varios consumidores, o si un despliegue corta el trabajo y se repite desde el principio.
    Reservarlo si se sube de un consumidor.
    """
    from llm.budget import LLMBudgetExceeded, bind_budget_org, bind_budget_subject
    from llm.client import DEFAULT_MODEL
    from services.modelos_llm import modelo_para

    with tenant_scope(organization_id):
        licitacion_id = _licitacion_de(organization_id, pursuit_id)
        fila = pursuit_memoria.siguiente_en_cola(organization_id, pursuit_id)
    if fila is None:
        return False
    borrador: Borrador | None = None
    motivo, sin_ia = _CRITERIO_RETIRADO, False
    modelo = modelo_para("fichas", DEFAULT_MODEL)
    if criterio := _criterios(licitacion_id)[0].get(fila["clave"]):
        # El gasto, a nombre de quien lo pidió. En una copia del contexto: el worker reutiliza
        # el hilo y este sujeto no puede quedarse puesto para el trabajo siguiente.
        a_cargo, quien = contextvars.copy_context(), fila["pedido_por"]
        a_cargo.run(bind_budget_subject, None if quien is None else str(quien))
        a_cargo.run(bind_budget_org, str(organization_id))
        try:
            borrador = a_cargo.run(redactar, licitacion_id, criterio, modelo=modelo)
        except LLMBudgetExceeded as exc:
            motivo, sin_ia = exc.para_personas, True
        except (SinTextoDelPliego, RespuestaVacia) as exc:
            motivo = str(exc)
        except Exception as exc:
            log.warning(
                "memoria_apartado_fallido",
                pursuit_id=pursuit_id,
                apartado_id=fila["id"],
                error=type(exc).__name__,
            )
            motivo = _FALLO
    with tenant_scope(organization_id):
        if borrador is not None:
            pursuit_memoria.guardar_borrador(
                organization_id,
                fila["id"],
                texto=borrador.texto,
                avisos=[a.model_dump() for a in borrador.avisos],
                fuentes=[f.model_dump() for f in borrador.fuentes],
                modelo=modelo,
            )
        elif sin_ia:
            pursuit_memoria.parar(organization_id, pursuit_id, fila["pedido_por"], motivo)
        else:
            pursuit_memoria.marcar_error(organization_id, fila["id"], motivo)
        return pursuit_memoria.siguiente_en_cola(organization_id, pursuit_id) is not None
