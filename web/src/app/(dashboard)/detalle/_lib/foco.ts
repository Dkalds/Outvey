/** El foco, a la licitación del cursor: a su fila o, en el móvil, al título que abre su tarjeta. */
export function enfocarCursor(opciones?: FocusOptions) {
  const fila = document.querySelector<HTMLElement>('[data-detalle-row="cursor"]');
  (fila?.matches("[tabindex]") ? fila : fila?.querySelector<HTMLElement>("h2 a, h3 a"))?.focus(opciones);
}

/**
 * El foco, a la ficha que está al lado de la tabla: a la caja que se desplaza, para que las flechas
 * la muevan, o a su hueco si aún está llegando. `false` si no hay ninguna al lado.
 */
export function enfocarFicha(): boolean {
  const hueco = document.querySelector<HTMLElement>("[data-ficha-anclada]");
  (hueco?.querySelector<HTMLElement>("[data-ficha-cuerpo]") ?? hueco)?.focus({ preventScroll: true });
  return hueco != null;
}
