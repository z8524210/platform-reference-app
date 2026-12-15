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

// 请求路径由应用生成。重定向到其他来源或路径、非 JSON 的代理内容不作为原动作回执。
// 保留 HTTP 状态供既有停访逻辑处理，不能将被重定向的 204 当作写入成功。
http.interceptors.response.use(response => {
  const finalUrl = response.request?.responseURL;
  if (finalUrl) {
    const expected = new URL("/api" + response.config.url, window.location.origin);
    const actual = new URL(finalUrl);
    if (actual.origin !== expected.origin || actual.pathname !== expected.pathname) {
      throw new Error("未取得预期接口的响应。");
    }
  }
  const media = response.headers["content-type"];
  if (response.status !== 204 && !/^application\/json(?:\s*;|$)/i.test(String(media))) {
    response.data = undefined;
  }
  return response;
});
