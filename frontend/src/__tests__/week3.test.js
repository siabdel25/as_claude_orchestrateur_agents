import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import api, { exportUrl } from "../api";
import { move, percent } from "../format";
import Settings from "../views/Settings.vue";
import ModelStats from "../components/ModelStats.vue";
import SubTaskCard from "../components/SubTaskCard.vue";

const stubs = { RouterLink: RouterLinkStub };
afterEach(() => vi.restoreAllMocks());

const ROUTING = {
  rules: { tests: "local", frontend: "cloud" },
  default: "local",
  fallback: ["local", "cloud", "claude"],
  default_mission_usd: "1.00",
  known_kinds: ["frontend", "tests"],
  file: "/app/config/routing.yaml",
  writable: true,
  providers: { anthropic: false, openrouter: true, ollama_url: "http://host.docker.internal:11434/v1" },
};

describe("helpers", () => {
  it("exportUrl ignore les filtres vides", () => {
    expect(exportUrl("csv", { mission: "3", role: "", basket: null, q: "qwen" })).toBe("/api/calls/export/?fmt=csv&mission=3&q=qwen");
  });
  it("move échange deux éléments sans sortir des bornes", () => {
    expect(move(["a", "b", "c"], 1, -1)).toEqual(["b", "a", "c"]);
    expect(move(["a", "b"], 0, -1)).toEqual(["a", "b"]);
  });
  it("percent", () => {
    expect(percent(null)).toBe("—");
    expect(percent(0.333)).toBe("33 %");
  });
});

describe("Settings", () => {
  it("affiche l'état des clés sans les révéler et enregistre les règles", async () => {
    vi.spyOn(api, "routing").mockResolvedValue({ data: ROUTING });
    const save = vi.spyOn(api, "saveRouting").mockResolvedValue({ data: { ...ROUTING, default: "cloud" } });
    const w = mount(Settings, { global: { stubs } });
    await flushPromises();
    expect(w.text()).toContain("absente");
    expect(w.text()).toContain("configurée");

    await w.find("#default-basket").setValue("cloud");
    await w.findAll("button").find((b) => b.text() === "Enregistrer").trigger("click");
    await flushPromises();
    expect(save).toHaveBeenCalledWith({
      rules: { tests: "local", frontend: "cloud" },
      default: "cloud",
      fallback: ["local", "cloud", "claude"],
      default_mission_usd: "1.00",
    });
    expect(w.text()).toContain("Enregistré dans routing.yaml");
  });

  it("refuse deux règles pour le même type", async () => {
    vi.spyOn(api, "routing").mockResolvedValue({ data: ROUTING });
    const save = vi.spyOn(api, "saveRouting");
    const w = mount(Settings, { global: { stubs } });
    await flushPromises();
    const inputs = w.findAll("tbody input");
    await inputs[1].setValue("Tests");
    await w.findAll("button").find((b) => b.text() === "Enregistrer").trigger("click");
    expect(save).not.toHaveBeenCalled();
    expect(w.text()).toContain("Un même type apparaît deux fois");
  });

  it("désactive l'enregistrement si le fichier n'est pas modifiable", async () => {
    vi.spyOn(api, "routing").mockResolvedValue({ data: { ...ROUTING, writable: false } });
    const w = mount(Settings, { global: { stubs } });
    await flushPromises();
    expect(w.findAll("button").find((b) => b.text() === "Enregistrer").attributes("disabled")).toBeDefined();
  });
});

describe("ModelStats", () => {
  it("affiche le taux de correction et bascule de période", async () => {
    const win = (calls, rate) => ({
      calls, total_cost_usd: "0.010000", by_basket: [], by_role: {},
      by_model: [{ model: "qwen3.5:9b", basket: "local", calls, errors: 0, error_rate: 0, avg_ms: 1500, cost_usd: "0.000000", reviews: 4, redo_rate: rate }],
    });
    vi.spyOn(api, "stats").mockResolvedValue({ data: { "24h": win(2, 0.75), "30d": win(9, 0.25) } });
    const w = mount(ModelStats, { global: { stubs } });
    await flushPromises();
    expect(w.text()).toContain("75 %");
    expect(w.find(".text-danger.fw-semibold").exists()).toBe(true);
    await w.findAll("button").find((b) => b.text() === "30 jours").trigger("click");
    expect(w.text()).toContain("25 %");
    expect(w.text()).toContain("9 appel(s)");
  });
});

describe("SubTaskCard — relance", () => {
  const base = { id: 4, ref: "t1", kind: "tests", instruction: "i", sensitive: false, depends_on: [] };

  it("propose de relancer la relecture quand un résultat existe", async () => {
    const spy = vi.spyOn(api, "retrySubtask").mockResolvedValue({ data: { stage: "review" } });
    const w = mount(SubTaskCard, { props: { st: { ...base, status: "budget_blocked", result: "r", basket: "local" } } });
    const btn = w.findAll("button").find((b) => b.text() === "Relancer la relecture");
    await btn.trigger("click");
    await flushPromises();
    expect(spy).toHaveBeenCalledWith(4);
    expect(w.emitted("retried")).toHaveLength(1);
  });

  it("pas de bouton de relance pour une sous-tâche validée", () => {
    const w = mount(SubTaskCard, { props: { st: { ...base, status: "done", result: "r" } } });
    expect(w.findAll("button").some((b) => b.text().startsWith("Relancer"))).toBe(false);
  });
});

describe("champs de budget", () => {
  it("acceptent des montants ronds (step compatible avec min)", async () => {
    const fs = await import("node:fs");
    const valid = (v, min, step) => Math.abs((v - min) / step - Math.round((v - min) / step)) < 1e-9;
    let checked = 0;
    for (const f of ["Dashboard.vue", "MissionView.vue", "Settings.vue"]) {
      const src = fs.readFileSync(`${process.cwd()}/src/views/${f}`, "utf8");
      for (const m of src.matchAll(/min="([\d.]+)" step="([\d.]+)"/g)) {
        // 1 et 2 $ doivent être des valeurs valides pour le navigateur
        for (const v of [1, 2]) expect(valid(v, Number(m[1]), Number(m[2]))).toBe(true);
        checked++;
      }
    }
    expect(checked).toBe(3);
    const baskets = fs.readFileSync(`${process.cwd()}/src/views/Baskets.vue`, "utf8");
    const [, min, step] = baskets.match(/min="(512)" step="(\d+)"/);
    for (const ctx of [16384, 32768, 65536]) expect(valid(ctx, Number(min), Number(step))).toBe(true);
    // Coûts à 4 décimales ($ / M jetons), ex. 0.051 ou 4.125
    const costSteps = [...baskets.matchAll(/v-model="m\.cost_(?:in|out)" type="number" min="0" step="([\d.]+)"/g)].map((m) => Number(m[1]));
    expect(costSteps).toHaveLength(2);
    for (const st of costSteps) for (const c of [0.051, 0.567, 4.125]) expect(valid(c, 0, st)).toBe(true);
  });
});
