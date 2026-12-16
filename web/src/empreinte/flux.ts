// SHA-256 incrémental d'une source lue par tranches (@noble/hashes, inclus dans le build).
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";
import type { SourceOctets } from "../relec/paquet";

export const TRANCHE_OCTETS = 4 * 1024 * 1024;

/** SHA-256 hexadécimal d'une source, lue tranche par tranche. */
export async function hacherSource(
  source: SourceOctets,
  tranche = TRANCHE_OCTETS,
  progression?: (lus: number, total: number) => void,
): Promise<string> {
  const h = sha256.create();
  for (let debut = 0; debut < source.size; debut += tranche) {
    const fin = Math.min(source.size, debut + tranche);
    const octets = new Uint8Array(await source.slice(debut, fin).arrayBuffer());
    if (octets.length !== fin - debut) throw new Error("lecture du paquet incomplète");
    h.update(octets);
    progression?.(fin, source.size);
  }
  return bytesToHex(h.digest());
}
