/** La búsqueda de un competidor, como función pura. */

import { foldText } from "@/lib/utils";

import { nombreEmpresa } from "../_lib/nombre-empresa";
import type { Searchable } from "./competidores-types";

/**
 * Filtra por texto libre, sin tildes ni mayúsculas, mirando también NIFs y variantes.
 *
 * Un competidor fusionado se busca por cualquiera de sus identidades: escribir
 * el NIF de una filial tiene que encontrar el grupo. Y por su nombre como se ve.
 */
export function filterBySearch<T extends Searchable>(items: T[], search: string): T[] {
  if (!search) return items;
  const q = foldText(search);
  return items.filter((c) =>
    foldText(
      [nombreEmpresa(c.nombre), c.nombre, c.nif, ...(c.nifs ?? []), ...(c.nombres_variantes ?? [])]
        .filter(Boolean)
        .join(" "),
    ).includes(q),
  );
}
