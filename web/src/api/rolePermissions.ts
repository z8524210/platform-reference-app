import type { Permission, Role } from "./administration.ts";
import { permissionMeta, matchesPermission, type PermissionDirectory } from "./permissionDirectory.ts";

export type PermissionView = "已配置及可添加" | "仅已配置" | "全部获准目录";
export const permissionViews: PermissionView[] = ["已配置及可添加", "仅已配置", "全部获准目录"];

/** 关系决定是否绑定。若两次读取对同一权限的身份或策略有分歧，暂停合并，保留独立的关系事实。 */
export function directoryConflict(bound: Permission[], directory: Pick<PermissionDirectory, "rows" | "complete">) {
  const ids = new Map(directory.rows.map(row => [row.id, row]));
  const codes = new Map(directory.rows.map(row => [row.code, row.id]));
  return bound.some(row => {
    const found = ids.get(row.id);
    if (!found) return directory.complete || codes.has(row.code);
    return row.code !== found.code || row.name !== found.name || row.enabled !== found.enabled ||
      row.sensitive !== found.sensitive || row.delegable !== found.delegable;
  });
}

export function permissionGroups(rows: Permission[]) {
  const groups = new Map<string, Permission[]>();
  const order = (row: Permission) => permissionMeta(row.code).order;
  for (const row of [...rows].sort((a, b) => order(a) - order(b))) {
    const { module } = permissionMeta(row.code);
    if (!groups.has(module)) groups.set(module, []);
    groups.get(module)!.push(row);
  }
  return Array.from(groups, ([module, items]) => ({ module, items }));
}

export function filterBindings(bound: Permission[], directory: PermissionDirectory | undefined,
  view: PermissionView, module: string, keyword: string, exactCode = "") {
  const configured = new Set(bound.map(row => row.id));
  const show = (row: Permission) => exactCode ? row.code === exactCode : matchesPermission(row, keyword, module);
  const visible = bound.filter(show);
  const hidden = bound.filter(row => !show(row));
  const outside = permissionGroups(hidden).map(group => group.module).join("、");
  const choices = view === "仅已配置" ? [] : directory?.rows.filter(row => !configured.has(row.id) && show(row)) ?? [];
  const available = choices.filter(row => view === "全部获准目录" || (row.enabled && row.delegable));
  const codes = new Set(bound.map(row => row.code));
  const groups = permissionGroups([...visible, ...available]).map(group => ({
    ...group, query: missingQuery(group.items.filter(row => configured.has(row.id)), codes)
  }));
  return {
    groups, configured, shown: visible.length,
    hidden: hidden.length, outside, restrictedMatches: choices.length - available.length
  };
}

/** 仅提示已核对过页面入口的业务动作，不推断员工其他角色或资源范围。 */
export function relatedQuery(row: Permission, codes: ReadonlySet<string> = new Set()) {
  const { kind, module } = permissionMeta(row.code);
  if (kind !== "业务操作") return;
  const prefix = row.code.split(":")[0];
  if (!["user", "product", "warehouse"].includes(prefix)) return;
  if (prefix === "user") {
    if (codes.has("user:read")) return;
    if (row.code === "user:update") return {
      code: "user:read", hint: "编辑还需查看全局账户完整资料，目录查询不能替代。请核对其他角色是否已提供完整读取。"
    };
    if (codes.has("user:directory:read")) return;
    return { code: "user:directory:read", hint: "本角色未提供用户管理入口。建议查询全局账户目录，请先核对其他角色是否已有任一读取权。" };
  }
  const extra = row.code === "warehouse:create" ? "新增还需全部仓库查看范围。"
    : prefix === "warehouse" ? "另请核对员工的维护范围。" : "";
  return { code: prefix + ":read", hint: "本角色未提供" + module.slice(0, -2) +
    "查询入口，请核对其他角色是否已提供。" + extra };
}

/** 同一模块只提示一次。即使查询项被筛选隐藏，也按角色的全部绑定判断。 */
export function missingQuery(items: Permission[], codes: Set<string>) {
  const queries = items.map(row => relatedQuery(row, codes));
  const query = queries.find(item => item?.code === "user:read") ?? queries.find(item => item && !codes.has(item.code));
  if (query?.code === "warehouse:read" && items.some(row => row.code === "warehouse:create") &&
    items.some(row => row.code === "warehouse:update" || row.code === "warehouse:status")) {
    return { code: query.code, hint: "本角色未提供仓库查询入口，请核对其他角色是否已提供。新增需全部仓库查看范围，修改和启停需相应维护范围。" };
  }
  return query;
}

export interface RolePermissionBinding {
  role: Role;
  permission: Permission;
  bound: Permission[];
}

/** 解除一项读取权时仅比较本角色的完整配置。其他角色可能继续提供读取，不能据此判定个人已失权。 */
export function queryRemoval(row: Permission, bound: Permission[], roleEnabled = true) {
  if (row.code === "user:directory:read" || row.code === "user:read") {
    const remaining = new Map(bound.filter(item => item.code !== row.code).map(item => [item.code, item]));
    const notes: string[] = [];
    if (!roleEnabled) notes.push("本角色已停用，以下说明按重新启用后的配置核对。");
    const full = row.code === "user:read";
    if (full) notes.push("本角色不再提供全局账户完整资料（含联系方式）。");
    if (remaining.has("user:read")) {
      notes.push("本角色保留完整资料读取，仍可进入用户管理、查询目录和查看详情。");
    } else if (remaining.has("user:directory:read")) {
      notes.push("本角色保留目录查询，仍可进入用户管理。");
    } else {
      notes.push("本角色不再提供用户管理入口，成员可能无法进入。");
    }
    const reset = remaining.get("user:reset-password");
    if (reset) notes.push(reset.enabled ? "保留密码重置权限，仍须核对目标账户是否允许重置。"
      : "保留密码重置配置，该功能已停用。");
    notes.push(full ? "未从其他角色获得完整读取的成员将无法查看详情和编辑资料。"
      : "请核对其他角色提供的权限和成员实际可用的功能。");
    return notes.join("\n");
  }
  const remaining = bound.filter(item => relatedQuery(item)?.code === row.code);
  return remaining.length ? "本角色仍保留" + remaining.map(item => item.name).join("、") +
    "，员工可能无法进入对应页面。请核对其他角色是否提供查询权限。" : "";
}
