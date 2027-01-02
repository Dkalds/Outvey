import { useRouter } from "next/navigation";
import { useMetaFilters } from "@/hooks/use-meta-filters";
import { toast } from "@/lib/toast";
import { paramsComunes } from "../_lib/en-plazo/estado";
import { puestos } from "../_lib/en-plazo/filtros";
import { escribirFiltros } from "../_lib/en-plazo/filtros-url";
import type { Mesa } from "./use-mesa";

/** De estos filtros, los que sabe guardar un aviso (el formulario de Mi Watchlist). */
const DE_UN_AVISO = new Set([
  "q",
  "tecnologia",
  "ccaa",
  "provincia",
  "procedimiento",
  "importe_min",
  "importe_max",
  "ofertas_max",
]);

/** Dónde se crea el aviso de estos filtros o por qué no puede ser. Los dos `null`, mientras no se sabe. */
export function useAviso({ estado: { filtros }, comunidadDe }: Mesa): { href: string | null; motivo: string | null } {
  const comunes = paramsComunes(filtros, comunidadDe);
  const { provincia, ...sinProvincia } = comunes;
  const catalogo = useMetaFilters(Boolean(provincia)).data?.provincia;
  // Un aviso admite un valor por criterio, y no lo excluido ni el Score: si algo se quedara fuera, avisaría de otra cosa.
  const puestosEnUrl = escribirFiltros(filtros);
  const escritos = Object.values(puestosEnUrl).filter(Boolean);
  // Las ofertas esperadas no van con los comunes: en el formulario se llaman de otra manera.
  const { esperadas_max } = puestosEnUrl;
  const ofertas: Record<string, string> = esperadas_max ? { ofertas_max: esperadas_max } : {};
  const delAviso = { ...comunes, ...ofertas };
  const alta = (prefill: Record<string, string>) => ({
    href: `/mi-watchlist?prefill=${encodeURIComponent(JSON.stringify(prefill))}`,
    motivo: null,
  });
  const no = (motivo: string | null) => ({ href: null, motivo });

  const caben =
    escritos.length === Object.keys(delAviso).length &&
    // En el texto, la coma es texto.
    Object.entries(delAviso).every(([param, v]) => DE_UN_AVISO.has(param) && (param === "q" || !v.includes(",")));
  if (!caben) {
    return no(
      "Un aviso vigila un texto, el importe, las ofertas esperadas y un solo valor de tecnología, comunidad, provincia y procedimiento.",
    );
  }
  if (esperadas_max && comunes.procedimiento === "3") {
    return no("De un negociado sin publicidad no se calculan las ofertas esperadas: el aviso no llegaría nunca.");
  }
  if (!provincia || catalogo?.some(({ nombre }) => nombre === provincia)) return alta(delAviso);
  // Las provincias que sabe vigilar son las del catálogo. Si falta la única de su comunidad, como Madrid, es lo
  // mismo pedir la comunidad; si tiene otras, como Valencia, avisaría también de ellas.
  const ccaa = comunidadDe.get(provincia);
  if (!catalogo || !ccaa) return no(null);
  return catalogo.some((otra) => otra.ccaa === ccaa)
    ? no(`Un aviso no sabe vigilar solo ${provincia}. Filtra por su comunidad, que sí puede.`)
    : alta({ ...sinProvincia, ...ofertas, ccaa });
}

/**
 * Pedir que avise de las próximas: abre el aviso ya relleno o dice por qué no puede ser con estos
 * filtros. `null` donde no hay de qué avisar: sin filtros y entre las cerradas.
 */
export function useAvisarme(mesa: Mesa): (() => void) | null {
  const { href, motivo } = useAviso(mesa);
  const router = useRouter();
  const { filtros, plazo } = mesa.estado;
  if (plazo === "cerradas" || puestos(filtros).length === 0) return null;
  if (href) return () => router.push(href);
  return motivo
    ? () => toast.info("Con estos filtros no podemos avisarte", { id: "aviso", description: motivo })
    : null;
}
