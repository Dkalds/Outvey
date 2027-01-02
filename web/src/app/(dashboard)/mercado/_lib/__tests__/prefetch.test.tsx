import { renderHook, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { conProveedores } from "@/test/proveedores";
import { crearQueryClientDePrueba } from "@/test/query-client";
import { callUrl, servir } from "@/test/respuesta-api";
import { MERCADO } from "../../__tests__/datos";
import { useMercado } from "../../_hooks/use-mercado";
import { CONSULTAS_MERCADO } from "../prefetch";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams() }));

// Si divergen, el cliente repite la petición o la pantalla lee una forma que no espera.
it("el prefetch de Mercado pide lo mismo que su pantalla y lo deja donde lo busca", async () => {
  const fetchMock = servir(() => MERCADO);
  const client = crearQueryClientDePrueba();
  const { result } = renderHook(useMercado, { wrapper: conProveedores(client) });
  await waitFor(() => expect(result.current.data).toBeDefined());

  expect(CONSULTAS_MERCADO.map(({ path }) => path)).toEqual(fetchMock.mock.calls.map((call) => callUrl(call)));
  for (const { queryKey } of CONSULTAS_MERCADO) expect(client.getQueryData(queryKey)).toEqual(MERCADO);
});
