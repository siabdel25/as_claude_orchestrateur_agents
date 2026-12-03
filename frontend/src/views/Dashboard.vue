<template>
  <div class="row g-4">
    <div class="col-lg-7">
      <div class="card mb-4">
        <div class="card-body">
          <h1 class="h5 mb-3">Nouvelle mission</h1>
          <form @submit.prevent="create">
            <div v-if="templates.length" class="mb-2">
              <label class="form-label small text-secondary mb-0" for="template">Modèle de mission</label>
              <select id="template" v-model="template" class="form-select form-select-sm" @change="applyTemplate">
                <option value="">Demande libre</option>
                <option v-for="t in templates" :key="t.slug" :value="t.slug">{{ t.name }}</option>
              </select>
              <div v-if="currentTemplate" class="small text-secondary mt-1">
                {{ currentTemplate.description }}
                <span v-if="currentTemplate.inputs"> · À joindre : {{ currentTemplate.inputs }}</span>
              </div>
            </div>
            <textarea
              v-model="prompt"
              class="form-control mb-3"
              rows="5"
              placeholder="Décrivez ce que vous voulez obtenir. Claude proposera un plan à valider."
            ></textarea>
            <div class="row g-2 mb-3">
              <div class="col-sm-4">
                <label class="form-label small text-secondary mb-0" for="client">Client</label>
                <select id="client" v-model="client" class="form-select form-select-sm">
                  <option v-for="c in clients" :key="c.slug" :value="c.slug">{{ c.name }}</option>
                  <option value="__new__">+ Nouveau client…</option>
                </select>
                <input v-if="client === '__new__'" v-model.trim="newClient" class="form-control form-control-sm mt-1"
                       placeholder="Nom du client" aria-label="Nom du nouveau client" />
              </div>
              <div class="col-sm-4">
                <label class="form-label small text-secondary mb-0" for="domain">Domaine</label>
                <select id="domain" v-model="domain" class="form-select form-select-sm">
                  <option value="">Général</option>
                  <option v-for="d in domains.filter((x) => x.active)" :key="d.slug" :value="d.slug">
                    {{ d.name }}{{ d.cloud_allowed ? "" : " · données locales" }}
                  </option>
                </select>
              </div>
              <div class="col-sm-4">
                <label class="form-label small text-secondary mb-0" for="files">Fichiers joints</label>
                <input id="files" ref="fileInput" type="file" multiple class="form-control form-control-sm" @change="pickFiles" />
              </div>
              <div v-if="files.length" class="col-12 small text-secondary">
                {{ files.length }} fichier(s) : {{ files.map((f) => f.name).join(", ") }}
              </div>
            </div>
            <div class="d-flex flex-wrap align-items-center gap-2">
              <label class="small text-secondary" for="budget">Budget plafond</label>
              <div class="input-group input-group-sm" style="width: 9rem">
                <input id="budget" v-model.number="budget" type="number" min="0.01" step="0.01" class="form-control" />
                <span class="input-group-text">$</span>
              </div>
              <button class="btn btn-primary ms-auto" :disabled="!prompt.trim() || creating">
                <span v-if="creating" class="spinner-border spinner-border-sm me-1"></span>
                Demander un plan à Claude
              </button>
            </div>
            <div v-if="error" class="alert alert-danger mt-3 mb-0 py-2">{{ error }}</div>
          </form>
        </div>
      </div>

      <ModelStats ref="statsCard" class="mb-4" />

      <h2 class="h6 text-secondary text-uppercase mb-2">Missions</h2>
      <div v-if="!missions.length" class="text-secondary small">Aucune mission pour l'instant.</div>
      <div class="list-group">
        <router-link
          v-for="m in missions"
          :key="m.id"
          :to="`/missions/${m.id}`"
          class="list-group-item list-group-item-action d-flex align-items-center gap-3"
        >
          <span class="text-secondary small" style="width: 2.5rem">#{{ m.id }}</span>
          <span class="flex-grow-1 text-truncate">{{ m.prompt }}</span>
          <span v-if="m.domain_name" class="badge text-bg-light border d-none d-md-inline">{{ m.domain_name }}</span>
          <span class="small text-secondary d-none d-md-inline">{{ shortDate(m.created_at) }}</span>
          <span class="small text-secondary">{{ usd(m.spent_usd) }}</span>
          <StatusBadge :status="m.status" kind="mission" />
        </router-link>
      </div>
    </div>

    <div class="col-lg-5">
      <div class="card mb-4">
        <div class="card-body">
          <div class="d-flex justify-content-between align-items-center mb-2">
            <h2 class="h6 mb-0">GPU · RTX 3060</h2>
            <span v-if="gpu" class="small" :class="gpu.ollama === 'ok' ? 'text-success' : 'text-danger'">
              Ollama {{ gpu.ollama === "ok" ? "joignable" : "injoignable" }}
            </span>
          </div>
          <template v-if="gpu">
            <div class="progress mb-1" role="progressbar" :aria-valuenow="vramPct" aria-valuemin="0" aria-valuemax="100">
              <div class="progress-bar" :class="vramPct > 85 ? 'bg-danger' : 'bg-success'" :style="{ width: vramPct + '%' }"></div>
            </div>
            <div class="small text-secondary mb-2">
              {{ (gpu.vram_used_mb / 1024).toFixed(1) }} / {{ (gpu.vram_total_mb / 1024).toFixed(0) }} Go de VRAM (modèles Ollama)
            </div>
            <div v-if="!gpu.loaded?.length" class="small text-secondary">Aucun modèle chargé.</div>
            <div v-for="m in gpu.loaded" :key="m.name" class="d-flex justify-content-between small">
              <span>{{ m.name }}</span><span class="text-secondary">{{ (m.vram_mb / 1024).toFixed(1) }} Go</span>
            </div>
            <div v-if="gpu.comfy" class="d-flex justify-content-between small mt-2 pt-2 border-top">
              <span>ComfyUI</span>
              <span v-if="gpu.comfy.status === 'ok'" class="text-success">
                joignable · {{ ((gpu.comfy.vram_total_mb - gpu.comfy.vram_free_mb) / 1024).toFixed(1) }} Go utilisés sur la carte
              </span>
              <span v-else-if="gpu.comfy.status === 'unreachable'" class="text-danger">injoignable</span>
              <span v-else class="text-secondary">désactivé</span>
            </div>
          </template>
        </div>
      </div>

      <div class="card mb-4">
        <div class="card-body">
          <h2 class="h6">Dépenses des missions du jour</h2>
          <div class="display-6 mb-2">{{ usd(spent.total, 4) }}</div>
          <div v-for="b in BASKETS" :key="b.key" class="d-flex justify-content-between align-items-center small mb-1">
            <BasketTag :basket="b.key" />
            <span>{{ usd(spent[b.key], 4) }}</span>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-body">
          <h2 class="h6">En cours</h2>
          <div v-if="!active.length" class="small text-secondary">Rien en cours.</div>
          <router-link v-for="m in active" :key="m.id" :to="`/missions/${m.id}`" class="d-block text-decoration-none mb-2">
            <div class="d-flex justify-content-between small">
              <span class="text-truncate me-2">#{{ m.id }} {{ m.prompt }}</span>
              <StatusBadge :status="m.status" kind="mission" />
            </div>
            <div class="progress mt-1" style="height: 4px">
              <div class="progress-bar" :style="{ width: (m.subtasks ? (100 * m.done) / m.subtasks : 0) + '%' }"></div>
            </div>
          </router-link>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import api, { errorMessage } from "../api";
import { BASKETS, shortDate, usd } from "../format";
import BasketTag from "../components/BasketTag.vue";
import ModelStats from "../components/ModelStats.vue";
import StatusBadge from "../components/StatusBadge.vue";

const router = useRouter();
const prompt = ref("");
const budget = ref(1);
const creating = ref(false);
const error = ref("");
const missions = ref([]);
const gpu = ref(null);
const spent = ref({});
const active = ref([]);
const statsCard = ref(null);
const clients = ref([]);
const domains = ref([]);
const client = ref("default");
const newClient = ref("");
const domain = ref("");
const template = ref("");
const files = ref([]);
const fileInput = ref(null);

const templates = computed(() => domains.value.find((d) => d.slug === domain.value)?.templates || []);
const currentTemplate = computed(() => templates.value.find((t) => t.slug === template.value));

function applyTemplate() {
  if (currentTemplate.value) prompt.value = currentTemplate.value.prompt;
}
watch(domain, () => {
  template.value = ""; // les modèles dépendent du domaine
});

function pickFiles(e) {
  files.value = [...(e.target.files || [])];
}

async function loadChoices() {
  try {
    const [c, d] = await Promise.all([api.clients(), api.domains()]);
    clients.value = c.data;
    domains.value = d.data;
    if (!clients.value.some((x) => x.slug === client.value) && clients.value.length) client.value = clients.value[0].slug;
  } catch {
    /* listes facultatives : le formulaire reste utilisable */
  }
}
let timer;

const vramPct = computed(() =>
  gpu.value ? Math.min(100, Math.round((100 * gpu.value.vram_used_mb) / gpu.value.vram_total_mb)) : 0,
);

async function refresh() {
  try {
    const [m, d] = await Promise.all([api.missions(), api.dashboard()]);
    missions.value = m.data;
    gpu.value = d.data.gpu;
    spent.value = d.data.spent_today;
    active.value = d.data.active;
    statsCard.value?.load();
  } catch (e) {
    error.value = errorMessage(e);
  }
}

async function create() {
  creating.value = true;
  error.value = "";
  try {
    let clientSlug = client.value;
    if (clientSlug === "__new__") {
      if (!newClient.value) throw new Error("Nom du nouveau client manquant");
      clientSlug = (await api.createClient(newClient.value)).data.slug;
    }
    const payload = { prompt: prompt.value.trim(), budget_usd: budget.value, client: clientSlug || null };
    if (domain.value) payload.domain = domain.value;
    const { data } = await api.createMission(payload, files.value);
    router.push(`/missions/${data.id}`);
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    creating.value = false;
  }
}

onMounted(() => {
  loadChoices();
  refresh();
  timer = setInterval(refresh, 10000);
});
onUnmounted(() => clearInterval(timer));
</script>
