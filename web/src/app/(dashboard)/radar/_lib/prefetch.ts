import type { Schemas } from "@/lib/api-types";
import type { SearchParamsServidor } from "@/lib/filter-params";
import { radarKeys } from "@/lib/query-keys";
import { PARAMETRO_ALERTAS, PARAMETRO_PARA_TI } from "@/lib/radar-alertas";
import { comprobarRanking, type FiltrosRanking, peticionRanking } from "@/lib/radar-ranking";
import type { ConsultaServidor } from "@/lib/server-prefetch";

/**
 * Cuántas filas se piden a `GET /radar/proximas`. Cabe la bandeja entera con
 * holgura: la medición del spike
 * (`docs/plans/2026-09-spike-planes-anuales-placsp.md`) dice que `PRE` es el
 * 0,14 % del flujo de PLACSP y que `CPM` no entra por ahí. Si algún día el
 * `total` supera este tope, la cabecera lo dirá comparando `total` con las
 * filas recibidas en vez de callarlo.
 *
 * Vive fuera del hook (`_hooks/use-radar-proximas.ts`, `"use client"`) porque
 * el prefetch en servidor necesita el mismo número para construir la misma
 * clave: una constante exportada desde un módulo cliente llega al servidor
 * como referencia, no como valor.
 */
export const LIMITE_PROXIMAS = 100;

const PROXIMAS: ConsultaServidor = {
  queryKey: radarKeys.proximas(LIMITE_PROXIMAS),
  path: `/api/v1/radar/proximas?limit=${LIMITE_PROXIMAS}`,
};

/** La misma ruta que `useWatchlistItems`, y solo los ids: la lista entera la pide el navegador. */
const SEGUIDAS: ConsultaServidor = {
  queryKey: radarKeys.seguidasDelServidor,
  path: "/api/v1/watchlist/items?limit=2000",
  transformar: (cuerpo) => (cuerpo as Schemas["WatchlistFavoritesResult"]).items.map(({ id_externo }) => id_externo),
  juntas: true,
};

/** Los filtros que `useFilters` y `useRadarFiltros` leen de la misma URL. */
function filtrosDe(search: SearchParamsServidor): FiltrosRanking {
  const leer = (clave: string) => [search[clave]].flat()[0];
  return {
    tecnologia: leer("tecnologia")?.split(",")[0] || null,
    soloElegibles: leer("elegibles") === "true",
    deMisAlertas: leer(PARAMETRO_ALERTAS) === "1",
    paraTi: leer(PARAMETRO_PARA_TI) === "1",
  };
}

/**
 * Lo que `radar/page.tsx` pide en servidor: las próximas y, si la cookie dice con
 * qué organización se mira (`lib/organizacion-cookie.ts`), la Bandeja.
 *
 * La Bandeja son tres consultas: el ranking, las seguidas, que no salen en ella, y las
 * organizaciones, por el papel: quien solo lee no ve los botones de decidir. En las
 * demás vistas el ranking solo cuenta, y no se espera por él. Los descartes tampoco se
 * piden: el ranking ya viene sin ellos.
 */
export function consultasRadar(search: SearchParamsServidor, organizationId: number | undefined): ConsultaServidor[] {
  const enBandeja = !search.bandeja || search.bandeja === "bandeja";
  if (organizationId === undefined || !enBandeja) return [PROXIMAS];
  const filtros = filtrosDe(search);
  const { queryKey, query } = peticionRanking(organizationId, filtros);
  const params = Object.entries(query).flatMap(([clave, valor]) => (valor === undefined ? [] : [[clave, `${valor}`]]));
  return [
    PROXIMAS,
    SEGUIDAS,
    {
      queryKey: radarKeys.rolDelServidor(organizationId),
      path: "/api/v1/organizations",
      transformar: (cuerpo) =>
        (cuerpo as Schemas["OrganizationSummary"][]).find(({ id }) => id === organizationId)?.role ?? null,
      juntas: true,
    },
    {
      queryKey,
      path: `/api/v1/analytics/scoring?${new URLSearchParams(params)}`,
      transformar: (cuerpo) => comprobarRanking(cuerpo as Schemas["ScoringResult"], filtros),
      juntas: true,
    },
  ];
}
