"""Normalización de nombres de empresas y NIFs.

Lógica de dominio pura y reutilizable desde distintas capas de la aplicación.
Vive en ``shared/`` desde el 2026-11-25 porque ``db/upsert.py`` la necesita
para escribir ``adjudicaciones.nombre_normalizado``/``nif_normalizado``
(``v191``), y ``db/`` no importa de ``services/``. ``services/normalization.py``
la reexporta para sus importadores de siempre.

Las funciones públicas son:
    normalize_company(name)  →  str | None
    normalize_nif(nif)       →  str | None
    clasificar_nif(nif)      →  "dni" | "nie" | "cif" | "extranjero" | "invalido"
    sin_nif(nombre)          →  str
    parse_ute_members(name)  →  list[str]
    fold_text(text)          →  str
"""

from __future__ import annotations

import difflib
import functools
import re
from typing import Literal

from shared.texto import sin_tildes

# Sufijos societarios (España + frecuentes UE) — se eliminan al final
_LEGAL_SUFFIXES = [
    r"S\.?\s?A\.?\s?U\.?",
    r"S\.?\s?L\.?\s?U\.?",
    r"S\.?\s?A\.?\s?S\.?",
    r"S\.?\s?L\.?\s?P\.?",
    r"S\.?\s?L\.?\s?N\.?\s?E\.?",
    r"S\.?\s?C\.?\s?P\.?",
    r"S\.?\s?A\.?",
    r"S\.?\s?L\.?",
    r"S\.?\s?C\.?",
    r"S\.?\s?COOP\.?",
    r"SOCIEDAD\s+AN[OÓ]NIMA(\s+UNIPERSONAL)?",
    r"SOCIEDAD\s+LIMITADA(\s+UNIPERSONAL)?",
    r"SOCIEDAD\s+COOPERATIVA",
    r"COMPA[ÑN][ÍI]A",
    r"\bGMBH\b",
    r"\bLTD\b",
    r"\bLLC\b",
    r"\bINC\b",
    r"\bAG\b",
    r"\bBV\b",
    r"\bN\.?V\.?",
    r"\bU\.?T\.?E\.?",  # UTE: las marcamos aparte
]

_SUFFIX_RE = re.compile(
    r"(?:^|[\s,\.\-])(" + "|".join(_LEGAL_SUFFIXES) + r")\s*$",
    flags=re.IGNORECASE,
)
_PUNCT_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_WS_RE = re.compile(r"\s+")


def fold_text(text: str) -> str:
    """Pliega texto para matching accent/case-insensitive (sin tildes + casefold).

    Pensado para búsquedas de usuario: ``fold_text("Informática") == fold_text("INFORMATICA")``.
    """
    return sin_tildes(text).casefold()


def normalize_company(name: str | None) -> str | None:
    """Normaliza un nombre de empresa para agrupar duplicados.

    Pasos: mayúsculas → sin tildes → quita sufijos societarios →
    strip puntuación → quita sufijos descubiertos tras puntuación → colapsa espacios.

    La función es idempotente: normalize(normalize(x)) == normalize(x).

    Memoizada: es pura, cuesta ~18 µs y los mismos nombres vuelven una y otra
    vez —el dedupe la aplica al órgano de cada candidato, la analítica de
    competidores a miles de filas por petición, las etiquetas de retención dos
    veces por adjudicación—.
    """
    if not name or not isinstance(name, str):
        return None
    return _normalize_company(name)


@functools.lru_cache(maxsize=65_536)
def _normalize_company(name: str) -> str | None:
    s = name.strip().upper()
    s = sin_tildes(s).upper()
    # Pass 1: remove terminal legal suffixes before punctuation normalization
    while True:
        new = _SUFFIX_RE.sub("", s).strip(" ,.-")
        if new == s:
            break
        s = new
    # Normalize punctuation (replace with spaces) and collapse whitespace
    s = _PUNCT_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s).strip()
    # Pass 2: punctuation removal may expose suffixes that were 'hidden' in pass 1
    while True:
        new = _SUFFIX_RE.sub("", s).strip()
        if new == s:
            break
        s = new
    s = _WS_RE.sub(" ", s).strip()
    return s or None


#: Umbral de similitud (ratio difflib 0-1) a partir del cual dos nombres se
#: consideran variantes uno del otro. Al entrar, por encima se compara y por
#: debajo es una empresa nueva sin más.
FUZZY_THRESHOLD = 0.92


def es_variante(a: str, b: str) -> bool:
    """Dos nombres normalizados son el mismo, con erratas o las palabras en otro orden."""
    if sorted(a.split()) == sorted(b.split()):
        return True
    comparador = difflib.SequenceMatcher(None, a, b)
    return comparador.quick_ratio() >= FUZZY_THRESHOLD and comparador.ratio() >= FUZZY_THRESHOLD


def nombre_propio(alias: str | None, canonico: str | None) -> bool:
    """El nombre normalizado es el de la ficha, entero o abreviado, y no uno que se coló.

    La fuente publica a veces el NIF de otra empresa, y su nombre queda de alias en
    una ficha ajena. El 2026-12-27, 3 de 44 uniones por el nombre salieron así.

    shortcut: basta con que un nombre contenga las palabras del otro; exigir más si
    aparecen uniones falsas por eso.
    """
    if not alias or not canonico:
        return False
    a, b = set(alias.split()), set(canonico.split())
    return a <= b or b <= a or es_variante(alias, canonico)


def tiene_forma_juridica(name: str | None) -> bool:
    """``True`` si el nombre termina en una forma societaria (SL, SA, GMBH…).

    Es la que :func:`normalize_company` quita: lo que distingue a una sociedad de
    una persona física antes de normalizar. Un falso negativo (una fundación, una
    SPA italiana) solo deja sin confirmar que lo sea.
    """
    if not name:
        return False
    return _SUFFIX_RE.search(sin_tildes(name.upper()).upper().strip(" ,.-")) is not None


def normalize_nif(nif: str | None) -> str | None:
    """Normaliza un NIF/CIF: quita espacios, guiones, mayúsculas.

    Solo normaliza, no valida: TED trae identificadores de empresas de toda la
    UE (IVA intracomunitario, registros mercantiles extranjeros) que no son
    NIF españoles y que hay que conservar tal cual. Quien necesite saber si el
    valor es un NIF español válido usa :func:`clasificar_nif`.
    """
    if not nif or not isinstance(nif, str):
        return None
    s = re.sub(r"[\s\-\.]", "", nif).upper()
    return s or None


# ── Validación de NIF español (DNI, NIE, CIF) ────────────────────────────
#
# Hasta 2026-09-14 no existía: cualquier cadena pasaba por «NIF canónico» y el
# maestro de empresas, la ingesta por NIF vigilado, los NIF de la organización y
# el cierre de oportunidades por adjudicación descansaban sobre una clave que
# nadie comprobaba. Una letra de control mal tecleada no fallaba: creaba una
# empresa nueva o vigilaba un NIF que ninguna adjudicación va a traer.
#
# Las tres reglas son las del Ministerio del Interior (DNI/NIE) y la Orden
# EHA/451/2008 (CIF). No se inventa ninguna: se implementan y se prueban con
# valores calculados.

#: ``invalido`` es un valor con FORMA española y letra de control incorrecta.
#: ``extranjero`` no encaja en ninguna forma española (IVA intracomunitario,
#: registros mercantiles de otros países que trae TED): no es un NIF válido,
#: pero tampoco es un error de tecleo, y el maestro de empresas lo conserva
#: como identificador opaco para poder casar dos adjudicaciones del mismo
#: licitador extranjero.
TipoNif = Literal["dni", "nie", "cif", "invalido", "extranjero"]

# La tabla oficial de letras de control del DNI, fijada por norma y pública.
# detect-secrets la ve como base64 de alta entropía.
_LETRAS_DNI = "TRWAGMYFPDXBNJZSQVHLCKE"  # pragma: allowlist secret
_LETRAS_CIF = "JABCDEFGHI"
_DNI_RE = re.compile(r"^(\d{8})([A-Z])$")
_NIE_RE = re.compile(r"^([XYZ])(\d{7})([A-Z])$")
_CIF_RE = re.compile(r"^([ABCDEFGHJNPQRSUVW])(\d{7})([0-9A-J])$")
#: Letra de organización cuyo control es obligatoriamente una LETRA.
_CIF_CONTROL_LETRA = frozenset("KPQSNW")
#: Letra de organización cuyo control es obligatoriamente un DÍGITO.
_CIF_CONTROL_DIGITO = frozenset("ABEH")


def _control_cif(digitos: str) -> int:
    """Dígito de control de un CIF a partir de sus siete dígitos centrales.

    Suma de los dígitos en posición par (2.ª, 4.ª, 6.ª) más la suma de las
    cifras del doble de los dígitos en posición impar; el control es lo que
    falta para la siguiente decena (10 → 0).
    """
    pares = sum(int(d) for d in digitos[1::2])
    impares = 0
    for d in digitos[0::2]:
        doble = int(d) * 2
        impares += doble // 10 + doble % 10
    return (10 - (pares + impares) % 10) % 10


def clasificar_nif(nif: str | None) -> TipoNif:
    """Clasifica un identificador como DNI, NIE, CIF, inválido o extranjero.

    Normaliza antes de mirar (espacios, guiones, minúsculas no cuentan). Un
    valor vacío es ``invalido``: no hay nada que clasificar.
    """
    s = normalize_nif(nif)
    if s is None:
        return "invalido"
    if (m := _DNI_RE.match(s)) is not None:
        numero, letra = m.groups()
        return "dni" if _LETRAS_DNI[int(numero) % 23] == letra else "invalido"
    if (m := _NIE_RE.match(s)) is not None:
        prefijo, numero, letra = m.groups()
        base = int(str("XYZ".index(prefijo)) + numero)
        return "nie" if _LETRAS_DNI[base % 23] == letra else "invalido"
    if (m := _CIF_RE.match(s)) is not None:
        organizacion, digitos, control = m.groups()
        esperado = _control_cif(digitos)
        control_valido: bool
        if organizacion in _CIF_CONTROL_LETRA:
            control_valido = control == _LETRAS_CIF[esperado]
        elif organizacion in _CIF_CONTROL_DIGITO:
            control_valido = control == str(esperado)
        else:
            control_valido = control in {str(esperado), _LETRAS_CIF[esperado]}
        return "cif" if control_valido else "invalido"
    return "extranjero"


def nif_de_ute(nif: str | None) -> bool:
    """``True`` si es un CIF de unión temporal de empresas: los que empiezan por ``U``.

    ``db.sql_fragments.nif_de_ute_sql`` hace la misma pregunta en SQL.
    """
    s = nif_identificador(nif)
    return s is not None and s.startswith("U") and nif_completo(s)


def nif_espanol_malformado(nif: str | None) -> bool:
    """``True`` si tiene forma española y la letra de control no cuadra.

    Es la pregunta que hace la resolución de entidades: un identificador
    extranjero se conserva como clave opaca, pero un CIF con la letra mal no
    puede servir para casar adjudicaciones, porque casaría un error de tecleo
    con otro error de tecleo o crearía una empresa que no existe.
    """
    return clasificar_nif(nif) == "invalido" and normalize_nif(nif) is not None


#: Lo que las fuentes escriben en el NIF cuando no lo dan. Medido el 2026-12-01
#: en adjudicaciones: ``0``, ``-``, ``.``, ``N/A``, ceros y nueves (``-`` y ``.``
#: ya los vacía :func:`normalize_nif`). Los textos son los que la analítica de
#: competidores ya trataba como relleno.
NIF_TEXTOS_DE_RELLENO = frozenset(
    {"N/A", "NA", "NULL", "NONE", "NOCONSTA", "SINCIF", "DESCONOCIDO"}
)
_NIF_REPETIDO_RE = re.compile(r"0+|9+")
#: Con menos cifras no es el identificador de nadie. TED repite ``ORG0002`` (el
#: orden del licitador en el aviso), ``US`` o ``PIAI`` en empresas distintas: el
#: 2026-12-26 un ``US`` juntaba diez nombres en una ficha. Un NIF español lleva
#: siete cifras o más y un IVA europeo, salvo alguno rumano muy antiguo, cinco o más.
_NIF_MIN_CIFRAS = 5


def nif_de_relleno(nif: str | None) -> bool:
    """``True`` si el campo trae algo que no identifica a nadie.

    Relleno, enmascarado o un código con menos de :data:`_NIF_MIN_CIFRAS` cifras.

    El enmascarado (``*****0413**``, el 11 % de las adjudicaciones con NIF el
    2026-12-01) deja cuatro cifras de un DNI que comparten miles de personas.
    Casar por cualquiera de los dos junta licitadores distintos en una empresa:
    el ``0`` reunía 106 adjudicaciones con 36 nombres, y un solo enmascarado 476
    con 11. Un valor vacío es ``False``: no trae nada que descartar.
    """
    s = normalize_nif(nif)
    if s is None:
        return False
    return (
        "*" in s
        or s in NIF_TEXTOS_DE_RELLENO
        or _NIF_REPETIDO_RE.fullmatch(s) is not None
        or sum(c.isdigit() for c in s) < _NIF_MIN_CIFRAS
    )


def nif_identificador(nif: str | None) -> str | None:
    """El NIF normalizado si identifica a alguien; ``None`` si no.

    ``None`` para lo que la resolución de entidades no usa como clave: vacío, de
    relleno, enmascarado o con forma española y la letra de control mal. Un
    identificador extranjero pasa: es opaco, pero es suyo. El de un NIF español no
    lleva ``ES`` delante (:func:`sin_prefijo_pais`).
    """
    s = normalize_nif(nif)
    if s is None or nif_de_relleno(s) or nif_espanol_malformado(s):
        return None
    return sin_prefijo_pais(s)


#: DNI o NIE dentro de un texto, con o sin puntos. La letra de control no se comprueba:
#: uno mal tecleado sigue siendo de una persona.
_NIF_PERSONAL = (
    r"\d{2}\.?\d{3}\.?\d{3}(?:(?: ?- ?|[. ])?[A-Z]|-?[a-z])"
    r"|\d\.?\d{3}\.?\d{3}-?[A-Za-z]"
    r"|[XYZKLM][-. ]?\d\.?\d{3}\.?\d{3}[-. ]?[A-Z]|[xyzklm]\d{7}[a-z]"
)
NIF_PERSONAL_RE = re.compile(rf"\b(?:{_NIF_PERSONAL})\b")
_NIF_SUELTO = (
    r"(?:\b(?:con )?(?:[NC]\.?I\.?F|D\.?N\.?I|N\.?I\.?E)\b\.?(?: ?n(?:[úu]m)?[.ºo°]{1,2})?[\s:.-]*)?"
    rf"\b(?:ES-?)?(?:{_NIF_PERSONAL}"
    r"|[A-HJNP-SUVWa-hjnp-suvw][-. ]?\d{2}\.?\d{3}\.?\d{2}-?[\dA-Ja-j])\b"
)
#: Lo que separa el NIF del nombre: no el punto («S.L.») ni un paréntesis ajeno.
_SEPARADORES = " ,;:/·|\u2013\u2014-"
_NIF_EN_NOMBRE_RE = re.compile(rf"[{_SEPARADORES}]*(?:\(\s*{_NIF_SUELTO}\s*\)|{_NIF_SUELTO})")


def sin_nif(nombre: str) -> str:
    """El nombre sin el NIF que algunas fuentes le pegan; vacío si no había más.

    El de una persona física es dato personal, y con él dentro el nombre no casa con el
    de su adjudicación.
    """
    limpio, quitados = _NIF_EN_NOMBRE_RE.subn("", nombre)
    return limpio.strip(_SEPARADORES) if quitados else nombre


def nif_completo(nif: str) -> bool:
    """Un NIF español entero y con la letra de control bien."""
    return clasificar_nif(nif) in ("dni", "nie", "cif")


def sin_prefijo_pais(nif: str) -> str:
    """``ESB12345674`` es el IVA intracomunitario de ``B12345674``: el mismo NIF."""
    resto = nif[2:]
    return resto if nif.startswith("ES") and nif_completo(resto) else nif


#: Con qué se guarda un adjudicatario cuando una fuente no guarda sus datos
#: (``scraper.connectors.placsp_menores``). No nombran a nadie: la resolución de
#: entidades las salta, o fundiría en una empresa a todos los que lo llevan.
PERSONA_FISICA = "Persona física"
SIN_IDENTIFICAR = "Adjudicatario sin identificar"
ADJUDICATARIOS_SIN_NOMBRE: tuple[str, ...] = (PERSONA_FISICA, SIN_IDENTIFICAR)
#: El título de un contrato suyo: el que puso el órgano puede nombrarlos.
TITULO_SIN_PUBLICAR = "Contrato menor de tecnología"

#: DNI, NIE y NIF K, L o M. Solo el principio, para que cuente también el que llega
#: sin letra o con una cifra de más.
_NIF_DE_PERSONA = re.compile(r"[\dXYZKLM]")
#: Formas societarias que :data:`_LEGAL_SUFFIXES` no quita del nombre: añadirlas allí
#: cambiaría cómo se agrupan las empresas de todas las fuentes.
_OTRAS_FORMAS_RE = re.compile(
    r"[\s,.](?:LIMITED|INCORPORATED|CORP|PBC|S\.?A\.?R\.?L|S\.?R\.?L|S\.?R\.?O|B\.?V|S\.?P\.?A"
    r"|S\.?C\.?C\.?L|LDA|A/S|AB)\.?\s*$",
    re.IGNORECASE,
)
#: Comunidad de bienes, sociedad civil o herencia: su nombre suele ser el de sus miembros.
_DE_SUS_SOCIOS_RE = re.compile(
    r"^\W*(?:C\.?\s?B|S\.?\s?C)\.?\s|[\s,.\-](?:C\.?\s?B|S\.?\s?C(?:\.?\s?P)?)\W*$"
    r"|\b(?:COMUNIDAD\s+(?:DE\s+BIENES|DE\s+HEREDEROS|HEREDITARIA)|HERENCIA\s+YACENTE"
    r"|(?:SOCIEDAD|SDAD\.?|SOC\.?)\s+CIVIL|(?:HEREDEROS|HDROS\.?)\s+DE)\b"
)
#: No prueban que sea una sociedad: sin puntos son también un apellido (Sá, Sas, Sau), y
#: «Ana Ruiz y Compañía» la nombra.
_APELLIDO_O_FORMA_RE = re.compile(r"(?:^|[\s,.\-])(?:SA|SAS|SAU|COMPANIA)$")
#: Quien firma por una sociedad es una persona.
_REPRESENTANTE_RE = re.compile(r"\b(?:EN\s+(?:REPRESENTACION|NOMBRE)|REPRESENTAD[AO]\s+POR)\b")
_ROTULO_DE_UTE_RE = re.compile(
    r"^\W*U\.?\s?T\.?\s?E\.?(?=\W|$)|\bU\.?\s?T\.?\s?E\.?\W*$"
    r"|\bUNION\s+TEMPORAL(?:\s+(?:DE\s+)?EMPRESA(?:S|RIOS))?\b"
)
#: Lo que puede separar a dos adjudicatarios. «A/S» es una forma societaria.
_ENTRE_ADJUDICATARIOS_RE = re.compile(r"[-\u2013\u2014+&,;:|\n]|/(?!S\b)|\s(?:Y|E|I|AND|CON)\s")
#: De ellos, los que casi no salen dentro del nombre de una sola sociedad. Con todos, en la
#: muestra de ``placsp_menores`` dejarían de serlo 1.998 de los 10.857 nombres con CIF A, B
#: o F; con estos, 25.
_ENTRE_DOS_RE = re.compile(r"[;|\n]|/(?!S\b)|\s[-\u2013\u2014+]\s")
#: Nombres de pila, sin tildes, para reconocer a alguien en un texto libre.
#: shortcut: los más corrientes, sin los que un anuncio usa para otra cosa («al amparo de»,
#: «concepción», «julio», «en el marc»); quien no esté aquí ni lleve tratamiento pasa. Subirlo
#: si aparece alguno en un título.
_PILA = "|".join(
    [
        "aaron",
        "adrian",
        "agustin",
        "aitor",
        "albert",
        "alberto",
        "alejandro",
        "alex",
        "alfonso",
        "alfredo",
        "alvaro",
        "ander",
        "andres",
        "angel",
        "antoni",
        "antonio",
        "aritz",
        "arnau",
        "arturo",
        "asier",
        "benito",
        "bernardo",
        "brais",
        "bruno",
        "carles",
        "carlos",
        "cesar",
        "cristian",
        "cristobal",
        "daniel",
        "dario",
        "david",
        "diego",
        "eduard",
        "eduardo",
        "eloy",
        "emilio",
        "enric",
        "enrique",
        "ernesto",
        "esteban",
        "eugenio",
        "federico",
        "felipe",
        "felix",
        "fermin",
        "fernando",
        "ferran",
        "francesc",
        "francisco",
        "gabriel",
        "gerard",
        "gerardo",
        "german",
        "gonzalo",
        "gorka",
        "gregorio",
        "guillem",
        "guillermo",
        "gustavo",
        "hector",
        "hugo",
        "ignacio",
        "ignasi",
        "iker",
        "inaki",
        "inigo",
        "isaac",
        "ismael",
        "ivan",
        "jaime",
        "jaume",
        "javier",
        "jesus",
        "joan",
        "joaquin",
        "jon",
        "jordi",
        "jorge",
        "jose",
        "josep",
        "juan",
        "julen",
        "julian",
        "koldo",
        "lluis",
        "lorenzo",
        "lucas",
        "luis",
        "manel",
        "manuel",
        "marcos",
        "mariano",
        "mario",
        "martin",
        "mateo",
        "miguel",
        "mikel",
        "miquel",
        "moises",
        "nicolas",
        "oriol",
        "oscar",
        "pablo",
        "pau",
        "pedro",
        "pere",
        "rafael",
        "ramon",
        "raul",
        "ricardo",
        "roberto",
        "rodrigo",
        "roger",
        "ruben",
        "salvador",
        "samuel",
        "santiago",
        "sergi",
        "sergio",
        "tomas",
        "unai",
        "vicent",
        "vicente",
        "victor",
        "xabier",
        "xavier",
        "xoan",
        "xose",
        "adela",
        "adriana",
        "ainara",
        "ainhoa",
        "alba",
        "alicia",
        "almudena",
        "amaia",
        "amelia",
        "ana",
        "andrea",
        "angela",
        "angeles",
        "angels",
        "ane",
        "anna",
        "antonia",
        "araceli",
        "ariadna",
        "aurora",
        "barbara",
        "beatriz",
        "begona",
        "belen",
        "berta",
        "carla",
        "carme",
        "carmen",
        "carolina",
        "catalina",
        "celia",
        "clara",
        "claudia",
        "consuelo",
        "cristina",
        "dolores",
        "elena",
        "elisa",
        "emilia",
        "encarnacion",
        "esperanza",
        "esther",
        "eugenia",
        "eulalia",
        "eva",
        "fatima",
        "francisca",
        "gemma",
        "gloria",
        "iciar",
        "imma",
        "ines",
        "inmaculada",
        "irene",
        "isabel",
        "itziar",
        "josefa",
        "juana",
        "judith",
        "julia",
        "laia",
        "laura",
        "leire",
        "leticia",
        "lidia",
        "lorena",
        "lourdes",
        "lucia",
        "luisa",
        "magdalena",
        "maite",
        "manuela",
        "margarita",
        "maria",
        "marina",
        "marta",
        "matilde",
        "merce",
        "mercedes",
        "meritxell",
        "mireia",
        "miren",
        "miriam",
        "monica",
        "montserrat",
        "natalia",
        "nerea",
        "neus",
        "noelia",
        "nuria",
        "olga",
        "paloma",
        "patricia",
        "paula",
        "pilar",
        "raquel",
        "rocio",
        "rosa",
        "rosario",
        "sandra",
        "sara",
        "silvia",
        "sofia",
        "sonia",
        "susana",
        "tamara",
        "teresa",
        "uxia",
        "vanesa",
        "veronica",
        "victoria",
        "virginia",
        "yolanda",
    ]
)
#: «TECHNOLOGIES, S.L (FRANCISCO J. …)»: el CIF es de la sociedad y el nombre, de alguien.
_ALGUIEN_ENTRE_PARENTESIS_RE = re.compile(rf"\(\W*(?:{_PILA})\b", re.IGNORECASE)


def nif_de_persona(nif: str | None) -> bool:
    """El NIF es de una persona física: entero, a medias o enmascarado (``***3418**``)."""
    valor = sin_prefijo_pais(normalize_nif(nif) or "")
    return "*" in valor or _NIF_DE_PERSONA.match(valor) is not None


def _nombre_de_sociedad(nombre: str) -> bool:
    """El nombre, en mayúsculas y sin tildes, acaba en una forma que no puede ser otra cosa."""
    if _DE_SUS_SOCIOS_RE.search(nombre) or _APELLIDO_O_FORMA_RE.search(nombre):
        return False
    return tiene_forma_juridica(nombre) or _OTRAS_FORMAS_RE.search(nombre) is not None


def _partes(nombre: str, entre: re.Pattern[str]) -> list[str]:
    """Los nombres que separa ``entre``, cada uno con su forma societaria."""
    partes: list[str] = []
    for trozo in entre.split(nombre):
        parte = trozo.strip(" ,.-")
        solo_forma = normalize_company(parte) is None or _OTRAS_FORMAS_RE.match(f" {parte}")
        if partes and solo_forma:
            # «ACME, S.L.» se parte por la coma: la forma es del anterior.
            partes[-1] += f" {parte}".rstrip()
        elif parte:
            partes.append(parte)
    return partes


def _solo_sociedades(nombre: str) -> bool:
    """Lo son todos los que nombra: acabar en «S.L.» no basta («ANA RUIZ Y ACME SL»)."""
    partes = _partes(nombre, _ENTRE_ADJUDICATARIOS_RE)
    return bool(partes) and all(map(_nombre_de_sociedad, partes))


def _nombra_a_otro(nombre: str) -> bool:
    """Junto a la sociedad del CIF va alguien que no lo es: «ANA RUIZ / ACME SL».

    Una palabra sola es una marca («ACME S.L. - ACMESOFT»), no un nombre y un apellido.
    """
    partes = _partes(nombre, _ENTRE_DOS_RE)
    return len(partes) > 1 and any(" " in p and not _nombre_de_sociedad(p) for p in partes)


def es_sociedad(nombre: str | None, nif: str | None) -> bool:
    """Lo dice la letra de un CIF válido o, sin él, la forma societaria del nombre. En la duda, no.

    No cuenta la que se llama como sus socios: la colectiva, la comanditaria, la comunidad de
    bienes y la sociedad civil. Su CIF empieza por C, D, E o J, pero a veces por otra letra, y
    entonces lo dice el nombre; con A, B o F es una S.A., una S.L. o una cooperativa, se llame
    como se llame, salvo que el nombre sume a alguien más («ANA RUIZ / ACME SL»). Una UTE (CIF
    de letra U, o UTE en el nombre, lleve el CIF que lleve) solo si lo son todos sus miembros.

    shortcut: con letra G (asociaciones y fundaciones) un nombre de persona sin nada más pasa;
    en la muestra de ``placsp_menores``, uno de 835. Subirlo si entra alguno de tecnología. Y
    con letra A, B o F, quien va tras una coma o una «y» no se distingue de «Proyectos y Obras,
    S.L.»: en esa muestra no hay ninguno. Subirlo si aparece.
    """
    plegado = sin_tildes((nombre or "").upper()).upper()
    valor = sin_prefijo_pais(normalize_nif(nif) or "")
    tipo = clasificar_nif(valor)
    letra = valor[0] if tipo == "cif" else None
    de_sus_socios = letra in ("C", "D", "E", "J")
    if tipo in ("dni", "nie") or de_sus_socios or _REPRESENTANTE_RE.search(plegado):
        return False
    sin_rotulo = _ROTULO_DE_UTE_RE.sub(" ", plegado)
    if letra in (None, "U") or sin_rotulo != plegado:
        return _solo_sociedades(sin_rotulo)
    if letra in ("A", "B", "F"):
        return not (_nombra_a_otro(plegado) or _ALGUIEN_ENTRE_PARENTESIS_RE.search(plegado))
    return _DE_SUS_SOCIOS_RE.search(plegado) is None


#: Lo que se escribe entre las cifras de un NIF («12.345.678 - Z», «X_1234567_L»). En los
#: bordes, para ``\w`` el guion bajo es una letra más.
_SEP = r"[\W_]{0,3}"
#: Un NIF de persona, también pegado a su rótulo («DNI12345678Z») y con las cifras de tres
#: en tres o de dos en dos.
_NIF_EN_TEXTO = re.compile(
    r"(?<![^\W_])(?:DNI|[NC]IF|NIE|N?º)?(?:ES)?"
    rf"(?P<nif>(?:[XYZKLM]{_SEP})?\d{{1,2}}(?:(?:{_SEP}\d{{3}}){{2}}|(?:{_SEP}\d{{2}}){{3}})"
    rf"{_SEP}[A-Z])(?![^\W_])",
    re.IGNORECASE,
)
# Las reglas que siguen se aplican al título sin tildes.
#: A quién se apunta a un curso o a un congreso lo suele decir el título, gane quien gane.
#: Las dos primeras ramas consumen lo que se escribe igual y no apunta a nadie.
_INSCRIPCION = re.compile(
    r"inscri[pc]\w*\W+re[gx]istral"
    r"|(?:lect|reconoc|placa)\w*\W+(?:autom\w+\W+)?de\W+matr.{1,2}cul"
    r"|(?P<de_alguien>inscri[pc]|matr.{1,2}[ck]ul|\bizena?\W?ema)",
    re.IGNORECASE,
)
_UNA_PERSONA = (
    r"(?:alumn[oae]|estudiante?|ni[nñ][oa]|nen[oa]?|trabajadora?|tr[ae]balladora?"
    r"|emplea(?:d[oa]|t)|empregad[oa]|funcionari[oa]?|profes{1,2}ora?)"
)
#: También quien en otros títulos no es nadie: «licencias de usuario», «contrato menor que
#: necesita…», «la persona con discapacidad». «Menor» y «persona» piden artículo o preposición.
_ALGUIEN = (
    rf"\b(?:{_UNA_PERSONA}|usuari[oa]?|paciente?"
    r"|(?:d?una?|d?unha|el|la|al?|del?|ao|do|para|pra)\W+menor"
    r"|(?:d?unh?a|para|pra)\W+person?a)(?:/a)?"
)
#: Lo que se compra para una persona concreta, o lo que necesita por su salud o para valerse,
#: aunque no se diga su nombre. Un colectivo («alumnado con necesidades…») no es nadie.
_NECESIDAD = re.compile(
    # Para quién es basta: qué le pasa se dice de demasiadas maneras.
    rf"\b(?:para|pra|per)\W+(?:a\W+)?(?:(?:el|la|l|o|a|una?|unha)\W+)?{_UNA_PERSONA}(?:/a)?"
    r"\b(?!\W?[aeo]?s\b)"
    rf"|{_ALGUIEN}\W+(?:con|amb|que)\b(?:\W+\w+){{0,2}}?\W+(?:neces{{1,2}}i|discapa|diversi|deficien"
    r"|trastorn|autis|tea\b|tdah|ela\b|sindrom|paralis|hipoac|disle|[sx]ord|ceg|ba(?:j|ix)a\W+visi"
    r"|mo[vb]ili\w+\W+redu)"
    rf"|{_ALGUIEN}\W+(?:discapacita|autis|hipoac|disle|tutelad|(?:[sx]ord|ci?eg)[oa]?\b|cec\b|invident)"
    rf"|{_ALGUIEN}\W+en\W+(?:(?:silla|cadira|cadeira)\W+de|(?:\w+\W+){{0,2}}?(?:desampar|aco[gl]))"
    # Un paciente concreto: por su número, sus iniciales, qué tiene o de dónde es.
    r"|\bpaciente?\W+(?:(?:con|amb)\W+)?(?:n[o°.]{0,2}\W*(?:de\W+)?(?:\d|caso|exp)|num|caso|exp(?:ed|te|\b))"
    r"|\b(?:paciente?|usuari[oa]?)\W+(?:[a-z]\.){2}"
    r"|\b(?:para|a|d?una?|d?unha)\W+paciente?\W+(?:con|amb|del?|desde|des)\b"
    # En euskera quién es va detrás: «behar bereziak dituen ikasle batentzat».
    r"|\b(?:ikasle|irakasle|langile|paziente|gaixo|adingabe)(?:ar|\W+bat)entza[kt]"
    r"|(?:(?:behar|premia)\w*\W+berezi|desgaitasun|ezintasun)\w*(?:\W+\w+){0,2}?"
    r"\W+(?:ikasle|paziente|gaixo|erabiltzaile|adingabe|pertsona)(?:\W+bat(?!zu)|a(?:ren\w*|ri)?\b)",
    re.IGNORECASE,
)

#: Alguien por su nombre: con tratamiento («D. Li Bo», «Sra. Inventada»), o un nombre de pila
#: y el apellido, en el orden que sea («ana mª inventada», «INVENTADA, ANA»). También cae el de
#: un colegio o un pabellón: en la muestra de ``placsp_menores``, cuatro títulos de 530.
_TRATAMIENTO = re.compile(
    r"(?<![^\W_])(?:D\.(?:a\.?)?\s*|(?:Da|D[nN][aA]|[dD][oO][nN][aA]?|S[rR](?:[aA]|ta|TA)?)(?:\.\s*|\s+))"
    r"(?=[A-Z][A-Za-z]{2}|[A-Z][a-z]\s)"
)
_CON_APELLIDO = re.compile(
    rf"\b(?:{_PILA})\W+(?:(?:[a-z]{{1,2}}|del|las|los)\W+)*[a-z]{{3}}|,\W*(?:{_PILA})\b",
    re.IGNORECASE,
)


def _tapar_nif(encontrado: re.Match[str]) -> str:
    """Un DNI, si su letra cuadra; los que empiezan por letra (X, Y, Z, K, L, M), siempre."""
    valor = re.sub(r"[\W_]", "", encontrado["nif"]).upper()
    de_persona = valor[0].isalpha() or clasificar_nif(valor.zfill(9)) == "dni"
    return "[NIF]" if de_persona else encontrado.group()


def titulo_publicable(titulo: str) -> str:
    """El título de un contrato menor que gana una sociedad, sin lo que señala a una persona.

    :data:`TITULO_SIN_PUBLICAR` si se reconoce que apunta a alguien a un curso, que compra
    algo para una persona concreta o dice qué necesita, o que la nombra. Si no, el suyo sin
    los NIF de persona.
    """
    plegado = sin_tildes(titulo)
    de_alguien = any(m["de_alguien"] for m in _INSCRIPCION.finditer(plegado))
    senales = (_NECESIDAD, _TRATAMIENTO, _CON_APELLIDO)
    if de_alguien or any(senal.search(plegado) for senal in senales):
        return TITULO_SIN_PUBLICAR
    return _NIF_EN_TEXTO.sub(_tapar_nif, titulo)


#: Con menos cifras a la vista, un NIF enmascarado no dice nada.
_MIN_CIFRAS_VISIBLES = 3
_MIN_VISIBLES = 4


def nif_compatible(a: str, b: str) -> bool:
    """``True`` si dos NIF pueden ser el mismo: uno enmascarado que no contradice al otro.

    Con la misma longitud se compara posición a posición. Si no coincide, la
    máscara no dice qué posición enseña, así que contra un NIF completo no vale;
    entre dos máscaras cuenta que enseñen exactamente las mismas cifras.
    """
    if "*" not in a and "*" not in b:
        return a == b
    if len(a) != len(b):
        visibles = a.replace("*", "")
        return "*" in a and "*" in b and visibles == b.replace("*", "") and _bastan(visibles)
    comunes = [(x, y) for x, y in zip(a, b, strict=True) if x != "*" and y != "*"]
    return all(x == y for x, y in comunes) and _bastan("".join(x for x, _ in comunes))


def _bastan(visibles: str) -> bool:
    cifras = sum(c.isdigit() for c in visibles)
    return len(visibles) >= _MIN_VISIBLES and cifras >= _MIN_CIFRAS_VISIBLES


# ── UTE member extraction ────────────────────────────────────────────────
#: Con frontera tras «UTE»: sin ella «UTECO SERVICIOS Y SISTEMAS SL» se leía
#: como una UTE de «CO SERVICIOS» y «SISTEMAS».
_UTE_PREFIX_RE = re.compile(
    r"^\s*U\.?\s*T\.?\s*E(?:\.|(?=[\s:\-]|$))\s*[:\-\s]*",
    flags=re.IGNORECASE,
)
_UTE_TAIL_PAREN_RE = re.compile(r"\s*\([^)]*\)\s*$")
_UTE_SPLIT_RE = re.compile(
    r"\s*(?:\s-\s|\s\u2013\s|\s\u2014\s|\s/\s|/|,\s|;\s|\sY\s|\sAND\s)\s*",
    flags=re.IGNORECASE,
)


def parse_ute_members(name: str | None) -> list[str]:
    """Extrae los miembros de una UTE a partir del campo ``nombre``.

    Acepta formatos como ``"UTE EMPRESA1 - EMPRESA2"``,
    ``"U.T.E. A, B y C"`` o ``"Ute A-B (Lote 3)"``.

    Devuelve una lista de nombres normalizados (vía :func:`normalize_company`),
    sin duplicados y conservando el orden de aparición. Lista vacía si no es
    una UTE o no se pueden extraer miembros.
    """
    if not name or not isinstance(name, str):
        return []
    raw = name.strip()
    if not _UTE_PREFIX_RE.match(raw):
        if not re.search(r"\bU\.?T\.?E\.?\s*$", raw, flags=re.IGNORECASE):
            return []
        body = re.sub(r"\bU\.?T\.?E\.?\s*$", "", raw, flags=re.IGNORECASE).strip(" ,.-")
    else:
        body = _UTE_PREFIX_RE.sub("", raw).strip()

    body = _UTE_TAIL_PAREN_RE.sub("", body).strip(" ,.-")
    if not body:
        return []

    parts = [p.strip(" ,.-") for p in _UTE_SPLIT_RE.split(body) if p and p.strip(" ,.-")]
    members: list[str] = []
    seen: set[str] = set()
    for p in parts:
        norm = normalize_company(p)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        members.append(norm)
    return members
