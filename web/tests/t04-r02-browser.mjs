// 仅供 t04_r02.py 建立的独立回环实例。每个角色使用隔离 Chrome 上下文，禁止截图密码输入。
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { randomUUID } from "node:crypto";
import path from "node:path";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.R02_ORIGIN;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const input = async file => JSON.parse(await readFile(path.join(process.env.R02_WORK, file), "utf8"));
const admin = await input("browser-input.json");
const fixture = await input("r02-browser.json");
const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const row = (scope, value) => scope.getByRole("row").filter({ hasText: value });
const menu = (page, name) => page.getByRole("navigation").getByRole("menuitem", { name, exact: true });
const confirm = page => button(page.locator(".el-message-box"), "确认").click();
async function capture(page, file) {
  assert.equal(await page.locator('input[type="password"]:visible').count(), 0);
  await page.locator(".el-message:visible").last().waitFor({ state: "hidden" });
  await page.screenshot({ path: path.join(process.env.R02_EVIDENCE, file + ".png"), animations: "disabled" });
}
async function login(name, password) {
  const page = await browser.newPage({ viewport: { width: 1560, height: 1050 }, locale: "zh-CN" });
  page.setDefaultTimeout(12000);
  await page.goto(origin + "/login");
  await page.locator("#login-username").fill(name);
  await page.locator("#login-password").fill(password);
  await button(page, "登录").click();
  await page.waitForURL("**/overview");
  await menu(page, "系统管理").click();
  return page;
}
async function toggle(page, code, index, status, text) {
  await row(page, code).locator(".el-switch").nth(index).click();
  await page.locator(".el-message-box").getByText(text, { exact: false }).waitFor();
  const result = page.waitForResponse(r => r.request().method() === "PUT" && r.url().includes("/admin/permissions/"));
  const reload = page.waitForResponse(r => r.request().method() === "GET" && r.url().includes("/admin/permissions?"));
  await confirm(page);
  assert.equal((await result).status(), status);
  assert.equal((await reload).status(), 200);
  await row(page, code).waitFor();
}
let stage = "权限目录";
try {
  const page = await login(admin.username, admin.password);
  await menu(page, "权限目录").click();
  const core = row(page, "permission:policy:manage");
  await core.waitFor();
  assert.equal(await core.locator(".el-switch").count(), 0);
  await capture(page, "directory");
  await core.scrollIntoViewIfNeeded();
  await capture(page, "core");
  stage = "全局状态";
  await toggle(page, "user:create", 0, 204, "所有角色");
  await row(page, "user:create").getByText("停用", { exact: true }).waitFor();
  await capture(page, "disabled");
  await toggle(page, "user:create", 0, 204, "恢复生效");
  stage = "分配冲突";
  await toggle(page, "role:read", 0, 409, "已有绑定");
  await page.locator(".el-alert").filter({ hasText: fixture.reader }).waitFor();
  await page.locator(".admin-heading").scrollIntoViewIfNeeded();
  await capture(page, "conflict");
  stage = "调整允许分配";
  await toggle(page, "permission:read", 0, 204, "已有绑定");
  await row(page, "permission:read").getByText("禁止", { exact: true }).waitFor();
  await capture(page, "delegation");
  await toggle(page, "permission:read", 0, 204, "不会自动授予");
  stage = "额外保护";
  await toggle(page, "user:read", 1, 204, "密码泄漏");
  await capture(page, "additional");
  await toggle(page, "user:read", 1, 204, "失去这项保护");
  console.log("PASS 目录、核心只读、全局停用恢复、停用角色冲突及额外保护");
  for (const key of ["hr", "it"]) {
    stage = key;
    const manager = await login(...fixture[key]);
    await menu(manager, "用户管理").click();
    await row(manager, fixture.staff).waitFor();
    assert.equal(await menu(manager, "权限目录").count(), 0);
    assert.equal(await menu(manager, "角色管理").count(), 0);
    const action = key === "hr" ? "停用" : "重置密码";
    await button(row(manager, fixture.staff), action).waitFor();
    for (const target of [admin.username, fixture.hr[0], fixture.it[0]]) {
      await row(manager, target).waitFor();
      assert.equal(await button(row(manager, target), action).count(), 0);
    }
    await capture(manager, key);
    if (key === "hr") {
      await button(row(manager, fixture.staff), "编辑资料").click();
      await manager.locator("#profile-nickname").fill("客户服务");
      assert.equal(await manager.locator("#profile-avatar").count(), 0);
      await capture(manager, "profile");
      await button(manager.getByRole("dialog"), "保存").click();
      await row(manager, fixture.staff).getByText("客户服务").waitFor();
    }
    console.log("PASS", key, "菜单及受保护目标按钮");
  }
  stage = "敏感授予";
  await menu(page, "用户管理").click();
  await button(row(page, fixture.staff), "角色").click();
  const dialog = page.getByRole("dialog").first();
  await button(row(dialog, fixture.itRole), "授予").click();
  await confirm(page);
  await page.locator("#owner-name").fill(fixture.staff);
  const newPassword = randomUUID();
  await page.locator("#owner-password").fill(newPassword);
  await button(page, "重置密码并授予").click();
  await button(row(dialog, fixture.itRole).first(), "解除").waitFor();
  await page.locator("#owner-password").waitFor({ state: "detached" });
  await capture(page, "assigned");
  const promoted = await login(fixture.staff, newPassword);
  await menu(promoted, "用户管理").click();
  await row(promoted, fixture.staff).waitFor();
  console.log("PASS 交接后角色关系及新凭据登录");
} catch (error) {
  console.error("失败阶段", stage, error.name, error.stack?.split("\n").filter(line => line.includes("t04-r02-browser.mjs")).map(line => line.split(":").slice(-2).join(":")));
  process.exitCode = 1;
} finally {
  await browser.close();
}
