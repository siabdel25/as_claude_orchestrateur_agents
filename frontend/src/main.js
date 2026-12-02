import { createApp } from "vue";
import "bootstrap/dist/css/bootstrap.min.css";
import "./style.css";
import App from "./App.vue";
import router from "./router";

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · Harness` : "Harness";
});

createApp(App).use(router).mount("#app");
