import { rangeDifference, type ScopeMode, type ScopeRange } from "../../api/warehouseScope.ts";
import type { Choice } from "../../api/catalog";

/** 停用账户按最近一次核实的两项范围分别限制，草稿删减后允许重新勾回原有仓库。 */
export function allowsMode(saved: ScopeRange, mode: ScopeMode) {
  return mode === "NONE" || saved.mode === "ALL" || saved.mode === mode;
}

export function allowsWarehouse(saved: ScopeRange, id: string) {
  return saved.mode === "ALL" || saved.warehouseIds.includes(id);
}

export function withinRange(saved: ScopeRange, proposed: ScopeRange) {
  if (!allowsMode(saved, proposed.mode)) return false;
  const diff = rangeDifference(saved, proposed);
  return !diff.allAdded && !diff.added.length;
}

/** 保持原名单顺序与最新名称，另列冲突后保留的旧草稿仓库，以便移除。 */
export function savedWarehouses(saved: Choice[], draft: Choice[]) {
  const ids = new Set(saved.map(item => item.id));
  return [...saved, ...draft.filter(item => !ids.has(item.id))];
}

/** 核对保留草稿时，只更新同 ID、同编码的显示名称，不增减草稿范围。 */
export function refreshNames(draft: Choice[], latest: Choice[]) {
  const byId = new Map(latest.map(item => [item.id, item]));
  return draft.map(item => {
    const current = byId.get(item.id);
    return current?.code === item.code ? current : item;
  });
}
