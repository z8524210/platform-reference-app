import { createApp } from "vue";
import Table from "@pureadmin/table";
import App from "./App.vue";
import router from "./router";
import { getConfig } from "./config";
import { injectResponsiveStorage } from "./utils/responsive";
import "./style/tailwind.css";
import { setupStore } from "./store";
import { useElementPlus } from "./plugins/elementPlus";
import "element-plus/dist/index.css";
import "./style/reset.scss";
import "./style/index.scss";

const app = createApp(App);
app.config.globalProperties.$config = getConfig();
injectResponsiveStorage(app, getConfig());
setupStore(app);
app.use(router).use(useElementPlus).use(Table);
app.mount("#app");
