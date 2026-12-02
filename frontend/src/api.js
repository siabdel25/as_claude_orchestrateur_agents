import axios from "axios";

const http = axios.create({ baseURL: "/api/" });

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
  createMission: (data) => http.post("missions/", data),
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
