import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import SubTaskCard from "../components/SubTaskCard.vue";
import api from "../api";

const models = [
  { id: 1, name: "qwen3.5:9b", basket: "local", active: true },
  { id: 2, name: "z-ai/glm-5.3", basket: "cloud", active: true },
];
const st = {
  id: 5, ref: "t1", kind: "tests", instruction: "Écris les tests", acceptance: "", sensitive: true,
  model: null, status: "pending", depends_on: [],
};

describe("SubTaskCard", () => {
  it("désactive les modèles cloud pour une sous-tâche sensible", () => {
    const w = mount(SubTaskCard, { props: { st, models, editable: true } });
    const cloud = w.findAll("option").find((o) => o.text() === "z-ai/glm-5.3");
    expect(cloud.attributes("disabled")).toBeDefined();
  });

  it("enregistre une consigne modifiée et remonte la réponse", async () => {
    const spy = vi.spyOn(api, "updateSubtask").mockResolvedValue({ data: { ...st, instruction: "Nouvelle" } });
    const w = mount(SubTaskCard, { props: { st, models, editable: true } });
    const ta = w.find("textarea");
    await ta.setValue("Nouvelle");
    await ta.trigger("change");
    await flushPromises();
    expect(spy).toHaveBeenCalledWith(5, { instruction: "Nouvelle" });
    expect(w.emitted("updated")[0][0].instruction).toBe("Nouvelle");
  });

  it("affiche l'erreur du serveur et restaure la valeur", async () => {
    vi.spyOn(api, "updateSubtask").mockRejectedValue({ response: { data: { detail: "Le plan ne peut plus être modifié" } } });
    const w = mount(SubTaskCard, { props: { st, models, editable: true } });
    const ta = w.find("textarea");
    await ta.setValue("autre");
    await ta.trigger("change");
    await flushPromises();
    expect(w.text()).toContain("Le plan ne peut plus être modifié");
    expect(ta.element.value).toBe("Écris les tests");
  });

  it("montre le résultat et la correction demandée en mode suivi", async () => {
    const w = mount(SubTaskCard, {
      props: { st: { ...st, status: "pending", attempts: 1, feedback: "Ajoute un cas", result: "v1", basket: "local", model_name: "qwen3.5:9b" } },
    });
    expect(w.text()).toContain("correction 1");
    expect(w.text()).toContain("Ajoute un cas");
    await w.find("button").trigger("click");
    expect(w.find("pre").text()).toBe("v1");
  });
});
