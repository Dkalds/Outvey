"""SQL de predecesor y similares (``db/repositories/similares.py``) contra Postgres.

``services/similares.py`` ordena y decide, y sus tests doblan este módulo; aquí,
qué candidatos llegan.
"""

from __future__ import annotations

from typing import Any

from db.database import connect
from db.repositories.similares import (
    candidatos_a_predecesor,
    candidatos_a_similar,
    objetivo,
    posibles_anteriores,
)
from db.sql_fragments import cpv4_rango_sql
from tests.dedupe_comun import marcar
from tests.escenarios import sembrar_licitacion
from tests.recorridos import sembrar_adjudicacion


def _licitacion(id_externo: str, publicada: str | None = "2025-01-10", **campos: Any) -> None:
    base = {"organo_contratacion": "Ayuntamiento de Ávila", "cpv": "72260000"}
    sembrar_licitacion(id_externo, "Soporte SAP", fecha_publicacion=publicada, **{**base, **campos})


_DE_AVILA: dict[str, Any] = {
    "id_externo": "OBJ",
    "organo_id": None,
    "organo_contratacion": "Ayuntamiento de Ávila",
    "cpv4": "7226",
    "antes_de": "2026-01-01",
}


def _predecesores(**cambios: Any) -> list[Any]:
    return candidatos_a_predecesor(**{**_DE_AVILA, **cambios})


def _ids(filas: list[Any]) -> list[str]:
    return [f["id_externo"] for f in filas]


def test_objetivo_devuelve_el_expediente_con_su_descripcion(db) -> None:
    _licitacion("OBJ", descripcion="Mantenimiento")

    fila = objetivo("OBJ")

    assert fila is not None
    assert (fila["id_externo"], fila["descripcion"]) == ("OBJ", "Mantenimiento")
    assert objetivo("NO-EXISTE") is None


def test_sin_cpv4_u_organo_no_hay_candidatos() -> None:
    assert _predecesores(cpv4=None) == []
    assert _predecesores(organo_contratacion="  ") == []
    assert candidatos_a_similar(id_externo="OBJ", cpv4=None) == []
    assert posibles_anteriores(**{**_DE_AVILA, "cpv4": None}) == []


def test_el_predecesor_es_adjudicado_anterior_y_del_mismo_organo_y_cpv4(db) -> None:
    _licitacion("OBJ", "2026-02-01")
    _licitacion("PREVIO", organo_contratacion="AYUNTAMIENTO DE AVILA")
    _licitacion("SIN-ADJUDICAR")
    _licitacion("OTRO-ORGANO", organo_contratacion="Diputación de Soria")
    _licitacion("OTRO-CPV", cpv="48000000")
    _licitacion("POSTERIOR", "2026-03-01")
    for lic in ("OBJ", "PREVIO", "OTRO-ORGANO", "OTRO-CPV", "POSTERIOR"):
        sembrar_adjudicacion(lic, "ALFA SA", nif="b-12.345.678", importe_adjudicado=80.0)

    (fila,) = _predecesores()

    nif = "B12345678"  # pragma: allowlist secret
    assert (fila["id_externo"], fila["adjudicatario"], fila["adjudicatario_clave"]) == (
        "PREVIO",
        "ALFA SA",
        nif,
    )
    # El órgano se compara plegado.
    assert _ids(_predecesores(organo_contratacion="ayuntamiento de ávila ")) == ["PREVIO"]
    assert set(_ids(_predecesores(antes_de=None))) == {"PREVIO", "POSTERIOR"}


def test_con_organo_id_manda_el_maestro_y_no_el_nombre(db) -> None:
    """Dos compradores que publican con el mismo nombre no comparten predecesor."""
    ahora = "2026-10-01T00:00:00+00:00"
    for organo_id, lic in ((71, "DEL-PEDIDO"), (72, "DEL-HOMONIMO")):
        with connect() as c:
            c.execute(
                "INSERT INTO organos (organo_id, nombre_canonico, nombre_normalizado, "
                "created_at, updated_at) VALUES (%s, 'Ayuntamiento de Ávila', %s, %s, %s)",
                (organo_id, f"ayuntamiento de avila {organo_id}", ahora, ahora),
            )
        _licitacion(lic, organo_id=organo_id)
        sembrar_adjudicacion(lic, "ALFA SA", importe_adjudicado=80.0)

    assert _ids(_predecesores(organo_id=71)) == ["DEL-PEDIDO"]


def test_los_posibles_anteriores_son_los_acabados_de_los_que_no_consta_el_ganador(db) -> None:
    vencido = "2023-02-10T12:00:00+00:00"
    _licitacion("OBJ", "2026-02-01", estado="RES")
    _licitacion("SIN-NADIE", estado="RES")
    _licitacion("SIN-IMPORTE", "2024-01-10", estado="ADJ")
    # La fuente nunca los cerró: a dos se les acabó el plazo y del otro no consta.
    _licitacion("VENCIDA", "2023-01-10", estado="PUB", fecha_limite=vencido)
    _licitacion("SIN-ESTADO", "2023-01-09", estado=None, fecha_limite=vencido)
    _licitacion("SIN-PLAZO", "2022-01-10", estado="EV", fecha_limite=None)
    _licitacion("CON-GANADOR", estado="RES")
    _licitacion("DESIERTA", estado="RES")
    _licitacion("ANULADA", estado="ANUL")
    _licitacion("ABIERTA", estado="PUB", fecha_limite="2999-01-01T12:00:00+00:00")
    _licitacion("LISTA-DE-MENORES", estado="AGR")
    _licitacion("ANUNCIO-PREVIO", estado="PRE", fecha_limite=vencido)
    _licitacion("SDA-VIVO", estado="ADJ", sistema_contratacion="sda", fecha_fin="2999-01-01")
    _licitacion("OTRO-ORGANO", estado="RES", organo_contratacion="Diputación de Soria")
    _licitacion("OTRO-CPV", estado="RES", cpv="48000000")
    _licitacion("POSTERIOR", "2026-03-01", estado="RES")
    _licitacion("placsp_menores:1", estado="RES", fuente="placsp_menores")
    sembrar_adjudicacion("SIN-IMPORTE", "ALFA SA")
    sembrar_adjudicacion("CON-GANADOR", "ALFA SA", importe_adjudicado=80.0)
    with connect() as c:
        c.execute(
            "INSERT INTO resultados_sin_adjudicar (licitacion_id, motivo, fecha_extraccion) "
            "VALUES ('DESIERTA', 'desierto', '2026-10-01T00:00:00+00:00')"
        )

    filas = posibles_anteriores(**_DE_AVILA)
    # Lo que no es predecesor porque no consta el importe sale aquí, con quién lo ganó.
    assert [(f["id_externo"], f["adjudicatario"]) for f in filas] == [
        ("SIN-NADIE", None),
        ("SIN-IMPORTE", "ALFA SA"),
        ("VENCIDA", None),
        ("SIN-ESTADO", None),
        ("SIN-PLAZO", None),
    ]
    assert _ids(_predecesores()) == ["CON-GANADOR"]


def test_un_similar_antiguo_entra_antes_que_los_recientes_que_no_se_parecen(db) -> None:
    """El corte a ``limit`` es por parecido: por fecha, lo antiguo no llegaba a compararse."""
    _licitacion("OBJ", "2026-06-01")
    _licitacion("ANTIGUA", "2017-09-04")
    for n in range(3):
        sembrar_licitacion(
            f"RECIENTE-{n}",
            "Alquiler de impresoras",
            cpv="72260000",
            # En la descripción no cuenta: el servicio ordena por el título.
            descripcion="Soporte SAP",
            fecha_publicacion=f"2026-12-0{n + 1}",
        )

    hallados = _ids(candidatos_a_similar(id_externo="OBJ", cpv4="7226", limit=2))

    assert hallados == ["ANTIGUA", "RECIENTE-2"]


def test_las_palabras_genericas_no_ocupan_el_sitio_de_lo_que_se_parece(db) -> None:
    sembrar_licitacion("OBJ", "Servicio de mantenimiento de ascensores", cpv="72260000")
    sembrar_licitacion("ASCENSORES", "Reparación de ascensores", cpv="72260000")
    sembrar_licitacion("IMPRESORAS", "Servicio de mantenimiento de impresoras", cpv="72260000")

    hallados = candidatos_a_similar(
        id_externo="OBJ", cpv4="7226", genericas=["servicios", "mantenimiento"], limit=1
    )

    assert _ids(hallados) == ["ASCENSORES"]


def test_un_titulo_con_comillas_y_operadores_no_rompe_la_busqueda(db) -> None:
    titulo = r"Soporte d'aplicacions 'SAP' & C:\datos\copia | (L'Hospitalet) !"
    sembrar_licitacion("OBJ", titulo, cpv="72260000")
    sembrar_licitacion("RECIENTE", "Impresoras", cpv="72260000", fecha_publicacion="2026-12-01")
    _licitacion("SAP")

    assert _ids(candidatos_a_similar(id_externo="OBJ", cpv4="7226")) == ["SAP", "RECIENTE"]


def test_los_similares_son_de_cualquier_organo_y_a_igual_parecido_el_mas_reciente(db) -> None:
    _licitacion("OBJ")
    _licitacion("VIEJO", "2024-05-01", organo_contratacion="Diputación de Soria")
    _licitacion("ANTES", "2026-09-01")
    _licitacion("SIN-FECHA", None, fecha_extraccion="2026-10-01T00:00:00+00:00")
    _licitacion("DESPUES", "2026-11-01")
    _licitacion("OTRO-CPV", cpv="48000000")
    _licitacion("REPUBLICADA", "2026-12-01")
    marcar("REPUBLICADA", "DESPUES", "pending")

    # Sin publicación ordena por la extracción.
    esperados = ["DESPUES", "SIN-FECHA", "ANTES", "VIEJO"]
    assert _ids(candidatos_a_similar(id_externo="OBJ", cpv4="7226", limit=10)) == esperados
    assert _ids(candidatos_a_similar(id_externo="OBJ", cpv4="7226", limit=2)) == esperados[:2]


def test_el_rango_del_cpv4_da_las_filas_del_prefijo(db) -> None:
    cpvs = [
        "72259999",
        "72260000",
        "72260000-5",
        "72269999-9",
        "72270000",
        "7226",
        "722",
        "99991000",
    ]
    for cpv in cpvs:
        _licitacion(cpv, cpv=cpv)

    with connect() as c:
        for prefijo in ("7226", "9999"):
            rango, params = cpv4_rango_sql(prefijo)
            en_rango = c.execute(
                f"SELECT l.cpv FROM licitaciones l WHERE {rango}",  # noqa: S608 -- fragmento fijo
                params,
            ).fetchall()
            por_prefijo = [cpv for cpv in cpvs if cpv[:4] == prefijo]
            assert sorted(fila[0] for fila in en_rango) == sorted(por_prefijo)
