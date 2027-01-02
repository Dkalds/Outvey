/** La organización que trae el enlace de un aviso push (`?org=`) se elige al cargar. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const elegida = async (ruta: string) => {
  window.history.replaceState(null, "", ruta);
  const { useOrganizationStore } = await import("@/lib/organization-store");
  return useOrganizationStore.getState().activeOrganizationId;
};

beforeEach(async () => {
  vi.resetModules();
  localStorage.clear();
  const { useOrganizationStore } = await import("@/lib/organization-store");
  useOrganizationStore.getState().setActiveOrganizationId(1);
  vi.resetModules();
});

afterEach(() => window.history.replaceState(null, "", "/"));

describe("la cookie que lee el servidor", () => {
  const enCookie = () => document.cookie.match(/organizacion_activa=(\d*)/)?.[1];

  it("copia la elegida al cargar, la sigue al cambiar y se borra sin ninguna", async () => {
    document.cookie = "organizacion_activa=; Max-Age=0; path=/";
    await elegida("/radar");
    expect(enCookie()).toBe("1");

    const { olvidarOrganizacionPorDefecto, useOrganizationStore } = await import("@/lib/organization-store");
    const { recordarPorDefecto, setActiveOrganizationId } = useOrganizationStore.getState();
    setActiveOrganizationId(5);
    expect(enCookie()).toBe("5");

    // Sin elección vale la última por defecto, que la pantalla de acceso olvida.
    recordarPorDefecto(3);
    setActiveOrganizationId(null);
    expect(enCookie()).toBe("3");
    olvidarOrganizacionPorDefecto();
    expect(enCookie()).toBeUndefined();
  });
});

describe("?org=", () => {
  it("gana a la que estaba elegida", async () => {
    expect(await elegida("/oportunidades/7?tab=conversacion&org=3")).toBe(3);
  });

  it.each(["/resumen", "/resumen?org=", "/resumen?org=abc", "/resumen?org=-2", "/resumen?org=1.5"])(
    "sin una válida se queda la elegida: %s",
    async (ruta) => {
      expect(await elegida(ruta)).toBe(1);
    },
  );
});
