// Produit dist/guide_relecteur.pdf à partir de dist/guide_relecteur.html (Chromium,
// format A4). Échoue si le guide ne tient pas sur exactement 2 pages, ou si la page
// tente de charger quoi que ce soit.
import { chromium } from "@playwright/test";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const racine = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const source = resolve(racine, process.argv[2] ?? "dist/guide_relecteur.html");
const cible = resolve(racine, process.argv[3] ?? "dist/guide_relecteur.pdf");
const PAGES_ATTENDUES = 2;

/** Nombre de pages d'un PDF produit par Chromium (objets « /Type /Page »). */
export function compterPages(octets) {
  return (Buffer.from(octets).toString("latin1").match(/\/Type\s*\/Page(?!s)/g) ?? []).length;
}

async function principal() {
  if (!existsSync(source)) {
    console.error(`Introuvable : ${source} (lancez d'abord npm run build).`);
    process.exit(2);
  }
  const navigateur = await chromium.launch();
  try {
    const page = await navigateur.newPage();
    const requetes = [];
    page.on("request", (r) => {
      if (!r.url().startsWith("file:") && !r.url().startsWith("data:")) requetes.push(r.url());
    });
    await page.goto(pathToFileURL(source).href);
    const pdf = await page.pdf({ format: "A4", preferCSSPageSize: true, printBackground: true });
    if (requetes.length) {
      console.error(`Requêtes inattendues : ${requetes.join(", ")}`);
      process.exit(1);
    }
    const n = compterPages(pdf);
    if (n !== PAGES_ATTENDUES) {
      console.error(`Le guide fait ${n} page(s) au lieu de ${PAGES_ATTENDUES}.`);
      process.exit(1);
    }
    writeFileSync(cible, pdf);
    console.log(`Guide du relecteur : ${cible} (${n} pages, ${readFileSync(cible).length} octets).`);
  } finally {
    await navigateur.close();
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await principal();
}
