/** Una empresa, o un grupo cuyas cifras suman varias sociedades. */
interface Identidades {
  empresa_id?: number | null;
  empresa_ids?: number[];
}

/**
 * Identidades del maestro que representan al mismo competidor analítico.
 *
 * El perfil siempre agrega todas —el usuario nunca elige cuál abrir—, así que
 * se deduplica `empresa_id` con `empresa_ids`.
 */
export function drillDownIds(empresa: Identidades | null): number[] {
  if (!empresa) return [];
  const ids = new Set<number>();
  if (empresa.empresa_id != null) ids.add(empresa.empresa_id);
  for (const id of empresa.empresa_ids ?? []) ids.add(id);
  return [...ids];
}

/** Su análisis, con todas sus sociedades: el de una sola no da la cifra que se pulsó. */
export function hrefEmpresa(
  empresa: Identidades,
  parametros: Record<string, string | null | undefined> = {},
): string | null {
  const ids = drillDownIds(empresa);
  if (!ids.length) return null;
  const params = new URLSearchParams();
  if (ids.length > 1) params.set("ids", ids.join(","));
  for (const [clave, valor] of Object.entries(parametros)) if (valor) params.set(clave, valor);
  const query = params.toString();
  return `/competencia/empresa/${ids[0]}${query ? `?${query}` : ""}`;
}
