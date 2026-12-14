import { object } from "./access.ts";
import { items, malformed, validId } from "./administration.ts";
import { choice, type Choice } from "./catalog.ts";

export const selectionLimit = 100;
export const creationRule = "集中建档需有仓库查看和新增权限、全部仓库查看范围及有效所属组织，无需全部仓库维护范围。";

export type ScopeMode = "NONE" | "SPECIFIED" | "ALL";
export interface ScopeRange {
  mode: ScopeMode;
  warehouseIds: string[];
}
export interface ScopeChange {
  read: ScopeRange;
  write: ScopeRange;
  version: string;
}
export interface WarehouseScope extends ScopeChange { warehouses: Choice[] }
export interface ScopeImpact {
  changed: boolean;
  requiresCheck: boolean;
  sensitive: string[];
  fingerprint: string;
  creationBefore: boolean | null;
  creationAfter: boolean | null;
}

const longId = (id: unknown): id is string => validId(id) && id.length <= 19 && BigInt(id) <= 9223372036854775807n;

function range(value: unknown): ScopeRange {
  if (!object(value) || (value.mode !== "ALL" && value.mode !== "NONE" && value.mode !== "SPECIFIED") ||
      !Array.isArray(value.warehouseIds) || value.warehouseIds.length > selectionLimit ||
      !value.warehouseIds.every(longId) || new Set(value.warehouseIds).size !== value.warehouseIds.length ||
      (value.mode === "SPECIFIED") !== (value.warehouseIds.length > 0)) throw malformed();
  return { mode: value.mode, warehouseIds: [...value.warehouseIds] };
}

/** 授权版本与业务 ID 全程保留十进制字符串，单范围旧协议及不完整的选择不能成为提交快照。 */
export function scopeChange(value: unknown): ScopeChange {
  if (!object(value) || (value.version !== "0" && !longId(value.version))) throw malformed();
  const read = range(value.read);
  const write = range(value.write);
  if (read.mode !== "ALL" && (write.mode === "ALL" || write.warehouseIds.some(id => !read.warehouseIds.includes(id)))) {
    throw malformed();
  }
  return { read, write, version: value.version };
}

export function warehouseScope(value: unknown): WarehouseScope {
  if (!object(value)) throw malformed();
  const change = scopeChange(value);
  if (change.version === "0" && change.read.mode !== "NONE") throw malformed();
  const warehouses = items(value.warehouses, choice);
  const ids = new Set([...change.read.warehouseIds, ...change.write.warehouseIds]);
  if (ids.size !== warehouses.length || !warehouses.every(item => ids.delete(item.id))) throw malformed();
  return { ...change, warehouses };
}

const optionalFlag = (value: unknown): value is boolean | null => typeof value === "boolean" || value === null;

export function scopeImpact(value: unknown): ScopeImpact {
  if (!object(value) || typeof value.changed !== "boolean" || typeof value.requiresCheck !== "boolean" ||
      !Array.isArray(value.sensitive) || !value.sensitive.every(action => typeof action === "string") ||
      typeof value.fingerprint !== "string" || !/^[a-f0-9]{64}$/.test(value.fingerprint) ||
      !optionalFlag(value.creationBefore) || !optionalFlag(value.creationAfter)) throw malformed();
  return {
    changed: value.changed, requiresCheck: value.requiresCheck, sensitive: value.sensitive, fingerprint: value.fingerprint,
    creationBefore: value.creationBefore, creationAfter: value.creationAfter
  };
}

export function rangeLabel(scope: ScopeRange) {
  if (scope.mode === "NONE") return "无";
  if (scope.mode === "ALL") return "全部仓库（含未来新增）";
  return "指定 " + scope.warehouseIds.length + " 个仓库";
}

/** 全部与指定互转时仅说明边界，不用当前分页猜测全仓数量和差集。 */
export function rangeDifference(before: ScopeRange, after: ScopeRange) {
  const added = before.mode === "ALL" ? [] : after.warehouseIds.filter(id => !before.warehouseIds.includes(id));
  const removed = after.mode === "ALL" ? [] : before.warehouseIds.filter(id => !after.warehouseIds.includes(id));
  const allAdded = before.mode !== "ALL" && after.mode === "ALL";
  const allRemoved = before.mode === "ALL" && after.mode !== "ALL";
  return { added, removed, allAdded, allRemoved, changed: allAdded || allRemoved || !!added.length || !!removed.length };
}

export function sameRanges(left: ScopeChange, right: ScopeChange) {
  return !rangeDifference(left.read, right.read).changed && !rangeDifference(left.write, right.write).changed;
}

export function creationMessage(impact: ScopeImpact) {
  const { creationBefore: before, creationAfter: after } = impact;
  if (before === null || after === null) return "新增仓库资格尚未核实，请由有权人员核对岗位和权限。";
  if (before && !after) return "将不再满足集中建档的授权条件。请确认建档职责已交接。";
  if (!before && after) return "将满足集中建档的授权条件。请确认员工承担建档职责，实际新增时仍须选择有效组织。";
  return after ? "仍满足集中建档的授权条件，实际新增时仍须选择有效组织。" : "当前和调整后均未满足集中建档的授权条件。";
}
