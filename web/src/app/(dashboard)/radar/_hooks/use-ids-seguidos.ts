"use client";

import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { Seguimiento } from "@/hooks/use-seguimiento";
import { useWatchlistItems } from "@/hooks/use-watchlist-items";
import { radarKeys } from "@/lib/query-keys";

/**
 * Las seguidas, que no salen en la Bandeja. Mientras el navegador no tiene la lista, o si
 * falla, valen las que leyó el servidor: sin ellas aparecería la fila que el HTML no trae.
 */
export function useIdsSeguidos({ ids, isLoading }: Seguimiento): ReadonlySet<string> {
  const sinLista = useWatchlistItems().data === undefined;
  const delServidor = useQueryClient().getQueryData<readonly string[]>(radarKeys.seguidasDelServidor);
  const mientras = React.useMemo(() => new Set(delServidor), [delServidor]);
  return isLoading || sinLista ? mientras : ids;
}
