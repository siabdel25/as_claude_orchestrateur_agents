<template>
  <div class="card card-subtask mb-2" :class="{ 'is-running': st.status === 'running' }">
    <div class="card-header bg-white d-flex justify-content-between align-items-center gap-2 py-2">
      <div class="text-truncate">
        <span class="text-secondary small me-1">{{ st.ref }}</span>
        <strong class="small">{{ st.kind }}</strong>
        <span v-if="st.sensitive" class="badge rounded-pill text-bg-light border ms-1" title="Ne sort jamais vers le cloud">sensible</span>
      </div>
      <StatusBadge :status="st.status" />
    </div>

    <div class="card-body py-2">
      <!-- Plan modifiable avant validation -->
      <template v-if="editable">
        <div class="row g-2 mb-2">
          <div class="col-6">
            <label class="form-label small mb-0">Type</label>
            <input v-model.trim="draft.kind" class="form-control form-control-sm" @change="save('kind')" />
          </div>
          <div class="col-6 d-flex align-items-end">
            <div class="form-check form-switch mb-1">
              <input :id="`sens-${st.id}`" v-model="draft.sensitive" class="form-check-input" type="checkbox" @change="save('sensitive')" />
              <label class="form-check-label small" :for="`sens-${st.id}`">Sensible</label>
            </div>
          </div>
        </div>
        <label class="form-label small mb-0">Consigne</label>
        <textarea v-model="draft.instruction" class="form-control form-control-sm mb-2" rows="4" @change="save('instruction')"></textarea>
        <label class="form-label small mb-0">Critères de validation</label>
        <textarea v-model="draft.acceptance" class="form-control form-control-sm mb-2" rows="2" @change="save('acceptance')"></textarea>
        <div class="row g-2 mb-2">
          <div class="col-6">
            <label class="form-label small mb-0">Fichiers lus</label>
            <input v-model="draft.inputsText" class="form-control form-control-sm" placeholder="input/facture.pdf"
                   @change="saveList('inputs')" />
          </div>
          <div class="col-6">
            <label class="form-label small mb-0">Fichiers produits</label>
            <input v-model="draft.outputsText" class="form-control form-control-sm" placeholder="facture.json"
                   @change="saveList('outputs')" />
          </div>
        </div>
        <label class="form-label small mb-0">Agent</label>
        <select v-model="draft.agent" class="form-select form-select-sm mb-2" @change="save('agent')">
          <option :value="null">Aucun (prompt générique)</option>
          <option v-for="a in agents.filter((x) => x.active)" :key="a.id" :value="a.id">
            {{ a.slug }}{{ a.kinds.includes(draft.kind) ? "" : " (autre type)" }}
          </option>
        </select>
        <label class="form-label small mb-0">Exécutant</label>
        <select v-model="draft.model" class="form-select form-select-sm" @change="save('model')">
          <option :value="null">Auto (routeur)</option>
          <optgroup v-for="b in groupedModels" :key="b.key" :label="b.label">
            <option v-for="m in b.models" :key="m.id" :value="m.id"
                    :disabled="(draft.sensitive && m.basket === 'cloud') || isComfy(m) !== isMediaKind(draft.kind)">
              {{ m.name }}
            </option>
          </optgroup>
        </select>
        <div v-if="error" class="text-danger small mt-1">{{ error }}</div>
        <div v-if="st.depends_on?.length" class="small text-secondary mt-2">Après : {{ st.depends_on.join(", ") }}</div>
      </template>

      <!-- Suivi d'exécution -->
      <template v-else>
        <p class="small mb-2" :class="{ clamp: !open }">{{ st.instruction }}</p>
        <div v-if="st.depends_on?.length" class="small text-secondary mb-1">Après : {{ st.depends_on.join(", ") }}</div>
        <div v-if="st.inputs?.length || st.outputs?.length" class="small text-secondary mb-1">
          <span v-if="st.inputs?.length">Lit : {{ st.inputs.join(", ") }}</span>
          <span v-if="st.inputs?.length && st.outputs?.length"> · </span>
          <span v-if="st.outputs?.length">Produit : {{ st.outputs.join(", ") }}</span>
        </div>
        <div class="d-flex flex-wrap align-items-center gap-2 small mb-1">
          <BasketTag :basket="st.basket" />
          <span v-if="st.model_name" class="text-secondary text-truncate">{{ st.model_name }}</span>
          <span v-if="st.agent_slug" class="badge text-bg-light border" title="Agent">{{ st.agent_slug }}</span>
          <span v-if="st.attempts" class="badge text-bg-light border">correction {{ st.attempts }}</span>
          <span v-if="Number(st.cost_usd)" class="ms-auto text-secondary">{{ usd(st.cost_usd) }}</span>
        </div>
        <div v-if="st.feedback && st.status !== 'done'" class="alert alert-warning py-1 px-2 small mb-1">
          <strong>Claude :</strong> {{ st.feedback }}
        </div>
        <div v-if="st.error" class="alert alert-danger py-1 px-2 small mb-1 result-pre">{{ st.error }}</div>
        <div class="d-flex align-items-center gap-3">
          <button v-if="st.result" class="btn btn-link btn-sm p-0" @click="open = !open">
            {{ open ? "Masquer" : "Voir" }} le résultat
          </button>
          <button v-if="retryable" class="btn btn-sm btn-outline-primary py-0 ms-auto" :disabled="retrying" @click="retry">
            {{ st.result && st.basket !== "claude" ? "Relancer la relecture" : "Relancer" }}
          </button>
        </div>
        <pre v-if="open && st.result" class="result-pre mt-1 mb-0">{{ st.result }}</pre>
        <div v-if="error" class="text-danger small mt-1">{{ error }}</div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import api, { errorMessage } from "../api";
import { BASKETS, isComfy, isMediaKind, usd } from "../format";
import BasketTag from "./BasketTag.vue";
import StatusBadge from "./StatusBadge.vue";

const props = defineProps({
  st: { type: Object, required: true },
  models: { type: Array, default: () => [] },
  agents: { type: Array, default: () => [] },
  editable: Boolean,
});
const emit = defineEmits(["updated", "retried"]);
const RETRYABLE = ["failed", "budget_blocked", "rejected"];

const FIELDS = ["kind", "instruction", "acceptance", "sensitive", "model", "agent"];
const draft = reactive({});
const error = ref("");
const open = ref(false);
const retrying = ref(false);
const retryable = computed(() => RETRYABLE.includes(props.st.status));

async function retry() {
  retrying.value = true;
  error.value = "";
  try {
    await api.retrySubtask(props.st.id);
    emit("retried", props.st.id);
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    retrying.value = false;
  }
}

function resetDraft() {
  for (const f of FIELDS) draft[f] = props.st[f];
  draft.inputsText = (props.st.inputs || []).join(", ");
  draft.outputsText = (props.st.outputs || []).join(", ");
}

const splitList = (text) => text.split(",").map((x) => x.trim()).filter(Boolean);

async function saveList(field) {
  error.value = "";
  try {
    const { data } = await api.updateSubtask(props.st.id, { [field]: splitList(draft[`${field}Text`]) });
    emit("updated", data);
  } catch (e) {
    error.value = errorMessage(e);
    resetDraft();
  }
}
resetDraft();
watch(() => props.st, resetDraft, { deep: true });

const groupedModels = computed(() =>
  BASKETS.map((b) => ({ ...b, models: props.models.filter((m) => m.basket === b.key && m.active) })).filter(
    (b) => b.models.length,
  ),
);

async function save(field) {
  error.value = "";
  try {
    const { data } = await api.updateSubtask(props.st.id, { [field]: draft[field] });
    emit("updated", data);
  } catch (e) {
    error.value = errorMessage(e);
    resetDraft();
  }
}
</script>

<style scoped>
.clamp {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
