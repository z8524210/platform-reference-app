// 仅供 T05 的独立回环夹具使用。账户来自私有临时目录，截图和日志避开登录凭据。
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const { T05_ORIGIN: origin, T05_WORK: work, T05_EVIDENCE: evidence } = process.env;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
assert.ok(path.isAbsolute(evidence) && evidence.startsWith(path.resolve("../.local/evidence/t05") + path.sep));
const input = async file => JSON.parse(await readFile(path.join(work, file), "utf8"));
const admin = await input("browser-input.json");
const member = await input("t05-browser.json");
const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
const nonce = randomUUID().slice(0, 7);
const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const row = (scope, value) => scope.getByRole("row").filter({ hasText: value });
const menu = (page, name) => page.getByRole("navigation").getByRole("menuitem", { name, exact: true });
const dialog = page => page.getByRole("dialog");
const option = (page, text) => page.getByRole("option", { name: text, exact: true });
const failures = [];
let stage = "浏览器登录";

async function capture(page, name) {
  assert.equal(await page.locator('input[type="password"]').count(), 0);
  await page.locator(".el-message:visible").last().waitFor({ state: "hidden" });
  await writeFile(path.join(evidence, name + ".png"), await page.screenshot({ animations: "disabled" }),
    { flag: "wx", mode: 0o600 });
}

async function login(account) {
  const page = await browser.newPage({ viewport: { width: 1500, height: 1020 }, locale: "zh-CN", reducedMotion: "reduce" });
  page.on("pageerror", () => failures.push(stage));
  page.setDefaultTimeout(10000);
  await page.goto(origin + "/login");
  await page.locator("#login-username").fill(account.username);
  await page.locator("#login-password").fill(account.password);
  await button(page, "登录").click();
  await page.waitForURL("**/overview");
  await menu(page, "系统管理").click();
  return page;
}

async function action(page, control, method, endpoint) {
  const [response] = await Promise.all([
    page.waitForResponse(result => result.request().method() === method && endpoint.test(new URL(result.url()).pathname)),
    control.click()
  ]);
  assert.equal(response.status(), 200);
  assert.equal((await response.json()).code, "0");
}

async function save(page, method, endpoint, label = "保存") {
  await action(page, button(dialog(page), label), method, endpoint);
  await dialog(page).waitFor({ state: "hidden" });
}

async function cycle(page, code) {
  for (const label of ["停用", "启用"]) {
    await button(row(page, code), label).click();
    await action(page, button(page.locator(".el-message-box"), "确认"), "PUT", /\/status$/);
    await button(row(page, code), label === "启用" ? "停用" : "启用").waitFor();
  }
}

async function search(page, parent, text) {
  await parent.locator(".catalog-search input").first().fill(text);
  await action(page, button(parent, "查询"), "GET", /\/(warehouses|products)$/);
}

async function authorize(page, mode, code) {
  stage = "仓库授权 · " + mode;
  await button(row(page, member.username), "仓库授权").click();
  const panel = dialog(page);
  const check = button(panel, "核对变更");
  await panel.getByText(mode, { exact: true }).click();
  if (mode === "指定仓库") {
    assert.ok(await check.isDisabled());
    await row(panel, code).waitFor();
    await search(page, panel, code);
    await row(panel, code).locator("label.el-checkbox").click();
    await panel.getByText(/已选 1 /).waitFor();
    await action(page, button(panel, "重置"), "GET", /\/warehouses$/);
    await action(page, panel.locator(".btn-next"), "GET", /\/warehouses$/);
    await panel.getByText(/已选 1 /).waitFor();
    await action(page, panel.locator(".btn-prev"), "GET", /\/warehouses$/);
    assert.ok(await row(panel, code).getByRole("checkbox").isChecked());
    await capture(page, "scope-selection");
  }
  await action(page, check, "POST", /\/warehouse-scope\/impact$/);
  const submit = button(panel, "确认保存");
  await submit.waitFor();
  if (mode !== "无仓库权限") {
    // 两次扩权分别核对新、旧指定仓库。等标签入场完成后再留证，避免截图误呈为空范围。
    const tag = panel.locator(".changes .tags .el-tag").filter({ hasText: code });
    await tag.waitFor();
    await tag.evaluate(async element => {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      await Promise.all(element.getAnimations().map(animation => animation.finished));
    });
    assert.ok(await tag.isVisible());
  }
  if (mode === "无仓库权限") {
    assert.equal(await panel.getByRole("checkbox").count(), 0);
  } else {
    assert.ok(await submit.isDisabled());
    await panel.getByText(/掌握原密码或有效会话/).waitFor();
    if (mode === "全部仓库") await panel.getByText(/包括将来新增/).waitFor();
    await capture(page, mode === "指定仓库" ? "scope-sensitive" : "scope-all");
    await panel.locator("label.el-checkbox").click();
  }
  await save(page, "PUT", /\/warehouse-scope$/, "确认保存");
}

try {
  const page = await login(admin);
  stage = "权限目录与核心保护";
  await menu(page, "权限目录").click();
  await row(page, "product:create").waitFor();
  assert.equal(await row(page, "product:create").locator(".el-switch").count(), 2);
  await action(page, page.locator(".btn-next"), "GET", /\/permissions$/);
  for (const code of ["organization:manage", "warehouse:scope:manage", "permission:policy:manage"]) {
    await row(page, code).waitFor();
    assert.equal(await row(page, code).locator(".el-switch").count(), 0);
  }
  await capture(page, "directory");

  stage = "组织新增、编辑、启停及移动";
  const hqCode = "HQ-" + nonce;
  const teamCode = "DC-" + nonce;
  await menu(page, "组织管理").click();
  await button(page, "新增组织").click();
  await page.locator("#organization-code").fill(hqCode);
  await page.locator("#organization-name").fill("华东分公司");
  await save(page, "POST", /\/organizations$/);
  await button(row(page, hqCode), "新增下级").click();
  await page.locator("#organization-code").fill(teamCode);
  await page.locator("#organization-name").fill("配送部");
  await save(page, "POST", /\/organizations$/);
  await button(row(page, teamCode), "编辑").click();
  assert.ok(await page.locator("#organization-code").isDisabled());
  await page.locator("#organization-name").fill("华东配送中心");
  await save(page, "PUT", /\/organizations\/\d+$/);
  await row(page, teamCode).getByText("华东配送中心").waitFor();
  await cycle(page, teamCode);
  await capture(page, "organization");
  await button(row(page, teamCode), "移动").click();
  await dialog(page).locator(".el-select").click();
  await option(page, "顶级组织").click();
  await save(page, "PUT", /\/move$/, "确认移动");
  console.log("PASS 组织树、下级新增、编辑、停用与启用、移动");

  stage = "商品新增、查询、编辑和启停";
  const productCode = "P-" + nonce;
  await menu(page, "商品管理").click();
  await button(page, "新增商品").click();
  await page.locator("#product-code").fill(productCode);
  await page.locator("#product-name").fill("档案盒");
  await page.locator("#product-unit").fill("个");
  await save(page, "POST", /\/products$/);
  await search(page, page, productCode);
  await button(row(page, productCode), "编辑").click();
  assert.ok(await page.locator("#product-code").isDisabled() && await page.locator("#product-unit").isDisabled());
  await page.locator("#product-name").fill("加厚档案盒");
  await page.locator("#product-description").fill("蓝色 55 mm");
  await save(page, "PUT", /\/products\/\d+$/);
  await cycle(page, productCode);
  await button(row(page, productCode), "详情").click();
  await dialog(page).getByText("加厚档案盒").waitFor();
  await capture(page, "product");
  await page.keyboard.press("Escape");
  await dialog(page).waitFor({ state: "hidden" });
  console.log("PASS 商品查询、固定编码与计量单位、维护和启停");

  stage = "仓库新增、组织选择和编辑";
  const code = "WH-" + nonce;
  await menu(page, "仓库管理").click();
  await button(page, "新增仓库").click();
  await page.locator("#warehouse-code").fill(code);
  await page.locator("#warehouse-name").fill("松江一仓");
  await dialog(page).locator(".el-select").click();
  await option(page, "华东配送中心 · " + teamCode).click();
  await page.locator("#warehouse-address").fill("松江区");
  await save(page, "POST", /\/warehouses$/);
  await search(page, page, code);
  await button(row(page, code), "编辑").click();
  assert.ok(await page.locator("#warehouse-code").isDisabled());
  await page.locator("#warehouse-name").fill("松江中心仓");
  await save(page, "PUT", /\/warehouses\/\d+$/);
  await cycle(page, code);
  await row(page, code).getByText("华东配送中心").waitFor();
  await capture(page, "warehouse");
  console.log("PASS 仓库查询、组织选择、维护和启停");

  stage = "普通账户无范围";
  const other = await login(member);
  await menu(other, "仓库管理").click();
  assert.equal(await menu(other, "组织管理").count(), 0);
  assert.equal(await menu(other, "用户管理").count(), 0);
  await other.getByText(/当前授权范围内暂无/).waitFor();
  assert.equal(await button(other, "新增仓库").count(), 0);
  await menu(page, "用户管理").click();
  await authorize(page, "指定仓库", code);

  stage = "普通账户指定仓库";
  await button(other, "刷新").click();
  await row(other, code).getByText("松江中心仓").waitFor();
  assert.equal(await other.locator(".el-table__row").count(), 1);
  assert.equal(await button(other, "新增仓库").count(), 0);
  await button(row(other, code), "详情").click();
  await dialog(other).getByText("华东配送中心").waitFor();
  await capture(other, "warehouse-limited");
  await other.keyboard.press("Escape");
  await dialog(other).waitFor({ state: "hidden" });
  await authorize(page, "全部仓库", code);
  await button(other, "刷新").click();
  await button(other, "新增仓库").waitFor();
  await row(other, "W25").waitFor();
  await authorize(page, "无仓库权限", code);
  await button(other, "刷新").click();
  await other.getByText(/当前授权范围内暂无/).waitFor();
  await button(other, "新增仓库").waitFor({ state: "hidden" });
  await capture(other, "warehouse-revoked");
  assert.equal(failures.length, 0);
  console.log("PASS 指定范围搜索与跨页保留、敏感扩大与全仓确认、普通撤销、同页动态刷新、普通账户最小菜单");
} catch (error) {
  const lines = error.stack?.split("\n").filter(line => line.includes("t05-browser.mjs")).map(line => line.split(":").slice(-2).join(":"));
  console.error("失败阶段", stage, error.name, lines);
  process.exitCode = 1;
} finally {
  await browser.close();
}
