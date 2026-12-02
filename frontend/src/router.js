import { createRouter, createWebHistory } from "vue-router";
import Dashboard from "./views/Dashboard.vue";
import MissionView from "./views/MissionView.vue";
import Agents from "./views/Agents.vue";
import Baskets from "./views/Baskets.vue";
import Domains from "./views/Domains.vue";
import Journal from "./views/Journal.vue";
import Settings from "./views/Settings.vue";

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", component: Dashboard, meta: { title: "Tableau de bord" } },
    { path: "/missions/:id", component: MissionView, props: true, meta: { title: "Mission" } },
    { path: "/paniers", component: Baskets, meta: { title: "Paniers de modèles" } },
    { path: "/agents", component: Agents, meta: { title: "Agents" } },
    { path: "/domaines", component: Domains, meta: { title: "Domaines" } },
    { path: "/journal", component: Journal, meta: { title: "Journal des appels" } },
    { path: "/reglages", component: Settings, meta: { title: "Réglages" } },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});
