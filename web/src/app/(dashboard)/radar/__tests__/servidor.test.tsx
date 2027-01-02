/** La Bandeja llega pintada del servidor, y el navegador la hidrata sin repetirla ni descartarla. */
import { hydrateRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { type DehydratedState, HydrationBoundary, QueryClient, dehydrate } from "@tanstack/react-query";
import { act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OrganizacionDelServidor } from "@/hooks/use-organizacion-precargada";
import type { Organization } from "@/hooks/use-organization";
import { organizationKeys } from "@/lib/claves-raiz";
import { elegirOrganizacion, org } from "@/hooks/__tests__/entorno";
import { conAmbito } from "@/test/con-ambito";
import { crearQueryClientDePrueba } from "@/test/query-client";
import { pedidas, servir } from "@/test/respuesta-api";
import { RadarView } from "../_components/radar-view";
import { consultasRadar } from "../_lib/prefetch";
import RadarPage from "../page";

const galleta = vi.hoisted(() => ({ valor: undefined as string | undefined }));
vi.mock("next/headers", () => ({
  cookies: async () => ({ get: () => galleta.valor && { value: galleta.valor } }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/radar",
  useSearchParams: () => new URLSearchParams(),
}));

const señal = (id_externo: string) => ({
  id_externo,
  titulo: `Licitación ${id_externo}`,
  score: 70,
  band: "Atractiva",
  importe: 120_000,
  fecha_limite: "2099-12-01T10:00:00Z",
  fecha_publicacion: "2026-12-01",
});
const CUERPOS: Record<string, unknown> = {
  "/api/v1/organizations": [org(7), org(8)],
  "/api/v1/radar/proximas": { items: [], total: 0, con_fecha_prevista: 0, estados: [] },
  "/api/v1/watchlist/items": { items: [{ id_externo: "SEGUIDA" }], total: 1 },
  "/api/v1/analytics/scoring": { opportunities: [señal("NUEVA"), señal("SEGUIDA")], total_scored: 2, signals: null },
};

/** Lo que entrega el servidor tras pedir las consultas de la página. */
function delServidor(organizationId: number): DehydratedState {
  const cliente = new QueryClient();
  for (const { queryKey, path, transformar } of consultasRadar({}, organizationId)) {
    const cuerpo = CUERPOS[path.split("?")[0]];
    cliente.setQueryData(queryKey, transformar ? transformar(cuerpo) : cuerpo);
  }
  return dehydrate(cliente);
}

const pagina = (estado: DehydratedState, organizationId: number, cliente?: QueryClient) =>
  conAmbito(
    "",
    cliente,
  )({
    children: (
      <OrganizacionDelServidor id={organizationId}>
        <HydrationBoundary state={estado}>
          <RadarView />
        </HydrationBoundary>
      </OrganizacionDelServidor>
    ),
  });

beforeEach(() => localStorage.clear());
afterEach(() => void (document.body.innerHTML = ""));

const SEGUIDAS = ["watchlist-items"];
const yaPedidas = (cliente: QueryClient) => cliente.setQueryData(SEGUIDAS, [{ id_externo: "SEGUIDA" }]);
const enVuelo = (cliente: QueryClient) =>
  void cliente.fetchQuery({ queryKey: SEGUIDAS, queryFn: () => new Promise(() => {}) });

async function hidratar(
  organizationId: number,
  elegida: number,
  role: Organization["role"] = "owner",
  seguidasDelMarco: (cliente: QueryClient) => void = yaPedidas,
) {
  elegirOrganizacion(elegida);
  const organizaciones = [org(7), { ...org(8), role }];
  CUERPOS["/api/v1/organizations"] = organizaciones;
  const fetchMock = servir(() => new Promise(() => {}));
  const estado = delServidor(organizationId);
  const raiz = document.createElement("div");
  document.body.appendChild(raiz);
  raiz.innerHTML = renderToString(pagina(estado, organizationId));
  const html = raiz.textContent;
  const descartar = raiz.querySelectorAll('button[aria-label^="Descartar"]').length;
  // La CSP de producción no aplica un `style` que llegue en el HTML (`lib/medidas.ts`).
  expect(raiz.querySelector("[style]")).toBeNull();

  // El marco se hidrata antes: ya tiene el listado de organizaciones y ya pidió las seguidas.
  const cliente = crearQueryClientDePrueba();
  cliente.setQueryData(organizationKeys.all, organizaciones);
  seguidasDelMarco(cliente);
  const alDescartar = vi.fn();
  let root!: ReturnType<typeof hydrateRoot>;
  await act(async () => {
    root = hydrateRoot(raiz, pagina(estado, organizationId, cliente), { onRecoverableError: alDescartar });
  });
  const despues = raiz.textContent;
  const bloqueados = raiz.querySelectorAll('[data-slot="seguir-boton"]:disabled').length;
  await act(async () => root.unmount());
  return { html, despues, descartar, bloqueados, alDescartar, ranking: pedidas(fetchMock, "scoring?limit") };
}

it.each([
  ["owner", 1],
  ["viewer", 0],
] as const)("con el papel %s, el HTML trae %i «Descartar» por señal", async (role, botones) => {
  const { html, descartar, alDescartar } = await hidratar(8, 8, role);

  expect(html).toContain("Licitación NUEVA");
  expect(descartar).toBe(botones);
  expect(alDescartar).not.toHaveBeenCalled();
});

it.each([
  ["ya pedidas", yaPedidas],
  ["en vuelo", enVuelo],
])("con las seguidas %s por el marco, pinta la Bandeja sin ellas y no la vuelve a pedir", async (_caso, marco) => {
  const { html, despues, alDescartar, ranking } = await hidratar(8, 8, "owner", marco);

  for (const texto of [html, despues]) {
    expect(texto).toContain("Licitación NUEVA");
    expect(texto).not.toContain("Licitación SEGUIDA");
  }
  expect(alDescartar).not.toHaveBeenCalled();
  expect(ranking).toEqual([]);
});

// React no corrige al hidratar un `disabled` que solo trae el HTML: el botón no se podría pulsar nunca.
it("«Seguir» se puede pulsar en cuanto se sabe qué se sigue", async () => {
  expect((await hidratar(8, 8)).bloqueados).toBe(0);
});

it("si el navegador mira otra organización, pide la suya y no deja la del servidor", async () => {
  const { despues, alDescartar, ranking } = await hidratar(8, 7);

  expect(alDescartar).not.toHaveBeenCalled();
  expect(despues).not.toContain("Licitación NUEVA");
  expect(ranking).toEqual([expect.stringContaining("organization_id=7")]);
});

describe("la organización de la página", () => {
  it.each([
    ["la de la cookie", "8", {}, 8],
    ["la del enlace de un aviso antes que la cookie", "8", { org: "7" }, 7],
    ["ninguna con una cookie que no es un id", "8; drop", {}, undefined],
    ["ninguna sin cookie", undefined, {}, undefined],
  ])("es %s", async (_caso, cookie, search, esperada) => {
    galleta.valor = cookie;
    const { props } = await RadarPage({ searchParams: Promise.resolve(search) });
    expect(props.id).toBe(esperada);
    expect(props.children.props.consultas).toEqual(
      consultasRadar(search, esperada).map((c) => ({
        ...c,
        ...(c.transformar && { transformar: expect.any(Function) }),
      })),
    );
  });
});
