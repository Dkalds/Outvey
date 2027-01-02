import { mercadoKeys } from "@/lib/query-keys";
import type { ConsultaServidor } from "@/lib/server-prefetch";

/** Fuera del hook: un módulo cliente no le da la cadena al servidor (ver `radar/_lib/prefetch.ts`). */
export const RUTA_MERCADO = "/api/v1/analytics/mercado";

/** El mercado es el mismo para todas las organizaciones y va entero en una respuesta: la única que pide la pantalla. */
export const CONSULTAS_MERCADO: readonly ConsultaServidor[] = [{ queryKey: mercadoKeys.anual, path: RUTA_MERCADO }];
