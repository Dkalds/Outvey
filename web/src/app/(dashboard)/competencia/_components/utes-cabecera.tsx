"use client";

/**
 * Cabecera de UTE: el titular de dato, qué tecnología y qué periodo se miran y la
 * exportación de la sección.
 *
 * El titular es la conclusión, no un rótulo: «En UTE, el contrato medio es de
 * 1.900.000 €; en solitario, de 560.000 €». Son las dos cifras de la API
 * dichas tal cual, sin el «tantas veces más» que saldría de dividirlas aquí.
 * Mientras falte alguna —o no haya contratos sobre los que hacer la media—, el
 * titular se queda en la pregunta de la vista.
 */

import { ExportPopover } from "@/components/export-popover";
import type { Schemas } from "@/lib/api-types";
import { formatCompactCurrency, formatCurrency, formatNumber } from "@/lib/utils";

import type { useUtesData } from "../_hooks/use-utes-data";
import { importeMedioConDato } from "../_hooks/utes-series";
import { Desplegable } from "./competidores/controles-marco";

export function UtesCabecera({
  kpis,
  isLoading,
  tecnologias,
  periodo,
  propios,
}: { kpis: Schemas["UTEKpis"] | undefined } & Pick<
  ReturnType<typeof useUtesData>,
  "isLoading" | "tecnologias" | "periodo" | "propios"
>) {
  const enUte = isLoading ? null : importeMedioConDato(kpis?.ticket_medio_ute);
  const enSolitario = isLoading ? null : importeMedioConDato(kpis?.ticket_medio_individual);
  const resumen =
    !isLoading && kpis != null
      ? `${formatNumber(kpis.total_ute)} adjudicaciones a UTE · ${formatCurrency(kpis.importe_ute)}, sin acuerdos marco. `
      : "";

  return (
    <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h2 className="font-display text-tf-title md:text-tf-display max-w-5xl font-semibold text-balance">
          {enUte != null && enSolitario != null ? (
            <>
              En UTE, el contrato medio es de{" "}
              <span className="tf-tnum text-primary">{formatCompactCurrency(enUte)}</span>; en solitario, de{" "}
              <span className="tf-tnum">{formatCompactCurrency(enSolitario)}</span>
            </>
          ) : (
            "Con quién se alía cada competidor para ganar"
          )}
        </h2>
        <p className="text-tf-body text-muted-foreground mt-1.5">
          {resumen}
          {/* Sin ninguna UTE no hay red que pulsar. */}
          {kpis?.total_ute !== 0 && "Pulsa una empresa en la red para quedarte con sus alianzas."}
        </p>
      </div>

      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {tecnologias.opciones.length ? (
          <Desplegable
            claro
            etiqueta="Tecnología"
            opciones={tecnologias.opciones}
            valor={tecnologias.elegida}
            onCambiar={tecnologias.elegir}
          />
        ) : null}
        {periodo.opciones.length ? (
          <Desplegable
            claro
            etiqueta="Periodo"
            opciones={periodo.opciones}
            valor={periodo.elegido}
            onCambiar={periodo.elegir}
          />
        ) : null}
        <ExportPopover extraParams={{ recurso: "utes", ...propios }} label="Exportar UTE" />
      </div>
    </div>
  );
}
