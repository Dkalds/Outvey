import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { reportError } from "@/lib/report-error";
import { usePieza } from "../use-pieza";

vi.mock("@/lib/report-error", () => ({ reportError: vi.fn() }));
beforeEach(() => vi.mocked(reportError).mockClear());

const Panel = () => null;
const sinRed = new Error("sin red");

it("lo que falla sin que nadie lo espere se vuelve a pedir solo al hacer falta", async () => {
  const cargar = vi.fn().mockRejectedValueOnce(sinRed).mockResolvedValue(Panel);
  const { result, rerender } = renderHook(({ de }) => usePieza(cargar, de), {
    initialProps: { de: null as string | null },
  });
  await waitFor(() => expect(result.current).toMatchObject({ caida: true, error: sinRed, Pieza: null }));
  expect(cargar).toHaveBeenCalledTimes(1);

  rerender({ de: "a" });
  expect(result.current).toMatchObject({ caida: true, error: null });
  await waitFor(() => expect(result.current.Pieza).toBe(Panel));
  expect(cargar).toHaveBeenCalledTimes(2);
});

it("lo que vuelve a fallar lo dice, y no insiste hasta que se reintenta", async () => {
  const cargar = vi.fn().mockRejectedValue(sinRed);
  const { result, rerender } = renderHook(() => usePieza(cargar, "a"));
  await waitFor(() => expect(result.current.error).toBe(sinRed));
  // Ya no llega al `error.tsx`, que es quien lo registraba.
  expect(reportError).toHaveBeenCalledExactlyOnceWith("usePieza", sinRed);
  rerender();
  expect(cargar).toHaveBeenCalledTimes(1);

  cargar.mockResolvedValue(Panel);
  act(() => result.current.reintentar());
  expect(result.current).toMatchObject({ caida: true, error: null });
  await waitFor(() => expect(result.current.Pieza).toBe(Panel));
});

it("con la pieza ya aquí no se vuelve a decir el fallo de antes", async () => {
  const cargar = vi.fn().mockRejectedValueOnce(sinRed).mockResolvedValue(Panel);
  const { result, rerender } = renderHook(({ de }) => usePieza(cargar, de), { initialProps: { de: "a" } });
  await waitFor(() => expect(result.current.error).toBe(sinRed));
  rerender({ de: "b" });
  await waitFor(() => expect(result.current.Pieza).toBe(Panel));
  rerender({ de: "a" });
  expect(result.current.error).toBeNull();
});

it("no pide lo que aún no hace falta, ni lo que ya tiene", () => {
  const cargar = vi.fn();
  expect(renderHook(() => usePieza(null, null)).result.current.Pieza).toBeNull();
  expect(renderHook(() => usePieza(cargar, null, Panel)).result.current.Pieza).toBe(Panel);
  expect(cargar).not.toHaveBeenCalled();
});
