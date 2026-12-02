/** État de connexion partagé par l'application (session Django, cookie HttpOnly + jeton CSRF). */
import { reactive } from "vue";
import { http } from "./api";

export const auth = reactive({ loaded: false, authenticated: false, username: "", isAdmin: false });

function apply(data) {
  auth.authenticated = Boolean(data?.authenticated);
  auth.username = data?.username || "";
  auth.isAdmin = Boolean(data?.is_admin);
  auth.loaded = true;
}

export async function loadUser() {
  try {
    apply((await http.get("auth/me/")).data);
  } catch {
    apply(null);
  }
  return auth;
}

export async function login(username, password) {
  await http.get("auth/csrf/"); // dépose le cookie csrftoken
  apply((await http.post("auth/login/", { username, password })).data);
  return auth;
}

export async function logout() {
  try {
    await http.post("auth/logout/", {});
  } finally {
    apply(null);
  }
}
