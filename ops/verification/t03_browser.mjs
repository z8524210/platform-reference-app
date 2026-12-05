// 在独立回环验收库运行。只记录状态、计数与无凭据截图，禁止 HAR、trace、视频及原始网络日志。
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = "http://127.0.0.1:5173";
const input = JSON.parse(await readFile(process.env.T03_BROWSER_INPUT, "utf8"));
const evidence = process.env.T03_EVIDENCE;
const browser = await chromium.launch({ headless: true, executablePath: process.env.BROWSER_EXECUTABLE });
const context = await browser.newContext({ viewport: { width: 1366, height: 900 } });
const page = await context.newPage();
let stage = "启动";
const credentials = new Set();
const accounts = Object.keys(input);
const latest = new Map();
let rotations = 0;
let pending = 0;
let peak = 0;
const recent = [];
context.on("response", response => {
  const pathname = new URL(response.url()).pathname;
  if (pathname.startsWith("/api/")) {
    recent.push(pathname + "=" + response.status());
    if (recent.length > 8) recent.shift();
  }
});

function mark(name) { stage = name; }
function passed() { console.log("PASS", stage); }
function refresh(request) { return request.url() === origin + "/api/auth/refresh" && request.method() === "POST"; }
context.on("request", request => {
  if (refresh(request)) { pending++; peak = Math.max(peak, pending); rotations++; }
});
context.on("response", response => { if (refresh(response.request())) pending--; });
context.on("requestfailed", request => { if (refresh(request)) pending = Math.max(0, pending - 1); });

function observe(tab) {
  tab.on("response", async response => {
    if (response.ok() && /\/api\/auth\/(login|refresh)$/.test(response.url())) {
      try {
        const { data } = await response.json();
        if (data?.accessToken) { latest.set(tab, data); credentials.add(data.accessToken); }
      } catch { /* 有意取消网络时页面可能已离开。 */ }
    }
  });
}
async function overview(tab, name) {
  await tab.waitForURL("**/overview");
  await tab.locator("dd").filter({ hasText: name }).waitFor({timeout: 6000});
  await tab.getByText("UP", { exact: true }).waitFor();
}
async function login(tab, name) {
  await tab.goto(origin + "/login");
  await tab.locator("#login-username").fill(name);
  await tab.locator("#login-password").fill(input[name]);
  await tab.getByRole("button", { name: "登录", exact: true }).click();
  await overview(tab, name);
}
async function expires(...tabs) {
  const ms = Math.max(...tabs.map(tab => Date.parse(latest.get(tab)?.accessExpiresAt)));
  assert.ok(Number.isFinite(ms) && ms - Date.now() < 20000, "请在隔离验收中注入短 Access TTL");
  await new Promise(done => setTimeout(done, Math.max(0, ms - Date.now() + 150)));
}
async function readBatch(tab, count) {
  // 调用当前候选页面所使用的真实 Pinia 读取方法，突发请求经过同一个 Axios 客户端。
  return tab.evaluate(async n => {
    const { useAuthStore } = await import("/src/store/modules/auth.ts");
    const store = useAuthStore();
    return Promise.all(Array.from({ length: n }, () => store.requests.getStatus(new AbortController().signal)
      .then(r => r.status).catch(() => 0)));
  }, count);
}
async function signedOut(tab) { await tab.waitForURL("**/login"); await tab.locator("#login-username").waitFor(); }
async function checkStorage(tab) {
  const values = await tab.evaluate(() => [JSON.stringify(localStorage), JSON.stringify(sessionStorage), document.cookie]);
  for (const secret of credentials) assert.ok(values.every(value => !value.includes(secret)), "凭据持久化");
  assert.ok(values.every(value => !value.includes("reference_refresh=")), "脚本可读取刷新 Cookie");
  assert.deepEqual(await tab.evaluate(async () => (await indexedDB.databases()).map(db => db.name)), []);
}
function gate() {
  let resolve;
  return { promise: new Promise(done => { resolve = done; }), open: () => resolve() };
}
async function hold(tab, api) {
  const reached = gate(), release = gate();
  await tab.route("**/api/" + api, async route => {
    const response = await route.fetch();
    reached.open();
    await release.promise;
    if (!tab.isClosed()) await route.fulfill({ response });
  }, { times: 1 });
  return { reached: reached.promise, release: release.open };
}
async function expectRevoked(token) {
  const response = await context.request.get(origin + "/api/system/status", { headers: { Authorization: "Bearer " + token } });
  assert.equal(response.status(), 401);
}

try {
  console.log("Chromium", browser.version());
  observe(page);
  mark("真实登录、当前用户与受保护状态");
  await page.goto(origin);
  await signedOut(page);
  await page.screenshot({ path: path.join(evidence, "login.png") });
  await login(page, accounts[0]);
  await page.screenshot({ path: path.join(evidence, "overview.png") });
  const cookies = await context.cookies();
  const cookie = cookies.find(c => c.name === "reference_refresh");
  assert.ok(cookie?.httpOnly && cookie.sameSite === "Strict" && cookie.path === "/api/auth" &&
    !cookie.secure && cookie.domain === "127.0.0.1" && cookie.expires > Date.now() / 1000);
  credentials.add(cookie.value);
  await checkStorage(page);
  passed();

  mark("重新加载及第二标签页恢复");
  await page.reload();
  await overview(page, accounts[0]);
  const other = await context.newPage();
  observe(other);
  await other.goto(origin);
  await overview(other, accounts[0]);
  passed();

  mark("两个标签页同时过期，每页三个并发 GET");
  await expires(page, other);
  const before = rotations;
  peak = 0;
  const replies = await Promise.all([readBatch(page, 3), readBatch(other, 3)]);
  assert.ok(replies.flat().every(n => n === 200));
  assert.equal(rotations - before, 2);
  assert.equal(peak, 1);
  console.log("GET=6 refresh=2 concurrentRefresh=1");
  passed();

  mark("刷新在途退出、跨标签页清除、服务端拒绝旧会话");
  await expires(page);
  const held = await hold(page, "auth/refresh");
  const reading = readBatch(page, 1);
  await held.reached;
  await page.getByRole("button", { name: "退出登录" }).click();
  held.release();
  await reading;
  await signedOut(page);
  await signedOut(other);
  await page.getByText("已退出登录。", { exact: true }).waitFor();
  await expectRevoked(latest.get(page).accessToken);
  assert.ok(!(await context.cookies()).some(c => c.name === "reference_refresh"));
  passed();

  mark("跨页切换账户时丢弃旧主体的延迟读取");
  await login(page, accounts[0]);
  await other.goto(origin);
  await overview(other, accounts[0]);
  const delayed = await hold(page, "system/status");
  const previous = readBatch(page, 1);
  await delayed.reached;
  await login(other, accounts[1]);
  delayed.release();
  assert.deepEqual(await previous, [0]);
  await signedOut(page);
  await checkStorage(other);
  passed();

  mark("轮换响应丢失后停止重试，重新打开仍需登录");
  await expires(other);
  const count = rotations;
  await other.route("**/api/auth/refresh", async route => {
    await route.fetch(); // 服务端已真实提交轮换，客户端没有收到响应。
    await route.abort("failed");
  }, { times: 1 });
  await readBatch(other, 2);
  await signedOut(other);
  await other.reload();
  await signedOut(other);
  assert.equal(rotations - count, 1);
  passed();

  mark("注销结果不确定的用户反馈");
  await login(other, accounts[1]);
  await other.route("**/api/auth/logout", async route => { await route.fetch(); await route.abort("failed"); }, { times: 1 });
  await other.getByRole("button", { name: "退出登录" }).click();
  await signedOut(other);
  await other.getByRole("status").filter({ hasText: "尚未确认" }).waitFor();
  passed();

  mark("持锁标签页在轮换已提交时关闭，剩余页面停止恢复");
  await login(other, accounts[0]);
  await expires(other);
  const interrupted = await hold(other, "auth/refresh");
  const countBeforeClose = rotations;
  const abandoned = readBatch(other, 1).catch(() => []);
  await interrupted.reached;
  await other.close();
  interrupted.release();
  await abandoned;
  await page.goto(origin);
  await signedOut(page);
  assert.equal(rotations - countBeforeClose, 1);
  passed();

  mark("缺少 Web Locks 时禁止提交登录");
  const limited = await browser.newContext();
  await limited.addInitScript(() => Object.defineProperty(navigator, "locks", { value: undefined }));
  const unsupported = await limited.newPage();
  await unsupported.goto(origin);
  await signedOut(unsupported);
  assert.ok(await unsupported.getByRole("button", { name: "登录", exact: true }).isDisabled());
  await limited.close();
  passed();
} catch (error) {
  // Playwright 的错误可能包含请求头或输入值，只公开用例和错误类型。
  console.error("FAIL", stage, error.name, error.code || "", recent.join(" "));
  for (const tab of context.pages()) {
    console.error(new URL(tab.url()).pathname,
      await tab.locator("h1").allTextContents(), await tab.locator("[role=status]").allTextContents());
  }
  process.exitCode = 1;
} finally {
  await browser.close();
}
