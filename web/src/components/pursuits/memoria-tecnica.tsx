"use client";

/**
 * El borrador de la memoria técnica de una oportunidad (CU-66).
 *
 * Un apartado por criterio de juicio de valor. Lo que escribe la IA y lo que corrige el
 * equipo van siempre rotulados, y nada se pide ni se gasta hasta pulsar.
 */
import * as React from "react";
import { Download } from "lucide-react";
import { AvisoCambiosSinGuardar, type Guardia } from "@/components/aviso-cambios-sin-guardar";
import { Aviso, PanelEmpty, PanelError, PanelTitle } from "@/components/console/panel";
import { PaginaPliegoDialog } from "@/components/pliego/pagina-pliego-dialog";
import { ApartadoFila, ErrorAlPedir } from "@/components/pursuits/memoria-apartado";
import { TextoSuelto, type Edicion } from "@/components/pursuits/memoria-edicion";
import { textoDe } from "@/components/pursuits/memoria-lectura";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useDescargarMemoria,
  useEditarApartado,
  useMemoriaTecnica,
  usePedirMemoria,
  type MemoriaTecnica,
} from "@/hooks/use-memoria-tecnica";
import { usePuedeEscribir } from "@/hooks/use-organization";
import type { EvidenceRef } from "@/lib/api-types";
import { toast } from "@/lib/toast";

/** En qué punto está y qué se puede hacer: lo que falta, lo que cambió en el pliego. */
function Situacion({
  memoria,
  editando,
  redactar,
}: {
  memoria: MemoriaTecnica;
  /** Con un apartado a medio corregir no se pide: podría quitarlo. */
  editando: boolean;
  /** El botón de pedirlo; sin él, quien mira solo lee. */
  redactar: ((rotulo: string) => React.ReactNode) | null;
}) {
  const antes = editando && " Guarda o cancela antes lo que estás corrigiendo.";
  const vigentes = (memoria.apartados ?? []).filter((apartado) => apartado.vigente);
  const faltan = vigentes.filter((apartado) => apartado.estado !== "listo");
  if (memoria.en_marcha) {
    return (
      <p role="status" className="text-tf-meta text-muted-foreground mt-3">
        Redactando: {vigentes.length - faltan.length} de {vigentes.length} apartados listos. Puedes seguir navegando.
      </p>
    );
  }
  if (memoria.sin_estructura) {
    return (
      <Aviso tone="warning" className="mt-3">
        {memoria.sin_estructura}
      </Aviso>
    );
  }
  if (memoria.pliego_cambiado) {
    return (
      <Aviso
        tone="warning"
        className="mt-3"
        title="Los criterios del pliego han cambiado"
        action={redactar?.("Actualizar el borrador")}
      >
        Lo que tu equipo haya corregido se conserva.{antes}
      </Aviso>
    );
  }
  if (faltan.length > 0) {
    return (
      <Aviso
        tone="warning"
        className="mt-3"
        title={
          faltan.length === 1 ? "Falta un apartado por redactar" : `Faltan ${faltan.length} apartados por redactar`
        }
        action={redactar?.("Seguir redactando")}
      >
        {faltan.find((apartado) => apartado.estado === "pendiente")?.motivo}
        {antes}
      </Aviso>
    );
  }
  return null;
}

export function MemoriaTecnicaPanel({
  pursuitId,
  licitacionId,
  guardia,
  className,
}: {
  pursuitId: number;
  licitacionId: string;
  /** A quién se le pregunta antes de dejar la vista con un apartado a medio corregir. */
  guardia?: Guardia;
  className?: string;
}) {
  const { data: memoria, isPending, error, refetch } = useMemoriaTecnica(pursuitId);
  const pedir = usePedirMemoria(pursuitId);
  const editar = useEditarApartado(pursuitId);
  const descargar = useDescargarMemoria(pursuitId);
  const puedeEscribir = usePuedeEscribir();
  const [edicion, setEdicion] = React.useState<Edicion | null>(null);
  const [cita, setCita] = React.useState<EvidenceRef | null>(null);
  const tituloId = React.useId();

  const apartados = memoria?.apartados ?? [];
  const conTexto = apartados.some(textoDe);
  const ocupado = pedir.isPending || editar.isPending;
  const editando = edicion != null;
  // El de un apartado sale en su fila, si sigue ahí.
  const errorGeneral = apartados.some((apartado) => apartado.id === pedir.variables) ? null : pedir.error;
  const suelto = editando && memoria != null && !apartados.some((apartado) => apartado.id === edicion.apartadoId);

  const boton = (rotulo: string, variant: "default" | "outline" = "outline") => (
    <Button
      type="button"
      size={variant === "default" ? "default" : "sm"}
      variant={variant}
      disabled={ocupado || editando}
      aria-busy={pedir.isPending}
      onClick={() => pedir.mutate(undefined)}
    >
      {pedir.isPending ? "Pidiéndolo…" : rotulo}
    </Button>
  );

  return (
    <section aria-labelledby={tituloId} className={className}>
      <PanelTitle as="h3" id={tituloId} title="Borrador de la memoria técnica" className="mb-1" />
      <p className="text-tf-body text-muted-foreground max-w-prose text-pretty">
        Un primer texto para cada criterio de juicio de valor, escrito por la IA solo con el pliego. Puede equivocarse o
        dar por hecho algo de tu empresa: revísalo entero antes de presentarlo y completa los huecos.
      </p>
      {suelto && <TextoSuelto edicion={edicion} onCerrar={() => setEdicion(null)} />}
      {memoria && error && (
        <PanelError
          variant="inline"
          title="No se pudo actualizar el borrador"
          error={error}
          onRetry={() => void refetch()}
        />
      )}

      {isPending ? (
        <Skeleton className="mt-3 h-20 w-full" />
      ) : !memoria ? (
        <PanelError
          variant="inline"
          title="No se pudo cargar el borrador"
          error={error}
          onRetry={() => void refetch()}
        />
      ) : apartados.length === 0 ? (
        memoria.sin_estructura ? (
          <PanelEmpty size="linea" title="Sin apartados que redactar" hint={memoria.sin_estructura} />
        ) : puedeEscribir ? (
          <div className="mt-3">
            {boton("Redactar borrador", "default")}
            {errorGeneral && <ErrorAlPedir error={errorGeneral} />}
          </div>
        ) : (
          <PanelEmpty size="linea" title="Nadie de tu equipo ha pedido el borrador" />
        )
      ) : (
        <>
          {/* Sin saber cómo va, «Redactando: 3 de 7» sería de hace rato. */}
          {!(error && memoria.en_marcha) && (
            <Situacion memoria={memoria} editando={editando} redactar={puedeEscribir ? boton : null} />
          )}
          {errorGeneral && <ErrorAlPedir error={errorGeneral} />}
          {conTexto && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="mt-3"
              disabled={descargar.isPending}
              onClick={() => descargar.mutate(`memoria-tecnica-${licitacionId.replace(/[^\w-]+/g, "_")}.docx`)}
            >
              <Download aria-hidden="true" />
              {descargar.isPending ? "Descargando…" : "Descargar Word"}
            </Button>
          )}
          <ol tabIndex={-1} className="divide-divider border-divider mt-3 divide-y border-t outline-none">
            {apartados.map((apartado, i) => (
              <ApartadoFila
                key={apartado.id}
                apartado={apartado}
                enMarcha={memoria.en_marcha}
                abierto={i === Math.max(0, apartados.findIndex(textoDe))}
                puedeEscribir={puedeEscribir}
                ocupado={ocupado}
                edicion={edicion}
                onEditar={setEdicion}
                onGuardar={(texto, version, alTerminar) =>
                  editar.mutate(
                    { apartadoId: apartado.id, texto, expected_version: version },
                    {
                      onSuccess: () => {
                        alTerminar?.();
                        toast.success(texto == null ? "Texto descartado" : "Apartado guardado");
                      },
                    },
                  )
                }
                onRedactar={() => pedir.mutate(apartado.id)}
                errorAlPedir={pedir.variables === apartado.id ? pedir.error : null}
                verCita={setCita}
              />
            ))}
          </ol>
          {memoria.documentos_propios_fallidos ? (
            <p className="text-tf-meta text-muted-foreground mt-3">
              No se pudieron consultar los documentos de tu organización. Recarga para volver a intentarlo.
            </p>
          ) : puedeEscribir && memoria.sin_documentos_propios ? (
            <p className="text-tf-meta text-muted-foreground mt-3">
              Si permites que se citen tus adjuntos, aquí verás lo que tu equipo ya escribió sobre cada criterio.
            </p>
          ) : null}
        </>
      )}

      {edicion && <AvisoCambiosSinGuardar activo={edicion.texto !== edicion.inicial} guardia={guardia} />}
      {cita && <PaginaPliegoDialog licitacionId={licitacionId} cita={cita} onClose={() => setCita(null)} />}
    </section>
  );
}
