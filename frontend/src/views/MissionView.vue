<template>
  <div v-if="loadError" class="alert alert-danger">{{ loadError }}</div>
  <div v-else-if="!mission" class="text-secondary">Chargement…</div>
  <div v-else>
    <!-- En-tête -->
    <div class="d-flex flex-wrap align-items-start gap-3 mb-3">
      <div class="flex-grow-1" style="min-width: 0">
        <div class="d-flex align-items-center gap-2 mb-1">
          <router-link to="/" class="small text-decoration-none">← Missions</router-link>
          <span class="small text-secondary">#{{ mission.id }} · {{ shortDate(mission.created_at) }}</span>
          <span class="small text-secondary ms-2" :title="live ? 'Flux temps réel connecté' : 'Reconnexion…'">
            <span class="live-dot" :class="live ? 'live-on' : 'live-off'"></span>{{ live ? "en direct" : "hors ligne" }}
          </span>
        </div>
        <h1 class="h5 mb-0" style="white-space: pre-wrap">{{ mission.prompt }}</h1>
        <div class="small text-secondary mt-1">
          Client : {{ mission.client_name || "—" }} · Domaine : {{ mission.domain_name || "Général" }}
        </div>
      </div>
      <div class="text-end">
        <StatusBadge :status="mission.status" kind="mission" class="fs-6" />
        <div class="small text-secondary mt-1">
          {{ usd(mission.spent_usd) }} /
          <template v-if="!editingBudget">
            {{ usd(mission.budget_usd, 2) }}
            <button class="btn btn-link btn-sm p-0 align-baseline" title="Modifier le budget" @click="startBudget">modifier</button>
          </template>
          <form v-else class="d-inline-flex gap-1 align-items-center" @submit.prevent="saveBudget">
            <input v-model="budgetDraft" type="number" min="0.01" step="0.01" class="form-control form-control-sm" style="width: 6rem"
                   aria-label="Budget en dollars" />
            <button class="btn btn-sm btn-primary py-0">OK</button>
            <button type="button" class="btn btn-sm btn-link py-0" @click="editingBudget = false">Annuler</button>
          </form>
          <span class="d-block">dont Claude (plan, relectures) {{ usd(mission.claude_cost) }}</span>
          <router-link :to="`/journal?mission=${mission.id}`" class="d-block">Journal de la mission</router-link>
        </div>
      </div>
    </div>

    <div class="progress mb-3" style="height: 6px" :title="`Budget consommé : ${budgetPct} %`">
      <div class="progress-bar" :class="budgetPct > 90 ? 'bg-danger' : 'bg-success'" :style="{ width: budgetPct + '%' }"></div>
    </div>

    <div v-if="mission.error" class="alert alert-danger py-2">{{ mission.error }}</div>
    <div v-if="actionError" class="alert alert-danger py-2">{{ actionError }}</div>

    <!-- Fichiers de la mission -->
    <div v-if="files.length || canUpload" class="card mb-3">
      <div class="card-header bg-white d-flex flex-wrap align-items-center gap-2">
        <strong class="me-auto">Fichiers de la mission</strong>
        <a v-if="byArea.output.length" :href="zipUrl(mission.id)" class="btn btn-sm btn-outline-success">Livrables (.zip)</a>
        <label v-if="canUpload" class="btn btn-sm btn-outline-secondary mb-0">
          Ajouter des fichiers<input type="file" multiple class="d-none" @change="upload" />
        </label>
      </div>
      <div class="card-body">
        <div v-if="uploadNote" class="alert alert-info py-1 small">{{ uploadNote }}</div>
        <div v-for="area in AREAS" :key="area.key" v-show="byArea[area.key].length" class="mb-2">
          <div class="small text-uppercase text-secondary mb-1">{{ area.label }}</div>
          <div class="d-flex flex-wrap gap-3">
            <div v-for="f in byArea[area.key]" :key="f.path" class="small text-center"
                 :style="{ width: isVideo(f.path) ? '20rem' : isAudio(f.path) ? '18rem' : '10rem' }">
              <a v-if="isImage(f.path)" :href="fileUrl(mission.id, f.path, true)" target="_blank" rel="noopener">
                <img :src="fileUrl(mission.id, f.path, true)" :alt="f.path" class="img-thumbnail mb-1"
                     style="max-height: 8rem; object-fit: contain" />
              </a>
              <video v-else-if="isVideo(f.path)" :src="fileUrl(mission.id, f.path, true)" controls preload="metadata"
                     class="w-100 rounded mb-1" :aria-label="f.path"></video>
              <audio v-else-if="isAudio(f.path)" :src="fileUrl(mission.id, f.path, true)" controls preload="metadata"
                     class="w-100 mb-1" :aria-label="f.path"></audio>
              <a v-else :href="fileUrl(mission.id, f.path, true)" target="_blank" rel="noopener"
                 class="d-block border rounded py-3 mb-1 text-decoration-none text-secondary">{{ ext(f.path) }}</a>
              <div class="text-truncate" :title="f.path">{{ f.path.split("/").slice(1).join("/") }}</div>
              <a :href="fileUrl(mission.id, f.path)" class="text-secondary">Télécharger · {{ fileSize(f.size) }}</a>
            </div>
          </div>
        </div>
        <div v-if="!files.length" class="small text-secondary">Aucun fichier. Ajoutez des PDF, images ou textes à traiter.</div>
      </div>
    </div>

    <!-- Planification en cours -->
    <div v-if="mission.status === 'planning' || mission.status === 'draft'" class="card">
      <div class="card-body d-flex align-items-center gap-3">
        <div class="spinner-border text-primary"></div>
        <div>Claude prépare le plan…</div>
      </div>
    </div>

    <!-- Plan à valider -->
    <template v-else-if="mission.status === 'planned'">
      <div class="d-flex flex-wrap align-items-center gap-2 mb-3">
        <div class="me-auto small text-secondary">
          {{ mission.subtasks.length }} sous-tâche(s). Modifiez le plan si besoin, puis validez.
        </div>
        <button class="btn btn-outline-secondary btn-sm" :disabled="busy" @click="replan">Redemander un plan</button>
        <button class="btn btn-success" :disabled="busy" @click="run">
          <span v-if="busy" class="spinner-border spinner-border-sm me-1"></span>Valider et exécuter
        </button>
      </div>
      <div class="row g-3">
        <div v-for="st in mission.subtasks" :key="st.id" class="col-md-6 col-xl-4">
          <SubTaskCard :st="st" :models="models" :agents="agents" editable @updated="onUpdated" />
        </div>
      </div>
    </template>

    <!-- Exécution : kanban -->
    <template v-else>
      <div v-if="mission.status === 'assembling'" class="alert alert-info py-2 d-flex align-items-center gap-2">
        <span class="spinner-border spinner-border-sm"></span> Claude assemble le livrable final…
      </div>
      <div v-if="mission.result" class="card mb-3 border-success">
        <div class="card-header bg-white d-flex align-items-center">
          <strong class="me-auto">Livrable final</strong>
          <button class="btn btn-sm btn-outline-secondary" @click="copyResult">{{ copied ? "Copié" : "Copier" }}</button>
        </div>
        <div class="card-body"><pre class="result-pre mb-0" style="max-height: 32rem">{{ mission.result }}</pre></div>
      </div>
      <div v-if="retryableCount" class="alert alert-light border d-flex flex-wrap align-items-center gap-2 py-2">
        <span class="me-auto small">
          {{ retryableCount }} sous-tâche(s) en échec ou bloquée(s)<span v-if="blockedCount"> dont {{ blockedCount }} par le budget
          — augmentez-le avant de relancer</span>.
        </span>
        <button class="btn btn-sm btn-primary" :disabled="busy" @click="retryAll">Relancer les échecs</button>
      </div>
      <div class="kanban">
        <section v-for="col in COLUMNS" :key="col.key" class="kanban-col">
          <h2>{{ col.label }} <span class="text-body-tertiary">{{ columns[col.key].length }}</span></h2>
          <SubTaskCard v-for="st in columns[col.key]" :key="st.id" :st="st" @retried="load" />
        </section>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from "vue";
import api, { errorMessage, fileUrl, zipUrl } from "../api";
import { COLUMNS, fileSize, groupByColumn, isAudio, isImage, isVideo, shortDate, usd } from "../format";
import { applyEvent, connectMission } from "../ws";
import StatusBadge from "../components/StatusBadge.vue";
import SubTaskCard from "../components/SubTaskCard.vue";

const props = defineProps({ id: { type: String, required: true } });
const mission = ref(null);
const models = ref([]);
const agents = ref([]);
const files = ref([]);
const copied = ref(false);
const uploadNote = ref("");
const AREAS = [
  { key: "input", label: "Entrées" },
  { key: "work", label: "Travail des sous-tâches" },
  { key: "output", label: "Livrables validés" },
];
const byArea = computed(() => {
  const out = { input: [], work: [], output: [] };
  for (const f of files.value) (out[f.area] || out.work).push(f);
  return out;
});
const canUpload = computed(() => ["draft", "planned", "failed"].includes(mission.value?.status) && !mission.value?.subtasks?.some(
  (s) => s.status !== "pending",
));
const ext = (path) => (path.split(".").pop() || "?").toUpperCase();

async function upload(e) {
  const picked = [...(e.target.files || [])];
  e.target.value = "";
  if (!picked.length) return;
  actionError.value = "";
  try {
    await api.uploadFiles(props.id, picked);
    uploadNote.value = `${picked.length} fichier(s) ajouté(s). Redemandez un plan pour que Claude en tienne compte.`;
    await loadFiles();
  } catch (err) {
    actionError.value = errorMessage(err);
  }
}
const live = ref(false);
const busy = ref(false);
const loadError = ref("");
const actionError = ref("");
let socket = null;

const columns = computed(() => groupByColumn(mission.value?.subtasks));
const RETRYABLE = ["failed", "budget_blocked", "rejected"];
const retryableCount = computed(() => (mission.value?.subtasks || []).filter((s) => RETRYABLE.includes(s.status)).length);
const blockedCount = computed(() => (mission.value?.subtasks || []).filter((s) => s.status === "budget_blocked").length);
const editingBudget = ref(false);
const budgetDraft = ref("");
const budgetPct = computed(() => {
  const m = mission.value;
  if (!m || !Number(m.budget_usd)) return 0;
  return Math.min(100, Math.round((100 * Number(m.spent_usd)) / Number(m.budget_usd)));
});

async function loadFiles() {
  try {
    files.value = (await api.missionFiles(props.id)).data;
  } catch {
    files.value = [];
  }
}

async function copyResult() {
  try {
    await navigator.clipboard.writeText(mission.value.result);
    copied.value = true;
    setTimeout(() => (copied.value = false), 2000);
  } catch {
    copied.value = false;
  }
}

async function load() {
  try {
    mission.value = (await api.mission(props.id)).data;
    loadError.value = "";
    loadFiles();
  } catch (e) {
    loadError.value = e?.response?.status === 404 ? "Mission introuvable." : errorMessage(e);
  }
}

function onUpdated(data) {
  const i = mission.value.subtasks.findIndex((s) => s.id === data.id);
  if (i >= 0) mission.value.subtasks[i] = data;
}

async function action(fn) {
  busy.value = true;
  actionError.value = "";
  try {
    await fn(props.id);
    await load();
  } catch (e) {
    actionError.value = errorMessage(e);
  } finally {
    busy.value = false;
  }
}
const run = () => action(api.runMission);
const retryAll = () => action(api.retryFailed);

function startBudget() {
  budgetDraft.value = mission.value.budget_usd;
  editingBudget.value = true;
}

async function saveBudget() {
  actionError.value = "";
  try {
    await api.updateMission(props.id, { budget_usd: budgetDraft.value });
    editingBudget.value = false;
    await load();
  } catch (e) {
    actionError.value = errorMessage(e);
  }
}
const replan = () => action(api.replanMission);

onMounted(async () => {
  const [m, a] = await Promise.all([api.models().catch(() => ({ data: [] })), api.agents().catch(() => ({ data: [] }))]);
  models.value = m.data;
  agents.value = a.data;
  await load();
  socket = connectMission(props.id, {
    onStatus: (s) => {
      live.value = s === "open";
      if (s === "open") load(); // resynchronisation après (re)connexion
    },
    onMessage: (msg) => {
      if (applyEvent(mission.value, msg)) load();
      if (msg.event === "subtask" && msg.subtask?.status === "done") loadFiles();
      // Livrable assemblé : le résumé WebSocket ne le contient pas, on recharge la mission.
      if (msg.event === "mission" && msg.mission?.status === "done" && !mission.value.result) load();
    },
  });
});
onUnmounted(() => socket?.close());
</script>
