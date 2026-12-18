// 已加载页面中的请求失败与脱机整页导航分别验证。只记录资源类型和阶段，不持久化网络内容。
import assert from "node:assert/strict";
import {
  browser, input, login, button, menu, matches, click, complete, step, stage, faults, dir
} from "./wp05-browser-base.mjs";

const products = "/api/admin/products";
const origin = process.env.WP05_ORIGIN;
const gate = p => button(p, "重新核验当前会话");
const protectedViews = ".identity,.admin-page,.workbench,.user-row,.el-dialog,.el-drawer";
async function pause(p, endpoint) {
  const failed = [];
  const resources = [];
  const observe = r => failed.push(r.resourceType());
  const record = r => resources.push(r.resourceType());
  p.on("requestfailed", observe);
  p.on("request", record);
  try {
    await p.context().setOffline(true);
    const failure = p.waitForEvent("requestfailed", r => new URL(r.url()).pathname === endpoint);
    await button(p, "刷新").click();
    await failure;
    await gate(p).waitFor();
    await p.waitForURL("**/login");
    await p.locator("h1").filter({ hasText: "访问已暂停" }).waitFor();
    assert.equal(await p.locator(protectedViews).count(), 0);
    const notice = await p.locator(".feedback").innerText();
    assert.match(notice, /无法连接.*检查网络/);
    assert.doesNotMatch(notice, /提交|已保存|待核对/);
    const csrf = p.waitForEvent("requestfailed", r => new URL(r.url()).pathname === "/api/auth/csrf");
    await gate(p).click();
    await csrf;
    await p.locator(".feedback").filter({ hasText: /续期请求尚未发出.*检查网络/ }).waitFor();
    assert.equal(await gate(p).isEnabled(), true);
    assert.equal(await p.locator(protectedViews).count(), 0);
    assert.ok(failed.length >= 2);
    assert.deepEqual(resources.filter(type => ["script", "stylesheet", "document"].includes(type)), []);
    console.log("PASS", stage, "失败资源", failed.join(","), "停访后无受保护内容，无临时脚本和样式请求");
  } finally {
    p.off("requestfailed", observe);
    p.off("request", record);
    await p.context().setOffline(false);
  }
}
async function resume(p) {
  const [me, context] = await Promise.all([
    p.waitForResponse(r => matches(r, "GET", "/api/auth/me")),
    click(p, gate(p), "GET", "/api/auth/access-context")
  ]);
  assert.equal(me.status(), 200);
  assert.ok(context.permissions.includes("user:read"));
  await p.waitForURL("**/overview");
  await p.locator(".workbench .health").filter({ hasText: /^UP$/ }).waitFor();
  assert.equal(await p.locator(".identity .operator").textContent(), input["管理员"].username);
  assert.equal(await p.locator(".operation-notice").count(), 0);
  assert.equal(p.metrics.writes, 0);
}

try {
  const p = await login(input["管理员"], false);
  let navigations = 0;
  p.on("request", req => { if (req.isNavigationRequest()) navigations++; });
  step("登录后进入商品列表，已访问登录页");
  await click(p, menu(p, "商品管理"), "GET", products);
  await complete(p);
  await pause(p, products);
  await resume(p);
  assert.equal(navigations, 0);

  step("重新打开商品直链，本页未访问登录页");
  // 启用请求观察以关闭 HTTP 缓存，模拟新文档没有可用的登录页分包。
  await p.route("**/*", route => route.continue());
  await p.goto(origin + "/admin/products");
  await complete(p);
  const before = navigations;
  await pause(p, products);
  await resume(p);
  assert.equal(navigations, before);

  step("用户目录断网重读");
  await menu(p, "系统管理").click();
  await click(p, menu(p, "用户管理"), "GET", dir);
  await complete(p);
  // 目录刷新先核对办理资格。该读取中断后不再请求目录。
  await pause(p, "/api/auth/access-context");
  await resume(p);
  assert.equal(navigations, before);
  assert.deepEqual(faults, []);
  console.log("PASS 三次联网后均从页内核验本人、权限及工作台，无业务提交、文档重载或脚本异常");

  step("浏览器整页离线重载边界");
  await p.context().setOffline(true);
  try {
    await assert.rejects(p.reload({ waitUntil: "commit" }), /ERR_INTERNET_DISCONNECTED/);
  } finally {
    await p.context().setOffline(false);
  }
  await p.goto(origin + "/admin/products");
  await complete(p);
  assert.equal(p.metrics.writes, 0);
  assert.deepEqual(faults, []);
  console.log("PASS 无缓存时文档请求本身断开，恢复网络后重新打开成功");
  await p.close();
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/(ux-offline|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, error.name, lines.join(", "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
