<template>
  <div class="d-flex justify-content-center pt-5">
    <form class="card shadow-sm" style="width: 22rem" @submit.prevent="submit">
      <div class="card-body p-4">
        <h1 class="h5 mb-3"><span class="dot"></span>Harness — connexion</h1>
        <label class="form-label small" for="login-user">Identifiant</label>
        <input id="login-user" v-model.trim="username" class="form-control mb-2" autocomplete="username" required autofocus />
        <label class="form-label small" for="login-pass">Mot de passe</label>
        <input id="login-pass" v-model="password" type="password" class="form-control mb-3" autocomplete="current-password" required />
        <button class="btn btn-primary w-100" :disabled="busy">
          <span v-if="busy" class="spinner-border spinner-border-sm me-1"></span>Se connecter
        </button>
        <div v-if="error" class="alert alert-danger py-2 mt-3 mb-0 small" role="alert">{{ error }}</div>
        <p class="small text-secondary mt-3 mb-0">Accès réservé au réseau local. Comptes gérés par l'administrateur (/admin).</p>
      </div>
    </form>
  </div>
</template>

<script setup>
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { errorMessage } from "../api";
import { login } from "../auth";

const route = useRoute();
const router = useRouter();
const username = ref("");
const password = ref("");
const busy = ref(false);
const error = ref("");

async function submit() {
  busy.value = true;
  error.value = "";
  try {
    await login(username.value, password.value);
    const next = String(route.query.next || "/");
    router.push(next.startsWith("/") && !next.startsWith("//") ? next : "/");
  } catch (e) {
    error.value = e?.response?.status === 429 ? "Trop d'essais : patientez une minute." : errorMessage(e);
    password.value = "";
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.dot {
  display: inline-block;
  width: 0.6rem;
  height: 0.6rem;
  border-radius: 50%;
  background: #f0b429;
  margin-right: 0.4rem;
}
</style>
