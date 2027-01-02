/**
 * El borrador de la memoria técnica en Oferta (CU-66): pedirlo, distinguir lo de la IA
 * de lo del equipo, corregirlo sin perder nada y quedarse a medias.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { ApartadoMemoria, MemoriaTecnica } from "@/hooks/use-memoria-tecnica";
import { toast } from "@/lib/toast";
import { respuestaDeContrato } from "@/test/contrato";
import { conPantalla } from "@/test/pantalla";
import { respuesta } from "@/test/respuesta-api";

vi.mock("next/navigation", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next/navigation")>()),
  useParams: () => ({ id: "9" }),
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("@/lib/toast", () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() } }));
const guardarFichero = vi.hoisted(() => vi.fn());
vi.mock("@/lib/export", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/export")>()),
  guardarFichero,
}));

import { DESCARGA, FICHA, montarFicha, TEST_LENTO } from "./montar-ficha";

// Un apartado redactado por la IA, con su límite, una fuente, un aviso y un extracto propio.
const CONTRATO = respuestaDeContrato("/api/v1/pursuits/{pursuit_id}/memoria");
const apartado = (cambios: Partial<ApartadoMemoria> = {}): ApartadoMemoria => ({
  ...CONTRATO.apartados![0],
  ...cambios,
});
const memoria = (cambios: Partial<MemoriaTecnica> = {}): MemoriaTecnica => ({ ...CONTRATO, ...cambios });

const MEMORIA = `${FICHA}/memoria`;
const montar = (api: Record<string, unknown>, rol: "owner" | "viewer" = "owner") =>
  montarFicha({ url: "?tab=oferta", rol, pursuit: { status: "preparing", decision: "go" }, api });
const panel = () => screen.findByRole("region", { name: "Borrador de la memoria técnica" }, DESCARGA);
const cuerpos = (fetchMock: ReturnType<typeof montarFicha>["fetchMock"], metodo: string) =>
  fetchMock.mock.calls
    .filter(([url, init]) => String(url).includes("/memoria") && init?.method === metodo)
    .map(([url, init]) => [String(url), JSON.parse(String(init?.body))]);

describe("El borrador de la memoria", TEST_LENTO, () => {
  beforeEach(() => conPantalla(1440));
  afterEach(() => vi.clearAllMocks());

  it("se pide con el botón y enseña cada apartado según se redacta", async () => {
    const { fetchMock } = montar({
      [`POST ${MEMORIA}`]: respuesta(
        202,
        memoria({
          en_marcha: true,
          apartados: [
            apartado(),
            apartado({ id: 2, criterio: "Transferibilidad", estado: "pendiente", texto_ia: null }),
          ],
        }),
      ),
    });
    const region = await panel();
    // Nada se pide solo: cuesta IA de la organización.
    const pedir = await within(region).findByRole("button", { name: "Redactar borrador" });
    expect(cuerpos(fetchMock, "POST")).toEqual([]);
    fireEvent.click(pedir);

    expect(await within(region).findByRole("status")).toHaveTextContent("Redactando: 1 de 2 apartados listos.");
    expect(cuerpos(fetchMock, "POST")).toEqual([[`${MEMORIA}?organization_id=7`, { apartado_id: null }]]);
    expect(within(region).getByText("Borrador de la IA")).toBeInTheDocument();
    expect(within(region).getByText("En cola")).toBeInTheDocument();
    expect(within(region).getByText("[Completar: equipo que asignas]").tagName).toBe("MARK");
  });

  it("sin criterios de juicio de valor lo dice y no ofrece redactar", async () => {
    montar({
      [`GET ${MEMORIA}`]: memoria({
        apartados: [],
        sin_estructura: "El pliego no trae criterios de juicio de valor.",
      }),
    });
    const region = await panel();
    expect(await within(region).findByText("El pliego no trae criterios de juicio de valor.")).toBeInTheDocument();
    expect(within(region).queryByRole("button")).not.toBeInTheDocument();
  });

  it("si se queda a medias dice por qué y deja seguir; otro apartado se corrige igual", async () => {
    const { fetchMock } = montar({
      [`GET ${MEMORIA}`]: memoria({
        apartados: [
          apartado(),
          apartado({
            id: 2,
            criterio: "Transferibilidad",
            estado: "pendiente",
            motivo: "Presupuesto de IA agotado.",
            texto_ia: null,
          }),
        ],
      }),
      [`POST ${MEMORIA}`]: respuesta(429, { detail: "Presupuesto de IA agotado hasta mañana." }),
    });
    const region = await panel();
    expect(await within(region).findByText("Presupuesto de IA agotado.")).toBeInTheDocument();
    fireEvent.click(within(region).getByRole("button", { name: "Seguir redactando" }));
    expect(await within(region).findByText("Presupuesto de IA agotado hasta mañana.")).toBeInTheDocument();
    expect(cuerpos(fetchMock, "POST")).toHaveLength(1);
    // Lo ya redactado sigue ahí.
    expect(within(region).getByRole("button", { name: "Corregir: Plan de implantación" })).toBeEnabled();
  });

  it("corregir guarda con la versión que se veía, y un extracto propio se añade con su fuente", async () => {
    const { fetchMock } = montar({
      [`GET ${MEMORIA}`]: memoria({ apartados: [apartado({ version: 4 })] }),
      [`PATCH ${MEMORIA}/1`]: memoria({
        apartados: [apartado({ version: 5, texto_editado: "Texto del equipo.", editado_at: "2026-10-01T10:00:00Z" })],
      }),
    });
    const region = await panel();
    fireEvent.click(
      await within(region).findByRole("button", { name: "Añadir al texto el extracto de Propuesta 2025.pdf" }),
    );
    const campo = within(region).getByRole("textbox", { name: "Texto de Plan de implantación" });
    expect(campo).toHaveValue(`${apartado().texto_ia}\n\n«Migramos el ERP en nueve meses.» (Propuesta 2025.pdf, p. 3)`);
    fireEvent.change(campo, { target: { value: "Texto del equipo." } });
    fireEvent.click(within(region).getByRole("button", { name: "Guardar" }));

    expect(await within(region).findByText("Borrador de la IA, corregido por tu equipo")).toBeInTheDocument();
    expect(cuerpos(fetchMock, "PATCH")).toEqual([
      [`${MEMORIA}/1?organization_id=7`, { texto: "Texto del equipo.", expected_version: 4 }],
    ]);
    // El borrador de la IA no se pierde: queda debajo.
    expect(within(region).getByText("Borrador de la IA")).toBeInTheDocument();
  });

  it("si otra persona guardó antes, conserva lo escrito, enseña lo suyo y deja decidir", async () => {
    const { servidor, fetchMock } = montar({
      [`GET ${MEMORIA}`]: memoria(),
      [`PATCH ${MEMORIA}/1`]: respuesta(409, { detail: "Otra persona cambió este apartado." }),
    });
    const region = await panel();
    fireEvent.click(await within(region).findByRole("button", { name: "Corregir: Plan de implantación" }));
    fireEvent.change(within(region).getByRole("textbox"), { target: { value: "Lo mío." } });
    servidor.api[`GET ${MEMORIA}`] = memoria({
      apartados: [apartado({ version: 2, texto_editado: "Lo de Ana.", editado_at: "2026-10-01T10:00:00Z" })],
    });
    fireEvent.click(within(region).getByRole("button", { name: "Guardar" }));

    expect(await within(region).findByText(/Otra persona ha cambiado este texto/)).toBeInTheDocument();
    expect(within(region).getByText("Lo de Ana.")).toBeInTheDocument();
    expect(within(region).getByRole("textbox")).toHaveValue("Lo mío.");
    expect(toast.success).not.toHaveBeenCalled();

    fireEvent.click(within(region).getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(cuerpos(fetchMock, "PATCH")).toHaveLength(2));
    expect(cuerpos(fetchMock, "PATCH")[1][1]).toEqual({ texto: "Lo mío.", expected_version: 2 });
  });

  it("redacta otra vez solo ese apartado, y descartar lo corregido se confirma", async () => {
    const editado = apartado({ version: 3, texto_editado: "Lo nuestro.", editado_at: "2026-09-30T10:00:00Z" });
    const { fetchMock } = montar({
      [`GET ${MEMORIA}`]: memoria({ apartados: [editado] }),
      [`POST ${MEMORIA}`]: respuesta(202, memoria({ apartados: [editado] })),
      [`PATCH ${MEMORIA}/1`]: memoria(),
    });
    const region = await panel();
    // Hay un borrador posterior a lo corregido: se avisa, no se pisa.
    expect(await within(region).findByText(/La IA ha redactado otra versión/)).toBeInTheDocument();
    fireEvent.click(within(region).getByRole("button", { name: "Redactar otra vez: Plan de implantación" }));
    await waitFor(() => expect(cuerpos(fetchMock, "POST").map(([, cuerpo]) => cuerpo)).toEqual([{ apartado_id: 1 }]));
    expect(within(region).getByText("Lo nuestro.")).toBeInTheDocument();

    const descartar = within(region).getByRole("button", { name: "Descartar lo corregido: Plan de implantación" });
    await waitFor(() => expect(descartar).toBeEnabled());
    fireEvent.click(descartar);
    expect(cuerpos(fetchMock, "PATCH")).toEqual([]);
    fireEvent.click(within(region).getByRole("button", { name: "Descartar" }));
    await waitFor(() => expect(within(region).queryByText("Lo nuestro.")).not.toBeInTheDocument());
    expect(cuerpos(fetchMock, "PATCH")[0][1]).toEqual({ texto: null, expected_version: 3 });
  });

  it("enseña lo que la comprobación quitó y de qué páginas sale", async () => {
    const fuente = apartado().fuentes![0];
    montar({
      [`GET ${MEMORIA}`]: memoria({
        apartados: [apartado({ fuentes: [fuente, { ...fuente, afirmacion: "Otra frase de la misma página." }] })],
      }),
    });
    const region = await panel();
    expect(await within(region).findByText(/Máximo 20 páginas para este apartado/)).toBeInTheDocument();
    expect(within(region).getAllByRole("button", { name: "PPT.pdf, p. 34" })).toHaveLength(1);
    expect(within(region).getByText("Para revisar (1)")).toBeInTheDocument();
    expect(within(region).getByText("«Contamos con 40 ingenieros.»")).toBeInTheDocument();
  });

  it("descarga el Word", async () => {
    montar({ [`GET ${MEMORIA}`]: memoria(), [`GET ${MEMORIA}.docx`]: new Response("PK") });
    const region = await panel();
    fireEvent.click(await within(region).findByRole("button", { name: "Descargar Word" }));
    await waitFor(() =>
      expect(guardarFichero).toHaveBeenCalledWith("memoria-tecnica-2026_0410.docx", expect.anything()),
    );
  });

  it("quien solo lee ve el texto y lo descarga, sin nada que escribir", async () => {
    montar({ [`GET ${MEMORIA}`]: memoria() }, "viewer");
    const region = await panel();
    expect(await within(region).findByText("Borrador de la IA")).toBeInTheDocument();
    expect(within(region).getByRole("button", { name: "Descargar Word" })).toBeInTheDocument();
    await waitFor(() =>
      expect(
        within(region).queryByRole("button", { name: /^(Corregir|Redactar|Seguir|Añadir|Descartar)/ }),
      ).not.toBeInTheDocument(),
    );
  });

  it("descartar un apartado no se lleva lo que se está corrigiendo en otro", async () => {
    const { fetchMock } = montar({
      [`GET ${MEMORIA}`]: memoria({
        apartados: [
          apartado({ texto_editado: "Lo nuestro.", editado_at: "2026-10-02T10:00:00Z" }),
          apartado({ id: 2, criterio: "Transferibilidad" }),
        ],
      }),
      [`PATCH ${MEMORIA}/1`]: memoria(),
    });
    const region = await panel();
    fireEvent.click(
      await within(region).findByRole("button", { name: "Descartar lo corregido: Plan de implantación" }),
    );
    fireEvent.click(within(region).getByRole("button", { name: "Corregir: Transferibilidad" }));
    const campo = within(region).getByRole("textbox", { name: "Texto de Transferibilidad" });
    fireEvent.change(campo, { target: { value: "A medias." } });

    const descartar = within(region).getByRole("button", { name: "Descartar" });
    expect(descartar).toBeDisabled();
    fireEvent.click(descartar);
    expect(campo).toHaveValue("A medias.");
    expect(cuerpos(fetchMock, "PATCH")).toEqual([]);
  });

  it("mientras guarda no deja escribir ni añadir: se perdería al cerrar", async () => {
    let contestar = (_: unknown) => {};
    montar({
      [`GET ${MEMORIA}`]: memoria(),
      [`PATCH ${MEMORIA}/1`]: () => new Promise((resolver) => (contestar = resolver)),
    });
    const region = await panel();
    fireEvent.click(await within(region).findByRole("button", { name: "Corregir: Plan de implantación" }));
    const campo = within(region).getByRole("textbox");
    fireEvent.change(campo, { target: { value: "Lo mío." } });
    expect(campo).not.toHaveAttribute("readonly");
    fireEvent.click(within(region).getByRole("button", { name: "Guardar" }));

    expect(await within(region).findByRole("button", { name: "Guardando…" })).toBeDisabled();
    expect(campo).toHaveAttribute("readonly");
    expect(within(region).getByRole("button", { name: /^Añadir al texto/ })).toBeDisabled();
    contestar(memoria({ apartados: [apartado({ version: 2, texto_editado: "Lo mío." })] }));
    await waitFor(() => expect(within(region).queryByRole("textbox")).not.toBeInTheDocument());
  });

  it("de un criterio retirado dice que se quita entero, y el foco no se pierde", async () => {
    const retirado = apartado({ id: 2, criterio: "Calidad", vigente: false, texto_editado: "Lo nuestro." });
    montar({
      [`GET ${MEMORIA}`]: memoria({ apartados: [apartado(), retirado] }),
      [`PATCH ${MEMORIA}/2`]: memoria(),
    });
    const region = await panel();
    fireEvent.click(await within(region).findByRole("button", { name: "Descartar lo corregido: Calidad" }));
    expect(within(region).getByText(/Se quita el apartado con el texto de tu equipo/)).toBeInTheDocument();
    fireEvent.click(within(region).getByRole("button", { name: "Descartar" }));
    await waitFor(() => expect(within(region).queryByText("Lo nuestro.")).not.toBeInTheDocument());
    expect(region).toContainElement(document.activeElement as HTMLElement);
  });

  it("propone permitir las citas solo a quien puede y mientras no haya ninguna", async () => {
    const propuesta = /Si permites que se citen tus adjuntos/;
    const sinPermisos = memoria({ sin_documentos_propios: true, apartados: [apartado({ documentos_propios: [] })] });
    const { unmount } = montar({ [`GET ${MEMORIA}`]: sinPermisos });
    expect(await within(await panel()).findByText(propuesta)).toBeInTheDocument();
    unmount();

    // Hay documentos permitidos, aunque ninguno hable de estos criterios.
    const conPermiso = montar({ [`GET ${MEMORIA}`]: { ...sinPermisos, sin_documentos_propios: false } });
    await within(await panel()).findByText("Borrador de la IA");
    expect(screen.queryByText(propuesta)).not.toBeInTheDocument();
    conPermiso.unmount();

    montar({ [`GET ${MEMORIA}`]: sinPermisos }, "viewer");
    await within(await panel()).findByText("Borrador de la IA");
    await waitFor(() => expect(screen.queryByText(propuesta)).not.toBeInTheDocument());
  });

  it("si dos lotes repiten el criterio, se ve lo que dice cada uno", async () => {
    montar({
      [`GET ${MEMORIA}`]: memoria({
        apartados: [apartado({ descripcion: "Lote 1: sede." }), apartado({ id: 2, descripcion: "Lote 2: almacén." })],
      }),
    });
    const region = await panel();
    await within(region).findByText("Lote 1: sede.");
    const [uno, dos] = within(region).getAllByRole("heading", { name: "Plan de implantación" });
    expect(uno.closest("summary")).toHaveTextContent("Lote 1: sede.");
    expect(dos.closest("summary")).toHaveTextContent("Lote 2: almacén.");
  });

  it("dice de quién es el texto también mientras se redacta otra vez o si falla", async () => {
    montar({
      [`GET ${MEMORIA}`]: memoria({
        en_marcha: true,
        apartados: [
          apartado({ estado: "pendiente", texto_editado: "Lo nuestro.", editado_at: "2026-10-02T10:00:00Z" }),
          apartado({ id: 2, criterio: "Transferibilidad", estado: "error", motivo: "Vuelve a pedirlo." }),
          apartado({ id: 3, criterio: "Calidad", estado: "pendiente", texto_ia: null }),
        ],
      }),
    });
    const region = await panel();
    await within(region).findByText("Lo nuestro.");
    const resumen = (criterio: string) =>
      within(region).getByRole("heading", { name: criterio }).closest("summary")?.textContent;
    expect(resumen("Plan de implantación")).toMatch(/Borrador de la IA, corregido por tu equipo.*En cola/);
    expect(resumen("Transferibilidad")).toMatch(/Borrador de la IA.*No se pudo redactar/);
    expect(resumen("Calidad")).toMatch(/puntosEn cola$/);
  });

  it("lo corregido enseña a la vista los avisos que siguen en el texto, y dice de dónde salió", async () => {
    const garantia = { motivo: "compromiso" as const, texto: "Ampliamos la garantía a 60 meses sin coste." };
    const corregido = {
      texto_editado: "Ampliamos la garantía, a 60 meses, sin coste.",
      editado_at: "2026-10-02T10:00:00Z",
      avisos: [garantia, { motivo: "empresa" as const, texto: "Contamos con 40 ingenieros." }],
      avisos_en_editado: [garantia],
    };
    montar({
      [`GET ${MEMORIA}`]: memoria({
        apartados: [
          apartado(corregido),
          apartado({ id: 2, criterio: "Calidad", texto_ia: null, avisos: [], texto_editado: "Lo nuestro." }),
        ],
      }),
    });
    const region = await panel();
    const fila = (await within(region).findByText(corregido.texto_editado)).closest("li") as HTMLElement;
    const [aviso] = within(fila).getAllByText(`«${garantia.texto}»`);
    expect(aviso).toBeVisible();
    expect(within(fila).getByText("«Contamos con 40 ingenieros.»")).not.toBeVisible();

    const resumen = (criterio: string) =>
      within(region).getByRole("heading", { name: criterio }).closest("summary")?.textContent;
    expect(resumen("Plan de implantación")).toMatch(/Borrador de la IA, corregido por tu equipo/);
    expect(resumen("Calidad")).toMatch(/Texto de tu equipo/);
  });

  it("descartar manda la versión que se confirmó: lo que otra persona guardó entretanto no se borra", async () => {
    const { servidor, cliente, fetchMock } = montar({
      [`GET ${MEMORIA}`]: memoria({ apartados: [apartado({ version: 3, texto_editado: "Lo nuestro." })] }),
      [`PATCH ${MEMORIA}/1`]: respuesta(409, { detail: "Otra persona cambió este apartado." }),
    });
    const region = await panel();
    fireEvent.click(
      await within(region).findByRole("button", { name: "Descartar lo corregido: Plan de implantación" }),
    );
    // Llega por sondeo con la confirmación abierta.
    servidor.api[`GET ${MEMORIA}`] = memoria({ apartados: [apartado({ version: 4, texto_editado: "Lo de Ana." })] });
    void cliente.invalidateQueries({ queryKey: ["pursuits", "memoria"] });
    await within(region).findByText("Lo de Ana.");
    fireEvent.click(within(region).getByRole("button", { name: "Descartar" }));

    await waitFor(() =>
      expect(cuerpos(fetchMock, "PATCH").map(([, cuerpo]) => cuerpo)).toEqual([{ texto: null, expected_version: 3 }]),
    );
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(within(region).getByText("Lo de Ana.")).toBeInTheDocument();
    // Para borrar lo de Ana hay que volver a confirmarlo, ya con su texto a la vista.
    expect(within(region).queryByRole("button", { name: "Descartar" })).not.toBeInTheDocument();
  });

  it("si no se puede redactar otra vez, lo dice junto al botón de ese apartado", async () => {
    montar({
      [`GET ${MEMORIA}`]: memoria({ apartados: [apartado(), apartado({ id: 2, criterio: "Calidad" })] }),
      [`POST ${MEMORIA}`]: respuesta(429, { detail: "Presupuesto de IA agotado hasta mañana." }),
    });
    const region = await panel();
    const boton = await within(region).findByRole("button", { name: "Redactar otra vez: Plan de implantación" });
    fireEvent.click(boton);
    const error = await within(region).findByRole("alert");
    expect(error).toHaveTextContent("Presupuesto de IA agotado hasta mañana.");
    expect(boton.closest("li")).toContainElement(error);
  });

  it("si deja de poder leer cómo va, lo dice y conserva lo redactado", async () => {
    const { servidor, cliente } = montar({ [`GET ${MEMORIA}`]: memoria({ en_marcha: true }) });
    const region = await panel();
    expect(await within(region).findByText(/^Redactando: 1 de 1/)).toBeInTheDocument();
    servidor.api[`GET ${MEMORIA}`] = respuesta(503, { detail: "caído" });
    void cliente.invalidateQueries({ queryKey: ["pursuits", "memoria"] });

    const error = await within(region).findByRole("alert");
    expect(error).toHaveTextContent("No se pudo actualizar el borrador");
    expect(within(region).queryByText(/^Redactando/)).not.toBeInTheDocument();
    expect(within(region).getByText(/El plan parte del cronograma que pide el pliego/)).toBeInTheDocument();

    servidor.api[`GET ${MEMORIA}`] = memoria();
    fireEvent.click(within(error).getByRole("button", { name: "Reintentar" }));
    await waitFor(() => expect(within(region).queryByRole("alert")).not.toBeInTheDocument());
  });

  it("no promete que lo de la empresa esté quitado: pide revisarlo entero", async () => {
    montar({ [`GET ${MEMORIA}`]: memoria() });
    expect(await panel()).toHaveTextContent(/revísalo entero antes de presentarlo/);
  });

  it("no deja actualizar el borrador con un apartado a medio corregir", async () => {
    const { fetchMock } = montar({ [`GET ${MEMORIA}`]: memoria({ pliego_cambiado: true }) });
    const region = await panel();
    const actualizar = await within(region).findByRole("button", { name: "Actualizar el borrador" });
    expect(actualizar).toBeEnabled();
    fireEvent.click(within(region).getByRole("button", { name: "Corregir: Plan de implantación" }));
    expect(actualizar).toBeDisabled();
    expect(within(region).getByText(/Guarda o cancela antes lo que estás corrigiendo/)).toBeInTheDocument();
    fireEvent.click(within(region).getByRole("button", { name: "Cancelar" }));
    expect(actualizar).toBeEnabled();
    expect(cuerpos(fetchMock, "POST")).toEqual([]);
  });

  it("si alguien quita el apartado que se corrige, el texto se queda para copiarlo y el panel sigue", async () => {
    const { servidor } = montar({
      [`GET ${MEMORIA}`]: memoria(),
      [`PATCH ${MEMORIA}/1`]: respuesta(404, { detail: "Ese apartado no existe en esta memoria." }),
    });
    const copiado = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText: copiado } });
    const region = await panel();
    fireEvent.click(await within(region).findByRole("button", { name: "Corregir: Plan de implantación" }));
    fireEvent.change(within(region).getByRole("textbox"), { target: { value: "Media tarde de trabajo." } });
    servidor.api[`GET ${MEMORIA}`] = memoria({ apartados: [apartado({ id: 2, criterio: "Calidad" })] });
    fireEvent.click(within(region).getByRole("button", { name: "Guardar" }));

    const suelto = await within(region).findByRole("textbox", { name: "Tu texto de Plan de implantación" });
    expect(suelto).toHaveValue("Media tarde de trabajo.");
    fireEvent.click(within(region).getByRole("button", { name: "Copiar texto" }));
    expect(copiado).toHaveBeenCalledWith("Media tarde de trabajo.");

    fireEvent.click(within(region).getByRole("button", { name: "Cerrar" }));
    expect(within(region).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(region).getByRole("button", { name: "Corregir: Calidad" })).toBeEnabled();
  });

  it("pregunta antes de cambiar de vista con un apartado a medio corregir", async () => {
    montar({ [`GET ${MEMORIA}`]: memoria() });
    const region = await panel();
    fireEvent.click(await within(region).findByRole("button", { name: "Corregir: Plan de implantación" }));
    fireEvent.change(within(region).getByRole("textbox"), { target: { value: "A medias." } });
    fireEvent.click(screen.getByRole("tab", { name: /Precio/ }));

    const dialogo = await screen.findByRole("dialog", { name: "Tienes cambios sin guardar" }, DESCARGA);
    fireEvent.click(within(dialogo).getByRole("button", { name: "Seguir editando" }));
    expect(screen.getByRole("textbox", { name: "Texto de Plan de implantación" })).toHaveValue("A medias.");
  });
});
