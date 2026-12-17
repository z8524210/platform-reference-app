import { validId } from "../../api/administration.ts";
import type { Choice } from "../../api/catalog.ts";
import { AuthError, object, support } from "../../api/feedback.ts";
import { strip } from "../../api/input.ts";

export const codeHint = "以英文字母或数字开头，可含 . - _，最多 80 位。创建后不可修改。";

export function organizationOrder(input: string) {
  const value = strip(input);
  if (!value) throw new AuthError("请输入排序，默认值为 0。");
  const order = Number(value);
  if (!/^[+-]?\d+$/.test(value) || order < -2147483648 || order > 2147483647) {
    throw new AuthError("排序须为 -2147483648 至 2147483647 之间的整数。");
  }
  return order;
}

/** 详情或组织树重读只按 ID 和不可变编码核对。名称可重名、可修改。 */
export function sameRecord(expected: Pick<Choice, "id" | "code">, actual?: Choice) {
  return actual?.id === expected.id && actual.code === expected.code;
}

export interface CatalogReceipt {
  name: string;
  code: string;
  id?: string;
  guidance?: string;
}

/** 只消费发送层已核验的原请求回执。结果不明时保留核对线索，绝不从列表推测 ID 或重发。 */
export async function creationReceipt(label: Pick<Choice, "code" | "name">, request: Promise<unknown>): Promise<CatalogReceipt> {
  const { name, code } = label;
  try {
    const saved = await request;
    if (object(saved) && validId(saved.id)) return { name, code, id: saved.id };
    return { name, code, guidance: support("") };
  } catch (cause) {
    if (!(cause instanceof AuthError) || cause.stage !== "unknown") throw cause;
    return { name, code, guidance: support(cause.reference, cause.code) };
  }
}
