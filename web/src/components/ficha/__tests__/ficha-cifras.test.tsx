import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { FichaCifras } from "@/components/ficha/ficha-cifras";
import { fetchPorRuta, renderConQuery } from "@/components/pliego/__tests__/pliego-render";
import type { LicitacionDetail } from "@/lib/licitacion-detail";

function pinta(diasParaCerrar: number, llego_dias_tarde: number | null) {
  fetchPorRuta();
  const fecha_limite = new Date(Date.now() + diasParaCerrar * 86_400_000).toISOString();
  renderConQuery(
    <FichaCifras
      licitacion={{ id_externo: "EXP-1", fecha_limite, llego_dias_tarde } as LicitacionDetail}
      columnas={4}
    />,
  );
}

describe("FichaCifras", () => {
  it.each([
    { dias: 4, tarde: 8, dice: true },
    { dias: 4, tarde: null, dice: false },
    // Ya cerrada: el retraso no le quita días a nadie.
    { dias: -4, tarde: 8, dice: false },
  ])("a $dias días del cierre y con $tarde de retraso, ¿lo dice? $dice", ({ dias, tarde, dice }) => {
    pinta(dias, tarde);
    expect(screen.queryByText("Nos llegó 8 días después de publicarse") !== null).toBe(dice);
  });
});
