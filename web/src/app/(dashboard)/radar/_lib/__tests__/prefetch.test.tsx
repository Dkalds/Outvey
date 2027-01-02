import { expect, it, vi } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";
import { useWatchlistItems } from "@/hooks/use-watchlist-items";
import { useFilters } from "@/lib/filters";
import { radarKeys } from "@/lib/query-keys";
import { conAmbito } from "@/test/con-ambito";
import { crearQueryClientDePrueba } from "@/test/query-client";
import { callUrl, servir } from "@/test/respuesta-api";
import { useRadarFiltros } from "../../_hooks/use-radar-filtros";
import { useRadarProximas } from "../../_hooks/use-radar-proximas";
import { useRadarRanking } from "../../_hooks/use-radar-ranking";
import { useSoloLee } from "../../_hooks/use-solo-lee";
import { consultasRadar } from "../prefetch";

vi.mock("@/hooks/use-organization", () => ({
  useActiveOrganizationId: () => 8,
  useRolActivo: () => undefined,
  organizacionResuelta: () => true,
}));

const ORGANIZACIONES = "/api/v1/organizations";
const CUERPOS: Record<string, unknown> = {
  [ORGANIZACIONES]: [
    { id: 7, role: "owner" },
    { id: 8, role: "viewer" },
  ],
  "/api/v1/radar/proximas": { items: [], total: 0, con_fecha_prevista: 0, estados: ["PRE", "CPM"] },
  "/api/v1/watchlist/items": { items: [{ id_externo: "A-1" }], total: 1 },
  "/api/v1/analytics/scoring": { opportunities: [], total_scored: 0, reglas_activas: 1, terminos_perfil: 2 },
};
const cuerpoDe = (url: string) => CUERPOS[url.split("?")[0]];

// Si divergen, el cliente repite la petición o el hook lee una forma que no espera.
it.each(["", "tecnologia=SAP%2CSage+X3&orden=plazo", "elegibles=true", "alertas=1", "para_ti=1&bandeja=bandeja"])(
  "el prefetch del Radar con «?%s» cachea bajo la clave de sus hooks, pide la misma ruta y guarda la misma forma",
  async (ambito) => {
    const fetchMock = servir(cuerpoDe);
    const client = crearQueryClientDePrueba();

    renderHook(
      () => {
        useRadarRanking(useFilters().tecnologias[0] ?? null, useRadarFiltros());
        useRadarProximas();
        useWatchlistItems();
      },
      { wrapper: conAmbito(ambito, client) },
    );
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    await waitFor(() => expect(client.isFetching()).toBe(0));

    // El papel tiene su propia entrada: el listado lo pide el marco (abajo).
    const todas = consultasRadar(Object.fromEntries(new URLSearchParams(ambito)), 8);
    const consultas = todas.filter((c) => c.path !== ORGANIZACIONES);
    expect(consultas.map((c) => c.path).sort()).toEqual(fetchMock.mock.calls.map((call) => callUrl(call)).sort());
    // Las seguidas, lo mismo: se comparte la ruta, no la entrada.
    for (const consulta of consultas.filter((c) => c.queryKey !== radarKeys.seguidasDelServidor)) {
      const cuerpo = cuerpoDe(consulta.path);
      const esperado = consulta.transformar ? consulta.transformar(cuerpo) : cuerpo;
      expect(client.getQueryData(consulta.queryKey)).toEqual(esperado);
    }
  },
);

it("el papel del servidor vale mientras el navegador no sabe el suyo", () => {
  const client = crearQueryClientDePrueba();
  const soloLee = () => renderHook(() => useSoloLee(), { wrapper: conAmbito("", client) }).result.current;
  expect(soloLee()).toBe(false);

  const { queryKey, transformar } = consultasRadar({}, 8).find((c) => c.path === ORGANIZACIONES)!;
  client.setQueryData(queryKey, transformar!(CUERPOS[ORGANIZACIONES]));
  expect(soloLee()).toBe(true);
});

it.each([
  ["sin saber la organización", {}, undefined],
  ["en otra vista, donde el ranking solo cuenta", { bandeja: "siguiendo" }, 8],
])("%s no espera por el ranking", (_caso, search, organizationId) => {
  expect(consultasRadar(search, organizationId).map((c) => c.path)).toEqual(["/api/v1/radar/proximas?limit=100"]);
});
