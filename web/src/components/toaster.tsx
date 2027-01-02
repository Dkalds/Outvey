"use client";

import { useSyncExternalStore } from "react";
import { usePieza } from "@/hooks/use-pieza";
import { alPedirAviso, avisosPedidos } from "@/lib/toast";

const cargar = () => import("@/components/toaster-sonner").then((modulo) => modulo.Toaster);

/**
 * El `Toaster` de las superficies con sesión, fuera del First Load.
 *
 * Sonner (34,5 KB) viajaba en la carga inicial de toda pantalla con sesión
 * porque este componente va en la pila común (`superficie-privada.tsx`). Ahora
 * se pide al hidratar: el HTML del servidor no pintaba nada suyo (sin avisos,
 * Sonner no dibuja la lista), y un `toast()` que llegue antes no se pierde
 * (`lib/toast.ts`). La piel y los iconos viven en `toaster-sonner.tsx`.
 *
 * Con `usePieza` y no con `dynamic`: aquí no hay `error.tsx` por encima, y si no
 * llegaba caía la aplicación entera. El siguiente aviso lo vuelve a pedir.
 */
export function Toaster() {
  const pedidos = useSyncExternalStore(alPedirAviso, avisosPedidos, avisosPedidos);
  const { Pieza } = usePieza(cargar, String(pedidos));
  return Pieza && <Pieza />;
}
