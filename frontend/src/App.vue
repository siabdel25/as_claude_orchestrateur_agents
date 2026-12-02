<template>
  <nav class="navbar navbar-expand navbar-dark" style="background: var(--h-ink)">
    <div class="container-fluid px-3">
      <router-link class="navbar-brand fw-semibold" to="/"><span class="dot"></span>Harness</router-link>
      <ul class="navbar-nav">
        <li class="nav-item"><router-link class="nav-link" to="/" exact-active-class="active">Tableau de bord</router-link></li>
        <li class="nav-item"><router-link class="nav-link" to="/paniers" active-class="active">Paniers</router-link></li>
        <li class="nav-item"><router-link class="nav-link" to="/domaines" active-class="active">Domaines</router-link></li>
        <li class="nav-item"><router-link class="nav-link" to="/agents" active-class="active">Agents</router-link></li>
        <li class="nav-item"><router-link class="nav-link" to="/journal" active-class="active">Journal</router-link></li>
        <li class="nav-item"><router-link class="nav-link" to="/reglages" active-class="active">Réglages</router-link></li>
      </ul>
    </div>
  </nav>
  <main class="container-fluid px-3 py-4">
    <router-view :key="$route.path" />
  </main>
</template>
