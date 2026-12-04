import { useMultiTagsStoreHook } from "../store/modules/multiTags";
import { createRouter, createWebHistory } from "vue-router";
import home from "./modules/home";

// 组件映射在构建时确定，不解析服务端返回的路径或组件名。
const router = createRouter({
  history: createWebHistory(),
  routes: [home],
  scrollBehavior: () => ({ top: 0 })
});

router.afterEach(to => {
  if (to.name === "Redirect") return;
  useMultiTagsStoreHook().handleTags("push", { path: to.path, name: to.name, meta: to.meta });
  document.title = `${to.meta.title} · 商品与库存台账`;
});

export default router;
