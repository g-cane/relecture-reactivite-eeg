// JSON canonique (§ 6.7), identique à Python :
//   json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
// Restrictions qui garantissent l'identité des octets : nombres entiers seulement
// (aucune virgule flottante), clés en lettres ASCII, chiffres et « _ » (l'ordre de tri est alors le
// même), chaînes Unicode bien formées.

export class ErreurCanonique extends Error {}

const CLE = /^[A-Za-z0-9_]+$/;
const SURROGAT_ISOLE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/;

export function canonique(v: unknown): string {
  if (v === null) return "null";
  switch (typeof v) {
    case "boolean":
      return v ? "true" : "false";
    case "number":
      if (!Number.isSafeInteger(v)) throw new ErreurCanonique(`nombre non entier : ${v}`);
      return String(v);
    case "string":
      if (SURROGAT_ISOLE.test(v)) throw new ErreurCanonique("chaîne Unicode mal formée");
      return JSON.stringify(v);
    case "object": {
      if (Array.isArray(v)) return `[${v.map(canonique).join(",")}]`;
      const o = v as Record<string, unknown>;
      const cles = Object.keys(o).sort();
      return `{${cles
        .map((k) => {
          if (!CLE.test(k)) throw new ErreurCanonique(`clé non admise : ${k}`);
          if (o[k] === undefined) throw new ErreurCanonique(`valeur absente : ${k}`);
          return `${JSON.stringify(k)}:${canonique(o[k])}`;
        })
        .join(",")}}`;
    }
    default:
      throw new ErreurCanonique(`type non admis : ${typeof v}`);
  }
}

export function octetsCanoniques(v: unknown): Uint8Array {
  return new TextEncoder().encode(canonique(v));
}
