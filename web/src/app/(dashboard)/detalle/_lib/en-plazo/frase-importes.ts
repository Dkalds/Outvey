/** Los importes de una frase: «más de 100 mil», «de 200.000 a 300.000», «medio millón». Funciones puras, sin React. */
import { conTramo, type Filtros, type Tramo } from "./filtros";
import { importeDicho, SUELO, TOPE, UNA_EN_LETRA } from "./frase-cifras";
import type { Comer } from "./frase-columnas";

/** «Con un presupuesto» delante de la cifra, que no se busca como texto. */
const DE_IMPORTE = "(?:(?:con |de )?(?:(?:un |el )?(?:presupuesto|importe|valor) ))?";
/** «Licencias 2026 a 2027»: un número suelto que puede ser un año, sin unidad ni moneda, no es un importe. */
const ANIO = String.raw`(?!(?:19|20)\d\d(?!\d|[.,]\d|\s*(?:mil|millon|millones|k|m|€|eur|euros)(?![a-z])))`;
const LETRA = `(?:(?:ciento|[a-z]+cientos|quinientos) )?${UNA_EN_LETRA}`;
/** «Doscientos cincuenta mil», «medio millón»: en letra, solo con su unidad detrás, o con la de «entre dos y tres millones». */
const EN_LETRA = `medio(?= millon)|${LETRA}(?= (?:(?:y|a) ${LETRA} )?(?:mil|millon|millones)(?![a-z]))`;
const CIFRA = String.raw`(\d[\d.,]*|${EN_LETRA})\s*(mil(?!l)|k|(?:millones|millon)(?: y medio)?|m)?(?:\s*(€|euros|eur))?(?![a-z\d])`;
const IMPORTE = `${ANIO}${CIFRA}`;
const AGRUPADA = String.raw`\d{1,3}(?:\.\d{3})+`;
/** «500.000» o «500000»: un importe se dice redondo. Con ocho cifras seguidas, un código CPV también lo es. */
const ENTERA = new RegExp(`^(?:${AGRUPADA}|\\d{2,4}000)[.,]?$`);
/** «ISO 20000», «expediente 300000», «2025/150000»: el número de otra cosa. */
const DE_OTRA_COSA =
  "(?<!(?<![a-z])(?:iso|iec|une|norma|expediente|postal|cp|codigo|numero|referencia|ref)[ .:/-]{1,2}|[/-])";
/** Ahí acaba lo que se cuenta: «1 millón de registros» y «de 1.500 a 3.000 usuarios» no son dinero. */
const SIN_COSA = "(?= *(?:$|[,;¬)]|(?:y|e|o|u|en|con|sin|que|pero) ))";

/** El mismo lector que el del campo del importe. La coma de «100.000,» es de la frase. */
const importe = (cifra: string, unidad = ""): number => importeDicho(`${cifra.replace(/[.,]+$/, "")} ${unidad}`) ?? NaN;

/** Por debajo de mil euros y sin unidad es un número cualquiera: «menos de 3 técnicos». */
const esImporte = (v: number, unidad: string | undefined) => Number.isFinite(v) && (!!unidad || v >= 1000);

/** Los filtros con los importes que se dicen. `comer` tapa lo que se lee. */
export function leerImportes(comer: Comer, filtros: Filtros): Filtros {
  let leidos = filtros;
  const poner = (tramo: Tramo) => {
    leidos = conTramo(leidos, "importe", tramo);
  };
  // Primero lo largo: «entre» antes que «más de».
  // Sin el «entre», solo una unidad o una moneda dicen que es dinero: «expediente 1234-5678», «1500 a 3000 usuarios».
  const rango =
    (conEntre: boolean) =>
    (niega: boolean, ...[a, ua, moneda, b, ub, otra]: string[]) => {
      const pareceAnio = [a, b].some((n) => /^(19|20)\d\d$/.test(n));
      const esDinero = ua || moneda || ub || otra || (conEntre && !pareceAnio);
      const [desde, hasta] = [importe(a, ua || ub), importe(b, ub)];
      if (niega || !esDinero || !esImporte(hasta, ub)) return false;
      poner([Math.min(desde, hasta), Math.max(desde, hasta)]);
    };
  comer(`${DE_IMPORTE}(?:de )?entre ${CIFRA} y ${CIFRA}`, rango(true));
  // «De 100 a 300 mil euros», sin el «entre».
  comer(`${DE_IMPORTE}(?:de )?${CIFRA}(?: a | ?[-–] ?)${CIFRA}`, rango(false));
  // «De 200.000 a 300.000»: con los puntos de los miles se ve que es dinero.
  comer(
    `${DE_IMPORTE}(?:del? |desde )?(${AGRUPADA})(?: al? | hasta | ?[-–] ?)(${AGRUPADA})${SIN_COSA}`,
    (niega, a, b) => rango(true)(niega, a, "", "", b, "", ""),
  );
  /** «No más de 100 mil» es «hasta 100 mil», y «no menos de», «desde». */
  const limite = (esTope: boolean) => (niega: boolean, n: string, u: string) => {
    const v = importe(n, u);
    if (!esImporte(v, u)) return false;
    const [desde, hasta] = leidos.tramos.importe;
    poner(esTope !== niega ? [desde, v] : [v, hasta]);
  };
  comer(`${DE_IMPORTE}(?:de )?(?:${SUELO}) ?${IMPORTE}`, limite(false));
  comer(`${DE_IMPORTE}(?:de )?(?:${TOPE}) ?${IMPORTE}`, limite(true));
  // «SAP 500.000», sin decir si es el suelo o el tope: de ahí para arriba, que se ve antes de aplicarlo.
  comer(
    // Sin el «de» de delante, que lo soltaría de lo que se niega: «sin una exigencia de 100.000».
    `(?:(presupuesto|importe|valor) (?:de )?)?${DE_OTRA_COSA}${IMPORTE}(?:(${SIN_COSA})|)`,
    (niega, dicho, n, u, moneda, acaba) => {
      const v = importe(n, u);
      // Hasta «8k» es una pantalla.
      const esClaro = dicho || /^mi/.test(u ?? "") || (u === "k" && v >= 10_000) || ENTERA.test(n);
      const esDinero = moneda || (esClaro && (acaba != null || /[.,]$/.test(n)));
      if (niega || !esDinero || !(v >= 1000) || leidos.tramos.importe.some((lado) => lado != null)) return false;
      poner([v, null]);
    },
  );
  return leidos;
}
