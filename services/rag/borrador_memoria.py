"""El primer borrador de un apartado de la memoria técnica, comprobado (ADR-057).

El guion (``guion_oferta``) sigue siendo un esquema de puntos. Esto es otra cosa: texto
redactado, que se enseña siempre como borrador de la IA y que pasa por aquí antes de
guardarse. El modelo solo ve el pliego, así que **nada de lo que diga de la empresa puede
tener fuente**: :func:`verificar` quita lo que reconoce y deja un hueco «[Completar: …]».
Lo mismo con una cifra que no esté en la página citada o un nombre que el pliego no traiga.

Son reglas de texto, no comprensión: algo puede pasar, y por eso se pide revisarlo entero.
Lo quitado queda en ``avisos`` para que quien corrige sepa qué decía.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
import time
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal, TypedDict

from pydantic import BaseModel, ConfigDict

from services.docx_minimo import hueco
from services.rag.citas import extraer_marcadores
from services.rag.valor_en_cita import cifras_sin_respaldo
from shared.tender_facts import TenderFactSheet, WeightedCriterion
from shared.texto import sin_controles, sin_tildes

MotivoAviso = Literal[
    "empresa", "cifra", "nombre", "enlace", "compromiso", "cita", "sin_cita", "precio"
]


class AvisoBorrador(BaseModel):
    """Algo que la comprobación quitó del borrador o que hay que mirar."""

    model_config = ConfigDict(extra="forbid")

    motivo: MotivoAviso
    texto: str


class FuentePliego(BaseModel):
    """La página del pliego en la que se apoya una frase del borrador."""

    model_config = ConfigDict(extra="forbid")

    documento_id: int
    page_number: int | None = None
    filename: str | None = None
    #: La primera frase del borrador que la cita.
    afirmacion: str


@dataclass(frozen=True)
class Borrador:
    texto: str
    avisos: list[AvisoBorrador]
    fuentes: list[FuentePliego]


# ── La estructura sale de la ficha ──────────────────────────────────────────


def _plegado(texto: str) -> str:
    return " ".join(sin_tildes(texto).casefold().split())


def criterios_de_juicio(facts: TenderFactSheet | None) -> dict[str, WeightedCriterion]:
    """Los criterios de juicio de valor de la ficha, cada uno con su clave estable.

    La clave es el nombre. Si dos lotes lo repiten, también lo que los distingue, y nunca el
    orden: al releer la ficha, el texto corregido de un lote acabaría en el otro.
    """
    suyos = [c for c in (facts.award_criteria if facts else []) if c.criterion_type == "judgement"]
    veces = Counter(_plegado(c.name) for c in suyos)
    salida: dict[str, WeightedCriterion] = {}
    for criterio in suyos:
        identidad = _plegado(criterio.name)
        if veces[identidad] > 1:
            citas = sorted((e.documento_id, e.page_number, e.quote) for e in criterio.evidence)
            identidad = repr((identidad, criterio.description, criterio.weight_pct, citas))
        salida[hashlib.sha256(identidad.encode()).hexdigest()[:16]] = criterio
    return salida


# ── La comprobación ─────────────────────────────────────────────────────────

_MARCADOR = re.compile(r"\s*\[doc:[^\]]*\]", re.IGNORECASE)
_HUECO = re.compile(r"\[Completa[r]?:([^\]]*)\]", re.IGNORECASE)
_TRAS_EL_PUNTO = re.compile(r"([.!?])\s*((?:\[doc:[^\]]*\]\s*)+)")
_FIN_DE_FRASE = re.compile(r"(?<=[.!?])\s+(?=[^\W\d_a-záéíóúüñ]|[¿¡«\"\[])")
_FORMATO = re.compile(r"^\s*(?:#+|[-*•]|\d{1,2}[.)])\s+|\*\*|__|`")

#: Una dirección solo puede llevar a quien la escondió en el pliego: el modelo no tiene otras.
_ENLACE = re.compile(
    r"(?:[Hh][Tt]{2}[Pp][Ss]?://|[Ww]{3}\.)[^\s\[\]<>«»\"]*[^\s\[\]<>«»\".,;:)]"
    r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
    r"|\b(?:[\w-]+\.)+(?:com|es|org|eu|cat|info)\b(?:/[^\s\[\]<>«»\".,;:)]*)?"
)

# Qué es una afirmación sobre la empresa no lo decide una lista de verbos, sino tres cosas:
# quién habla (nosotros, la empresa, el equipo), en qué tiempo y de qué. Lo que ya se es, se
# tiene o se ha hecho va al hueco; cómo se hará el trabajo, no. Todo sobre ``_preparada``, que
# deja _MANANA detrás de cada futuro, «debe» y «exige»: ahí acaba lo que ya se tiene.
_MANANA: Final = "\u241e"
_AQUI_UN_HUECO: Final = "\u241f"
_EXIGE = (
    r"(?:deb(?:en?|era|eran|eria|erian)|han? de|exig\w+|exij\w+|requier\w+|requerid\w+|pide"
    r"|solicitan?|valoran?|valorar\w*|obliga\w*)\b"
)
_LO_QUE_VIENE = re.compile(
    rf"\b(?:\w+r(?:án?|é)|deberían?|tienen? que|pued[ea]n?|valorarán?|{_EXIGE})(?!\w)",
    re.IGNORECASE,
)
#: «Máximos», «próximos»: acaban como un verbo en primera persona y no lo son.
_ESDRUJULA = re.compile(r"\b\w*[áéíóú]\w*mos\b", re.IGNORECASE)
#: «Contábamos», «teníamos», pero no «podríamos». Como la tilde del futuro, se pierde al plegar.
_IMPERFECTO = re.compile(r"\b\w+(?:ába|(?<!r)ía)mos\b", re.IGNORECASE)
#: «Como exige el pliego, …» no dice quién lo cumple. «Como exige el pliego contamos…» ya es otra.
_INCISO = re.compile(
    r"(?:^|,)\s*(?:(?:tal (?:y )?)?como|segun|(?:de acuerdo con|conforme a) lo que)(?: \w+){0,2}? "
    rf"{_EXIGE}(?:(?!\b(?:certific|partner|nuestr|iso\b|ens\b|\w+mos\b))[^,])*(?:,|$)"
)
_PROPUESTO = (
    r"(?:previst|disenad|plantead|definid|estructurad|organizad|analizad|estudiad|considerad"
    r"|tenid|incluid|detallad|identificad|revisad|dimensionad|preparad|optad|elegid|leid"
    r"|dividid|repartid|agrupad|ordenad|priorizad|alinead"
    r"|(?:establecid|fijad)o (?:el|un) (?:calendario|cronograma|plan|orden)\b)"
)
_OTRAS_ENTIDADES = (
    r"(?:otr|vari|numeros|divers|distint|multipl)\w* (?:administracion|organism|ayuntamiento"
    r"|entidad|empresa|ministeri|institucion|universidad|hospital|proyecto)\w*"
)
#: De lo que se presume: solo lo sabe quien conoce a la empresa.
_MERITO = (
    r"\b(?:homologa\w+|acreditad[oa]s?|especiali[sz]\w+|cualificad\w+|expert[oa]s?"
    r"|multidisciplinar\w*|pioner\w+|trayectoria|decadas?|clientes"
    r"|experiencia(?! (?:de (?:l[oa]s? )?(?:usuari|ciudadan)|fluida|digital))"
    r"|lider(?:es)? (?:en|del? (?:sector|mercado))|desde hace|desde (?:19|20)\d\d"
    r"|anos de (?:experiencia|servicio|actividad|historia|trabajo)"
    r"|(?:hace|varios|muchos|mas de) (?:\w+ ){0,2}anos"
    r"|(?:equipo|medios|personal|recursos|centro|oficina|infraestructura)s? propi[oa]s?"
    r"|(?:proyecto|contrato|trabajo|servicio)s? (?:similar|anterior|previ|equivalent)\w*"
    rf"|{_OTRAS_ENTIDADES})\b"
)
# Lo que se acredita (una norma, un certificado) pasa solo si la frase entera tiene una de estas
# formas: se pide, se seguirá o se emitirá. Lo demás es presumir de ello, y en la duda también.
_LA_NORMA: Final = "\u241d"
#: Más allá no se mira la forma: acotaría mal el tiempo, y una frase así no se lee.
_FRASE_LARGA: Final = 400
_NORMA = r"\b(?:esquema nacional de seguridad|iso|ens|itil|cmmi|prince2|pmp)\b(?: \(ens\))?"
_NUMERO = r"(?:[ /-]?(?:iec|\d[\d:-]*)\b)*"
_DET = r"(?:(?:el|la|l[oa]s|una?|sus?|cada|tod[oa]s?|dich[oa]s?) )"
_NORMAS = rf"{_NORMA}{_NUMERO}(?:(?:,| [ye]) {_DET}?(?:certific\w+ )?{_NORMA}{_NUMERO})*"
_ACREDITA = re.compile(
    r"\bcertific\w+\b(?! (?:digital|electronic|ssl|tls|mensual|de (?:firma|asistencia|formacion)"
    r"|del? (?:l[oa]s )?(?:obra|servidor|dominio|portal|sede)))"
    rf"(?:(?: (?:en|de|la|del|segun))* {_NORMAS})?|\bpartners?\b|{_NORMAS}"
)
_PIDE = rf"\b(?:(?:exig|requi?er|p[ie]d|solicit|valor)(?:[ea]|[ai]ra)|obliga)n?\b{_MANANA}?"
_DEBE = rf"\b(?:deb(?:en?|er[ai]\w*)|han? de|tendran?{_MANANA} que|tienen? que){_MANANA}?"
_TENER = (
    r"(?:tener|disponer|contar|acreditar|aportar|presentar|mantener|poseer|cumplir|estar)(?:se)?\b"
)
#: Con esto empieza otra oración, o ya no habla solo el pliego.
_OTRA = r"\b(?:ya|[ye]|que|por|pues|porque|como|con|nuestr\w+|\w+[aei]mos)\b"
_SIN_QUE = r"(?:(?!\b(?:ya|que|nuestr\w+)\b)[^;:])*"
_ABRE = r"\W*(?:(?:al?|con|del?|en|para|por|segun|ademas|asimismo|tambien)\b[^,;:]*, )?"
_COSA = (
    rf"(?!{_OTRA}|(?:vig\w+|empresa|compania|firma)\b)\w+"
    r"(?: (?:medi[oa]|alt[oa]|baj[oa]|basic[oa]|web|\w+(?:al(?:es)?|ari[oa]s?|[ai]bles?|ic[oa]s))\b)?"
)
#: «En categoría media», «para proteger los datos»: lo único que puede ir detrás de la norma.
#: Atómico (``?>``): «de dar la alta» tiene dos lecturas, y repetido serían 2 elevado a n.
_DETALLE = (
    r"(?> (?:al?|ante|como(?! l[ao])|con|del?|desde|durante|en|entre|hasta|para|por|segun|sin"
    rf"|sobre) {_DET}*(?:\w+[aei]r(?:se)? {_DET}*)?{_COSA})"
)
_SE_PIDE = re.compile(
    rf"{_ABRE}(?:(?:(?!{_OTRA})[^,;:])*?"
    rf"(?:{_PIDE}(?: al? {_DET}?\w+)?(?: que\b(?:(?:(?!{_OTRA})[^,;:])* cuenten? con\b)?)?"
    rf"|{_DEBE} {_TENER}(?: con\b)?)"
    rf"(?:(?!{_OTRA})[^,;:])*(?: [ye] (?:{_TENER} )?{_DET}*)?{_LA_NORMA}"
    rf"|{_DET}*{_LA_NORMA}(?:{_DETALLE})* (?:se {_PIDE}|{_DEBE} {_TENER}))(?:{_DETALLE})*\W*"
)
_SEGUIR = r"(?:cumplir|aplicar|seguir|adoptar|respetar|ajustar|adaptar|adecuar)"
_SERA = rf"\b(?!deb)\w+(?:remos\b|ran?{_MANANA})"
_SEGUN = r"(?:segun|conforme al?|de acuerdo con|siguiendo)"
_MEDIDAS = (
    rf"{_DET}*(?:medidas|controles|requisitos|categorias|niveles|principios|procedimientos"
    r"|cumplimiento|(?:buenas )?practicas|recomendaciones) del? (?:la )?"
)
_SIGUE = rf"(?:{_MEDIDAS}|{_DET}*){_LA_NORMA}"
#: «Aplicaremos las medidas del ENS», «según el ENS, cifraremos…», «las medidas del ENS se
#: aplicarán…»: seguir una norma no es tenerla. Con cita, o si dice que la pide el pliego.
_SE_SEGUIRA = re.compile(
    rf"(?:{_SIN_QUE}(?:\b(?:{_SEGUIR}|garantizar)(?:emos|an?{_MANANA})|{_DEBE} {_SEGUIR}(?:se)?"
    rf"|{_SERA}{_SIN_QUE}(?<![ai]d[oa])(?<![ai]d[oa]s) {_SEGUN})(?: con| al?)? {_SIGUE}"
    rf"|\W*(?:para {_SEGUIR}(?: con)?|{_SEGUN}) {_SIGUE}(?:{_DETALLE})*, {_SIN_QUE}{_SERA}{_SIN_QUE}"
    rf"|{_ABRE}{_MEDIDAS}{_LA_NORMA}(?:{_DETALLE})* se {_SEGUIR}an?{_MANANA})"
    rf"(?:,?{_DETALLE}| [ye] {_DET}+{_COSA}|(?P<pedida> que (?:se )?{_PIDE}(?: el \w+)?))*"
    rf"(?:,? [ye] (?:(?!{_OTRA})[^,;:])*?{_SERA}{_SIN_QUE})?\W*"
)
_SE_EMITIRA = re.compile(rf"\b(?:emiti|expedi|firma)r(?:emos|an?{_MANANA}) {_DET}*$")
_POSEE = (
    r"(?:cuentan?(?: ya)? con|disponen?(?: ya)? del?"
    r"|tienen?\b(?! en cuenta| que\b| previst| como\b| por\b)"
    r"|poseen?|ostentan?|acreditan?|acumulan?|suman?)\b"
)
#: «La empresa entregará un informe que tiene…»: ahí quien tiene es el informe.
_TIENE = (
    rf"(?<!\w que )\b(?:{_POSEE}|estan? (?:certificad|formad|compuest|integrad|acreditad|homologad"
    rf"|especializad|avalad)\w*|llevan? \w+ anos\b|han? (?!de\b|{_PROPUESTO})\w+(?:[dts]|ch)o\b)"
)
#: Un futuro es cómo se hará el trabajo, salvo el que promete medios con méritos.
_PONDRA = (
    r"\b(?:contar|dispondr|aportar|asignar|pondr|destinar|ofrecer|mantendr|incorporar|adscribir"
    rf"|tendr|estar)(?:emos|an?{_MANANA})[^.;]{{0,120}}?{_MERITO}"
)
_NOSOTROS = (
    r"\b(?!(?:t?ramos|\w*gramos|(?:ext|sup)remos|reclamos|tomos|racimos|primos|\w+remos)\b)"
    r"\w*[aeio]mos\b"
)
_NUESTRO = r"\bnuestr[oa]s?\b"
#: Lo nuestro que solo es una forma de hablar de la oferta.
_LO_PROPUESTO = (
    r"(?:\w+ )?(?:propuesta|plan|oferta|solucion|metodologia|metodo|enfoque|memoria|objetivo"
    r"|compromiso|informe|entregable|cronograma|calendario|proceso|modelo|planteamiento"
    r"|estrategia|procedimiento|protocolo)s?\b"
)
_EMPRESA = (
    r"(?<! a )(?<! de )(?<! por )(?<! con )(?<! para )\b(?:(?:la|nuestra) (?:empresa|compania"
    r"|firma|licitadora|entidad|sociedad|consultora|ute)|nuestra organizacion|el licitador)\b"
    r"(?! (?:contratante|adjudicadora|publica|local|municipal|titular|usuaria))"
)
_EQUIPO = (
    r"\b(?:(?:el|un) equipo|el personal|los (?:tecnicos|consultores|profesionales|perfiles))\b"
)
_GENTE = (
    r"(?:equipo|personal|tecnic\w+|consultor\w*|profesional\w*|perfil\w*|jef[ea]|coordinador\w*"
    r"|arquitect\w+|analistas?|ingenier\w+|especialistas?)\b"
)
_LO_NUESTRO = (
    rf"{_NUESTRO} (?:\w+ )?"
    rf"(?:{_GENTE}|equipos\b|plataformas?\b|sistemas?\b(?! de (?:trabajo|seguimiento)))"
)
#: Lo dice de sí misma: no lo exime ni la cita ni lo que pida el pliego.
_DE_SI_MISMA = re.compile(
    r"\b(?:contamos(?: ya)? con|disponemos(?: ya)? del?|poseemos|ostentamos|acreditamos|acumulamos|sumamos|fuimos"
    r"|hicimos|(?:obtuv|tuv|estuv)imos|(?:venimos|seguimos) \w+ndo"
    r"|tenemos\b(?! en cuenta| que\b| previst| como\b| por\b)|somos(?! conscientes)"
    r"|estamos\b(?! (?:\w+ndo|ante|a disposicion|de acuerdo|comprometid|convencid|segur))"
    rf"|llevamos(?! a cabo)|hemos (?!de\b|{_PROPUESTO})\w+"
    r"|nos (?:avalan?|respaldan?|acreditan?|distinguen?|han?))\b"
    rf"|{_NOSOTROS}[^.;{_MANANA}]*?{_MERITO}|\b(?:actualmente|en la actualidad|hoy|ya) {_NOSOTROS}"
    r"|\b(?:trabaj|colabor)amos (?:con|para) (?:\w+ ){1,3}?(?:fabricantes|administraciones"
    r"|organismos|empresas|ayuntamientos|ministerios|universidades|hospitales)\b"
    rf"|{_NUESTRO} (?:\w+ )?(?:experiencia|referencias?|plantilla|sedes?|oficinas?|centros?"
    r"|delegacion\w*|alianzas?|proyectos?|reconocimiento\w*|premios?|medios|instalacion\w*"
    r"|infraestructuras?|laboratorios?|herramientas?|clientes)\b"
    rf"|\b(?:gracias a|apoy\w+ en|respald\w+ (?:por|de)) {_NUESTRO}(?! {_LO_PROPUESTO})"
    # «Nuestro plan se dirige a diversas entidades» no presume; «probado en varios ministerios», sí.
    rf"|{_NUESTRO}(?! {_LO_PROPUESTO})[^.;{_MANANA}]*?{_MERITO}"
    rf"|{_NUESTRO}[^.;{_MANANA}]*?(?!(?<! en )(?<! por )\b{_OTRAS_ENTIDADES}){_MERITO}"
    rf"|{_NUESTRO}(?! {_LO_PROPUESTO})[^.;]{{0,60}}?{_TIENE}"
    # «Nuestros técnicos conocen…», «con nuestro equipo, que conoce…»: el verbo no es un futuro.
    # Detrás de uno («revisaremos nuestra plataforma cada mes») o de «con», no es el sujeto.
    rf"|{_LO_NUESTRO},? que (?:(?:se|nos|no) )*(?!van? a )\w+\b(?!{_MANANA})"
    rf"|(?:^|[.,;:]|\b[ye]\b)(?:(?!\w+remos\b)[^.,;:{_MANANA}])*?(?<!\bcon )(?<!\bde )(?<!\ba )"
    rf"(?<!\bpor )(?<!\bpara )(?<!\ben ){_LO_NUESTRO}"
    rf"(?!(?: de \w+(?: \w+)?)?(?:, (?:al?|con|de|durante|en|por|ademas|tambien)\b|\W*$))"
    rf",?(?:(?!\w+remos\b|\bvan? a\b)[^.,;{_MANANA}{_AQUI_UN_HUECO}])+(?=[.,;{_AQUI_UN_HUECO}]|$)"
    rf"|\b(?=\w+remos\b|nuestr)[^.;]{{0,60}}?{_PONDRA}"
)
#: En tercera persona pasa si lo rige la exigencia: «se valorará que la empresa tiene…».
_DE_LA_EMPRESA = re.compile(
    rf"{_EMPRESA}(?! (?:adjudicatari|(?:se )?(?:propon|plante|asum|garanti|aplic|entiend|organiz"
    rf"|coordin|entreg|defin|revis|registr|inform|asign|compromet)))[^.,;{_MANANA}{_AQUI_UN_HUECO}]+"
    rf"(?=[.,;{_AQUI_UN_HUECO}]|$)"
    rf"|{_EMPRESA}[^.;]{{0,80}}?{_TIENE}"
    rf"|{_EMPRESA}[^.;{_MANANA}]*?{_MERITO}"
    rf"|{_EMPRESA}(?! adjudicatari)[^.;]{{0,60}}?{_PONDRA}"
    rf"|\bse {_POSEE}(?! (?:un |el )?plazo)"
)
_PIDE_QUE = re.compile(rf"\b{_EXIGE}[^,;:]*\b(?:que|si)\b(?:(?! [ye] )[^,;:])*$")
#: Lo que quizá pide el pliego: pasa detrás de «exige», o con cita si es un futuro.
_QUIZA_PEDIDO = re.compile(
    rf"\b(?:el|la|los|las|un|una) {_GENTE}[^.;{_MANANA}]*?{_MERITO}"
    r"|\b(?:ampli|dilatad|larg|solid|extens)a experiencia\b|\banos de experiencia\b"
    r"|\bexperiencia (?:acumulada|adquirida|previa|contrastada|demostrada|probada|acreditada)\b"
    r"|\blider(?:es)? (?:en|del? (?:sector|mercado))\b|\bcon sede en\b"
    rf"|\bcomo (?:empresa|compania|entidad|proveedor\w*)\b[^.;,{_MANANA}]*?{_MERITO}"
)
#: Sin cita, tampoco esto.
_SIN_CITA_NO = re.compile(rf"{_EQUIPO}[^.;]{{0,60}}?{_TIENE}|{_PONDRA}")
_ANTES_LO_PIDE = re.compile(rf"\b{_EXIGE}[^,;:]*$")
_ANTES_UN_FUTURO = re.compile(rf"{_MANANA}[^,;:]*$")
_CON_QUIEN = re.compile(
    r"\b(?:[Tt]rabajamos|[Cc]olaboramos)\b[^.;]*?\b(?:con|para) (?:(?:el|la|los|las) )?[A-ZÁÉÍÓÚÑ]"
)
#: «Indra garantiza…», «Jira será…»: en castellano un sustantivo común llevaría artículo.
_NOMBRE_SUJETO = re.compile(
    r"^[«\"“(]*(?!(?:Est[eao]s?|Es[eao]s?|Ello|Tod[oa]s?|Cada|Quien|Nadie|Alguien|Nada|Así|También"
    r"|Además|Se|No|Nos|Aquí|Ahora|Luego|Después|Siempre|Nunca|Amb[oa]s|Algun[oa]s|Much[oa]s"
    r"|Otr[oa]s?|Un[oa]s?|Cualquiera|Primero|Segundo|Solo|Ya|Le|Les|Lo|Los|La|Las|\w+mente)\b)"
    r"([A-ZÁÉÍÓÚÑ][\w&.-]+)(?: [ye] [A-ZÁÉÍÓÚÑ][\w&.-]+)?\s+(?:(?:no|se|nos|les?|lo|la) )*(?:\w+rán?"
    r"|garantiza|cuenta|dispone|ofrece|aporta|posee|tiene|es|ha|propone|aplica|acredita|lleva"
    r"|trabaja|suma|permite|facilita|gestiona|cubre|integra|automatiza|incluye|proporciona"
    r"|centraliza|ejecuta|realiza|presta|asegura|soporta|registra)\b"
)
#: Palabras corrientes que empiezan frase en mayúscula delante de un nombre.
_ABRE_FRASE = re.compile(
    r"\w{1,3}|\w+mos|Para|Seg[úu]n|Desde|Entre|Sobre|Ante|Tras|Como|Cada|Est[aeo]s?|Dich[ao]s?"
    r"|Adem[áa]s|Tambi[ée]n|Cuando|Donde|Mediante|Durante|Tod[ao]s?|Nuestr[ao]s?|Amb[ao]s"
    r"|As[íi]|Hacia|Hasta|Sin|Bajo"
)
_TOKEN = re.compile(r"[^\W_][\w+#&/.-]*[^\W_]|[^\W_]")
_EN_A = re.compile(r"\b(\w{2,}?)([eo]?)/a\b")
_PRECIO = re.compile(
    r"\bprecio\w*|\boferta economica\b|\bimporte ofertado\b|\bbaja (?:economica|del)\b"
    r"|\bdescuentos?\b"
)
#: Lo que obliga a la empresa más allá del pliego. Se deja, avisado: puede ser suyo.
_COMPROMISO = re.compile(
    r"\bsin (?:\w+ )?(?:sobre)?(?:coste|cargo)s?\b|\bgrat(?:is|uit\w+)\b|\bbonific\w+|\bregal\w+"
    r"|\brenunci\w+|\bampli(?:amos|aremos)\b|\bse ampli(?:a|ara)\b|\bacept(?:amos|aremos)\b"
    r"|\b(?:reduc|asum|ced)(?:[ie]mos|[ie]remos)\b|\bnos compromet\w+|\ba nuestr[oa] (?:cargo|costa)\b"
)
#: «Tres niveles»: cuentan lo que propone el borrador, no un dato que haya que respaldar.
_PARTES = re.compile(r"\s+(?:niveles|fases|etapas|bloques|l[íi]neas|pasos|hitos|ejes|apartados)\b")
_DEL_PLIEGO = re.compile(r"\b(?:el|los|del|al) (?:ppt|pcap|pliegos?)\b|\bse exig\w+|\bel organo\b")
_QUE_FALTA: Final = (
    (r"certific|homolog|\biso\b|\bens\b", "certificación de tu empresa que responda a esto"),
    (
        r"experien|proyect|client|referenc|trayector|\banos\b|lider",
        "experiencia o proyectos de tu empresa que respondan a esto",
    ),
    (
        r"equipo|personal|tecnic|consultor|profesional|plantilla|perfil",
        "equipo que pones y su cualificación",
    ),
)
_CIFRA: Final = hueco("cifra")
_NOMBRE: Final = hueco("nombre")


def _lo_que_falta(texto: str) -> str:
    plano = _plegado(texto)
    otra = "medios de tu empresa que respondan a esto"
    return hueco(next((que for patron, que in _QUE_FALTA if re.search(patron, plano)), otra))


def _fuera_de_huecos(frase: str) -> str:
    return _HUECO.sub(" ", frase)


def _largas(texto: str) -> set[str]:
    """Las palabras con contenido, para ver si dos textos dicen lo mismo."""
    return set(re.findall(r"[^\W\d_]{5,}", _plegado(texto)))


def _preparada(frase: str) -> str:
    """La frase plegada, con una marca en cada hueco y detrás de cada futuro o exigencia."""
    frase = _IMPERFECTO.sub("hicimos", _HUECO.sub(_AQUI_UN_HUECO, frase))
    frase = _ESDRUJULA.sub("esos", frase)
    # Antes de plegar: sin la tilde, «contará» y «contara» son lo mismo.
    plano = _plegado(_LO_QUE_VIENE.sub(rf"\g<0>{_MANANA}", frase))
    return _INCISO.sub(" ", plano)


def _no_se_presume(plano: str, caso: re.Match[str], *, citada: bool) -> bool:
    """¿La norma o el certificado de ``caso`` se pide, se seguirá o se emitirá?"""
    if len(plano) > _FRASE_LARGA:
        return False
    frase = f"{plano[: caso.start()]}{_LA_NORMA}{plano[caso.end() :]}"
    if _SE_PIDE.fullmatch(frase):
        return True
    if caso[0].startswith(("certific", "partner")):
        emitida = _SE_EMITIRA.search(plano, 0, caso.start())
        return emitida is not None and not re.search(_NORMA, caso[0])
    seguida = _SE_SEGUIRA.fullmatch(frase)
    return seguida is not None and (citada or seguida["pedida"] is not None)


def _habla_de_la_empresa(frase: str, *, citada: bool) -> bool:
    """¿Afirma algo de la empresa que no sea «aquí falta este dato»?"""
    plano = _preparada(frase)
    pasa = _ANTES_UN_FUTURO if citada else _ANTES_LO_PIDE
    casos = [
        *(c for c in _ACREDITA.finditer(plano) if not _no_se_presume(plano, c, citada=citada)),
        *_DE_SI_MISMA.finditer(plano),
        *(c for c in _DE_LA_EMPRESA.finditer(plano) if not _PIDE_QUE.search(plano, 0, c.end())),
        *(c for c in _QUIZA_PEDIDO.finditer(plano) if not pasa.search(plano, 0, c.start())),
    ]
    if not citada:
        casos += (
            c for c in _SIN_CITA_NO.finditer(plano) if not _ANTES_LO_PIDE.search(plano, 0, c.end())
        )
    if not casos:
        return bool(_CON_QUIEN.search(_fuera_de_huecos(frase)))
    # «Contamos con experiencia en [Completar: …]» es justo lo que se pide al modelo, si el
    # hueco viene enseguida y el resto de la frase no cuela otro dato.
    resto = _fuera_de_huecos(frase)
    limpio = (
        not re.search(r"\d", resto)
        and not _nombres(resto)
        and not re.search(_MERITO, plano.rpartition(_AQUI_UN_HUECO)[2])
    )
    return not limpio or not all(
        re.match(rf"(?:\W+\w+){{0,4}}\W*{_AQUI_UN_HUECO}", plano[c.end() :]) for c in casos
    )


def _nombres(frase: str) -> list[tuple[int, int]]:
    """Dónde hay nombres propios, siglas o productos: palabras seguidas en mayúscula."""
    grupos: list[tuple[int, int]] = []
    sujeto = _NOMBRE_SUJETO.match(frase)
    tokens = list(_TOKEN.finditer(frase))
    for i, token in enumerate(tokens):
        palabra = token[0]
        mayusculas = sum(c.isupper() for c in palabra)
        antes = frase[: token.start()].rstrip()
        abre = not antes or antes[-1] in '.:;!?«"¿¡('
        sigue = i + 1 < len(tokens) and tokens[i + 1][0][0].isupper()
        # «Acme Soluciones» es un nombre entero; «Integraremos Moodle» o «Según Gartner», no.
        pegada = (
            sigue
            and not frase[token.end() : tokens[i + 1].start()].strip()
            and not _ABRE_FRASE.fullmatch(palabra)
        )
        if not (
            mayusculas > 1
            or (mayusculas and any(c.isdigit() for c in palabra))
            or (palabra[0].isupper() and (not abre or pegada or (i == 0 and sujeto)))
        ):
            continue
        if grupos and not frase[grupos[-1][1] : token.start()].strip():
            grupos[-1] = (grupos[-1][0], token.end())
        else:
            grupos.append((token.start(), token.end()))
    return grupos


def _por_trozos(frase: str) -> Iterator[tuple[str, bool]]:
    """La frase partida en huecos (``True``) y lo demás: un hueco no se vuelve a mirar."""
    fin = 0
    for caso in _HUECO.finditer(frase):
        yield frase[fin : caso.start()], False
        # Con la forma exacta que el Word resalta.
        yield hueco(caso[1].strip(" .…") or "dato de tu empresa"), True
        fin = caso.end()
    yield frase[fin:], False


class _Comprobacion:
    """El recorrido de un texto: acumula las frases, los avisos y las fuentes."""

    def __init__(self, fragmentos: Sequence[Mapping[str, object]], contexto: str) -> None:
        self.paginas: dict[tuple[int, int | None], str] = {}
        self.ficheros: dict[int, str | None] = {}
        for f in fragmentos:
            if f.get("documento_id") is None:
                continue
            doc = int(str(f["documento_id"]))
            pagina = f.get("page_number")
            clave = (doc, None if pagina is None else int(str(pagina)))
            self.paginas[clave] = f"{self.paginas.get(clave, '')}\n{f.get('texto') or ''}"
            nombre = f.get("filename") or f.get("tipo")
            self.ficheros.setdefault(doc, None if nombre is None else str(nombre))
        todo = "\n".join([contexto, *self.paginas.values()])
        # «Jefe/a de Proyecto» vale por «Jefe» y por «Jefa».
        todo = _EN_A.sub(lambda m: f"{m[0]} {m[1]}{m[2]} {m[1]}a", todo)
        self.conocidas = {_plegado(t[0]) for t in _TOKEN.finditer(todo)}
        self.avisos: list[AvisoBorrador] = []
        self.fuentes: dict[tuple[int, int | None], FuentePliego] = {}

    def avisar(self, motivo: MotivoAviso, texto: str) -> None:
        aviso = AvisoBorrador(motivo=motivo, texto=" ".join(texto.split())[:400])
        if aviso not in self.avisos:
            self.avisos.append(aviso)

    def frase(self, cruda: str, del_parrafo: Sequence[tuple[int, int | None]]) -> str:
        marcadores = extraer_marcadores(cruda)
        validos = [m for m in marcadores if m in self.paginas]
        frase = " ".join(_MARCADOR.sub("", cruda).split()).strip(" *")
        if not re.search(r"\w", frase):
            return ""
        if len(validos) < len(marcadores):
            self.avisar("cita", frase)
        if _habla_de_la_empresa(frase, citada=bool(validos)):
            self.avisar("empresa", frase)
            return _lo_que_falta(frase)
        citadas = validos or del_parrafo
        respaldo = "\n".join(self.paginas[m] for m in citadas)
        if citadas and (otra := self._donde_consta(frase, respaldo)):
            validos, respaldo = [otra], self.paginas[otra]
        propia = not validos and not _DEL_PLIEGO.search(_plegado(frase))
        frase = "".join(
            trozo if es_hueco else self._sin_lo_ajeno(trozo, respaldo, propia=propia)
            for trozo, es_hueco in _por_trozos(frase)
        )
        for doc, pagina in validos:
            self.fuentes.setdefault(
                (doc, pagina),
                FuentePliego(
                    documento_id=doc,
                    page_number=pagina,
                    filename=self.ficheros.get(doc),
                    afirmacion=frase[:300],
                ),
            )
        plano = _plegado(frase)
        if _PRECIO.search(plano):
            self.avisar("precio", frase)
        if _COMPROMISO.search(plano):
            self.avisar("compromiso", frase)
        if not validos and _DEL_PLIEGO.search(plano):
            self.avisar("sin_cita", frase)
        return frase

    def _donde_consta(self, frase: str, respaldo: str) -> tuple[int, int | None] | None:
        """La página leída que lo dice casi igual y con sus cifras, si el modelo citó otra.

        Una cifra corta está en cualquier página: hace falta que coincida también la frase.
        """
        frase = _fuera_de_huecos(frase)
        palabras = _largas(frase)
        if len(palabras) < 6 or not cifras_sin_respaldo(frase, respaldo):
            return None
        for clave, texto in self.paginas.items():
            comunes = len(palabras & _largas(texto))
            if comunes >= 0.6 * len(palabras) and cifras_sin_respaldo(frase, texto) == []:
                return clave
        return None

    def sin_enlaces(self, texto: str) -> str:
        """Antes de partir en frases: una dirección lleva puntos. Puede ir dentro de un hueco."""
        for enlace in _ENLACE.findall(texto):
            self.avisar("enlace", enlace)
        return _ENLACE.sub(hueco("enlace"), _HUECO.sub(self._solo_lo_que_falta, texto))

    def _solo_lo_que_falta(self, caso: re.Match[str]) -> str:
        """Un hueco nombra el dato que falta. Si lo da («300 técnicos», «la ISO 27001»), fuera."""
        dentro = _ENLACE.sub("", caso[1]).strip()
        if cifras_sin_respaldo(dentro, "") == [] and not _habla_de_la_empresa(dentro, citada=False):
            return hueco(dentro)
        self.avisar("empresa", dentro)
        return _lo_que_falta(dentro)

    def _sin_lo_ajeno(self, trozo: str, respaldo: str, *, propia: bool) -> str:
        cifras = cifras_sin_respaldo(trozo, respaldo)
        if cifras is None:
            self.avisar("cifra", trozo)
            return f" {_CIFRA} "
        if propia:
            cifras = [c for c in cifras if not _PARTES.match(trozo, c[1])]
        # Los nombres primero: «ISO 27001» se quita entero y no solo su número.
        ajenos = [
            (inicio, fin)
            for inicio, fin in _nombres(trozo)
            if any(_plegado(t[0]) not in self.conocidas for t in _TOKEN.finditer(trozo[inicio:fin]))
        ]
        for inicio, fin in ajenos:
            self.avisar("nombre", trozo[inicio:fin])
        cifras = [c for c in cifras if not any(a <= c[0] < b for a, b in ajenos)]
        for inicio, fin in cifras:
            self.avisar("cifra", f"{trozo[inicio:fin]} ({' '.join(trozo.split())[:200]})")
        # De atrás adelante, mezclados: cada cambio mueve lo que va detrás.
        for (inicio, fin), por in sorted(
            [(t, _NOMBRE) for t in ajenos] + [(t, _CIFRA) for t in cifras], reverse=True
        ):
            trozo = trozo[:inicio] + por + trozo[fin:]
        return trozo


def verificar(
    texto: str, fragmentos: Sequence[Mapping[str, object]], *, contexto: str = ""
) -> Borrador:
    """El texto del modelo sin lo que no se puede sostener con ``fragmentos``.

    ``contexto`` son los textos del anuncio (título, órgano, descripción): sus nombres también
    son del expediente. Las citas salen del texto y quedan en ``fuentes``.
    """
    mirada = _Comprobacion(fragmentos, contexto)
    parrafos: list[str] = []
    for linea in mirada.sin_enlaces(sin_controles(texto)).splitlines():
        linea = _FORMATO.sub("", _TRAS_EL_PUNTO.sub(r" \2\1 ", linea)).strip()
        if not linea:
            continue
        del_parrafo = [m for m in extraer_marcadores(linea) if m in mirada.paginas]
        frases: list[str] = []
        for cruda in _FIN_DE_FRASE.split(linea):
            frase = mirada.frase(cruda, del_parrafo)
            if frase and (not frases or frases[-1] != frase):
                frases.append(frase)
        if frases:
            parrafos.append(re.sub(r"\s+([.,;:])", r"\1", " ".join(" ".join(frases).split())))
    return Borrador("\n\n".join(parrafos), mirada.avisos, list(mirada.fuentes.values()))


# ── La llamada al modelo ────────────────────────────────────────────────────

_PREGUNTA: Final = (
    "Redacta el primer borrador del apartado que responde al «criterio del apartado» del "
    "CONTEXTO, entre 250 y 450 palabras, en tres o más párrafos. Apóyate en lo que los "
    "fragmentos piden para ese criterio y para el servicio, y cítalo con su marcador."
)
_MAX_TOKENS: Final = 1600
_MAX_CHARS_PLIEGO: Final = 13_000
_MAX_FRAGMENTOS: Final = 10
#: Tope total de lectura del stream: el del proveedor solo acota cada lectura.
_TOPE_SEGUNDOS: Final = 180.0


class SinTextoDelPliego(RuntimeError):
    """No hay texto del pliego con el que redactar."""


class RespuestaVacia(RuntimeError):
    """El modelo no devolvió nada que se pueda enseñar."""


class _Contexto(TypedDict):
    doc: dict[str, object]
    fragmentos: list[dict[str, object]]
    anuncio: str


def _contexto(licitacion_id: str, criterio: WeightedCriterion) -> _Contexto:
    from services.dedupe import expediente_del_pliego
    from services.rag.context import build_licitacion_context, primary_doc_from_context

    expediente = expediente_del_pliego(licitacion_id)
    encontrado = build_licitacion_context(
        expediente,
        f"{criterio.name}. {criterio.description}",
        max_chars=_MAX_CHARS_PLIEGO,
        max_chunks=_MAX_FRAGMENTOS,
    )
    if encontrado is None or not encontrado["chunks"]:
        raise SinTextoDelPliego("No hay texto del pliego con el que redactar este apartado.")
    # El nombre del criterio lo escribió quien publica: viaja como fragmento, no en la pregunta.
    evidencia = criterio.evidence[0] if criterio.evidence else None
    ficheros = {d["id"]: d["filename"] for d in encontrado["documentos"]}
    citado: dict[str, object] = {
        "tipo": "criterio del apartado",
        "filename": ficheros.get(evidencia.documento_id) if evidencia else None,
        "texto": evidencia.quote if evidencia else "",
        "documento_id": evidencia.documento_id if evidencia else None,
        "page_number": evidencia.page_number if evidencia else None,
    }
    # La descripción la redactó la IA de la ficha: orienta al modelo, pero no respalda nada.
    propio = {**citado, "texto": f"{criterio.name}. {criterio.description} «{citado['texto']}»"}
    leidos = [dict(c) for c in encontrado["chunks"]]
    doc = primary_doc_from_context(expediente, encontrado)
    anuncio = " ".join(
        str(doc.get(c) or "") for c in ("titulo", "organo_contratacion", "descripcion")
    )
    return _Contexto(
        doc={**doc, "chunks": [propio, *leidos]}, fragmentos=[citado, *leidos], anuncio=anuncio
    )


def redactar(licitacion_id: str, criterio: WeightedCriterion, *, modelo: str) -> Borrador:
    """Un apartado, ya comprobado. Propaga ``LLMBudgetExceeded`` y el fallo del proveedor."""
    from llm.client import stream_llm_response

    contexto = _contexto(licitacion_id, criterio)
    respuesta = stream_llm_response(
        question=_PREGUNTA,
        docs=[contexto["doc"]],
        model=modelo,
        keywords=[],
        mode="memoria",
        max_tokens=_MAX_TOKENS,
        # Se guarda con qué modelo se redactó: un relevo silencioso lo haría mentir.
        fallback=False,
    )
    limite = time.monotonic() + _TOPE_SEGUNDOS
    partes: list[str] = []
    # Cerrarlo aquí apunta lo gastado a quien lo pidió también si se corta.
    with contextlib.closing(respuesta):
        for parte in respuesta:
            partes.append(parte)
            if time.monotonic() >= limite:
                raise TimeoutError("El modelo tardó demasiado en redactar el apartado.")
    borrador = verificar("".join(partes), contexto["fragmentos"], contexto=contexto["anuncio"])
    if not borrador.texto:
        raise RespuestaVacia("El modelo no devolvió texto para este apartado.")
    return borrador
