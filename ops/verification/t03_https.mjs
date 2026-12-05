// 本机 HTTPS 部署冒烟，使用正式 dist 和临时测试证书，仅信任指定 SPKI 的回环证书。
import assert from "node:assert/strict";
import { createHash, X509Certificate } from "node:crypto";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { preview } from "../../web/node_modules/vite/dist/node/index.js";

const origin = "https://127.0.0.1:5443";
const key = await readFile(process.env.T03_TLS_KEY);
const cert = await readFile(process.env.T03_TLS_CERT);
const spki = new X509Certificate(cert).publicKey.export({ type: "spki", format: "der" });
const hash = createHash("sha256").update(spki).digest("base64");
const app = await preview({
  root: fileURLToPath(new URL("../../web/", import.meta.url)), configFile: false,
  preview: { host: "127.0.0.1", port: 5443, strictPort: true, https: { key, cert },
    proxy: { "/api": "http://127.0.0.1:18081" } }
});
try {
  const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE,
    args: ["--ignore-certificate-errors-spki-list=" + hash] });
  try {
    const context = await browser.newContext();
    const page = await context.newPage();
    const input = JSON.parse(await readFile(process.env.T03_BROWSER_INPUT, "utf8"));
    const name = Object.keys(input)[0];
    await page.goto(origin);
    await page.locator("#login-username").fill(name);
    await page.locator("#login-password").fill(input[name]);
    await page.getByRole("button", { name: "登录", exact: true }).click();
    await page.getByText("UP", { exact: true }).waitFor();
    const cookies = await context.cookies();
    const refresh = cookies.find(c => c.name === "reference_refresh");
    assert.ok(refresh?.secure && refresh.httpOnly && refresh.sameSite === "Strict" &&
      refresh.path === "/api/auth" && refresh.domain === "127.0.0.1");
    await page.reload();
    await page.getByText("UP", { exact: true }).waitFor();
    await page.getByRole("button", { name: "退出登录" }).click();
    await page.getByText("已退出登录。", { exact: true }).waitFor();
    assert.ok(!(await context.cookies()).some(c => c.name === "reference_refresh"));
    console.log("PASS dist HTTPS login/current-user/status/reload/logout; refresh Secure HttpOnly SameSite=Strict host-only Path=/api/auth");
  } finally {
    await browser.close();
  }
} finally {
  await app.close();
}
