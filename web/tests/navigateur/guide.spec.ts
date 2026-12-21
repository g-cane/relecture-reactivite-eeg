// Guide du relecteur : lien depuis l'accueil, page autonome sans requête externe,
// 2 pages A4 à l'impression (même réglage que scripts/guide_pdf.mjs).
import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { surveillerReseau } from "./outils";

test("l'accueil propose le guide du relecteur", async ({ page }) => {
  await page.goto("/");
  const lien = page.getByRole("link", { name: "Guide du relecteur" });
  await expect(lien).toHaveAttribute("href", "./guide_relecteur.html");
  await expect(lien).toHaveAttribute("rel", /noopener/);
  const paquet = JSON.parse(readFileSync(new URL("../../package.json", import.meta.url), "utf-8"));
  const texte = await page.locator(".version-app").textContent();
  expect(texte).toMatch(/^Version \S+ \([0-9a-f]{7}\)$/);
  expect(texte?.split(" ")[1]).toBe(paquet.version);
});

test("le guide est autonome : ni script, ni ressource externe", async ({ page }) => {
  const sorties = surveillerReseau(page);
  const reponse = await page.goto("/guide_relecteur.html");
  expect(reponse?.status()).toBe(200);
  await expect(page.locator("h1")).toHaveText("Guide du relecteur");
  const csp = await page.locator('meta[http-equiv="Content-Security-Policy"]').getAttribute("content");
  expect(csp).toContain("default-src 'none'");
  expect(await page.locator("script").count()).toBe(0);
  const liens = await page.locator("[src], [href]").evaluateAll((els) =>
    els.map((e) => e.getAttribute("src") ?? e.getAttribute("href") ?? ""),
  );
  for (const l of liens) expect(l.startsWith("data:")).toBe(true);
  expect(sorties).toEqual([]);
});

// Police du système, puis une police large (DejaVu Sans, courante sous Linux) : le guide
// doit tenir sur 2 pages quelle que soit la police de repli.
for (const police of [null, "DejaVu Sans"]) {
  test(`le guide tient sur 2 pages A4${police ? ` (${police})` : ""}`, async ({ page, browserName }) => {
    test.skip(browserName !== "chromium", "page.pdf n'existe que dans Chromium");
    await page.goto("/guide_relecteur.html");
    if (police) await page.addStyleTag({ content: `body { font-family: "${police}", sans-serif; }` });
    const pdf = await page.pdf({ format: "A4", preferCSSPageSize: true, printBackground: true });
    const pages = pdf.toString("latin1").match(/\/Type\s*\/Page(?!s)/g) ?? [];
    expect(pages.length).toBe(2);
  });
}
