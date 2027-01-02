import type { Schemas } from "@/lib/api-types";
import { radarKeys } from "@/lib/query-keys";

/**
 * La petición del ranking del Radar, sin React: la comparten `useRadar` y el
 * prefetch en servidor (`radar/_lib/prefetch.ts`), que tienen que pedir lo mismo y
 * cachearlo bajo la misma clave.
 */

/** Cuántas señales de tus alertas trae el Radar de una vez. */
const LIMITE_ALERTAS = 100;

export interface FiltrosRanking {
  tecnologia: string | null;
  soloElegibles?: boolean;
  deMisAlertas?: boolean;
  conOportunidad?: boolean;
  paraTi?: boolean;
}

export function peticionRanking(
  organizationId: number | null | undefined,
  { tecnologia, soloElegibles, deMisAlertas, conOportunidad, paraTi }: FiltrosRanking,
) {
  return {
    queryKey: radarKeys.scopedScoring(organizationId, tecnologia, soloElegibles, deMisAlertas, conOportunidad, paraTi),
    query: {
      limit: deMisAlertas ? LIMITE_ALERTAS : 24,
      exclude_dismissed: true,
      exclude_con_oportunidad: !conOportunidad || undefined,
      solo_elegibles: soloElegibles || undefined,
      de_mis_alertas: deMisAlertas || undefined,
      para_ti: paraTi || undefined,
      // `null`/`""` no llegan a la URL: sin tecnología seleccionada el
      // ranking es el global, no el de la tecnología vacía.
      tecnologia: tecnologia || undefined,
      organization_id: organizationId ?? undefined,
    },
  };
}

/**
 * La web se publica antes que la API (ADR-042): una que aún no conoce el filtro lo
 * ignora y devuelve el mercado entero, que no es de tus alertas.
 */
export function comprobarRanking(
  ranking: Schemas["ScoringResult"],
  { deMisAlertas, paraTi }: FiltrosRanking,
): Schemas["ScoringResult"] {
  if (deMisAlertas && ranking.reglas_activas == null) throw new Error("El filtro de alertas aún no está disponible.");
  if (paraTi && ranking.terminos_perfil == null) throw new Error("Ahora mismo no se puede leer tu perfil.");
  return ranking;
}
