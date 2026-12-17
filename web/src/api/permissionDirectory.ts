import { items, malformed, page, permission, type Permission } from "./administration.ts";
import { AuthError, object } from "./feedback.ts";
import { creationRule } from "./warehouseScope.ts";

// 只给展示项分组、排序；动作资格及策略始终由当前服务端响应提供。
const groups = [
  { category: "组织与权限", module: "用户管理", query: ["user:directory:read", "user:read"],
    business: ["user:create", "user:update", "user:disable", "user:restore", "user:reset-password"],
    management: ["user:role:manage"] },
  { category: "组织与权限", module: "角色管理", query: "role:read", business: [],
    management: ["role:create", "role:update", "role:enable", "role:disable", "role:permission:manage"] },
  { category: "组织与权限", module: "权限管理", query: "permission:read", business: [],
    management: ["permission:status:manage", "permission:policy:manage"] },
  { category: "组织与权限", module: "组织管理", query: "organization:read", business: [], management: ["organization:manage"] },
  { category: "基础资料", module: "商品管理", query: "product:read",
    business: ["product:create", "product:update", "product:status"], management: [] },
  { category: "基础资料", module: "仓库管理", query: "warehouse:read",
    business: ["warehouse:create", "warehouse:update", "warehouse:status"], management: ["warehouse:scope:manage"] }
];
const other = { module: "其他权限", kind: "未分类", order: Number.MAX_SAFE_INTEGER };
export const permissionModules = [...groups.map(group => group.module), other.module];
// 仅用于浏览。分类、选中模块及页码均不参与权限判断或写请求。
export const permissionCategories = Array.from(new Set(groups.map(group => group.category)), name => ({
  name, modules: groups.filter(group => group.category === name).map(group => group.module)
}));
export function inModule(name: string, selected: string) {
  return !selected || name === selected ||
    permissionCategories.some(group => group.name === selected && group.modules.includes(name));
}

const metadata = new Map<string, typeof other>();
for (const { module, query, business, management } of groups) {
  for (const code of [query].flat()) metadata.set(code, { module, kind: "进入与查询", order: metadata.size });
  for (const code of business) metadata.set(code, { module, kind: "业务操作", order: metadata.size });
  for (const code of management) metadata.set(code, { module, kind: "系统管理", order: metadata.size });
}

export function permissionMeta(code: string) {
  return metadata.get(code) ?? other;
}

// 存量目录可能仍用单范围说明。仓库条件与 WP01 的查看、维护双范围保持一致。
const accountRules = new Map([
  ["user:directory:read", "查询全局账户目录，含停用及系统账户。仅显示用户名、昵称、状态和编号。"],
  ["user:read", "查看全局账户完整资料，含联系方式、旧分页列表和目录查询。"],
  ["user:update", "编辑须同时具有全局账户完整资料读取权，且目标允许修改。"]
]);
const warehouseRules = new Map([
  ["warehouse:read", "可进入仓库管理，查看本人查看范围内的仓库。"],
  ["warehouse:create", creationRule],
  ["warehouse:update", "修改维护范围内的仓库资料和组织归属。"],
  ["warehouse:status", "启停维护范围内的仓库，停用后保留范围配置。"],
  ["warehouse:scope:manage", "需系统管理资格、仓库授权管理、用户和仓库查询权限及全部仓库查看范围。为其他非系统账户授权，无需仓库维护范围。"]
]);
export function permissionDescription(row: Permission): string {
  return accountRules.get(row.code) ?? warehouseRules.get(row.code) ?? row.description ?? "";
}

export function matchesPermission(row: Permission, keyword: string, module: string): boolean {
  const group = permissionMeta(row.code).module;
  const term = keyword.trim().toLowerCase();
  return inModule(group, module) &&
    [row.name, row.code, group, accountRules.get(row.code) ?? ""].some(value => value.toLowerCase().includes(term));
}

function checkUnique(rows: Permission[]) {
  const ids = new Set<string>();
  const codes = new Set<string>();
  for (const row of rows) {
    if (!row.code.trim() || !row.name.trim() || ids.has(row.id) || codes.has(row.code)) throw malformed();
    ids.add(row.id);
    codes.add(row.code);
  }
  return rows;
}

/** 已绑定权限由独立关系接口提供。保留已停用、不可委派及没有前端分组的项。 */
export function permissionList(value: unknown): Permission[] {
  return checkUnique(items(value, permission));
}

export const permissionPageSize = 20;
/** 按权限条数分页，跨页模块保留名称及提示，末页缩短时回到有效页。 */
export function permissionPage<T extends { items: Permission[] }>(groups: T[], page: number, size: number) {
  const total = groups.reduce((count, group) => count + group.items.length, 0);
  if (total <= size) return { groups, total, number: 1 };
  const number = Math.max(1, Math.min(page, Math.ceil(total / size)));
  const start = (number - 1) * size;
  let offset = 0;
  const visible: T[] = [];
  for (const group of groups) {
    const from = Math.max(0, start - offset);
    const to = start + size - offset;
    if (to <= 0) break;
    if (from < group.items.length) visible.push({ ...group, items: group.items.slice(from, to) });
    offset += group.items.length;
  }
  return { groups: visible, total, number };
}

const aggregateLimit = 5 * permissionPageSize;
type Read = (path: string, signal: AbortSignal, afterSave?: boolean) => Promise<unknown>;
export interface PermissionDirectory {
  rows: Permission[];
  total: number;
  number: number;
  complete: boolean;
}

/** 仅在本次目录读取全部通过一致性检查后提供全目录搜索。多页读取不提供事务快照。 */
export async function loadPermissionDirectory(read: Read, signal: AbortSignal, current = 1,
  afterSave = false): Promise<PermissionDirectory> {
  const incomplete = () => new AuthError("权限目录有变化或分页不完整，请刷新后重新核对。");
  async function load(number: number) {
    signal.throwIfAborted();
    const raw = await read(`/admin/permissions?pageNumber=${number}&pageSize=${permissionPageSize}`, signal, afterSave);
    signal.throwIfAborted();
    const result = page(raw, permission);
    const expected = Math.min(permissionPageSize, result.totalItems - (number - 1) * permissionPageSize);
    if (!object(raw) || !object(raw.request) || raw.request.pageNumber !== number ||
        raw.request.pageSize !== permissionPageSize || expected !== result.items.length ||
        (number > 1 && !expected)) throw incomplete();
    return result;
  }

  if (!Number.isSafeInteger(current) || current <= 0) throw incomplete();
  const first = await load(current);
  const total = first.totalItems;
  // 超限后只浏览用户指定的真实页，既不预取其余页，也不把本页当全量。
  if (total > aggregateLimit) {
    return { rows: checkUnique(first.items), total, number: current, complete: false };
  }
  const rows: Permission[] = [];
  for (let number = 1; number <= Math.ceil(total / permissionPageSize); number++) {
    const result = number === current ? first : await load(number);
    if (result.totalItems !== total) throw incomplete();
    rows.push(...result.items);
  }
  if (rows.length !== total) throw incomplete();
  return { rows: checkUnique(rows), total, number: 1, complete: true };
}
