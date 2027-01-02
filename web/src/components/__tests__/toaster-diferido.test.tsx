/** El `Toaster` común, que llega con su propio trozo. Que sin él la pantalla siga lo prueba `e2e/navigation.spec.ts`. */
import { act, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Toaster } from "@/components/toaster";
import { toast } from "@/lib/toast";

const trozo = vi.hoisted(() => ({ llega: false, pedido: 0 }));
vi.mock("@/components/toaster-sonner", () => ({
  get Toaster() {
    trozo.pedido += 1;
    if (!trozo.llega) throw new Error("sin red");
    return () => <p>avisos</p>;
  },
}));
vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn() }) }));
vi.mock("@/lib/report-error", () => ({ reportError: vi.fn() }));

it("si su trozo no llegó, el siguiente aviso lo vuelve a pedir", async () => {
  render(<Toaster />);
  await vi.waitFor(() => expect(trozo.pedido).toBe(1));
  await act(async () => {});
  expect(screen.queryByText("avisos")).not.toBeInTheDocument();

  trozo.llega = true;
  act(() => toast.success("Guardado"));
  expect(await screen.findByText("avisos")).toBeInTheDocument();
});
