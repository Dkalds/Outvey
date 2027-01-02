/**
 * La barra flotante de selección. En móvil la cabecera de la tabla no se pinta,
 * así que «seleccionar todas las que se ven» vive aquí, solo por debajo
 * de `md`: en escritorio ya lo da la casilla de la cabecera.
 */
import { describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { TooltipProvider } from "@/components/ui/tooltip";
import { DetalleSeleccion } from "../_components/detalle-seleccion";

/** De entrada, las marcadas están todas en la lista y no hay más. */
function pintar(
  seleccionadas: number,
  todasMarcadas = false,
  { enLista = seleccionadas, cuantas = seleccionadas, onMarcarLista = vi.fn() } = {},
) {
  const onAlternarTodas = vi.fn();
  render(
    <DetalleSeleccion
      seleccionadas={seleccionadas}
      enLista={enLista}
      cuantas={cuantas}
      todasMarcadas={todasMarcadas}
      onAlternarTodas={onAlternarTodas}
      onMarcarLista={onMarcarLista}
      onComparar={vi.fn()}
      onExportar={vi.fn()}
      onSeguir={vi.fn()}
      onLimpiar={vi.fn()}
    />,
    { wrapper: TooltipProvider },
  );
  return onAlternarTodas;
}

const casilla = () => screen.getByRole("checkbox", { name: "Seleccionar todas las que se ven" });

describe("DetalleSeleccion", () => {
  it("no se pinta sin filas marcadas", () => {
    pintar(0);
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("ofrece seleccionarlas todas, solo por debajo de md", () => {
    const onAlternarTodas = pintar(2);
    expect(casilla()).toHaveAttribute("aria-checked", "false");
    // Diana de 44 px con el dedo (DESIGN.md, «Dianas táctiles»).
    expect(casilla()).toHaveClass("md:hidden", "diana-tactil");
    fireEvent.click(casilla());
    expect(onAlternarTodas).toHaveBeenCalledOnce();
  });

  it("sigue hasta 50 de una vez, y con más el botón dice el máximo", () => {
    pintar(50);
    expect(screen.getByRole("button", { name: "Seguir" })).toBeEnabled();
    cleanup();
    pintar(51);
    expect(screen.getByRole("button", { name: "Seguir (máximo 50)" })).toBeDisabled();
  });

  it.each([
    [2, 2, null],
    [3, 1, "1 en esta lista"],
    [2, 0, "Ninguna en esta lista"],
  ])("de %i marcadas con %i en la lista, dice lo que no se ve: %s", (seleccionadas, enLista, nota) => {
    pintar(seleccionadas, false, { enLista, cuantas: 9 });
    expect(screen.queryByText(/en esta lista$/)?.textContent ?? null).toBe(nota);
  });

  it("marcadas las que se ven, ofrece las demás de la lista sin perder el foco", () => {
    const onMarcarLista = vi.fn();
    pintar(50, true, { cuantas: 45_463, onMarcarLista });
    fireEvent.click(screen.getByRole("button", { name: "Seleccionar las 45.463" }));
    expect(onMarcarLista).toHaveBeenCalledOnce();
    expect(screen.getByRole("group", { name: "Selección" })).toHaveFocus();
    cleanup();
    pintar(45_463, true);
    expect(screen.queryByRole("button", { name: /^Seleccionar las/ })).not.toBeInTheDocument();
  });

  it("al desmarcarlas todas, limpiar o seguir, lleva el foco a la fila del cursor antes de desaparecer", () => {
    const fila = document.createElement("div");
    fila.dataset.detalleRow = "cursor";
    fila.tabIndex = 0;
    document.body.append(fila);
    try {
      pintar(3, true);
      expect(casilla()).toHaveAttribute("aria-checked", "true");
      fireEvent.click(casilla());
      expect(fila).toHaveFocus();

      for (const boton of [
        screen.getAllByRole("button", { name: "Limpiar selección" })[0],
        screen.getByText("Seguir"),
      ]) {
        fila.blur();
        fireEvent.click(boton);
        expect(fila).toHaveFocus();
      }
    } finally {
      fila.remove();
    }
  });

  it("la X va en el DOM donde se ve: la última, tras las acciones", () => {
    pintar(2);
    expect(screen.getAllByRole("button").map((boton) => boton.getAttribute("aria-label"))).toEqual([
      null,
      null,
      null,
      "Limpiar selección",
    ]);
  });

  it.each([
    [1, "elige 2 o 3"],
    [4, "máximo 3"],
  ])("con %i, comparar dice por qué no se puede: a la vista también en móvil", (cuantas, motivo) => {
    pintar(cuantas);
    const comparar = screen.getByRole("button", { name: `Comparar (${motivo})` });
    expect(comparar).toBeDisabled();
    expect(comparar.querySelector(".md\\:hidden")).toHaveTextContent(new RegExp(`^${motivo}$`, "i"));
  });
});
