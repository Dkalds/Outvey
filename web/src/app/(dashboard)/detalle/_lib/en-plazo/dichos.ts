/**
 * Cómo se dicen al escribir los valores de las columnas que no se entienden por su nombre a secas: «defensa»
 * puede ser un texto, y «ministerio de defensa», no. Lo primero de cada lista es lo que escribe el campo al
 * completarlo. Lo que dos valores comparten («pliegos») es de los dos. Funciones puras.
 */
import type { Dimension } from "./filtros";

type Dichos = (nombre: string, valor: string) => readonly string[];

const DE_SECTOR: Readonly<Record<string, string>> = {
  sanidad: "sector sanitario",
  educacion: "sector educativo",
  energia: "sector energético",
};

export const DICHOS: Partial<Record<Dimension, Dichos>> = {
  estimada: (nombre) => [`parecen de ${nombre}`, `parece de ${nombre}`],
  // «CPV 72» y los códigos enteros los lee `leerColumnas`.
  cpv: (_, grupo) => [`CPV ${grupo}`],
  // «Ministerio de Justicia» es también el de la Presidencia, Justicia y Relaciones con las Cortes.
  ministerio: (_, ministerio) => [
    ministerio,
    ...ministerio
      .replace(/^Ministerio (?:de la |del |de |para la |para el )/, "")
      .split(/, | y (?:de la |del |de |el |la )?/)
      .flatMap((cartera) =>
        ["", "de ", "de la ", "del ", "para la ", "para el "].map((enlace) => `ministerio ${enlace}${cartera}`),
      ),
  ],
  sector: (nombre, sector) => [
    `sector ${nombre}`,
    ...["de", "de la", "de las", "del"].map((enlace) => `sector ${enlace} ${nombre}`),
    ...(DE_SECTOR[sector] ? [DE_SECTOR[sector]] : []),
  ],
  // «Urgencias» no: son las de un hospital.
  tramitacion: (nombre) => [
    ...["tramitación", "tramitación de", "trámite"].map((tramite) => `${tramite} ${nombre.toLowerCase()}`),
    ...(nombre === "Urgente" ? ["urgente", "urgentes", "tramitación de urgencia", "trámite de urgencia"] : []),
  ],
  garantia: (nombre) =>
    [nombre, nombre.replace("%", " %")].flatMap((pct) =>
      ["garantía del", "garantía de", "garantía definitiva del", "garantía definitiva de"].map(
        (con) => `${con} ${pct}`,
      ),
    ),
  certificaciones: (_, norma) => {
    if (norma === "Otras") return ["otras certificaciones"];
    // «Sin certificaciones» lo lee `leerColumnas`.
    if (norma === "ninguna") return [];
    if (norma === "ENS") return [norma, "Esquema Nacional de Seguridad"];
    const [, numero] = /^ISO (.+)$/.exec(norma) ?? [];
    if (!numero) return [norma];
    const comoIso = ["ISO ", "ISO", "ISO-", "ISO/IEC ", "ISO IEC "].map((iso) => `${iso}${numero}`);
    return [...comoIso, ...["UNE-EN ", "UNE-", "UNE "].flatMap((une) => comoIso.map((iso) => `${une}${iso}`))];
  },
  pliegos: (_, pliegos) =>
    ({
      leidos: ["pliegos leídos", "pliego leído", "pliegos publicados", "pliegos"],
      publicados: [
        ...["pliegos sin leer", "pliegos no leídos", "pliegos publicados, sin leer", "pliegos publicados", "pliegos"],
      ],
      sin_publicar: ["pliegos sin publicar"],
    })[pliegos] ?? [],
  // Las siglas no son otra cosa; «Galicia» y «Euskadi», sin más, son la comunidad.
  portal: (nombre) => [`portal ${nombre}`, `portal de ${nombre}`, ...(/^[A-Z]+$/.test(nombre) ? [nombre] : [])],
  anterior: (nombre) => [
    ...["convocatoria anterior", "anterior", "repiten una", "repiten una convocatoria"].map(
      (otra) => `${otra} ${nombre.toLowerCase()}`,
    ),
    "convocatoria anterior fallida",
    "relanzadas",
    "relicitadas",
  ],
  pyme: (_, pyme) =>
    pyme === "si"
      ? ["ganadas por pymes", "ganadas por una pyme", "adjudicadas a pymes", "adjudicadas a una pyme"]
      : ["ganadas por grandes empresas", "ganadas por una gran empresa", "adjudicadas a grandes empresas"],
};

/** Lo que se escribe en el campo para pedir un valor, que se vuelve a leer como ese valor. */
export const comoSeEscribe = (d: Dimension, nombre: string, valor: string): string =>
  DICHOS[d]?.(nombre, valor)[0] ?? nombre;
