import { describe, expect, it } from "vitest";

import { enfoque } from "../_hooks/use-enfoque";

const nombres = ({ opciones }: ReturnType<typeof enfoque>) => opciones.map((o) => o.label);

describe("enfoque", () => {
  it("sin tecnología en el ámbito mira lo que vende la organización, y deja ver todo el mercado", () => {
    const propio = enfoque("propio", [], ["SAP", "MICROSOFT"]);
    expect(nombres(propio)).toEqual(["Lo que vendes", "SAP", "Microsoft", "Todo el mercado"]);
    expect(propio.tecnologias).toEqual(["SAP", "MICROSOFT"]);
    expect(enfoque("MICROSOFT", [], ["SAP", "MICROSOFT"]).tecnologias).toEqual(["MICROSOFT"]);
    expect(enfoque("*", [], ["SAP", "MICROSOFT"]).tecnologias).toEqual([]);
  });

  it("si vende una sola, la nombra en vez de «Lo que vendes»", () => {
    expect(nombres(enfoque("propio", [], ["SAP"]))).toEqual(["SAP", "Todo el mercado"]);
  });

  it("la tecnología del ámbito manda sobre lo que vende", () => {
    expect(enfoque("propio", ["ORACLE"], ["SAP"])).toEqual({
      opciones: [],
      elegido: "propio",
      tecnologias: ["ORACLE"],
    });
    const dos = enfoque("SAP", ["ORACLE", "SAP"], ["SAP"]);
    expect(nombres(dos)).toEqual(["Todo", "Oracle", "SAP"]);
    expect(dos.tecnologias).toEqual(["SAP"]);
  });

  it("quien no ha declarado qué vende empieza por el mercado entero y elige en el catálogo", () => {
    const catalogo = ["SAP", "MICROSOFT", "AWS"];
    const entero = enfoque("propio", [], [], catalogo);
    expect(nombres(entero)).toEqual(["Todo el mercado", "AWS", "Microsoft", "SAP"]);
    expect(entero).toMatchObject({ elegido: "*", tecnologias: [] });
    expect(enfoque("SAP", [], [], catalogo).tecnologias).toEqual(["SAP"]);
  });

  it("si el catálogo no llega, el enlace sigue mirando su tecnología y deja salir de ella", () => {
    const enlace = enfoque("SAP", [], []);
    expect(nombres(enlace)).toEqual(["Todo el mercado", "SAP"]);
    expect(enlace.tecnologias).toEqual(["SAP"]);
  });

  it("lo elegido que ya no se ofrece deja de contar", () => {
    expect(enfoque("*", ["ORACLE", "SAP"], ["SAP"])).toMatchObject({
      elegido: "propio",
      tecnologias: ["ORACLE", "SAP"],
    });
    expect(enfoque("propio", [], [])).toEqual({ opciones: [], elegido: "propio", tecnologias: [] });
  });
});
