"""El grupo y el nombre de las fichas del maestro (``services.maestro_empresas``)."""

from __future__ import annotations

from typing import Any

import pytest

from db.database import connect
from services import maestro_empresas
from services.entity_resolution import resolve_all_unlinked
from services.maestro_empresas import GRUPO_POR_NIF, nombre_vigente, poner_al_dia
from shared.normalization import nif_completo
from tests.analitica_comun import dia, sembrar, sembrar_adjudicaciones

EVERIS = "B82387770"


def _ganar(nombre: str, nif: str | None, *ids: str, hace: int = 30) -> None:
    sembrar(*({"id_externo": i, "fecha_publicacion": "2025-05-01"} for i in ids))
    sembrar_adjudicaciones(
        *(
            {
                "licitacion_id": i,
                "nombre": nombre,
                "nif": nif,
                "importe_adjudicado": 1000.0,
                "fecha_adjudicacion": dia(-hace),
            }
            for i in ids
        )
    )
    resolve_all_unlinked()


def _fichas() -> dict[str, tuple[str, str | None]]:
    with connect() as c:
        filas = c.execute(
            "SELECT e.nif_canonico, e.nombre_canonico, g.nombre FROM empresas e "
            "LEFT JOIN grupos_empresariales g ON g.grupo_id = e.grupo_id"
        ).fetchall()
    return {nif: (nombre, grupo) for nif, nombre, grupo in filas}


def test_el_catalogo_solo_lleva_nif_de_sociedades() -> None:
    assert all(nif_completo(nif) and nif[0] in "AB" for nif in GRUPO_POR_NIF)
    # Un NIF en dos grupos desaparecería de uno sin avisar.
    assert len(GRUPO_POR_NIF) == sum(map(len, maestro_empresas._SOCIEDADES.values()))


def test_el_grupo_se_pone_al_nacer_la_ficha_y_se_quita_al_salir_del_catalogo(
    tmp_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ganar("Everis Spain SLU", EVERIS, "G-1")
    _ganar("Suelta SL", "B30000012", "G-2")
    assert _fichas() == {
        EVERIS: ("Everis Spain SLU", "NTT DATA"),
        "B30000012": ("Suelta SL", None),
    }

    monkeypatch.setattr(maestro_empresas, "GRUPO_POR_NIF", {"B30000012": "Otro"})
    poner_al_dia()
    assert {nif: grupo for nif, (_, grupo) in _fichas().items()} == {
        EVERIS: None,
        "B30000012": "Otro",
    }


def test_una_ficha_guardada_con_el_prefijo_del_iva_entra_en_su_grupo(tmp_db: Any) -> None:
    _ganar("Everis Spain SLU", EVERIS, "P-1")
    with connect() as c:
        c.execute("UPDATE empresas SET nif_canonico = 'ES' || nif_canonico, grupo_id = NULL")
    poner_al_dia()
    assert _fichas()[f"ES{EVERIS}"][1] == "NTT DATA"


def test_una_ute_no_es_de_ningun_grupo(tmp_db: Any) -> None:
    _ganar("Everis Spain SLU", EVERIS, "U-1")
    with connect() as c:
        c.execute("UPDATE empresas SET es_ute = 1")
    poner_al_dia()
    assert _fichas()[EVERIS][1] is None


def test_la_ficha_toma_el_nombre_con_el_que_ya_firma(tmp_db: Any) -> None:
    """«EVERIS SPAIN» seguía en los rankings con 90 contratos del último año como NTT DATA."""
    _ganar("EVERIS SPAIN, S.L.U.", EVERIS, "N-0", hace=900)
    _ganar("NTT DATA SPAIN, S.L.U.", EVERIS, "N-1", "N-2")
    assert _fichas()[EVERIS][0] == "EVERIS SPAIN, S.L.U."

    _ganar("NTT DATA SPAIN, S.L.U.", EVERIS, "N-3")
    assert _fichas()[EVERIS][0] == "NTT DATA SPAIN, S.L.U."

    # Por el nombre antiguo se sigue llegando a la misma ficha.
    _ganar("Everis Spain", None, "N-4")
    assert len(_fichas()) == 1


def test_los_contratos_menores_no_cambian_el_nombre(tmp_db: Any) -> None:
    _ganar("EVERIS SPAIN, S.L.U.", EVERIS, "M-0", hace=900)
    _ganar("TALLERES PRUEBA, S.L.", EVERIS, *(f"placsp_menores:{n}" for n in range(3)))
    assert _fichas()[EVERIS][0] == "EVERIS SPAIN, S.L.U."


def test_sin_nada_que_cambiar_no_escribe(tmp_db: Any) -> None:
    _ganar("EVERIS SPAIN, S.L.U.", EVERIS, "I-0", hace=900)
    _ganar("NTT DATA SPAIN, S.L.U.", EVERIS, "I-1", "I-2", "I-3")
    with connect() as c:
        c.execute("UPDATE empresas SET updated_at = 'antes'")
    poner_al_dia()
    with connect() as c:
        assert c.execute("SELECT updated_at FROM empresas").fetchone()[0] == "antes"


@pytest.mark.parametrize(
    ("vistos", "nuevo"),
    [
        pytest.param([("NTT DATA", 3)], "NTT DATA", id="solo-el-nuevo"),
        pytest.param([("NTT DATA", 2)], None, id="pocos-contratos"),
        pytest.param([("NTT DATA", 7), ("Everis SL", 3)], "NTT DATA", id="mas-del-doble"),
        pytest.param([("NTT DATA", 6), ("EVERIS, S.L.U.", 3)], None, id="conviven"),
        pytest.param([("everis s.l.", 9)], None, id="solo-cambia-la-grafia"),
        pytest.param([("UTE Everis - Otra", 9)], None, id="firma-una-ute"),
        pytest.param(
            [("NTT DATA SL", 2), ("Ntt Data, S.L.U.", 3)], "Ntt Data, S.L.U.", id="la-mas-usada"
        ),
        pytest.param([], None, id="sin-contratos"),
    ],
)
def test_cuando_cambia_el_nombre(vistos: list[tuple[str, int]], nuevo: str | None) -> None:
    assert nombre_vigente("EVERIS, S.L.", vistos) == nuevo
