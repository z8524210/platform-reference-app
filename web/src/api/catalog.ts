import { object } from "./access.ts";
import { items, malformed, optionalText, validId } from "./administration.ts";

export interface Choice {
  id: string;
  code: string;
  name: string;
}
interface RecordView extends Choice {
  version: number;
  enabled: boolean;
  description: string | null;
}
export interface Product extends RecordView { unit: string }
export interface Warehouse extends RecordView {
  canEdit: boolean;
  canToggle: boolean;
  organizationId: string;
  organizationName: string;
  address: string | null;
}
export interface Organization extends RecordView {
  parentId: string | null;
  sortOrder: number;
}
export interface OrganizationNode extends Organization {
  children: OrganizationNode[];
  effective: boolean;
}

export function choice(value: unknown): Choice {
  if (!object(value) || !validId(value.id) || typeof value.code !== "string" || typeof value.name !== "string") throw malformed();
  return { id: value.id, code: value.code, name: value.name };
}

export function version(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) throw malformed();
  return value;
}

function recordView(row: Record<string, unknown>): RecordView {
  const revision = version(row.version);
  if (!revision || typeof row.enabled !== "boolean" || !optionalText(row.description)) throw malformed();
  return { ...choice(row), version: revision, enabled: row.enabled, description: row.description };
}

export function product(value: unknown): Product {
  if (!object(value) || typeof value.unit !== "string") throw malformed();
  return { ...recordView(value), unit: value.unit };
}

export function warehouse(value: unknown): Warehouse {
  if (!object(value) || !validId(value.organizationId) || typeof value.organizationName !== "string" ||
      !optionalText(value.address) || typeof value.canEdit !== "boolean" || typeof value.canToggle !== "boolean") throw malformed();
  return { ...recordView(value), canEdit: value.canEdit, canToggle: value.canToggle,
    organizationId: value.organizationId, organizationName: value.organizationName, address: value.address };
}

function organization(value: unknown): Organization {
  if (!object(value) || (value.parentId !== null && !validId(value.parentId)) ||
      typeof value.sortOrder !== "number" || !Number.isSafeInteger(value.sortOrder)) throw malformed();
  return { ...recordView(value), parentId: typeof value.parentId === "string" ? value.parentId : null, sortOrder: value.sortOrder };
}

/** 保留接口给出的同级顺序。孤立节点、重复 ID 或环都不能当作可用的组织树。 */
export function organizationTree(value: unknown): OrganizationNode[] {
  const nodes = new Map<string, OrganizationNode>();
  for (const row of items(value, organization)) {
    if (nodes.has(row.id)) throw malformed();
    nodes.set(row.id, { ...row, children: [], effective: false });
  }
  const roots: OrganizationNode[] = [];
  for (const node of nodes.values()) {
    if (!node.parentId) roots.push(node);
    else {
      const parent = nodes.get(node.parentId);
      if (!parent) throw malformed();
      parent.children.push(node);
    }
  }
  const visited = [...roots];
  for (const node of visited) {
    node.effective = node.enabled && (!node.parentId || nodes.get(node.parentId)?.effective === true);
    visited.push(...node.children);
  }
  if (visited.length !== nodes.size) throw malformed();
  return roots;
}

/** 移动时排除自己和整个子树，服务端提交时仍根据最新树复核。 */
export function parentChoices(roots: OrganizationNode[], movingId?: string): OrganizationNode[] {
  const candidates: OrganizationNode[] = [];
  for (const node of roots) {
    if (node.id === movingId) continue;
    candidates.push(node, ...parentChoices(node.children, movingId));
  }
  return candidates;
}
