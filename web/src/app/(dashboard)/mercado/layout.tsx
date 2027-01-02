import type { Metadata } from "next";

// El título vive en el layout, como en los demás espacios: sin él la pestaña del
// navegador dice solo la marca.
export const metadata: Metadata = {
  title: "Mercado",
};

export default function MercadoLayout({ children }: { children: React.ReactNode }) {
  return children;
}
