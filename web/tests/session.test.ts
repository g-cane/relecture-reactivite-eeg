// Déroulement (§ 6.5) et temps actif (§ 6.7).
import { describe, expect, it } from "vitest";
import type { Index } from "../src/relec/paquet";
import { ChronoActif } from "../src/session/chrono";
import { type ReponseEnregistree, Session } from "../src/session/session";

function index(): Index {
  const blocs = [0, 0, 1, 1, 1, 2, 2];
  return {
    version_format: "2",
    id_paquet: "p",
    lecteur: "L1",
    phase: 1,
    version_app_attendue: "0",
    plan: blocs.map((b, i) => ({
      rang: i + 1,
      bloc: b,
      presentation_id: `p${i}`,
      store_id: `s${i}`,
      entrainement: b === 0,
    })),
    blocs: {},
    config_lecture: {},
    geometrie: { n_voies: 9, n_total: 10, taille_meta: 4096 },
  };
}

function rep(rang: number): ReponseEnregistree {
  return { rang, reponse: "non" } as ReponseEnregistree;
}

describe("session", () => {
  it("suit l'ordre du plan et signale les fins de bloc", () => {
    const s = new Session(index());
    const issues = [];
    for (let k = 1; k <= 7; k++) {
      expect(s.courante?.rang).toBe(k);
      issues.push(s.enregistrer(rep(k)));
    }
    expect(issues.map((i) => i.finBloc)).toEqual([false, true, false, false, true, false, true]);
    expect(issues.at(-1)?.finPlan).toBe(true);
    expect(s.courante).toBeNull();
  });

  it("refuse une réponse hors de l'ordre", () => {
    expect(() => new Session(index()).enregistrer(rep(2))).toThrow();
  });

  it("reprend à la première présentation sans réponse", () => {
    const s = new Session(index(), [rep(1), rep(2), rep(3)]);
    expect(s.courante?.rang).toBe(4);
    expect(s.peutRouvrir).toBe(false);
  });

  it("rouvre seulement la dernière cotation, une seule fois", () => {
    const s = new Session(index());
    s.enregistrer(rep(1));
    expect(s.peutRouvrir).toBe(true);
    expect(s.rouvrir()?.rang).toBe(1);
    expect(s.courante?.rang).toBe(1);
    expect(s.rouverte).toBe(true);
    expect(s.peutRouvrir).toBe(false);
    s.enregistrer({ ...rep(1), rouverte: true });
    expect(s.peutRouvrir).toBe(false);
    expect(s.rouvrir()).toBeNull();
    expect(s.courante?.rang).toBe(2);
  });

  it("ne rouvre plus rien après une fin de bloc", () => {
    const s = new Session(index());
    s.enregistrer(rep(1));
    const issue = s.enregistrer(rep(2));
    expect(issue.finBloc).toBe(true);
    expect(s.peutRouvrir).toBe(false);
    expect(s.rouvrir()).toBeNull();
  });
});

describe("temps actif", () => {
  it("additionne les intervalles et exclut les inactivités de plus de 3 min", () => {
    let t = 0;
    const c = new ChronoActif(180, () => t);
    c.demarrer();
    t = 10_000;
    c.activite();
    t = 10_000 + 200_000; // 200 s sans rien : exclu
    c.activite();
    t += 5_000;
    expect(c.dureeS()).toBeCloseTo(15, 9);
  });

  it("ne compte pas la pause", () => {
    let t = 0;
    const c = new ChronoActif(180, () => t);
    c.demarrer();
    t = 4_000;
    c.pause();
    expect(c.enPause).toBe(true);
    t = 100_000;
    c.activite();
    expect(c.dureeS()).toBeCloseTo(4, 9);
    c.demarrer();
    t = 101_000;
    expect(c.dureeS()).toBeCloseTo(5, 9);
  });
});
