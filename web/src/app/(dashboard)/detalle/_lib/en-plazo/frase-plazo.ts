/** Qué licitaciones pide una frase: las abiertas, las cerradas o todas. Sobre texto ya sin tildes ni mayúsculas. */
import type { Plazo } from "@/lib/plazo-licitaciones";
import { leerFechas } from "./frase-fechas";
import { NIEGA, noDetras, type Trozo } from "./frase-negacion";
import { ADJUDICADAS } from "./frase-verbos";

/** «También las cerradas»: esas además de las que hay. */
const TAMBIEN = "(?<![a-z])(?:tambien|ademas|inclu[a-z]+)(?: (?:de|con|las))* ";
const ADEMAS = new RegExp(`${TAMBIEN}$`);
/** Cómo acabaron: también solo pueden estar cerradas. «Que repiten una desierta» son las de ahora. */
const ACABADAS = "(?<!repiten )(?:desiert[ao]s|anulad[ao]s|desistid[ao]s|resuelt[ao]s)";
/** «También las anuladas» no son solo ellas: entre todas ya están. */
const ADEMAS_ACABADAS = new RegExp(`${TAMBIEN}${ACABADAS}(?![a-z])`, "g");
export const sinLasDeMas = (texto: string) =>
  texto.replace(ADEMAS_ACABADAS, (todo, donde: number) =>
    NIEGA.test(texto.slice(0, donde)) ? todo : " ".repeat(todo.length),
  );
const PLAZOS = `abiertas|cerrad[ao]s|cerraron|${ADJUDICADAS}|(?<=(?:^|[^a-z])sin )adjudica(?:r|tario)|${ACABADAS}`;

/** El plazo que se nombra. «Adjudicadas» y «anuladas» valen entre todas; «cerradas», no. */
export function plazoDicho(texto: string, hoy: number, actual: Plazo, detras: readonly Trozo[]): Plazo | null {
  // «Abiertos» no: son los procedimientos.
  const vistos = texto.matchAll(new RegExp(`(?<![a-z])(?:${PLAZOS})(?![a-z])`, "g"));
  const dichos = [...vistos].map(({ 0: dicho, index }): Plazo | null => {
    const antes = texto.slice(0, index);
    const niega = NIEGA.test(antes) || noDetras(texto, index, detras) > 0;
    const acabadas = /^(?:desiert|anulad|desistid|resuelt)/.test(dicho);
    if (acabadas && !niega && ADEMAS.test(antes)) return "todas";
    if (acabadas) return niega || actual === "todas" ? null : "cerradas";
    if (/^(?:adjudic|ganad)/.test(dicho)) return actual === "todas" ? null : "cerradas";
    // «Menos las cerradas este año» niega la fecha, no que hayan cerrado.
    if (niega && leerFechas(texto, hoy, actual, detras).conFecha(index)) return null;
    if (!niega && ADEMAS.test(antes)) return "todas";
    return (dicho === "abiertas") !== niega ? "abiertas" : "cerradas";
  });
  const lasDos = dichos.includes("abiertas") && dichos.includes("cerradas");
  return lasDos || dichos.includes("todas") ? "todas" : (dichos[0] ?? null);
}
