<template>
  <div class="row g-4">
    <div class="col-lg-4">
      <div class="d-flex align-items-center mb-2">
        <h1 class="h5 mb-0 me-auto">Agents</h1>
        <button class="btn btn-sm btn-primary" @click="edit(null)">+ Nouvel agent</button>
      </div>
      <p class="small text-secondary">
        Un agent = un rôle, un prompt système, les types de sous-tâches qu'il couvre et un modèle préféré.
        Import / export au format <code>.claude/agents/*.md</code> : <code>manage.py import_agents</code>.
      </p>
      <div v-if="loadError" class="alert alert-danger py-2">{{ loadError }}</div>
      <div class="list-group">
        <button v-for="a in agents" :key="a.id" type="button"
                class="list-group-item list-group-item-action" :class="{ active: draft && draft.id === a.id, 'opacity-50': !a.active }"
                @click="edit(a)">
          <div class="d-flex justify-content-between">
            <strong>{{ a.slug }}</strong>
            <span class="small">{{ a.kinds.join(", ") || "aucun type" }}</span>
          </div>
          <div class="small text-truncate">{{ a.description }}</div>
        </button>
        <div v-if="!agents.length && !loadError" class="text-secondary small">Aucun agent. Importez les exemples : <code>manage.py import_agents</code>.</div>
      </div>
    </div>

    <div class="col-lg-8">
      <div v-if="!draft" class="text-secondary">Choisissez un agent ou créez-en un.</div>
      <form v-else class="card" @submit.prevent="save">
        <div class="card-body">
          <div class="row g-3">
            <div class="col-md-4">
              <label class="form-label small" for="agent-slug">Identifiant</label>
              <input id="agent-slug" v-model.trim="draft.slug" class="form-control form-control-sm" required pattern="[a-z0-9_-]+" />
            </div>
            <div class="col-md-8">
              <label class="form-label small" for="agent-desc">Description</label>
              <input id="agent-desc" v-model="draft.description" class="form-control form-control-sm" maxlength="255" />
            </div>
            <div class="col-md-6">
              <label class="form-label small" for="agent-kinds">Types de sous-tâches couverts</label>
              <input id="agent-kinds" v-model="kindsText" class="form-control form-control-sm" placeholder="ex. tests, review" />
              <div class="form-text">Séparés par des virgules. Le premier agent actif couvrant un type est choisi au plan.</div>
            </div>
            <div class="col-md-6">
              <label class="form-label small" for="agent-model">Modèle préféré</label>
              <select id="agent-model" v-model="draft.default_model" class="form-select form-select-sm">
                <option :value="null">Aucun (le routeur choisit)</option>
                <option v-for="m in compatibleModels" :key="m.id" :value="m.id">{{ m.basket }} · {{ m.name }}</option>
              </select>
              <div class="form-text">{{ media ? "Types média : workflows ComfyUI uniquement." : "Les modèles cloud sont ignorés pour une sous-tâche sensible." }}</div>
            </div>
            <div class="col-12">
              <label class="form-label small" for="agent-prompt">Prompt système</label>
              <textarea id="agent-prompt" v-model="draft.system_prompt" class="form-control font-monospace small" rows="12" required></textarea>
            </div>
            <div class="col-12 d-flex flex-wrap align-items-center gap-2">
              <div class="form-check form-switch me-auto">
                <input id="agent-active" v-model="draft.active" class="form-check-input" type="checkbox" />
                <label class="form-check-label small" for="agent-active">Actif</label>
              </div>
              <span v-if="draft.source" class="small text-secondary text-truncate" style="max-width: 20rem" :title="draft.source">Importé de {{ draft.source }}</span>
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
import { isComfy, isMediaKind } from "../format";

const agents = ref([]);
const models = ref([]);
const draft = ref(null);
const kindsText = ref("");
const saving = ref(false);
const saved = ref(false);
const error = ref("");
const loadError = ref("");

const kinds = computed(() => kindsText.value.split(",").map((k) => k.trim().toLowerCase()).filter(Boolean));
const media = computed(() => kinds.value.length > 0 && kinds.value.every(isMediaKind));
const compatibleModels = computed(() => models.value.filter((m) => m.active && isComfy(m) === media.value));

async function load() {
  try {
    const [a, m] = await Promise.all([api.agents(), api.models()]);
    agents.value = a.data;
    models.value = m.data;
  } catch (e) {
    loadError.value = errorMessage(e);
  }
}

function edit(a) {
  error.value = "";
  saved.value = false;
  draft.value = a ? { ...a } : { slug: "", description: "", system_prompt: "", kinds: [], default_model: null, active: true };
  kindsText.value = (draft.value.kinds || []).join(", ");
}

async function save() {
  saving.value = true;
  error.value = "";
  saved.value = false;
  try {
    const { id, slug, description, system_prompt, default_model, active } = draft.value;
    const { data } = await api.saveAgent({ id, slug, description, system_prompt, default_model, active, kinds: kinds.value });
    await load();
    edit(data);
    saved.value = true;
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    saving.value = false;
  }
}

async function remove() {
  if (!confirm(`Retirer l'agent ${draft.value.slug} ?`)) return;
  try {
    await api.removeAgent(draft.value.id);
    draft.value = null;
    await load();
  } catch (e) {
    error.value = errorMessage(e);
  }
}

onMounted(load);
</script>
