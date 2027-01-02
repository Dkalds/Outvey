"""El contrato catalán que TED vuelve a publicar se cuenta una vez, aunque nada lo enlace.

Importes, fechas y expedientes son los del mainframe del CTTI de 2026 y los del desarrollo de
HCIS del Parc Taulí, que se renueva con la misma empresa y el mismo importe.
"""

from __future__ import annotations

from typing import Any

import pytest

from db.database import connect
from services.dedupe import detect_avisos_ted_de_pscp
from tests.dedupe_comun import marcar, marcas, sembrar

_TED = "ted:386945-2026"
_PSCP = "pscp:4b574b19-5124-4c0f-920e-6ed1733c961a:CTTI-2026-53"
_AGREGADA = "placsp_agregadas:11110:CTTI-2026-53"


def _empresa(nombre: str) -> int:
    with connect() as c:
        previa = c.execute(
            "SELECT empresa_id FROM empresas WHERE nombre_canonico = %s", (nombre,)
        ).fetchone()
        fila = (
            previa
            or c.execute(
                "INSERT INTO empresas (nombre_canonico, created_at, updated_at) "
                "VALUES (%s, '2026-01-01', '2026-01-01') RETURNING empresa_id",
                (nombre,),
            ).fetchone()
        )
    return int(fila[0])


def _adjudicada(
    id_externo: str,
    publicada: str,
    adjudicada: str,
    *ganadoras: tuple[str | None, float],
    **campos: Any,
) -> None:
    sembrar(
        {
            "id_externo": id_externo,
            "titulo": f"Servei de processament de dades en entorn Mainframe {id_externo}",
            "fuente": id_externo.partition(":")[0],
            "estado": "RES",
            "cpv": "72310000",
            "fecha_publicacion": publicada,
            "analysis_universe": "technology_observed",
            **campos,
        }
    )
    with connect() as c:
        for empresa, importe in ganadoras or (("Kyndryl", 11217168),):
            c.execute(
                "INSERT INTO adjudicaciones (licitacion_id, nombre, empresa_id, "
                "importe_adjudicado, fecha_adjudicacion, fecha_extraccion) "
                "VALUES (%s, %s, %s, %s, %s, '2026-07-01')",
                (id_externo, empresa or "X", empresa and _empresa(empresa), importe, adjudicada),
            )


def _ted(id_externo: str = _TED, publicada: str = "2026-06-05", *ganadoras: Any, **c: Any) -> None:
    # TED no trae la fecha de adjudicación: la fila lleva la de publicación.
    _adjudicada(id_externo, publicada, publicada, *ganadoras, **c)


def test_integration_el_aviso_ted_queda_detras_del_contrato_catalan(db: Any) -> None:
    _adjudicada(_PSCP, "2026-03-24", "2026-05-07", cpv="72310000-1")
    _ted()
    assert detect_avisos_ted_de_pscp().confirmados == 1
    assert marcas() == {_TED: (_PSCP, "confirmed", f"misma_adjudicacion:{_PSCP}")}
    assert detect_avisos_ted_de_pscp().confirmados == 0


def test_integration_si_el_catalan_ya_esta_escondido_va_a_su_canonica(db: Any) -> None:
    _adjudicada(_PSCP, "2026-03-24", "2026-05-07")
    _adjudicada(_AGREGADA, "2026-03-24", "2026-05-07")
    marcar(_PSCP, _AGREGADA)
    _ted()
    assert detect_avisos_ted_de_pscp().confirmados == 1
    assert marcas()[_TED][0] == _AGREGADA


def test_integration_no_se_esconde_tras_una_canonica_que_aun_no_adjudica(db: Any) -> None:
    """Con el catalán y el de TED escondidos, el contrato no lo contaría nadie."""
    _adjudicada(_PSCP, "2026-03-24", "2026-05-07")
    sembrar(
        {
            "id_externo": _AGREGADA,
            "titulo": "Servei de processament de dades en entorn Mainframe de CPD Nucli",
            "fuente": "placsp_agregadas",
            "estado": "RES",
            "analysis_universe": "technology_observed",
        }
    )
    marcar(_PSCP, _AGREGADA)
    _ted()
    assert detect_avisos_ted_de_pscp().confirmados == 0


@pytest.mark.parametrize(
    ("publicada", "ganadoras", "campos"),
    [
        ("2026-06-05", [("Kyndryl", 11217168.01)], {}),
        ("2026-06-05", [("Otra", 11217168)], {}),
        ("2026-06-05", [("Kyndryl", 11217168), ("Otra", 5)], {}),
        ("2026-06-05", [(None, 11217168)], {}),
        ("2026-06-05", [], {"cpv": "48000000"}),
        ("2026-05-06", [], {}),
        ("2026-11-04", [], {}),
    ],
    ids=["importe", "empresa", "otro lote", "sin empresa", "cpv", "antes", "a los 181 días"],
)
def test_integration_si_la_adjudicacion_no_es_la_misma_son_dos_contratos(
    db: Any, publicada: str, ganadoras: list[Any], campos: dict[str, Any]
) -> None:
    _adjudicada(_PSCP, "2026-03-24", "2026-05-07")
    _ted(_TED, publicada, *ganadoras, **campos)
    assert detect_avisos_ted_de_pscp().confirmados == 0


def test_integration_el_ultimo_dia_de_la_ventana_entra(db: Any) -> None:
    _adjudicada(_PSCP, "2026-03-24", "2026-05-07")
    _ted(_TED, "2026-11-03")
    assert detect_avisos_ted_de_pscp().confirmados == 1


def test_integration_si_ted_llega_antes_no_se_queda_con_el_del_ano_anterior(db: Any) -> None:
    hcis = ("Dedalus", 165289.26)
    _adjudicada("pscp:b:26SER0809", "2025-10-01", "2025-11-12", hcis)
    _ted("ted:670471-2026", "2026-09-29", hcis)
    assert detect_avisos_ted_de_pscp().confirmados == 0
    _adjudicada("pscp:a:27SER0809", "2026-07-17", "2026-08-24", hcis)
    assert detect_avisos_ted_de_pscp().confirmados == 1
    assert marcas()["ted:670471-2026"][0] == "pscp:a:27SER0809"


def test_integration_con_dos_parejas_posibles_no_se_elige(db: Any) -> None:
    _adjudicada(_PSCP, "2026-03-24", "2026-05-07")
    _adjudicada("pscp:b:CTTI-2026-54", "2026-03-24", "2026-05-07")
    _ted()
    assert detect_avisos_ted_de_pscp().confirmados == 0


def test_integration_el_segundo_aviso_del_mismo_contrato_no_se_decide_solo(db: Any) -> None:
    _adjudicada(_PSCP, "2026-03-24", "2026-05-07")
    _ted()
    marcar(_TED, _PSCP)
    _ted("ted:400000-2026", "2026-06-20")
    assert detect_avisos_ted_de_pscp().confirmados == 0
