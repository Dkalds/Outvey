/**
 * La cookie que dice al servidor de Next con qué organización se está mirando:
 * la escribe `lib/organization-store.ts` y la lee `radar/page.tsx`.
 *
 * Es una preferencia y no un permiso: cualquiera puede cambiar la suya, y la API
 * comprueba en cada petición que la persona pertenece a esa organización.
 */
export const COOKIE_ORGANIZACION = "organizacion_activa";

/** El id que llega de fuera (cookie o `?org=`), o `undefined` si no lo es. */
export function idDeOrganizacion(valor: string | null | undefined): number | undefined {
  const id = Number(valor);
  return Number.isSafeInteger(id) && id > 0 ? id : undefined;
}
