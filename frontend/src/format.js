export const MISSION_STATUS = {
  draft: { label: "Brouillon", cls: "text-bg-secondary" },
  planning: { label: "Planification…", cls: "text-bg-info" },
  planned: { label: "Plan à valider", cls: "text-bg-warning" },
  running: { label: "En cours", cls: "text-bg-primary" },
  assembling: { label: "Assemblage…", cls: "text-bg-info" },
  done: { label: "Terminée", cls: "text-bg-success" },
  failed: { label: "Échec", cls: "text-bg-danger" },
};

export const SUBTASK_STATUS = {
  pending: { label: "En attente", cls: "text-bg-secondary" },
  queued: { label: "En file", cls: "text-bg-secondary" },
  running: { label: "En cours", cls: "text-bg-primary" },
  to_review: { label: "Relecture Claude", cls: "text-bg-warning" },
  done: { label: "Validée", cls: "text-bg-success" },
  rejected: { label: "Rejetée", cls: "text-bg-dark" },
  failed: { label: "Échec", cls: "text-bg-danger" },
  budget_blocked: { label: "Budget atteint", cls: "text-bg-danger" },
};

export const BASKETS = [
  { key: "tool", label: "Outils", hint: "Sans IA (extraction de PDF, OCR…) : gratuits, essayés en premier pour leurs types" },
  { key: "claude", label: "Claude", hint: "Décider, découper, arbitrer, relire" },
  { key: "cloud", label: "Cloud économique", hint: "OpenRouter — gros contextes, front-end. Jamais de données sensibles." },
  { key: "local", label: "Local", hint: "Ollama — volume, tâches répétitives, données sensibles" },
];

export const COLUMNS = [
  { key: "todo", label: "À faire", statuses: ["pending", "queued"] },
  { key: "running", label: "En cours", statuses: ["running"] },
  { key: "review", label: "Relecture", statuses: ["to_review"] },
  { key: "done", label: "Terminé", statuses: ["done", "rejected"] },
  { key: "problems", label: "Problèmes", statuses: ["failed", "budget_blocked"] },
];

export function groupByColumn(subtasks) {
  const out = Object.fromEntries(COLUMNS.map((c) => [c.key, []]));
  for (const st of subtasks || []) {
    const col = COLUMNS.find((c) => c.statuses.includes(st.status)) || COLUMNS[0];
    out[col.key].push(st);
  }
  return out;
}

export function usd(value, digits = 4) {
  const n = Number(value || 0);
  return `${n.toFixed(n !== 0 && Math.abs(n) < 0.01 ? digits : 2)} $`;
}

export function shortDate(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

export const ROLES = {
  plan: "Plan",
  exec: "Exécution",
  review: "Relecture",
  takeover: "Reprise Claude",
  assemble: "Assemblage",
};

export const MEDIA_KINDS = ["image", "video", "audio", "music"];
export const isComfy = (model) => Boolean(model?.name?.startsWith("comfy:"));
export const isMediaKind = (kind) => MEDIA_KINDS.includes(kind);

export function fileSize(bytes) {
  const n = Number(bytes || 0);
  if (n < 1024) return `${n} o`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} Ko`;
  return `${(n / 1024 ** 2).toFixed(1)} Mo`;
}

export const isImage = (path) => /\.(png|jpe?g|webp|gif)$/i.test(path);
export const isVideo = (path) => /\.(mp4|webm|mov)$/i.test(path);
export const isAudio = (path) => /\.(mp3|wav|flac|ogg|opus)$/i.test(path);

export function duration(ms) {
  const n = Number(ms || 0);
  return n < 1000 ? `${n} ms` : `${(n / 1000).toFixed(1)} s`;
}

export function percent(rate) {
  return rate == null ? "—" : `${Math.round(rate * 100)} %`;
}

/** Déplace l'élément d'index i de `delta` positions (renvoie un nouveau tableau). */
export function move(list, i, delta) {
  const j = i + delta;
  if (j < 0 || j >= list.length) return [...list];
  const out = [...list];
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}
