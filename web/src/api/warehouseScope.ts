import { object } from "./access.ts";
import { items, malformed, validId } from "./administration.ts";
import { choice, version, type Choice } from "./catalog.ts";

export const scopeLabels = { NONE: "无仓库权限", SPECIFIED: "指定仓库", ALL: "全部仓库" } as const;
export const selectionLimit = 100;
export type ScopeMode = keyof typeof scopeLabels;

export interface ScopeChange {
  mode: ScopeMode;
  warehouseIds: string[];
  version: number;
}
export interface WarehouseScope extends ScopeChange { warehouses: Choice[] }
export interface ScopeImpact {
  changed: boolean;
  requiresCheck: boolean;
  sensitive: string[];
  fingerprint: string;
}

export function warehouseScope(value: unknown): WarehouseScope {
  if (!object(value) || (value.mode !== "ALL" && value.mode !== "NONE" && value.mode !== "SPECIFIED") ||
      !Array.isArray(value.warehouseIds) || !value.warehouseIds.every(validId)) throw malformed();
  const warehouses = items(value.warehouses, choice);
  const ids = new Set(value.warehouseIds);
  // 不能把漏掉名称、重复条目或截断的快照作为下一次编辑的完整基线。
  if (ids.size !== value.warehouseIds.length || ids.size !== warehouses.length || ids.size > selectionLimit ||
      (value.mode === "SPECIFIED") !== (ids.size > 0) || !warehouses.every(item => ids.delete(item.id))) throw malformed();
  return { mode: value.mode, warehouseIds: value.warehouseIds, version: version(value.version), warehouses };
}

export function scopeChange(mode: ScopeMode, selected: Choice[], revision: number): ScopeChange {
  // 切换时保留当前编辑的选择，只有明确指定才提交明细。勾选全部当前仓库也不代表委派未来新仓。
  const warehouseIds = mode === "SPECIFIED" ? selected.map(item => item.id) : [];
  if ((mode === "SPECIFIED" && !warehouseIds.length) || warehouseIds.length > selectionLimit ||
      warehouseIds.some(id => !validId(id)) || new Set(warehouseIds).size !== warehouseIds.length) throw malformed();
  return { mode, warehouseIds, version: version(revision) };
}

export function scopeImpact(value: unknown): ScopeImpact {
  if (!object(value) || typeof value.changed !== "boolean" || typeof value.requiresCheck !== "boolean" ||
      !Array.isArray(value.sensitive) || !value.sensitive.every(action => typeof action === "string") ||
      typeof value.fingerprint !== "string" || !/^[a-f0-9]{64}$/.test(value.fingerprint)) throw malformed();
  return { changed: value.changed, requiresCheck: value.requiresCheck, sensitive: value.sensitive, fingerprint: value.fingerprint };
}
