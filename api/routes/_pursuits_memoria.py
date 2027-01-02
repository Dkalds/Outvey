"""Sub-rutas del borrador de la memoria técnica (CU-66) bajo ``/pursuits``.

Redactar tarda minutos y lo hace la cola (ADR-028): el ``POST`` responde 202 y la
pantalla vuelve a pedir el ``GET`` mientras ``en_marcha``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status

from api.concurrency import run_db
from api.routes.dual_auth import require_any_auth
from services.memoria_tecnica import MemoriaTecnica, PedirMemoria, leer_memoria, pedir_borrador
from shared.identity import Principal

router = APIRouter()


@router.get(
    "/pursuits/{pursuit_id}/memoria",
    summary="Borrador de la memoria técnica, apartado a apartado",
    responses={
        403: {"description": "La oportunidad es de otra organización"},
        404: {"description": "La oportunidad no existe"},
    },
)
async def get_pursuit_memoria(
    pursuit_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    ctx: Principal = Depends(require_any_auth),
) -> MemoriaTecnica:
    """Lo redactado, sus fuentes, lo que hay que revisar y si sigue en marcha."""
    return await run_db(
        leer_memoria, int(ctx["user_id"]), pursuit_id, organization_id=organization_id
    )


@router.post(
    "/pursuits/{pursuit_id}/memoria",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Encolar el borrador de la memoria, o un apartado otra vez",
    responses={
        403: {"description": "La oportunidad es de otra organización o tu rol es de lectura"},
        404: {"description": "La oportunidad o el apartado no existen"},
        422: {"description": "El pliego no trae criterios de juicio de valor, o falta su ficha"},
        429: {"description": "Presupuesto LLM agotado, IA apagada o demasiados en cola"},
    },
)
async def post_pursuit_memoria(
    pursuit_id: int,
    body: PedirMemoria,
    organization_id: int | None = Query(default=None, ge=1),
    ctx: Principal = Depends(require_any_auth),
) -> MemoriaTecnica:
    """Redacta lo que falte o, con ``apartado_id``, ese apartado otra vez."""
    return await run_db(
        pedir_borrador,
        int(ctx["user_id"]),
        pursuit_id,
        apartado_id=body.apartado_id,
        organization_id=organization_id,
    )
