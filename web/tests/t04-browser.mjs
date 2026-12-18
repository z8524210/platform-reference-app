// 在隔离测试库和 HTTPS 回环站点运行。仅输出阶段和状态码，截图均在关闭密码表单后采集。
import assert from "node:assert/strict";
import { createHash, randomUUID, X509Certificate } from "node:crypto";
import { readFile } from "node:fs/promises";
import path from "node:path";

const origin = process.env.T04_BROWSER_ORIGIN || "https://127.0.0.1:15443";
assert.equal(new URL(origin).hostname, "127.0.0.1");
assert.equal(new URL(origin).protocol, "https:");
const cert = new X509Certificate(await readFile(process.env.T04_TLS_CERT));
const spki = cert.publicKey.export({ type: "spki", format: "der" });
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const credentials = JSON.parse(await readFile(process.env.T04_BROWSER_INPUT, "utf8"));
const evidence = process.env.T04_EVIDENCE;
const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE,
  args: ["--ignore-certificate-errors-spki-list=" + createHash("sha256").update(spki).digest("base64")] });
const recent = [];
let stage = "连接";
async function openPage() {
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 }, locale: "zh-CN" });
  const page = await context.newPage();
  page.setDefaultTimeout(9000);
  page.on("response", response => {
    const pathname = new URL(response.url()).pathname;
    if (pathname.startsWith("/api/")) {
      recent.push(pathname + "=" + response.status());
      if (recent.length > 8) recent.shift();
    }
  });
  return page;
}
const btn = (page, name) => page.getByRole("button", { name, exact: true });
const text = (page, value) => page.getByText(value, { exact: true });
const row = (page, value) => page.getByRole("row").filter({ hasText: value });
const menu = (page, name) => page.getByRole("navigation").getByRole("menuitem", { name, exact: true });
const dialog = page => page.getByRole("dialog").first();
const api = (page, pathname, method = "GET") => page.waitForResponse(r =>
  new URL(r.url()).pathname === pathname && r.request().method() === method);
async function login(page, username, password) {
  await page.goto(origin + "/login");
  await page.locator("#login-username").fill(username);
  await page.locator("#login-password").fill(password);
  await btn(page, "登录").click();
  await page.waitForURL("**/overview");
  await text(page, "UP").waitFor();
}
async function navigate(page, name) {
  if (["角色管理", "用户管理", "权限目录"].includes(name) && !await menu(page, name).isVisible()) {
    await menu(page, "系统管理").click();
  }
  await menu(page, name).click();
  await page.getByRole("heading", { name, exact: true }).waitFor();
}
async function capture(page, name) {
  assert.equal(await page.locator('input[type="password"]:visible').count(), 0);
  if (name !== "revoked-feedback") await page.locator(".el-message:visible").last().waitFor({ state: "hidden" });
  await page.screenshot({ path: path.join(evidence, name + ".png"), animations: "disabled" });
}
async function confirm(page, scope, action) {
  await btn(scope, action).click();
  await btn(page.getByRole("alertdialog").or(page.locator(".el-message-box")).first(), ["解除", "恢复"].includes(action) ? "确认" + action : "确认").click();
}
async function closeDialog(page) {
  await dialog(page).locator(".el-dialog__headerbtn").click();
  await dialog(page).waitFor({ state: "hidden" });
}
const suffix = randomUUID().slice(0, 8);
const username = "reader-" + suffix;
const code = "read-" + suffix;
const roleName = "查询角色 " + suffix;
const initialPassword = randomUUID();
try {
  const admin = await openPage();
  const ordinary = await openPage();
  stage = "管理员登录与菜单";
  await login(admin, credentials.username, credentials.password);
  await menu(admin, "系统管理").click();
  await menu(admin, "用户管理").waitFor();
  await capture(admin, "admin-menu");
  console.log("PASS 管理员登录、系统管理菜单");
  stage = "用户创建、详情、资料";
  await navigate(admin, "用户管理");
  await btn(admin, "创建用户").click();
  await admin.locator("#admin-username").fill(username);
  await admin.locator("#profile-nickname").fill("查询账户 " + suffix);
  await admin.locator("#admin-password").fill(initialPassword);
  await btn(dialog(admin), "保存").click();
  const userRow = row(admin, username);
  await userRow.waitFor();
  await btn(userRow, "详情").click();
  await text(dialog(admin), "查询账户 " + suffix).waitFor();
  await closeDialog(admin);
  await btn(userRow, "编辑资料").click();
  await admin.locator("#profile-nickname").fill("用户查询员 " + suffix);
  await btn(dialog(admin), "保存").click();
  await text(userRow, "用户查询员 " + suffix).waitFor();
  await capture(admin, "users");
  console.log("PASS 创建用户、查询详情、编辑资料");
  stage = "角色创建、资料和启停";
  await navigate(admin, "角色管理");
  await btn(admin, "创建角色").click();
  await admin.locator("#role-code").fill(code);
  await admin.locator("#role-name").fill(roleName);
  await admin.locator("#role-description").fill("允许查看用户列表");
  await btn(dialog(admin), "保存").click();
  const roleRow = row(admin, code);
  await roleRow.waitFor();
  await btn(roleRow, "编辑").click();
  await admin.locator("#role-description").fill("仅查询全局用户");
  await btn(dialog(admin), "保存").click();
  await text(roleRow, "仅查询全局用户").waitFor();
  await confirm(admin, roleRow, "停用");
  await btn(roleRow, "启用").waitFor();
  await confirm(admin, roleRow, "启用");
  await btn(roleRow, "停用").waitFor();
  await capture(admin, "roles");
  console.log("PASS 创建角色、修改资料、停用与启用");
  stage = "权限绑定及目录";
  await btn(roleRow, "权限分配").click();
  const candidate = row(dialog(admin), "user:read");
  await confirm(admin, candidate, "授予");
  await btn(row(dialog(admin), "user:read").first(), "解除").waitFor();
  await text(row(dialog(admin), "user:create"), "不可委派").waitFor();
  await capture(admin, "role-permissions");
  await closeDialog(admin);
  await navigate(admin, "权限目录");
  await text(admin, "user:read").waitFor();
  await capture(admin, "permission-directory");
  console.log("PASS 单项绑定、敏感权限不可委派提示、只读目录");
  stage = "用户角色授予";
  await navigate(admin, "用户管理");
  await btn(userRow, "角色").click();
  await confirm(admin, row(dialog(admin), code), "授予");
  await btn(row(dialog(admin), code).first(), "解除").waitFor();
  await capture(admin, "user-roles");
  await closeDialog(admin);
  stage = "普通账户受限视图";
  await login(ordinary, username, initialPassword);
  await navigate(ordinary, "用户管理");
  await row(ordinary, username).waitFor();
  assert.equal(await btn(ordinary, "创建用户").count(), 0);
  assert.equal(await btn(ordinary, "重置密码").count(), 0);
  assert.equal(await menu(ordinary, "角色管理").count(), 0);
  assert.equal(await menu(ordinary, "权限目录").count(), 0);
  await capture(ordinary, "ordinary-users");
  console.log("PASS 实际普通账户仅有用户查询菜单与详情按钮");
  stage = "撤权后的实际业务请求与路由";
  await btn(userRow, "角色").click();
  await confirm(admin, row(dialog(admin), code).first(), "解除");
  await btn(row(dialog(admin), code), "授予").waitFor();
  await closeDialog(admin);
  let readsAfterRevoke = 0;
  const countContext = r => { if (new URL(r.url()).pathname === "/api/auth/access-context") readsAfterRevoke++; };
  ordinary.on("request", countContext);
  const denied = api(ordinary, "/api/admin/users");
  await btn(ordinary, "刷新").click();
  assert.equal((await denied).status(), 403);
  await ordinary.waitForURL("**/overview");
  await ordinary.getByText("权限已更新，请重新选择可访问的页面。", { exact: true }).waitFor();
  await capture(ordinary, "revoked-feedback");
  assert.ok(readsAfterRevoke >= 1 && readsAfterRevoke <= 3, "降权返回概览应合并重复的导航调度");
  ordinary.off("request", countContext);
  assert.equal(await menu(ordinary, "系统管理").count(), 0);
  await ordinary.goto(origin + "/admin/roles");
  await ordinary.waitForURL("**/overview");
  await ordinary.getByText("当前账户没有该页面的访问权限。", { exact: true }).waitFor();
  console.log("PASS 已提交撤权后原页面刷新收到 403，返回概览；受限路由直达返回概览");
  stage = "本人改密与重新登录";
  await navigate(ordinary, "个人中心");
  const replacement = randomUUID();
  await ordinary.locator("#current-password").fill(initialPassword);
  await ordinary.locator("#next-password").fill(replacement);
  await ordinary.locator("#confirm-password").fill(replacement);
  await btn(ordinary, "修改密码并重新登录").click();
  await ordinary.waitForURL("**/login");
  await text(ordinary, "密码已修改，请使用新密码重新登录。").waitFor();
  await login(ordinary, username, replacement);
  console.log("PASS 无管理权限的本人改密与新密码登录");
  stage = "管理员重置密码与账户启停";
  await btn(userRow, "重置密码").click();
  const reset = randomUUID();
  await admin.locator("#admin-password").fill(reset);
  await btn(dialog(admin), "确认重置密码").click();
  await dialog(admin).waitFor({ state: "hidden" });
  await login(ordinary, username, reset);
  await confirm(admin, userRow, "停用");
  await btn(userRow, "恢复").waitFor();
  await confirm(admin, userRow, "恢复");
  await btn(userRow, "停用").waitFor();
  console.log("PASS 管理员重置、新密码登录、停用与恢复");
} catch (failure) {
  // Playwright 原始调用栈可能包含填入表单的值；仅记录阶段、异常类、状态与固定反馈。
  console.error("FAIL", stage, failure.name, recent.join(","));
  process.exitCode = 1;
} finally {
  await browser.close();
}
