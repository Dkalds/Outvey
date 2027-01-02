"""El máximo de páginas de la memoria: el que dice el pliego o ninguno (ADR-057)."""

from __future__ import annotations

import pytest

from services.rag.limite_paginas import limite_de_paginas


def _paginas(*textos: str) -> list[dict[str, object]]:
    return [
        {"documento_id": 1, "page_number": n, "texto": texto}
        for n, texto in enumerate(textos, start=5)
    ]


@pytest.mark.parametrize(
    ("criterio", "texto", "cantidad", "del_apartado"),
    [
        (
            "Plan de trabajo",
            "La memoria técnica tendrá una extensión máxima de 40 páginas.",
            40,
            False,
        ),
        (
            "Plan de trabajo",
            "La memoria técnica tendrá una extensión mínima de 10 páginas y máxima de 40 páginas.",
            40,
            False,
        ),
        (
            "Plan de trabajo",
            "La memoria técnica llevará un resumen ejecutivo de un máximo de 3 páginas. La memoria "
            "técnica tendrá una extensión máxima de 50 páginas.",
            50,
            False,
        ),
        ("Calidad", "Plan de trabajo: máximo 20 páginas. Calidad: máximo 5 páginas.", 5, True),
        ("Plan de trabajo", "Plan de trabajo: máximo 20 páginas. Calidad: máximo 5.", 20, True),
        (
            "Plan de trabajo",
            "La memoria técnica no excederá, en ningún caso, de 60 páginas DIN A4, con letra Arial "
            "11 y por una sola cara.",
            60,
            False,
        ),
        (
            "Plan de trabajo",
            "Plan de trabajo (máximo 10 páginas): se explicará cada fase del proyecto.",
            10,
            True,
        ),
        (
            "Plan de trabajo",
            "La oferta técnica no podrá exceder de treinta (30) folios a una cara.",
            30,
            False,
        ),
        (
            "Plan de formación continua",
            "Memoria. Plan de formación continua: 10 páginas como máximo.",
            10,
            True,
        ),
        ("Plan de trabajo", "2. Plan de trabajo. Máximo 10 páginas.", 10, True),
        (
            "Plan de trabajo",
            "Será obligatorio presentar resumen ejecutivo máximo 8 páginas y memoria técnica "
            "con una extensión máxima de 50 páginas.",
            50,
            False,
        ),
        (
            # De un pliego de verdad: tras el título repite el nombre, acortado.
            "Plan de implantación y equipo de trabajo",
            "3.2. Plan de implantación y equipo de trabajo Plan de implantación y equipo (máximo 20 "
            "páginas), con cronograma en formato Gantt.",
            20,
            True,
        ),
        (
            "Plan de trabajo",
            "La extensión total de la memoria técnica no superará las 60 páginas.",
            60,
            False,
        ),
        ("Plan de trabajo", "Extensión máxima de la memoria: 40 páginas.", 40, False),
        (
            "Plan de trabajo",
            "La extensión máxima del Plan de trabajo no podrá ser superior a 15 páginas.",
            15,
            True,
        ),
        (
            "Plan de servicio",
            "Los licitadores deberán presentar un Plan de Servicio, con una extensión máxima de 20 "
            "páginas, en el que se describa el modelo de prestación.",
            20,
            True,
        ),
        (
            "Estudio del alcance de los trabajos",
            "El documento del estudio del alcance de los trabajos tendrá una extensión máxima de "
            "20 hojas (sin contabilizar índice ni portada).",
            20,
            True,
        ),
        (
            "Plan de trabajo",
            "La empresa licitadora presentará una memoria con un máximo de 30 páginas.",
            30,
            False,
        ),
    ],
)
def test_el_maximo_que_dice_el_pliego(
    criterio: str, texto: str, cantidad: int, del_apartado: bool
) -> None:
    limite = limite_de_paginas(criterio, _paginas("Otra página.", texto))

    assert limite is not None
    assert (limite.cantidad, limite.del_apartado) == (cantidad, del_apartado)
    assert (limite.documento_id, limite.page_number) == (1, 6)
    # La cita es literal y entera, también si no hay un punto delante.
    assert limite.cita in texto
    assert limite.cita[0].isupper() or limite.cita[0].isdigit()
    assert str(cantidad) in limite.cita


@pytest.mark.parametrize(
    ("criterio", "textos"),
    [
        # Dos cifras distintas: no se elige.
        (
            "Plan de trabajo",
            [
                "La memoria técnica tendrá un máximo de 40 páginas.",
                "La memoria técnica no excederá de 60 páginas.",
            ],
        ),
        ("Plan de trabajo", ["El contrato tiene un máximo de 24 meses y el pliego 60 páginas."]),
        ("Plan de trabajo", ["Plan de implantación y equipo (máximo 20 páginas)."]),
        (
            "Plan de trabajo",
            ["Anexos de la memoria: los currículos (máximo 2 páginas por persona)."],
        ),
        ("Plan de trabajo", ["El resumen de la memoria técnica no excederá de 3 páginas."]),
        (
            "Plan de trabajo",
            ["Memoria técnica. La extensión máxima del resumen ejecutivo será de 3 páginas."],
        ),
        ("Plan de trabajo", ["Se admite un anexo a la memoria técnica, máximo 10 páginas."]),
        (
            "Plan de trabajo",
            ["Se incluirá en la memoria técnica, con un máximo de 3 páginas, un resumen."],
        ),
        ("Plan de trabajo", ["Metodología y plan de trabajo: máximo 12 páginas."]),
        ("Plan de trabajo", ["La memoria técnica tendrá una extensión mínima de 10 páginas."]),
        ("Calidad", ["Plan de calidad: máximo 5 páginas."]),
        # Puntos, no páginas.
        ("Calidad", ["Memoria de 20 páginas. Calidad: puntuación máxima 5."]),
        ("Plan de trabajo", ["La memoria técnica será clara."]),
        # El máximo va en letra: el número que sigue es de otra cosa.
        (
            "Plan de trabajo",
            [
                "La memoria técnica no superará las cincuenta páginas, en formato DIN A4, a una cara."
            ],
        ),
        ("Plan de trabajo", ["La memoria no superará las veinte páginas, letra Arial 11."]),
        ("Plan de trabajo", ["Memoria técnica (máximo veinte páginas, tamaño de letra 11)."]),
        (
            "Plan de trabajo",
            ["La memoria no superará los cincuenta folios, a una cara, con letra Arial 11."],
        ),
        # La unidad tiene que ir con su número: sin ella, suelen ser puntos.
        ("Calidad", ["Plan de trabajo: máximo 20 páginas. Calidad: máximo 5."]),
        ("Plan de trabajo", ["La memoria técnica tendrá 20 páginas. Plan de trabajo: máximo 25."]),
        ("Plan de trabajo", ["La memoria técnica, de 20 páginas, máximo 15."]),
        ("Plan de trabajo", ["La memoria tendrá un mínimo de 10 páginas y un máximo de 40."]),
        ("Plan de trabajo", ["El número máximo de páginas de la memoria técnica será de 50."]),
        (
            "Plan de trabajo",
            ["La memoria técnica tendrá un máximo, para los anexos, de 9 páginas."],
        ),
        ("Plan de trabajo", ["La memoria tendrá un máximo de 3 páginas para el resumen."]),
        # Repartido: no es de toda la memoria.
        ("Plan de trabajo", ["La memoria técnica tendrá un máximo de 10 páginas por lote."]),
        ("Plan de trabajo", ["La memoria técnica tendrá un máximo de 10 páginas para cada lote."]),
        ("Plan de trabajo", ["La memoria tendrá un máximo de 10 páginas en cada apartado."]),
        ("Plan de trabajo", ["La memoria tendrá un máximo de 10 páginas a una cara por criterio."]),
        ("Plan de trabajo", ["En cada lote, la memoria técnica tendrá un máximo de 10 páginas."]),
        ("Plan de trabajo", ["La memoria técnica tendrá un máximo de 10 páginas/persona."]),
        # Del contrato, no de la oferta.
        (
            "Plan de trabajo",
            ["El adjudicatario presentará una memoria técnica de un máximo de 20 páginas."],
        ),
        (
            "Plan de trabajo",
            ["Durante la ejecución se presentará una memoria técnica, máximo 20 páginas."],
        ),
        (
            "Plan de trabajo",
            ["Al terminar cada trimestre se redactará una memoria de un máximo de 15 páginas."],
        ),
        (
            "Plan de trabajo",
            ["Una vez acabado el contrato se presentará una memoria con un máximo de 15 páginas."],
        ),
        (
            "Plan de trabajo",
            [
                "El responsable del contrato recibirá cada mes una memoria de un máximo de 10 "
                "páginas."
            ],
        ),
        ("Plan de trabajo", ["Se redactará una memoria de un máximo de 15 páginas."]),
        # El nombre del apartado va delante del máximo, pero el máximo es de la memoria.
        (
            "Plan de trabajo",
            ["La memoria técnica, sin contar el plan de trabajo, tendrá un máximo de 30 páginas."],
        ),
        (
            "Plan de trabajo",
            ["La memoria técnica, incluido el plan de trabajo, tendrá un máximo de 30 páginas."],
        ),
        (
            "Plan de trabajo",
            [
                "La memoria técnica (metodología, equipo, plan de trabajo) tendrá un máximo de 30 "
                "páginas."
            ],
        ),
        (
            "Plan de trabajo",
            ["No computan el índice, la portada ni el plan de trabajo. Máximo 30 páginas."],
        ),
        (
            "Plan de trabajo",
            [
                "La memoria técnica, que incluirá el plan de trabajo, tendrá un máximo de 30 "
                "páginas."
            ],
        ),
        ("Plan de trabajo", ["No computa el plan de trabajo. Máximo 30 páginas."]),
        ("Plan de trabajo", ["Metodología, equipo, plan de trabajo (máximo 30 páginas)."]),
        (
            # De un pliego de verdad: el máximo es de una parte.
            "Plan de trabajo",
            [
                "Memoria técnica (máximo 3 páginas resumen ejecutivo + 50 páginas descripción), "
                "PDF firmado digitalmente."
            ],
        ),
    ],
)
def test_en_la_duda_no_hay_maximo(criterio: str, textos: list[str]) -> None:
    assert limite_de_paginas(criterio, _paginas(*textos)) is None


@pytest.mark.parametrize("vueltas", [0, 20])
def test_de_una_frase_larga_se_cita_lo_que_lleva_el_maximo(vueltas: int) -> None:
    antes = "Se explicará el servicio con detalle, " * vueltas
    texto = f"{antes}La memoria técnica tendrá un máximo de 40 páginas{', con su índice' * 40}."
    limite = limite_de_paginas("Plan de trabajo", _paginas(texto))

    assert limite is not None
    assert "La memoria técnica tendrá un máximo de 40 páginas" in limite.cita
    assert len(limite.cita) <= 302
    assert limite.cita.strip("…") in texto
