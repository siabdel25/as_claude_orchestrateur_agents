import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import api, { fileUrl } from "../api";
import { fileSize, isAudio, isImage, isVideo } from "../format";
import Agents from "../views/Agents.vue";
import SubTaskCard from "../components/SubTaskCard.vue";

afterEach(() => vi.restoreAllMocks());

const MODELS = [
  { id: 1, name: "qwen3.5:9b", basket: "local", active: true },
  { id: 2, name: "comfy:z-image", basket: "local", active: true },
  { id: 3, name: "z-ai/glm-5.3", basket: "cloud", active: true },
];
const AGENTS = [{ id: 7, slug: "test-writer", description: "Tests", kinds: ["tests"], system_prompt: "P", default_model: 1, active: true, source: "" }];

describe("helpers semaine 4", () => {
  it("fileUrl, fileSize, isImage", () => {
    expect(fileUrl(3, "work/a b.png", true)).toBe("/api/missions/3/files/download/?path=work%2Fa+b.png&inline=1");
    expect(fileSize(2048)).toBe("2.0 Ko");
    expect(isImage("work/x.WEBP")).toBe(true);
    expect(isImage("work/x.mp4")).toBe(false);
    expect(isVideo("work/wan22-video_00001_.mp4")).toBe(true);
    expect(isAudio("work/ace-step-music_00001_.mp3")).toBe(true);
    expect(isAudio("work/x.png")).toBe(false);
  });
});

describe("Agents", () => {
  it("propose seulement les workflows ComfyUI pour des types média, et enregistre", async () => {
    vi.spyOn(api, "agents").mockResolvedValue({ data: AGENTS });
    vi.spyOn(api, "models").mockResolvedValue({ data: MODELS });
    const save = vi.spyOn(api, "saveAgent").mockResolvedValue({ data: { ...AGENTS[0], id: 8, slug: "img", kinds: ["image"] } });
    const w = mount(Agents, { global: { stubs: { RouterLink: RouterLinkStub } } });
    await flushPromises();
    await w.findAll("button").find((b) => b.text().includes("Nouvel agent")).trigger("click");
    const options = () => w.findAll("#agent-model option").map((o) => o.text());
    expect(options()).toEqual(["Aucun (le routeur choisit)", "local · qwen3.5:9b", "cloud · z-ai/glm-5.3"]);
    await w.find("#agent-kinds").setValue("Image");
    expect(options()).toEqual(["Aucun (le routeur choisit)", "local · comfy:z-image"]);
    await w.find("#agent-slug").setValue("img");
    await w.find("#agent-prompt").setValue("Génère");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(save.mock.calls[0][0]).toMatchObject({ slug: "img", kinds: ["image"], system_prompt: "Génère", active: true });
    expect(w.text()).toContain("Enregistré.");
  });
});

describe("SubTaskCard — agents et types média", () => {
  const st = { id: 5, ref: "t1", kind: "summary", instruction: "i", acceptance: "", sensitive: false, model: null, agent: null, status: "pending", depends_on: [] };

  it("désactive les workflows ComfyUI pour une sous-tâche texte et enregistre l'agent", async () => {
    const spy = vi.spyOn(api, "updateSubtask").mockResolvedValue({ data: { ...st, agent: 7 } });
    const w = mount(SubTaskCard, { props: { st, models: MODELS, agents: AGENTS, editable: true } });
    const comfy = w.findAll("option").find((o) => o.text() === "comfy:z-image");
    expect(comfy.attributes("disabled")).toBeDefined();
    const agentSelect = w.findAll("select")[0];
    expect(agentSelect.text()).toContain("test-writer (autre type)");
    await agentSelect.setValue(7);
    await flushPromises();
    expect(spy).toHaveBeenCalledWith(5, { agent: 7 });
  });

  it("affiche l'agent et les dépendances en mode suivi", () => {
    const w = mount(SubTaskCard, { props: { st: { ...st, status: "running", agent_slug: "summarizer", depends_on: ["t0"] } } });
    expect(w.text()).toContain("summarizer");
    expect(w.text()).toContain("Après : t0");
  });
});
