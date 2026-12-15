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
export interface OrganizationChoice extends Choice {
  parentId: string | null;
}
export interface Organization extends RecordView, OrganizationChoice {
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

function parentId(value: unknown) {
  if (value === null) return null;
  if (!validId(value)) throw malformed();
  return value;
}

/** 仅对本次已获准的节点建树。保留同级顺序，整批校验，不截断或将孤立节点提升为根。 */
function checkedTree<T extends OrganizationChoice & { children: T[] }>(
  rows: T[], visit: (node: T, parent?: T) => void
) {
  if (rows.length > 4096) throw malformed();
  const nodes = new Map<string, T>();
  for (const row of rows) {
    if (nodes.has(row.id)) throw malformed();
    nodes.set(row.id, row);
  }
  const roots: T[] = [];
  for (const node of nodes.values()) {
    if (!node.parentId) roots.push(node);
    else {
      const parent = nodes.get(node.parentId);
      if (!parent) throw malformed();
      parent.children.push(node);
    }
  }
  let visited = 0;
  function walk(node: T, depth: number, parent?: T) {
    if (depth > 64) throw malformed();
    visited++;
    visit(node, parent);
    for (const child of node.children) walk(child, depth + 1, node);
  }
  for (const root of roots) walk(root, 1);
  if (visited !== nodes.size) throw malformed();
  return roots;
}

/** 组织管理的节点携带状态，任一祖先停用时禁用整条分支。 */
export function organizationTree(value: unknown): OrganizationNode[] {
  const rows = items(value, (row): OrganizationNode => {
    if (!object(row) || typeof row.sortOrder !== "number" || !Number.isSafeInteger(row.sortOrder)) throw malformed();
    return { ...recordView(row), parentId: parentId(row.parentId), sortOrder: row.sortOrder, children: [], effective: false };
  });
  return checkedTree(rows, (node, parent) => {
    node.effective = node.enabled && (!parent || parent.effective);
  });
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

export interface OrganizationOption extends OrganizationChoice {
  label: string;
  path: string;
  children: OrganizationOption[];
}

/** 由过滤后的合法集合重新连边，避免搜索或展开时带出原节点上已排除的子树。 */
export function organizationOptions(choices: OrganizationChoice[]) {
  const nodes = choices.map(({ id, code, name, parentId }): OrganizationOption => ({
    id, code, name, parentId, label: name + " · " + code, path: "", children: []
  }));
  return checkedTree(nodes, (node, parent) => {
    node.path = parent ? parent.path + " / " + node.name : node.name;
  });
}

/** 仓库办理只解码专用候选。旧响应缺少 parentId 时不能推测组织层级。 */
export function warehouseOrganizations(value: unknown) {
  return organizationOptions(items(value, (row): OrganizationChoice => {
    if (!object(row)) throw malformed();
    return { ...choice(row), parentId: parentId(row.parentId) };
  }));
}

export function findOrganization(options: OrganizationOption[], id: string): OrganizationOption | undefined {
  for (const option of options) {
    if (option.id === id) return option;
    const child = findOrganization(option.children, id);
    if (child) return child;
  }
}

/** 名称和上级路径按展示顺序匹配，编码忽略大小写，最终仍以唯一字符串 ID 选中。 */
export function matchesOrganization(keyword: string, label: string, path: string) {
  const search = keyword.trim().toLowerCase();
  return label.toLowerCase().includes(search)
    || path.toLowerCase().replaceAll(" / ", "/").includes(search.replace(/\s*\/\s*/g, "/"));
}

/** 只在获准树内检索。名称和编码命中优先，路径命中随后，同一节点只列一次。 */
export function searchOrganizations(options: OrganizationOption[], keyword: string) {
  const term = keyword.trim().toLowerCase();
  if (!term) return options;
  const direct: OrganizationOption[] = [];
  const viaPath: OrganizationOption[] = [];
  function visit(nodes: OrganizationOption[]) {
    for (const node of nodes) {
      if (matchesOrganization(term, node.label, node.path)) {
        const results = node.label.toLowerCase().includes(term) ? direct : viaPath;
        results.push({ ...node, children: [] });
      }
      visit(node.children);
    }
  }
  visit(options);
  return direct.concat(viaPath);
}
