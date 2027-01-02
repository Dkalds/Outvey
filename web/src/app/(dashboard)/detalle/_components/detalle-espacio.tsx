"use client";

import type { ReactNode } from "react";
import dynamic from "next/dynamic";
import { Aviso } from "@/components/console/panel";
import { Button } from "@/components/ui/button";
import type { LicitacionDetail } from "@/lib/licitacion-detail";
import { getErrorMessage } from "@/lib/query-feedback";
import { cn } from "@/lib/utils";
import { pasosDeFicha } from "../_hooks/use-ficha-completa";
import type { FichaEnPantalla } from "../_hooks/use-ficha-en-pantalla";
import type { Licitacion } from "../_lib/en-plazo/filtros";
import { enfocarCursor } from "../_lib/foco";
import { usePieza } from "../_hooks/use-pieza";
import { DetalleFichaCompleta } from "./detalle-ficha-completa";
import { DetalleFichaEnCamino } from "./detalle-ficha-en-camino";

// El inspector no pinta nada hasta que se abre una fila, y arrastra los once
// bloques de la ficha (IA, documentos, eventos). Fuera del First Load de la
// tabla, que es lo que se mide al entrar. Se pide al entrar sin que nadie lo
// abra, como la barra de selección: si no llega, la tabla sigue.
const cargarInspector = () => import("./detalle-inspector-panel").then((modulo) => modulo.DetalleInspectorPanel);
// El comparador solo existe con dos filas seleccionadas y tras pulsar
// «Comparar»: su diálogo (Radix Dialog) y sus tablas llegan entonces.
const DetalleComparador = dynamic(() => import("./detalle-comparador").then((modulo) => modulo.DetalleComparador), {
  ssr: false,
});
// La barra de selección solo existe con filas marcadas. Exportar desde ella
// importa el mismo módulo, que para entonces ya está descargado.
const cargarSeleccion = () => import("./detalle-seleccion").then((modulo) => modulo.DetalleSeleccion);
// La franja de triaje solo existe al llegar desde un enlace del resumen diario.
const TriajeResumen = dynamic(() => import("./triaje-resumen").then((modulo) => modulo.TriajeResumen), { ssr: false });

/**
 * El sitio de la lista y de la licitación abierta: la lista con el inspector al lado, o
 * la ficha completa en su lugar. Encima, la barra de selección y el comparador.
 */
export function DetalleEspacio({
  pantalla,
  fila,
  licitacion,
  error,
  onReintentar,
  filas,
  onIr,
  seleccionadas,
  enLista,
  cuantas,
  todasMarcadas,
  onAlternarTodas,
  onMarcarLista,
  onExportar,
  onSeguir,
  onLimpiar,
  children,
}: {
  pantalla: FichaEnPantalla;
  /** La abierta tal como está en la lista: lo que se enseña mientras llega su ficha. */
  fila: Licitacion | undefined;
  licitacion: LicitacionDetail | null;
  /** Fallo de la ficha abierta: lo dice ella misma y ofrece reintentar. */
  error: unknown;
  onReintentar: () => void;
  /** Las de la lista, en su orden: de ellas salen la anterior y la siguiente. */
  filas: ReadonlyArray<{ id_externo: string }>;
  onIr: (indice: number, id: string) => void;
  seleccionadas: readonly Licitacion[];
  /** De las seleccionadas, las que cumplen los filtros de ahora. */
  enLista: number;
  /** Las de la lista entera, también las que aún no se han pintado. */
  cuantas: number;
  todasMarcadas: boolean;
  onAlternarTodas: () => void;
  onMarcarLista: () => void;
  /** Exporta las seleccionadas. */
  onExportar: () => void;
  onSeguir: (ids: string[]) => void;
  onLimpiar: () => void;
  /** La lista. */
  children: ReactNode;
}) {
  const { detailId, ficha, intencion, comparando, dejarDeComparar } = pantalla;
  const { Pieza: Inspector, ...inspector } = usePieza(ficha.activa ? null : cargarInspector, detailId);
  // Sin él tampoco llega su hoja: en una tableta, la ficha que lo dice va encima de la tabla en el mismo lado.
  const sinInspector = !Inspector && inspector.caida;
  const anclada = detailId != null && pantalla.modo === "anclado";
  const { Pieza: Seleccion, ...seleccion } = usePieza(cargarSeleccion, String(seleccionadas.length));
  const limpiar = () => {
    onLimpiar();
    dejarDeComparar();
  };
  return (
    <div className="flex h-full min-h-0 flex-col">
      {intencion && detailId && (
        <TriajeResumen idExterno={detailId} intencion={intencion} onCerrar={pantalla.cerrarTriaje} />
      )}
      <div className="flex min-h-0 flex-1">
        {ficha.activa && detailId ? (
          <DetalleFichaCompleta
            idExterno={detailId}
            licitacion={licitacion}
            error={error}
            onReintentar={onReintentar}
            pasos={pasosDeFicha(filas, detailId)}
            onIr={(paso) => onIr(paso.indice, paso.id)}
            rotuloVolver={ficha.vuelta?.rotulo}
            onVolver={pantalla.volver}
          />
        ) : (
          <>
            {children}
            {/* El ancho de la ficha anclada se guarda aquí, y no en su trozo: al llegar, la tabla no salta. */}
            <div
              // Otro al cerrarse: si tenía el foco, lo suelta y vuelve a la fila.
              key={anclada ? "anclada" : "suelta"}
              {...(anclada && {
                role: "group",
                "aria-label": "Ficha al lado de la lista",
                "data-ficha-anclada": "",
                tabIndex: -1,
              })}
              className={
                detailId && (anclada || sinInspector)
                  ? cn(
                      "bg-card flex w-[clamp(30rem,40vw,46rem)] flex-none focus-visible:-outline-offset-2!",
                      !anclada && "fixed inset-y-0 right-0 z-30 shadow-lg",
                    )
                  : "contents"
              }
            >
              {Inspector ? (
                <Inspector
                  modo={pantalla.modo}
                  idExterno={detailId}
                  fila={fila}
                  licitacion={licitacion}
                  error={error}
                  onReintentar={onReintentar}
                  onClose={pantalla.closeDetail}
                  onExpandir={ficha.abrir}
                />
              ) : (
                detailId &&
                sinInspector && (
                  <DetalleFichaEnCamino
                    // Otra al fallar y al reintentar: así recoge el foco del botón que se quita.
                    key={inspector.error ? "caida" : "en-camino"}
                    idExterno={detailId}
                    fila={fila}
                    error={inspector.error}
                    onReintentar={inspector.reintentar}
                    onClose={pantalla.closeDetail}
                  />
                )
              )}
            </div>
          </>
        )}

        {seleccionadas.length > 0 && seleccion.error !== null && (
          <Aviso
            tone="danger"
            title="No se pudieron cargar las acciones de la selección"
            className="bg-card fixed inset-x-3 bottom-[calc(68px+var(--alto-barra-inferior))] z-40 mx-auto w-fit shadow-md max-md:bottom-[calc(12px+var(--alto-barra-inferior))]"
            action={
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  // El aviso se quita con el foco dentro: se lleva antes a la licitación del cursor.
                  enfocarCursor({ preventScroll: true });
                  seleccion.reintentar();
                }}
              >
                Reintentar
              </Button>
            }
          >
            {getErrorMessage(seleccion.error)}
          </Aviso>
        )}
        {Seleccion && (
          <Seleccion
            seleccionadas={seleccionadas.length}
            enLista={enLista}
            cuantas={cuantas}
            todasMarcadas={todasMarcadas}
            onAlternarTodas={onAlternarTodas}
            onMarcarLista={onMarcarLista}
            onComparar={pantalla.comparar}
            onExportar={onExportar}
            onSeguir={() => {
              onSeguir(seleccionadas.map((fila) => fila.id_externo));
              limpiar();
            }}
            onLimpiar={limpiar}
          />
        )}

        {comparando && seleccionadas.length >= 2 && (
          <DetalleComparador filas={seleccionadas} onClose={dejarDeComparar} />
        )}
      </div>
    </div>
  );
}
