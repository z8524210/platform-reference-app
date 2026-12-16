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

/** 名称、编码各自匹配，展示用的中点不参与检索。仅路径命中时排在直接命中之后。 */
function organizationMatch(term: string, node: Choice, path: string) {
  if (node.name.toLowerCase().includes(term) || node.code.toLowerCase().includes(term)) return "direct";
  if (path.toLowerCase().replaceAll(" / ", "/").includes(term.replace(/\s*\/\s*/g, "/"))) return "path";
}

/** 管理列表与树使用同一状态。自身停用时优先展示本节点的停用事实。 */
export function organizationStatus(node: OrganizationNode) {
  return !node.enabled ? "停用" : node.effective ? "启用" : "上级已停用";
}

export type OrganizationStatus = ReturnType<typeof organizationStatus>;
export interface OrganizationEntry {
  node: OrganizationNode;
  path: string;
  parent?: OrganizationEntry;
}

/** 只从本次校验过的管理树派生路径。保留原节点供展开和定位，不替换移动组织的合法候选。 */
export function organizationDirectory(roots: OrganizationNode[]) {
  const entries = new Map<string, OrganizationEntry>();
  function visit(node: OrganizationNode, parent?: OrganizationEntry) {
    const entry = { node, parent, path: parent ? parent.path + " / " + node.name : node.name };
    entries.set(node.id, entry);
    for (const child of node.children) visit(child, entry);
  }
  for (const root of roots) visit(root);
  return entries;
}

/** 状态与关键词取交集。按整树的遍历顺序分组，父节点未命中时仍保留后代的完整路径。 */
export function organizationMatches(directory: ReadonlyMap<string, OrganizationEntry>, keyword: string,
  status: OrganizationStatus | "") {
  const term = keyword.trim().toLowerCase();
  const direct: OrganizationEntry[] = [];
  const viaPath: OrganizationEntry[] = [];
  for (const entry of directory.values()) {
    const { node, path } = entry;
    if (status && organizationStatus(node) !== status) continue;
    const match = organizationMatch(term, node, path);
    if (match) (match === "direct" ? direct : viaPath).push(entry);
  }
  return direct.concat(viaPath);
}

/** 只在获准树内检索。名称和编码命中优先，路径命中随后，同一节点只列一次。 */
export function searchOrganizations(options: OrganizationOption[], keyword: string) {
  const term = keyword.trim().toLowerCase();
  if (!term) return options;
  const direct: OrganizationOption[] = [];
  const viaPath: OrganizationOption[] = [];
  function visit(nodes: OrganizationOption[]) {
    for (const node of nodes) {
      const match = organizationMatch(term, node, node.path);
      if (match) (match === "direct" ? direct : viaPath).push({ ...node, children: [] });
      visit(node.children);
    }
  }
  visit(options);
  return direct.concat(viaPath);
}
