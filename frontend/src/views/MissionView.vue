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
          {{ usd(mission.spent_usd) }} / {{ usd(mission.budget_usd, 2) }}
          <span class="d-block">dont Claude {{ usd(mission.claude_cost) }}</span>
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
      <div class="kanban">
        <section v-for="col in COLUMNS" :key="col.key" class="kanban-col">
          <h2>{{ col.label }} <span class="text-body-tertiary">{{ columns[col.key].length }}</span></h2>
          <SubTaskCard v-for="st in columns[col.key]" :key="st.id" :st="st" />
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
