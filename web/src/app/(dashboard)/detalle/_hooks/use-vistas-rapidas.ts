import { useMemo } from "react";
import { toast } from "@/lib/toast";
import { pasa } from "../_lib/en-plazo/filtros";
import { alPulsarVista, vistasDe, vistaSobre } from "../_lib/en-plazo/vistas";
import { useColumnasRecordadas } from "./use-columnas-recordadas";
import type { Mesa } from "./use-mesa";

/** Las vistas fijas: si están puestas, con cuántas y pulsarlas. `n` es `null` mientras no se sabe. */
export function useVistasRapidas(mesa: Mesa) {
  const { estado, todas, filas, filtros, hoy, cambiar } = mesa;
  const { plazo, orden, columnas } = estado;
  const recordadas = useColumnasRecordadas();
  const sinCuenta = mesa.cargando || mesa.buscando || mesa.error != null || mesa.volverABuscar != null;
  return useMemo(
    () =>
      vistasDe(todas, hoy, plazo).map((vista) => {
        const { nombre } = vista;
        // La cuenta sigue a lo que se prueba; lo que se pulsa, a lo aplicado.
        const { con } = vistaSobre(vista, filtros);
        const { puesta } = vistaSobre(vista, estado.filtros);
        const pulsar = () => {
          cambiar(alPulsarVista(vista, estado, recordadas));
          // Las demás solo filtran: la que además cambia la tabla lo dice, y deja quedarse con la de antes.
          if (!("mirada" in vista) || puesta) return;
          toast("Arriba, los que más contratos generan", {
            id: nombre,
            description: `«${nombre}» cambia también el orden y las columnas.`,
            action: { label: "Solo el filtro", onClick: () => cambiar({ orden, columnas }) },
          });
        };
        return { nombre, puesta, pulsar, n: sinCuenta ? null : filas.filter((fila) => pasa(fila, con)).length };
      }),
    [todas, filas, filtros, estado, recordadas, hoy, plazo, orden, columnas, cambiar, sinCuenta],
  );
}
