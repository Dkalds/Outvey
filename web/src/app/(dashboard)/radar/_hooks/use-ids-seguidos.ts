"use client";

import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { Seguimiento } from "@/hooks/use-seguimiento";
import { radarKeys } from "@/lib/query-keys";

/**
 * Las seguidas, que no salen en la Bandeja. Mientras el navegador no las sabe valen las
 * que leyó el servidor: sin ellas, la fila que el HTML no trae aparecería un momento.
 */
export function useIdsSeguidos({ ids, isLoading }: Seguimiento): ReadonlySet<string> {
  const delServidor = useQueryClient().getQueryData<readonly string[]>(radarKeys.seguidasDelServidor);
  const mientras = React.useMemo(() => new Set(delServidor), [delServidor]);
  return isLoading ? mientras : ids;
}
