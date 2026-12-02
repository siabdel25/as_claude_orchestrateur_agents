<template>
  <div>
    <div class="d-flex align-items-baseline gap-3 mb-3">
      <h1 class="h5 mb-0">Paniers de modèles</h1>
      <span class="small text-secondary">
        Le routeur prend le premier modèle actif du panier (priorité la plus basse), puis remonte local → cloud → Claude en cas d'échec.
        Modifications enregistrées dans <code>config/routing.yaml</code>.
      </span>
    </div>
    <div v-if="error" class="alert alert-danger py-2">{{ error }}</div>

    <div class="row g-3">
      <div v-for="b in BASKETS" :key="b.key" class="col-md-6 col-xl-3">
        <div class="card h-100" :class="`basket-border-${b.key}`">
          <div class="card-body">
            <h2 class="h6 mb-0">{{ b.label }}</h2>
            <p class="small text-secondary">{{ b.hint }}</p>

            <div v-for="m in byBasket(b.key)" :key="m.id" class="border rounded p-2 mb-2" :class="{ 'opacity-50': !m.active }">
              <div class="d-flex align-items-center gap-2 mb-2">
                <div class="form-check form-switch mb-0" :title="m.active ? 'Actif' : 'Inactif'">
                  <input v-model="m.active" class="form-check-input" type="checkbox" @change="save(m)" />
                </div>
                <code class="flex-grow-1 text-truncate" :title="m.name">{{ m.name }}</code>
                <button class="btn btn-sm btn-link text-danger p-0" title="Retirer ce modèle" @click="remove(m)">✕</button>
              </div>
              <div class="row g-1 small">
                <div class="col-4">
                  <label class="form-label mb-0 text-secondary">Entrée $/M</label>
                  <input v-model="m.cost_in" type="number" min="0" step="0.0001" class="form-control form-control-sm" @change="save(m)" />
                </div>
                <div class="col-4">
                  <label class="form-label mb-0 text-secondary">Sortie $/M</label>
                  <input v-model="m.cost_out" type="number" min="0" step="0.0001" class="form-control form-control-sm" @change="save(m)" />
                </div>
                <div class="col-4">
                  <label class="form-label mb-0 text-secondary">Priorité</label>
                  <input v-model.number="m.priority" type="number" min="0" class="form-control form-control-sm" @change="save(m)" />
                </div>
                <div v-if="b.key === 'local'" class="col-12 form-check form-switch ms-1 mt-1">
                  <input :id="`vision-${m.id}`" v-model="m.vision" class="form-check-input" type="checkbox" @change="save(m)" />
                  <label class="form-check-label text-secondary" :for="`vision-${m.id}`">Vision (pages de PDF en images)</label>
                </div>
                <div v-if="b.key === 'local'" class="col-12">
                  <label class="form-label mb-0 text-secondary" :for="`ctx-${m.id}`">Contexte (jetons)</label>
                  <input :id="`ctx-${m.id}`" v-model.number="m.context_length" type="number" min="512" step="512"
                         class="form-control form-control-sm" placeholder="défaut serveur (16384)" @change="save(m)" />
                </div>
              </div>
            </div>

            <form class="input-group input-group-sm mt-3" @submit.prevent="add(b.key)">
              <input v-model.trim="newName[b.key]" class="form-control" :placeholder="placeholders[b.key]" />
              <button class="btn btn-outline-primary" :disabled="!newName[b.key]">Ajouter</button>
            </form>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from "vue";
import api, { errorMessage } from "../api";
import { BASKETS } from "../format";

const models = ref([]);
const error = ref("");
const newName = reactive({ tool: "", claude: "", cloud: "", local: "" });
const placeholders = { tool: "ex. tool:pdf_text", claude: "ex. claude-sonnet-5-5", cloud: "ex. z-ai/glm-5.3", local: "ex. gemma4:12b" };

const byBasket = (key) => models.value.filter((m) => m.basket === key).sort((a, b) => a.priority - b.priority);

async function load() {
  try {
    models.value = (await api.models()).data;
  } catch (e) {
    error.value = errorMessage(e);
  }
}

async function save(m) {
  error.value = "";
  if (m.context_length === "") m.context_length = null;
  try {
    Object.assign(m, (await api.saveModel(m)).data);
  } catch (e) {
    error.value = errorMessage(e);
    await load();
  }
}

async function add(basket) {
  error.value = "";
  try {
    await api.saveModel({ name: newName[basket], basket, priority: 100, active: true });
    newName[basket] = "";
    await load();
  } catch (e) {
    error.value = errorMessage(e);
  }
}

async function remove(m) {
  if (!confirm(`Retirer ${m.name} du panier ?`)) return;
  try {
    await api.deleteModel(m.id);
    await load();
  } catch (e) {
    error.value = errorMessage(e);
  }
}

onMounted(load);
</script>
