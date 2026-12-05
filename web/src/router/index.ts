import { useMultiTagsStoreHook } from "../store/modules/multiTags";
import { createRouter, createWebHistory } from "vue-router";
import { useAuthStore } from "../store/modules/auth";
import home from "./modules/home";

// 组件映射在构建时确定，不解析服务端返回的路径或组件名。
const router = createRouter({
  history: createWebHistory(),
  routes: [
    home,
    { path: "/login", name: "Login", component: () => import("../views/login/index.vue"), meta: { title: "账户登录" } }
  ],
  scrollBehavior: () => ({ top: 0 })
});

router.beforeEach(async to => {
  const auth = useAuthStore();
  await auth.initialize();
  if (to.name !== "Login" && !auth.canAccess) return { name: "Login", replace: true };
});

router.afterEach(to => {
  document.title = `${to.meta.title} · 商品与库存台账`;
  if (to.name === "Login") return;
  if (to.name === "Redirect") return;
  useMultiTagsStoreHook().handleTags("push", { path: to.path, name: to.name, meta: to.meta });
});

export default router;
