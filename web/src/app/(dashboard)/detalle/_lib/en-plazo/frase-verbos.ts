/** Los verbos que dicen de qué fecha se habla: «publicadas», «que cierran», «ganadas». Sobre texto ya sin tildes ni mayúsculas. */
import { DE_ANIO, DE_MES, DIA, DIA_SEMANA, LO_NUEVO, MES } from "./calendario";
import { NEGADO } from "./frase-negacion";

export type Fecha = "publicacion" | "cierre" | "adjudicacion";

/** Que alguien las ganó: «adjudicadas en 2025», «ganadas por Indra». Los ganados de una granja son otra cosa. */
export const ADJUDICADAS =
  "adjudicad[ao]s|adjudicaron|ganadas|ganados(?= (?:por|en (?:19|20)\\d\\d|est[ea]|hace) )|(?<=contratos )ganados";
/** De qué fecha se habla cuando la frase lo dice: «publicadas», «cerradas», «adjudicadas». */
export const PASADO = `publicad[ao]s?|publicaron|cerrad[ao]s|cerraron|${ADJUDICADAS}`;
/** Lo mismo sin decir de cuándo: «lo nuevo de SAP». «Las nuevas tecnologías» son otra cosa. */
export const LAS_NUEVAS = `${LO_NUEVO}|(?:(?:las|licitaciones) |(?<=^ ))nuevas(?= (?:de|en) | *$)`;
const VERBOS = `cierr[ae]n?|${PASADO}|nuev[ao]s|${LO_NUEVO}|salidas`;
export const DICHO = `(?:que )?(?:se )?(${VERBOS})`;
export const VERBO = `(?:${DICHO} )?`;
export const fechaDe = (verbo: string): Fecha =>
  /^(?:adjudic|ganad)/.test(verbo) ? "adjudicacion" : /^ci?err/.test(verbo) ? "cierre" : "publicacion";
/** «…adjudicadas a» alguien, «…ganadas por», detrás del verbo. */
export const A_ALGUIEN = /^\s+(?:solo\s+)?(?:al?|por)\s/;
/** Y el que dice quién las gana: «adjudicadas por» es quien adjudica. */
export const QUIEN_GANA = /^(?:adjudic[a-z]+\s+(?:solo\s+)?al?|ganad[ao]s\s+(?:solo\s+)?por)\s/;
/** Un verbo que lleva su propia fecha detrás no se la da a otra: «SAP en 2027 publicadas en diciembre». */
export const SU_FECHA = new RegExp(
  `^ (?:(?:en|el|del|hace|entre|desde|hasta|antes|de|los) )*(?:\\d|hoy|ayer|est[ea] |ultim|${MES}|${DIA_SEMANA})`,
);
/** «Lo nuevo de SAP hasta el 20»: el tope es del cierre, que lo que ha salido va hasta hoy. */
export const ES_TOPE = /^(?:hasta|antes|como tarde)(?![a-z])/;
/** «Cierran 15/1», «15/01/2027»: sin verbo ni año, «24/7» puede ser otra cosa. */
export const SUELTA = `(?:(?<=(?:${VERBOS}) )(?=\\d{1,2}[/-]\\d)|(?=\\d{1,2}[/-]\\d{1,2}[/-](?:\\d{4}|\\d\\d)(?!\\d)))`;

/** «Publicadas desde el lunes hasta el 20», con su «no» delante si lo lleva. */
export const DESDE_HASTA =
  `(?<![a-z\\d])${NEGADO}${VERBO}(?:desde|a partir|est[ea]) (?:[a-z\\d]+ ){1,6}?` +
  `hasta (?:el |la )?(?:${DIA}${DE_MES}${DE_ANIO}|[a-z]+(?: que viene)?)(?![a-z\\d])`;

/** Dónde empieza la fecha: el «no adjudicadas» de «no adjudicadas ayer» niega también que tengan ganadora, y se queda. */
export const laFecha = (trozo: string) => /^.*(?:adjudic[a-z]+|ganad[ao]s) +/.exec(trozo)?.[0].length ?? 0;
