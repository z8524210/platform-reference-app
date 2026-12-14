import { AuthError } from "./auth.ts";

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
export function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export function readData(status: number, body: unknown): unknown {
  if (status === 204) return null;
  if (status >= 200 && status < 300 && object(body) && body.code === "0") return body.data;
  // 只展示统一错误响应中的公开消息，绝不传递含请求明文的 Axios 异常。
  const code = object(body) && typeof body.code === "string" && /^[A-Z][A-Z_0-9]{1,80}$/.test(body.code) ? body.code : "";
  const detail = code && object(body) && typeof body.message === "string" ? body.message : "";
  // 策略冲突已有具体处理方法，保留角色和状态，省去重复的通用文案。
  if (status === 409 && code === "REFERENCE_POLICY_CONFLICT" && detail) throw new AuthError(detail, status);
  const messages: Record<number, string> = {
    400: "请核对输入资料。", 401: "当前认证未通过。", 403: "当前操作未获授权。",
    404: "记录已不存在。", 409: "数据存在冲突，请刷新后核对。", 429: "请求过于频繁，请稍后再试。"
  };
  throw new AuthError([messages[status] ?? (status >= 500 ? "服务暂不可用。" : "服务响应异常。"), detail, code].filter(Boolean).join(" "), status);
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
        if (!needed || permissions.includes(needed)) output.push({ route, title: node.title, order: node.order, children: [] });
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
