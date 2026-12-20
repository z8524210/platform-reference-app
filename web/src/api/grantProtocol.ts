import { accountNotice } from "./accountImpact.ts";
import { type GrantImpact, grantImpact, malformed, validId } from "./administration.ts";
import { object } from "./feedback.ts";
import { strip } from "./input.ts";
import { MAX_BROWSE_PAGE, MAX_TOTAL, PAGE_SIZE, pageCountFor, validGrantPage, type GrantQuery } from "./grantQuery.ts";

const root = "/admin/grants/v1";
export const OPS = root + "/operations";

// 同一配置的两个方向共用 resource。用户启停、权限策略和仓库范围沿用各自的协议。
const routes = [
  { path: "/admin/roles/:roleId/permissions/:permissionId", grant: "BIND_PERMISSION", withdraw: "UNBIND_PERMISSION" },
  { path: "/admin/users/:subjectId/roles/:roleId", grant: "ASSIGN_ROLE", withdraw: "REVOKE_ROLE" },
  { path: "/admin/roles/:roleId/status", grant: "ENABLE_ROLE", withdraw: "DISABLE_ROLE" },
  { path: "/admin/permissions/:permissionId/status", grant: "ENABLE_PERMISSION", withdraw: "DISABLE_PERMISSION" }
] as const;
const dimensions = ["subjectId", "roleId", "permissionId"] as const;
export type Action = (typeof routes)[number]["grant" | "withdraw"];
export interface Target {
  resource: string;
  path: string;
  method: "put" | "delete";
  target: Record<string, string>;
  action: Action;
  expected: boolean;
}
export interface Review {
  resource: string;
  action: Action;
  kind: GrantImpact["kind"];
  fingerprint: string | null;
  predecessor: string;
  preview?: GrantImpact;
  accountNotice: string;
}
export type Registration = Pick<Target, "action" | "target" | "expected"> &
  Pick<Review, "kind" | "fingerprint" | "predecessor"> & { registrationKey: string };
export type Result = "CHANGED" | "UNCHANGED" | "SAVED" | "NOT_EXECUTED" | "ROLLED_BACK" | "SEALED";
export interface Receipt {
  protocol: "grant-v1";
  operationId: string;
  action: Action;
  target: Record<(typeof dimensions)[number], string | null>;
  state: "PENDING" | "CLAIMED" | "CLOSED";
  result: Result | null;
  createdAt: string;
  expiresAt: string;
  claimedAt: string | null;
  closedAt: string | null;
}
export interface Active {
  receipt: Receipt;
  credential: string;
}

function fields(value: unknown, names: readonly string[]): value is Record<string, unknown> {
  return object(value) && Object.keys(value).length === names.length && names.every(key => Object.hasOwn(value, key));
}
function identifier(value: unknown): value is string {
  return typeof value === "string" && /^[a-f0-9]{32}$/.test(value) && value !== "0".repeat(32);
}
function ticket(value: unknown): value is string {
  return typeof value === "string" && /^[a-f0-9]{144}$/.test(value);
}

/** 根据本地已选对象和方向独立确定路径、动词和登记正文中的最小标识集。 */
export function targetFor(resource: string, expected: boolean): Target {
  if (typeof resource !== "string" || typeof expected !== "boolean") throw malformed();
  const parts = resource.split("/");
  for (const route of routes) {
    const template = route.path.split("/");
    const target: Record<string, string> = {};
    if (template.length !== parts.length || !template.every((part, index) => {
      if (!part.startsWith(":")) return part === parts[index];
      if (!validId(parts[index])) return false;
      target[part.slice(1)] = parts[index];
      return true;
    })) continue;
    const method = expected || route.path.endsWith("/status") ? "put" : "delete";
    return { resource, path: root + resource.slice("/admin".length), method, target, expected,
      action: expected ? route.grant : route.withdraw };
  }
  throw malformed();
}

function matches(value: unknown, t: Target) {
  return fields(value, dimensions) && dimensions.every(key => value[key] === (t.target[key] ?? null));
}

/** 本人找回仅能重新定位资源，不能从回执恢复执行资格。 */
export function targetFrom(row: Receipt): Target {
  const route = routes.find(item => item.grant === row.action || item.withdraw === row.action);
  if (!route || !fields(row.target, dimensions)) throw malformed();
  const resource = route.path.replace(/:(\w+)/g, (_, key: keyof Receipt["target"]) => {
    const id = row.target[key];
    if (!validId(id)) throw malformed();
    return id;
  });
  const t = targetFor(resource, route.grant === row.action);
  if (!matches(row.target, t)) throw malformed();
  return t;
}

/** 只复核预览自带事实之间的一致性。权限配置和敏感性均由服务端决定。 */
function confirmationKind(t: Target, preview: GrantImpact): Review["kind"] {
  if (!preview.sensitive.length) return "NONE";
  if (t.action === "BIND_PERMISSION") return preview.accounts === 0 ? "NOTICE" : "TEXT";
  if (t.action === "ASSIGN_ROLE" || preview.effective > 0) return "CHECK";
  return "NONE";
}

/** 扩权预览与前序必须指向同一事实。收权只收最小状态，可选披露由原入口独立核对。 */
export function review(data: unknown, t: Target): Review {
  if (!fields(data, ["protocol", "fingerprintVersion", "action", "target", "expected", "kind", "fingerprint",
        "predecessor", "preview", "ready"]) || data.protocol !== "grant-v1" ||
      data.fingerprintVersion !== "grant-account-v4" || data.ready !== true || !ticket(data.predecessor) ||
      data.action !== t.action || data.expected !== t.expected || !matches(data.target, t)) throw malformed();
  const base = { resource: t.resource, action: t.action, predecessor: data.predecessor };
  if (!t.expected) {
    if (data.preview !== null || data.kind !== "NONE" || data.fingerprint !== null) throw malformed();
    return { ...base, kind: "NONE", fingerprint: null, accountNotice: "" };
  }
  if (!fields(data.preview, ["label", "sensitive", "descriptions", "accounts", "effective", "kind",
        "fingerprint", "warehouseImpact", "accountImpact"]) ||
      !fields(data.preview.accountImpact, ["direction", "verified", "codes", "protectionMayDecrease", ...dimensions])) {
    throw malformed();
  }
  const preview = grantImpact(data.preview);
  if (data.kind !== preview.kind || data.fingerprint !== preview.fingerprint ||
      preview.kind !== confirmationKind(t, preview)) throw malformed();
  const account = accountNotice(data.preview, t.resource);
  return { ...base, kind: preview.kind, fingerprint: preview.fingerprint, preview, accountNotice: account };
}

/** 登记只带核对依据，答案留在本次明确确认的窗口中。 */
export function registration(t: Target, r: Review): Registration {
  if (t.resource !== r.resource || t.action !== r.action) throw malformed();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const registrationKey = Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
  if (!identifier(registrationKey)) throw malformed();
  return { registrationKey, action: t.action, target: t.target, expected: t.expected,
    kind: r.kind, fingerprint: r.fingerprint, predecessor: r.predecessor };
}

/** 仅首次创建且仍为待执行才返回本次发送依据。重复登记只能转查证。 */
export function registered(data: unknown, t: Target, key: string):
  { created: true; receipt: Receipt; proof: string } | { created: false; receipt: Receipt; proof?: never } {
  if (!fields(data, ["registrationKey", "created", "proof", "receipt"]) ||
      !identifier(key) || key !== data.registrationKey) throw malformed();
  const row = receipt(data.receipt, t);
  if (data.created === false && data.proof === null) return { created: false, receipt: row };
  if (data.created !== true || row.state !== "PENDING" || typeof data.proof !== "string" ||
      !/^[a-f0-9]{64}$/.test(data.proof)) throw malformed();
  return { created: true, receipt: row, proof: data.proof };
}

/** 关系 PUT 按需直接提交确认，DELETE 始终无正文，启停单独提交布尔状态。 */
export function execution(t: Target, r: Review, answer: string): unknown {
  if (t.resource !== r.resource || t.action !== r.action) throw malformed();
  const status = t.resource.endsWith("/status");
  if (r.kind === "NONE") {
    if (answer !== "") throw malformed();
    return status ? { enabled: t.expected } : undefined;
  }
  if (!t.expected || answer !== (r.kind === "TEXT" ? "我已了解该风险" : r.kind)) throw malformed();
  const confirmation = { fingerprint: r.fingerprint, answer };
  return status ? { enabled: true, confirmation } : confirmation;
}

// 主库 DATETIME(6) 无时区。按相同的日历基准比较微秒，避免浏览器时区和毫秒截断改变受理边界。
function micros(value: unknown) {
  if (typeof value !== "string" || !/^[1-9]\d{3}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?$/.test(value)) {
    throw malformed();
  }
  const [seconds, fraction = ""] = value.split(".");
  const date = new Date(seconds + "Z");
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 19) !== seconds) throw malformed();
  return BigInt(date.getTime()) * 1000n + BigInt(fraction.padEnd(6, "0"));
}

function validateState(row: Receipt, status: boolean) {
  const created = micros(row.createdAt);
  const expires = micros(row.expiresAt);
  const claimed = row.claimedAt === null ? null : micros(row.claimedAt);
  if (expires - created !== 300_000_000n || (claimed !== null && (claimed < created || claimed >= expires))) {
    throw malformed();
  }
  if (row.state === "PENDING" || row.state === "CLAIMED") {
    if (row.result !== null || row.closedAt !== null || (claimed === null) !== (row.state === "PENDING")) throw malformed();
    return;
  }
  if (row.state !== "CLOSED" || micros(row.closedAt) < (claimed ?? created)) throw malformed();
  if (row.result === "NOT_EXECUTED") return;
  if (claimed === null) throw malformed();
  if (row.result === "SEALED" || row.result === "ROLLED_BACK") return;
  if (status ? row.result !== "SAVED" : row.result !== "CHANGED" && row.result !== "UNCHANGED") throw malformed();
}

/** 仅接受本号、本方向、本对象及其合法结果。终态时间可以晚于受理截止时间。 */
export function receipt(data: unknown, t?: Target, id?: string): Receipt {
  if (!fields(data, ["protocol", "operationId", "action", "target", "state", "result",
        "createdAt", "expiresAt", "claimedAt", "closedAt"]) || data.protocol !== "grant-v1" ||
      !identifier(data.operationId) || (id !== undefined && id !== data.operationId)) throw malformed();
  const row = data as unknown as Receipt;
  const actual = targetFrom(row);
  if (t && (t.resource !== actual.resource || t.action !== actual.action)) throw malformed();
  validateState(row, actual.resource.endsWith("/status"));
  return row;
}

export function recent(data: unknown): Receipt[] {
  if (!Array.isArray(data) || data.length > PAGE_SIZE) throw malformed();
  const ids = new Set<string>();
  const pending = new Set<string>();
  let closed = false;
  return data.map(item => {
    const row = receipt(item);
    if (ids.has(row.operationId)) throw malformed();
    ids.add(row.operationId);
    if (row.state === "CLOSED") closed = true;
    else {
      const key = targetFrom(row).resource;
      if (closed || pending.has(key)) throw malformed();
      pending.add(key);
    }
    return row;
  });
}

export interface HistoricalLabels {
  roleName: string | null;
  roleCode: string | null;
  permissionName: string | null;
  permissionCode: string | null;
}

export interface CurrentUser {
  userId: string;
  username: string;
  nickname: string;
}

/** 目录只解释本页的账户 ID，不参与回执定位。缺项不能据以判断账户是否存在或仍可授予。 */
function pageUsers(data: unknown, rows: Receipt[]) {
  const subjects = new Set(rows.map(row => row.target.subjectId).filter(id => id !== null));
  if (!Array.isArray(data) || data.length > subjects.size) throw malformed();
  const users = new Map<string, CurrentUser>();
  for (const entry of data) {
    if (!fields(entry, ["userId", "username", "nickname"])) throw malformed();
    const { userId, username, nickname } = entry;
    if (!validId(userId) || !subjects.has(userId) || users.has(userId) ||
        typeof username !== "string" || !/^[a-z0-9][a-z0-9_.-]{2,31}$/.test(username) ||
        typeof nickname !== "string" || !nickname || nickname !== strip(nickname) ||
        Array.from(nickname).length > 64 || /[\p{Cc}\p{Cs}]/u.test(nickname)) throw malformed();
    users.set(userId, { userId, username, nickname });
  }
  return users;
}

/** 仅接受登记时的配对信息，旧记录必须四项全空。与最小回执分离以免改动执行及恢复协议。 */
export function historyPage(data: unknown) {
  const extended = object(data) && Object.hasOwn(data, "currentUsers");
  if (!fields(data, extended ? ["items", "hasNext", "currentUsers"] : ["items", "hasNext"]) ||
      typeof data.hasNext !== "boolean" || !Array.isArray(data.items) ||
      data.items.length > PAGE_SIZE || (data.hasNext && data.items.length !== PAGE_SIZE)) throw malformed();
  const items = data.items.map((item: unknown) => {
    if (!fields(item, ["receipt", "roleName", "roleCode", "permissionName", "permissionCode"])) throw malformed();
    return item;
  });
  const rows = recent(items.map(item => item.receipt));
  const labels = new Map<string, HistoricalLabels>();
  function label(value: unknown, required: boolean, size: number, code = false) {
    if (value === null && !required) return null;
    // 名称沿用登记时的 Java 空白规则，编码仍须有可见值。
    if (!required || typeof value !== "string" || !(code ? value.trim() : strip(value)) ||
        Array.from(value).length > size) throw malformed();
    return value;
  }
  rows.forEach((row, index) => {
    const { roleName, roleCode, permissionName, permissionCode } = items[index];
    const retained = [roleName, roleCode, permissionName, permissionCode].some(value => value !== null);
    const role = retained && row.target.roleId !== null;
    const permission = retained && row.target.permissionId !== null;
    labels.set(row.operationId, {
      roleName: label(roleName, role, 120), roleCode: label(roleCode, role, 80, true),
      permissionName: label(permissionName, permission, 120), permissionCode: label(permissionCode, permission, 120, true)
    });
  });
  return { rows, labels, hasNext: data.hasNext, currentUsers: pageUsers(extended ? data.currentUsers : [], rows) };
}

export interface GrantStatistics {
  total: bigint;
  totalPages: bigint;
  outOfRange: boolean;
}

/** 先逐项匹配业务条件与请求位置，再复用历史明细、员工投影和回执的完整解码。 */
export function grantSearchPage(data: unknown, query: GrantQuery) {
  const extra = query.mode === "exact" ? ["total", "totalPages", "outOfRange"] : [];
  if (!fields(data, ["items", "hasNext", "currentUsers", ...Object.keys(query), ...extra]) ||
      Object.entries(query).some(([key, value]) => data[key] !== value)) throw malformed();
  const page = historyPage({ items: data.items, hasNext: data.hasNext, currentUsers: data.currentUsers });
  for (const row of page.rows) {
    const day = row.createdAt.slice(0, 10);
    if ((query.from && day < query.from) || (query.to && day > query.to) ||
        (query.action && row.action !== query.action)) throw malformed();
  }
  let statistics: GrantStatistics | undefined;
  if (query.mode === "exact") {
    // 不能让 JS 数值舍入把不同页、缺条、超长计数或范围缩小后的空页解释成同一结果。
    if (typeof data.total !== "string" || !/^(?:0|[1-9]\d{0,18})$/.test(data.total)) throw malformed();
    const total = BigInt(data.total);
    const totalPages = pageCountFor(total);
    if (!validGrantPage(query.page)) throw malformed();
    const requested = BigInt(query.page);
    const outOfRange = requested > MAX_BROWSE_PAGE || (requested > totalPages && requested > 1n);
    const remaining = total - (requested - 1n) * BigInt(PAGE_SIZE);
    const size = outOfRange ? 0 : remaining > PAGE_SIZE ? PAGE_SIZE : Number(remaining);
    if (total > MAX_TOTAL || data.totalPages !== String(totalPages) || data.outOfRange !== outOfRange ||
        page.rows.length !== size || page.hasNext !== (!outOfRange && requested < totalPages)) throw malformed();
    statistics = { total, totalPages, outOfRange };
  }
  return { ...page, statistics };
}

/** 全保留期、待核视图不能互相降级，也不能把旧版最近登记视图的统计当作全部结果。 */
export function grantViewPage(data: unknown, view: "retained" | "pending", query: GrantQuery | undefined, after: boolean) {
  if (!object(data) || !Object.hasOwn(data, "view") || data.view !== view) return;
  const { view: _view, ...body } = data;
  if (query) {
    if (view !== "retained" || after !== (query.mode === "fast" && query.position === "after")) throw malformed();
    return grantSearchPage(body, query);
  }
  // 代理丢失定位时，首读可能已被新登记挤走旧尾项，不能仅查重判断是否为续页。
  if (!Object.hasOwn(body, "position")) return;
  if (body.position !== (after ? "after" : "first")) throw malformed();
  delete body.position;
  const page = historyPage(body);
  if (view === "pending" && page.rows.some(row => row.state === "CLOSED")) throw malformed();
  return { ...page, statistics: undefined };
}

/** 按资源找回可能命中反方向。页面须展示实际动作，并在明确停止前再次比对原号和状态。 */
export function active(data: unknown, t: Target): Active {
  if (!fields(data, ["receipt", "credential"]) || !ticket(data.credential)) throw malformed();
  const row = receipt(data.receipt);
  if (row.state === "CLOSED" || targetFrom(row).resource !== t.resource) throw malformed();
  return { receipt: row, credential: data.credential };
}

export function sealBody(item: Active) {
  const { receipt: row, credential } = item;
  if (row.state === "CLOSED") throw malformed();
  const { action, target } = targetFrom(row);
  return { action, target, operationId: row.operationId, state: row.state, credential, reason: "STOP" };
}
