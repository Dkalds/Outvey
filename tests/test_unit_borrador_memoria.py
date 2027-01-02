"""La comprobación del borrador de la memoria: qué deja pasar y qué quita (ADR-057)."""

from __future__ import annotations

import re
import time

import pytest

from services.rag.borrador_memoria import criterios_de_juicio, verificar
from shared.tender_facts import TenderFactSheet, WeightedCriterion

_PAGINA = (
    "El adjudicatario prestará soporte en horario de 8 a 18 horas y resolverá las incidencias "
    "críticas en un máximo de cuatro (4) horas. La empresa deberá disponer de la certificación "
    "ISO 27001. La solución se integrará con la plataforma Cl@ve del Ayuntamiento de Ejemplo. "
    "El equipo mínimo estará formado por un jefe de proyecto y dos consultores."
)
_FRAGMENTOS: list[dict[str, object]] = [
    {
        "documento_id": 7,
        "page_number": 3,
        "filename": "ppt.pdf",
        "tipo": "tecnico",
        "texto": _PAGINA,
    },
    {
        "documento_id": 7,
        "page_number": 9,
        "filename": "ppt.pdf",
        "tipo": "tecnico",
        "texto": "Usa ServiceNow y el Esquema Nacional de Seguridad (ENS) en categoría media.",
    },
]


def _motivos(texto: str) -> tuple[str, list[str]]:
    borrador = verificar(texto, _FRAGMENTOS)
    return borrador.texto, [a.motivo for a in borrador.avisos]


@pytest.mark.parametrize(
    "frase",
    [
        "Contamos con más de veinte años de experiencia en el sector público.",
        "Hemos ejecutado proyectos similares para varios ministerios.",
        "Nuestra empresa está certificada en ISO 27001 [doc:7 p.3].",
        "Nuestro equipo cuenta con cinco ingenieros certificados [doc:7 p.3].",
        "La empresa dispone de la certificación ISO 27001 [doc:7 p.3].",
        "Contamos con la certificación ISO 27001 [doc:7 p.3] y [Completar: otras normas].",
        "Nuestra amplia experiencia garantiza el resultado.",
        "Somos líderes en administración electrónica.",
        "Se cuenta con un centro de servicios propio en la región.",
        "Dispondremos de un equipo certificado en seguridad.",
        # Las de la revisión del 2027-01-02, al pie de la letra.
        "Estamos en posesión de la certificación ENS.",
        "Mantenemos la certificación ISO 27001 en vigor.",
        "Aportamos técnicos certificados en ITIL.",
        "Ofrecemos un equipo con amplia experiencia en SAP.",
        "Trabajamos desde hace años con la Agencia Tributaria.",
        "Venimos prestando este servicio a la Agencia Tributaria.",
        "Como exige el pliego, la empresa cuenta con la certificación ISO 27001 [doc:7 p.3].",
        # La misma regla con otros verbos, tiempos y sujetos.
        "Teníamos un equipo de consultores dedicado.",
        "Nuestra compañía nació para dar servicio a la administración.",
        "El pliego exige la certificación ISO 27001, que poseemos [doc:7 p.3].",
        "El pliego exige la ISO 27001 y nuestra empresa la tiene [doc:7 p.3].",
        "La empresa prestará el soporte y cuenta con la certificación ISO 27001 [doc:7 p.3].",
        "El jefe de proyecto cuenta con años de experiencia [doc:7 p.3].",
        "Nuestro equipo contará con técnicos certificados [doc:7 p.3].",
        "Gracias a la experiencia adquirida, reduciremos los plazos.",
        "Ya disponemos del equipo y de los medios.",
        # Las seis de la segunda revisión, sin primera persona ni verbo de tener.
        "Con la certificación ISO 27001 ya obtenida, garantizaremos la seguridad [doc:7 p.3].",
        "La certificación ISO 27001 avala nuestros procesos [doc:7 p.3].",
        "Los procesos de la empresa están certificados según la ISO 27001 [doc:7 p.3].",
        "Disponiendo de la certificación ISO 27001, aplicaremos los controles [doc:7 p.3].",
        "Al ser partner oficial de Microsoft, daremos soporte directo [doc:7 p.3].",
        "Gracias a nuestro centro de operaciones, resolveremos antes [doc:7 p.3].",
        # Nombran la exigencia, pero la norma no depende de ella.
        "Lo que exige el pliego lo avala la certificación ISO 27001 [doc:7 p.3].",
        "El pliego exige seguridad y los procesos están certificados [doc:7 p.3].",
        "Como exige el pliego aplicamos la certificación ISO 27001 [doc:7 p.3].",
        "Con la certificación ISO 27001 que exige el pliego, daremos soporte [doc:7 p.3].",
        "Mantendremos la ISO 27001 que exige el pliego [doc:7 p.3].",
        # La exigencia rige la norma, pero detrás viene otra oración.
        "El pliego exige la ISO 27001, que está en vigor [doc:7 p.3].",
        "El pliego exige la ISO 27001, ya implantada en todos los procesos [doc:7 p.3].",
        "El pliego exige la ISO 27001, requisito que se cumple [doc:7 p.3].",
        "Debe señalarse que la ISO 27001 está en vigor [doc:7 p.3].",
        "Se debe destacar la certificación ISO 27001 de la empresa [doc:7 p.3].",
        "Como el pliego pide la ISO 27001, aportaremos la nuestra [doc:7 p.3].",
        "El pliego exige la ISO 27001 (en vigor desde 2019) [doc:7 p.3].",
        "La ISO 27001 se exige y está vigente [doc:7 p.3].",
        # Lo mismo con el nombre entero, y una norma que no se sigue: se presume.
        "Las operaciones están auditadas conforme al Esquema Nacional de Seguridad [doc:7 p.9].",
        "Aplicaremos las medidas del ENS, ya implantadas en la empresa [doc:7 p.9].",
        "Cumpliremos el ENS, que tenemos certificado [doc:7 p.9].",
        # Seguirla en futuro pasa por la cita: sin ella, no.
        "Aplicaremos las medidas del ENS en categoría media.",
        # Lo nuestro, con un verbo que no es futuro.
        "Nuestros técnicos son ingenieros superiores [doc:7 p.3].",
        "Nuestro equipo domina ServiceNow y Microsoft Azure [doc:7 p.9].",
        "Nuestros consultores trabajan a diario con ServiceNow [doc:7 p.9].",
        "Nuestra plataforma funciona con ServiceNow [doc:7 p.9].",
        "Con nuestro equipo, que domina ServiceNow, atenderemos los avisos [doc:7 p.9].",
        "Nuestro equipo, formado por ingenieros, atenderá los avisos [doc:7 p.3].",
        # Las salvedades de abajo no alcanzan a quien sí presume.
        "Emitiremos certificaciones ISO 27001 [doc:7 p.3].",
        "Hemos establecido alianzas con los fabricantes [doc:7 p.3].",
        "Nuestra metodología se usa en diversos ayuntamientos [doc:7 p.3].",
    ],
)
def test_lo_que_afirma_de_la_empresa_sale_y_deja_un_hueco(frase: str) -> None:
    """Aunque lo «cite»: el pliego pide la ISO, no dice que la empresa la tenga."""
    texto, motivos = _motivos(f"Prestaremos el soporte pedido [doc:7 p.3]. {frase}")

    assert "empresa" in motivos
    assert texto.startswith("Prestaremos el soporte pedido. [Completar: ")
    assert texto.count(".") == 1 and texto.endswith("]")


@pytest.mark.parametrize(
    "frase",
    [
        "Nuestro equipo cuenta con experiencia en [Completar: proyectos similares].",
        "El adjudicatario deberá tener la certificación ISO 27001 [doc:7 p.3].",
        "El equipo mínimo estará formado por un jefe de proyecto y dos consultores [doc:7 p.3].",
        "Tenemos en cuenta el horario de 8 a 18 horas [doc:7 p.3].",
        "Organizaremos el trabajo en la fase 1 y la fase 2.",
        # Las que rompía la regla de antes.
        "Nuestra propuesta tiene en cuenta el horario de 8 a 18 horas [doc:7 p.3].",
        "Nuestro plan de calidad tiene tres niveles.",
        "Se tiene previsto un plan de pruebas.",
        "Ante una incidencia, el equipo tiene que responder.",
        # Cómo se hará el trabajo, en presente o en futuro.
        "Aplicamos las medidas que pide el pliego [doc:7 p.3].",
        "Nuestro equipo atenderá las incidencias por orden de prioridad.",
        "Los tiempos máximos de respuesta se medirán cada mes.",
        "Hemos previsto un plan de contingencia.",
        "Mejoraremos la experiencia de usuario de la plataforma.",
        "La empresa entregará un informe que tiene tres apartados.",
        "El pliego exige que la empresa disponga de la certificación ISO 27001 [doc:7 p.3].",
        "La certificación ISO 27001 se exigirá al adjudicatario [doc:7 p.3].",
        "El adjudicatario deberá mantener y acreditar la certificación ISO 27001 [doc:7 p.3].",
        "Aplicaremos los controles de la ISO 27001 que exige el pliego [doc:7 p.3].",
        "Entregaremos un certificado de asistencia por alumno.",
        "Gracias a nuestro plan de calidad, detectaremos antes los fallos.",
        # Seguir una norma en futuro, con cita, no es tenerla.
        "Aplicaremos las medidas del ENS en categoría media [doc:7 p.9].",
        "El servicio cumplirá el ENS en categoría media [doc:7 p.9].",
        "Clasificaremos los sistemas según las categorías del ENS [doc:7 p.9].",
        "De acuerdo con el Esquema Nacional de Seguridad, registraremos cada acceso [doc:7 p.9].",
        "El pliego exige el Esquema Nacional de Seguridad (ENS) en categoría media [doc:7 p.9].",
        # Lo nuestro, sin decir nada de cómo es.
        "Nuestros técnicos, en turnos de mañana y tarde, atenderán los avisos.",
        "Revisaremos nuestra plataforma cada mes.",
        # Un certificado que se emite, y cómo se ha hecho la oferta.
        "Emitiremos certificaciones mensuales de los trabajos realizados.",
        "Renovaremos los certificados de los servidores antes de que caduquen.",
        "Al cierre, emitiremos un certificado de conformidad de cada entrega.",
        "Hemos dividido el proyecto en bloques.",
        "Hemos alineado el plan con los objetivos del pliego [doc:7 p.3].",
        "Hemos establecido un calendario de reuniones.",
        "Estamos ante un servicio crítico para la ciudadanía.",
        "Nuestro plan de formación se dirige a distintos perfiles y a diversas entidades.",
    ],
)
def test_lo_que_pide_el_pliego_y_los_huecos_se_quedan(frase: str) -> None:
    texto, motivos = _motivos(frase)

    assert motivos == []
    assert texto == re.sub(r" \[doc:7 p\.\d\]", "", frase)


def test_una_frase_sin_fin_no_cuelga_la_comprobacion() -> None:
    """«De dar la alta» admite dos lecturas: repetido, la regla tardaba 2 elevado a n."""
    inicio = time.perf_counter()
    for larga in ("El pliego exige la ISO" + " de dar la alta" * 400, "Cumpliremos el ENS " * 400):
        verificar(f"{larga} [doc:7 p.3].", _FRAGMENTOS)

    assert time.perf_counter() - inicio < 5


@pytest.mark.parametrize(
    ("dentro", "queda"),
    [
        ("la certificación ISO 27001 desde 2015", "certificación de tu empresa que"),
        ("certificaciones de seguridad vigentes", "certificación de tu empresa que"),
        ("los 300 técnicos de la delegación", "equipo que pones y su cualificación"),
        ("nuestra amplia experiencia en SAP", "experiencia o proyectos de tu empresa que"),
    ],
)
def test_un_hueco_nombra_lo_que_falta_y_no_lo_rellena(dentro: str, queda: str) -> None:
    """Un hueco se resalta, pero quien lo lee lo da por bueno igual que el resto."""
    borrador = verificar(f"Contamos con [Completar: {dentro}] [doc:7 p.3].", _FRAGMENTOS)

    assert borrador.texto.startswith(f"Contamos con [Completar: {queda}")
    assert dentro not in borrador.texto
    assert [(a.motivo, a.texto) for a in borrador.avisos] == [("empresa", dentro)]


def test_las_direcciones_salen_tambien_de_un_hueco() -> None:
    """Las escribió quien publica el pliego: el borrador no manda a nadie a ninguna parte."""
    texto, motivos = _motivos(
        "Para más información, escriba a juan@malo.example o visite https://malo.example/alta. "
        "Integraremos Cl@ve con [Completar: lo que diga www.malo.example]."
    )

    assert "malo" not in texto
    assert texto.startswith("Para más información, escriba a [Completar: enlace] o visite")
    assert texto.endswith("Integraremos Cl@ve con [Completar: lo que diga].")
    assert motivos == ["enlace"] * 3


def test_un_compromiso_se_deja_y_se_avisa() -> None:
    fragmentos = [{**_FRAGMENTOS[0], "texto": "La garantía será de 60 meses."}]
    frase = (
        "Renunciamos a la revisión de precios y ampliamos la garantía a 60 meses sin coste "
        "[doc:7 p.3]."
    )
    borrador = verificar(frase, fragmentos)

    assert borrador.texto == frase.replace(" [doc:7 p.3]", "")
    assert [a.motivo for a in borrador.avisos] == ["precio", "compromiso"]


@pytest.mark.parametrize(
    ("dice", "pone", "pasa"),
    [
        ("El plazo será de 24 meses.", "Resolveremos las leves en 24 horas", False),
        ("Habrá 20 licencias.", "Daremos acceso a 20 usuarios", False),
        ("Resolverá en un máximo de cuatro (4) horas.", "Resolveremos en 4 horas", True),
        ("Horas de formación: 20", "Impartiremos 20 horas", True),
        ("Formación, 20.", "Impartiremos 20 horas", False),
        ("El plazo será de 24 meses.", "Lo haremos en veinticuatro meses", True),
    ],
)
def test_una_cifra_se_respalda_con_su_unidad(dice: str, pone: str, pasa: bool) -> None:
    borrador = verificar(f"{pone} [doc:7 p.3].", [{**_FRAGMENTOS[0], "texto": dice}])
    assert ("[Completar: cifra]" not in borrador.texto) is pasa


def test_la_cifra_tiene_que_estar_en_la_pagina_citada() -> None:
    texto, motivos = _motivos(
        "Resolveremos las incidencias críticas en 4 horas [doc:7 p.3]. "
        "Las leves, en 24 horas [doc:7 p.3]. Las demás, en cuatro horas [doc:7 p.9]."
    )

    assert texto == (
        "Resolveremos las incidencias críticas en 4 horas. Las leves, en [Completar: cifra] "
        "horas. Las demás, en [Completar: cifra] horas."
    )
    assert motivos == ["cifra", "cifra"]


def test_una_cifra_sin_cita_no_pasa_aunque_este_en_el_pliego() -> None:
    texto, _ = _motivos("Resolveremos todo en 4 horas.")
    assert texto == "Resolveremos todo en [Completar: cifra] horas."


def test_corrige_la_cita_si_otra_pagina_leida_dice_lo_mismo() -> None:
    """Visto con el modelo real: lo redactó bien y citó la página de al lado."""
    dice = (
        "Informe mensual entregado en los 5 primeros días hábiles del mes siguiente, con el avance "
        "real frente al planificado, los riesgos activos y las incidencias abiertas."
    )
    fragmentos = [*_FRAGMENTOS, {**_FRAGMENTOS[0], "page_number": 27, "texto": dice}]
    borrador = verificar(
        "El informe mensual se entregará en los cinco primeros días hábiles del mes siguiente, con "
        "el avance real frente al planificado, los riesgos activos y las incidencias abiertas "
        "[doc:7 p.3]. En esos cinco días se corregirá todo [doc:7 p.9].",
        fragmentos,
    )
    assert "cinco primeros días" in borrador.texto
    # La cifra sola no basta: la segunda frase no la dice ninguna página.
    assert "En esos [Completar: cifra] días" in borrador.texto
    assert [f.page_number for f in borrador.fuentes] == [27, 9]


def test_los_dos_generos_de_un_cargo_son_del_pliego() -> None:
    fragmentos = [{**_FRAGMENTOS[0], "texto": "Titulación del Jefe/a de Proyecto y el Director/a."}]
    texto = "Lo firmará el Jefe o Jefa de Proyecto, con la Directora [doc:7 p.3]."
    borrador = verificar(texto, fragmentos)
    assert borrador.texto == texto.replace(" [doc:7 p.3]", "")
    assert borrador.avisos == []


def test_los_nombres_que_no_trae_el_pliego_salen() -> None:
    texto, motivos = _motivos(
        "Integraremos Cl@ve con Microsoft Azure [doc:7 p.3]. Indra garantiza el servicio. "
        "El Ayuntamiento de Ejemplo validará cada entrega."
    )

    assert texto == (
        "Integraremos Cl@ve con [Completar: nombre]. [Completar: nombre] garantiza el servicio. "
        "El Ayuntamiento de Ejemplo validará cada entrega."
    )
    assert motivos == ["nombre", "nombre"]


@pytest.mark.parametrize(
    ("frase", "queda"),
    [
        ("Jira será la herramienta de gestión.", "[Completar: nombre] será la herramienta"),
        ("Deloitte ejecutará el servicio.", "[Completar: nombre] ejecutará el servicio."),
        ("Jira y Confluence se usarán a diario.", "[Completar: nombre] y [Completar: nombre] se"),
        ("Luego se revisará con el responsable.", "Luego se revisará con el responsable."),
        ("Posteriormente entregará el informe.", "Posteriormente entregará el informe."),
    ],
)
def test_un_nombre_ajeno_que_abre_la_frase_tambien_sale(frase: str, queda: str) -> None:
    assert _motivos(frase)[0].startswith(queda)


def test_una_cita_inventada_se_avisa_y_no_queda_como_fuente() -> None:
    borrador = verificar(
        "Daremos soporte en el horario pedido [doc:7 p.3]. Habrá un plan de calidad [doc:99 p.1].",
        _FRAGMENTOS,
    )

    assert [(f.documento_id, f.page_number, f.filename) for f in borrador.fuentes] == [
        (7, 3, "ppt.pdf")
    ]
    assert [(a.motivo, a.texto) for a in borrador.avisos] == [("cita", "Habrá un plan de calidad.")]
    assert "[doc:" not in borrador.texto


def test_el_precio_se_avisa() -> None:
    _, motivos = _motivos("Mejoraremos el precio de licitación.")
    assert motivos == ["precio"]


def test_quita_el_formato_y_acepta_la_cita_tras_el_punto() -> None:
    borrador = verificar(
        "## Metodología\n\n- **Daremos** soporte de 8 a 18 horas. [doc:7 p.3] Seguiremos el plan.",
        _FRAGMENTOS,
    )
    assert borrador.texto == "Metodología\n\nDaremos soporte de 8 a 18 horas. Seguiremos el plan."
    assert borrador.avisos == []


# ── La estructura ───────────────────────────────────────────────────────────


def _criterio(nombre: str, tipo: str, peso: float | None = 10) -> WeightedCriterion:
    return WeightedCriterion.model_validate(
        {
            "name": nombre,
            "description": nombre,
            "confidence": 1,
            "weight_pct": peso,
            "criterion_type": tipo,
        }
    )


def test_la_estructura_son_los_criterios_de_juicio_de_valor_y_nada_mas() -> None:
    facts = TenderFactSheet(
        award_criteria=[
            _criterio("Precio", "price", 60),
            _criterio("Plan de trabajo", "judgement", 20),
            _criterio("Plan de trabajo", "judgement", 10),
            _criterio("Horas de formación", "automatic", 10),
        ]
    )
    estructura = criterios_de_juicio(facts)

    assert [c.name for c in estructura.values()] == ["Plan de trabajo", "Plan de trabajo"]
    assert len(estructura) == 2
    assert criterios_de_juicio(None) == {}


def test_la_clave_de_un_criterio_no_depende_del_orden() -> None:
    """Dos lotes con el mismo criterio: al releer la ficha pueden venir cambiados de sitio."""
    lotes = [_criterio("Plan de trabajo", "judgement", peso) for peso in (20, 10)]
    otro = _criterio("Calidad", "judgement", 5)

    def por_clave(*criterios: WeightedCriterion) -> dict[str, float | None]:
        estructura = criterios_de_juicio(TenderFactSheet(award_criteria=list(criterios)))
        return {clave: c.weight_pct for clave, c in estructura.items()}

    assert por_clave(*lotes, otro) == por_clave(otro, *reversed(lotes))
    # Con el nombre sin repetir, cambiar de peso no es cambiar de apartado.
    assert por_clave(lotes[0]).keys() == por_clave(lotes[1]).keys()
