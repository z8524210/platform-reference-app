import { object } from "./access.ts";
import { items, malformed, validId } from "./administration.ts";
import { choice, type Choice } from "./catalog.ts";

export const selectionLimit = 100;
export const creationRule = "新增仓库需有仓库查询和新增权限，查看范围须选“全部仓库”。无需分配维护范围，实际新增时须选择有效组织。";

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
  if (scope.mode === "NONE") return "未分配";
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

/** 仅按服务端核实的前后资格说明影响。隐藏或未知的结果不能当作没有资格。 */
export function creationMessage(impact: ScopeImpact, employee: string) {
  const { creationBefore: before, creationAfter: after } = impact;
  if (before === null || after === null) {
    return { title: "暂时无法核实新增仓库资格的变化。", detail: "请由有权核对角色和仓库授权的管理员确认。" };
  }
  if (before === after) {
    return { title: after ? "仍具备新增仓库资格，实际新增时须选择有效组织。" : "仍不具备新增仓库资格。" };
  }
  if (after) {
    return {
      title: `保存后，${employee}将获得新增仓库资格。`,
      detail: "员工已有仓库查询和新增权限，本次又将查看范围扩大到全部仓库。若员工不负责新增仓库，请先核对其角色。实际新增时仍须选择有效组织。"
    };
  }
  return {
    title: `保存后，${employee}将失去新增仓库资格。`,
    detail: "查看范围将不再覆盖全部仓库（含未来新增）。请确认新增仓库的工作已交接。"
  };
}

/** 独立验证服务端本次核对的员工、版本与两类范围，不能仅凭指纹的格式放行。 */
export function verifiedScope(value: unknown, subjectId: string) {
  if (!object(value) || value.subjectId !== subjectId) throw malformed();
  return warehouseScope(value);
}

export function verifiedImpact(value: unknown, subjectId: string, expected: ScopeChange) {
  if (!object(value) || value.subjectId !== subjectId) throw malformed();
  const proposal = scopeChange(value.proposal);
  if (proposal.version !== expected.version || !sameRanges(proposal, expected)) throw malformed();
  return scopeImpact(value);
}
