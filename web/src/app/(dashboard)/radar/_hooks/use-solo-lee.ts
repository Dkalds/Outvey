"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRolActivo } from "@/hooks/use-organization";
import { useOrganizacionPrecargada } from "@/hooks/use-organizacion-precargada";
import { radarKeys } from "@/lib/query-keys";

/**
 * ¿Solo lee en la organización activa? Mientras el navegador no sabe su papel vale el
 * que leyó el servidor: sin él, el HTML traería botones que no le tocan.
 */
export function useSoloLee(): boolean {
  const delServidor = useQueryClient().getQueryData(radarKeys.rolDelServidor(useOrganizacionPrecargada()));
  return (useRolActivo() ?? delServidor) === "viewer";
}
