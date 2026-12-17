import type { RouteRecordRaw } from "vue-router";

import { routes } from "../../api/access";

export const overview = {
  path: routes.Overview.path,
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
    { path: routes.UserManagement.path, name: "UserManagement", component: () => import("../../views/admin/UserManagement.vue"), meta: { title: "用户管理" } },
    { path: routes.RoleManagement.path, name: "RoleManagement", component: () => import("../../views/admin/Roles.vue"), meta: { title: "角色管理" } },
    { path: routes.PermissionDirectory.path, name: "PermissionDirectory", component: () => import("../../views/admin/Permissions.vue"), meta: { title: "权限目录" } },
    { path: routes.OrganizationManagement.path, name: "OrganizationManagement", component: () => import("../../views/admin/Organizations.vue"), meta: { title: "组织管理" } },
    { path: routes.ProductManagement.path, name: "ProductManagement", component: () => import("../../views/admin/Products.vue"), meta: { title: "商品管理" } },
    { path: routes.WarehouseManagement.path, name: "WarehouseManagement", component: () => import("../../views/admin/Warehouses.vue"), meta: { title: "仓库管理" } },
    { path: routes.PersonalCenter.path, name: "PersonalCenter", component: () => import("../../views/account/index.vue"), meta: { title: "个人中心" } },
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
