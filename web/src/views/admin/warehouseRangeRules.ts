import { rangeDifference, type ScopeMode, type ScopeRange, type WarehouseScope } from "../../api/warehouseScope.ts";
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

type Field = "read" | "write";
export type SpecifiedLists = Partial<Record<Field, Choice[]>>;

/** 先计算切换结果，用户确认收缩后才同时更新两项范围。未选过与主动清空分开处理。 */
export function planMode(draft: WarehouseScope, lists: SpecifiedLists, field: Field, mode: ScopeMode) {
  const saved = { ...lists };
  for (const key of ["read", "write"] as const) {
    const range = draft[key];
    if (range.mode === "SPECIFIED") {
      saved[key] = draft.warehouses.filter(item => range.warehouseIds.includes(item.id));
    }
  }
  const fallback = field === "read" && draft.write.mode === "SPECIFIED" ? saved.write : undefined;
  const recalled = mode === "SPECIFIED" ? saved[field] ?? fallback ?? [] : [];
  const next = { mode, warehouseIds: recalled.map(item => item.id) };
  const read = field === "read" ? next : draft.read;
  let write = field === "write" ? next : draft.write;
  const choices = savedWarehouses(draft.warehouses, recalled);
  const outside = choices.filter(item => write.warehouseIds.includes(item.id) && !allowsWarehouse(read, item.id));
  let warning = "";
  if (read.mode === "NONE" && write.mode !== "NONE") {
    warning = "取消所有仓库查看范围时，维护范围也将全部取消。";
    write = { mode: "NONE", warehouseIds: [] };
  } else if (read.mode === "SPECIFIED" && write.mode === "ALL") {
    warning = "从查看全部改为指定仓库，无法保留全部维护范围。将清空维护范围，请在选定查看仓库后重新勾选维护。";
    write = { mode: "NONE", warehouseIds: [] };
  } else if (outside.length) {
    const names = outside.map(item => item.name + " · " + item.code).join("、");
    warning = "以下仓库不在查看范围内，将从维护范围移除：" + names + "。";
    write = { mode: "SPECIFIED", warehouseIds: write.warehouseIds.filter(id => allowsWarehouse(read, id)) };
  }
  const warehouses = choices.filter(item => read.warehouseIds.includes(item.id) || write.warehouseIds.includes(item.id));
  return { read, write, warehouses, saved, warning };
}
