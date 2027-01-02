"use client";

/** Corregir un apartado de la memoria sin perder lo escrito, aunque otra persona lo cambie o lo quite. */
import * as React from "react";
import { Aviso, ROTULO_DATO } from "@/components/console/panel";
import { Plegado, Texto, textoDe } from "@/components/pursuits/memoria-lectura";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { ApartadoMemoria } from "@/hooks/use-memoria-tecnica";
import { copiarAlPortapapeles } from "@/lib/portapapeles";
import { cn } from "@/lib/utils";

/** Lo que se está corrigiendo. Solo un apartado a la vez. */
export interface Edicion {
  apartadoId: number;
  criterio: string;
  /** La que se veía al empezar: si cambia, otra persona ha guardado entretanto. */
  version: number;
  inicial: string;
  texto: string;
}

export function Formulario({
  apartado,
  edicion,
  ocupado,
  onCambiar,
  onGuardar,
  onCancelar,
}: {
  apartado: ApartadoMemoria;
  edicion: Edicion;
  ocupado: boolean;
  onCambiar: (texto: string) => void;
  onGuardar: () => void;
  onCancelar: () => void;
}) {
  const id = React.useId();
  const campo = React.useRef<HTMLTextAreaElement>(null);
  // El botón que lo abre desaparece: el foco pasa al texto.
  React.useEffect(() => campo.current?.focus(), []);
  return (
    <form
      onSubmit={(evento) => {
        evento.preventDefault();
        onGuardar();
      }}
      className="space-y-2"
    >
      <label htmlFor={id} className={cn(ROTULO_DATO, "block")}>
        Texto de {apartado.criterio}
      </label>
      <Textarea
        ref={campo}
        id={id}
        value={edicion.texto}
        onChange={(evento) => onCambiar(evento.target.value)}
        // Lo que se escribiera mientras se guarda se iría con el formulario.
        readOnly={ocupado}
        rows={16}
        maxLength={60_000}
      />
      {apartado.version !== edicion.version && (
        <div role="status" className="text-tf-meta">
          <p className="text-warning">Otra persona ha cambiado este texto. Si guardas, el tuyo sustituye al suyo.</p>
          <Plegado titulo="Ver cómo lo ha dejado">
            <Texto>{textoDe(apartado)}</Texto>
          </Plegado>
        </div>
      )}
      <div className="flex gap-1.5">
        <Button type="submit" size="sm" disabled={ocupado || !edicion.texto.trim()}>
          {ocupado ? "Guardando…" : "Guardar"}
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={ocupado} onClick={onCancelar}>
          Cancelar
        </Button>
      </div>
    </form>
  );
}

/** Lo escrito en un apartado que ya no llega: se queda a la vista para copiarlo. */
export function TextoSuelto({ edicion, onCerrar }: { edicion: Edicion; onCerrar: () => void }) {
  const campo = React.useRef<HTMLTextAreaElement>(null);
  // El formulario en el que se escribía ha desaparecido con el foco dentro.
  React.useEffect(() => campo.current?.focus(), []);
  return (
    <Aviso tone="warning" className="mt-3" title={`«${edicion.criterio}» ya no está en el borrador`}>
      <p>Se ha quitado al actualizarlo y tu texto no se ha guardado. Cópialo antes de cerrar.</p>
      <Textarea
        ref={campo}
        readOnly
        rows={8}
        value={edicion.texto}
        aria-label={`Tu texto de ${edicion.criterio}`}
        className="mt-2"
      />
      <div className="mt-2 flex gap-1.5">
        <Button type="button" size="sm" onClick={() => void copiarAlPortapapeles(edicion.texto, "Texto copiado")}>
          Copiar texto
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCerrar}>
          Cerrar
        </Button>
      </div>
    </Aviso>
  );
}
