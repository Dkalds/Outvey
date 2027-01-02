import type { Page } from "./base";

/** Pasa por `alCasar` los trozos de JavaScript cuyo contenido casa. Si devuelve `false`, no llegan. */
async function interceptar(page: Page, contenido: RegExp, alCasar: (pieza: string) => Promise<boolean>) {
  await page.route("**/_next/static/**/*.js", async (ruta) => {
    const respuesta = await ruta.fetch();
    const pieza = (await respuesta.text()).match(contenido)?.[0];
    if (pieza && !(await alCasar(pieza))) await ruta.abort();
    else await ruta.fulfill({ response: respuesta });
  });
}

/**
 * Retiene, hasta `soltar()`, los trozos de JavaScript cuyo contenido casa. Sin retenerlos no se ve que un
 * `dynamic` sin frontera propia cambia la pantalla por su esqueleto mientras llega.
 */
export async function retenerTrozos(page: Page, contenido: RegExp) {
  let soltar = () => {};
  const suelto = new Promise<void>((resolver) => (soltar = resolver));
  const retenidos: string[] = [];
  await interceptar(page, contenido, async (pieza) => {
    retenidos.push(pieza);
    await suelto;
    return true;
  });
  return { retenidos, soltar: () => soltar() };
}

/** Hace fallar, hasta `recuperar()`, los trozos de JavaScript cuyo contenido casa. */
export async function tirarTrozos(page: Page, contenido: RegExp) {
  let caida = true;
  const caidos: string[] = [];
  await interceptar(page, contenido, async (pieza) => {
    if (caida) caidos.push(pieza);
    return !caida;
  });
  return {
    caidos,
    recuperar: () => {
      caida = false;
    },
  };
}
