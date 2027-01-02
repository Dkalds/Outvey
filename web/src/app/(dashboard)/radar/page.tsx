import { cookies } from "next/headers";
import { PrefetchServidor } from "@/components/prefetch-servidor";
import { OrganizacionDelServidor } from "@/hooks/use-organizacion-precargada";
import type { SearchParamsServidor } from "@/lib/filter-params";
import { COOKIE_ORGANIZACION, idDeOrganizacion } from "@/lib/organizacion-cookie";
import { consultasRadar } from "./_lib/prefetch";
import { RadarView } from "./_components/radar-view";

/**
 * Radar en servidor: pide la Bandeja mientras renderiza y se la entrega hidratada a
 * `RadarView`, que es la pantalla cliente de siempre. La organización sale de la
 * cookie, salvo que el enlace traiga la suya (`?org=`, los avisos push).
 *
 * El prefetch vivía en `layout.tsx` y eso tenía dos costes. El `loading.tsx` de un
 * segmento envuelve su página pero no su layout, así que el `await` dejaba la
 * navegación en el esqueleto genérico del dashboard en vez del propio del Radar. Y
 * con un `loading.tsx` en el segmento, cada prefetch del enlace del rail —presente en
 * todas las pantallas— habría ejecutado el layout y sus llamadas a la API. En la
 * página no pasa ninguna de las dos cosas: el prefetch de un `<Link>` a una ruta
 * dinámica se detiene en el `loading.tsx` y no la ejecuta.
 */
export default async function RadarPage({ searchParams }: { searchParams: Promise<SearchParamsServidor> }) {
  const [search, galletas] = await Promise.all([searchParams, cookies()]);
  const organizationId =
    idDeOrganizacion([search.org].flat()[0]) ?? idDeOrganizacion(galletas.get(COOKIE_ORGANIZACION)?.value);
  return (
    <OrganizacionDelServidor id={organizationId}>
      <PrefetchServidor consultas={consultasRadar(search, organizationId)}>
        <RadarView />
      </PrefetchServidor>
    </OrganizacionDelServidor>
  );
}
