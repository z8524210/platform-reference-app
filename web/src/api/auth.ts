import { http } from "../utils/http/index.ts";

export interface Account {
  userId: string;
  username: string;
  nickname: string | null;
}

export interface Access {
  token: string;
  expires: number;
}

export class AuthError extends Error {
  readonly status: number;

  constructor(message: string, status = 0) {
    super(message);
    this.status = status;
  }
}

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function dataOf(status: number, body: unknown): unknown {
  if (status === 401) throw new AuthError("认证未通过，请核对登录信息或重新登录。", status);
  if (status === 403) throw new AuthError("请求未获授权，请检查访问来源并重新登录。", status);
  if (status === 429) throw new AuthError("尝试过于频繁，请稍后再试。", status);
  if (status === 400) throw new AuthError("登录信息格式有误，请检查后再试。", status);
  if (status >= 500) throw new AuthError("认证服务暂不可用，请稍后再试。", status);
  if (status < 200 || status >= 300 || !object(body) || body.code !== "0") {
    throw new AuthError("认证响应异常，请核对服务配置。", status);
  }
  return body.data;
}

/** 每次写操作在跨页锁内重新获取服务端要求的 CSRF 表示，避免沿用登录前的令牌。 */
export async function csrfToken(): Promise<string> {
  const response = await http.get<unknown>("/auth/csrf");
  const data = dataOf(response.status, response.data);
  if (!object(data) || typeof data.token !== "string" || !data.token) {
    throw new AuthError("无法取得请求校验信息。");
  }
  return data.token;
}

export async function obtainAccess(csrf: string, credentials?: { username: string; password: string }): Promise<Access> {
  const response = await http.post<unknown>(credentials ? "/auth/login" : "/auth/refresh", credentials ?? null, {
    headers: { "X-XSRF-TOKEN": csrf }
  });
  const data = dataOf(response.status, response.data);
  if (!object(data) || typeof data.accessToken !== "string" || !data.accessToken
    || typeof data.accessExpiresAt !== "string" || !Number.isFinite(Date.parse(data.accessExpiresAt))) {
    throw new AuthError("令牌响应格式异常，请重新登录。");
  }
  return { token: data.accessToken, expires: Date.parse(data.accessExpiresAt) };
}

export async function readAccount(access: Access): Promise<Account> {
  const response = await http.get<unknown>("/auth/me", { headers: { Authorization: `Bearer ${access.token}` } });
  const data = dataOf(response.status, response.data);
  if (!object(data) || typeof data.userId !== "string" || !data.userId
    || typeof data.username !== "string" || !data.username
    || (data.nickname != null && typeof data.nickname !== "string")) {
    throw new AuthError("当前账户信息格式异常。");
  }
  return { userId: data.userId, username: data.username, nickname: typeof data.nickname === "string" ? data.nickname : null };
}

export async function revoke(access: Access, csrf: string): Promise<void> {
  const response = await http.post<unknown>("/auth/logout", null, {
    headers: { Authorization: `Bearer ${access.token}`, "X-XSRF-TOKEN": csrf }
  });
  if (response.status !== 204) {
    dataOf(response.status, response.data);
    throw new AuthError("服务端未确认注销。");
  }
}
