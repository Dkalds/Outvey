"use client";

/** Un apartado del borrador de la memoria: leerlo, corregirlo y pedirlo otra vez (CU-66). */
import * as React from "react";
import { ChevronDown } from "lucide-react";
import { PanelError } from "@/components/console/panel";
import { CitasOrganizacion } from "@/components/pursuits/citas-organizacion";
import { Formulario, type Edicion } from "@/components/pursuits/memoria-edicion";
import { Avisos, Fuentes, Limite, Plegado, Texto, textoDe } from "@/components/pursuits/memoria-lectura";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { ApartadoMemoria } from "@/hooks/use-memoria-tecnica";
import type { CitaOrganizacion, EvidenceRef } from "@/lib/api-types";
import { getErrorMessage } from "@/lib/query-feedback";

/** De quién es el texto que se ve y, aparte, en qué punto está: lo segundo no tapa lo primero. */
function Etiquetas({ apartado, enMarcha }: { apartado: ApartadoMemoria; enMarcha: boolean }) {
  const hayTexto = textoDe(apartado) !== "";
  return (
    <>
      {apartado.texto_editado != null ? (
        <Badge size="sm" variant={apartado.texto_ia ? "info" : "success"}>
          {apartado.texto_ia ? "Borrador de la IA, corregido por tu equipo" : "Texto de tu equipo"}
        </Badge>
      ) : hayTexto ? (
        <Badge size="sm" variant="info">
          Borrador de la IA
        </Badge>
      ) : null}
      {apartado.estado === "pendiente" ? (
        <Badge size="sm">{enMarcha ? "En cola" : hayTexto ? "Sin rehacer" : "Sin redactar"}</Badge>
      ) : apartado.estado === "error" ? (
        <Badge size="sm" variant="destructive">
          No se pudo redactar
        </Badge>
      ) : null}
    </>
  );
}

/** Junto al botón que lo pidió: el de un apartado o el del borrador entero. */
export function ErrorAlPedir({ error }: { error: unknown }) {
  return (
    <PanelError
      variant="inline"
      title="No se pudo pedir el borrador"
      message={getErrorMessage(error, "accion")}
      error={error}
    />
  );
}

export function ApartadoFila({
  apartado,
  enMarcha,
  abierto,
  puedeEscribir,
  ocupado,
  edicion,
  onEditar,
  onGuardar,
  onRedactar,
  errorAlPedir,
  verCita,
}: {
  apartado: ApartadoMemoria;
  enMarcha: boolean;
  /** Si sale desplegado. */
  abierto: boolean;
  puedeEscribir: boolean;
  /** Hay una escritura en vuelo. */
  ocupado: boolean;
  edicion: Edicion | null;
  /** Empieza a corregir, sigue escribiendo o, con `null`, lo deja. */
  onEditar: (edicion: Edicion | null) => void;
  /** Guarda el texto o, con `null`, descarta lo corregido. `version` es la que vio quien lo decide. */
  onGuardar: (texto: string | null, version: number, alTerminar?: () => void) => void;
  onRedactar: () => void;
  /** Por qué no se pudo pedir otra vez este apartado. */
  errorAlPedir: unknown;
  verCita: (cita: EvidenceRef) => void;
}) {
  // La versión que se ve al pedir confirmación: si luego llega otra, no es la que se acepta borrar.
  const [aDescartar, setADescartar] = React.useState<number | null>(null);
  const descartando = aDescartar != null;
  // Solo el del principio: según se redactan, `abierto` cambia y cerraría el que se está leyendo.
  const [abiertoAlEntrar] = React.useState(abierto);
  const fila = React.useRef<HTMLLIElement>(null);
  const editando = edicion?.apartadoId === apartado.id;
  const otroEditando = edicion != null && !editando;
  const actual = textoDe(apartado);
  const { criterio, estado, generado_at, editado_at, texto_ia } = apartado;
  const editado = apartado.texto_editado != null;

  const empezar = (texto: string) =>
    onEditar({ apartadoId: apartado.id, criterio, version: apartado.version, inicial: actual, texto });
  // De un criterio retirado solo queda lo corregido: descartarlo quita la fila.
  const seQuita = descartando && !apartado.vigente;
  // Al cerrar el formulario su botón desaparece: el foco vuelve a la fila o, si se va, a la lista.
  const cerrar = () => {
    if (editando) onEditar(null);
    setADescartar(null);
    (seQuita ? fila.current?.closest("ol") : fila.current)?.focus();
  };
  const anadir = ({ cita, filename, page_number }: CitaOrganizacion) => {
    const extracto = `«${cita}» (${filename}${page_number == null ? "" : `, p. ${page_number}`})`;
    const base = editando ? edicion.texto : actual;
    const texto = base ? `${base}\n\n${extracto}` : extracto;
    if (editando) onEditar({ ...edicion, texto });
    else empezar(texto);
    // Se añade al final, que en un texto largo no se ve.
    requestAnimationFrame(() => {
      const campo = fila.current?.querySelector("textarea");
      campo?.focus();
      campo?.scrollTo?.({ top: campo.scrollHeight });
    });
  };
  const accion = (rotulo: string, hacer: () => void, variant: "outline" | "ghost" = "ghost") => (
    <Button
      type="button"
      size="sm"
      variant={variant}
      disabled={ocupado || otroEditando}
      aria-label={`${rotulo}: ${criterio}`}
      onClick={hacer}
    >
      {rotulo}
    </Button>
  );

  return (
    <li ref={fila} tabIndex={-1} className="py-3 outline-none last:pb-0">
      <details open={abiertoAlEntrar} className="group/apartado">
        <summary className="flex cursor-pointer items-center gap-2 rounded-sm select-none [&::-webkit-details-marker]:hidden">
          <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1">
            <h4 className="text-tf-body min-w-0 flex-1 basis-full font-semibold sm:basis-40">{criterio}</h4>
            {apartado.peso_pct != null && (
              <span className="tf-tnum text-tf-meta text-muted-foreground flex-none">{apartado.peso_pct} puntos</span>
            )}
            <Etiquetas apartado={apartado} enMarcha={enMarcha} />
            {apartado.descripcion && (
              <span className="text-tf-meta text-muted-foreground max-w-[75ch] basis-full">{apartado.descripcion}</span>
            )}
          </span>
          <ChevronDown
            className="text-muted-foreground size-4 flex-none transition-transform group-open/apartado:rotate-180"
            aria-hidden="true"
          />
        </summary>

        <div className="mt-2">
          {!apartado.vigente && (
            <p className="text-tf-meta text-warning mb-2">
              El pliego ya no trae este criterio. Se conserva porque tu equipo lo había corregido.
            </p>
          )}
          <Limite limite={apartado.limite} verCita={verCita} />
          {estado === "error" && apartado.motivo && (
            <p className="text-tf-meta text-destructive mb-2">{apartado.motivo}</p>
          )}
          {editado && generado_at && editado_at && generado_at > editado_at && (
            <p className="text-tf-meta text-muted-foreground mb-2">
              La IA ha redactado otra versión después del texto de tu equipo. Está debajo.
            </p>
          )}

          {editando ? (
            <Formulario
              apartado={apartado}
              edicion={edicion}
              ocupado={ocupado}
              onCambiar={(texto) => onEditar({ ...edicion, texto })}
              onGuardar={() => onGuardar(edicion.texto, apartado.version, cerrar)}
              onCancelar={cerrar}
            />
          ) : actual ? (
            <Texto>{actual}</Texto>
          ) : estado === "pendiente" ? (
            <p className="text-tf-meta text-muted-foreground">
              {enMarcha ? "El texto sale aquí en cuanto esté." : "Todavía no hay texto."}
            </p>
          ) : null}
          {!editado && <Fuentes apartado={apartado} verCita={verCita} />}

          {puedeEscribir && !editando && !descartando && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {actual && accion("Corregir", () => empezar(actual), "outline")}
              {apartado.vigente &&
                estado !== "pendiente" &&
                accion("Redactar otra vez", onRedactar, actual ? "ghost" : "outline")}
              {editado && accion("Descartar lo corregido", () => setADescartar(apartado.version))}
            </div>
          )}
          {errorAlPedir != null && <ErrorAlPedir error={errorAlPedir} />}
          {descartando && !editando && (
            <div role="group" aria-label="Descartar lo corregido" className="mt-2 space-y-1.5">
              <p className="text-tf-meta">
                {seQuita
                  ? "Se quita el apartado con el texto de tu equipo"
                  : `Se borra el texto de tu equipo${texto_ia ? " y vuelve el borrador de la IA" : ""}`}
                . No se puede deshacer.
              </p>
              <div className="flex gap-1.5">
                <Button
                  type="button"
                  size="sm"
                  variant="destructive"
                  disabled={ocupado || otroEditando}
                  onClick={() => {
                    onGuardar(null, aDescartar);
                    // Si no sale, se vuelve a confirmar con lo que haya ahora.
                    cerrar();
                  }}
                >
                  Descartar
                </Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => setADescartar(null)}>
                  Cancelar
                </Button>
              </div>
            </div>
          )}

          {/* Lo corregido puede conservar lo que la comprobación avisó: a la vista, que es lo que se entrega. */}
          <Avisos avisos={editado ? apartado.avisos_en_editado : apartado.avisos} abierto={editado} />
          {editado && texto_ia && (
            <Plegado titulo="Borrador de la IA">
              <Texto>{texto_ia}</Texto>
              <Fuentes apartado={apartado} verCita={verCita} />
              <Avisos avisos={apartado.avisos} />
            </Plegado>
          )}
          <CitasOrganizacion
            citas={apartado.documentos_propios ?? []}
            ocupado={ocupado}
            onAnadir={puedeEscribir && !otroEditando && !descartando ? anadir : undefined}
          />
        </div>
      </details>
    </li>
  );
}
