import { useMultiTagsStoreHook } from "../store/modules/multiTags";
import { createRouter, createWebHistory } from "vue-router";
import { useAuthStore } from "../store/modules/auth";
import { routeAllowed } from "../api/access";
import { ElMessage } from "element-plus";
import home from "./modules/home";
// 停访后受保护视图立即卸载。断网时也必须能渲染身份核验入口。
import Login from "../views/login/index.vue";

// 组件映射在构建时确定，不解析服务端返回的路径或组件名。
const router = createRouter({
  history: createWebHistory(),
  routes: [
    home,
    { path: "/login", name: "Login", component: Login, meta: { title: "账户登录" } }
  ],
  scrollBehavior: () => ({ top: 0 })
});

router.beforeEach(async to => {
  const auth = useAuthStore();
  await auth.initialize();
  if (to.name === "Login") return;
  if (!auth.canAccess) return { name: "Login", replace: true };
  await auth.refreshContext();
  if (!auth.canAccess) return { name: "Login", replace: true };
  const tags = useMultiTagsStoreHook();
  tags.handleTags("equal", tags.multiTags.filter(tag => routeAllowed(auth.context, tag.name)));
  if (!routeAllowed(auth.context, to.name)) {
    ElMessage.warning(auth.contextError || "当前账户没有该页面的访问权限。");
    return { name: "Overview", replace: true };
  }
});

router.afterEach(to => {
  document.title = `${to.meta.title} · 商品与库存台账`;
  if (to.name === "Login") return;
  if (to.name === "Redirect") return;
  useMultiTagsStoreHook().handleTags("push", { path: to.path, name: to.name, meta: to.meta });
});

export default router;
