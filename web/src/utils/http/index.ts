import axios from "axios";

/** 模板 Axios 实例只访问同源 API。保留响应状态与头供平台契约解码。 */
export const http = axios.create({
  baseURL: "/api",
  timeout: 10000,
  allowAbsoluteUrls: false,
  // Spring 返回的 CSRF 表示由认证 API 显式提交，避免 Axios 从可读 Cookie 覆盖它。
  withXSRFToken: false,
  validateStatus: () => true,
  headers: { Accept: "application/json" }
});
