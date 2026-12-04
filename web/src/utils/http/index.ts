import axios from "axios";

/** 模板 Axios 实例只访问同源 API。保留响应状态与头供平台契约解码。 */
export const http = axios.create({
  baseURL: "/api",
  timeout: 10000,
  validateStatus: () => true,
  headers: { Accept: "application/json" }
});
