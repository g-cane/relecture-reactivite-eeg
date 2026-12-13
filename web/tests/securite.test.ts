// Contrôles de sécurité sur la page source (§ 1.5 et § 6.8).
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const CSP_ATTENDUE =
  "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; " +
  "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf-8");

describe("index.html", () => {
  it("pose exactement la CSP du cahier des charges en <meta>", () => {
    const m = html.match(/http-equiv="Content-Security-Policy"\s+content="([^"]+)"/);
    expect(m?.[1]).toBe(CSP_ATTENDUE);
  });

  it("ne référence aucune ressource externe", () => {
    expect(html).not.toMatch(/(?:src|href)="(?:https?:)?\/\//);
  });
});
