import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import api, { http, zipUrl } from "../api";
import Domains from "../views/Domains.vue";
import SubTaskCard from "../components/SubTaskCard.vue";

afterEach(() => vi.restoreAllMocks());
const stubs = { RouterLink: RouterLinkStub, BasketTag: true };

describe("api.createMission", () => {
  it("envoie du JSON sans fichier et du multipart avec fichiers", async () => {
    const post = vi.spyOn(http, "post").mockResolvedValue({ data: { id: 1 } });
    await api.createMission({ prompt: "p", client: "default" });
    expect(post.mock.calls[0][1]).toEqual({ prompt: "p", client: "default" });
    const file = new File(["%PDF"], "facture.pdf", { type: "application/pdf" });
    await api.createMission({ prompt: "p", domain: "documents", budget_usd: 1, client: null }, [file]);
    const form = post.mock.calls[1][1];
    expect(form).toBeInstanceOf(FormData);
    expect(form.get("domain")).toBe("documents");
    expect(form.get("client")).toBeNull(); // valeurs vides non envoyées
    expect(form.getAll("files")[0].name).toBe("facture.pdf");
    expect(zipUrl(3)).toBe("/api/missions/3/files/zip/?area=output");
  });
});

describe("Domains", () => {
  it("enregistre règles, confidentialité et ordre des modèles préférés", async () => {
    vi.spyOn(api, "domains").mockResolvedValue({ data: [{
      id: 2, slug: "documents", name: "Documents", description: "", agents: [7], rules: { ocr: "tool" },
      cloud_allowed: false, active: true, source: "", preferred_models: [{ id: 10, name: "tool:pdf_text", basket: "tool" }, { id: 11, name: "glm-ocr:latest", basket: "local" }],
    }] });
    vi.spyOn(api, "agents").mockResolvedValue({ data: [{ id: 7, slug: "ocr-reader", kinds: ["ocr"] }] });
    vi.spyOn(api, "models").mockResolvedValue({ data: [
      { id: 10, name: "tool:pdf_text", basket: "tool", active: true },
      { id: 11, name: "glm-ocr:latest", basket: "local", active: true },
      { id: 12, name: "qwen3.5:9b", basket: "local", active: true },
    ] });
    const save = vi.spyOn(api, "saveDomain").mockResolvedValue({ data: { id: 2 } });
    const w = mount(Domains, { global: { stubs } });
    await flushPromises();
    await w.find(".list-group-item").trigger("click");
    expect(w.find("#dom-local").element.checked).toBe(true);
    await w.find('select[aria-label="Ajouter un modèle préféré"]').setValue("12");
    await w.findAll('button[title="Monter"]')[1].trigger("click"); // glm-ocr passe avant pdf_text
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(save.mock.calls[0][0]).toMatchObject({
      id: 2, cloud_allowed: false, rules: { ocr: "tool" }, preferred: [11, 10, 12], agents: [7],
    });
  });
});

describe("SubTaskCard — fichiers", () => {
  it("découpe la liste des fichiers lus", async () => {
    const st = { id: 5, ref: "t1", kind: "extraction", instruction: "i", acceptance: "", sensitive: false, model: null,
                 agent: null, status: "pending", depends_on: [], inputs: [], outputs: [] };
    const spy = vi.spyOn(api, "updateSubtask").mockResolvedValue({ data: { ...st, inputs: ["input/a.pdf", "input/b.pdf"] } });
    const w = mount(SubTaskCard, { props: { st, editable: true } });
    const input = w.find('input[placeholder="input/facture.pdf"]');
    await input.setValue(" input/a.pdf, input/b.pdf ,");
    await input.trigger("change");
    await flushPromises();
    expect(spy).toHaveBeenCalledWith(5, { inputs: ["input/a.pdf", "input/b.pdf"] });
  });
});
