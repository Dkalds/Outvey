"use client";

import * as React from "react";
import Link from "next/link";

import { Panel, PanelTitle } from "@/components/console/panel";
import { TituloLicitacion } from "@/components/titulo-licitacion";
import type { FichaOrgano } from "@/hooks/use-organos";
import { nombreCortoTecnologia } from "@/lib/tecnologias";
import { formatCompactCurrency, formatDate, formatNumber } from "@/lib/utils";

type Proveedor = FichaOrgano["menores"]["proveedores"][number];

/** Las empresas que se ven al entrar. */
const VISIBLES = 8;

const contratos = (n: number) => `${formatNumber(n)} ${n === 1 ? "contrato" : "contratos"}`;

function Fila({ proveedor }: { proveedor: Proveedor }) {
  const { empresa_id, nombre, tecnologias, ultima_fecha, ultimo_titulo } = proveedor;
  return (
    <li className="border-divider-subtle grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 border-t py-2.5 first:border-t-0">
      <div className="min-w-0">
        {empresa_id == null ? (
          <span className="font-medium">{nombre}</span>
        ) : (
          <Link
            href={`/competencia/empresa/${empresa_id}`}
            className="diana-tactil hover:text-primary font-medium underline-offset-4 hover:underline"
          >
            {nombre}
          </Link>
        )}
        {tecnologias.length > 0 && (
          <p className="text-tf-meta text-muted-foreground">{tecnologias.map(nombreCortoTecnologia).join(", ")}</p>
        )}
        <p className="text-tf-meta text-muted-foreground line-clamp-2">
          {`${proveedor.contratos === 1 ? "El" : "El último, el"} ${formatDate(ultima_fecha)}: `}
          <TituloLicitacion titulo={ultimo_titulo} />
        </p>
      </div>
      <div className="tf-tnum text-right whitespace-nowrap">
        <p className="font-medium">{formatCompactCurrency(proveedor.importe)}</p>
        <p className="text-tf-meta text-muted-foreground">{contratos(proveedor.contratos)}</p>
      </div>
    </li>
  );
}

/**
 * Quién trabaja ya con el órgano sin haber pasado por un concurso. Aparte de las
 * adjudicaciones: un contrato menor no entra en las cifras ni en «Quién gana».
 */
export function ContratosMenores({ menores }: { menores: FichaOrgano["menores"] }) {
  const [todos, setTodos] = React.useState(false);
  const { proveedores, total_proveedores, sin_nombre_contratos, sin_nombre_importe } = menores;
  // Sin ninguno no se dice «ninguno»: los de PLACSP se recogen desde hace poco.
  if (menores.contratos === 0) return null;
  const visibles = todos ? proveedores : proveedores.slice(0, VISIBLES);

  return (
    <section aria-labelledby="contratos-menores">
      <Panel className="text-tf-body">
        <PanelTitle
          as="h2"
          id="contratos-menores"
          title="Contratos menores"
          hint="Quién trabaja ya aquí, sin concurso de por medio"
          className="mb-1"
        />
        <p className="text-tf-meta text-muted-foreground max-w-[75ch]">
          {`${contratos(menores.contratos)} de tecnología en los últimos ${menores.meses} meses, por ${formatCompactCurrency(menores.importe)}. No suman en las cifras de arriba. Los de PLACSP se recogen desde enero de 2027.`}
        </p>
        {visibles.length > 0 && (
          <ul className="mt-2">
            {visibles.map((proveedor) => (
              <Fila key={proveedor.empresa_id ?? proveedor.nombre} proveedor={proveedor} />
            ))}
          </ul>
        )}
        {visibles.length < proveedores.length && (
          <button
            type="button"
            onClick={() => setTodos(true)}
            className="text-tf-meta text-primary hover:bg-primary-hover h-11 w-full rounded-md font-medium transition-colors focus-visible:-outline-offset-2"
          >
            Ver {formatNumber(proveedores.length - VISIBLES)} más
          </button>
        )}
        {todos && proveedores.length < total_proveedores && (
          <p className="text-tf-meta text-muted-foreground mt-2">
            {`Se ven las ${formatNumber(proveedores.length)} empresas con más importe, de ${formatNumber(total_proveedores)}.`}
          </p>
        )}
        {sin_nombre_contratos > 0 && (
          <p className="text-tf-meta text-muted-foreground border-divider-subtle mt-2 border-t pt-2.5">
            {`${contratos(sin_nombre_contratos)}, por ${formatCompactCurrency(sin_nombre_importe)}, de personas físicas o de quien la fuente no identifica.`}
          </p>
        )}
      </Panel>
    </section>
  );
}
