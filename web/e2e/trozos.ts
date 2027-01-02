import type { Page } from "./base";

/**
 * Retiene, hasta `soltar()`, los trozos de JavaScript cuyo contenido casa. Sin retenerlos no se ve que un
 * `dynamic` sin frontera propia cambia la pantalla por su esqueleto mientras llega.
 */
export async function retenerTrozos(page: Page, contenido: RegExp) {
  let soltar = () => {};
  const suelto = new Promise<void>((resolver) => (soltar = resolver));
  const retenidos: string[] = [];
  await page.route("**/_next/static/**/*.js", async (ruta) => {
    const respuesta = await ruta.fetch();
    const pieza = (await respuesta.text()).match(contenido)?.[0];
    if (pieza) {
      retenidos.push(pieza);
      await suelto;
    }
    await ruta.fulfill({ response: respuesta });
  });
  return { retenidos, soltar: () => soltar() };
}
