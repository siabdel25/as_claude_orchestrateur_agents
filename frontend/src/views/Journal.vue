<template>
  <div>
    <div class="d-flex flex-wrap align-items-center gap-2 mb-3">
      <h1 class="h5 mb-0 me-auto">Journal des appels</h1>
      <a class="btn btn-sm btn-outline-secondary" :href="exportUrl('csv', activeFilters)">Exporter CSV</a>
      <a class="btn btn-sm btn-outline-secondary" :href="exportUrl('jsonl', activeFilters)">Exporter JSONL</a>
    </div>

    <form class="row g-2 mb-3" @submit.prevent="search">
      <div class="col-6 col-md-2">
        <input v-model.trim="filters.mission" type="number" min="1" class="form-control form-control-sm" placeholder="Mission n°" />
      </div>
      <div class="col-6 col-md-2">
        <select v-model="filters.role" class="form-select form-select-sm">
          <option value="">Tous les rôles</option>
          <option v-for="(label, key) in ROLES" :key="key" :value="key">{{ label }}</option>
        </select>
      </div>
      <div class="col-6 col-md-2">
        <select v-model="filters.basket" class="form-select form-select-sm">
          <option value="">Tous les paniers</option>
          <option v-for="b in BASKETS" :key="b.key" :value="b.key">{{ b.label }}</option>
        </select>
      </div>
      <div class="col-6 col-md-2">
        <select v-model="filters.ok" class="form-select form-select-sm">
          <option value="">Succès et échecs</option>
          <option value="true">Succès</option>
          <option value="false">Échecs</option>
        </select>
      </div>
      <div class="col-8 col-md-3">
        <input v-model.trim="filters.q" class="form-control form-control-sm" placeholder="Modèle ou texte du prompt" />
      </div>
      <div class="col-4 col-md-1 d-grid">
        <button class="btn btn-sm btn-primary">Filtrer</button>
      </div>
    </form>

    <div v-if="error" class="alert alert-danger py-2">{{ error }}</div>
    <div class="table-responsive bg-white border rounded">
      <table class="table table-sm table-hover align-middle mb-0 small">
        <thead class="table-light">
          <tr>
            <th>Date</th><th>Mission</th><th>Rôle</th><th>Modèle</th><th class="text-end">Jetons</th>
            <th class="text-end">Coût</th><th class="text-end">Durée</th><th>Résultat</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="c in calls" :key="c.id">
            <tr role="button" :class="{ 'table-active': openId === c.id }" @click="toggle(c)">
              <td class="text-nowrap">{{ shortDate(c.created_at) }}</td>
              <td class="text-nowrap">
                <router-link :to="`/missions/${c.mission}`" @click.stop>#{{ c.mission }}</router-link>
                <span v-if="c.subtask_ref" class="text-secondary"> · {{ c.subtask_ref }}</span>
              </td>
              <td>{{ ROLES[c.role] || c.role }}</td>
              <td class="text-truncate" style="max-width: 16rem"><BasketTag :basket="c.basket" /> {{ c.model_name }}</td>
              <td class="text-end text-nowrap">{{ c.tokens_in }} / {{ c.tokens_out }}</td>
              <td class="text-end text-nowrap">{{ usd(c.cost_usd) }}</td>
              <td class="text-end text-nowrap">{{ duration(c.duration_ms) }}</td>
              <td>
                <span v-if="!c.ok" class="badge text-bg-danger">échec</span>
                <span v-else-if="c.verdict" class="badge text-bg-light border">{{ c.verdict }}</span>
                <span v-else class="badge text-bg-success">ok</span>
              </td>
            </tr>
            <tr v-if="openId === c.id">
              <td colspan="8" class="bg-body-tertiary">
                <div v-if="!detail" class="text-secondary">Chargement…</div>
                <div v-else class="row g-2">
                  <div v-if="detail.reviewed_model_name" class="col-12 text-secondary">Travail relu : {{ detail.reviewed_model_name }}</div>
                  <div v-if="detail.error" class="col-12"><div class="alert alert-danger py-1 px-2 mb-0">{{ detail.error }}</div></div>
                  <div v-if="detail.system" class="col-12">
                    <strong>Système</strong><pre class="result-pre mb-0">{{ detail.system }}</pre>
                  </div>
                  <div class="col-md-6"><strong>Prompt</strong><pre class="result-pre mb-0">{{ detail.prompt }}</pre></div>
                  <div class="col-md-6"><strong>Réponse</strong><pre class="result-pre mb-0">{{ detail.response || "—" }}</pre></div>
                </div>
              </td>
            </tr>
          </template>
          <tr v-if="!calls.length && !loading"><td colspan="8" class="text-center text-secondary py-4">Aucun appel.</td></tr>
        </tbody>
      </table>
    </div>

    <div class="d-flex align-items-center gap-2 mt-2 small">
      <span class="text-secondary me-auto">{{ count }} appel(s)</span>
      <button class="btn btn-sm btn-outline-secondary" :disabled="page <= 1 || loading" @click="go(page - 1)">← Précédent</button>
      <span>Page {{ page }} / {{ pages }}</span>
      <button class="btn btn-sm btn-outline-secondary" :disabled="page >= pages || loading" @click="go(page + 1)">Suivant →</button>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import api, { errorMessage, exportUrl } from "../api";
import { BASKETS, ROLES, duration, shortDate, usd } from "../format";
import BasketTag from "../components/BasketTag.vue";

const PAGE_SIZE = 50;
const route = useRoute();
const router = useRouter();
const filters = reactive({ mission: "", role: "", basket: "", ok: "", q: "", ...route.query });
const activeFilters = ref({ ...filters });
const calls = ref([]);
const count = ref(0);
const page = ref(Number(route.query.page) || 1);
const loading = ref(false);
const error = ref("");
const openId = ref(null);
const detail = ref(null);

const pages = computed(() => Math.max(1, Math.ceil(count.value / PAGE_SIZE)));

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const params = { page: page.value, page_size: PAGE_SIZE };
    for (const [k, v] of Object.entries(activeFilters.value)) if (v !== "" && k !== "page") params[k] = v;
    const { data } = await api.calls(params);
    calls.value = data.results;
    count.value = data.count;
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    loading.value = false;
  }
}

function syncUrl() {
  const query = Object.fromEntries(Object.entries(activeFilters.value).filter(([k, v]) => v !== "" && k !== "page"));
  if (page.value > 1) query.page = page.value;
  router.replace({ query });
}

function search() {
  activeFilters.value = { ...filters };
  page.value = 1;
  openId.value = null;
  syncUrl();
  load();
}

function go(p) {
  page.value = p;
  openId.value = null;
  syncUrl();
  load();
}

async function toggle(c) {
  if (openId.value === c.id) {
    openId.value = null;
    return;
  }
  openId.value = c.id;
  detail.value = null;
  try {
    detail.value = (await api.call(c.id)).data;
  } catch (e) {
    error.value = errorMessage(e);
  }
}

onMounted(load);
</script>
