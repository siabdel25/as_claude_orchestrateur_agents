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
  updateSubtask: (id, data) => http.patch(`subtasks/${id}/`, data),
  models: () => http.get("models/"),
  saveModel: (m) => (m.id ? http.patch(`models/${m.id}/`, m) : http.post("models/", m)),
  deleteModel: (id) => http.delete(`models/${id}/`),
};
