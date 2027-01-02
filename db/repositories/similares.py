"""Lecturas para predecesor y expedientes similares (C1.3).

Todo el SQL vive aquí (ADR-022). El criterio —qué cuenta como predecesor, cómo
se ordenan los similares, cuándo se declara `metodo`— está en
``services/similares.py``.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, TypedDict

from db.database import connect_read
from db.repositories.base import rows_to_dicts, typed_rows
from db.sql_fragments import (
    PRESUPUESTO_DE_LA_BAJA_SQL,
    abierta_hoy_sql,
    competidor_sql,
    cpv4_rango_sql,
    exclude_duplicados_presentacion_sql,
    excluir_contratos_menores_sql,
    motivo_fallida_sql,
    organo_normalizado_sql,
    plegar_organo,
)

#: Columnas que describen un candidato. Deliberadamente cortas: la ficha de
#: similares no es un listado completo, es una pista para abrir el expediente.
_COLS = (
    "l.id_externo, l.titulo, l.organo_contratacion, l.organo_id, l.cpv, "
    "l.importe, l.importe_base_sin_iva, l.estado, l.fecha_publicacion, l.fecha_limite"
)


class _ColsRow(TypedDict):
    """``_COLS``."""

    id_externo: str
    titulo: str
    organo_contratacion: str | None
    organo_id: int | None
    cpv: str | None
    importe: float | None
    importe_base_sin_iva: float | None
    estado: str | None
    fecha_publicacion: str | None
    fecha_limite: str | None


class ObjetivoSimilaresRow(_ColsRow):
    """``_COLS`` más la descripción: la fila de :func:`objetivo`."""

    descripcion: str | None


class PosibleAnteriorRow(_ColsRow):
    """``_COLS`` más quién ganó, si consta: la fila de :func:`posibles_anteriores`."""

    adjudicatario: str | None


def objetivo(id_externo: str) -> ObjetivoSimilaresRow | None:
    """El expediente sobre el que se buscan predecesor y similares."""
    with connect_read() as c:
        filas = typed_rows(
            ObjetivoSimilaresRow,
            rows_to_dicts(
                c.execute(
                    f"SELECT {_COLS}, l.descripcion FROM licitaciones l "
                    "WHERE l.id_externo = %s LIMIT 1",
                    (id_externo,),
                )
            ),
        )
    return filas[0] if filas else None


def _anteriores_del_organo(
    *,
    id_externo: str,
    organo_id: int | None,
    organo_contratacion: str | None,
    cpv4: str | None,
    antes_de: str | None,
) -> tuple[str, list[object]] | None:
    """Condición «mismo órgano, mismo CPV4 y antes», con sus parámetros; ``None`` si falta algo.

    Las tres condiciones son las que hacen que la palabra «predecesor» signifique
    algo: mismo comprador, mismo tipo de objeto, y antes en el tiempo. Sin la
    primera sería "un contrato parecido de cualquiera", que es lo que devuelven
    los similares y ya tiene su sitio.

    El órgano se compara por `organo_id` cuando el maestro lo resolvió (C1.2) y
    por texto cuando no: la misma lectura dual que la analítica, por el mismo
    motivo — un expediente sin resolver sigue siendo un expediente. El texto es
    el nombre plegado de :func:`organo_normalizado_sql`, que tiene índice propio
    (v146): con ``lower(btrim(...))``, que no lo tiene, cada consulta de un
    órgano sin resolver recorría la tabla entera — y la competencia esperada de
    la ficha pregunta por el predecesor cada vez que se abre un expediente.
    """
    if not cpv4:
        return None
    condiciones = [
        "l.id_externo <> %s",
        "l.cpv LIKE %s",
        exclude_duplicados_presentacion_sql("l.id_externo"),
        # Un contrato menor no es el contrato anterior de una licitación.
        excluir_contratos_menores_sql("l.id_externo"),
    ]
    params: list[object] = [id_externo, f"{cpv4}%"]

    plegado = plegar_organo(organo_contratacion)
    if organo_id is not None:
        condiciones.append("l.organo_id = %s")
        params.append(organo_id)
    elif plegado:
        condiciones.append(f"{organo_normalizado_sql('l')} = %s")
        params.append(plegado)
    else:
        # Sin órgano no hay predecesor posible: devolverlo sería llamar
        # «predecesor» a un contrato de otro comprador.
        return None

    if antes_de:
        condiciones.append("COALESCE(l.fecha_publicacion, l.fecha_extraccion) < %s")
        params.append(antes_de)
    return " AND ".join(condiciones), params


def candidatos_a_predecesor(
    *,
    id_externo: str,
    organo_id: int | None,
    organo_contratacion: str | None,
    cpv4: str | None,
    antes_de: str | None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Contratos **adjudicados** del MISMO órgano, anteriores, con CPV4 igual.

    La identidad del adjudicatario (`adjudicatario_clave`, la de
    :func:`competidor_sql`; `empresa_id` y NIF) viaja para que la competencia
    esperada pueda marcar al incumbente entre los rivales, enlazar su dossier y
    reconocer a la propia organización. La respuesta de `/similares` no la
    publica.
    """
    acotados = _anteriores_del_organo(
        id_externo=id_externo,
        organo_id=organo_id,
        organo_contratacion=organo_contratacion,
        cpv4=cpv4,
        antes_de=antes_de,
    )
    if acotados is None:
        return []
    where, params = acotados
    sql = (
        f"SELECT {_COLS}, a.importe_adjudicado, a.nombre AS adjudicatario, "
        "       a.fecha_adjudicacion, a.empresa_id AS adjudicatario_empresa_id, "
        f"      a.nif AS adjudicatario_nif, {competidor_sql()} AS adjudicatario_clave, "
        f"      {PRESUPUESTO_DE_LA_BAJA_SQL} AS presupuesto_de_la_baja "
        "FROM licitaciones l "
        "JOIN adjudicaciones a ON a.licitacion_id = l.id_externo "
        "LEFT JOIN lotes lo ON lo.id = a.lote_id "
        "LEFT JOIN empresas e ON e.empresa_id = a.empresa_id "
        f"WHERE {where} AND a.importe_adjudicado IS NOT NULL "
        "ORDER BY COALESCE(l.fecha_publicacion, l.fecha_extraccion) DESC "
        "LIMIT %s"
    )
    with connect_read() as c:
        return rows_to_dicts(c.execute(sql, [*params, limit]))


def posibles_anteriores(
    *,
    id_externo: str,
    organo_id: int | None,
    organo_contratacion: str | None,
    cpv4: str | None,
    antes_de: str | None,
    limit: int = 500,
) -> list[PosibleAnteriorRow]:
    """Los que :func:`candidatos_a_predecesor` no ve: no consta quién ganó o por cuánto.

    Sin los que siguen en plazo ni los que se sabe que acabaron sin contrato, desiertos o
    anulados. De muchos la fuente no lo dice, o nunca los cerró, y salen aquí.
    """
    acotados = _anteriores_del_organo(
        id_externo=id_externo,
        organo_id=organo_id,
        organo_contratacion=organo_contratacion,
        cpv4=cpv4,
        antes_de=antes_de,
    )
    if acotados is None:
        return []
    where, params = acotados
    # Ni una lista de contratos menores (`AGR`) ni un anuncio previo son un concurso anterior.
    # shortcut: se corta por fecha antes de mirar el título; el órgano y CPV4 con más tiene 117
    # (2027-01-02). Ordenar aquí por parecido si alguno se acerca al límite.
    sql = (
        f"SELECT {_COLS}, (SELECT string_agg(DISTINCT a.nombre, '; ') FROM adjudicaciones a "
        "                  WHERE a.licitacion_id = l.id_externo) AS adjudicatario "
        "FROM licitaciones l "
        f"WHERE {where} AND {abierta_hoy_sql('l')} IS NOT TRUE "
        "AND COALESCE(l.estado, '') NOT IN ('AGR', 'PRE', 'CPM') "
        "AND NOT EXISTS (SELECT 1 FROM adjudicaciones a WHERE a.licitacion_id = l.id_externo "
        "                AND a.importe_adjudicado IS NOT NULL) "
        f"AND {motivo_fallida_sql('l')} IS NULL "
        "ORDER BY COALESCE(l.fecha_publicacion, l.fecha_extraccion) DESC "
        "LIMIT %s"
    )
    with connect_read() as c:
        return typed_rows(PosibleAnteriorRow, rows_to_dicts(c.execute(sql, [*params, limit])))


def candidatos_a_similar(
    *, id_externo: str, cpv4: str | None, genericas: Iterable[str] = (), limit: int = 100
) -> list[dict[str, Any]]:
    """Los *limit* expedientes de CUALQUIER órgano con el mismo CPV4 que más se parecen.

    A diferencia del predecesor, aquí el órgano no importa: la pregunta es «qué
    más se está comprando parecido a esto», y acotarla al mismo comprador la
    convertiría en la anterior.

    El corte es por las palabras del expediente que lleva el título del
    candidato, y la fecha solo desempata: en un CPV4 con miles de expedientes,
    los últimos cien son los de unas semanas. El orden fino lo pone el servicio, y
    *genericas* son las palabras que él descarta: si contaran aquí, cien
    «servicio de mantenimiento» de otra cosa dejarían fuera al parecido.
    """
    if not cpv4:
        return []
    del_cpv, params_cpv = cpv4_rango_sql(cpv4)
    # Recorre el CPV4 entero por su índice: en caliente, con el mayor de producción
    # (16.700 expedientes), de 200 ms a 1 s según lo larga que sea la descripción del
    # expediente (207 lexemas, la que más). Los pesos son {D,C,B,A}: del candidato cuenta
    # solo el título (A). Sin normalizar por longitud, que dejaba fuera a los mejores.
    # Un lexema con barra invertida se salta: `quote_literal` lo escribe como E'…',
    # que no es un tsquery. Las columnas anchas, solo de las que quedan.
    sql = (
        "WITH objetivo AS MATERIALIZED ("
        "  SELECT (SELECT string_agg(quote_literal(x), ' | ') "
        "                 FILTER (WHERE strpos(x, chr(92)) = 0) "
        "          FROM unnest(tsvector_to_array(search_vector)) AS x "
        "          WHERE x <> ALL(tsvector_to_array(to_tsvector('spanish', %s))))::tsquery AS q "
        "  FROM licitaciones WHERE id_externo = %s"
        "), parecidas AS ("
        "  SELECT l.id_externo, COALESCE(l.fecha_publicacion, l.fecha_extraccion) AS fecha, "
        "         COALESCE(ts_rank('{0,0,0,1}', l.search_vector, "
        "                          (SELECT q FROM objetivo)), 0) AS parecido "
        "  FROM licitaciones l "
        f"  WHERE {del_cpv} AND l.id_externo <> %s "
        f"   AND {exclude_duplicados_presentacion_sql('l.id_externo')} "
        f"   AND {excluir_contratos_menores_sql('l.id_externo')} "
        "  ORDER BY parecido DESC, fecha DESC, l.id_externo LIMIT %s"
        ") "
        f"SELECT {_COLS} FROM parecidas p JOIN licitaciones l ON l.id_externo = p.id_externo "
        "ORDER BY p.parecido DESC, p.fecha DESC, p.id_externo"
    )
    params = [" ".join(genericas), id_externo, *params_cpv, id_externo, limit]
    with connect_read() as c:
        return rows_to_dicts(c.execute(sql, params))
