// 仅供 t04_r02.py 建立的独立回环实例。每个角色使用隔离 Chrome 上下文，禁止截图密码输入。
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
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
  // 两页均核实后才解除禁用。外层 span 不具备 HTML disabled 语义，不能仅等待它可见。
  const control = row(page, code).locator(".el-switch").nth(index);
  await control.locator("input:enabled").waitFor({ state: "attached" });
  await control.click();
  const restore = text === "恢复生效";
  if (!restore) await page.locator(".el-message-box").getByText(text, { exact: false }).waitFor();
  if (restore) {
    await page.getByRole("dialog").getByText(/恢复生效/).first().waitFor();
    await page.getByRole("dialog").locator("label.el-checkbox").waitFor();
    await capture(page,"restore");
  }
  const result = page.waitForResponse(r => r.request().method() === "PUT" && r.url().includes("/admin/permissions/"));
  const reload = page.waitForResponse(r => r.request().method() === "GET" && r.url().includes("/admin/permissions?"));
  if (restore) {
    const dialog = page.getByRole("dialog", { name: "确认启用权限" });
    await dialog.locator("label.el-checkbox").click();
    await button(dialog, "确认启用权限").click();
  } else await confirm(page);
  assert.equal((await result).status(), status);
  assert.equal((await reload).status(), 200);
  await row(page, code).waitFor();
}
let stage = "权限目录";
try {
  const page = await login(admin.username, admin.password);
  await menu(page, "权限目录").click();
  await page.getByText("显示编码", { exact: true }).click();
  const core = row(page, "permission:policy:manage");
  await row(page, "user:create").waitFor();
  await capture(page, "directory");
  // 策略管理来自第二页。通过完整目录查找仍须保持只读，清空后可继续操作第一页的权限。
  const keyword = page.locator("#permission-keyword");
  await keyword.fill(" PERMISSION:POLICY:MANAGE ");
  await core.waitFor();
  assert.equal(await row(page, "user:create").count(), 0);
  assert.equal(await core.locator(".el-switch").count(), 0);
  await core.scrollIntoViewIfNeeded();
  await capture(page, "core");
  await keyword.clear();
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
  await toggle(page, "user:read", 1, 204, "失去这项保护");
  await toggle(page, "user:read", 1, 204, "密码泄漏");
  await capture(page, "additional");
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
  const risk = page.getByRole("dialog", { name: "确认授予角色" });
  const submit = button(risk, "确认授予角色");
  await submit.waitFor();
  assert.ok(await submit.isDisabled());
  assert.equal(await risk.locator("input:not([type=checkbox])").count(), 0);
  await risk.getByText(/user:reset-password/).waitFor();
  await capture(page, "risk");
  await risk.locator("label.el-checkbox").click();
  await submit.click();
  await button(row(dialog, fixture.itRole).first(), "解除").waitFor();
  await risk.waitFor({ state: "hidden" });
  await capture(page, "assigned");
  const promoted = await login(fixture.staff, fixture.staffPassword);
  await menu(promoted, "用户管理").click();
  await row(promoted, fixture.staff).waitFor();
  console.log("PASS 勾选确认、原凭据登录及角色关系");
  await dialog.getByRole("button", { name: /关闭|Close/i }).first().click();
  await menu(page, "角色管理").click();
  stage = "批量确认";
  await button(row(page, process.env.R03_BATCH), "配置权限").click();
  const item = page.locator('.permission-row[data-code="user:update"]');
  const bind = button(item, "添加");
  await bind.click();
  const batch = page.getByRole("dialog", { name: "确认绑定权限" });
  const apply = button(batch, "确认绑定权限");
  const field = batch.locator("#risk-text");
  await batch.getByText(/已关联 2 个账户，当前 2 个账户/).waitFor();
  assert.ok(await apply.isDisabled());
  await capture(page, "batch");
  await field.fill("我已知悉");
  assert.ok(await apply.isDisabled());
  await field.fill("我已了解该风险");
  assert.ok(await apply.isEnabled());
  await button(batch, "取消").click();
  await bind.click();
  await field.waitFor();
  assert.equal(await field.inputValue(), "");
  await field.fill("我已了解该风险");
  // 另一位登录同一系统账户的管理员在普通角色上新增成员，旧确认必须失效。
  const second = await login(admin.username, admin.password);
  await menu(second, "用户管理").click();
  await button(row(second, "member1."), "角色").click();
  const roles = second.getByRole("dialog").first();
  await button(row(roles, process.env.R03_BATCH), "授予").click();
  const ordinary = second.getByRole("dialog", { name: "确认授予角色" });
  await button(ordinary, "确认授予角色").waitFor();
  assert.equal(await ordinary.locator("input").count(), 0);
  await button(ordinary, "确认授予角色").click();
  await button(row(roles, process.env.R03_BATCH).first(), "解除").waitFor();
  const stale = page.waitForResponse(r => r.request().method() === "PUT" && r.url().includes("/admin/roles/"));
  await apply.click();
  assert.equal((await stale).status(), 409);
  await batch.getByText(/已关联 3 个账户，当前 3 个账户/).waitFor();
  assert.equal(await field.inputValue(), "");
  assert.ok(await apply.isDisabled());
  await capture(page, "changed");
  await field.fill("我已了解该风险");
  await capture(page, "text");
  await apply.click();
  await button(item, "解除").waitFor();
  await batch.waitFor({ state: "hidden" });
  await capture(page, "bound");
  console.log("PASS 批量影响、精确文字、取消清空、权限关系");
} catch (error) {
  console.error("失败阶段", stage, error.name, error.stack?.split("\n").filter(line => line.includes("t04-r02-browser.mjs")).map(line => line.split(":").slice(-2).join(":")));
  process.exitCode = 1;
} finally {
  await browser.close();
}
