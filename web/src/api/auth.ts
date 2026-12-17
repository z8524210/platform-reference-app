import { http } from "../utils/http/index.ts";
import { AuthError, object, requestReference, support } from "./feedback.ts";
import { validId } from "./administration.ts";
import { readData } from "./access.ts";
export { AuthError } from "./feedback.ts";

export interface Account {
  userId: string;
  username: string;
  nickname: string | null;
}

export interface Access {
  token: string;
  expires: number;
}

function malformed(reason: string, body: unknown, requestId: unknown) {
  const ref = requestReference(body, requestId);
  return new AuthError(reason + support(ref), 200, "read", "", ref);
}

/** 每次写操作在跨页锁内重新获取服务端要求的 CSRF 表示，避免沿用登录前的令牌。 */
export async function csrfToken(): Promise<string> {
  const response = await http.get<unknown>("/auth/csrf");
  const data = readData(response.status, response.data, "/auth/csrf", response.headers["x-request-id"]);
  if (!object(data) || typeof data.token !== "string" || !data.token) {
    throw malformed("无法取得请求校验信息。", response.data, response.headers["x-request-id"]);
  }
  return data.token;
}

export async function obtainAccess(csrf: string, credentials?: { username: string; password: string }): Promise<Access> {
  const response = await http.post<unknown>(credentials ? "/auth/login" : "/auth/refresh", credentials ?? null, {
    headers: { "X-XSRF-TOKEN": csrf }
  });
  const data = readData(response.status, response.data, credentials ? "/auth/login" : "/auth/refresh", response.headers["x-request-id"]);
  if (!object(data) || typeof data.accessToken !== "string" || !data.accessToken
    || typeof data.accessExpiresAt !== "string" || !Number.isFinite(Date.parse(data.accessExpiresAt))) {
    throw malformed("登录响应格式异常，请重新登录。", response.data, response.headers["x-request-id"]);
  }
  return { token: data.accessToken, expires: Date.parse(data.accessExpiresAt) };
}

export async function readAccount(access: Access): Promise<Account> {
  const response = await http.get<unknown>("/auth/me", { headers: { Authorization: `Bearer ${access.token}` } });
  return decodeAccount(response.status, response.data, response.headers["x-request-id"]);
}

/** 登录及资料变更后的在线核对都只接收当前身份的最小字段。 */
export function decodeAccount(status: number, body: unknown, requestId: unknown): Account {
  const data = readData(status, body, "/auth/me", requestId);
  if (!object(data) || !validId(data.userId)
    || typeof data.username !== "string" || !data.username
    || (data.nickname != null && typeof data.nickname !== "string")) {
    throw malformed("当前账户信息格式异常。", body, requestId);
  }
  return { userId: data.userId, username: data.username, nickname: typeof data.nickname === "string" ? data.nickname : null };
}

export async function revoke(access: Access, csrf: string): Promise<void> {
  const response = await http.post<unknown>("/auth/logout", null, {
    headers: { Authorization: `Bearer ${access.token}`, "X-XSRF-TOKEN": csrf }
  });
  if (response.status !== 204 || (response.data != null && response.data !== "")) {
    readData(response.status, response.data, "/auth/logout", response.headers["x-request-id"]);
    throw new AuthError("服务端未确认注销。");
  }
}
