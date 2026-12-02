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
          <SubTaskCard :st="st" :models="models" editable @updated="onUpdated" />
        </div>
      </div>
    </template>

    <!-- Exécution : kanban -->
    <template v-else>
      <div v-if="mission.status === 'failed' && !mission.subtasks.length" class="mb-3">
        <button class="btn btn-outline-primary btn-sm" :disabled="busy" @click="replan">Redemander un plan</button>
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
import api, { errorMessage } from "../api";
import { COLUMNS, groupByColumn, shortDate, usd } from "../format";
import { applyEvent, connectMission } from "../ws";
import StatusBadge from "../components/StatusBadge.vue";
import SubTaskCard from "../components/SubTaskCard.vue";

const props = defineProps({ id: { type: String, required: true } });
const mission = ref(null);
const models = ref([]);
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

async function load() {
  try {
    mission.value = (await api.mission(props.id)).data;
    loadError.value = "";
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
  models.value = (await api.models().catch(() => ({ data: [] }))).data;
  await load();
  socket = connectMission(props.id, {
    onStatus: (s) => {
      live.value = s === "open";
      if (s === "open") load(); // resynchronisation après (re)connexion
    },
    onMessage: (msg) => {
      if (applyEvent(mission.value, msg)) load();
    },
  });
});
onUnmounted(() => socket?.close());
</script>
