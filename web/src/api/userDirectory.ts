import { AuthError, object } from "./feedback.ts";
import { malformed, page, user, validId, type User } from "./administration.ts";
import { strip } from "./input.ts";

export type AccountSummary = Omit<User, "profile"> & { nickname: string };
export type Criteria = { keyword: string; userId: string; status: string };
export const pageSize = 20;

/** 校验时按表单顺序报告首错，字段定位不依赖提示文字。 */
export class CriteriaError extends AuthError {
  readonly field: keyof Criteria;

  constructor(field: keyof Criteria, message: string) {
    super(message);
    this.field = field;
  }
}

export function criteria(draft: Criteria): Criteria {
  const { userId, status } = draft;
  const keyword = strip(draft.keyword);
  if ([...keyword].length > 64) throw new CriteriaError("keyword", "用户名或昵称最多 64 个字符。");
  if (/[\p{Cc}\p{Cs}]/u.test(keyword)) throw new CriteriaError("keyword", "用户名或昵称含控制字符或无效编码。");
  if (userId && !validId(userId)) throw new CriteriaError("userId", "请输入有效的账户 ID，例如 123。");
  if (status && status !== "NORMAL" && status !== "DISABLED") throw new CriteriaError("status", "请重新选择账户状态。");
  return { keyword, userId, status };
}

export function directoryPath(filters: Criteria, number: number) {
  const params = new URLSearchParams({ pageNumber: String(number), pageSize: String(pageSize) });
  for (const [name, value] of Object.entries(criteria(filters))) if (value) params.set(name, value);
  return "/admin/user-directory?" + params;
}

const actions = ["user:update", "user:disable", "user:restore", "user:reset-password", "user:role:manage", "warehouse:scope:manage"];
function summary(value: unknown): AccountSummary {
  if (!object(value) || Object.keys(value).length !== 6 || !validId(value.id) ||
      typeof value.username !== "string" || !value.username || typeof value.nickname !== "string" || !value.nickname ||
      (value.status !== "NORMAL" && value.status !== "DISABLED") ||
      !(value.protectedAccount === null || typeof value.protectedAccount === "boolean") ||
      !Array.isArray(value.actions) || new Set(value.actions).size !== value.actions.length ||
      value.actions.some(action => !actions.includes(action)) ||
      value.actions.includes(value.status === "NORMAL" ? "user:restore" : "user:disable")) throw malformed();
  return value as AccountSummary;
}

/** 先验完整页，再交给界面。超页只允许返回空行和真实总数。 */
export function directory(value: unknown, filters: Criteria, number: number) {
  if (!object(value) || Object.keys(value).length !== 3 || !object(value.request) ||
      Object.keys(value.request).length !== 2 || value.request.pageNumber !== number ||
      value.request.pageSize !== pageSize) throw malformed();
  const result = page(value, summary);
  const { items, totalItems } = result;
  if (items.length !== Math.max(0, Math.min(pageSize, totalItems - (number - 1) * pageSize)) ||
      (filters.userId && totalItems > 1) ||
      items.some((row, i) => (filters.userId && row.id !== filters.userId) ||
        (filters.status && row.status !== filters.status) || (i && BigInt(items[i - 1].id) >= BigInt(row.id)))) throw malformed();
  return result;
}

export function verifiedDetail(value: unknown, row: AccountSummary, edit: boolean) {
  const detail = user(value);
  if (detail.id !== row.id || detail.username !== row.username || detail.status !== row.status ||
      detail.profile.nickname !== row.nickname || detail.protectedAccount !== row.protectedAccount ||
      (edit && !detail.actions.includes("user:update"))) {
    throw new AuthError("账户或可用操作已变化，请刷新后重新核对。");
  }
  return detail;
}
