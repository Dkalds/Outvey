import { PrefetchServidor } from "@/components/prefetch-servidor";
import { MercadoView } from "./_components/mercado-view";
import { CONSULTAS_MERCADO } from "./_lib/prefetch";

/** Mercado en servidor: pide el mercado mientras renderiza y se lo entrega hidratado a `MercadoView`. */
export default function MercadoPage() {
  return (
    <PrefetchServidor consultas={CONSULTAS_MERCADO}>
      <MercadoView />
    </PrefetchServidor>
  );
}
