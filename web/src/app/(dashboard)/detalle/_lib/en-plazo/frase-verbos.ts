/** Los verbos que dicen de qué fecha se habla: «publicadas», «que cierran», «ganadas». Sobre texto ya sin tildes ni mayúsculas. */
import { DIA_SEMANA, MES } from "./calendario";

export type Fecha = "publicacion" | "cierre" | "adjudicacion";

/** Que alguien las ganó: «adjudicadas en 2025», «ganadas por Indra». El ganado, sin su «por», es otra cosa. */
export const ADJUDICADAS = "adjudicad[ao]s|adjudicaron|ganadas|ganados(?= por )";
/** De qué fecha se habla cuando la frase lo dice: «publicadas», «cerradas», «adjudicadas». */
export const PASADO = `publicad[ao]s?|publicaron|cerrad[ao]s|cerraron|${ADJUDICADAS}`;
/** «Lo nuevo de esta semana»: lo que ha salido. */
export const LO_NUEVO = "lo (?:mas )?(?:nuevo|reciente)|lo ultimo|(?:las )?novedades";
const VERBOS = `cierr[ae]n?|${PASADO}|nuev[ao]s|${LO_NUEVO}|salidas`;
export const DICHO = `(?:que )?(?:se )?(${VERBOS})`;
export const VERBO = `(?:${DICHO} )?`;
export const fechaDe = (verbo: string): Fecha =>
  /^(?:adjudic|ganad)/.test(verbo) ? "adjudicacion" : /^ci?err/.test(verbo) ? "cierre" : "publicacion";
/** «…adjudicadas a» alguien, «…ganadas por», detrás del verbo. */
export const A_ALGUIEN = /^\s+(?:solo\s+)?(?:al?|por)\s/;
/** Un verbo que lleva su propia fecha detrás no se la da a otra: «SAP en 2027 publicadas en diciembre». */
export const SU_FECHA = new RegExp(
  `^ (?:(?:en|el|del|hace|entre|desde|hasta|antes|de|los) )*(?:\\d|hoy|ayer|est[ea] |ultim|${MES}|${DIA_SEMANA})`,
);
/** «Cierran 15/1», «15/01/2027»: sin verbo ni año, «24/7» puede ser otra cosa. */
export const SUELTA = `(?:(?<=(?:${VERBOS}) )(?=\\d{1,2}[/-]\\d)|(?=\\d{1,2}[/-]\\d{1,2}[/-](?:\\d{4}|\\d\\d)(?!\\d)))`;

/** Dónde empieza la fecha: el «no adjudicadas» de «no adjudicadas ayer» niega también que tengan ganadora, y se queda. */
export const laFecha = (trozo: string) => /^.*(?:adjudic[a-z]+|ganad[ao]s) +/.exec(trozo)?.[0].length ?? 0;
