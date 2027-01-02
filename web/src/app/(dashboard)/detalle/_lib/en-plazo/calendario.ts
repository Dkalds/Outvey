/** Los días que se nombran al escribir: «el 15 de enero», «el viernes». Van en días desde 1970. Funciones puras. */
import { diaDeNumero } from "./filtros";
import { limiteDe, NUMERO } from "./frase-cifras";

/** «Lo nuevo de esta semana»: lo que ha salido. El «suministro de novedades editoriales» es otra cosa. */
export const LO_NUEVO = "lo (?:mas )?(?:nuevo|reciente)|lo ultimo|(?<!(?<![a-z])de (?:las )?)(?:las )?novedades";
/** «Lo nuevo de la semana», que es esta. */
const DE_AHORA = `(?<=(?<![a-z])(?:${LO_NUEVO}|las nuevas) de(?:l| la) )`;
const MESES = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre";
const MES_CORTO = "ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic";
/** Patrones para una expresión regular, sobre texto ya sin tildes ni mayúsculas. */
export const MES = `(${MESES}|${MES_CORTO})`;
/** El día de un mes, y el mes detrás: «15 de enero», «15 enero», «15/1», «15-01». */
export const DIA = "(0?[1-9]|[12]\\d|3[01])";
export const DE_MES = `(?:(?: de)? (?=[a-z])|[/-](?=\\d))(${MESES}|${MES_CORTO}|1[0-2]|0?[1-9])`;
/** «Desde el 15 de enero», y en cifras también sin el artículo: «desde 15/01». */
const EN_CIFRAS = "(?= +\\d{1,2}[/-]\\d)";
export const EL = `(?: el|${EN_CIFRAS})`;
export const DEL = `de(?:l|${EN_CIFRAS})`;
export const AL = `a(?:l|${EN_CIFRAS})`;
/** «El 15 de marzo de 2024», «15/03/24»: el año, si se dice. */
export const DE_ANIO = "(?:(?: del? |[/-])((?:19|20)\\d\\d|(?<=[/-])\\d\\d))?";
export const elAnio = (dicho: string) => Number(dicho) + (dicho.length === 2 ? 2000 : 0);
const DIAS_SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"];
export const DIA_SEMANA = `(${DIAS_SEMANA.join("|")})`;

const CON_SU_FECHA = new RegExp(`(?<![a-z\\d])${DIA_SEMANA},?(?= ${DIA}${DE_MES}(?![a-z\\d]))`, "g");
/** «El viernes 15 de enero»: manda la fecha. */
export const sinDiaDeMas = (texto: string) => texto.replace(CON_SU_FECHA, (todo) => " ".repeat(todo.length));

const ALREDEDOR = ["ayer", "hoy", "manana"];
export const DE_HOY = `(${ALREDEDOR.join("|")})`;
/** A cuántos días está de hoy: «ayer», -1. */
export const deHoy = (dia: string) => ALREDEDOR.indexOf(dia) - 1;

const EN_DIAS: readonly (readonly [string, number])[] = [
  ["dia", 1],
  ["semana", 7],
  ["quincena", 15],
  ["mes", 365 / 12],
  ["trimestre", 365 / 4],
  ["semestre", 365 / 2],
  ["ano", 365],
];
/** En lo que se cuenta un plazo. */
export const UNIDAD = "(dias?|semanas?|quincenas?|mes(?:es)?|trimestres?|semestres?|anos?)";
/** «Del mes», «de enero», «de 2026»: de cuándo es «la última semana». */
export const DE_CUANDO = `(?: del? (?:mes|trimestre|semestre|ano|${MES}|(?:19|20)\\d\\d))`;
/** «A finales de mes», «el último trimestre de 2026», «en unos días»: un plazo que no se sabe leer. */
const TIEMPO =
  `(?:(?:a |en |de )?(?:(?:principios|comienzos|mediados|final(?:es)?) del? (?:${UNIDAD}|${MES})|fin(?:es)? del? (?!semana)(?:${UNIDAD}|${MES}))` +
  `|(?:(?:en|de) )?(?:el |l[ao]s? )?(?:primer[oa]?|segund[oa]|tercer[oa]?|cuarto|proxim[oa]s?|ultim[oa]s?) (?:${NUMERO} )?${UNIDAD}` +
  `|(?:en |dentro de |hace )(?:un par de|unos|unas|pocos|pocas|varios|varias) ${UNIDAD}` +
  `|(?:un[oa]? |\\d+ )?${UNIDAD} y medi[oa])${DE_CUANDO}*`;
const LIMITE = "(?:antes|despues|hasta|desde|a partir)";
const CON_BARRAS = "\\d{1,2}(?:/\\d{1,2}(?:/\\d{2,4})?|[.-]\\d{1,2}[.-]\\d{2,4})";
/** Lo que es una fecha y no se sabe cuál. Tampoco un día sin mes, «antes del 15», ni «el 45/13». */
export const SIN_LEER =
  `(?:${LIMITE} )?(?:(?:del?|el) )*${TIEMPO}|(?:${LIMITE} |entre )?(?:del?|el) ${CON_BARRAS}` +
  `|${LIMITE} ${CON_BARRAS}|${LIMITE} (?:del|el) \\d{1,2}(?! ?[%€]|[/.-]\\d)`;
export const diasDe = (n: number, unidad: string) =>
  Math.round(n * EN_DIAS.find(([nombre]) => unidad.startsWith(nombre))![1]);

/** El número de un mes, desde 0. */
export const numeroMes = (mes: string) =>
  /^\d/.test(mes) ? Number(mes) - 1 : MESES.split("|").findIndex((m) => m.startsWith(mes.slice(0, 3)));

/** El primer día de un mes (0, enero); los meses que no caben en el año corren al siguiente. */
export const primerDiaDeMes = (anio: number, mes = 0) => Date.UTC(anio, mes) / 86_400_000;

/**
 * El primer «15 de enero» desde `primero`: los plazos miran adelante, y uno que ya pasó es el del año
 * siguiente. El 31 de febrero, que no existe, es `NaN`.
 */
export function diaDelMes(dia: string, mes: string, primero: number): number {
  if (Number.isNaN(primero)) return NaN;
  const anio = Number(diaDeNumero(primero).slice(0, 4));
  const en = (a: number) => {
    const suyo = primerDiaDeMes(a, numeroMes(mes)) + Number(dia) - 1;
    return suyo < primerDiaDeMes(a, numeroMes(mes) + 1) ? suyo : NaN;
  };
  return en(anio) < primero ? en(anio + 1) : en(anio);
}

/** De qué día a qué día va «enero»: el del año que se dice; si no, el último que hubo o, hacia delante, el que viene. */
export function mesDicho(nombre: string, cual: string | undefined, hoy: number, atras: boolean): [number, number] {
  const [anio, actual] = diaDeNumero(hoy).split("-").map(Number);
  const mes = numeroMes(nombre);
  const cercano = atras ? anio - Number(mes >= actual) : anio + Number(mes < actual - 1);
  const suyo = cual ? elAnio(cual) : cercano;
  return [primerDiaDeMes(suyo, mes), primerDiaDeMes(suyo, mes + 1) - 1];
}

/** Lo que dura un plazo de varios días: por dónde se corta y si se queda lo de después. Un «no» se queda con el otro lado. */
export function corteDe(
  dia: number,
  { limite, cuando, no, o }: Readonly<Record<"limite" | "cuando" | "no" | "o", string | undefined>>,
): [corte: number, despues: boolean] {
  const oMas = o === " o mas";
  const { suelo, salta } = limite ? limiteDe(limite) : { suelo: oMas, salta: false };
  // «Más de 15 días» empieza en el 16, y «menos de 15» acaba en el 14.
  const incluido = limite ? suelo === salta : cuando !== "antes de " && !oMas;
  return [incluido ? dia + 1 : dia, suelo !== Boolean(no)];
}

/** El primer «viernes» desde `primero`, él incluido. El día 0 fue jueves. */
export const diaDeLaSemana = (nombre: string, primero: number) =>
  primero + ((((DIAS_SEMANA.indexOf(nombre) - 3 - primero) % 7) + 7) % 7);

/** Domingo de la semana de un día: la semana empieza en lunes. */
export const finDeSemana = (dia: number) => dia + (6 - ((((dia + 3) % 7) + 7) % 7));

/** Lo que se nombra sin cifras, «hoy», «esta semana», «el trimestre que viene», y de qué día a qué día va. */
export function periodos(hoy: number): (readonly [cuando: string, desde: number, hasta: number])[] {
  const [anio, mes] = diaDeNumero(hoy).split("-").map(Number);
  const domingo = finDeSemana(hoy);
  const MESES_QUE_DURA = { mes: 1, trimestre: 3, semestre: 6, ano: 12 };
  return [
    // Primero lo largo: «pasado mañana» antes que «mañana».
    ["(?:ayer (?:y|u|a) hoy|hoy (?:y|o) ayer)", hoy - 1, hoy],
    ["hoy (?:y|o|a) manana", hoy, hoy + 1],
    ["ayer", hoy - 1, hoy - 1],
    ["hoy", hoy, hoy],
    ["pasado manana", hoy + 2, hoy + 2],
    ["manana", hoy + 1, hoy + 1],
    ["(?:fin de semana que viene|proximo fin de semana)", domingo + 6, domingo + 7],
    ["(?:fin de semana pasado|pasado fin de semana)", domingo - 8, domingo - 7],
    ["(?:(?:este|el) |(?<=del ))fin de semana", domingo - 1, domingo],
    [`(?:esta semana|${DE_AHORA}semana(?! (?:pasada|que)))`, domingo - 6, domingo],
    ["(?:semana que viene|proxima semana)", domingo + 1, domingo + 7],
    ["(?:semana pasada|pasada semana)", domingo - 13, domingo - 7],
    ...Object.entries(MESES_QUE_DURA).flatMap(([nombre, n]) => {
      const primero = mes - 1 - ((mes - 1) % n);
      const entero = (cuando: string, cual: number) =>
        [cuando, primerDiaDeMes(anio, primero + cual * n), primerDiaDeMes(anio, primero + (cual + 1) * n) - 1] as const;
      return [
        entero(`(?:este ${nombre}|${DE_AHORA}${nombre}(?! (?:pasado|que)))`, 0),
        entero(`(?:${nombre} que viene|proximo ${nombre})`, 1),
        entero(`(?:${nombre} pasado|pasado ${nombre})`, -1),
      ];
    }),
  ];
}
