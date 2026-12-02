<script setup>
import { useRouter } from "vue-router";
import { auth, logout } from "./auth";

const router = useRouter();
async function signOut() {
  await logout();
  router.push("/connexion");
}
</script>

<template>
  <nav class="navbar navbar-expand navbar-dark" style="background: var(--h-ink)">
    <div class="container-fluid px-3">
      <router-link class="navbar-brand fw-semibold" to="/"><span class="dot"></span>Harness</router-link>
      <ul v-if="auth.authenticated" class="navbar-nav align-items-center">
        <li class="nav-item"><router-link class="nav-link" to="/" exact-active-class="active">Tableau de bord</router-link></li>
        <template v-if="auth.isAdmin">
          <li class="nav-item"><router-link class="nav-link" to="/paniers" active-class="active">Paniers</router-link></li>
          <li class="nav-item"><router-link class="nav-link" to="/domaines" active-class="active">Domaines</router-link></li>
          <li class="nav-item"><router-link class="nav-link" to="/agents" active-class="active">Agents</router-link></li>
        </template>
        <li class="nav-item"><router-link class="nav-link" to="/journal" active-class="active">Journal</router-link></li>
        <li v-if="auth.isAdmin" class="nav-item"><router-link class="nav-link" to="/reglages" active-class="active">Réglages</router-link></li>
        <li class="nav-item ms-lg-3 small text-light opacity-75">{{ auth.username }}{{ auth.isAdmin ? " · admin" : "" }}</li>
        <li class="nav-item"><button class="btn btn-sm btn-outline-light ms-2" @click="signOut">Déconnexion</button></li>
      </ul>
    </div>
  </nav>
  <main class="container-fluid px-3 py-4">
    <router-view :key="$route.path" />
  </main>
</template>
