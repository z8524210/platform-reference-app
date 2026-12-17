import { role, user, validId } from "./administration.ts";
import { grantResource, object, requestReference, responseError, unknownWrite } from "./feedback.ts";
import { strip } from "./input.ts";
import { scopeImpact } from "./warehouseScope.ts";

/** grant-v1 强制 200 和标准外层。具体回执还须与本轮原对象、方向、登记键或操作号逐项核对。 */
export function grantData(method: "post" | "put" | "delete", path: string, status: number, body: unknown, header: unknown) {
  const matches = method === "post" ? ["/admin/grants/v1/operations", "/admin/grants/v1/operations/seal"].includes(path)
    : grantResource.test(path) && !(method === "delete" && path.endsWith("/status"));
  if (!matches || status !== 200 || !object(body) || body.code !== "0" || body.message !== "success" || !object(body.data)) {
    throw responseError(path, status, body, header, method);
  }
  return body.data;
}

/** 业务写入只有取得该动作要求的回执才算成功。预览使用 POST，但本身不会提交授权。 */
export function readReceipt(method: "post" | "put" | "delete", path: string, input: unknown,
  status: number, body: unknown, header: unknown) {
  const preview = method === "post" && /^\/admin\/users\/\d+\/warehouse-scope\/impact$/.test(path);
  const noContent = method === "post" ? /^\/admin\/users\/\d+\/reset-password$/.test(path)
    : method === "put" && (path === "/account/password" || /^\/admin\/users\/\d+\/status$/.test(path)
      || /^\/admin\/permissions\/\d+\/(status|policy)$/.test(path));
  if (status === 204 && noContent && (body == null || body === "")) return null;
  if (status !== 200 || !object(body) || body.code !== "0" || body.message !== "success" || noContent) {
    throw responseError(path, status, body, header, method);
  }
  const data = body.data;
  if (preview) {
    scopeImpact(data);
    // 原版本只核对影响结果，新窗口还需按原始回执比对账户与提案。
    return data as ReturnType<typeof scopeImpact>;
  }
  const unknown = () => unknownWrite(path, status, requestReference(body, header));
  // 加入和解除关系都是 boolean，false 不能被当作异常或本次已新增。
  if (/^\/admin\/(?:users\/\d+\/roles\/\d+|roles\/\d+\/permissions\/\d+|users\/\d+\/warehouse-scope)$/.test(path)) {
    if (typeof data !== "boolean" || method === "post" || (path.endsWith("/warehouse-scope") && method !== "put")) throw unknown();
    return data;
  }
  const target = /^\/admin\/(users|roles|products|warehouses|organizations)(?:\/(\d+)(?:\/(profile|status|move))?)?$/.exec(path);
  if (!target || !object(data) || !validId(data.id)) throw unknown();
  const [, resource, id, operation] = target;
  if (id ? data.id !== id || method !== "put" : method !== "post") throw unknown();
  try {
    if (resource === "users") {
      const account = user(data);
      if (id && operation !== "profile") throw unknown();
      if (Object.keys(account).length !== 6 || Object.keys(account.profile).length !== 4 ||
          account.actions.length || account.protectedAccount !== (id ? null : false) ||
          (!id && account.status !== "NORMAL")) throw unknown();
      if (id && object(input) && object(input.original) && account.profile.avatar !== input.original.avatar) throw unknown();
      if (!id && object(input) && typeof input.username === "string" &&
          account.username !== strip(input.username).toLowerCase()) throw unknown();
      return account;
    }
    if (resource === "roles") {
      const saved = role(data);
      if (operation && operation !== "status") throw unknown();
      if (!id && object(input) && typeof input.code === "string" && saved.code !== input.code) throw unknown();
      if (operation === "status" && (!object(input) || saved.enabled !== input.enabled)) throw unknown();
      return saved;
    }
    if ((!operation || operation === "status" || (resource === "organizations" && operation === "move")) &&
        typeof data.version === "number" && Number.isSafeInteger(data.version) && data.version >= 1) {
      return { id: data.id, version: data.version };
    }
  } catch {
    // DTO 解码失败只能说明未取得可用回执，不能据此宣布业务失败。
    throw unknown();
  }
  throw unknown();
}
