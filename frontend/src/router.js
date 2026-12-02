import { createRouter, createWebHistory } from "vue-router";
import Dashboard from "./views/Dashboard.vue";
import MissionView from "./views/MissionView.vue";
import Agents from "./views/Agents.vue";
import Baskets from "./views/Baskets.vue";
import Domains from "./views/Domains.vue";
import Journal from "./views/Journal.vue";
import Settings from "./views/Settings.vue";
import Login from "./views/Login.vue";
import { auth, loadUser } from "./auth";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/connexion", component: Login, meta: { title: "Connexion", public: true } },
    { path: "/", component: Dashboard, meta: { title: "Tableau de bord" } },
    { path: "/missions/:id", component: MissionView, props: true, meta: { title: "Mission" } },
    { path: "/paniers", component: Baskets, meta: { title: "Paniers de modèles", admin: true } },
    { path: "/agents", component: Agents, meta: { title: "Agents", admin: true } },
    { path: "/domaines", component: Domains, meta: { title: "Domaines", admin: true } },
    { path: "/journal", component: Journal, meta: { title: "Journal des appels" } },
    { path: "/reglages", component: Settings, meta: { title: "Réglages", admin: true } },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});

/** Connexion obligatoire ; pages de configuration réservées aux administrateurs. */
router.beforeEach(async (to) => {
  if (!auth.loaded) await loadUser();
  if (to.meta.public) return true;
  if (!auth.authenticated) return { path: "/connexion", query: { next: to.fullPath } };
  if (to.meta.admin && !auth.isAdmin) return { path: "/" };
  return true;
});

export default router;
