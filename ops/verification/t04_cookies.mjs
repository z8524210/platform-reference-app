// 只访问测试用 HTTPS 回环来源。终端仅输出状态，不启用网络日志或记录 Cookie、令牌。
import assert from "node:assert/strict";
import { createHash, randomUUID, X509Certificate } from "node:crypto";
import { readFile } from "node:fs/promises";

const origin = "https://127.0.0.1:15443";
const credentials = JSON.parse(await readFile(process.env.T04_BROWSER_INPUT, "utf8"));
const certificate = new X509Certificate(await readFile(process.env.T04_TLS_CERT));
const pin = createHash("sha256").update(certificate.publicKey.export({ type: "spki", format: "der" })).digest("base64");
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE,
  args: ["--ignore-certificate-errors-spki-list=" + pin] });
try {
  const context = await browser.newContext();
  const page = await context.newPage();
  // 在同源静态资源上运行请求，不让应用路由初始化改变本用例的 Cookie。
  await page.goto(origin + "/logo.svg");
  const csrfName = "reference_csrf";
  const refreshName = "reference_refresh";
  const legacy = () => context.addCookies([{ name: csrfName, value: randomUUID(), domain: "127.0.0.1",
    path: "/api/auth", httpOnly: true, secure: true, sameSite: "Strict" }]);
  const cookies = async (name, url) => (await context.cookies(url)).filter(c => c.name === name);
  async function api(path, method = "GET", { csrf, body, bearer } = {}) {
    return page.evaluate(async ({ path, method, csrf, body, bearer }) => {
      const headers = {};
      if (csrf) headers["X-XSRF-TOKEN"] = csrf;
      if (bearer) headers.Authorization = "Bearer " + bearer;
      if (body) headers["Content-Type"] = "application/json";
      const res = await fetch(path, { method, headers, body: body && JSON.stringify(body), cache: "no-store" });
      const data = res.status === 204 ? null : (await res.json()).data;
      return { status: res.status, data };
    }, { path, method, csrf, body, bearer });
  }
  const token = async () => {
    const r = await api("/api/auth/csrf");
    assert.equal(r.status, 200);
    return r.data.token;
  };
  const checked = async () => {
    const c = await cookies(csrfName);
    assert.ok(c.length === 1 && c[0].path === "/api" && c[0].secure && c[0].httpOnly &&
      c[0].sameSite === "Strict" && c[0].domain === "127.0.0.1");
  };
  await legacy();
  let csrf = await token();
  await checked();
  await legacy();
  assert.equal((await cookies(csrfName)).length, 2);
  assert.equal((await api("/api/auth/login", "POST", { csrf, body: credentials })).status, 403);
  csrf = await token();
  await checked();
  const login = await api("/api/auth/login", "POST", { csrf, body: credentials });
  assert.equal(login.status, 200);
  assert.equal((await cookies(csrfName)).length, 0);
  let bearer = login.data.accessToken;
  const refresh = await cookies(refreshName);
  assert.ok(refresh.length === 1 && refresh[0].path === "/api/auth" && refresh[0].secure &&
    refresh[0].httpOnly && refresh[0].sameSite === "Strict" && refresh[0].domain === "127.0.0.1");
  await legacy();
  csrf = await token();
  const rotated = await api("/api/auth/refresh", "POST", { csrf });
  assert.equal(rotated.status, 200);
  bearer = rotated.data.accessToken;
  for (const route of ["/api/admin/roles", "/api/account/password"]) {
    assert.equal((await cookies(refreshName, origin + route)).length, 0);
    assert.equal((await cookies(csrfName, origin + route)).length, 1);
  }
  // 在独占数据库中核对合法 CSRF 进入业务服务，缺少 Header 的写入仍被拒绝。
  assert.equal((await api("/api/admin/roles", "POST", { body: { code: "system-admin", name: "系统管理员" }, bearer })).status, 403);
  const valid = await api("/api/admin/roles", "POST", { body: { code: "csrf-" + randomUUID(), name: "来源回归" }, bearer, csrf });
  assert.equal(valid.status, 200);
  const invalidPassword = await api("/api/account/password", "PUT",
    { body: { currentPassword: randomUUID(), newPassword: randomUUID() }, bearer, csrf });
  assert.ok([400, 401, 403, 409].includes(invalidPassword.status));
  await legacy();
  csrf = await token();
  assert.equal((await api("/api/auth/logout", "POST", { csrf, bearer })).status, 204);
  assert.equal((await cookies(csrfName)).length, 0);
  assert.equal((await cookies(refreshName)).length, 0);
  assert.equal((await api("/api/auth/me", "GET", { bearer })).status, 401);
  const again = await api("/api/auth/login", "POST", { csrf: await token(), body: credentials });
  assert.equal(again.status, 200);
  assert.equal((await api("/api/auth/logout", "POST", { csrf: await token(), bearer: again.data.accessToken })).status, 204);
  console.log("PASS Chrome HTTPS: legacy-only migration, duplicate-cookie refusal and reissue, admin write, refresh isolation, logout, re-login.");
} finally {
  await browser.close();
}
