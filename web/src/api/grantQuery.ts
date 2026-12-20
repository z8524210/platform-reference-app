import type { Action } from "./grantProtocol.ts";

// 筛选、明细及停止确认沿用同一方向和名称。操作权限仍按当前身份单独判断。
export const verbs: Record<Action, string> = {
  ASSIGN_ROLE: "授予角色", REVOKE_ROLE: "解除角色",
  BIND_PERMISSION: "添加权限", UNBIND_PERMISSION: "解除权限",
  ENABLE_ROLE: "启用角色", DISABLE_ROLE: "停用角色",
  ENABLE_PERMISSION: "启用权限", DISABLE_PERMISSION: "停用权限"
};

export type GrantFilter = Readonly<{ from?: string; to?: string; action?: Action }>;
export type GrantQuery = GrantFilter & (
  { mode: "fast"; position: "first" | "after" } |
  { mode: "exact"; page: string }
);
export const SEARCH = "/admin/grants/v1/operations/search";
export const PAGE_SIZE = 20;
// 只限制可查页码。真实总量、总页数和缩小条件后的统计都按保留期内可见结果计算。
export const MAX_BROWSE_PAGE = 50n;
export const browsePages = (pages: bigint) => pages > MAX_BROWSE_PAGE ? MAX_BROWSE_PAGE : pages;
export const MAX_TOTAL = 9223372036854775807n;
export const pageCountFor = (count: bigint) => (count + BigInt(PAGE_SIZE - 1)) / BigInt(PAGE_SIZE);
const maxPage = pageCountFor(MAX_TOTAL);

/** 部署地日历不转换浏览器时区。拒绝由 Date 自动进位的错误月份和日期。 */
export function validGrantDate(value: string) {
  if (!/^[1-9]\d{3}-\d\d-\d\d$/.test(value)) return false;
  const date = new Date(value + "T00:00:00Z");
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

export function sameFilter(a: GrantFilter, b: GrantFilter) {
  return a.from === b.from && a.to === b.to && a.action === b.action;
}

export function validGrantFilter(filter: GrantFilter) {
  const { from, to, action } = filter;
  return Object.keys(filter).every(key => ["from", "to", "action"].includes(key)) &&
    (from === undefined || validGrantDate(from)) && (to === undefined || validGrantDate(to)) &&
    (from === undefined || to === undefined || from <= to) &&
    (action === undefined || Object.hasOwn(verbs, action));
}

export function validGrantPage(value: string) {
  return /^[1-9]\d{0,17}$/.test(value) && BigInt(value) <= maxPage;
}

/** 始终只取有界窗口。允许原页已经消失，此时保留有效入口，但不把末页冒充当前页。 */
export function grantPageButtons(current: bigint, pages: bigint) {
  if (pages < 1n) return [];
  const center = current > pages ? pages : current;
  const start = center < 3n ? 1n : center + 1n >= pages ? pages - 2n : center - 1n;
  const numbers = new Set([1n]);
  const end = pages <= 7n ? pages : start + 2n;
  for (let n = pages <= 7n ? 1n : start; n <= end; n++) numbers.add(n);
  numbers.add(pages);
  return [...numbers].map((number, i, all) => ({
    number, gap: i > 0 && number - all[i - 1] > 1n,
    nearby: number >= start && number < start + 3n
  }));
}

/** 传输层也核对组合及重复字段，避免把目录偏好或定位头带到不对应的入口。 */
export function validGrantSearch(path: string, after?: boolean) {
  if (!path.startsWith(SEARCH + "?")) return false;
  const raw = path.slice(SEARCH.length + 1);
  const params = new URLSearchParams(raw);
  const keys = new Set<string>();
  let valid = params.toString() === raw;
  params.forEach((_, key) => {
    if (keys.has(key) || !["mode", "from", "to", "action", "position", "page"].includes(key)) valid = false;
    keys.add(key);
  });
  const { mode, position, page, ...filter } = Object.fromEntries(params);
  if (!valid || !validGrantFilter(filter)) return false;
  if (mode === "exact") {
    return !after && position === undefined && validGrantPage(page ?? "") && BigInt(page) <= MAX_BROWSE_PAGE;
  }
  return mode === "fast" && page === undefined &&
    (position === "first" || position === "after") && (after === undefined || after === (position === "after"));
}

export function grantSearchPath(query: GrantQuery) {
  return SEARCH + "?" + new URLSearchParams(query);
}
