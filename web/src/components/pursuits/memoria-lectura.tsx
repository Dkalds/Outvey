"use client";

/** Lo que se lee de un apartado de la memoria: su texto, de qué páginas sale y qué hay que revisar. */
import * as React from "react";
import { BotonCita } from "@/components/pliego/tarifas-presupuesto";
import type { ApartadoMemoria } from "@/hooks/use-memoria-tecnica";
import type { EvidenceRef } from "@/lib/api-types";

type VerCita = (cita: EvidenceRef) => void;

/** Lo que va al Word: lo corregido y, si no lo hay, el borrador de la IA. */
export const textoDe = (apartado: ApartadoMemoria): string => apartado.texto_editado ?? apartado.texto_ia ?? "";

const MOTIVO_AVISO = {
  empresa: "Quitado: hablaba de tu empresa sin fuente",
  cifra: "Quitado: la cifra no está en la página citada",
  nombre: "Quitado: el nombre no sale en el pliego",
  enlace: "Quitado: era una dirección web o un correo",
  compromiso: "Compromete a algo que tu empresa no ha decidido: confírmalo o quítalo",
  cita: "Citaba una página que no existe: compruébalo en el pliego",
  sin_cita: "Habla del pliego sin decir dónde",
  precio: "Habla de precio: comprueba que puede ir en este sobre",
} as const satisfies Record<NonNullable<ApartadoMemoria["avisos"]>[number]["motivo"], string>;

const HUECO = /(\[Completar: [^\]]+\])/;

/** El texto con los huecos marcados, para verlos sin leerlo entero. */
export function Texto({ children }: { children: string }) {
  return (
    <p className="text-tf-body max-w-[75ch] break-words whitespace-pre-line">
      {children.split(HUECO).map((trozo, i) =>
        i % 2 ? (
          <mark key={i} className="bg-warning/15 text-foreground rounded-sm px-0.5">
            {trozo}
          </mark>
        ) : (
          trozo
        ),
      )}
    </p>
  );
}

export function Plegado({
  titulo,
  abierto,
  children,
}: {
  titulo: string;
  abierto?: boolean;
  children: React.ReactNode;
}) {
  return (
    <details open={abierto} className="text-tf-meta mt-3">
      <summary className="text-muted-foreground hover:text-foreground w-fit cursor-pointer rounded-sm select-none">
        {titulo}
      </summary>
      <div className="mt-1.5">{children}</div>
    </details>
  );
}

/** Las páginas del pliego en las que se apoya, sin repetir. */
export function Fuentes({ apartado, verCita }: { apartado: ApartadoMemoria; verCita: VerCita }) {
  const paginas = new Map(
    (apartado.fuentes ?? []).flatMap(({ documento_id, page_number, filename }) =>
      page_number == null ? [] : [[`${documento_id}-${page_number}`, { documento_id, page_number, filename }] as const],
    ),
  );
  if (paginas.size === 0) return null;
  return (
    <p className="text-tf-meta mt-2 flex flex-wrap gap-x-3 gap-y-1">
      <span className="text-muted-foreground">Del pliego:</span>
      {[...paginas].map(([clave, { documento_id, page_number, filename }]) => (
        <button
          key={clave}
          type="button"
          onClick={() => verCita({ documento_id, page_number, quote: "", ocr: false })}
          className="text-primary text-left font-medium break-words hover:underline"
        >
          {filename ?? `Documento ${documento_id}`}, p. {page_number}
        </button>
      ))}
    </p>
  );
}

export function Limite({ limite, verCita }: { limite: ApartadoMemoria["limite"]; verCita: VerCita }) {
  if (!limite) return null;
  const { cantidad, unidad, del_apartado, documento_id, page_number } = limite;
  return (
    <p className="text-tf-meta mb-2 flex flex-wrap items-center gap-x-2">
      Máximo {cantidad} {unidad} para {del_apartado ? "este apartado" : "toda la memoria"}
      <BotonCita
        evidencia={[{ documento_id, page_number, quote: "", ocr: false }]}
        onVer={verCita}
        que="el máximo de páginas"
      />
    </p>
  );
}

/** Lo que la comprobación quitó del borrador o dejó por mirar. */
export function Avisos({ avisos = [], abierto }: { avisos: ApartadoMemoria["avisos"]; abierto?: boolean }) {
  if (avisos.length === 0) return null;
  return (
    <Plegado titulo={`Para revisar (${avisos.length})`} abierto={abierto}>
      <ul className="space-y-1.5">
        {avisos.map(({ motivo, texto }) => (
          <li key={`${motivo}-${texto}`}>
            {MOTIVO_AVISO[motivo]}
            <span className="text-muted-foreground block max-w-[75ch] break-words">«{texto}»</span>
          </li>
        ))}
      </ul>
    </Plegado>
  );
}
