// Petit utilitaire de construction du DOM (pas de framework, § 10).
type Enfant = Node | string | null | undefined | false;

export function el<K extends keyof HTMLElementTagNameMap>(
  balise: K,
  attributs: Record<string, string | boolean | number> = {},
  ...enfants: Enfant[]
): HTMLElementTagNameMap[K] {
  const e = document.createElement(balise);
  for (const [nom, v] of Object.entries(attributs)) {
    if (v === false) continue;
    if (nom === "class") e.className = String(v);
    else e.setAttribute(nom, v === true ? "" : String(v));
  }
  for (const c of enfants) if (c !== null && c !== undefined && c !== false) e.append(c);
  return e;
}

/** Nombre au format français (virgule décimale, signe moins typographique). */
export function nombreFr(v: number, decimales?: number): string {
  const s = decimales === undefined ? String(v) : v.toFixed(decimales);
  return s.replace(".", ",").replace("-", "−");
}
