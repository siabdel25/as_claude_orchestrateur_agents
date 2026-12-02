import { createRouter, createWebHistory } from "vue-router";
import Dashboard from "./views/Dashboard.vue";
import MissionView from "./views/MissionView.vue";
import Baskets from "./views/Baskets.vue";

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", component: Dashboard, meta: { title: "Tableau de bord" } },
    { path: "/missions/:id", component: MissionView, props: true, meta: { title: "Mission" } },
    { path: "/paniers", component: Baskets, meta: { title: "Paniers de modèles" } },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});
