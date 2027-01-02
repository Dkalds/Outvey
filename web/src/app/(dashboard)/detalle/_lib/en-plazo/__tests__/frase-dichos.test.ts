import { describe, expect, it } from "vitest";
import type { Plazo } from "@/lib/plazo-licitaciones";
import { DIMENSION } from "../catalogo";
import { comoSeEscribe, DICHOS } from "../dichos";
import { diaDeNumero, DIMENSIONES, SIN_DATO, SIN_FILTROS, type Dimension } from "../filtros";
import { leerFrase } from "../frase";
import { completar, terminosDe, type Termino } from "../terminos";
import { HOY } from "./fixtures";

const de = (d: Dimension, ...valores: (string | readonly [string, string])[]): Termino[] =>
  terminosDe(
    d,
    valores.map((v) => (typeof v === "string" ? { valor: v, nombre: v } : { valor: v[0], nombre: v[1] })),
  );
const [DEFENSA, JUSTICIA, PRESIDENCIA] = [
  "Ministerio de Defensa",
  "Ministerio de Justicia",
  "Ministerio de la Presidencia, Justicia y Relaciones con las Cortes",
];
const TERMINOS = [
  ...de("tecnologia", "SAP", ["ORACLE", "Oracle"]),
  ...de("ccaa", "Galicia", "Aragón"),
  ...de("tipo", ["2", "Servicios"]),
  ...de("tramitacion", ["1", "Ordinaria"], ["2", "Urgente"]),
  ...de("ministerio", DEFENSA, JUSTICIA, PRESIDENCIA),
  ...de("sector", ["sanidad", "Sanidad"], ["educacion", "Educación"], ["defensa", "Defensa"]),
  ...de("certificaciones", "ISO 27001", "ISO 9001", "ISO 20000", "ENS", "Otras", "ninguna"),
  ...de("cpv", ["721", "Consultoría"], ["726", "Apoyo"], ["480", "Paquetes de software"]),
  ...de("pliegos", "leidos", "publicados", "sin_publicar"),
  ...de("portal", ["ted", "TED"], ["galicia_rss", "Galicia"]),
  ...de("anterior", ["desierta", "Desierta"], ["anulada", "Anulada"]),
  ...de("pyme", "si", "no"),
  ...de("estado", ["ANUL", "Anulada"], ["RES", "Resuelta"]),
  ...de("garantia", ["5", DIMENSION.garantia.rotulo!("5", { meta: undefined, gruposCpv: new Map() })]),
  ...de("adjudicatario", ["accenture", "Accenture SL"], ["indra", "Indra Sistemas SA"]),
];
const lee = (frase: string, plazo: Plazo = "abiertas") => leerFrase(frase, TERMINOS, HOY, plazo);

describe("nombrar lo que hay en cualquier columna", () => {
  it("todas las columnas de valores tienen cómo pedirse escribiendo", () => {
    // Estas tres las lee `leerColumnas`: «con prórroga», «acuerdo marco», «fondos europeos».
    const conFrase: Dimension[] = ["sistema", "prorroga", "fondos"];
    const mudas = DIMENSIONES.filter((d) => !DIMENSION[d].seEscribe && !DICHOS[d] && !conFrase.includes(d));
    expect(mudas).toEqual([]);
  });

  it.each([
    ["tramitación urgente", "tramitacion", ["2"], []],
    ["SAP urgentes", "tramitacion", ["2"], []],
    ["sin tramitación urgente", "tramitacion", [], ["2"]],
    ["contratos del ministerio de defensa", "ministerio", [DEFENSA], []],
    ["SAP fuera del ministerio de defensa", "ministerio", [], [DEFENSA]],
    // Hay dos que se llaman así, y ninguno sobra.
    ["ministerio de justicia", "ministerio", [JUSTICIA, PRESIDENCIA], []],
    ["sector sanitario", "sector", ["sanidad"], []],
    ["del sector de la educación", "sector", ["educacion"], []],
    ["con ISO 27001", "certificaciones", ["ISO 27001"], []],
    ["que pidan certificación ISO/IEC 27001", "certificaciones", ["ISO 27001"], []],
    ["que no exijan ISO27001", "certificaciones", [], ["ISO 27001"]],
    ["que no pidan ISO 27001 ni ISO 9001", "certificaciones", [], ["ISO 27001", "ISO 9001"]],
    ["esquema nacional de seguridad", "certificaciones", ["ENS"], []],
    ["sin certificaciones", "certificaciones", ["ninguna"], []],
    // La división entera, con sus ceros o sin ellos, y el grupo de un código concreto.
    ["CPV 72", "cpv", ["721", "726"], []],
    ["cpv 72000000-5", "cpv", ["721", "726"], []],
    ["cpv 72600000-6", "cpv", ["726"], []],
    ["cpv 72600000 y 48000000", "cpv", ["726", "480"], []],
    ["sin CPV 48 o 72", "cpv", [], ["721", "726", "480"]],
    ["ISO 20000", "certificaciones", ["ISO 20000"], []],
    ["con ISO 27001 o ISO 20000", "certificaciones", ["ISO 27001", "ISO 20000"], []],
    ["ISO 27001:2022", "certificaciones", ["ISO 27001"], []],
    ["que pidan ENS e ISO 27001", "certificaciones", ["ENS", "ISO 27001"], []],
    ["solvencia ENS", "certificaciones", ["ENS"], []],
    ["ISO/IEC 20000-1", "certificaciones", ["ISO 20000"], []],
    ["pliegos no leídos", "pliegos", ["publicados"], []],
    ["SAP fondos europeos", "fondos", ["si"], []],
    ["con pliegos", "pliegos", ["leidos", "publicados"], []],
    ["sin pliegos", "pliegos", [], ["leidos", "publicados"]],
    ["pliegos leídos", "pliegos", ["leidos"], []],
    ["portal de Galicia", "portal", ["galicia_rss"], []],
    ["TED", "portal", ["ted"], []],
    ["relanzadas", "anterior", ["desierta", "anulada"], []],
    ["que repiten una desierta", "anterior", ["desierta"], []],
    ["con fondos europeos", "fondos", ["si"], []],
    ["sin fondos next generation", "fondos", ["no"], []],
    ["garantía definitiva del 5 %", "garantia", ["5"], []],
    ["garantía del 5%", "garantia", ["5"], []],
  ] as const)("«%s»", (frase, d, si, no) => {
    const { filtros, noEntiendo } = lee(frase);
    expect([filtros.cortes[d], filtros.q.replace("SAP", ""), noEntiendo]).toEqual([{ si, no }, "", ""]);
  });

  it.each([
    ["mantenimiento de urgencias", "mantenimiento urgencias"],
    ["suministros para defensa", "suministros defensa"],
    ["cpv 99", "cpv 99"],
    ["ganado vacuno", "ganado vacuno"],
    ["pienso para ganados", "pienso ganados"],
    // Lo que se contrata, y no lo que se pide a la empresa ni cómo se tramita.
    ["adecuación al ENS", "adecuación ENS"],
    ["adecuación al ENS e ISO 27001", "adecuación ENS ISO 27001"],
    ["implantación de ISO 27001 y ENS", "implantación ISO 27001 ENS"],
    ["implantación ISO 27001", "implantación ISO 27001"],
    ["servicio de atención urgente", "servicio atención urgente"],
    ["redacción de pliegos", "redacción pliegos"],
    ["oficina de gestión de fondos europeos", "oficina gestión fondos europeos"],
    ["suministro de novedades editoriales", "suministro novedades editoriales"],
    // Códigos y números de expediente, que también acaban en ceros.
    ["72000000", "72000000"],
    ["expediente 300000", "expediente 300000"],
    ["contrato 2025/150000", "2025/150000"],
    // La cifra no se corta por la mitad: serían 6 meses y 5 años de contrato.
    ["garantía de treinta y seis meses", "garantía treinta seis meses"],
    ["mayores de sesenta y cinco años", "mayores sesenta cinco años"],
    ["salidas de mar", "salidas mar"],
  ])("«%s» se busca como texto: no es ningún valor", (frase, q) => {
    expect(lee(frase).filtros).toEqual({ ...SIN_FILTROS, q });
  });

  it.each(["2026", "99", "50000"])("el «%s» de detrás de un CPV no es otro, y no se pierde", (numero) => {
    const { filtros } = lee(`cpv 72, ${numero}`);
    expect(filtros.cortes.cpv.si).toEqual(["721", "726"]);
    expect(filtros.q || String(filtros.tramos.importe[0])).toBe(numero);
  });

  it("«adecuación de SAP al ENS» pide SAP, y no el ENS", () => {
    const { q, cortes } = lee("adecuación de SAP al ENS").filtros;
    expect([q, cortes.tecnologia.si, cortes.certificaciones.si]).toEqual(["adecuación ENS", ["SAP"], []]);
  });

  it("completar escribe algo que se vuelve a leer como ese valor", () => {
    for (const [d, nombre, valor] of [
      ["tramitacion", "Urgente", "2"],
      ["sector", "Sanidad", "sanidad"],
      ["ministerio", "Defensa", DEFENSA],
      ["portal", "Galicia", "galicia_rss"],
      ["pliegos", "Sin publicar", "sin_publicar"],
      ["cpv", "721 · Consultoría", "721"],
      ["ccaa", "Aragón", "Aragón"],
    ] as const) {
      expect(lee(comoSeEscribe(d, nombre, valor)).filtros.cortes[d].si, valor).toContain(valor);
    }
  });

  it("con uno de sus nombres ya escrito no propone los demás", () => {
    const propone = (frase: string) => completar(frase, TERMINOS, () => 0).map(({ valor }) => valor);
    expect(propone("urgente")).toEqual([]);
    expect(propone("contratos del ministerio de defensa")).toEqual([]);
    expect(propone("ministerio de def")[0]).toBe(DEFENSA);
  });
});

describe("importes, fechas y cifras como se escriben", () => {
  it.each([
    ["más de medio millón", [500_000, null]],
    ["menos de medio millón", [null, 500_000]],
    ["más de un millón y medio", [1_500_000, null]],
    ["más de doscientos cincuenta mil euros", [250_000, null]],
    ["entre 100 mil y medio millón", [100_000, 500_000]],
    ["entre cien y doscientos mil euros", [100_000, 200_000]],
    ["entre treinta y cuarenta mil euros", [30_000, 40_000]],
    ["de dos a tres millones", [2_000_000, 3_000_000]],
    ["más de treinta y cinco mil euros", [35_000, null]],
    ["de 200.000 a 300.000", [200_000, 300_000]],
    ["> 500000", [500_000, null]],
    ["<= 200 mil", [null, 200_000]],
    // Sin decir si es el suelo o el tope, de ahí para arriba.
    ["SAP 500.000", [500_000, null]],
    ["SAP 500000", [500_000, null]],
    ["1 millon", [1_000_000, null]],
    ["100k", [100_000, null]],
    // La que lleva su límite manda.
    ["más de 100 mil, 300.000", [100_000, null]],
  ])("«%s»", (frase, importe) => {
    const { filtros, noEntiendo } = lee(frase);
    expect([filtros.tramos.importe, noEntiendo]).toEqual([importe, ""]);
  });

  it.each(["1 millón de registros", "de 1.500 a 3.000 usuarios", "expediente 1234-5678", "SAP 2027", "pantallas 4k"])(
    "«%s» no es un importe",
    (frase) => {
      expect(lee(frase).filtros.tramos).toEqual(SIN_FILTROS.tramos);
    },
  );

  it.each([
    ["cierran el 15/01/2027", ["2027-01-15", "2027-01-15"]],
    ["cierran el 15-01-27", ["2027-01-15", "2027-01-15"]],
    ["cierran 15/1", ["2027-01-15", "2027-01-15"]],
    ["antes del 20/01", [null, "2027-01-19"]],
    ["hasta 20/1", [null, "2027-01-20"]],
    ["entre el 10/01 y el 20/01", ["2027-01-10", "2027-01-20"]],
    ["del 10/01 al 20/01", ["2027-01-10", "2027-01-20"]],
    ["entre hoy y el 15/1", ["2026-12-31", "2027-01-15"]],
    ["entre hoy y el lunes", ["2026-12-31", "2027-01-04"]],
  ])("«%s»", (frase, cierre) => {
    const { filtros, noEntiendo } = lee(frase);
    expect([filtros.tramos.cierre.map((d) => d && diaDeNumero(d)), filtros.q, noEntiendo]).toEqual([cierre, "", ""]);
  });

  it.each(["hasta el 31/02/2027", "hasta el 31 de febrero"])("«%s» no existe, y se dice", (frase) => {
    expect(lee(frase)).toMatchObject({ filtros: SIN_FILTROS, noEntiendo: frase });
  });

  it("«24/7/365» no es una fecha", () => {
    expect(lee("soporte 24/7/365").filtros).toEqual({ ...SIN_FILTROS, q: "soporte 24/7/365" });
  });

  it("«lo nuevo» es lo publicado, no lo que cierra", () => {
    const publicadas = (frase: string) => {
      const { filtros } = lee(frase);
      return [filtros.tramos.publicacion[0], filtros.tramos.cierre, filtros.q];
    };
    const lunes = lee("publicadas esta semana").filtros.tramos.publicacion[0];
    for (const frase of [
      "lo nuevo de esta semana",
      "lo nuevo de SAP de esta semana",
      "lo nuevo de la semana",
      "las nuevas de la semana",
      "publicadas entre el lunes y hoy",
      "publicadas del lunes a hoy",
    ])
      expect(publicadas(frase), frase).toEqual([lunes, [null, null], ""]);
    const mes = lee("publicadas este mes").filtros.tramos.publicacion[0];
    for (const frase of ["lo nuevo del mes", "las nuevas de SAP de este mes", "lo nuevo de diciembre"])
      expect(publicadas(frase), frase).toEqual([mes, [null, null], ""]);
    expect(publicadas("publicadas entre el 24/12 y hoy")).toEqual([HOY - 7, [null, null], ""]);
    for (const frase of ["lo nuevo", "lo último de SAP", "novedades", "las nuevas de SAP", "licitaciones nuevas"])
      expect(publicadas(frase), frase).toEqual([HOY - 7, [null, null], ""]);
    expect(lee("las nuevas tecnologías").filtros.tramos).toEqual(SIN_FILTROS.tramos);
    // El tope es de lo que queda para presentarse: «publicadas hasta el 20 de enero» serían las de hace un año.
    const { publicacion, cierre } = lee("novedades de SAP hasta el 20 de enero").filtros.tramos;
    expect([publicacion, cierre]).toEqual([
      [HOY - 7, null],
      [null, HOY + 20],
    ]);
  });

  it.each([
    ["score mayor de 60", "score", [60, null]],
    ["score de menos de 50", "score", [null, 50]],
    ["score 70", "score", [70, null]],
    ["score>60", "score", [60, null]],
    ["cuarenta y ocho meses", "duracion", [48, 48]],
    ["entre treinta y seis y cuarenta y ocho meses", "duracion", [36, 48]],
    ["entre dos y cinco lotes", "lotes", [2, 5]],
    ["score entre 40 y 60", "score", [40, 60]],
    ["score alto", "score", [75, null]],
    ["sin score alto", "score", [null, 74]],
    ["peso del precio menor del 50%", "precio", [null, 50]],
    ["que el precio pese más del 60 %", "precio", [60, null]],
    ["el precio pesa entre 40 y 60%", "precio", [40, 60]],
  ] as const)("«%s»", (frase, m, tramo) => {
    const { filtros, noEntiendo } = lee(frase);
    expect([filtros.tramos[m], filtros.q, noEntiendo]).toEqual([tramo, "", ""]);
  });
});

describe("cómo acabaron", () => {
  it.each([
    ["desiertas", "abiertas", "cerradas", "desiertas"],
    ["SAP que quedaron desiertas", "abiertas", "cerradas", "que quedaron desiertas"],
    ["desistidas", "todas", null, "desistidas"],
    ["no desiertas", "abiertas", null, "no desiertas"],
  ] as const)("«%s», mirando las %s, dice que no sabe cuáles", (frase, plazo, pedido, noEntiendo) => {
    expect(lee(frase, plazo)).toMatchObject({ plazo: pedido, noEntiendo, filtros: { q: "" } });
  });

  it("«anuladas» es un estado de las cerradas", () => {
    expect(lee("SAP anuladas")).toMatchObject({ plazo: "cerradas", noEntiendo: "" });
    expect(lee("SAP anuladas", "cerradas").filtros.cortes.estado).toEqual({ si: ["ANUL"], no: [] });
    expect(lee("SAP resueltas").plazo).toBe("cerradas");
    // Además de las que hay, y no solo ellas.
    expect(lee("también las anuladas")).toMatchObject({ plazo: "todas", filtros: SIN_FILTROS, noEntiendo: "" });
  });

  it.each([
    ["ganadas por Accenture", ["accenture"], []],
    ["ganadas por Accenture o por Indra", ["accenture", "indra"], []],
    ["SAP ganadas en 2025 por Indra", ["indra"], []],
    ["no ganadas por Accenture", [], ["accenture"]],
    ["ganadas", [], [SIN_DATO]],
    ["contratos ganados en 2025", [], [SIN_DATO]],
    ["adjudicadas, pero no ganadas por Accenture", [], ["accenture", SIN_DATO]],
  ])("«%s» es a quién se adjudicaron", (frase, si, no) => {
    expect(lee(frase).plazo).toBe("cerradas");
    const { filtros, noEntiendo } = lee(frase, "cerradas");
    expect([filtros.cortes.adjudicatario, filtros.q, noEntiendo]).toEqual([{ si, no }, "", ""]);
  });

  it("«ganadas en 2025» acota la fecha de adjudicación, y «adjudicadas por» no es quien gana", () => {
    expect(lee("ganadas en 2025", "cerradas").filtros.tramos.adjudicacion[0]).not.toBeNull();
    expect(lee("adjudicadas por Accenture", "cerradas").filtros.cortes.adjudicatario.si).toEqual([]);
    const conLosDos = lee("adjudicadas por el Ayuntamiento y ganadas por Indra", "cerradas");
    expect(conLosDos.filtros.cortes.adjudicatario).toEqual({ si: ["indra"], no: [] });
  });

  it.each([
    ["ganadas por pymes", { si: ["si"], no: [] }],
    ["no ganadas por pymes", { si: [], no: ["si"] }],
    ["que no sean ganadas por pymes", { si: [], no: ["si"] }],
  ])("«%s» no dice además si hay adjudicatario", (frase, pyme) => {
    const { adjudicatario, ...cortes } = lee(frase, "cerradas").filtros.cortes;
    expect([cortes.pyme, adjudicatario]).toEqual([pyme, SIN_FILTROS.cortes.adjudicatario]);
  });

  it("lo que se niega de otro verbo no se pide", () => {
    const { filtros, noEntiendo } = lee("adjudicadas a Indra, no ganadas por Accenture", "cerradas");
    expect([filtros.cortes.adjudicatario, noEntiendo]).toEqual([{ si: ["indra"], no: [] }, "no ganadas por Accenture"]);
  });
});
