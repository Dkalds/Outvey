"use client";

import { type ComponentType, useEffect, useState } from "react";
import { reportError } from "@/lib/report-error";

/**
 * Una pieza que llega con su propio `import()` y que, si no llega, no se lleva la pantalla.
 *
 * Va en estado y no con `dynamic`: `React.lazy` lanza el fallo al pintar, que sube hasta el `error.tsx` de la
 * ruta —o, en el marco, hasta `global-error.tsx`, y cae la aplicación—, y se lo guarda, así que reintentar no la vuelve a pedir. También enseña su hueco 300 ms aunque el trozo
 * ya esté.
 *
 * `de` es para qué se necesita ahora: con otro valor se vuelve a pedir sola la que no llegó.
 */
export function usePieza<P>(
  /** Fuera del componente, para que no cambie en cada pintado; `null` si aún no hace falta. */
  cargar: (() => Promise<ComponentType<P>>) | null,
  de: string | null,
  deEntrada: ComponentType<P> | null = null,
) {
  const [Pieza, setPieza] = useState(() => deEntrada);
  const [caida, setCaida] = useState<{ de: string | null; error: unknown } | null>(null);
  const error = !Pieza && caida?.de === de ? caida.error : null;
  useEffect(() => {
    if (!cargar || Pieza || error) return;
    cargar().then(
      (componente) => setPieza(() => componente),
      (motivo: unknown) => {
        reportError("usePieza", motivo);
        setCaida({ de, error: motivo });
      },
    );
  }, [cargar, Pieza, error, de]);
  return {
    Pieza,
    /** Falló alguna vez: el hueco que deja se explica, también mientras se vuelve a pedir. */
    caida: caida !== null,
    error,
    reintentar: () => setCaida({ de, error: null }),
  };
}
