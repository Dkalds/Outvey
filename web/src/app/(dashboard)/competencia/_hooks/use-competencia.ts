"use client";

/**
 * Lo que pide Competidores y lo que se ha elegido mirar: la pregunta, la medida, la
 * tecnología y el periodo (`useEnfoque`), la empresa del resumen y con quién se compara.
 *
 * Todo va en la URL, para compartir lo que se ve y para encontrarlo puesto al recargar o
 * al volver atrás. Lo que se ve sin elegir nada no se escribe.
 */

import { useCallback, useMemo, useState } from "react";
import { parseAsString, parseAsStringLiteral, useQueryState } from "nuqs";

import { useFilteredQuery } from "@/hooks/use-filtered-query";
import { useFilterParams } from "@/lib/filters";
import { META_ERROR_EN_LINEA } from "@/lib/query-feedback";
import { nombreCortoTecnologia } from "@/lib/tecnologias";

import { empresasDe, respuestas } from "../_lib/preguntas";
import { esLaDeLaUrl, paraLaUrl, PARAM_EMPRESA } from "../_lib/resumen-empresa";
import { type ClaveTramo, diaCorto, type Tramo, TRAMO_INICIAL, tramoDe } from "../_lib/tramo";
import { useEnfoque } from "./use-enfoque";
import { useMovimientosVigiladas } from "./use-vigilados";
import { esUnaDe, idsVigiladas } from "./vigilados";

/** Los filtros del ámbito, sin la tecnología, que aplica `/analytics/competitors`. */
const ACOTAN = ["ccaa", "estado", "importe_min", "fecha_desde", "fecha_hasta"];

export function useCompetencia() {
  const ambito = useFilterParams();
  const mirando = useEnfoque();
  const { rango, tecnologias, tuyas, casa } = mirando;
  const [medida, setMetrica] = useQueryState(
    "medida",
    parseAsStringLiteral(["importe", "count"] as const).withDefault("importe"),
  );
  const [modo, setModo] = useQueryState(
    "pregunta",
    parseAsStringLiteral(["manda", "reparto", "baja", "mueve"] as const).withDefault("manda"),
  );
  const [pulsada, setPulsada] = useQueryState(PARAM_EMPRESA, parseAsString);
  const [comparada, setComparada] = useQueryState("rival", parseAsString);
  const [eligiendo, setEligiendo] = useState(false);

  // El mercado entero son siempre doce meses: es lo que la API tiene ya calculado. Un
  // año suyo pasa del tope de filas y saldría recortado.
  const acotado = tecnologias.length > 0 || ACOTAN.some((param) => ambito[param]);
  const clave = (acotado && mirando.periodo) || TRAMO_INICIAL;
  const tramoPedido = tramoDe(clave, rango);
  const propios: Record<string, string> = { ...tramoPedido.params };
  if (tecnologias.length) propios.tecnologia = tecnologias.join(",");

  const consulta = useFilteredQuery(
    ["analytics", "competitors"],
    "/api/v1/analytics/competitors",
    // El error lo pinta la vista en línea (PanelError): sin toast además.
    { enabled: mirando.listo, staleTime: 5 * 60 * 1000, meta: META_ERROR_EN_LINEA },
    { limit: "500", orden: "importe" },
    false,
    propios,
  );
  const data = consulta.data;
  // Con más contratos de los que se analizan, las cifras no son las del tramo entero.
  const desde = data?.truncado && data.primera_fecha ? diaCorto(data.primera_fecha) : null;
  const tramo: Tramo = desde
    ? { ...tramoPedido, en: `desde el ${desde}`, columnas: [`Desde el ${desde}`, tramoPedido.columnas[1]] }
    : tramoPedido;

  const movimientos = useMovimientosVigiladas().data;
  const vigiladas = useMemo(() => idsVigiladas(movimientos), [movimientos]);

  // Con contratos que no publican su importe solo se puede medir por cuántos son.
  const conImportes = !data || data.importe_total > 0;
  const metrica = conImportes ? medida : "count";
  // Dos órdenes y no uno: el mapa de contratos parte de los sitios del de importe.
  const porImporte = useMemo(() => empresasDe(data, conImportes ? "importe" : "count"), [data, conImportes]);
  const empresas = useMemo(
    () => (metrica === "importe" ? porImporte : empresasDe(data, "count")),
    [data, metrica, porImporte],
  );
  const tecnologia = tecnologias.length === 1 ? nombreCortoTecnologia(tecnologias[0]) : null;
  const dice = data ? respuestas(data, empresas, metrica, { tecnologia, ...tramo }) : null;

  const pedida = empresas.find((e) => esLaDeLaUrl(e, pulsada));
  const elegida = pedida ?? empresas[0];
  const rival = empresas.find((e) => esLaDeLaUrl(e, comparada) && e !== elegida);
  // La tuya, para ponerla enfrente sin buscarla; la primera si la organización tiene varias.
  const tuya = tuyas ? empresas.find((e) => esUnaDe(e, tuyas)) : undefined;

  const enfrentar = useCallback(
    (nombre: string) => {
      const otra = empresas.find((e) => e.nombre === nombre);
      if (!elegida || !otra) return;
      setEligiendo(false);
      // Sin fijarla, un cambio de medida podría poner a otra en su sitio.
      void setPulsada(paraLaUrl(elegida));
      void setComparada(paraLaUrl(otra));
    },
    [empresas, elegida, setPulsada, setComparada],
  );
  const pulsar = useCallback(
    (nombre: string) => {
      if (eligiendo && nombre !== elegida?.nombre) return enfrentar(nombre);
      const otra = empresas.find((e) => e.nombre === nombre);
      setEligiendo(false);
      void setPulsada(otra ? paraLaUrl(otra) : null);
      void setComparada(null);
    },
    [eligiendo, elegida, empresas, enfrentar, setPulsada, setComparada],
  );

  return {
    data,
    /** Lo que se ve es de la elección anterior. */
    desfasado: consulta.isPlaceholderData,
    error: data ? null : consulta.error,
    refetch: () => void consulta.refetch(),

    tecnologias: { opciones: mirando.opciones, elegida: mirando.elegido, elegir: mirando.elegir },
    tramo,
    /** El periodo que se mira; `null` si son las fechas del ámbito. */
    clave: mirando.conFechas ? null : clave,
    /** Se elige aquí, salvo que lo fije el ámbito o se mire el mercado entero. */
    eligePeriodo: acotado && !mirando.conFechas,
    // También los doce meses: sin periodo en la URL, UTEs mira todo el histórico.
    setClave: (valor: ClaveTramo) => void mirando.setPeriodo(valor),
    /** Para pedir o exportar lo mismo que se ve. */
    propios,
    /** La tecnología que se mira, si no es la del ámbito. */
    enfoque: mirando.fueraDelAmbito,

    conImportes,
    metrica,
    setMetrica: (valor: typeof medida) => void setMetrica(valor),
    modo,
    setModo: (valor: typeof modo) => void setModo(valor),
    empresas,
    porImporte,
    dice,

    elegida,
    /** La empresa de la URL no está entre las que llegan: el resumen es de otra. */
    noEsLaPedida: pulsada !== null && !pedida,
    rival,
    eligiendo,
    setEligiendo,
    pulsar,
    /** La de la comparación pasa a ser la del resumen. */
    verRival: () => rival && pulsar(rival.nombre),
    dejarDeComparar: () => void setComparada(null),
    /** Pone la tuya enfrente; `null` si no está entre ellas o la elegida también es tuya. */
    compararConLaMia: tuyas && tuya && !esUnaDe(elegida, tuyas) ? () => enfrentar(tuya.nombre) : null,

    vigiladas,
    movimientos,
    tuyas,
    sinNifPropio: casa?.sin_nif_propio ?? false,
  };
}

export type Competencia = ReturnType<typeof useCompetencia>;
