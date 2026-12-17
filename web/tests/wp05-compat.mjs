// 仅供 wp05_compat.py 独占回环夹具。真实生产构建，不替换页面请求和响应。
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.R02_ORIGIN;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const input = JSON.parse(await readFile(path.join(process.env.R02_WORK, "compat.json"), "utf8"));
const staff = "compat.staff";
const secret = input.secret;
const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const row = (scope, value) => scope.getByRole("row").filter({ hasText: value });
const menu = (page, name) => page.getByRole("navigation").getByRole("menuitem", { name, exact: true });
const dialog = (page, name) => page.getByRole("dialog", { name, exact: true });
const users = "/api/admin/users";
let stage = "登录";
let pageError = false;

async function capture(page, name) {
  await page.locator(".el-message:visible").last().waitFor({ state: "hidden" });
  assert.equal(await page.locator('input[type="password"]').count(), 0);
  await writeFile(path.join(process.env.R02_EVIDENCE, name + ".png"),
    await page.screenshot({ animations: "disabled" }), { flag: "wx", mode: 0o600 });
}

async function click(page, control, method, resource) {
  const [response] = await Promise.all([
    page.waitForResponse(r => r.request().method() === method && new URL(r.url()).pathname === resource),
    control.click()
  ]);
  assert.equal(response.status(), 200);
  const body = await response.json();
  assert.equal(body.code, "0");
  return body.data;
}

async function login(username, password) {
  const page = await browser.newPage({ viewport: { width: 1560, height: 1050 }, locale: "zh-CN" });
  page.on("pageerror", () => { pageError = true; });
  page.setDefaultTimeout(12000);
  await page.goto(origin + "/login");
  await page.locator("#login-username").fill(username);
  await page.locator("#login-password").fill(password);
  const access = await click(page, button(page, "登录"), "GET", "/api/auth/access-context");
  await page.waitForURL("**/overview");
  return { page, access };
}

async function grant(page, panel, id, key, code, kind) {
  const role = row(panel, "compat-" + key);
  const resource = users + "/" + id + "/roles/" + input[key];
  const preview = await click(page, button(role, "授予"), "GET", resource + "/impact");
  assert.equal(preview.kind, kind);
  assert.equal(preview.accountImpact.verified, true);
  assert.deepEqual(preview.accountImpact.codes, [code]);
  const prompt = dialog(page, "确认授予角色");
  const submit = button(prompt, "确认授予角色");
  await submit.waitFor();
  if (kind === "CHECK") {
    assert.match(preview.fingerprint, /^[0-9a-f]{64}$/);
    assert.ok(await submit.isDisabled());
    await prompt.getByText(/user:read/).waitFor();
    await capture(page, "reader-check");
    await prompt.locator("label.el-checkbox").click();
  } else {
    assert.equal(preview.fingerprint, null);
    assert.equal(await prompt.locator("label.el-checkbox").count(), 0);
    assert.ok(await submit.isEnabled());
    await capture(page, "directory-none");
  }
  assert.equal(await click(page, submit, "PUT", resource), true);
  await prompt.waitFor({ state: "hidden" });
  await button(role.first(), "解除").waitFor();
  return resource;
}

try {
  console.log("Chromium", browser.version());
  const { page } = await login(input.username, input.password);
  await menu(page, "系统管理").click();
  stage = "原版权限分类与客户名称";
  await menu(page, "权限目录").click();
  const keyword = page.locator("#permission-keyword");
  await keyword.fill("user:read");
  await row(page, "user:read").getByText("客户保留名称", { exact: true }).waitFor();
  await capture(page, "custom-name");
  await keyword.fill("user:directory:read");
  await row(page, "user:directory:read").getByText("未分类", { exact: true }).waitFor();
  await capture(page, "unclassified");
  console.log("PASS 原页面显示客户保留名称，新目录编码归入未分类");
  stage = "旧列表和开户";
  const list = await click(page, menu(page, "用户管理"), "GET", users);
  assert.equal(list.totalItems, 1);
  await row(page, input.username).waitFor();
  await button(page, "创建用户").click();
  await page.locator("#admin-username").fill(staff);
  await page.locator("#profile-nickname").fill("客服");
  await page.locator("#profile-email").fill("service@example.invalid");
  await page.locator("#admin-password").fill(secret);
  const created = await click(page, button(dialog(page, "创建用户"), "保存"), "POST", users);
  assert.equal(created.username, staff);
  await page.getByText("账户已创建", { exact: false }).waitFor();
  const account = row(page, staff);
  stage = "双权编辑";
  await button(account, "编辑资料").click();
  await page.locator("#profile-nickname").fill("客户服务");
  const saved = await click(page, button(dialog(page, "编辑资料"), "保存"), "PUT", users + "/" + created.id + "/profile");
  assert.equal(saved.profile.email, "service@example.invalid");
  await account.getByText("客户服务", { exact: true }).waitFor();
  await capture(page, "managed");
  console.log("PASS 原列表、开户回执、编辑资料、保留邮箱");
  stage = "普通授予";
  await button(account, "角色").click();
  const panel = dialog(page, "分配角色");
  const link = await grant(page, panel, created.id, "directory", "user:directory:read", "NONE");
  stage = "仅目录旧菜单";
  const directory = await login(staff, secret);
  assert.deepEqual(directory.access.permissions, ["user:directory:read"]);
  assert.ok(directory.access.menus.some(m => m.children.some(child => child.route === "UserManagement")));
  assert.equal(await menu(directory.page, "系统管理").count(), 0);
  await capture(directory.page, "directory-only");
  await directory.page.close();
  stage = "普通授权解除";
  const impact = await click(page, button(row(panel, "compat-directory").first(), "解除"), "GET", link + "/removal-impact");
  assert.equal(impact.accountImpact.direction, "REMOVE");
  assert.equal(await click(page, button(page.locator(".el-message-box"), "确认解除"), "DELETE", link), true);
  await button(row(panel, "compat-directory"), "授予").waitFor();
  console.log("PASS 普通授权 NONE 无指纹、仅目录有服务端菜单但旧页面无入口、解除及预览解码");
  stage = "敏感授予";
  await grant(page, panel, created.id, "reader", "user:read", "CHECK");
  await panel.getByRole("button", { name: /关闭|Close/i }).first().click();
  await account.getByText("受保护", { exact: true }).waitFor();
  await capture(page, "protected");
  stage = "仅完整读取的查看岗位";
  const reader = await login(staff, secret);
  assert.deepEqual(reader.access.permissions, ["user:read"]);
  await menu(reader.page, "系统管理").click();
  const visible = await click(reader.page, menu(reader.page, "用户管理"), "GET", users);
  assert.equal(visible.items.length, 2);
  assert.ok(visible.items.every(item => item.protectedAccount === null && item.actions.length === 0));
  const target = row(reader.page, staff);
  await target.waitFor();
  assert.equal(await target.getByText("受保护", { exact: true }).count(), 0);
  assert.equal(await button(reader.page, "创建用户").count(), 0);
  assert.equal(await button(target, "编辑资料").count(), 0);
  stage = "仅完整读取的详情";
  const profile = await click(reader.page, button(target, "详情"), "GET", users + "/" + created.id);
  assert.equal(profile.protectedAccount, null);
  const detail = dialog(reader.page, "用户详情");
  for (const value of [created.id, staff, "客户服务", "service@example.invalid"]) {
    await detail.getByText(value, { exact: true }).waitFor();
  }
  await capture(reader.page, "reader-detail");
  assert.equal(pageError, false);
  console.log("PASS CHECK 指纹及勾选确认，管理人员可见保护标记，仅完整读取有详情，无保护标记、创建或编辑");
} catch (error) {
  // 登录及开户使用一次性凭据，禁止输出调用参数、原始断言值或页面。
  console.error("FAIL", stage, error.name);
  process.exitCode = 1;
} finally {
  await browser.close();
}
