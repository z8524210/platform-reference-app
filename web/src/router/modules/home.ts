import type { RouteRecordRaw } from "vue-router";

export const overview = {
  path: "/overview",
  name: "Overview",
  component: () => import("../../views/welcome/index.vue"),
  meta: { title: "工程概览", fixedTag: true, showLink: true }
} satisfies RouteRecordRaw;

const home: RouteRecordRaw = {
  path: "/",
  name: "Home",
  component: () => import("../../layout/index.vue"),
  redirect: overview.path,
  children: [
    overview,
    { path: "/:pathMatch(.*)*", redirect: "/error/404" },
    { path: "/redirect/:path(.*)", name: "Redirect", component: () => import("../../layout/redirect.vue") },
    {
      path: "/error/404",
      name: "NotFound",
      component: () => import("../../views/error/404.vue"),
      meta: { title: "页面不存在" }
    }
  ]
};

export default home;
