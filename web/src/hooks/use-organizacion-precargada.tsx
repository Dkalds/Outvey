"use client";

import * as React from "react";
import { type OrganizacionActiva, useActiveOrganizationId } from "@/hooks/use-organization";

const DelServidor = React.createContext<number | undefined>(undefined);

/** La organización con la que la página pidió sus datos en servidor (`lib/organizacion-cookie.ts`). */
export function OrganizacionDelServidor({ id, children }: { id: number | undefined; children: React.ReactNode }) {
  return <DelServidor value={id}>{children}</DelServidor>;
}

/**
 * La organización activa y, mientras el navegador no la sabe (al hidratar), la que
 * usó el servidor: así el primer render encuentra en caché lo que pinta el HTML.
 *
 * Solo para la consulta que la página precarga. En `useActiveOrganizationId` lo
 * encontrarían también las que el marco pide antes por su cuenta, que el servidor no
 * pintó, y React descartaría el HTML entero (error #418).
 */
export function useOrganizacionPrecargada(): OrganizacionActiva {
  const activa = useActiveOrganizationId();
  const delServidor = React.useContext(DelServidor);
  return activa === undefined ? delServidor : activa;
}
