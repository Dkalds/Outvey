/** Los nombres que entiende el campo de Licitaciones y cómo se completan mientras se escriben. Funciones puras. */
import { foldText } from "@/lib/utils";
import { DICHOS } from "./dichos";
import type { Dimension } from "./filtros";

/** Un nombre que se reconoce y el valor al que lleva. */
export interface Termino {
  d: Dimension;
  valor: string;
  nombre: string;
}

/** Cómo se dicen de otra manera las categorías que nadie nombra entera. */
const OTROS_NOMBRES: Readonly<Record<string, readonly string[]>> = {
  CIBERSEGURIDAD: ["ciber", "seguridad informática"],
  CLOUD_INFRA: ["cloud", "nube", "redes"],
  MICROSOFT: ["microsoft", "azure", "dynamics"],
  DATOS_IA: ["datos", "inteligencia artificial", "ia"],
  DESARROLLO: ["desarrollo", "software"],
  GIS: ["gis", "geoinformación"],
  RRHH_NOMINA: ["rrhh", "nómina", "nóminas", "recursos humanos"],
  PUESTO_TRABAJO: ["puesto de trabajo"],
  ERP: ["erp"],
  CRM: ["crm"],
  Cataluña: ["catalunya"],
  "País Vasco": ["euskadi"],
  "Comunitat Valenciana": ["comunidad valenciana"],
  "Comunidad Valenciana": ["comunitat valenciana"],
  "Comunidad de Madrid": ["madrid"],
  Baleares: ["islas baleares", "illes balears"],
  Canarias: ["islas canarias"],
  // Los códigos con nombre, por su nombre: un «9» es un procedimiento o un tipo de contrato.
  "Abierto simplificado": ["simplificado"],
  "Abierto simplificado abreviado": ["simplificado abreviado", "supersimplificado"],
  Anulada: ["anuladas", "anulados"],
  Resuelta: ["resueltas", "resueltos"],
};

/** Los términos de unos valores, con su nombre y los otros que se le dan. */
export function terminosDe(d: Dimension, valores: readonly { valor: string; nombre: string }[]): Termino[] {
  return valores.flatMap(({ valor, nombre }) =>
    (DICHOS[d]?.(nombre, valor) ?? [nombre, ...(OTROS_NOMBRES[valor] ?? OTROS_NOMBRES[nombre] ?? [])]).map((n) => ({
      d,
      valor,
      nombre: foldText(n.normalize("NFC")),
    })),
  );
}

/** Los de dos listas, sin repetir ninguno. */
export const juntarTerminos = (unos: readonly Termino[], otros: readonly Termino[]): Termino[] => [
  ...new Map([...unos, ...otros].map((termino) => [Object.values(termino).join("|"), termino])).values(),
];

/** Lo que se escribe alrededor de un filtro y no se busca como texto. */
export const PALABRAS_VACIAS: ReadonlySet<string> = new Set(
  (
    "de del la el los las en y e o u ni con que para por a al un una unos unas mas menos sin no pero solo solamente ademas " +
    "excepto exceptuando salvo fuera quitando quita quitar excluye excluyendo excluir tampoco lo esta estan son ha han " +
    "haya hayan sido fue fueron incluir incluye incluyas licitaciones licitacion concursos concurso contratos contrato abiertas abiertos " +
    "cerradas cerrados cerraron se adjudicadas adjudicados adjudicaron ganadas publicadas publicados publicaron " +
    "euros eur € cierran cierren cierra cierre plazo antes hasta desde sobre entre tambien sea sean este esten " +
    "nada busco quiero dame ver contar me interesa interesan incluya incluyan incluyendo incluidas " +
    "presupuesto importe valor superior inferior procedimiento tenga tengan tiene tienen si " +
    "excepcion aparte distinta distintas distinto distintos descarta descartar evita evitar nunca ningun ninguna ninguno"
  ).split(" "),
);
/** Si una palabra dice algo por sí sola. */
export const dice = (palabra: string): boolean => !PALABRAS_VACIAS.has(palabra) && /[a-z\d]/.test(palabra);

/** Los que también pueden ser de lo que trata el contrato: «adecuación al ENS», «atención urgente», «redacción de pliegos». */
export const puedeSerObjeto = ({ d, nombre }: Termino): boolean =>
  d === "certificaciones" || nombre === "urgente" || nombre === "pliegos";

/** Si lo que hay en `inicio` cuelga de una palabra que no es ningún filtro. «SAP urgente» no: SAP lo es. */
export function deOtraCosa(texto: string, inicio: number, terminos: readonly Termino[]): boolean {
  const antes = /([a-z\d]+) (?:(?:del?|al?|el|la|los|las|para) )*$/.exec(texto.slice(0, inicio));
  if (!antes || !dice(antes[1])) return false;
  const hasta = texto.slice(0, antes.index + antes[1].length);
  return !terminos.some(({ nombre }) => hasta.endsWith(nombre) && !/[a-z\d]/.test(hasta.at(-nombre.length - 1) ?? " "));
}

/** Un valor que completa el final de la frase, y desde dónde lo sustituye: «SAP en Mad» → Madrid. */
export interface Propuesta {
  d: Dimension;
  valor: string;
  desde: number;
}

/** Con qué se puede acabar lo que se está escribiendo. Delante, lo que empieza así y lo que `peso` dice que más sale. */
export function completar(
  frase: string,
  terminos: readonly Termino[],
  peso: (termino: Termino) => number,
  tope = 5,
): Propuesta[] {
  const texto = frase.normalize("NFC");
  const plegado = foldText(texto);
  if (plegado.length !== texto.length) return [];
  const propuestas = new Map<string, Propuesta & { empieza: boolean; peso: number }>();
  for (const { index: desde } of plegado.matchAll(/(?<=^|[\s,;])[a-z\d]/g)) {
    const final = plegado.slice(desde);
    if (final.length < 2 || PALABRAS_VACIAS.has(final.split(" ")[0])) continue;
    /** Lo que ya está dicho entero con otro de sus nombres: con «urgente» no falta «tramitación urgente». */
    const yaDicho = new Set(terminos.flatMap(({ d, valor, nombre }) => (nombre === final ? [`${d}:${valor}`] : [])));
    for (const termino of terminos) {
      const { d, valor, nombre } = termino;
      const clave = `${d}:${valor}`;
      const empieza = nombre.startsWith(final);
      // El trozo más largo que case manda: «ayuntamiento de ma» antes que «ma».
      if (propuestas.has(clave) || yaDicho.has(clave) || !(empieza || nombre.includes(` ${final}`))) continue;
      propuestas.set(clave, { d, valor, desde, empieza, peso: peso(termino) });
    }
    // «Ministerio de defensa» ya se entiende: su «defensa» no pide además el sector.
    if (yaDicho.size) break;
  }
  return [...propuestas.values()]
    .sort((a, b) => a.desde - b.desde || Number(b.empieza) - Number(a.empieza) || b.peso - a.peso)
    .slice(0, tope)
    .map(({ d, valor, desde }) => ({ d, valor, desde }));
}
