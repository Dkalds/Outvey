"""El borrador de la memoria técnica de una oportunidad (v262).

Lo que redacta el modelo (``texto_ia``) y lo que corrige una persona
(``texto_editado``) son columnas distintas: ninguna función de aquí que escriba la
primera toca la segunda. La RLS no tiene paso franco: quien llame tiene que haber
abierto ``tenant_scope``.

En cola está lo ``pendiente`` sin ``motivo``; con él, se paró y espera a que lo pidan.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Final, Literal, TypedDict

from db.database import connect, connect_read
from db.repositories.base import rows_to_dicts, typed_rows

EstadoApartado = Literal["pendiente", "listo", "error"]

#: Tope de la sección ``pursuit_memoria`` del export RGPD.
TOPE_EXPORT: Final = 2000


class ApartadoRow(TypedDict):
    id: int
    clave: str
    orden: int
    criterio: str
    limite: dict[str, object] | None
    vigente: bool
    estado: EstadoApartado
    motivo: str | None
    #: Solo en cola: a cargo de quién va el gasto.
    pedido_por: int | None
    texto_ia: str | None
    avisos: list[dict[str, object]]
    fuentes: list[dict[str, object]]
    modelo: str | None
    generado_at: datetime | None
    texto_editado: str | None
    editado_at: datetime | None
    version: int


#: El límite de un pliego que ya se retiró no se enseña: el vigente puede decir otro.
_COLUMNAS: Final = (
    "id, clave, orden, criterio, CASE WHEN EXISTS (SELECT 1 FROM documentos d "
    "WHERE d.id = (limite->>'documento_id')::bigint AND d.retirado_at IS NULL) "
    "THEN limite END AS limite, vigente, estado, motivo, pedido_por, texto_ia, "
    "avisos, fuentes, modelo, generado_at, texto_editado, editado_at, version"
)
_EN_COLA: Final = "pursuit_memoria.estado = 'pendiente' AND pursuit_memoria.motivo IS NULL"
_REDACTADO: Final = "pursuit_memoria.estado = 'listo' AND pursuit_memoria.texto_ia IS NOT NULL"


def listar(organization_id: int, pursuit_id: int) -> list[ApartadoRow]:
    with connect_read() as conn:
        cur = conn.execute(
            f"SELECT {_COLUMNAS} FROM pursuit_memoria "
            "WHERE organization_id = %s AND pursuit_id = %s ORDER BY vigente DESC, orden, id",
            (organization_id, pursuit_id),
        )
        return typed_rows(ApartadoRow, rows_to_dicts(cur))


def encargar(
    organization_id: int, pursuit_id: int, estructura: Mapping[str, str], *, user_id: int
) -> None:
    """Pone la estructura al día con el pliego y deja en cola lo que falta por redactar.

    ``estructura`` es el nombre de cada criterio por su clave, en orden. Lo ya redactado no
    vuelve a la cola, y lo que ya estaba en ella sigue a cargo de quien lo pidió antes. Un
    criterio que el pliego ya no trae se borra, salvo que alguien lo editara: ese se
    conserva como no vigente.
    """
    claves = list(estructura)
    with connect() as conn:
        conn.execute(
            "DELETE FROM pursuit_memoria WHERE organization_id = %s AND pursuit_id = %s "
            "AND texto_editado IS NULL AND NOT (clave = ANY(%s))",
            (organization_id, pursuit_id, claves),
        )
        conn.execute(
            "UPDATE pursuit_memoria SET vigente = false, pedido_por = NULL, "
            "estado = CASE WHEN estado = 'pendiente' THEN 'listo' ELSE estado END "
            "WHERE organization_id = %s AND pursuit_id = %s AND NOT (clave = ANY(%s))",
            (organization_id, pursuit_id, claves),
        )
        conn.executemany(
            "INSERT INTO pursuit_memoria "
            "(organization_id, pursuit_id, clave, orden, criterio, pedido_por) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (pursuit_id, clave) DO UPDATE SET orden = EXCLUDED.orden, "
            "criterio = EXCLUDED.criterio, vigente = true, motivo = NULL, "
            f"estado = CASE WHEN {_REDACTADO} THEN 'listo' ELSE 'pendiente' END, "
            f"pedido_por = CASE WHEN {_REDACTADO} THEN NULL "
            f"WHEN {_EN_COLA} THEN pursuit_memoria.pedido_por ELSE EXCLUDED.pedido_por END "
            "WHERE pursuit_memoria.organization_id = EXCLUDED.organization_id",
            [
                (organization_id, pursuit_id, clave, orden, criterio, user_id)
                for orden, (clave, criterio) in enumerate(estructura.items(), start=1)
            ],
        )


def volver_a_pedir(
    organization_id: int, pursuit_id: int, apartado_id: int, *, user_id: int
) -> bool:
    """Deja UN apartado en cola sin tocar su texto. ``False`` si no existe o no está vigente."""
    with connect() as conn:
        fila = conn.execute(
            "UPDATE pursuit_memoria SET estado = 'pendiente', motivo = NULL, "
            f"pedido_por = CASE WHEN {_EN_COLA} THEN pedido_por ELSE %s END "
            "WHERE organization_id = %s AND pursuit_id = %s AND id = %s AND vigente RETURNING id",
            (user_id, organization_id, pursuit_id, apartado_id),
        ).fetchone()
        return fila is not None


def siguiente_en_cola(organization_id: int, pursuit_id: int) -> ApartadoRow | None:
    with connect_read() as conn:
        cur = conn.execute(
            f"SELECT {_COLUMNAS} FROM pursuit_memoria "
            f"WHERE organization_id = %s AND pursuit_id = %s AND {_EN_COLA} "
            "ORDER BY orden, id LIMIT 1",
            (organization_id, pursuit_id),
        )
        filas = typed_rows(ApartadoRow, rows_to_dicts(cur))
        return filas[0] if filas else None


def guardar_borrador(
    organization_id: int,
    apartado_id: int,
    *,
    texto: str,
    avisos: Sequence[Mapping[str, object]],
    fuentes: Sequence[Mapping[str, object]],
    limite: Mapping[str, object] | None,
    modelo: str,
) -> None:
    """Lo que redactó el modelo, ya comprobado. No toca ``texto_editado`` ni ``version``."""
    with connect() as conn:
        conn.execute(
            "UPDATE pursuit_memoria SET estado = 'listo', motivo = NULL, pedido_por = NULL, "
            "texto_ia = %s, avisos = %s::jsonb, fuentes = %s::jsonb, limite = %s::jsonb, "
            "modelo = %s, generado_at = now() WHERE organization_id = %s AND id = %s",
            (
                texto,
                json.dumps([dict(a) for a in avisos], ensure_ascii=False),
                json.dumps([dict(f) for f in fuentes], ensure_ascii=False),
                None if limite is None else json.dumps(dict(limite), ensure_ascii=False),
                modelo,
                organization_id,
                apartado_id,
            ),
        )


def marcar_error(organization_id: int, apartado_id: int, motivo: str) -> None:
    """El apartado no salió. Si había un borrador anterior, se queda."""
    with connect() as conn:
        conn.execute(
            "UPDATE pursuit_memoria SET estado = 'error', motivo = %s, pedido_por = NULL "
            "WHERE organization_id = %s AND id = %s",
            (motivo, organization_id, apartado_id),
        )


def parar(organization_id: int, pursuit_id: int, pedido_por: int | None, motivo: str) -> None:
    """Saca de la cola lo que pidió esa persona, con el porqué. Lo de las demás sigue."""
    with connect() as conn:
        conn.execute(
            "UPDATE pursuit_memoria SET motivo = %s, pedido_por = NULL "
            f"WHERE organization_id = %s AND pursuit_id = %s AND {_EN_COLA} "
            "AND pedido_por IS NOT DISTINCT FROM %s",
            (motivo, organization_id, pursuit_id, pedido_por),
        )


def editar(
    organization_id: int, pursuit_id: int, apartado_id: int, *, texto: str | None, version: int
) -> bool | None:
    """Guarda lo escrito a mano; ``texto=None`` lo descarta y vuelve el borrador de la IA.

    De un criterio retirado solo se guardaba lo escrito: descartarlo borra el apartado.
    ``None`` si el apartado no existe y ``False`` si otra persona lo cambió antes. Repetir
    lo que ya está guardado no es un conflicto: es una respuesta que se perdió.
    """
    with connect() as conn:
        if texto is None:
            borrada = conn.execute(
                "DELETE FROM pursuit_memoria WHERE organization_id = %s AND pursuit_id = %s "
                "AND id = %s AND version = %s AND NOT vigente RETURNING id",
                (organization_id, pursuit_id, apartado_id, version),
            ).fetchone()
            if borrada is not None:
                return True
        fila = conn.execute(
            "UPDATE pursuit_memoria SET texto_editado = %s, "
            "editado_at = CASE WHEN %s::text IS NULL THEN NULL ELSE now() END, "
            "version = version + 1 "
            "WHERE organization_id = %s AND pursuit_id = %s AND id = %s AND version = %s "
            "RETURNING id",
            (texto, texto, organization_id, pursuit_id, apartado_id, version),
        ).fetchone()
        if fila is not None:
            return True
        guardado = conn.execute(
            "SELECT texto_editado IS NOT DISTINCT FROM %s FROM pursuit_memoria "
            "WHERE organization_id = %s AND pursuit_id = %s AND id = %s",
            (texto, organization_id, pursuit_id, apartado_id),
        ).fetchone()
        return None if guardado is None else bool(guardado[0])


def exportar(organization_id: int, pursuit_ids: Sequence[int]) -> list[dict[str, object]]:
    """Los apartados de esas oportunidades, para el export RGPD."""
    if not pursuit_ids:
        return []
    with connect_read() as conn:
        cur = conn.execute(
            "SELECT pursuit_id, organization_id, orden, criterio, estado, texto_ia, "
            "generado_at, modelo, texto_editado, editado_at FROM pursuit_memoria "
            "WHERE organization_id = %s AND pursuit_id = ANY(%s) "
            "ORDER BY pursuit_id, orden LIMIT %s",
            (organization_id, list(pursuit_ids), TOPE_EXPORT),
        )
        return rows_to_dicts(cur)


def olvidar_a(organization_id: int, user_id: int) -> None:
    """Lo que esa persona dejó en cola queda a cargo solo de la organización."""
    with connect() as conn:
        conn.execute(
            "UPDATE pursuit_memoria SET pedido_por = NULL "
            "WHERE organization_id = %s AND pedido_por = %s",
            (organization_id, user_id),
        )


def borrar_de_organizacion(organization_id: int) -> None:
    """Todos los borradores de una organización (borrado de la cuenta: la personal)."""
    with connect() as conn:
        conn.execute("DELETE FROM pursuit_memoria WHERE organization_id = %s", (organization_id,))
