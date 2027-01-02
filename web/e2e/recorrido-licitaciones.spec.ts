// Recorre CU-02 de docs/casos-de-uso.md: filtrar la lista y volver con «Atrás».
// El historial del navegador no existe en jsdom, y `nuqs` lee y escribe en él.
import { expect, test, type Page } from "./base";
import { SEED_LICITACION } from "./fixtures";
import { retenerTrozos, tirarTrozos } from "./trozos";

test("«Atrás» quita el filtro que se acaba de escribir, sin salir de la lista", async ({ page }) => {
  await page.goto("/detalle");
  const titular = page.getByRole("heading", { level: 1 });
  await expect(titular).toHaveText(/^\d+ licitaciones abiertas$/, { timeout: 20_000 });
  const campo = page.getByRole("searchbox", { name: "Filtrar escribiendo" });
  await campo.fill("más de 100 mil");
  await campo.press("Enter");
  await expect(page).toHaveURL(/importe_min=100000/);
  await expect(titular).toContainText("100 mil");

  await page.goBack();
  await expect(page).toHaveURL(/\/detalle$/);
  await expect(titular).toHaveText(/^\d+ licitaciones abiertas$/);
});

test("de las abiertas se pasa a las cerradas con los filtros puestos, y «Atrás» devuelve las abiertas", async ({
  page,
}) => {
  await page.goto("/detalle?importe_min=1000");
  const titular = page.getByRole("heading", { level: 1 });
  await expect(titular).toHaveText(/^\d+ licitaciones abiertas de 1000\s€ o más$/, { timeout: 20_000 });
  await page.getByRole("button", { name: "Cerradas", exact: true }).click();
  await expect(titular).toHaveText(/^\d+ licitaciones cerradas de 1000\s€ o más$/);
  await expect(page).toHaveURL(/importe_min=1000&plazo=cerradas/);
  await page.reload();
  await expect(titular).toHaveText(/^\d+ licitaciones cerradas de 1000\s€ o más$/, { timeout: 20_000 });

  await page.goBack();
  await expect(page).toHaveURL(/\/detalle\?importe_min=1000$/);
  await expect(titular).toHaveText(/^\d+ licitaciones abiertas de 1000\s€ o más$/);
});

test("tras «Atrás», las columnas que se eligen se siguen recordando", async ({ page }) => {
  const columna = (nombre: string) => page.getByRole("button", { name: `Menú de ${nombre}` });
  const ocultar = async (nombre: string) => {
    await columna(nombre).click();
    const menu = page.getByRole("dialog", { name: `Columna ${nombre}` });
    await menu.getByRole("button", { name: "Ocultar la columna" }).click();
    await expect(columna(nombre)).toBeHidden();
  };
  await page.goto("/detalle");
  await expect(columna("Tecnología")).toBeVisible({ timeout: 20_000 });
  await ocultar("Tecnología");
  await page.getByRole("button", { name: /^De 1 M € o más/ }).click();
  await expect(page).toHaveURL(/importe_min=1000000/);
  await ocultar("Importe");
  await page.goBack();
  await expect(columna("Importe")).toBeVisible();
  // Las de las abiertas no se van con las cerradas.
  await page.getByRole("button", { name: "Cerradas", exact: true }).click();
  await expect(columna("Adjudicatario")).toBeVisible();
  await page.goBack();
  await expect(columna("Comunidad")).toBeVisible();
  await ocultar("Comunidad");

  await page.goto("/detalle");
  await expect(columna("Importe")).toBeVisible({ timeout: 20_000 });
  await expect(columna("Tecnología")).toBeHidden();
  await expect(columna("Comunidad")).toBeHidden();
});

test("en una tableta los mandos dicen su nombre, también el que no se puede pulsar", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto("/detalle?importe_min=999999999999");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^0 licitaciones/, { timeout: 20_000 });
  const exportar = page.getByRole("button", { name: "Exportar la lista" });
  await expect(exportar).toBeDisabled();
  const { x, y } = (await exportar.boundingBox())!;
  await page.mouse.move(x + 10, y + 10);
  await expect(page.getByRole("tooltip")).toHaveText("Exportar");
});

test("mientras llega el comparador, la tabla sigue a la vista", async ({ page }) => {
  const { retenidos, soltar } = await retenerTrozos(page, /Comparar también las fichas/);
  await page.goto("/detalle");
  const casillas = page.getByRole("row").getByRole("checkbox", { name: /^Seleccionar / });
  await casillas.nth(2).click({ timeout: 20_000 });
  await casillas.nth(1).click();
  const comparar = page.getByRole("button", { name: "Comparar (2)" });
  await comparar.press("Enter");
  await expect.poll(() => retenidos).toHaveLength(1);
  await expect(page.getByRole("table")).toBeVisible();
  await expect(comparar).toBeFocused();

  soltar();
  await expect(page.getByRole("dialog")).toBeVisible();
});

test("al llegar la ficha anclada, la tabla no cambia de ancho", async ({ page }) => {
  // El ancho de su hoja: en esta pantalla solo lo lleva el trozo del inspector.
  const { retenidos, soltar } = await retenerTrozos(page, /min\(36rem,94vw\)/);
  const ancho = async () => (await page.getByRole("table").boundingBox())!.width;
  await page.goto(`/detalle?lic=${SEED_LICITACION.id}`);
  await expect(page.getByRole("table")).toBeVisible({ timeout: 20_000 });
  await expect.poll(() => retenidos).toHaveLength(1);
  const antes = await ancho();

  soltar();
  await expect(page.getByRole("complementary", { name: "Ficha de la licitación" })).toBeVisible();
  expect(await ancho()).toBe(antes);
});

// A 1280 la ficha va anclada junto a la tabla; a 1024, en una hoja encima.
for (const ancho of [1280, 1024]) {
  test(`a ${ancho} px, si no llega el panel de la ficha la lista sigue, y se puede reintentar`, async ({ page }) => {
    await page.setViewportSize({ width: ancho, height: 800 });
    const { caidos, recuperar } = await tirarTrozos(page, /min\(36rem,94vw\)/);
    await page.goto("/detalle");
    const titulo = page.getByRole("row").getByRole("link", { name: SEED_LICITACION.titulo });
    await expect.poll(() => caidos.length, { timeout: 20_000 }).toBeGreaterThan(0);
    const tabla = page.getByRole("table");
    const antes = (await tabla.boundingBox())!.width;
    await titulo.click();
    const ficha = page.getByRole("complementary", { name: "Ficha de la licitación" });
    await expect(ficha.getByRole("alert")).toContainText("Si se repite, recarga la página.");
    await expect(titulo).toBeVisible();
    // Encima no le quita sitio a la tabla; anclada, sí.
    if (ancho < 1280) expect((await tabla.boundingBox())!.width).toBe(antes);

    recuperar();
    await ficha.getByRole("button", { name: "Reintentar" }).press("Enter");
    await expect(page.getByRole("button", { name: "Abrir la ficha completa" })).toBeVisible();
    await expect(page.locator("body")).not.toBeFocused();
  });
}

for (const [como, volverAPedir] of [
  [
    "al marcar otra fila",
    (page: Page) =>
      page
        .getByRole("checkbox", { name: /^Seleccionar / })
        .nth(3)
        .click(),
  ],
  ["al reintentar", (page: Page) => page.getByRole("button", { name: "Reintentar" }).press("Enter")],
] as const) {
  test(`si no llega la barra de selección la lista sigue, lo dice, y ${como} se vuelve a pedir`, async ({ page }) => {
    const { caidos, recuperar } = await tirarTrozos(page, /Limpiar selección/);
    await page.goto("/detalle");
    await expect.poll(() => caidos.length, { timeout: 20_000 }).toBeGreaterThan(0);
    await page
      .getByRole("row")
      .getByRole("checkbox", { name: /^Seleccionar / })
      .nth(1)
      .click();
    const aviso = page.getByText("No se pudieron cargar las acciones de la selección");
    await expect(aviso).toBeVisible();

    recuperar();
    await volverAPedir(page);
    await expect(page.getByRole("group", { name: "Selección" })).toBeVisible();
    await expect(aviso).toBeHidden();
    await expect(page.locator("body")).not.toBeFocused();
  });
}

// El titular dice los filtros, y «Quitar todos» y «Avísame» salen con el primero: si algo saltara de línea, la tabla
// bajaría. A 1250 px es donde menos sobra: los mandos acaban de ganar su nombre.
for (const ancho of [768, 1130, 1250, 1280]) {
  test(`a ${ancho} px, poner filtros no mueve la tabla`, async ({ page }) => {
    await page.setViewportSize({ width: ancho, height: 800 });
    const alto = async (consulta: string, dice: RegExp) => {
      await page.goto(`/detalle${consulta}`);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(dice, { timeout: 20_000 });
      await page.evaluate(() => document.fonts.ready);
      return (await page.getByRole("table").boundingBox())!.y;
    };
    const deSiempre = await alto("", /^\d+ licitaciones abiertas$/);
    expect(await alto("?tecnologia=SAP&ccaa=Madrid", /SAP.*Madrid/)).toBe(deSiempre);
    // Acaba en «y 2 más» o en «con Score de 60 o más», según lo que quepa.
    expect(
      await alto("?tecnologia=SAP&ccaa=Madrid&importe_min=100000&score_min=60&cierre_hasta=2099-01-01", /SAP.* más$/),
    ).toBe(deSiempre);
  });
}

test.describe("en el móvil", () => {
  test.use({ viewport: { width: 375, height: 812 }, hasTouch: true });

  const fichaCompleta = (page: Page) => page.getByRole("region", { name: "Ficha completa de la licitación" });
  const abrirFicha = async (page: Page) => {
    await page.goto("/detalle");
    const titulo = page.getByRole("heading", { name: SEED_LICITACION.titulo }).getByRole("link");
    await titulo.click({ timeout: 20_000 });
  };

  test("la ficha se abre con su barra antes de que llegue el contenido, y el foco se queda en ella", async ({
    page,
  }) => {
    const { retenidos, soltar } = await retenerTrozos(page, /ficha-competencia/);
    await abrirFicha(page);
    await expect.poll(() => retenidos).toHaveLength(1);
    const ficha = fichaCompleta(page);
    await expect(ficha.getByRole("button", { name: "Volver a la tabla" })).toBeVisible();
    await expect(ficha).toBeFocused();

    soltar();
    await expect(ficha.getByRole("heading", { name: SEED_LICITACION.titulo })).toBeVisible();
    await expect(ficha).toBeFocused();
  });

  test("si el contenido de la ficha no llega, lo dice en ella y se puede reintentar", async ({ page }) => {
    const { recuperar } = await tirarTrozos(page, /ficha-competencia/);
    await abrirFicha(page);
    const ficha = fichaCompleta(page);
    await expect(ficha.getByRole("alert")).toContainText("No se pudo cargar la licitación");

    recuperar();
    await ficha.getByRole("button", { name: "Reintentar" }).click();
    await expect(ficha.getByRole("heading", { name: SEED_LICITACION.titulo })).toBeVisible();
  });

  test("en un enlace directo, la ficha que pintó el servidor no se quita mientras la página se activa", async ({
    page,
  }) => {
    // Cuenta los fotogramas sin contenido desde que se vio por primera vez.
    await page.addInitScript(() => {
      const ventana = window as Window & { visto?: boolean; sinContenido?: number };
      ventana.sinContenido = 0;
      const mirar = () => {
        const hay = !!document.querySelector("[data-ficha-completa] article")?.getClientRects().length;
        if (hay) ventana.visto = true;
        else if (ventana.visto) ventana.sinContenido! += 1;
        requestAnimationFrame(mirar);
      };
      requestAnimationFrame(mirar);
    });
    await page.goto(`/detalle?lic=${SEED_LICITACION.id}`);
    const ficha = fichaCompleta(page);
    await expect(ficha.getByRole("heading", { name: SEED_LICITACION.titulo })).toBeVisible({ timeout: 20_000 });
    // Un menú que se abre: la página ya responde.
    await expect(async () => {
      await ficha.getByRole("button", { name: "Más acciones" }).click();
      await expect(page.getByRole("menu")).toBeVisible({ timeout: 500 });
    }).toPass();
    expect(await page.evaluate(() => (window as Window & { sinContenido?: number }).sinContenido)).toBe(0);
  });

  test("«Atrás» cierra la hoja con lo filtrado puesto, y otra vez lo quita", async ({ page }) => {
    await page.goto("/detalle");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^\d+ licitaciones abiertas/, { timeout: 20_000 });
    const hoja = page.getByRole("dialog");
    await page.getByRole("button", { name: "Filtros", exact: true }).click();
    await hoja.getByRole("button", { name: /^Comunidad/ }).click();
    await hoja.getByRole("checkbox").first().click();
    await expect(page).toHaveURL(/ccaa=/);

    await page.goBack();
    await expect(hoja).toBeHidden();
    await expect(page).toHaveURL(/ccaa=/);
    await expect(page.getByRole("button", { name: "Filtros (1)" })).toBeVisible();

    await page.goBack();
    await expect(page).toHaveURL(/\/detalle$/);
    await expect(page.getByRole("button", { name: "Filtros", exact: true })).toBeVisible();
  });
});
