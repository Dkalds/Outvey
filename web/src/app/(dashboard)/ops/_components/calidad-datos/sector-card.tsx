"use client";

/**
 * De cuántas licitaciones se sabe el sector de quien compra, y qué organismos faltan.
 *
 * Solo consulta: el sector sale de lo que publica cada organismo y de la lista de
 * `config/organismos_sector.py`, que se amplía en el código. Aquí se ve a quién añadir.
 */

import { Panel, PanelEmpty, PanelTitle } from "@/components/console/panel";
import { Skeleton } from "@/components/ui/skeleton";
import type { Schemas } from "@/lib/api-types";
import { formatNumber, formatPercent } from "@/lib/utils";

export interface SectorCardProps {
  /** `null`/`undefined` = el backend no lo midió. */
  sector: Schemas["SectorDelComprador"] | null | undefined;
  isLoading: boolean;
}

export function SectorCard({ sector, isLoading }: SectorCardProps) {
  return (
    <Panel>
      <PanelTitle
        as="h2"
        title="Sector de quien compra"
        hint="Porcentaje de licitaciones cuyo organismo tiene sector"
      />
      {isLoading ? (
        <Skeleton className="h-24 w-full" />
      ) : !sector ? (
        <p className="text-tf-meta text-muted-foreground">Sin medir</p>
      ) : (
        <>
          <p className="tf-tnum text-tf-title font-semibold">{formatPercent(sector.pct)}</p>
          <p className="text-tf-meta text-muted-foreground">
            {sector.sin_sector === 0
              ? "Todas las licitaciones tienen sector"
              : sector.sin_sector === 1
                ? "1 licitación sin sector"
                : `${formatNumber(sector.sin_sector)} licitaciones sin sector`}
          </p>
          {sector.pendientes.length > 0 ? (
            <>
              <h3 className="text-tf-body mt-4 mb-2 font-medium">Organismos sin sector con más licitaciones</h3>
              <ul
                className="divide-divider border-divider divide-y rounded-md border"
                aria-label="Organismos sin sector"
              >
                {sector.pendientes.map(({ nombre, depende_de, contratos }) => (
                  <li
                    key={`${nombre}|${depende_de ?? ""}`}
                    className="flex items-baseline justify-between gap-3 px-3 py-2"
                  >
                    <div className="min-w-0">
                      <p className="text-tf-body break-words">{nombre}</p>
                      {depende_de && depende_de !== nombre ? (
                        <p className="text-tf-meta text-muted-foreground break-words">{depende_de}</p>
                      ) : null}
                    </div>
                    <span className="tf-tnum text-tf-body shrink-0">{formatNumber(contratos)}</span>
                  </li>
                ))}
              </ul>
            </>
          ) : sector.sin_sector > 0 ? (
            <PanelEmpty
              size="linea"
              title="Ningún organismo por clasificar"
              hint="Los que faltan ya se miraron y no encajan en un solo sector."
            />
          ) : null}
        </>
      )}
    </Panel>
  );
}
