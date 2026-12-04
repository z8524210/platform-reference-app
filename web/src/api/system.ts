import axios from "axios";
import { http } from "../utils/http/index.ts";

export interface SystemStatus {
  application: string;
  status: string;
}

interface ApiResult {
  code: string;
  message: string;
  data: unknown;
  traceId?: string | null;
}

export type StatusResult =
  | { kind: "success"; data: SystemStatus; traceId: string | null }
  | { kind: "business" | "http" | "network" | "protocol"; message: string; traceId: string | null };

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isEnvelope(value: unknown): value is ApiResult {
  return isObject(value) && typeof value.code === "string" && typeof value.message === "string";
}

function isStatus(value: unknown): value is SystemStatus {
  return isObject(value) && typeof value.application === "string" && value.application.length > 0
    && typeof value.status === "string" && value.status.length > 0;
}

/** HTTP 错误可包含代理的纯文本、HTML 或平台错误体，只有契约内的公开消息可展示。 */
export function readResponse(status: number, body: unknown, requestId: unknown): StatusResult {
  const envelope = isEnvelope(body) ? body : null;
  const traceId = typeof envelope?.traceId === "string" && envelope.traceId
    ? envelope.traceId : typeof requestId === "string" && requestId ? requestId : null;
  if (status < 200 || status >= 300) {
    const detail = envelope ? `（${envelope.code}）${envelope.message}` : "，请检查后端服务或开发代理。";
    return { kind: "http", message: `HTTP ${status}${detail}`, traceId };
  }
  if (envelope && envelope.code !== "0") {
    return { kind: "business", message: `业务错误（${envelope.code}）${envelope.message}`, traceId };
  }
  if (!envelope || !isStatus(envelope.data)) {
    return { kind: "protocol", message: "服务响应格式异常，请核对接口版本。", traceId };
  }
  return { kind: "success", data: envelope.data, traceId };
}

export function readNetworkError(code?: string): StatusResult {
  const message = code === "ECONNABORTED" || code === "ETIMEDOUT"
    ? "请求超时，请检查连接并重试。" : "无法连接服务，请检查网络后重试。";
  return { kind: "network", message, traceId: null };
}

/** 只读同源入口。调用方负责取消离开页面的请求以及显式重试。 */
export async function getSystemStatus(signal: AbortSignal): Promise<StatusResult> {
  try {
    const response = await http.get<unknown>("/system/status", { signal });
    return readResponse(response.status, response.data, response.headers["x-request-id"]);
  } catch (error) {
    if (axios.isCancel(error)) throw error;
    if (axios.isAxiosError(error)) return readNetworkError(error.code);
    throw error;
  }
}
