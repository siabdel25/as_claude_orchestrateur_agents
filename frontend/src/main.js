import { createApp } from "vue";
import "bootstrap/dist/css/bootstrap.min.css";
import "./style.css";
import App from "./App.vue";
import router from "./router";
import { setUnauthenticatedHandler } from "./api";
import { auth } from "./auth";

// Session expirée pendant l'utilisation : retour à la connexion, puis à la page en cours.
setUnauthenticatedHandler(() => {
  auth.authenticated = false;
  const current = router.currentRoute.value;
  if (!current.meta.public) router.push({ path: "/connexion", query: { next: current.fullPath } });
});

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · Harness` : "Harness";
});

createApp(App).use(router).mount("#app");
