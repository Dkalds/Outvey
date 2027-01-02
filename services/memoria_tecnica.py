"""El borrador de la memoria técnica de una oportunidad (CU-66, ADR-057).

Un apartado por criterio de juicio de valor de la ficha. El texto lo redacta la cola
(:func:`redactar_siguiente`) con el pliego y nada más; lo propio de la organización se
pone al lado, como extracto literal de sus documentos, y lo incorpora una persona. Por
eso ningún documento de la organización sale hacia el proveedor del modelo (ADR-040 §C).

Lo que escribe la IA y lo que escribe una persona se guardan aparte: regenerar un
apartado nunca pisa lo editado. Nada de esto se envía a ningún sitio.
"""

from __future__ import annotations

import contextvars
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from db.repositories import pursuit_memoria
from db.repositories.pursuit_attachments import PursuitAttachmentsRepository
from db.repositories.pursuit_memoria import ApartadoRow, EstadoApartado
from db.repositories.pursuits import PursuitRepository
from observability.logging import get_logger
from services.memoria_organizacion import MAX_CITAS, CitaOrganizacion, politica_indexado
from services.organizations import alcance_resuelto
from services.pursuits_reglas import (
    PursuitConflictError,
    PursuitNotFoundError,
    PursuitValidationError,
)
from services.rag.borrador_memoria import (
    AvisoBorrador,
    Borrador,
    FuentePliego,
    RespuestaVacia,
    SinTextoDelPliego,
    criterios_de_juicio,
    redactar,
)
from services.rag.limite_paginas import LimitePaginas, limite_de_paginas
from services.rag.memoria_docx import TextoApartado
from shared.tenant_context import tenant_scope
from shared.tender_facts import WeightedCriterion
from shared.texto import sin_tildes

log = get_logger(__name__)

_pursuits = PursuitRepository()
_adjuntos = PursuitAttachmentsRepository()

_SIN_FICHA: Final = (
    "Falta la ficha del pliego: de ella salen los apartados de la memoria. Extráela primero."
)
_SIN_CRITERIOS: Final = (
    "La ficha de este pliego no trae criterios de juicio de valor, así que no hay apartados que "
    "redactar. Si el pliego pide una memoria, su estructura hay que leerla en él."
)
_FALLO: Final = "No se pudo redactar este apartado. Vuelve a pedirlo en unos minutos."
_CRITERIO_RETIRADO: Final = "El pliego ya no trae este criterio. Vuelve a pedir el borrador."
_MAX_TEXTO: Final = 60_000
_HUECO = re.compile(r"\[Completar: ([^\]]+)\]")
#: Consultas a los documentos propios por apartado: el criterio y sus primeros huecos.
_MAX_CONSULTAS: Final = 4


class ApartadoMemoria(BaseModel):
    """Un apartado: lo que pide el pliego, el borrador de la IA y lo corregido."""

    model_config = ConfigDict(extra="forbid")

    id: int
    criterio: str
    #: Lo que dice la ficha del criterio, solo si otro lote lo repite y así se distinguen.
    descripcion: str | None = None
    #: El de la ficha de hoy, no el de cuando se pidió.
    peso_pct: float | None = None
    #: ``None`` si el pliego no dice cuántas páginas, o da dos cifras.
    limite: LimitePaginas | None = None
    #: ``False``: el pliego ya no trae este criterio; se guarda porque alguien lo editó.
    vigente: bool = True
    estado: EstadoApartado
    #: Por qué está en error o por qué se paró antes de redactarlo.
    motivo: str | None = None
    #: El borrador de la IA, tal cual quedó tras la comprobación.
    texto_ia: str | None = None
    generado_at: datetime | None = None
    avisos: list[AvisoBorrador] = Field(default_factory=list)
    fuentes: list[FuentePliego] = Field(default_factory=list)
    #: Lo que escribió una persona; si lo hay, es lo que va al Word.
    texto_editado: str | None = None
    #: Los ``avisos`` que siguen valiendo para lo corregido: la frase avisada sigue ahí.
    avisos_en_editado: list[AvisoBorrador] = Field(default_factory=list)
    editado_at: datetime | None = None
    version: int
    #: Extractos literales de los documentos que la organización marcó consultables.
    documentos_propios: list[CitaOrganizacion] = Field(default_factory=list)


class MemoriaTecnica(BaseModel):
    """El borrador entero y en qué punto está."""

    model_config = ConfigDict(extra="forbid")

    pursuit_id: int
    licitacion_id: str
    apartados: list[ApartadoMemoria] = Field(default_factory=list)
    #: Hay un trabajo redactando ahora mismo.
    en_marcha: bool = False
    #: Por qué no hay apartados que redactar; ``None`` si los hay.
    sin_estructura: str | None = None
    #: Los criterios de la ficha ya no son los de este borrador.
    pliego_cambiado: bool = False
    #: No se pudieron consultar los documentos propios: la ausencia no dice nada.
    documentos_propios_fallidos: bool = False
    #: La organización puede permitir que se citen sus adjuntos y no lo ha hecho con ninguno.
    sin_documentos_propios: bool = False


class PedirMemoria(BaseModel):
    """Qué se redacta: lo que falte o, con ``apartado_id``, ese apartado otra vez."""

    model_config = ConfigDict(extra="forbid")

    apartado_id: int | None = Field(default=None, ge=1)


class EditarApartado(BaseModel):
    """El texto corregido; ``null`` descarta la edición y deja el borrador de la IA."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    #: Postgres no admite el NUL.
    texto: str | None = Field(min_length=1, max_length=_MAX_TEXTO, pattern=r"^[^\x00]*$")
    #: La ``version`` que se estaba viendo: si otra persona lo cambió antes, 409.
    expected_version: int = Field(ge=1)


# ── Lectura ─────────────────────────────────────────────────────────────────


def _licitacion_de(organization_id: int, pursuit_id: int) -> str:
    fila = _pursuits.get(organization_id, pursuit_id)
    if fila is None:
        raise PursuitNotFoundError("La oportunidad no existe en esta organización.")
    return str(fila["licitacion_id"])


def _criterios(licitacion_id: str) -> tuple[dict[str, WeightedCriterion], str | None]:
    """Los criterios que son apartado y, si no hay ninguno, por qué.

    shortcut: los de todos los lotes, aunque la oportunidad sea de uno. La ficha no dice de
    qué lote es cada criterio: quedarse con los suyos cuando lo diga.
    """
    from services.rag.fact_sheet import get_fact_sheet

    ficha = get_fact_sheet(licitacion_id)
    if ficha is None or ficha.facts is None:
        return {}, _SIN_FICHA
    criterios = criterios_de_juicio(ficha.facts)
    return criterios, None if criterios else _SIN_CRITERIOS


def _en_marcha(pursuit_id: int) -> bool:
    from services.jobs import TIPO_BORRADOR_MEMORIA, job_activo

    return job_activo(TIPO_BORRADOR_MEMORIA, campo="pursuit_id", valor=str(pursuit_id)) is not None


def _documentos_propios(
    organization_id: int, filas: Sequence[ApartadoRow]
) -> dict[int, list[CitaOrganizacion]]:
    """Por apartado, los extractos que responden a su criterio y a sus huecos."""
    from services.memoria_organizacion import citas

    consultas: list[tuple[int, str]] = []
    for fila in filas:
        huecos = _HUECO.findall(fila["texto_editado"] or fila["texto_ia"] or "")
        propias = dict.fromkeys([fila["criterio"], *(h for h in huecos if len(h.split()) > 1)])
        consultas += [(fila["id"], consulta) for consulta in list(propias)[:_MAX_CONSULTAS]]
    salida: dict[int, list[CitaOrganizacion]] = {}
    encontradas = citas(organization_id, [consulta for _, consulta in consultas])
    for (apartado_id, _), halladas in zip(consultas, encontradas, strict=True):
        suyas = salida.setdefault(apartado_id, [])
        suyas += [c for c in halladas if c not in suyas]
    return {apartado_id: suyas[:MAX_CITAS] for apartado_id, suyas in salida.items()}


def _palabras(texto: str) -> str:
    return " ".join(re.findall(r"\w+", sin_tildes(texto).casefold()))


def _siguen(avisos: Sequence[AvisoBorrador], editado: str) -> list[AvisoBorrador]:
    """Los avisos cuya frase sigue en ``editado``, con otra puntuación o el hueco ya relleno.

    shortcut: los del último borrador de la IA. Si se redacta otra vez después de corregir,
    los del anterior ya no están: guardarlos con lo corregido si se echan en falta.
    """
    dicho = f" {_palabras(editado)}"

    def sigue(aviso: AvisoBorrador) -> bool:
        desde = 0
        for parte in filter(None, map(_palabras, _HUECO.split(aviso.texto)[::2])):
            desde = dicho.find(f" {parte}", desde)
            if desde < 0:
                return False
            desde += len(parte)
        return desde > 0

    # Los de otro motivo son de algo que se quitó del borrador.
    en_el_texto = ("compromiso", "precio", "cita", "sin_cita")
    return [aviso for aviso in avisos if aviso.motivo in en_el_texto and sigue(aviso)]


def _apartado(
    fila: ApartadoRow,
    criterios: Mapping[str, WeightedCriterion],
    propias: Mapping[int, list[CitaOrganizacion]],
) -> ApartadoMemoria:
    criterio = criterios.get(fila["clave"])
    dicen = [c.description for c in criterios.values() if criterio and c.name == criterio.name]
    suya = criterio.description if criterio and len(dicen) > 1 else None
    avisos = [AvisoBorrador.model_validate(a) for a in fila["avisos"]]
    return ApartadoMemoria(
        id=fila["id"],
        criterio=fila["criterio"],
        descripcion=suya if dicen.count(suya or "") == 1 else None,
        peso_pct=criterio.weight_pct if criterio else None,
        limite=None if fila["limite"] is None else LimitePaginas.model_validate(fila["limite"]),
        vigente=fila["vigente"],
        estado=fila["estado"],
        motivo=fila["motivo"],
        texto_ia=fila["texto_ia"],
        generado_at=fila["generado_at"],
        avisos=avisos,
        fuentes=[FuentePliego.model_validate(f) for f in fila["fuentes"]],
        texto_editado=fila["texto_editado"],
        avisos_en_editado=_siguen(avisos, fila["texto_editado"] or ""),
        editado_at=fila["editado_at"],
        version=fila["version"],
        documentos_propios=propias.get(fila["id"], []),
    )


def _leer(organization_id: int, pursuit_id: int, *, para_word: bool = False) -> MemoriaTecnica:
    """El borrador dentro de un ámbito ya abierto."""
    licitacion_id = _licitacion_de(organization_id, pursuit_id)
    filas = pursuit_memoria.listar(organization_id, pursuit_id)
    criterios, sin_estructura = _criterios(licitacion_id)
    en_marcha = _en_marcha(pursuit_id)
    propias: dict[int, list[CitaOrganizacion]] = {}
    fallidos = sin_propios = False
    # Mientras se redacta la pantalla pregunta cada pocos segundos: se buscan al acabar. El
    # Word se pide una vez, y sin ellos parecería que no los hay.
    con_texto = [f for f in filas if f["texto_ia"] or f["texto_editado"]]
    if con_texto and (para_word or not en_marcha):
        try:
            propias = _documentos_propios(organization_id, con_texto)
            sin_propios = politica_indexado().disponible and not _adjuntos.contar_indexables(
                organization_id
            )
        except Exception:
            log.warning("memoria_documentos_propios_fallidos", exc_info=True)
            fallidos = True
    return MemoriaTecnica(
        pursuit_id=pursuit_id,
        licitacion_id=licitacion_id,
        apartados=[_apartado(fila, criterios, propias) for fila in filas],
        en_marcha=en_marcha,
        sin_estructura=sin_estructura,
        pliego_cambiado=bool(filas)
        and {f["clave"] for f in filas if f["vigente"]} != set(criterios),
        documentos_propios_fallidos=fallidos,
        sin_documentos_propios=sin_propios,
    )


def leer_memoria(
    user_id: int, pursuit_id: int, *, organization_id: int | None = None
) -> MemoriaTecnica:
    """El borrador como está. No llama al modelo."""
    with alcance_resuelto(user_id, organization_id) as (org, _):
        return _leer(org, pursuit_id)


# ── Pedir ───────────────────────────────────────────────────────────────────


def pedir_borrador(
    user_id: int,
    pursuit_id: int,
    *,
    apartado_id: int | None = None,
    organization_id: int | None = None,
) -> MemoriaTecnica:
    """Deja en la cola lo que falta por redactar, o un apartado que se quiere rehacer.

    Cada apartado guarda quién lo pidió: su gasto va a su nombre aunque lo redacte el
    trabajo que lanzó otra persona. El presupuesto se mira ya, para decirlo a quien lo pide
    y no al sondear; el trabajo lo vuelve a mirar en cada apartado.
    """
    from llm.budget import get_budget_guard
    from services.jobs import TIPO_BORRADOR_MEMORIA, CuotaDeJobsExcedida, enqueue

    with alcance_resuelto(user_id, organization_id, write=True) as (org, _):
        licitacion_id = _licitacion_de(org, pursuit_id)
        criterios, sin_estructura = _criterios(licitacion_id)
        if sin_estructura is not None:
            raise PursuitValidationError(sin_estructura)
        get_budget_guard().check(str(user_id), str(org))
        if apartado_id is None:
            estructura = {clave: c.name for clave, c in criterios.items()}
            pursuit_memoria.encargar(org, pursuit_id, estructura, user_id=user_id)
        elif not pursuit_memoria.volver_a_pedir(org, pursuit_id, apartado_id, user_id=user_id):
            raise PursuitNotFoundError("Ese apartado no existe en esta memoria.")
        hay_trabajo = pursuit_memoria.siguiente_en_cola(org, pursuit_id) is not None
    # La cola no es dato de la organización: fuera de su ámbito.
    if hay_trabajo:
        try:
            enqueue(TIPO_BORRADOR_MEMORIA, {"pursuit_id": pursuit_id}, organization_id=org)
        except CuotaDeJobsExcedida as exc:
            # El trabajo en marcha de esta memoria sigue con lo que quede. Sin ninguno que lo
            # redacte, no puede quedar como si esperara turno.
            if not _en_marcha(pursuit_id):
                with tenant_scope(org):
                    pursuit_memoria.parar(org, pursuit_id, user_id, str(exc))
                raise
    with tenant_scope(org):
        return _leer(org, pursuit_id)


def editar_apartado(
    user_id: int,
    pursuit_id: int,
    apartado_id: int,
    cambios: EditarApartado,
    *,
    organization_id: int | None = None,
) -> MemoriaTecnica:
    """Guarda lo corregido a mano, o lo descarta. El borrador de la IA no se toca."""
    with alcance_resuelto(user_id, organization_id, write=True) as (org, _):
        _licitacion_de(org, pursuit_id)
        hecho = pursuit_memoria.editar(
            org, pursuit_id, apartado_id, texto=cambios.texto, version=cambios.expected_version
        )
        if hecho is None:
            raise PursuitNotFoundError("Ese apartado no existe en esta memoria.")
        if not hecho:
            raise PursuitConflictError(
                "Otra persona cambió este apartado mientras lo editabas. Mira su texto antes de "
                "guardar el tuyo."
            )
        return _leer(org, pursuit_id)


# ── El trabajo de la cola ───────────────────────────────────────────────────


def _limite(licitacion_id: str, criterio: str) -> dict[str, object] | None:
    from db.repositories.documentos import DocumentosRepository
    from services.dedupe import expediente_del_pliego

    paginas = DocumentosRepository().list_pages_by_licitacion(expediente_del_pliego(licitacion_id))
    limite = limite_de_paginas(criterio, paginas)
    return limite.model_dump() if limite else None


def redactar_siguiente(organization_id: int, pursuit_id: int) -> bool:
    """Redacta el primer apartado en cola y dice si quedan más.

    Uno y no todos: con un solo consumidor, doce apartados seguidos tendrían parada la cola
    de las demás organizaciones. Sin presupuesto, sale de la cola lo de quien lo pidió, con
    el porqué. Cualquier otro fallo es de ese apartado. No lanza por ninguno de los dos.

    shortcut: no reserva el apartado, así que se puede redactar (y pagar) dos veces: con
    varios consumidores, o si un despliegue corta el trabajo y se repite desde el principio.
    Reservarlo si se sube de un consumidor.
    """
    from llm.budget import LLMBudgetExceeded, bind_budget_org, bind_budget_subject
    from llm.client import DEFAULT_MODEL
    from services.modelos_llm import modelo_para

    with tenant_scope(organization_id):
        licitacion_id = _licitacion_de(organization_id, pursuit_id)
        fila = pursuit_memoria.siguiente_en_cola(organization_id, pursuit_id)
    if fila is None:
        return False
    borrador: Borrador | None = None
    limite: dict[str, object] | None = None
    motivo, sin_ia = _CRITERIO_RETIRADO, False
    modelo = modelo_para("fichas", DEFAULT_MODEL)
    if criterio := _criterios(licitacion_id)[0].get(fila["clave"]):
        # El gasto, a nombre de quien lo pidió. En una copia del contexto: el worker reutiliza
        # el hilo y este sujeto no puede quedarse puesto para el trabajo siguiente.
        a_cargo, quien = contextvars.copy_context(), fila["pedido_por"]
        a_cargo.run(bind_budget_subject, None if quien is None else str(quien))
        a_cargo.run(bind_budget_org, str(organization_id))
        try:
            # Antes que el modelo: si falla, que no sea con el borrador ya pagado.
            limite = _limite(licitacion_id, criterio.name)
            borrador = a_cargo.run(redactar, licitacion_id, criterio, modelo=modelo)
        except LLMBudgetExceeded as exc:
            motivo, sin_ia = exc.para_personas, True
        except (SinTextoDelPliego, RespuestaVacia) as exc:
            motivo = str(exc)
        except Exception as exc:
            log.warning(
                "memoria_apartado_fallido",
                pursuit_id=pursuit_id,
                apartado_id=fila["id"],
                error=type(exc).__name__,
            )
            motivo = _FALLO
    with tenant_scope(organization_id):
        if borrador is not None:
            pursuit_memoria.guardar_borrador(
                organization_id,
                fila["id"],
                texto=borrador.texto,
                avisos=[a.model_dump() for a in borrador.avisos],
                fuentes=[f.model_dump() for f in borrador.fuentes],
                limite=limite,
                modelo=modelo,
            )
        elif sin_ia:
            pursuit_memoria.parar(organization_id, pursuit_id, fila["pedido_por"], motivo)
        else:
            pursuit_memoria.marcar_error(organization_id, fila["id"], motivo)
        return pursuit_memoria.siguiente_en_cola(organization_id, pursuit_id) is not None


# ── El Word ─────────────────────────────────────────────────────────────────

_QUE_PASO: Final[dict[str, str]] = {
    "empresa": "Quitado, hablaba de tu empresa sin fuente",
    "cifra": "Quitada, cifra que no está en la página citada",
    "nombre": "Quitado, nombre que no sale en el pliego",
    "enlace": "Quitada, una dirección web o un correo",
    "compromiso": "Compromete a algo que tu empresa no ha decidido: confírmalo o quítalo",
    "cita": "Citaba una página que no existe",
    "sin_cita": "Habla del pliego sin decir dónde",
    "precio": "Habla de precio: comprueba que puede ir en este sobre",
}


def _para_word(apartado: ApartadoMemoria) -> TextoApartado:
    texto = apartado.texto_editado or apartado.texto_ia or ""
    cabecera = [apartado.descripcion] if apartado.descripcion else []
    if limite := apartado.limite:
        ambito = "este apartado" if limite.del_apartado else "toda la memoria"
        cabecera.append(f"Máximo para {ambito}: {limite.cantidad} {limite.unidad}. «{limite.cita}»")
    if not apartado.vigente:
        cabecera.append("El pliego ya no trae este criterio.")
    notas: list[str] = []
    avisos = apartado.avisos_en_editado if apartado.texto_editado else apartado.avisos
    if apartado.texto_editado:
        cabecera.append(
            "Borrador de la IA, corregido por tu equipo."
            if apartado.texto_ia
            else "Texto de tu equipo."
        )
    elif apartado.texto_ia:
        cabecera.append("Borrador de la IA, sin corregir.")
        fuentes = dict.fromkeys(
            f"{f.filename or f'documento {f.documento_id}'}"
            + ("" if f.page_number is None else f" p. {f.page_number}")
            for f in apartado.fuentes
        )
        if fuentes:
            notas.append(f"Fuentes del borrador: {'; '.join(fuentes)}.")
    else:
        cabecera.append("Sin redactar.")
    notas += [f"{_QUE_PASO[a.motivo]}: «{a.texto}»" for a in avisos]
    return TextoApartado(cabecera, [p for p in texto.splitlines() if p.strip()], notas)


def memoria_en_word(
    user_id: int, pursuit_id: int, *, organization_id: int | None = None
) -> bytes | None:
    """El ``.docx`` con lo redactado, o ``None`` si no hay nada escrito.

    Es el mismo documento que la plantilla del guion: si el guion ya está generado, sus
    puntos acompañan a cada apartado. No llama al modelo.
    """
    from db.repositories.licitaciones import LicitacionRepository
    from services.rag.guion_oferta import (
        GuionCriterio,
        GuionOferta,
        PuntoGuion,
        guion_para_descargar,
    )
    from services.rag.memoria_docx import componer_memoria

    with alcance_resuelto(user_id, organization_id) as (org, _):
        memoria = _leer(org, pursuit_id, para_word=True)
    if not any(a.texto_editado or a.texto_ia for a in memoria.apartados):
        return None
    descarga = guion_para_descargar(memoria.licitacion_id)
    guion, nombres = descarga if descarga else (None, {})
    del_guion = guion.criterios if guion else []

    def puntos(apartado: ApartadoMemoria) -> list[PuntoGuion]:
        """Los de su criterio; ninguno si dos lotes lo repiten con el mismo peso."""
        suyo = (apartado.criterio, apartado.peso_pct)
        iguales = [c.puntos for c in del_guion if (c.criterio, c.peso_pct) == suyo]
        return iguales[0] if len(iguales) == 1 else []

    filas = LicitacionRepository().get_by_ids([memoria.licitacion_id])
    return componer_memoria(
        GuionOferta(
            licitacion_id=memoria.licitacion_id,
            criterios=[
                GuionCriterio(
                    criterio=a.criterio,
                    peso_pct=a.peso_pct,
                    puntos=puntos(a),
                    citas_organizacion=a.documentos_propios,
                )
                for a in memoria.apartados
            ],
            citas_organizacion_fallidas=memoria.documentos_propios_fallidos,
        ),
        nombres,
        titulo=filas[0]["titulo"] if filas else None,
        textos=[_para_word(a) for a in memoria.apartados],
    )
