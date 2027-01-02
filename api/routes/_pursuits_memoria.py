"""Sub-rutas del borrador de la memoria técnica (CU-66) bajo ``/pursuits``.

Redactar tarda minutos y lo hace la cola (ADR-028): el ``POST`` responde 202 y la
pantalla vuelve a pedir el ``GET`` mientras ``en_marcha``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from api.concurrency import run_db
from api.routes.dual_auth import require_any_auth
from services.docx_minimo import CONTENT_TYPE_DOCX
from services.memoria_tecnica import (
    EditarApartado,
    MemoriaTecnica,
    PedirMemoria,
    editar_apartado,
    leer_memoria,
    memoria_en_word,
    pedir_borrador,
)
from shared.identity import Principal

router = APIRouter()


@router.get(
    "/pursuits/{pursuit_id}/memoria.docx",
    response_class=Response,
    summary="La memoria técnica con lo redactado, en Word (no llama al LLM)",
    responses={
        200: {"content": {CONTENT_TYPE_DOCX: {}}, "description": "El documento de Word"},
        403: {"description": "La oportunidad es de otra organización"},
        404: {"description": "La oportunidad no existe o no tiene nada redactado"},
    },
)
async def get_pursuit_memoria_docx(
    pursuit_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    ctx: Principal = Depends(require_any_auth),
) -> Response:
    """Lo corregido a mano donde lo haya y, si no, el borrador de la IA, que lo dice."""
    docx = await run_db(
        memoria_en_word, int(ctx["user_id"]), pursuit_id, organization_id=organization_id
    )
    if docx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Todavía no hay nada redactado. Pide el borrador primero.",
        )
    return Response(
        content=docx,
        media_type=CONTENT_TYPE_DOCX,
        headers={
            "Content-Disposition": (
                f'attachment; filename="memoria-tecnica-oportunidad-{pursuit_id}.docx"'
            )
        },
    )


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
    """Redacta lo que falte. Lo que una persona editó no se toca nunca."""
    return await run_db(
        pedir_borrador,
        int(ctx["user_id"]),
        pursuit_id,
        apartado_id=body.apartado_id,
        organization_id=organization_id,
    )


@router.patch(
    "/pursuits/{pursuit_id}/memoria/{apartado_id}",
    summary="Corregir un apartado de la memoria, o descartar lo corregido",
    responses={
        403: {"description": "La oportunidad es de otra organización o tu rol es de lectura"},
        404: {"description": "La oportunidad o el apartado no existen"},
        409: {"description": "Otra persona cambió el apartado mientras se editaba"},
    },
)
async def patch_pursuit_memoria(
    pursuit_id: int,
    apartado_id: int,
    body: EditarApartado,
    organization_id: int | None = Query(default=None, ge=1),
    ctx: Principal = Depends(require_any_auth),
) -> MemoriaTecnica:
    """``texto: null`` vuelve al borrador de la IA, que se conserva aparte."""
    return await run_db(
        editar_apartado,
        int(ctx["user_id"]),
        pursuit_id,
        apartado_id,
        body,
        organization_id=organization_id,
    )
