// 仅供 WP01 及 T05 回归 的独立回环夹具使用。账户来自私有临时目录，截图和日志避开登录凭据。
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const { T05_ORIGIN: origin, T05_WORK: work, T05_EVIDENCE: evidence } = process.env;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
assert.ok(path.isAbsolute(evidence) && evidence.startsWith(path.resolve("../.local/evidence/wp01") + path.sep));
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

const scopePath = /\/warehouse-scope$/;
const assignPath = /\/users\/\d+\/roles\/\d+$/;
const riskCheck = panel => panel.locator("label.el-checkbox:visible");
const pick = (panel, code, col = 0) => row(panel, code).locator("label.el-checkbox").nth(col).click();
const selected = (panel, code, col = 0) => row(panel, code).getByRole("checkbox").nth(col);
const mode = (panel, text, col = 0) => panel.locator(".modes .el-radio-group").nth(col).getByText(text, { exact: true }).click();
const sync = page => button(page.locator(".el-message-box"), "确认同步缩小").click();
const openRoles = async (page, account) => {
  await button(row(page, account.username), "角色").click();
  return page.getByRole("dialog", { name: account.username + " · 角色分配", exact: true });
};

async function openScope(page, account) {
  await action(page, button(row(page, account.username), "仓库授权"), "GET", scopePath);
  const panel = dialog(page);
  await panel.getByText("仓库查看范围", { exact: true }).waitFor();
  return panel;
}

async function visibleTag(tag) {
  await tag.waitFor();
  await tag.evaluate(async element => {
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    await Promise.all(element.getAnimations().map(animation => animation.finished));
  });
  assert.ok(await tag.isVisible());
}

async function preview(page, risk, picture, code) {
  const panel = dialog(page);
  await action(page, button(panel, "核对变更"), "POST", /\/warehouse-scope\/impact$/);
  const submit = button(panel, "确认保存");
  await submit.waitFor();
  if (code) {
    await visibleTag(panel.locator(".changes .tags .el-tag").filter({ hasText: code }).first());
  }
  if (risk) {
    assert.ok(await submit.isDisabled());
    await panel.getByText(/掌握原密码或有效会话/).waitFor();
  } else {
    assert.equal(await panel.getByRole("checkbox").count(), 0);
  }
  if (picture) await capture(page, picture);
  if (risk) await riskCheck(panel).click();
  assert.ok(await submit.isEnabled());
}

async function submitScope(page, reread = false) {
  const panel = dialog(page);
  await action(page, button(panel, "确认保存"), "PUT", scopePath);
  const success = panel.getByText("本次仓库授权已保存");
  await success.waitFor();
  await panel.locator("button.el-button--primary").getByText("完成", { exact: true }).waitFor();
  assert.equal(await panel.locator(".receipt dd").count(), 2);
  if (reread) {
    await visibleTag(panel.locator("details[open] .el-tag").filter({ hasText: "维护范围内" }).first());
    await capture(page, "r02-saved-receipt");
    // 成功响应来自实际服务。仅使接下来的 GET 临时不可用，重试仍交给原服务。
    await page.route("**/warehouse-scope", route => route.fulfill({ status: 503, json: {} }), { times: 1 });
    await button(panel, "查看当前授权").click();
    await panel.getByText(/最新资料暂未加载/).waitFor();
    assert.ok(await success.isVisible());
    await capture(page, "e06-saved-refresh-unavailable");
    await action(page, button(panel, "查看当前授权"), "GET", scopePath);
    await panel.getByText(/当前配置符合预期/).waitFor();
    await capture(page, "scope-saved");
  }
  await button(panel, "完成").click();
  await panel.waitFor({ state: "hidden" });
}

async function partialScope(page) {
  await page.route("**/warehouse-scope", route => {
    assert.equal(route.request().method(), "GET");
    return route.fulfill({ status: 200, json: { code: "0", data: { version: "1" } } });
  }, { times: 1 });
}

async function grantRole(page, account, role, sensitive) {
  const panel = await openRoles(page, account);
  await button(row(panel, role), "授予").click();
  const confirm = page.getByRole("dialog", { name: "确认授予角色" });
  await button(confirm, "确认授予角色").waitFor();
  if (sensitive) {
    await confirm.locator(".personal-impact").filter({ hasText: /将获得新增仓库资格.*仍须选择有效组织/ }).waitFor();
    assert.ok(await button(confirm, "确认授予角色").isDisabled());
    await capture(page, "e04-role-and-full-view");
    await riskCheck(confirm).click();
  }
  await action(page, button(confirm, "确认授予角色"), "PUT", assignPath);
  await confirm.waitFor({ state: "hidden" });
  await row(panel, role).getByText("已分配", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await panel.waitFor({ state: "hidden" });
}

async function readonly(page, code) {
  const record = row(page, code);
  await record.getByText("只读", { exact: true }).waitFor();
  assert.equal(await button(record, "编辑").count(), 0);
  assert.equal(await button(record, "启用").count() + await button(record, "停用").count(), 0);
  await button(record, "详情").waitFor();
}

async function createWarehouse(page, code, org, checkDetail, name = "总部新仓") {
  await button(page, "新增仓库").click();
  await page.locator("#warehouse-code").fill(code);
  await page.locator("#warehouse-name").fill(name);
  await dialog(page).locator(".el-select").click();
  await option(page, org).click();
  await action(page, button(dialog(page), "保存"), "POST", /\/warehouses$/);
  await dialog(page).getByText("仓库创建成功").waitFor();
  for (const text of [code, name, org.split(" · ")[0]]) {
    await dialog(page).locator("dd").filter({ hasText: text }).waitFor();
  }
  if (checkDetail) {
    await capture(page, "e02-creation-receipt");
    await action(page, button(dialog(page), "查看仓库详情"), "GET", /\/warehouses\/\d+$/);
    await dialog(page).getByText("仓库详情").waitFor();
    await dialog(page).getByText(code).waitFor();
    await capture(page, "e02-creation-details");
    await page.route("**/admin/warehouses?*", route => route.fulfill({ status: 503, json: {} }), { times: 1 });
    await page.keyboard.press("Escape");
    await page.getByText("仓库已创建，最新列表暂未加载").waitFor();
    await capture(page, "e02-success-list-unavailable");
  } else await button(dialog(page), "返回列表").click();
  await dialog(page).waitFor({ state: "hidden" });
  await search(page, page, code);
  await readonly(page, code);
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
  await action(page, button(dialog(page), "保存"), "POST", /\/warehouses$/);
  await dialog(page).getByText("仓库创建成功").waitFor();
  await dialog(page).getByText(code).waitFor();
  await button(dialog(page), "返回列表").click();
  await dialog(page).waitFor({ state: "hidden" });
  await search(page, page, code);
  await button(row(page, code), "编辑").click();
  assert.ok(await page.locator("#warehouse-code").isDisabled());
  await page.locator("#warehouse-name").fill("松江中心仓");
  await save(page, "PUT", /\/warehouses\/\d+$/);
  await cycle(page, code);
  await row(page, code).getByText("华东配送中心").waitFor();
  await capture(page, "warehouse");
  console.log("PASS 仓库查询、组织选择、维护和启停");

  stage = "E03 普通账户有建档动作，但无仓库范围";
  const other = await login(member);
  await menu(other, "仓库管理").click();
  assert.equal(await menu(other, "组织管理").count(), 0);
  assert.equal(await menu(other, "用户管理").count(), 0);
  await other.getByText(/当前授权范围内暂无/).waitFor();
  assert.ok(await button(other, "新增仓库").isDisabled());
  await menu(page, "用户管理").click();

  stage = "E04 关联选择，跨页保留，提交前修改使确认失效";
  let panel = await openScope(page, member);
  await mode(panel, "指定仓库");
  assert.ok(await button(panel, "核对变更").isDisabled());
  await row(panel, code).waitFor();
  await search(page, panel, code);
  assert.ok(await selected(panel, code, 1).isDisabled());
  await pick(panel, code);
  await button(panel, "将已选查看仓库全部设为可维护").click();
  await panel.getByText(/查看 1 个.*维护 1 个/).waitFor();
  await action(page, button(panel, "重置"), "GET", /\/warehouses$/);
  await action(page, panel.locator(".btn-next"), "GET", /\/warehouses$/);
  await panel.getByText(/查看 1 个.*维护 1 个/).waitFor();
  await button(panel, "查看已选（1）").click();
  await row(panel, code).waitFor();
  await button(panel, "返回仓库目录").click();
  await action(page, panel.locator(".btn-prev"), "GET", /\/warehouses$/);
  assert.ok(await selected(panel, code).isChecked() && await selected(panel, code, 1).isChecked());
  await capture(page, "scope-selection");
  await preview(page, true, "scope-sensitive", code);
  await button(panel, "返回修改").click();
  await pick(panel, code);
  await button(page.locator(".el-message-box"), "保留原选择").click();
  await page.locator(".el-message-box").waitFor({ state: "hidden" });
  assert.ok(await selected(panel, code).isChecked() && await selected(panel, code, 1).isChecked());
  await preview(page, true);
  await submitScope(page);

  stage = "E03 原问题复现与转办指引";
  await button(other, "刷新").click();
  await row(other, code).getByText("松江中心仓").waitFor();
  assert.equal(await other.locator(".el-table__row").count(), 1);
  assert.ok(await button(other, "新增仓库").isDisabled());
  await other.getByText(/请联系总部人员代为新增.*请联系管理员核对角色和查看范围.*无需扩大维护范围/).waitFor();
  await capture(other, "e03-central-creation");
  await button(row(other, code), "详情").click();
  await dialog(other).getByText("华东配送中心").waitFor();
  await capture(other, "warehouse-limited");
  await other.keyboard.press("Escape");
  await dialog(other).waitFor({ state: "hidden" });

  stage = "E04 全仓查看，维护保留一仓";
  panel = await openScope(page, member);
  await mode(panel, "全部仓库");
  await panel.getByText(/查看 全部.*维护 1 个/).waitFor();
  await preview(page, true, "scope-all", code);
  await panel.getByText(/维护不自动包含/).waitFor();
  const gain = panel.locator(".creation-impact.el-alert--warning");
  await gain.getByText(/保存后，.+将获得新增仓库资格/).waitFor();
  await gain.getByText(/实际新增时仍须选择有效组织/).waitFor();
  assert.ok((await gain.boundingBox()).y < (await panel.locator(".changes").boundingBox()).y);
  await panel.locator(".range-change").nth(1).getByText(/不变/).waitFor();
  await submitScope(page, true);

  stage = "E01 全仓查看，指定仓库维护";
  await button(other, "刷新").click();
  await other.getByText("暂时无法新增仓库").waitFor({ state: "hidden" });
  assert.ok(await button(other, "新增仓库").isEnabled());
  await readonly(other, "W25");
  await other.getByText(/只读.*不在你的维护范围内/).waitFor();
  await capture(other, "e01-read-all-edit-one");
  await button(row(other, code), "编辑").click();
  await other.locator("#warehouse-address").fill("松江新区");
  await save(other, "PUT", /\/warehouses\/\d+$/);
  await row(other, code).getByText("松江新区").waitFor();
  const nanjing = "NJ-" + nonce;
  await createWarehouse(other, nanjing, "华东配送中心 · " + teamCode, false, "南京仓库");
  console.log("PASS E01、E03、E04 指定范围跨页保留、敏感扩权、同页动态刷新、局部编辑、全仓查看后建档且新仓只读");

  stage = "E03 收回全部仓库查看范围及同步缩小";
  panel = await openScope(page, member);
  await mode(panel, "指定仓库");
  await panel.getByText(/查看 1 个.*维护 1 个/).waitFor();
  await preview(page, false, "e03-creation-withdrawn", code);
  await panel.locator(".creation-impact.el-alert--warning").getByText(/保存后，.+将失去新增仓库资格/).waitFor();
  await submitScope(page);
  await button(other, "刷新").click();
  await other.getByText("暂时无法新增仓库").waitFor();
  assert.ok(await button(other, "新增仓库").isDisabled());
  panel = await openScope(page, member);
  await pick(panel, code);
  await page.locator(".el-message-box").getByText(/也将取消该仓库的维护范围/).waitFor();
  await capture(page, "e04-sync-shrink");
  await sync(page);
  await panel.getByText(/查看 0 个.*维护 0 个/).waitFor();
  await mode(panel, "不分配");
  await preview(page, false);
  await submitScope(page);
  await button(other, "重置").click();
  await other.getByText(/当前授权范围内暂无/).waitFor();
  assert.ok(await button(other, "新增仓库").isDisabled());
  await capture(other, "warehouse-revoked");

  stage = "E07 专项治理账户没有仓库维护范围";
  const governance = await login(member.governance);
  await menu(governance, "仓库管理").click();
  await readonly(governance, "W25");
  assert.equal(await button(governance, "编辑").count(), 0);
  await capture(governance, "e07-governance-read-only");
  await menu(governance, "用户管理").click();
  panel = await openScope(governance, member.hq);
  await mode(panel, "全部仓库");
  await button(panel, "将维护范围设为全部仓库（含未来新增）").click();
  await preview(governance, true, "e04-copy-all");
  await panel.getByText(/维护自动包含/).waitFor();
  await button(panel, "返回修改").click();
  await mode(panel, "不分配", 1);
  await preview(governance, true, "e07-governance-grant");
  await panel.getByText(/维护不自动包含/).waitFor();
  await submitScope(governance);

  stage = "E02 总部基础资料员无维护范围，旧筛选条件下建档核对";
  const hq = await login(member.hq);
  await menu(hq, "仓库管理").click();
  await readonly(hq, "W25");
  await search(hq, hq, "W25");
  await createWarehouse(hq, "CENTRAL-" + nonce, "HQ部门 · HQ", true);
  await capture(hq, "e02-new-warehouse-read-only");
  console.log("PASS E02、E07 专项治理账户配置全仓查看，基础资料员无维护范围仍可集中建档并核对结果");

  stage = "E04 先有全仓查看，再授予建档角色";
  panel = await openScope(page, member.viewer);
  await mode(panel, "全部仓库");
  await preview(page, true);
  await panel.getByText("仍不具备新增仓库资格。", { exact: true }).waitFor();
  await submitScope(page);
  const viewer = await login(member.viewer);
  await menu(viewer, "仓库管理").click();
  await readonly(viewer, "W25");
  assert.equal(await button(viewer, "新增仓库").count(), 0);
  await grantRole(page, member.viewer, "hq-team", true);
  await button(viewer, "刷新").click();
  await button(viewer, "新增仓库").waitFor();
  assert.ok(await button(viewer, "新增仓库").isEnabled());
  await capture(viewer, "e04-new-role");
  console.log("PASS E04 复制全部含未来新增、同步收缩提示、既有全仓查看与新增角色组合");

  stage = "E01 只有查看与编辑两个动作，全仓查看但仅维护 W25";
  panel = await openScope(page, member.transfer);
  await mode(panel, "指定仓库");
  await row(panel, "W25").waitFor();
  await pick(panel, "W25");
  await pick(panel, "W25", 1);
  await mode(panel, "全部仓库");
  await preview(page, true);
  await panel.getByText("仍不具备新增仓库资格。", { exact: true }).waitFor();
  await submitScope(page);
  const transferred = await login(member.transfer);
  await menu(transferred, "仓库管理").click();
  await button(row(transferred, "W25"), "编辑").waitFor();
  await readonly(transferred, "W24");
  assert.equal(await button(transferred, "新增仓库").count(), 0);
  assert.equal(await button(row(transferred, "W25"), "停用").count(), 0);
  await button(row(transferred, "W25"), "编辑").click();
  await transferred.locator("#warehouse-address").fill("库区北门");
  await save(transferred, "PUT", /\/warehouses\/\d+$/);
  await row(transferred, "W25").getByText("库区北门").waitFor();
  await capture(transferred, "e01-edit-only");
  stage = "R02-05 筛选后整页只读、按条件未命中、读取失败与恢复";
  await search(transferred, transferred, "W24");
  await readonly(transferred, "W24");
  assert.equal(await transferred.locator(".el-table__row").count(), 1);
  await transferred.locator(".readonly-hint").filter({ hasText: /修改或启停需要相应权限/ }).waitFor();
  assert.doesNotMatch(await transferred.locator(".readonly-hint").innerText(), /没有可维护|未分配维护|没有维护范围/);
  await capture(transferred, "r02-filter-readonly");
  await search(transferred, transferred, "no-match-" + nonce);
  await transferred.getByText(/未找到符合条件的仓库.*重置/).waitFor();
  await capture(transferred, "r02-filter-empty");
  await transferred.route("**/admin/warehouses?*", route => route.fulfill({ status: 503, json: {} }), { times: 1 });
  await button(transferred, "查询").click();
  await transferred.getByText(/暂时无法读取仓库资料.*刷新/).waitFor();
  assert.equal(await transferred.getByText(/未找到符合条件的仓库/).count(), 0);
  await action(transferred, button(transferred, "重置"), "GET", /\/warehouses$/);
  await button(row(transferred, "W25"), "编辑").waitFor();
  console.log("PASS R02-05 筛选后只读不推断完整范围，空结果与失败分开，重置后仍可编辑原仓");
  console.log("PASS E01 仅查看与编辑两个动作，W25 地址已更新，W24 只读，无新增和停用入口");

  stage = "E05 调岗生效，双角色编辑转为另一仓只读";
  panel = await openScope(page, member.transfer);
  await mode(panel, "指定仓库");
  await row(panel, "W25").waitFor();
  assert.ok(await selected(panel, "W25").isChecked() && await selected(panel, "W25", 1).isChecked());
  await preview(page, false);
  await submitScope(page);
  await button(transferred, "刷新").click();
  await button(row(transferred, "W25"), "编辑").waitFor();
  await grantRole(page, member.transfer, "transfer-reader", false);
  panel = await openScope(page, member.transfer);
  await pick(panel, "W25");
  await sync(page);
  await pick(panel, "W24");
  await preview(page, true, "e05-transfer");
  await submitScope(page);
  await button(transferred, "刷新").click();
  await readonly(transferred, "W24");
  assert.equal(await row(transferred, "W25").count(), 0);
  const roles = await openRoles(page, member.transfer);
  // 仅阻断本次提示读取，不能把缺失的事实写成已失去权限。取消后再次实读。
  await page.route("**/removal-impact", route => route.fulfill({ status: 503, json: {} }), { times: 1 });
  await button(row(roles, "transfer-origin"), "解除").click();
  const unknown = page.locator(".el-message-box");
  await unknown.getByText(/尚未核实.*有权人员核对/).waitFor();
  assert.doesNotMatch(await unknown.innerText(), /将失去|仍提供/);
  await button(unknown, "取消").click();
  await unknown.waitFor({ state: "hidden" });
  for (const role of ["transfer-origin", "transfer-backup"]) {
    await button(row(roles, role), "解除").click();
    const warning = page.locator(".el-message-box");
    await warning.getByText("解除个人角色", { exact: true }).waitFor();
    assert.ok((await warning.innerText()).includes(member.transfer.username));
    assert.doesNotMatch(await warning.innerText(), /1 人|其他角色可能/);
    await warning.getByText(/其他角色仍提供仓库查询权限，仅限指定仓库/).waitFor();
    if (role === "transfer-origin") {
      await warning.getByText(/其他角色仍提供修改仓库资料的权限，但没有可维护的仓库/).waitFor();
      await capture(page, "e05-overlapping-roles");
    } else {
      await warning.getByText(/将失去修改仓库资料的权限/).waitFor();
      // 模拟最后一个旧角色暂时无法解除，不允许恢复原仓维护，也不应误报解除成功。
      await page.route(assignPath, route => {
        assert.equal(route.request().method(), "DELETE");
        return route.fulfill({ status: 409, json: { code: "REFERENCE_POLICY_CONFLICT", message: "角色关系已变化，请重新核对。" } });
      }, { times: 1 });
      await button(warning, "确认解除").click();
      await roles.getByText("角色关系已变化，请重新核对。").waitFor();
      await capture(page, "e05-role-conflict");
      await action(transferred, button(transferred, "刷新"), "GET", /\/warehouses$/);
      await readonly(transferred, "W24");
      assert.equal(await row(transferred, "W25").count(), 0);
      await button(row(roles, role), "解除").click();
      await warning.getByText(/将失去修改仓库资料的权限/).waitFor();
    }
    await action(page, button(warning, "确认解除"), "DELETE", assignPath);
    await button(row(roles, role), "授予").waitFor();
    await action(transferred, button(transferred, "刷新"), "GET", /\/warehouses$/);
    await readonly(transferred, "W24");
    assert.equal(await row(transferred, "W25").count(), 0);
  }
  await capture(transferred, "e05-transferred-read-only");
  // 最后一份查询权限。核对预览后取消，避免影响后续夹具。
  await button(row(roles, "transfer-reader"), "解除").click();
  const lastRole = page.locator(".el-message-box");
  await lastRole.getByText(/将失去仓库查询权限，无法再进入仓库管理/).waitFor();
  assert.doesNotMatch(await lastRole.innerText(), /1 人|其他角色仍提供|其他角色可能/);
  await capture(page, "r02-last-role");
  await button(lastRole, "取消").click();
  await lastRole.waitFor({ state: "hidden" });
  await page.keyboard.press("Escape");
  await roles.waitFor({ state: "hidden" });
  console.log("PASS E05 双角色同有编辑动作，调岗先切换为目标仓只读，模拟解除冲突仍保持安全范围，核对后完成回收");

  stage = "E06 两个独立治理会话预览，旧版本提交被拒";
  panel = await openScope(page, member);
  await mode(panel, "全部仓库");
  await preview(page, true);
  const concurrent = await openScope(governance, member);
  await mode(concurrent, "指定仓库");
  await pick(concurrent, "W25");
  await preview(governance, true);
  await submitScope(governance);
  const [rejected] = await Promise.all([
    page.waitForResponse(r => r.request().method() === "PUT" && scopePath.test(r.url())),
    button(panel, "确认保存").click()
  ]);
  assert.equal(rejected.status(), 409);
  await panel.getByText(/当前授权或相关资格已发生变化/).waitFor();
  await partialScope(page);
  await button(panel, "重新读取当前授权").click();
  await panel.getByText(/暂时无法核实授权情况/).waitFor();
  assert.equal(await button(panel, "确认保存").count(), 0);
  await capture(page, "e06-unavailable");
  await action(page, button(panel, "重新读取当前授权"), "GET", scopePath);
  await panel.getByText(/当前配置与草稿不同/).waitFor();
  await capture(page, "e06-compare-current");
  await button(panel, "保留草稿重新核对").click();
  await preview(page, true);

  stage = "E06 提交已到达服务端，回执中断且不重放";
  let writes = 0;
  page.on("request", request => { if (request.method() === "PUT" && scopePath.test(request.url())) writes++; });
  await page.route("**/warehouse-scope", async route => {
    assert.equal(route.request().method(), "PUT");
    const response = await route.fetch();
    assert.equal(response.status(), 200);
    assert.equal((await response.json()).data, true);
    await route.abort();
  }, { times: 1 });
  await button(panel, "确认保存").click();
  await panel.getByText(/暂时无法确认本次保存结果/).waitFor();
  assert.equal(await button(panel, "确认保存").count(), 0);
  await capture(page, "e06-uncertain");
  await action(page, button(panel, "重新读取当前授权"), "GET", scopePath);
  await panel.getByText(/当前配置符合预期.*本次提交结果尚未独立确认/).waitFor();
  assert.equal(await panel.getByText("本次仓库授权已保存").count(), 0);
  await capture(page, "e06-confirm-current-only");
  assert.equal(writes, 1);
  await button(panel, "取消").click();
  await panel.waitFor({ state: "hidden" });
  console.log("PASS E06 成功后重读模拟 503，授权冲突重读比对，提交响应中断核对现状且未重试");

  stage = "R02-04 配置未变不提交";
  panel = await openScope(page, member);
  await action(page, button(panel, "核对变更"), "POST", /\/warehouse-scope\/impact$/);
  await panel.getByText("当前配置未发生变化", { exact: true }).waitFor();
  assert.deepEqual(await panel.locator(".receipt dd").allTextContents(), ["全部仓库（含未来新增）", "未分配"]);
  assert.equal(await button(panel, "确认保存").count(), 0);
  await button(panel, "完成").click();
  await panel.waitFor({ state: "hidden" });

  stage = "R02-01 赵六同岗位预览，为南京仓库增加维护范围";
  panel = await openScope(page, member);
  await mode(panel, "指定仓库", 1);
  await pick(panel, nanjing, 1);
  await preview(page, true, "r02-nanjing-preview", nanjing);
  const maintenance = panel.locator(".range-change").nth(1);
  await maintenance.getByText(/南京仓库/).first().waitFor();
  await maintenance.getByText(/同时拥有修改和启停权限.*可能.*生效/).waitFor();
  await panel.getByText(/仍具备新增仓库资格/).waitFor();
  await button(panel, "返回修改").click();
  // 使用真实预览，仅模拟不披露新增资格的返回值。保留风险确认，不提交本次草稿。
  await page.route("**/warehouse-scope/impact", async route => {
    const response = await route.fetch();
    const payload = await response.json();
    assert.equal(payload.data.requiresCheck, true);
    payload.data.creationBefore = payload.data.creationAfter = null;
    await route.fulfill({ response, json: payload });
  }, { times: 1 });
  await preview(page, true);
  await panel.getByText(/暂时无法核实新增仓库资格的变化/).waitFor();
  assert.equal(await panel.getByText(/仍具备新增仓库资格|将获得新增仓库资格/).count(), 0);
  await button(panel, "取消").click();
  await panel.waitFor({ state: "hidden" });
  assert.equal(writes, 1);
  console.log("PASS R02-01/02/04 无变化及取消不写入，南京预览说明两项权限，资格未知保留风险确认");

  stage = "E04 多仓选择仅移除一个，差异及完整清单可核对";
  panel = await openScope(page, member);
  await mode(panel, "指定仓库");
  for (let i = 25; i >= 12; i--) await pick(panel, "W" + i);
  await preview(page, false);
  await submitScope(page);
  panel = await openScope(page, member);
  await pick(panel, "W25");
  await preview(page, false, "e04-one-change", "W25");
  await panel.getByText("移除 1").waitFor();
  assert.equal(await panel.locator(".changes .el-tag:visible").count(), 1);
  await panel.getByText("调整后指定仓库（13）").click();
  assert.equal(await panel.locator(".changes .el-tag:visible").count(), 14);
  await submitScope(page);
  assert.equal(failures.length, 0);
  console.log("PASS 多仓授权少量变动仅突出变化项，并可查完整保留名单，浏览器未捕获页面运行异常");
} catch (error) {
  const lines = error.stack?.split("\n").filter(line => line.includes("t05-browser.mjs")).map(line => line.split(":").slice(-2).join(":"));
  console.error("失败阶段", stage, error.name, lines);
  process.exitCode = 1;
} finally {
  await browser.close();
}
