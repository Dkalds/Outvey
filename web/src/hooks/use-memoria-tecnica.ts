"use client";

/**
 * El borrador de la memoria técnica (`/pursuits/{id}/memoria`, CU-66).
 *
 * Lo redacta la cola, apartado a apartado: pedirlo contesta enseguida y la lectura
 * se repite sola mientras queda trabajo.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { organizacionResuelta, useActiveOrganizationId } from "@/hooks/use-organization";
import { ApiError, apiMutate, fetchBlobWithAuth, fetchWithAuth } from "@/lib/api-client";
import type { Schemas } from "@/lib/api-types";
import { guardarFichero } from "@/lib/export";
import { pursuitKeys } from "@/lib/query-keys";
import { META_ERROR_EN_LINEA } from "@/lib/query-feedback";
import { conOrganizacion } from "@/lib/utils";

export type MemoriaTecnica = Schemas["MemoriaTecnica"];
export type ApartadoMemoria = Schemas["ApartadoMemoria"];

const SONDEO_MS = 4_000;

export function useMemoriaTecnica(pursuitId: number) {
  const organizationId = useActiveOrganizationId();
  return useQuery({
    queryKey: [...pursuitKeys.memoria(pursuitId), organizationId],
    queryFn: ({ signal }) =>
      fetchWithAuth<MemoriaTecnica>(conOrganizacion(`/api/v1/pursuits/${pursuitId}/memoria`, organizationId), {
        signal,
      }),
    enabled: organizacionResuelta(organizationId),
    staleTime: 30_000,
    refetchInterval: (query) => (query.state.data?.en_marcha ? SONDEO_MS : false),
    meta: META_ERROR_EN_LINEA,
  });
}

/** Redacta lo que falte o, con un `apartadoId`, ese otra vez. Gasta IA de la organización. */
export function usePedirMemoria(pursuitId: number) {
  const queryClient = useQueryClient();
  const organizationId = useActiveOrganizationId();
  return useMutation({
    mutationFn: (apartadoId?: number) =>
      apiMutate<MemoriaTecnica>("POST", conOrganizacion(`/api/v1/pursuits/${pursuitId}/memoria`, organizationId), {
        apartado_id: apartadoId ?? null,
      } satisfies Schemas["PedirMemoria"]),
    onSuccess: (memoria) => queryClient.setQueryData([...pursuitKeys.memoria(pursuitId), organizationId], memoria),
    // El panel enseña el motivo: sin presupuesto, con la IA apagada o sin criterios.
    meta: { silent: true },
  });
}

/** Guarda lo corregido a mano; con `texto: null`, lo descarta. */
export function useEditarApartado(pursuitId: number) {
  const queryClient = useQueryClient();
  const organizationId = useActiveOrganizationId();
  const clave = pursuitKeys.memoria(pursuitId);
  return useMutation({
    meta: { errorTitle: "No se pudo guardar el apartado" },
    mutationFn: ({ apartadoId, ...cambios }: { apartadoId: number } & Schemas["EditarApartado"]) =>
      apiMutate<MemoriaTecnica>(
        "PATCH",
        conOrganizacion(`/api/v1/pursuits/${pursuitId}/memoria/${apartadoId}`, organizationId),
        cambios,
      ),
    onSuccess: (memoria) => queryClient.setQueryData([...clave, organizationId], memoria),
    onError: (error) => {
      // Otra persona lo cambió o lo quitó: que se vea, sin perder lo que se escribía.
      if (error instanceof ApiError && (error.status === 409 || error.status === 404)) {
        void queryClient.invalidateQueries({ queryKey: clave });
      }
    },
  });
}

export function useDescargarMemoria(pursuitId: number) {
  const organizationId = useActiveOrganizationId();
  return useMutation({
    meta: { errorTitle: "No se pudo descargar la memoria" },
    mutationFn: async (nombre: string) =>
      guardarFichero(
        nombre,
        await fetchBlobWithAuth(conOrganizacion(`/api/v1/pursuits/${pursuitId}/memoria.docx`, organizationId)),
      ),
  });
}
