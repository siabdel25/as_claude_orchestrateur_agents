<template>
  <div class="card">
    <div class="card-body">
      <div class="d-flex flex-wrap align-items-center gap-2 mb-2">
        <h2 class="h6 mb-0 me-auto">Performance des modèles</h2>
        <div class="btn-group btn-group-sm" role="group" aria-label="Période">
          <button v-for="w in WINDOWS" :key="w.key" class="btn" :class="win === w.key ? 'btn-secondary' : 'btn-outline-secondary'"
                  @click="win = w.key">{{ w.label }}</button>
        </div>
      </div>
      <div v-if="error" class="alert alert-danger py-1 small">{{ error }}</div>
      <template v-else-if="current">
        <div class="d-flex flex-wrap gap-3 small text-secondary mb-2">
          <span>{{ current.calls }} appel(s)</span>
          <span>Total {{ usd(current.total_cost_usd) }}</span>
          <span v-for="b in current.by_basket" :key="b.basket"><BasketTag :basket="b.basket" /> {{ usd(b.cost_usd) }}</span>
        </div>
        <div v-if="!current.by_model.length" class="small text-secondary">Aucune exécution sur la période.</div>
        <div v-else class="table-responsive">
          <table class="table table-sm small align-middle mb-0">
            <thead>
              <tr class="text-secondary">
                <th>Modèle</th><th class="text-end">Appels</th><th class="text-end">Échecs</th>
                <th class="text-end">Durée moy.</th><th class="text-end">Coût</th>
                <th class="text-end" title="Part des relectures où Claude a demandé une correction ou repris la tâche">Corrections</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in current.by_model" :key="m.model">
                <td class="text-truncate" style="max-width: 14rem"><BasketTag :basket="m.basket" /> {{ m.model }}</td>
                <td class="text-end">{{ m.calls }}</td>
                <td class="text-end" :class="{ 'text-danger': m.error_rate > 0.2 }">{{ percent(m.error_rate) }}</td>
                <td class="text-end">{{ duration(m.avg_ms) }}</td>
                <td class="text-end">{{ usd(m.cost_usd) }}</td>
                <td class="text-end" :class="{ 'text-danger fw-semibold': m.redo_rate > 0.5 }">
                  {{ percent(m.redo_rate) }}<span v-if="m.reviews" class="text-secondary"> ({{ m.reviews }})</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="small text-secondary mt-2 mb-0">
          Un modèle souvent renvoyé en correction coûte plus en relecture Claude qu'il ne fait gagner :
          ajustez <router-link to="/reglages">le routage</router-link> ou <router-link to="/paniers">les priorités</router-link>.
        </p>
      </template>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from "vue";
import api, { errorMessage } from "../api";
import { duration, percent, usd } from "../format";
import BasketTag from "./BasketTag.vue";

const WINDOWS = [
  { key: "24h", label: "24 h" },
  { key: "30d", label: "30 jours" },
];
const data = ref(null);
const win = ref("24h");
const error = ref("");
const current = computed(() => data.value?.[win.value]);

async function load() {
  try {
    data.value = (await api.stats()).data;
    error.value = "";
  } catch (e) {
    error.value = errorMessage(e);
  }
}

defineExpose({ load });
onMounted(load);
</script>
