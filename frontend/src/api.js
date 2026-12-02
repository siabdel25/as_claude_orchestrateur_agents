import axios from "axios";

export const http = axios.create({
  baseURL: "/api/",
  // Session Django : le jeton CSRF (cookie csrftoken) est renvoyé dans l'en-tête attendu par Django.
  xsrfCookieName: "csrftoken",
  xsrfHeaderName: "X-CSRFToken",
  withXSRFToken: true,
});

/** Appelé quand l'API refuse faute de connexion (session expirée) : défini par main.js (redirection). */
let onUnauthenticated = () => {};
export function setUnauthenticatedHandler(fn) {
  onUnauthenticated = fn;
}
http.interceptors.response.use(
  (r) => r,
  (err) => {
    const status = err?.response?.status;
    const detail = String(err?.response?.data?.detail || "");
    const url = String(err?.config?.url || "");
    if ((status === 401 || (status === 403 && /authentification/i.test(detail))) && !url.startsWith("auth/")) {
      onUnauthenticated();
    }
    return Promise.reject(err);
  },
);

export function errorMessage(err) {
  const data = err?.response?.data;
  if (!data) return err?.message || "Erreur réseau";
  if (typeof data === "string") return data.slice(0, 300);
  if (data.detail) return data.detail;
  return Object.entries(data)
    .map(([k, v]) => `${k === "non_field_errors" ? "" : k + " : "}${[].concat(v).join(" ")}`)
    .join(" · ");
}

export default {
  dashboard: () => http.get("dashboard/"),
  missions: () => http.get("missions/"),
  mission: (id) => http.get(`missions/${id}/`),
  /** Création d'une mission ; avec des fichiers, envoi en multipart (champ `files`). */
  createMission: (data, files = []) => {
    if (!files.length) return http.post("missions/", data);
    const form = new FormData();
    for (const [k, v] of Object.entries(data)) if (v !== null && v !== undefined && v !== "") form.append(k, v);
    for (const f of files) form.append("files", f);
    return http.post("missions/", form);
  },
  uploadFiles: (id, files) => {
    const form = new FormData();
    for (const f of files) form.append("files", f);
    return http.post(`missions/${id}/files/upload/`, form);
  },
  clients: () => http.get("clients/"),
  createClient: (name) => http.post("clients/", { name }),
  domains: () => http.get("domains/"),
  saveDomain: (d) => (d.id ? http.patch(`domains/${d.id}/`, d) : http.post("domains/", d)),
  removeDomain: (id) => http.delete(`domains/${id}/`),
  runMission: (id) => http.post(`missions/${id}/run/`),
  replanMission: (id) => http.post(`missions/${id}/replan/`),
  deleteMission: (id) => http.delete(`missions/${id}/`),
  updateMission: (id, data) => http.patch(`missions/${id}/`, data),
  retryFailed: (id) => http.post(`missions/${id}/retry_failed/`),
  updateSubtask: (id, data) => http.patch(`subtasks/${id}/`, data),
  retrySubtask: (id) => http.post(`subtasks/${id}/retry/`),
  routing: () => http.get("routing/"),
  saveRouting: (data) => http.put("routing/", data),
  calls: (params) => http.get("calls/", { params }),
  call: (id) => http.get(`calls/${id}/`),
  stats: () => http.get("stats/"),
  agents: () => http.get("agents/"),
  saveAgent: (a) => (a.id ? http.patch(`agents/${a.id}/`, a) : http.post("agents/", a)),
  removeAgent: (id) => http.delete(`agents/${id}/`),
  missionFiles: (id) => http.get(`missions/${id}/files/`),
  models: () => http.get("models/"),
  saveModel: (m) => (m.id ? http.patch(`models/${m.id}/`, m) : http.post("models/", m)),
  deleteModel: (id) => http.delete(`models/${id}/`),
};

/** Lien de téléchargement du journal filtré (CSV ou JSONL). Les filtres vides sont ignorés. */
export function exportUrl(fmt, filters = {}) {
  const params = new URLSearchParams({ fmt });
  for (const [k, v] of Object.entries(filters)) if (v !== "" && v != null) params.set(k, v);
  return `/api/calls/export/?${params}`;
}

/** Lien de téléchargement (ou d'affichage, inline=true) d'un fichier de mission. */
export function fileUrl(missionId, path, inline = false) {
  const params = new URLSearchParams({ path });
  if (inline) params.set("inline", "1");
  return `/api/missions/${missionId}/files/download/?${params}`;
}

export const zipUrl = (missionId, area = "output") => `/api/missions/${missionId}/files/zip/?area=${area}`;
