import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { http } from "../api";
import { auth, login } from "../auth";

afterEach(() => vi.restoreAllMocks());
beforeEach(() => Object.assign(auth, { loaded: false, authenticated: false, username: "", isAdmin: false }));

function mockMe(data) {
  return vi.spyOn(http, "get").mockImplementation(async (url) => {
    if (url === "auth/me/" || url === "auth/csrf/") return { data };
    return { data: [] };
  });
}

describe("garde de navigation", () => {
  it("envoie un visiteur non connecté vers la connexion, avec la page demandée", async () => {
    mockMe({ authenticated: false });
    const { default: router } = await import("../router");
    await router.push("/journal?mission=3");
    expect(router.currentRoute.value.path).toBe("/connexion");
    expect(router.currentRoute.value.query.next).toBe("/journal?mission=3");
  });

  it("refuse les pages d'administration à un utilisateur simple", async () => {
    mockMe({ authenticated: true, username: "alice", is_admin: false });
    const { default: router } = await import("../router");
    await router.push("/reglages");
    expect(router.currentRoute.value.path).toBe("/");
    expect(auth.username).toBe("alice");
  });
});

describe("connexion", () => {
  it("dépose le cookie CSRF puis se connecte", async () => {
    const get = mockMe({});
    const post = vi.spyOn(http, "post").mockResolvedValue({ data: { authenticated: true, username: "admin", is_admin: true } });
    await login("admin", "secret");
    expect(get).toHaveBeenCalledWith("auth/csrf/");
    expect(post).toHaveBeenCalledWith("auth/login/", { username: "admin", password: "secret" });
    expect(auth.isAdmin).toBe(true);
  });

  it("vue Login : message clair après trop d'essais", async () => {
    mockMe({});
    vi.spyOn(http, "post").mockRejectedValue({ response: { status: 429, data: { detail: "throttled" } } });
    const { default: Login } = await import("../views/Login.vue");
    const w = mount(Login, { global: { mocks: { $route: { query: {} } }, stubs: { RouterLink: true } },
                             attachTo: document.body });
    await w.find("#login-user").setValue("alice");
    await w.find("#login-pass").setValue("x");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(w.text()).toContain("Trop d'essais");
    expect(w.find("#login-pass").element.value).toBe("");
    w.unmount();
  });
});
