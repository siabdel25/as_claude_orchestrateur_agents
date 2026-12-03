<template>
  <div class="row g-4">
    <div class="col-lg-4">
      <div class="d-flex align-items-center mb-2">
        <h1 class="h5 mb-0 me-auto">Domaines métier</h1>
        <button class="btn btn-sm btn-primary" @click="edit(null)">+ Nouveau domaine</button>
      </div>
      <p class="small text-secondary">
        Le domaine d'une mission fixe sa boîte à outils : ses agents, ses modèles préférés (dans l'ordre) et ses règles,
        qui priment sur les réglages globaux.
      </p>
      <div v-if="loadError" class="alert alert-danger py-2">{{ loadError }}</div>
      <div class="list-group">
        <button v-for="d in domains" :key="d.id" type="button" class="list-group-item list-group-item-action"
                :class="{ active: draft && draft.id === d.id, 'opacity-50': !d.active }" @click="edit(d)">
          <div class="d-flex justify-content-between align-items-center">
            <strong>{{ d.name }}</strong>
            <span v-if="!d.cloud_allowed" class="badge text-bg-light border">données locales</span>
          </div>
          <div class="small text-truncate">{{ d.preferred_models.map((m) => m.name).join(" → ") || "modèles globaux" }}</div>
        </button>
      </div>
    </div>

    <div class="col-lg-8">
      <div v-if="!draft" class="text-secondary">Choisissez un domaine ou créez-en un.</div>
      <form v-else class="card" @submit.prevent="save">
        <div class="card-body">
          <div class="row g-3">
            <div class="col-md-4">
              <label class="form-label small" for="dom-slug">Identifiant</label>
              <input id="dom-slug" v-model.trim="draft.slug" class="form-control form-control-sm" required pattern="[a-z0-9_-]+" />
            </div>
            <div class="col-md-8">
              <label class="form-label small" for="dom-name">Nom</label>
              <input id="dom-name" v-model="draft.name" class="form-control form-control-sm" required />
            </div>
            <div class="col-12">
              <label class="form-label small" for="dom-desc">Description (lue par Claude au plan)</label>
              <textarea id="dom-desc" v-model="draft.description" class="form-control form-control-sm" rows="2"></textarea>
            </div>
            <div class="col-12 d-flex flex-wrap gap-4">
              <div class="form-check form-switch">
                <input id="dom-local" v-model="localOnly" class="form-check-input" type="checkbox" />
                <label class="form-check-label small" for="dom-local">Données locales uniquement (jamais OpenRouter ; Claude relit)</label>
              </div>
              <div class="form-check form-switch">
                <input id="dom-active" v-model="draft.active" class="form-check-input" type="checkbox" />
                <label class="form-check-label small" for="dom-active">Actif</label>
              </div>
            </div>

            <div class="col-md-6">
              <h2 class="h6">Règles (type → panier)</h2>
              <div v-for="(r, i) in rules" :key="i" class="input-group input-group-sm mb-1">
                <input v-model.trim="r.kind" class="form-control" placeholder="type" :aria-label="`Type ${i + 1}`" />
                <select v-model="r.basket" class="form-select" :aria-label="`Panier ${i + 1}`">
                  <option v-for="b in BASKETS" :key="b.key" :value="b.key">{{ b.label }}</option>
                </select>
                <button type="button" class="btn btn-outline-danger" title="Retirer" @click="rules.splice(i, 1)">✕</button>
              </div>
              <button type="button" class="btn btn-sm btn-link p-0" @click="rules.push({ kind: '', basket: 'local' })">+ règle</button>

              <h2 class="h6 mt-3">Modèles de mission</h2>
              <p v-if="!(draft.templates || []).length" class="small text-secondary mb-1">
                Aucun. Ils se définissent dans le fichier YAML du domaine (clé <code>templates</code>).
              </p>
              <ul v-else class="small mb-1 ps-3">
                <li v-for="t in draft.templates" :key="t.slug">
                  <strong>{{ t.name }}</strong><span v-if="t.description" class="text-secondary"> — {{ t.description }}</span>
                </li>
              </ul>

              <h2 class="h6 mt-3">Agents du domaine</h2>
              <p class="small text-secondary mb-1">Aucun coché : tous les agents sont utilisables.</p>
              <div v-for="a in agents" :key="a.id" class="form-check">
                <input :id="`dom-agent-${a.id}`" v-model="draft.agents" :value="a.id" class="form-check-input" type="checkbox" />
                <label class="form-check-label small" :for="`dom-agent-${a.id}`">
                  {{ a.slug }} <span class="text-secondary">({{ a.kinds.join(", ") }})</span>
                </label>
              </div>
            </div>

            <div class="col-md-6">
              <h2 class="h6">Modèles et outils préférés (ordre)</h2>
              <p class="small text-secondary mb-1">Dans chaque panier, ils remplacent le choix global, dans cet ordre.</p>
              <ol class="list-group list-group-numbered mb-2">
                <li v-for="(id, i) in draft.preferred" :key="id" class="list-group-item d-flex align-items-center gap-2 py-1">
                  <BasketTag :basket="modelById(id)?.basket" />
                  <span class="small me-auto text-truncate">{{ modelById(id)?.name || id }}</span>
                  <button type="button" class="btn btn-sm btn-link p-0" :disabled="i === 0" title="Monter"
                          @click="draft.preferred = move(draft.preferred, i, -1)">↑</button>
                  <button type="button" class="btn btn-sm btn-link p-0" :disabled="i === draft.preferred.length - 1" title="Descendre"
                          @click="draft.preferred = move(draft.preferred, i, 1)">↓</button>
                  <button type="button" class="btn btn-sm btn-link text-danger p-0" title="Retirer"
                          @click="draft.preferred.splice(i, 1)">✕</button>
                </li>
              </ol>
              <select class="form-select form-select-sm" aria-label="Ajouter un modèle préféré" @change="addPreferred">
                <option value="">+ ajouter un modèle ou un outil…</option>
                <option v-for="m in available" :key="m.id" :value="m.id">{{ m.basket }} · {{ m.name }}</option>
              </select>
            </div>

            <div class="col-12 d-flex align-items-center gap-2">
              <span v-if="draft.source" class="small text-secondary me-auto text-truncate" :title="draft.source">
                Importé de {{ draft.source }}
              </span>
              <span v-else class="me-auto"></span>
              <button v-if="draft.id" type="button" class="btn btn-sm btn-outline-danger" @click="remove">Retirer</button>
              <button class="btn btn-sm btn-primary" :disabled="saving">Enregistrer</button>
            </div>
          </div>
          <div v-if="saved" class="text-success small mt-2">Enregistré.</div>
          <div v-if="error" class="alert alert-danger py-2 mt-2 mb-0">{{ error }}</div>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from "vue";
import api, { errorMessage } from "../api";
import { BASKETS, move } from "../format";
import BasketTag from "../components/BasketTag.vue";

const domains = ref([]);
const agents = ref([]);
const models = ref([]);
const draft = ref(null);
const rules = ref([]);
const localOnly = ref(false);
const saving = ref(false);
const saved = ref(false);
const error = ref("");
const loadError = ref("");

const modelById = (id) => models.value.find((m) => m.id === id);
const available = computed(() => models.value.filter((m) => m.active && !(draft.value?.preferred || []).includes(m.id)));

async function load() {
  try {
    const [d, a, m] = await Promise.all([api.domains(), api.agents(), api.models()]);
    domains.value = d.data;
    agents.value = a.data;
    models.value = m.data;
  } catch (e) {
    loadError.value = errorMessage(e);
  }
}

function edit(d) {
  error.value = "";
  saved.value = false;
  draft.value = d
    ? { ...d, agents: [...d.agents], preferred: d.preferred_models.map((m) => m.id) }
    : { slug: "", name: "", description: "", agents: [], preferred: [], rules: {}, cloud_allowed: true, active: true };
  rules.value = Object.entries(draft.value.rules || {}).map(([kind, basket]) => ({ kind, basket }));
  localOnly.value = !draft.value.cloud_allowed;
}

function addPreferred(e) {
  const id = Number(e.target.value);
  e.target.value = "";
  if (id && !draft.value.preferred.includes(id)) draft.value.preferred.push(id);
}

async function save() {
  saving.value = true;
  error.value = "";
  saved.value = false;
  try {
    const { id, slug, name, description, agents: agentIds, preferred, active } = draft.value;
    const payload = {
      id, slug, name, description, active, preferred, agents: agentIds, cloud_allowed: !localOnly.value,
      rules: Object.fromEntries(rules.value.filter((r) => r.kind).map((r) => [r.kind, r.basket])),
    };
    const { data } = await api.saveDomain(payload);
    await load();
    edit(domains.value.find((d) => d.id === data.id) || data);
    saved.value = true;
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    saving.value = false;
  }
}

async function remove() {
  if (!confirm(`Retirer le domaine ${draft.value.name} ?`)) return;
  try {
    await api.removeDomain(draft.value.id);
    draft.value = null;
    await load();
  } catch (e) {
    error.value = errorMessage(e);
  }
}

onMounted(load);
</script>
