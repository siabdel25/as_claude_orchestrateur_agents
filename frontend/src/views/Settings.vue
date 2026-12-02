<template>
  <div v-if="loadError" class="alert alert-danger">{{ loadError }}</div>
  <div v-else-if="!cfg" class="text-secondary">Chargement…</div>
  <div v-else class="row g-4">
    <div class="col-lg-8">
      <div class="card">
        <div class="card-body">
          <div class="d-flex align-items-baseline gap-2 mb-1">
            <h1 class="h5 mb-0">Règles de routage</h1>
            <code class="small text-secondary">{{ cfg.file }}</code>
          </div>
          <p class="small text-secondary">
            Chaque type de sous-tâche part vers un panier ; en cas d'échec, le routeur suit l'ordre de repli.
            Les sous-tâches sensibles ne passent jamais par le cloud. Le fichier peut aussi être modifié à la main.
          </p>
          <div v-if="!cfg.writable" class="alert alert-warning py-2 small">
            Le dossier de configuration n'est pas accessible en écriture : les modifications ne pourront pas être enregistrées.
          </div>

          <table class="table table-sm align-middle mb-2">
            <thead>
              <tr class="small text-secondary">
                <th>Type de sous-tâche</th>
                <th style="width: 14rem">Panier de départ</th>
                <th style="width: 3rem"></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r, i) in rules" :key="i">
                <td><input v-model.trim="r.kind" class="form-control form-control-sm" list="known-kinds" /></td>
                <td>
                  <select v-model="r.basket" class="form-select form-select-sm">
                    <option v-for="b in BASKETS" :key="b.key" :value="b.key">{{ b.label }}</option>
                  </select>
                </td>
                <td class="text-end">
                  <button class="btn btn-sm btn-link text-danger p-0" title="Retirer la règle" @click="rules.splice(i, 1)">✕</button>
                </td>
              </tr>
            </tbody>
          </table>
          <datalist id="known-kinds">
            <option v-for="k in cfg.known_kinds" :key="k" :value="k" />
          </datalist>
          <button class="btn btn-sm btn-outline-secondary mb-3" @click="rules.push({ kind: '', basket: 'local' })">+ Ajouter une règle</button>

          <div class="row g-3">
            <div class="col-md-4">
              <label class="form-label small" for="default-basket">Panier par défaut (type inconnu)</label>
              <select id="default-basket" v-model="defaultBasket" class="form-select form-select-sm">
                <option v-for="b in BASKETS" :key="b.key" :value="b.key">{{ b.label }}</option>
              </select>
            </div>
            <div class="col-md-4">
              <span class="form-label small d-block">Ordre de repli</span>
              <ol class="list-group list-group-numbered">
                <li v-for="(b, i) in fallback" :key="b" class="list-group-item d-flex align-items-center gap-2 py-1">
                  <BasketTag :basket="b" class="me-auto" />
                  <button class="btn btn-sm btn-link p-0" :disabled="i === 0" title="Monter" @click="fallback = move(fallback, i, -1)">↑</button>
                  <button class="btn btn-sm btn-link p-0" :disabled="i === fallback.length - 1" title="Descendre" @click="fallback = move(fallback, i, 1)">↓</button>
                  <button class="btn btn-sm btn-link text-danger p-0" :disabled="fallback.length === 1" title="Retirer" @click="fallback.splice(i, 1)">✕</button>
                </li>
              </ol>
              <div v-if="missingBaskets.length" class="mt-1">
                <button v-for="b in missingBaskets" :key="b" class="btn btn-sm btn-link p-0 me-2" @click="fallback.push(b)">+ {{ b }}</button>
              </div>
            </div>
            <div class="col-md-4">
              <label class="form-label small" for="default-budget">Budget plafond par défaut d'une mission</label>
              <div class="input-group input-group-sm">
                <input id="default-budget" v-model="defaultBudget" type="number" min="0.01" step="0.01" class="form-control" />
                <span class="input-group-text">$</span>
              </div>
              <div class="form-text">Modifiable mission par mission.</div>
            </div>
          </div>

          <div class="d-flex align-items-center gap-2 mt-4">
            <button class="btn btn-primary" :disabled="saving || !cfg.writable" @click="save">
              <span v-if="saving" class="spinner-border spinner-border-sm me-1"></span>Enregistrer
            </button>
            <button class="btn btn-outline-secondary" :disabled="saving" @click="load">Annuler les modifications</button>
            <span v-if="saved" class="text-success small">Enregistré dans routing.yaml</span>
          </div>
          <div v-if="error" class="alert alert-danger mt-3 mb-0 py-2">{{ error }}</div>
        </div>
      </div>
    </div>

    <div class="col-lg-4">
      <div class="card mb-4">
        <div class="card-body">
          <h2 class="h6">Fournisseurs</h2>
          <p class="small text-secondary">Les clés restent dans le fichier <code>.env</code> du serveur ; elles ne sont jamais affichées ni modifiables ici.</p>
          <ul class="list-unstyled small mb-0">
            <li class="d-flex justify-content-between mb-1">
              <span>Claude (ANTHROPIC_API_KEY)</span>
              <span :class="cfg.providers.anthropic ? 'text-success' : 'text-danger'">{{ cfg.providers.anthropic ? "configurée" : "absente" }}</span>
            </li>
            <li class="d-flex justify-content-between mb-1">
              <span>OpenRouter (OPENROUTER_API_KEY)</span>
              <span :class="cfg.providers.openrouter ? 'text-success' : 'text-danger'">{{ cfg.providers.openrouter ? "configurée" : "absente" }}</span>
            </li>
            <li class="d-flex justify-content-between">
              <span>Ollama</span><code>{{ cfg.providers.ollama_url }}</code>
            </li>
          </ul>
        </div>
      </div>
      <div class="card">
        <div class="card-body small">
          <h2 class="h6">Ajuster le routage</h2>
          <p class="text-secondary mb-2">
            Le tableau « Performance des modèles » du tableau de bord donne le taux de correction par modèle.
            Un modèle local souvent renvoyé en correction coûte plus en relecture Claude qu'il ne fait gagner.
          </p>
          <router-link to="/">Voir les statistiques →</router-link>
          <span class="mx-2 text-secondary">·</span>
          <router-link to="/paniers">Paniers de modèles →</router-link>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from "vue";
import api, { errorMessage } from "../api";
import { BASKETS, move } from "../format";
import BasketTag from "../components/BasketTag.vue";

const cfg = ref(null);
const rules = ref([]);
const defaultBasket = ref("local");
const fallback = ref([]);
const defaultBudget = ref("1");
const saving = ref(false);
const saved = ref(false);
const error = ref("");
const loadError = ref("");

const missingBaskets = computed(() => BASKETS.map((b) => b.key).filter((k) => !fallback.value.includes(k)));

function fill(data) {
  cfg.value = data;
  rules.value = Object.entries(data.rules).map(([kind, basket]) => ({ kind, basket }));
  defaultBasket.value = data.default;
  fallback.value = [...data.fallback];
  defaultBudget.value = data.default_mission_usd;
}

async function load() {
  error.value = "";
  saved.value = false;
  try {
    fill((await api.routing()).data);
  } catch (e) {
    loadError.value = errorMessage(e);
  }
}

async function save() {
  error.value = "";
  saved.value = false;
  const kinds = rules.value.map((r) => r.kind.toLowerCase()).filter(Boolean);
  if (new Set(kinds).size !== kinds.length) {
    error.value = "Un même type apparaît deux fois.";
    return;
  }
  saving.value = true;
  try {
    const payload = {
      rules: Object.fromEntries(rules.value.filter((r) => r.kind).map((r) => [r.kind, r.basket])),
      default: defaultBasket.value,
      fallback: fallback.value,
      default_mission_usd: defaultBudget.value,
    };
    fill((await api.saveRouting(payload)).data);
    saved.value = true;
  } catch (e) {
    error.value = errorMessage(e);
  } finally {
    saving.value = false;
  }
}

onMounted(load);
</script>
