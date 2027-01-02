"use client";

/**
 * Qué tecnología y qué periodo se miran en Competidores y en UTEs.
 *
 * Son de la pantalla, no del ámbito: se mira un trozo y se vuelve sin cambiar lo que ven
 * las demás. Con fechas en el ámbito mandan esas. Van en la URL (`?enfoque=`,
 * `?periodo=`): se conservan al pasar de una vista a la otra y al volver del análisis.
 */

import { useMemo } from "react";
import { parseAsString, useQueryState } from "nuqs";

import { useHidratado } from "@/hooks/use-hidratado";
import { useMetaFilters } from "@/hooks/use-meta-filters";
import { useActiveOrganizationId } from "@/hooks/use-organization";
import { useOrganizationSettings } from "@/hooks/use-organization-settings";
import { useFilters } from "@/lib/filters";
import { nombreCortoTecnologia } from "@/lib/tecnologias";

import { LO_PROPIO, TODO_EL_MERCADO } from "../_lib/resumen-empresa";
import { esTramo } from "../_lib/tramo";

const SIN_TECNOLOGIAS: readonly string[] = [];

/**
 * Entre qué tecnologías se puede elegir y qué se pide con la elegida. Sin tecnología en
 * el ámbito, la competencia es la de lo que vende la organización; si tampoco lo ha
 * declarado, se empieza por el mercado entero y se elige en el catálogo.
 */
export function enfoque(
  foco: string,
  delAmbito: readonly string[],
  propias: readonly string[],
  catalogo: readonly string[] = SIN_TECNOLOGIAS,
) {
  const sueltas = (codigos: readonly string[]) =>
    codigos.length > 1 ? codigos.map((value) => ({ value, label: nombreCortoTecnologia(value) })) : [];
  const todoElMercado = { value: TODO_EL_MERCADO, label: "Todo el mercado" };
  const opciones = delAmbito.length
    ? delAmbito.length > 1
      ? [{ value: LO_PROPIO, label: "Todo" }, ...sueltas(delAmbito)]
      : []
    : propias.length
      ? [
          { value: LO_PROPIO, label: propias.length > 1 ? "Lo que vendes" : nombreCortoTecnologia(propias[0]) },
          ...sueltas(propias),
          todoElMercado,
        ]
      : catalogo.length
        ? [todoElMercado, ...sueltas(catalogo).sort((a, b) => a.label.localeCompare(b.label, "es"))]
        : foco === LO_PROPIO || foco === TODO_EL_MERCADO
          ? []
          : // Sin catálogo con que comprobarla, vale la tecnología del enlace.
            [todoElMercado, { value: foco, label: nombreCortoTecnologia(foco) }];
  // Cambiar el ámbito puede dejar fuera lo que estaba elegido.
  const elegido = opciones.some((o) => o.value === foco) ? foco : (opciones[0]?.value ?? LO_PROPIO);
  const base = delAmbito.length ? delAmbito : propias;
  const tecnologias = elegido === TODO_EL_MERCADO ? SIN_TECNOLOGIAS : elegido === LO_PROPIO ? base : [elegido];
  return { opciones, elegido, tecnologias };
}

export function useEnfoque() {
  const { rango, tecnologias: delAmbito } = useFilters();
  const organizacion = useActiveOrganizationId();
  const ajustes = useOrganizationSettings(organizacion);
  const hidratado = useHidratado();
  const [foco, setFoco] = useQueryState("enfoque", parseAsString.withDefault(LO_PROPIO));
  const [pedido, setPeriodo] = useQueryState("periodo");

  const casa = hidratado ? ajustes.data : undefined;
  const propias = casa?.tecnologias ?? SIN_TECNOLOGIAS;
  const sabido = hidratado && (delAmbito.length > 0 || organizacion === null || !ajustes.isPending);
  const sinDeclarar = sabido && !delAmbito.length && !propias.length;
  const catalogo = useMetaFilters(sinDeclarar);
  const { opciones, elegido, tecnologias } = enfoque(foco, delAmbito, propias, catalogo.data?.tecnologia);

  return {
    /** Ya se sabe qué pedir: lo elegido puede depender del catálogo. */
    listo: sabido && !(sinDeclarar && foco !== LO_PROPIO && catalogo.isPending),
    casa,
    /** Las fichas de tu organización; `null` mientras no se sabe. */
    tuyas: useMemo(() => (casa?.empresas_propias ? new Set(casa.empresas_propias) : null), [casa]),
    opciones,
    elegido,
    elegir: (valor: string) => void setFoco(valor),
    tecnologias,
    /** La tecnología que se mira, si no es la del ámbito. */
    fueraDelAmbito:
      elegido === TODO_EL_MERCADO
        ? TODO_EL_MERCADO
        : tecnologias.length && tecnologias.join() !== delAmbito.join()
          ? tecnologias.join(",")
          : null,
    rango,
    /** Las fechas del ámbito mandan: aquí no se elige periodo. */
    conFechas: Boolean(rango.desde || rango.hasta),
    /** El periodo de la URL, o `null`: cada vista tiene el suyo por defecto. */
    periodo: esTramo(pedido) ? pedido : null,
    setPeriodo,
  };
}
