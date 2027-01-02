import { expect, it } from "vitest";
import { waitFor } from "@testing-library/react";
import { montar, servir } from "@/hooks/__tests__/entorno";
import { useSeguimiento } from "@/hooks/use-seguimiento";
import { radarKeys } from "@/lib/query-keys";
import { crearQueryClientDePrueba } from "@/test/query-client";
import { useIdsSeguidos } from "../use-ids-seguidos";

const seguidas = (responder: () => unknown) => {
  servir(responder);
  const client = crearQueryClientDePrueba();
  client.setQueryData(radarKeys.seguidasDelServidor, ["DEL-SERVIDOR"]);
  return montar(
    () => {
      const seguimiento = useSeguimiento("licitacion");
      return { cargando: seguimiento.isLoading, ids: [...useIdsSeguidos(seguimiento)] };
    },
    { client },
  ).result;
};

it.each([
  ["las del navegador en cuanto llegan", () => ({ items: [], total: 0 }), []],
  [
    "las del servidor si la lista falla",
    () => {
      throw new Error("sin red");
    },
    ["DEL-SERVIDOR"],
  ],
])("valen %s", async (_caso, responder, esperadas) => {
  const result = seguidas(responder);
  expect(result.current).toEqual({ cargando: true, ids: ["DEL-SERVIDOR"] });

  await waitFor(() => expect(result.current.cargando).toBe(false));
  expect(result.current.ids).toEqual(esperadas);
});
