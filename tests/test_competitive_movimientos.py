"""Competidores — filtros de ámbito en bajas y señales de la watchlist (RFC #1, #4)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from db.repositories.cuentas import CuentasRepository
from db.watchlist_empresas import (
    WatchlistEmpresaEntry,
    add_entry,
    movimientos_vigiladas,
    nuevas_adjudicaciones_de_empresa,
)
from services.competitive.bajas import bajas_agregadas
from services.competitive.movimientos import (
    MAX_SENALES,
    UMBRAL_RACHA,
    construir_movimientos,
)
from services.competitive.segmento import motivos_para
from tests.test_competitive import empresa_de, insert_contract, resolve
from tests.usuarios import crear_organizacion, crear_usuario_con_organizacion


def _adj(**kw: Any) -> dict[str, Any]:
    return {
        "empresa_id": 1,
        "nombre": "Rival SL",
        "licitacion_id": "L-1",
        "titulo": "Mantenimiento SAP",
        "cpv": "72267100",
        "ccaa": "Galicia",
        "importe_adjudicado": 1000.0,
        "fecha_adjudicacion": "2026-09-10T00:00:00",
        "ccaa_nueva": False,
        "cpv_nuevo": False,
        **kw,
    }


def test_senales_de_territorio_y_cpv_nuevos_una_por_novedad():
    datos = {
        "resumen": [{"empresa_id": 1, "nombre": "Rival SL", "adjudicaciones": 2, "importe": 3000}],
        "adjudicaciones": [
            _adj(licitacion_id="L-1", ccaa_nueva=True, cpv_nuevo=True),
            # Segunda adjudicación en la misma CCAA nueva: la novedad es una.
            _adj(licitacion_id="L-2", ccaa_nueva=True, cpv="72267200"),
        ],
    }
    res = construir_movimientos(datos, dias=30, desde="2026-08-20")

    tipos = [(s.tipo, s.licitacion_id) for s in res.senales]
    assert tipos == [("nueva_ccaa", "L-1"), ("nuevo_cpv", "L-1")]
    assert res.senales[0].titulo == "Rival SL entra en Galicia"
    assert res.senales[0].fecha == "2026-09-10"
    # La familia va con su nombre: el número solo no dice nada.
    assert res.senales[1].titulo.startswith("Rival SL gana en Servicios TI")
    assert res.senales[1].titulo.endswith("(CPV 72)")
    assert {s.motivo for s in res.senales} == {None}
    assert res.senales_truncadas is False


def test_la_novedad_dice_por_que_te_toca(db):
    """Con las palabras del correo, y solo a la organización a la que le toca."""
    organo = "Ayuntamiento de Segmento"
    toca, ajena = crear_organizacion("novedad-toca"), crear_organizacion("novedad-ajena")
    CuentasRepository().follow(organization_id=toca, organo_nombre=organo, user_id=None)
    datos = {
        "resumen": [],
        "adjudicaciones": [
            _adj(ccaa_nueva=True, organo_contratacion=organo),
            _adj(empresa_id=2, ccaa_nueva=True, organo_contratacion="Otro órgano"),
        ],
    }

    def motivos(organization_id: int) -> list[str | None]:
        res = construir_movimientos(
            datos, dias=30, desde="2026-08-20", motivo_de=motivos_para(organization_id)
        )
        return [s.motivo for s in res.senales]

    assert motivos(toca) == [f"en {organo}, que sigues", None]
    assert motivos(ajena) == [None, None]


def test_racha_a_partir_del_umbral_y_empresas_quietas_con_cero():
    datos = {
        "resumen": [
            {"empresa_id": 1, "nombre": "Activa", "adjudicaciones": UMBRAL_RACHA, "importe": 9},
            {"empresa_id": 2, "nombre": "Quieta", "adjudicaciones": 0, "importe": 0},
        ],
        "adjudicaciones": [],
    }
    res = construir_movimientos(datos, dias=15, desde="2026-09-04")

    assert [(s.tipo, s.empresa) for s in res.senales] == [("racha", "Activa")]
    assert "15 días" in res.senales[0].detalle
    # La quieta sigue en la lista: «no se mueve» también es una respuesta.
    assert [(e.nombre, e.adjudicaciones) for e in res.empresas] == [("Activa", 3), ("Quieta", 0)]


def test_senales_se_recortan_y_lo_declaran():
    adjudicaciones = [
        _adj(empresa_id=i, nombre=f"E{i}", licitacion_id=f"L-{i}", ccaa_nueva=True)
        for i in range(MAX_SENALES + 5)
    ]
    res = construir_movimientos(
        {"resumen": [], "adjudicaciones": adjudicaciones}, dias=30, desde="2026-08-20"
    )
    assert len(res.senales) == MAX_SENALES
    assert res.senales_truncadas is True


def test_bajas_filtran_por_fecha_de_adjudicacion_e_importe(db):
    insert_contract(db, "F-1", "Antigua SL", fecha_adjudicacion="2024-03-01")
    insert_contract(db, "F-2", "Reciente SL", fecha_adjudicacion="2026-03-01")
    # Con hora: `fecha_hasta` la incluye aunque el texto sea mayor que el día.
    ultimo = "2026-03-31T10:00:00"
    insert_contract(
        db, "F-3", "Reciente SL", fecha_adjudicacion=ultimo, importe=5000, adjudicado=4000
    )
    resolve(db)

    (fila,), _ = bajas_agregadas(
        min_contratos=1, fecha_desde=date(2026, 1, 1), fecha_hasta=date(2026, 3, 31)
    )
    assert (fila["grupo"], fila["contratos"]) == ("Reciente SL", 2)

    items, _ = bajas_agregadas(min_contratos=1, fecha_desde=date(2026, 1, 1), importe_min=50000)
    assert items[0]["contratos"] == 1


def test_bajas_aceptan_varias_ccaa(db):
    insert_contract(db, "C-1", "Norte SL", ccaa="Galicia")
    insert_contract(db, "C-2", "Centro SL", ccaa="Madrid")
    insert_contract(db, "C-3", "Sur SL", ccaa="Andalucía")
    resolve(db)

    items, _ = bajas_agregadas(min_contratos=1, ccaa="Galicia,Madrid")
    assert {i["grupo"] for i in items} == {"Norte SL", "Centro SL"}


def test_movimientos_vigiladas_marca_territorio_nuevo(db):
    hace = (datetime.now(UTC) - timedelta(days=5)).strftime("%Y-%m-%d")
    vigilada = {"empresa": "Vigilada SL", "nif": "B11111111"}
    insert_contract(db, "M-1", **vigilada, fecha_adjudicacion="2025-01-10")
    insert_contract(db, "M-2", **vigilada, fecha_adjudicacion=hace, ccaa="Galicia")
    insert_contract(db, "M-3", **vigilada, fecha_adjudicacion=hace)
    resolve(db)
    user_id, org = crear_usuario_con_organizacion("movimientos-equipo@example.test")
    add_entry(
        WatchlistEmpresaEntry(user_id=user_id, empresa_id=empresa_de("M-1"), organization_id=org)
    )

    desde = (datetime.now(UTC) - timedelta(days=30)).strftime("%Y-%m-%d")
    datos = movimientos_vigiladas(user_id, org, desde_iso=desde)

    assert datos["resumen"][0]["adjudicaciones"] == 2
    # Galicia es la primera vez; Madrid y la familia CPV ya tenían historial.
    assert {
        f["licitacion_id"]: (f["ccaa_nueva"], f["cpv_nuevo"]) for f in datos["adjudicaciones"]
    } == {"M-2": (True, False), "M-3": (False, False)}

    # Ganar un acuerdo marco es un movimiento, pero su techo no suma.
    insert_contract(
        db, "M-4", **vigilada, fecha_adjudicacion=hace, adjudicado=9e6, sistema_contratacion="marco"
    )
    resolve(db)
    # Ni la fila que repite un contrato con otro NIF de la misma empresa.
    with db.connect() as c:
        c.execute(
            "INSERT INTO adjudicaciones (licitacion_id, nombre, nif, empresa_id, "
            "importe_adjudicado, fecha_adjudicacion, fecha_extraccion) "
            "SELECT licitacion_id, nombre, 'B-11111111', empresa_id, importe_adjudicado, "
            "fecha_adjudicacion, fecha_extraccion FROM adjudicaciones WHERE licitacion_id = 'M-3'"
        )
    # Ni lo que se retiró del radar, ni un contrato menor.
    for lic_id, universo in (
        ("M-5", "cpv_otro_sector"),
        ("M-6", "ted_contract_modification"),
        ("placsp_menores:M-7", "placsp_contratos_menores_observed"),
    ):
        insert_contract(
            db,
            lic_id,
            **vigilada,
            fecha_adjudicacion=hace,
            adjudicado=500,
            analysis_universe=universo,
        )
    resolve(db)
    repetidos = movimientos_vigiladas(user_id, org, desde_iso=desde)
    (resumen,) = repetidos["resumen"]
    assert (resumen["adjudicaciones"], resumen["importe"]) == (
        3,
        datos["resumen"][0]["importe"],
    )
    assert {f["licitacion_id"]: f["importe_adjudicado"] for f in repetidos["adjudicaciones"]} == {
        "M-2": 80_000,
        "M-3": 80_000,
        "M-4": None,
    }
    # El correo cuenta lo mismo que la pantalla.
    nuevas = nuevas_adjudicaciones_de_empresa(empresa_de("M-1"), desde)
    assert {
        f["licitacion_id"]: (f["importe_adjudicado"], f["sistema_contratacion"])
        for f in nuevas
        if f["es_noticia"]
    } == {
        "M-2": (80_000, None),
        "M-3": (80_000, None),
        "M-4": (None, "marco"),
    }
    assert len([f for f in nuevas if f["es_noticia"]]) == 3

    # Otra organización no ve la watchlist ajena.
    otra = crear_organizacion("movimientos-otro")
    assert movimientos_vigiladas(user_id, otra, desde_iso=desde) == {
        "resumen": [],
        "adjudicaciones": [],
    }
