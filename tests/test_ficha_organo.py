"""``GET /organos/ficha``: la ficha de cualquier órgano, se siga o no."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from urllib.parse import quote

from db.database import connect
from db.sql_fragments import UNIVERSO_CONTRATOS_MENORES
from shared.dates import hoy_peninsular
from shared.normalization import PERSONA_FISICA, TITULO_SIN_PUBLICAR
from tests.recorridos import sembrar_adjudicacion, sembrar_lote
from tests.test_avisos_outbox_integracion import _duplicado
from tests.test_cuentas_organos import (
    _ECONOMIA,
    _INFORMATICA,
    _MADRID,
    _MADRIDEJOS,
    Corpus,
    Equipo,
    Persona,
    _adjudicar,
    _dentro_de,
    _lic,
    _oportunidad,
    corpus,  # noqa: F401 -- fixture
    e,  # noqa: F401 -- fixture
)
from tests.usuarios import autenticado_como, principal_de_sesion


def _pedir(
    quien: Persona, ruta: str = "/organos/ficha", *, espera: int = 200, **params: Any
) -> Any:
    with autenticado_como(principal_de_sesion(quien.user_id)):
        resp = quien.http.get(
            f"/api/v1{ruta}",
            params={"organization_id": quien.org, **params},
        )
    assert resp.status_code == espera, resp.text
    return resp.json()


def test_un_organo_que_nadie_sigue_tiene_ficha(e: Equipo) -> None:  # noqa: F811
    publicada = {"fecha_publicacion": "2024-12-02"}
    _lic("F-ABIERTA", _MADRIDEJOS, fecha_limite=_dentro_de(8), importe=90_000.0, ccaa="Madrid")
    _lic("F-LEJOS", _MADRIDEJOS, fecha_limite=_dentro_de(500))
    _lic("F-VENCE", _MADRIDEJOS, estado="RES", fecha_fin=_dentro_de(40), **publicada)
    _adjudicar("F-VENCE", "Incumbente SA")
    _adjudicar("F-VENCE", "Socia de la UTE SL")
    _lic("F-SIN-ADJUDICAR", _MADRIDEJOS.upper(), estado="RES")
    _lic("AJENA", _ECONOMIA, fecha_limite=_dentro_de(8))
    oportunidad = _oportunidad(e.owner.org, "F-ABIERTA", "qualifying")
    _oportunidad(e.owner_b.org, "F-ABIERTA", "qualifying")

    ficha = _pedir(e.viewer, organo=_MADRIDEJOS.upper())

    # El nombre es el que más usa la fuente, no el que traía el enlace.
    assert (ficha["nombre"], ficha["cuenta"]) == (_MADRIDEJOS, None)
    assert ficha["organos"] == [
        {
            "organo": _MADRIDEJOS,
            "organo_norm": "alcaldia del ayuntamiento de madridejos",
            "cuenta_organo_id": None,
            "ccaa": "Madrid",
            "abiertas": 2,
            "vencen": 1,
            "licitaciones": 4,
            "importe": 840_000.0,
            # Una de cuatro: «resuelta» sin adjudicatario no es adjudicada.
            "adjudicadas_pct": 25.0,
            "dias_adjudicar": 30.0,
        }
    ]
    # El plazo que cierra dentro de más de un año no entra en los 12 meses.
    assert ficha["plazos"] == [
        {
            "licitacion_id": "F-ABIERTA",
            "titulo": "Expediente F-ABIERTA",
            "organo": _MADRIDEJOS,
            "importe": 90_000.0,
            "fecha": _dentro_de(8),
        }
    ]
    assert ficha["vencimientos"]["total"] == 1
    assert [(v["empresa"], v["fecha_fin"]) for v in ficha["vencimientos"]["items"]] == [
        ("Incumbente SA", _dentro_de(40)),
        ("Socia de la UTE SL", _dentro_de(40)),
    ]
    assert [o["id"] for o in ficha["oportunidades"]["items"]] == [oportunidad]


def test_lo_que_cierra_de_madrugada_cierra_ese_dia_en_la_peninsula(e: Equipo) -> None:  # noqa: F811
    """Las 23:30 de ayer en UTC ya son hoy: la lista que abre la cifra lo enseña, y la cifra también."""
    hoy = hoy_peninsular()
    e.owner.crear(_ECONOMIA)
    _lic("F-HOY", _ECONOMIA, fecha_limite=f"{hoy - timedelta(days=1)}T23:30:00+00:00")
    _lic("F-AYER", _ECONOMIA, fecha_limite=f"{hoy - timedelta(days=1)}T12:00:00+00:00")

    ficha = _pedir(e.viewer, organo=_ECONOMIA)
    [fila] = e.viewer.pedir("GET", "/resumen")["filas"]
    lista = _pedir(
        e.viewer, "/licitaciones", solo_abiertas=True, cierre_desde=hoy.isoformat(), q=_ECONOMIA
    )

    assert [x["id_externo"] for x in lista["items"]] == ["F-HOY"]
    assert ficha["organos"][0]["abiertas"] == fila["abiertas"] == 1
    assert [p["fecha"] for p in ficha["plazos"]] == fila["plazos"] == [hoy.isoformat()]


def test_un_organo_de_un_cliente_trae_el_cliente_entero(
    e: Equipo,  # noqa: F811
    corpus: Corpus,  # noqa: F811
) -> None:
    por_organo = _pedir(e.viewer, organo=_INFORMATICA)

    assert por_organo == _pedir(e.viewer, cuenta_id=corpus.cuenta_id)
    assert (por_organo["nombre"], por_organo["cuenta"]["id"]) == (_MADRID, corpus.cuenta_id)
    # En el orden de la cuenta y cada uno con lo suyo: el total no se suma aquí.
    ids = [o["id"] for o in por_organo["cuenta"]["organos"]]
    assert [
        (o["organo"], o["cuenta_organo_id"], o["abiertas"], o["vencen"])
        for o in por_organo["organos"]
    ] == [(_ECONOMIA, ids[0], 2, 1), (_INFORMATICA, ids[1], 0, 0)]
    [fila] = e.viewer.pedir("GET", "/resumen")["filas"]
    assert sum(o["abiertas"] for o in por_organo["organos"]) == fila["abiertas"]
    assert {p["fecha"] for p in por_organo["plazos"]} == set(fila["plazos"])
    assert {v["fecha_fin"] for v in por_organo["vencimientos"]["items"]} == set(fila["fechas_fin"])
    assert [o["id"] for o in por_organo["oportunidades"]["items"]] == [
        corpus.activa,
        corpus.perdida,
    ]


def test_un_organo_seguido_sin_licitaciones_tiene_ficha_a_cero(e: Equipo) -> None:  # noqa: F811
    cuenta = e.owner.crear("Diputación sin expedientes")

    ficha = _pedir(e.viewer, organo="DIPUTACIÓN SIN EXPEDIENTES")

    assert ficha["organos"] == [
        {
            "organo": "Diputación sin expedientes",
            "organo_norm": "diputacion sin expedientes",
            "cuenta_organo_id": cuenta["organos"][0]["id"],
            "ccaa": None,
            "abiertas": 0,
            "vencen": 0,
            "licitaciones": 0,
            "importe": None,
            "adjudicadas_pct": None,
            "dias_adjudicar": None,
        }
    ]


def test_lo_que_no_existe_o_no_es_tuyo_es_404_y_hay_que_pedir_una_cosa(
    e: Equipo,  # noqa: F811
    corpus: Corpus,  # noqa: F811
) -> None:
    # Un nombre a medias no es un órgano.
    for params in ({"organo": "ayuntamiento"}, {"organo": "   "}, {"cuenta_id": corpus.cuenta_id}):
        _pedir(e.owner_b, espera=404, **params)
    # Para el otro equipo ese órgano es uno que no sigue, con sus cifras.
    ajena = _pedir(e.owner_b, organo=_ECONOMIA)
    assert (ajena["cuenta"], ajena["nombre"]) == (None, _ECONOMIA)
    _pedir(e.owner, espera=422)
    _pedir(e.owner, espera=422, organo=_ECONOMIA, cuenta_id=corpus.cuenta_id)


def test_quien_solo_publica_listas_agregadas_tiene_ficha_a_cero(
    e: Equipo,  # noqa: F811
) -> None:
    # Su licitación enlaza aquí: «ningún órgano se llama así» sería mentira.
    _lic("LISTA-1", "Institut Municipal de Proves", estado="AGR", ccaa="Cataluña")
    _lic("LISTA-2", "INSTITUT MUNICIPAL DE PROVES", estado="AGR", ccaa="Cataluña")

    ficha = _pedir(e.viewer, organo="institut municipal de proves")

    assert ficha["nombre"] == "Institut Municipal de Proves"
    assert [(o["organo"], o["licitaciones"], o["abiertas"]) for o in ficha["organos"]] == [
        ("Institut Municipal de Proves", 0, 0)
    ]
    assert (ficha["plazos"], ficha["vencimientos"]["total"]) == ([], 0)


def _menor(id_externo: str, empresa: str, importe: float, **campos: Any) -> None:
    """Un contrato menor de hace diez días, de la lista catalana si no se dice otra cosa."""
    nif, fecha = campos.pop("nif", None), campos.pop("fecha", _dentro_de(-10))
    _lic(id_externo, _MADRIDEJOS.upper(), **{"estado": "AGR", "tecnologia": "SAP", **campos})
    with connect() as c:
        c.execute(
            "INSERT INTO adjudicaciones "
            "(licitacion_id, nombre, nif, importe_adjudicado, fecha_adjudicacion, "
            " fecha_extraccion) VALUES (%s, %s, %s, %s, %s, '2026-09-01')",
            (id_externo, empresa, nif, importe, fecha),
        )


def test_los_contratos_menores_van_aparte_y_solo_nombran_a_empresas(
    e: Equipo,  # noqa: F811
) -> None:
    placsp = {
        "estado": "RES",
        "tecnologia": None,
        "analysis_universe": UNIVERSO_CONTRATOS_MENORES,
        "raw_keywords": "salesforce",
    }
    _menor("placsp_menores:1", "Alfa SL", 9_000.0, fecha=_dentro_de(-5), **placsp)
    _menor("M-ALFA", "Alfa SL", 1_000.0, procedimiento="6")
    _menor("M-BETA", "Beta Cooperativa", 4_000.0, nif="F33462326")
    # Una persona física en la lista catalana, y otra que el conector ya guarda sin nombre.
    _menor("M-PERSONA", "Ana Inventada Prueba", 300.0, nif="***4567**")
    _menor("placsp_menores:2", PERSONA_FISICA, 200.0, **placsp)
    # No cuentan: la licitación adjudicada, lo que pasa del tope, lo viejo y lo repetido.
    _menor("L-GRANDE", "Gamma SA", 20_000.0, estado="RES")
    _menor("M-TOPE", "Gamma SA", 50_000.01)
    _menor("M-VIEJO", "Gamma SA", 500.0, fecha=_dentro_de(-800))
    _menor("M-REPETIDO", "Gamma SA", 500.0)
    _duplicado("M-REPETIDO", "M-BETA")

    ficha = _pedir(e.viewer, organo=_MADRIDEJOS)

    menores = ficha["menores"]
    assert menores.pop("proveedores") == [
        {
            "empresa_id": None,
            "nombre": "Alfa SL",
            "contratos": 2,
            "importe": 10_000.0,
            "ultima_fecha": _dentro_de(-5),
            "ultimo_titulo": "Expediente placsp_menores:1",
            "tecnologias": ["SALESFORCE", "SAP"],
        },
        {
            "empresa_id": None,
            "nombre": "Beta Cooperativa",
            "contratos": 1,
            "importe": 4_000.0,
            "ultima_fecha": _dentro_de(-10),
            "ultimo_titulo": "Expediente M-BETA",
            "tecnologias": ["SAP"],
        },
    ]
    assert menores == {
        "meses": 24,
        "contratos": 5,
        "importe": 14_500.0,
        "total_proveedores": 2,
        "sin_nombre_contratos": 2,
        "sin_nombre_importe": 500.0,
    }
    # Ni suman en las cifras del órgano.
    assert ficha["organos"][0]["licitaciones"] == 1


def test_un_menor_con_varios_ganadores_suma_una_vez_por_lote(
    e: Equipo,  # noqa: F811
) -> None:
    hoy = _dentro_de(-10)

    def _gana_tambien(id_externo: str, empresa: str, importe: float, lote: int | None) -> None:
        campos = {"importe_adjudicado": importe, "fecha_adjudicacion": hoy, "lote_id": lote}
        sembrar_adjudicacion(id_externo, empresa, **campos)

    # El importe del contrato, repetido a cada uno.
    _menor("M-DOS", "Acme S.L.", 12_857.0)
    _gana_tambien("M-DOS", "Beta S.L.", 12_857.0, None)
    # Y a dos que no se nombran.
    _menor("M-PERSONAS", "Ana Inventada Prueba", 300.0)
    _gana_tambien("M-PERSONAS", "Luis Inventado Prueba", 300.0, None)
    # Dos lotes del mismo importe son dos; en uno, los importes distintos son partes.
    _lic("M-LOTES", _MADRIDEJOS, estado="AGR", tecnologia="SAP")
    lotes = [sembrar_lote("M-LOTES", numero) for numero in ("1", "2")]
    for lote, importe in ((lotes[0], 1_000.0), (lotes[1], 1_000.0), (lotes[1], 400.0)):
        _gana_tambien("M-LOTES", "Acme S.L.", importe, lote)

    menores = _pedir(e.viewer, organo=_MADRIDEJOS)["menores"]

    assert (menores["contratos"], menores["importe"]) == (3, 12_857.0 + 300.0 + 2_400.0)
    assert (menores["sin_nombre_contratos"], menores["sin_nombre_importe"]) == (1, 300.0)
    # Cada empresa, con lo que se le adjudicó.
    assert [(p["nombre"], p["importe"]) for p in menores["proveedores"]] == [
        ("Acme S.L.", 15_257.0),
        ("Beta S.L.", 12_857.0),
    ]


def test_el_titulo_de_un_menor_catalan_no_senala_a_nadie(
    e: Equipo,  # noqa: F811
) -> None:
    # El conector de la PSCP guarda lo que escribió el órgano: se tapa al enseñarlo.
    titulos = {
        "Acme S.L.": "Ordinador adaptat per a l'alumne invident Joan Inventat 12345678Z",
        "Beta S.L.": "Programari de gestió, 12.345.678-Z",
        "Gamma S.L.": "Manteniment web de Uma Inventat",
        "Delta S.L.": "Manteniment web",
    }
    for empresa, titulo in titulos.items():
        _menor(f"M-{empresa}", empresa, 1_000.0, fuente="pscp")
        with connect() as c:
            c.execute(
                "UPDATE licitaciones SET titulo = %s WHERE id_externo = %s",
                (titulo, f"M-{empresa}"),
            )
    # El título de lo que también ganó una persona puede nombrarla.
    sembrar_adjudicacion(
        "M-Gamma S.L.", "Uma Inventat", importe_adjudicado=50.0, fecha_adjudicacion=_dentro_de(-10)
    )

    proveedores = _pedir(e.viewer, organo=_MADRIDEJOS)["menores"]["proveedores"]

    assert {p["nombre"]: p["ultimo_titulo"] for p in proveedores} == {
        "Acme S.L.": TITULO_SIN_PUBLICAR,
        "Beta S.L.": "Programari de gestió, [NIF]",
        "Gamma S.L.": TITULO_SIN_PUBLICAR,
        "Delta S.L.": "Manteniment web",
    }


def test_como_contrata_cuenta_las_mismas_licitaciones_que_la_ficha(
    e: Equipo,  # noqa: F811
) -> None:
    # Se adjudican el 1 de enero: 30 y 20 días. Con la lista o la repetida, la mediana es 30.
    _lic("C-1", _MADRIDEJOS, estado="RES", fecha_publicacion="2024-12-02")
    _lic("C-2", _MADRIDEJOS.upper(), estado="RES", fecha_publicacion="2024-12-12")
    _lic("C-LISTA", _MADRIDEJOS, estado="AGR", fecha_publicacion="2024-11-01")
    _lic("C-REPETIDA", _MADRIDEJOS, estado="RES", fecha_publicacion="2024-12-02")
    _duplicado("C-REPETIDA", "C-1")
    for id_externo, empresa in (
        ("C-1", "Alfa SA"),
        ("C-2", "Beta SL"),
        ("C-LISTA", "De la lista SA"),
        ("C-REPETIDA", "Repetida SA"),
    ):
        _adjudicar(id_externo, empresa)

    ficha = _pedir(e.viewer, organo=_MADRIDEJOS)
    ruta = f"/analytics/organos/{quote(ficha['nombre'], safe='')}"
    detalle = _pedir(e.viewer, ruta, como_ficha=True)

    assert ficha["organos"][0]["licitaciones"] == 2
    assert detalle["kpis"]["total_licitaciones"] == 2
    assert detalle["kpis"]["lead_time_medio"] == ficha["organos"][0]["dias_adjudicar"] == 25
    assert [m["mes_numero"] for m in detalle["estacionalidad"]] == [12]
    for quienes in ("top_adjudicatarios", "mayores_adjudicatarios"):
        assert {a["nombre"] for a in detalle[quienes]} == {"Alfa SA", "Beta SL"}, quienes
    assert {t["id_externo"]: t["empresa"] for t in detalle["top_scored"]} == {
        "C-1": "Alfa SA",
        "C-2": "Beta SL",
    }
    # Sin pedirlo, el endpoint sigue midiendo lo del ranking: esa grafía y todo lo publicado.
    assert _pedir(e.viewer, ruta)["kpis"]["total_licitaciones"] == 3


def test_un_nombre_con_barra_tiene_ficha_y_analisis(e: Equipo) -> None:  # noqa: F811
    organo = "Concejalía de Hacienda/Contratación"
    _lic("BARRA", organo)

    assert _pedir(e.viewer, organo=organo)["nombre"] == organo
    detalle = _pedir(e.viewer, f"/analytics/organos/{quote(organo, safe='')}")
    assert detalle["kpis"]["total_licitaciones"] == 1
