import { AuthError, object, responseError } from "./feedback.ts";
export { object } from "./feedback.ts";

/** 后端仅返回路由标识；路径、组件和所需动作由本次构建决定。 */
export const routes = {
  Overview: { path: "/overview", permission: "" },
  UserManagement: { path: "/admin/users", permission: "user:read" },
  RoleManagement: { path: "/admin/roles", permission: "role:read" },
  PermissionDirectory: { path: "/admin/permissions", permission: "permission:read" },
  OrganizationManagement: { path: "/admin/organizations", permission: "organization:read" },
  ProductManagement: { path: "/admin/products", permission: "product:read" },
  WarehouseManagement: { path: "/admin/warehouses", permission: "warehouse:read" },
  PersonalCenter: { path: "/account", permission: "" }
} as const;
export type RouteKey = keyof typeof routes;
export interface Menu {
  route: RouteKey | "SystemManagement";
  title: string;
  order: number;
  children: Menu[];
}
export interface AccessContext {
  permissions: string[];
  menus: Menu[];
  canCreateWarehouse: boolean;
  warehouseCreationKnown: boolean;
}
export function readData(status: number, body: unknown, path: string, header?: unknown): unknown {
  if (status === 200 && object(body) && body.code === "0" && body.message === "success" && body.data != null) return body.data;
  throw responseError(path, status, body, header);
}

export function parseAccess(value: unknown): AccessContext {
  if (!object(value) || !Array.isArray(value.permissions) || !value.permissions.every(p => typeof p === "string")
      || !Array.isArray(value.menus)) throw new AuthError("访问上下文格式异常。");
  const permissions: string[] = value.permissions;
  function parseMenus(nodes: unknown[], allowGroup: boolean): Menu[] {
    const output: Menu[] = [];
    for (const node of nodes) {
      if (!object(node) || typeof node.route !== "string" || typeof node.title !== "string"
          || typeof node.order !== "number" || !Array.isArray(node.children)) continue;
      if (node.route === "SystemManagement" && allowGroup) {
        const children = parseMenus(node.children, false);
        if (children.length) output.push({ route: node.route, title: node.title, order: node.order, children });
      } else if (Object.hasOwn(routes, node.route)) {
        const route = node.route as RouteKey;
        const needed = routes[route].permission;
        const directory = route === "UserManagement" && permissions.includes("user:directory:read");
        if (!needed || permissions.includes(needed) || directory) output.push({ route, title: node.title, order: node.order, children: [] });
      }
    }
    return output.sort((a, b) => a.order - b.order);
  }
  return {
    permissions, menus: parseMenus(value.menus, true),
    warehouseCreationKnown: typeof value.canCreateWarehouse === "boolean",
    canCreateWarehouse: value.canCreateWarehouse === true && permissions.includes("warehouse:create") && permissions.includes("warehouse:read")
  };
}

export function routeAllowed(context: AccessContext | null, route: unknown): boolean {
  if (typeof route !== "string" || !Object.hasOwn(routes, route)) return true;
  if (!routes[route as RouteKey].permission) return true;
  return !!context?.menus.some(menu => menu.route === route || menu.children.some(child => child.route === route));
}

/** 只重排已经过受控路由和动作过滤的菜单，不构造业务权限或空的管理分组。 */
export function navigation(context: AccessContext | null): Menu[] {
  if (!context) return [{ route: "Overview", title: "工作台", order: 10, children: [] }];
  const business = (menu: Menu) => menu.route === "ProductManagement" || menu.route === "WarehouseManagement";
  return context.menus.flatMap(menu => {
    if (menu.route === "Overview") return [{ ...menu, title: "工作台" }];
    if (menu.route !== "SystemManagement") return [menu];
    const children = menu.children.filter(item => !business(item));
    const entries = menu.children.filter(business);
    if (children.length) entries.push({ ...menu, children });
    return entries;
  });
}
