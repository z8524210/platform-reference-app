// 只连接 WP03 的临时回环实例。真实业务动作走生产前端，模拟故障仅用于下方标明的异常场景。
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const { T05_ORIGIN: origin, T05_WORK: work, T05_EVIDENCE: evidence } = process.env;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
assert.ok(path.isAbsolute(evidence) && path.resolve(evidence).startsWith(path.resolve("../.local/evidence/wp03") + path.sep));
const input = async file => JSON.parse(await readFile(path.join(work, file), "utf8"));
const admin = await input("browser-input.json");
const employee = await input("wp03.json");
const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
const desktop = { width: 1500, height: 980 };
const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const row = (scope, value) => scope.getByRole("row").filter({ hasText: value });
const menu = (page, name) => page.getByRole("navigation").getByRole("menuitem", { name, exact: true });
const dialog = (page, name) => page.getByRole("dialog", { name, exact: true });
const hidden = locator => locator.waitFor({ state: "hidden" });
const relation = role => "/api/admin/roles/" + role.id + "/permissions";
const permission = (panel, code) => panel.locator('.permission-row[data-code="' + code + '"]');
const warehouseCodes = ["warehouse:read", "warehouse:update"];
const failures = [];
let stage = "读取隔离夹具";

async function capture(page, name) {
  assert.equal(await page.locator('input[type="password"]').count(), 0);
  await hidden(page.locator(".el-message:visible").last());
  await writeFile(path.join(evidence, name + ".png"), await page.screenshot({ animations: "disabled" }),
    { flag: "wx", mode: 0o600 });
}

async function fitsWidth(locator) {
  const [inner, outer] = await locator.evaluate(node => [node.scrollWidth, node.clientWidth]);
  assert.ok(outer > 0 && inner <= outer + 1, `内容横向溢出 ${inner}/${outer}`);
}

async function login(account, excluded = []) {
  const page = await browser.newPage({ viewport: desktop, locale: "zh-CN", reducedMotion: "reduce" });
  page.setDefaultTimeout(12000);
  page.on("pageerror", () => failures.push(stage));
  // 只从持有真实资格的隔离管理员上下文减去动作。服务端授权边界由独立的 HTTP 拒绝用例核对。
  if (excluded.length) {
    await page.route("**/api/auth/access-context", async route => {
      const response = await route.fetch();
      const json = await response.json();
      json.data.permissions = json.data.permissions.filter(code => !excluded.includes(code));
      await route.fulfill({ response, json });
    });
  }
  await page.goto(origin + "/login");
  await page.locator("#login-username").fill(account.username);
  await page.locator("#login-password").fill(account.password);
  await button(page, "登录").click();
  await page.waitForURL("**/overview");
  await menu(page, "系统管理").click();
  return page;
}

function matches(url, endpoint) {
  const pathname = new URL(url).pathname;
  return typeof endpoint === "string" ? pathname === endpoint : endpoint.test(pathname);
}

function count(page, method, endpoint) {
  let total = 0;
  page.on("request", r => { if (r.method() === method && matches(r.url(), endpoint)) total++; });
  return () => total;
}

const wait = (page, method, endpoint) => page.waitForResponse(r =>
  r.request().method() === method && matches(r.url(), endpoint));

async function action(page, control, method, endpoint, status = 200) {
  const [response] = await Promise.all([wait(page, method, endpoint), control.click()]);
  assert.equal(response.status(), status);
  if (status === 204) return;
  const { code, data } = await response.json();
  assert.equal(code, "0");
  return data;
}

async function directory(page) {
  stage = "A01 目录、分组和跨页检索";
  const pages = [];
  const collect = r => {
    if (r.request().method() === "GET" && matches(r.url(), "/api/admin/permissions")) pages.push(r);
  };
  page.on("response", collect);
  await menu(page, "权限目录").click();
  await row(page, "warehouse:scope:manage").waitFor();
  assert.deepEqual(pages.map(r => new URL(r.url()).searchParams.get("pageNumber")), ["1", "2"]);
  const [first, last] = await Promise.all(pages.map(async response => (await response.json()).data.items));
  assert.equal(first.length, 20);
  assert.equal(last.length, 7);
  const items = [...first, ...last];
  assert.equal(new Set(items.map(item => item.code)).size, 27);
  assert.equal(new Set(items.map(item => item.id)).size, 27);
  const groups = { user: "用户管理", role: "角色管理", permission: "权限管理",
    organization: "组织管理", product: "商品管理", warehouse: "仓库管理" };
  const totals = { "进入与查询": 0, "业务操作": 0, "系统管理": 0 };
  for (const { code, name } of items) {
    const record = row(page, code);
    assert.equal(await record.count(), 1);
    const module = groups[code.split(":")[0]];
    assert.ok(module);
    assert.equal(await record.getAttribute("data-module"), module);
    assert.ok((await record.innerText()).includes(name));
    const type = code.endsWith(":read") ? "进入与查询"
      : /^(?:user|product|warehouse):[^:]+$/.test(code) ? "业务操作" : "系统管理";
    assert.ok((await record.innerText()).includes(type));
    totals[type]++;
  }
  assert.deepEqual(Object.values(totals), [6, 11, 10]);
  const keyword = page.locator("#permission-keyword");
  await keyword.fill(" " + last[0].code.toUpperCase() + " ");
  await hidden(row(page, first[0].code));
  await row(page, last[0].code).waitFor();
  await keyword.fill("修改仓库");
  await row(page, "warehouse:update").waitFor();
  assert.equal(await row(page, "warehouse:read").count(), 0);
  await keyword.fill("仓库管理");
  await row(page, "warehouse:read").waitFor();
  assert.equal(await row(page, "warehouse:").count(), 5);
  assert.equal(await row(page, "product:").count(), 0);
  await capture(page, "a01-directory");
  stage = "目录折叠后筛选仍可见，清空恢复原折叠";
  await keyword.clear();
  const group = page.locator('[data-group="仓库管理"]');
  await group.click();
  await hidden(row(page, "warehouse:read"));
  for (const [id, label] of [["permission-module", "仓库管理"], ["permission-status", "启用"]]) {
    await page.locator(".el-select__wrapper").filter({ has: page.locator("#" + id) }).click();
    await page.getByRole("option", { name: label, exact: true }).click();
    await row(page, "warehouse:read").waitFor();
    await button(page, "清空筛选").click();
    await hidden(row(page, "warehouse:read"));
    assert.equal(await group.getAttribute("aria-expanded"), "false");
  }
  await group.click();
  await row(page, "warehouse:read").waitFor();
  console.log("PASS 目录按模块、状态筛选均可看到原折叠项，清空后恢复折叠");
  assert.equal(pages.length, 2);
  page.off("response", collect);
  console.log("PASS A01 真实目录 20+7，六模块 6/11/10，跨页名称、编码、模块筛选未重新请求");
}

async function roleForm(page, code, name) {
  await button(page, "创建角色").click();
  await page.locator("#role-code").fill(code);
  await page.locator("#role-name").fill(name);
  await page.locator("#role-description").fill("只查询和维护获准仓库资料，不负责商品和仓库启停。");
  return dialog(page, "创建普通角色");
}

async function createRole(page, code, name) {
  stage = "A05 真实创建并按回执续办 " + code;
  const form = await roleForm(page, code, name);
  const reads = count(page, "GET", /\/roles\/\d+\/permissions$/);
  const role = await action(page, button(form, "保存"), "POST", "/api/admin/roles");
  await hidden(form);
  assert.equal(role.code, code);
  assert.equal(role.name, name);
  assert.match(role.id, /^[1-9]\d*$/);
  await page.getByText(/角色已创建.*ID/).first().waitFor();
  assert.equal(reads(), 0);
  assert.equal(await page.locator(".assignment-page").count(), 0);
  if (code === "wp03-keeper") {
    await page.locator(".created button:enabled").first().waitFor();
    await capture(page, "a05-continue");
  }
  const assigned = await action(page, button(page, "继续配置权限"), "GET", relation(role));
  assert.deepEqual(assigned, []);
  const panel = dialog(page, name + " · 配置权限");
  await permission(panel, "warehouse:read").waitFor();
  assert.ok((await panel.innerText()).includes(role.description));
  return { role, panel };
}

async function add(page, panel, role, code, expected, cancel = false) {
  stage = "A02/A06 单项确认 " + role.code + " " + code;
  const endpoint = relation(role);
  const writes = count(page, "PUT", /\/roles\/\d+\/permissions\/\d+$/);
  const item = permission(panel, code);
  const impact = await action(page, button(item, "添加"), "GET", /\/permissions\/\d+\/impact$/);
  const confirmation = dialog(page, "确认绑定权限");
  const submit = button(confirmation, "确认绑定权限");
  await submit.waitFor();
  assert.equal(impact.kind, code.endsWith(":read") ? "NONE" : "NOTICE");
  assert.ok((await confirmation.innerText()).includes(role.code));
  assert.ok((await confirmation.innerText()).includes(code));
  if (cancel) {
    await button(confirmation, "取消").click();
    await hidden(confirmation);
    assert.equal(writes(), 0);
    await button(item, "添加").waitFor();
    return;
  }
  const target = /\/roles\/\d+\/permissions\/\d+$/;
  const locate = button(confirmation, "定位查询权限");
  // 只暂停目标写入的发送，核实提交中不能切走。随后原样放行真实请求。
  const hold = await locate.count() > 0;
  const release = Promise.withResolvers();
  if (hold) await page.route(target, async route => {
    await release.promise;
    await route.continue();
  }, { times: 1 });
  const savedResult = Promise.all([wait(page, "GET", endpoint), action(page, submit, "PUT", target)]);
  if (hold) {
    try {
      await confirmation.locator("button:disabled").filter({ hasText: "定位查询权限" }).waitFor();
      assert.ok(await submit.isDisabled());
    } finally {
      release.resolve();
    }
  }
  const [response, saved] = await savedResult;
  assert.equal(saved, true);
  assert.deepEqual((await response.json()).data.map(p => p.code).sort(), expected);
  await hidden(confirmation);
  await button(item, "解除").waitFor();
  assert.equal(writes(), 1);
}

async function closePanel(panel) {
  await button(panel, "完成").click();
  await hidden(panel);
}

async function keeperRole(page) {
  await menu(page, "角色管理").click();
  const { role, panel } = await createRole(page, "wp03-keeper", "仓库资料维护员");
  assert.equal(await panel.locator(".condition").count(), 0);
  await capture(page, "a02-empty-role");
  await button(panel, "仅已配置").click();
  await panel.getByText("该角色尚未配置权限。", { exact: true }).waitFor();
  await button(panel, "查看可添加权限").click();
  await button(panel, "仓库管理").click();
  await add(page, panel, role, "warehouse:read", ["warehouse:read"]);
  await add(page, panel, role, "warehouse:update", null, true);
  await button(permission(panel, "warehouse:read"), "解除").waitFor();
  await add(page, panel, role, "warehouse:update", warehouseCodes);
  stage = "A10 仅两项，窄屏键盘核对";
  await page.setViewportSize({ width: 390, height: 844 });
  await fitsWidth(panel.locator(".modules"));
  await fitsWidth(panel.locator(".assignment-page"));
  assert.equal(await button(panel, "仓库管理").getAttribute("aria-pressed"), "true");
  await capture(page, "a10-filters");
  const all = button(panel, "查看全部已配置");
  await all.focus();
  await page.keyboard.press("Enter");
  await button(panel, "返回原筛选").waitFor();
  const shown = panel.locator(".permission-row");
  assert.deepEqual((await shown.evaluateAll(rows => rows.map(r => r.dataset.code))).sort(), warehouseCodes);
  const box = await panel.boundingBox();
  assert.ok(box && box.x >= -1 && box.x + box.width <= 391);
  await capture(page, "a10-narrow");
  await page.setViewportSize(desktop);
  await capture(page, "a10-keeper");
  await closePanel(panel);
  console.log("PASS A05/A06/A10 使用 RoleView 原 ID 续办，取消不写入，确认各写一次，390px 键盘展开两项配置");
  return role;
}

async function productStatus(page, enable) {
  stage = "A03 修改商品全局" + (enable ? "恢复" : "停用");
  await menu(page, "权限目录").click();
  const entry = row(page, "product:update");
  await entry.locator(".el-switch").first().click();
  const prompt = enable ? dialog(page, "确认启用权限") : page.locator(".el-message-box");
  if (enable) {
    const confirm = button(prompt, "确认启用权限");
    await prompt.locator("label.el-checkbox").waitFor();
    assert.ok(await confirm.isDisabled());
    await prompt.locator("label.el-checkbox").click();
  } else {
    await prompt.getByText(/所有角色.*系统管理员/).waitFor();
  }
  await action(page, button(prompt, enable ? "确认启用权限" : "确认"), "PUT", /\/permissions\/\d+\/status$/, 204);
  await entry.getByText(enable ? "启用" : "停用", { exact: true }).waitFor();
  await menu(page, "角色管理").click();
}

async function mixedRole(page) {
  const { role, panel } = await createRole(page, "wp03-mixed", "仓库误配置核对");
  stage = "A02/A06 确认中定位不写入，返回后重新预览，提交期间不能切走";
  const previews = count(page, "GET", /\/permissions\/\d+\/impact$/);
  const writes = count(page, "PUT", /\/roles\/\d+\/permissions\/\d+$/);
  await button(permission(panel, "warehouse:update"), "添加").click();
  const confirm = dialog(page, "确认绑定权限");
  await button(confirm, "定位查询权限").click();
  await hidden(confirm);
  await permission(panel, "warehouse:read").waitFor();
  assert.equal(await panel.locator(".permission-row").count(), 1);
  await button(panel, "返回原筛选").click();
  assert.equal(writes(), 0);
  await add(page, panel, role, "warehouse:update", ["warehouse:update"]);
  assert.equal(previews(), 2);
  assert.equal(writes(), 1);
  console.log("PASS 退出确认定位查询未写入，返回重新预览，提交期间定位及确认均锁定，只写一次");
  await panel.getByText(/本角色未提供仓库查询/).first().waitFor();
  await add(page, panel, role, "warehouse:read", warehouseCodes);
  await add(page, panel, role, "product:update", ["product:update", ...warehouseCodes]);
  await closePanel(panel);
  // 全局停用不能消掉共享角色的绑定。核对后只解除该角色的误配，再恢复原全局状态。
  await productStatus(page, false);
  stage = "A02/A03 在仓库筛选中发现已停用的商品绑定";
  await button(row(page, role.code), "配置权限").click();
  await permission(panel, "warehouse:update").waitFor();
  await button(panel, "仓库管理").click();
  const search = panel.getByPlaceholder("搜索权限名称、编码或模块");
  await search.fill("WAREHOUSE:");
  await button(panel, "仅已配置").click();
  const summary = panel.locator(".binding-summary");
  await summary.filter({ hasText: /已配置\s*3\s*项.*当前显示其中\s*2\s*项.*另\s*1\s*项.*商品管理/ }).waitFor();
  const product = permission(panel, "product:update");
  assert.equal(await product.count(), 0);
  await capture(page, "a02-hidden-product");
  await button(panel, "查看全部已配置").click();
  await product.filter({ hasText: "停用" }).waitFor();
  assert.equal(await panel.locator(".permission-row").count(), 3);
  await capture(page, "a02-all-bindings");
  stage = "从总览定位到商品查询，原总览及筛选均可返回";
  await button(panel, "定位查询权限").click();
  await permission(panel, "product:read").waitFor();
  assert.equal(await panel.locator(".permission-row").count(), 1);
  await button(panel, "返回全部已配置").click();
  await product.waitFor();
  assert.equal(await panel.locator(".permission-row").count(), 3);
  const deletes = count(page, "DELETE", /\/roles\/\d+\/permissions\/\d+$/);
  await button(product, "解除").click();
  const prompt = page.locator(".el-message-box");
  await prompt.getByText(/修改商品/).first().waitFor();
  const [refresh, removed] = await Promise.all([
    wait(page, "GET", relation(role)),
    action(page, button(prompt, "确认解除"), "DELETE", /\/roles\/\d+\/permissions\/\d+$/)
  ]);
  assert.equal(removed, true);
  assert.deepEqual((await refresh.json()).data.map(p => p.code).sort(), warehouseCodes);
  await hidden(product);
  await button(panel, "返回原筛选").click();
  await summary.filter({ hasText: /已配置\s*2\s*项.*当前显示其中\s*2\s*项/ }).waitFor();
  await permission(panel, "warehouse:update").waitFor();
  assert.equal(await search.inputValue(), "WAREHOUSE:");
  assert.equal(await button(panel, "仓库管理").getAttribute("aria-pressed"), "true");
  assert.equal(await button(panel, "仅已配置").getAttribute("aria-pressed"), "true");
  assert.equal(await panel.locator(".permission-row").count(), 2);
  assert.equal(deletes(), 1);
  await capture(page, "a02-restored-filter");
  await closePanel(panel);
  await productStatus(page, true);
  stage = "A03 受保护角色只读";
  const catalogs = count(page, "GET", "/api/admin/permissions");
  await button(row(page, "system-admin"), "查看权限").click();
  const protectedPanel = page.getByRole("dialog").filter({ has: page.locator(".assignment-page") });
  await permission(protectedPanel, "warehouse:read").waitFor();
  assert.equal(await protectedPanel.getByText(/独立提交|单独提交/).count(), 0);
  await capture(page, "a03-protected");
  assert.equal(catalogs(), 0);
  assert.equal(await button(protectedPanel, "添加").count() + await button(protectedPanel, "解除").count(), 0);
  await closePanel(protectedPanel);
  console.log("PASS A02/A03 跨模块发现 3/2/1，单次解除已停用的商品绑定，恢复仓库筛选和全局功能，系统角色只读");
  return role;
}

async function assign(page, keeper, mixed) {
  stage = "A04/A05 个人角色摘要按需读取和切换";
  const reads = count(page, "GET", /\/roles\/\d+\/permissions$/);
  await menu(page, "用户管理").click();
  await button(row(page, employee.username), "角色").click();
  const panel = page.getByRole("dialog", { name: /分配角色/ }).filter({ hasText: employee.username });
  const keeperRow = row(panel, keeper.code);
  const mixedRow = row(panel, mixed.code);
  await button(keeperRow, "授予").waitFor();
  assert.equal(reads(), 0);
  // 在第一份真实查询结果中加一个过期标记，等切换角色后再放回。两种角色权限相同时也能识别旧内容。
  const loaded = Promise.withResolvers();
  const release = Promise.withResolvers();
  const done = Promise.withResolvers();
  await page.route("**" + relation(mixed), async route => {
    const response = await route.fetch();
    const json = await response.json();
    json.data[0].name = "已过期摘要标记";
    loaded.resolve(response.status());
    await release.promise;
    await route.fulfill({ response, json });
    done.resolve();
  }, { times: 1 });
  await Promise.all([
    page.waitForRequest(request => matches(request.url(), relation(mixed))),
    button(mixedRow, "查看配置").click()
  ]);
  assert.equal(await loaded.promise, 200);
  const facts = await action(page, button(keeperRow, "查看配置"), "GET", relation(keeper));
  assert.deepEqual(facts.map(p => p.code).sort(), warehouseCodes);
  release.resolve();
  await done.promise;
  const summary = panel.locator(".role-summary");
  await summary.getByText(/修改仓库/).first().waitFor();
  assert.ok((await summary.innerText()).includes(keeper.code));
  assert.ok((await summary.innerText()).includes(keeper.description));
  assert.match(await summary.innerText(), /实际绑定\s*2\s*项/);
  await button(mixedRow, "查看配置").waitFor();
  assert.equal(await panel.getByText(/已过期摘要标记/).count(), 0);
  assert.equal(reads(), 2);
  assert.equal(await button(panel, "添加").count(), 0);
  await capture(page, "a05-personal-summary");
  stage = "个人角色摘要窄屏可见，键盘收起后焦点回到原角色";
  await button(summary, "收起配置").click();
  await page.setViewportSize({ width: 390, height: 844 });
  await keeperRow.locator(".mobile-status").waitFor();
  const view = button(keeperRow, "查看配置");
  await view.focus();
  await page.keyboard.press("Enter");
  await summary.getByText(/实际绑定 2 项/).waitFor();
  await fitsWidth(summary);
  await fitsWidth(panel.locator(".assignment-page"));
  await fitsWidth(panel.locator(".role-lists"));
  await capture(page, "a05-mobile");
  await button(summary, "收起配置").focus();
  await page.keyboard.press("Enter");
  await hidden(summary);
  assert.ok(await view.evaluate(node => node === document.activeElement));
  await page.setViewportSize(desktop);
  await hidden(keeperRow.locator(".mobile-status"));
  await view.click();
  await summary.getByText(/实际绑定 2 项/).waitFor();
  console.log("PASS 390px 模块、个人分配及摘要无横向溢出，键盘收起摘要恢复焦点");
  stage = "A06/A10 敏感角色只分配给单个员工";
  const path = /\/users\/\d+\/roles\/\d+$/;
  const writes = count(page, "PUT", path);
  const impact = await action(page, button(keeperRow, "授予"), "GET", /\/roles\/\d+\/impact$/);
  assert.equal(impact.kind, "CHECK");
  const prompt = dialog(page, "确认授予角色");
  const submit = button(prompt, "确认授予角色");
  await submit.waitFor();
  await capture(page, "a06-confirm");
  await page.setViewportSize({ width: 390, height: 844 });
  await fitsWidth(prompt.locator(".el-dialog__body"));
  await fitsWidth(prompt.locator(".el-checkbox"));
  await capture(page, "a06-mobile");
  await page.setViewportSize(desktop);
  assert.ok(await submit.isDisabled());
  await prompt.locator("label.el-checkbox").click();
  assert.equal(await action(page, submit, "PUT", path), true);
  await hidden(prompt);
  await keeperRow.getByText("已分配", { exact: true }).waitFor();
  assert.equal(writes(), 1);
  await page.keyboard.press("Escape");
  await hidden(panel);
  console.log("PASS A04/A05/A06/A10 摘要未预取，切换目标后旧响应不覆盖，CHECK 单项授予");
}

async function scope(page) {
  stage = "A09/A10 给员工设置查看全部、仅维护北京仓库";
  const endpoint = /\/users\/\d+\/warehouse-scope$/;
  const original = await action(page, button(row(page, employee.username), "仓库授权"), "GET", endpoint);
  assert.equal(original.read.mode, "NONE");
  assert.equal(original.write.mode, "NONE");
  const panel = dialog(page, "仓库授权");
  const modes = panel.locator(".modes .el-radio-group");
  await modes.first().getByText("全部仓库", { exact: true }).click();
  await modes.last().getByText("指定仓库", { exact: true }).click();
  await row(panel, "北京仓库").locator("label.el-checkbox").last().click();
  const impact = await action(page, button(panel, "核对变更"), "POST", /\/warehouse-scope\/impact$/);
  assert.equal(impact.requiresCheck, true);
  assert.equal(impact.creationAfter, false);
  const confirm = button(panel, "确认保存");
  await confirm.waitFor();
  assert.ok(await confirm.isDisabled());
  await panel.locator("label.el-checkbox:visible").click();
  assert.equal(await action(page, confirm, "PUT", endpoint), true);
  await panel.getByText("本次仓库授权已保存").waitFor();
  const latest = await action(page, button(panel, "查看当前授权"), "GET", endpoint);
  assert.equal(latest.read.mode, "ALL");
  assert.equal(latest.write.mode, "SPECIFIED");
  assert.equal(latest.warehouses.length, 1);
  assert.equal(latest.warehouses[0].code, "BJ");
  assert.deepEqual(latest.write.warehouseIds, [latest.warehouses[0].id]);
  await panel.getByText(/当前配置符合预期/).waitFor();
  await capture(page, "a10-scope");
  await closePanel(panel);
  return latest.warehouses[0].id;
}

const orgOption = (page, code) => page.locator(".org-option:visible").filter({ hasText: code });
async function createOrg(page, code, name, parent) {
  stage = "A07 新建组织 " + code;
  if (parent) await button(row(page, parent.code), "新增下级").click();
  else await button(page, "新增组织").click();
  const form = dialog(page, "新增组织");
  if (parent) await form.locator(".org-selection").filter({ hasText: parent.code }).waitFor();
  await form.locator("#organization-code").fill(code);
  await form.locator("#organization-name").fill(name);
  const [response] = await Promise.all([
    wait(page, "POST", "/api/admin/organizations"), button(form, "保存").click()
  ]);
  assert.equal(response.status(), 200);
  assert.equal(response.request().postDataJSON().parentId, parent?.id ?? null);
  const { data } = await response.json();
  assert.match(data.id, /^[1-9]\d*$/);
  await hidden(form);
  await row(page, code).waitFor();
  return { id: data.id, code };
}

async function disableOrg(page, code) {
  await button(row(page, code), "停用").click();
  await action(page, button(page.locator(".el-message-box"), "确认"), "PUT", /\/organizations\/\d+\/status$/);
  await button(row(page, code), "启用").waitFor();
}

async function organizations(page) {
  await menu(page, "组织管理").click();
  const north = await createOrg(page, "WP03NORTH", "华北分公司");
  const east = await createOrg(page, "WP03EAST", "华东分公司");
  const beijing = await createOrg(page, "WP03BEIJING", "配送部", north);
  const other = await createOrg(page, "WP03OTHER", "配送部", east);
  await createOrg(page, "WP03CLOSED", "原分公司");
  await disableOrg(page, "WP03CLOSED");
  stage = "A07 移动排除自身、后代和停用组织";
  await button(row(page, north.code), "移动").click();
  const move = dialog(page, "移动组织");
  const parent = move.locator("#organization-parent");
  await parent.click();
  await parent.fill("WP03");
  await orgOption(page, other.code).waitFor();
  for (const code of [north.code, beijing.code, "WP03CLOSED"]) {
    assert.equal(await orgOption(page, code).count(), 0);
  }
  await move.locator(".form-hint").click();
  await button(move, "取消").click();
  await hidden(move);
  stage = "A07 移动至合法非叶节点，制造同名且同路径部门";
  await button(row(page, other.code), "移动").click();
  await move.locator(".org-selection").filter({ hasText: east.code }).waitFor();
  await parent.click();
  await parent.fill(north.code);
  await orgOption(page, north.code).locator(".org-label").click();
  await move.locator(".org-selection").filter({ hasText: north.code }).waitFor();
  const [moved, tree] = await Promise.all([
    wait(page, "PUT", "/api/admin/organizations/" + other.id + "/move"),
    wait(page, "GET", "/api/admin/organizations"),
    button(move, "确认移动").click()
  ]);
  assert.equal(moved.status(), 200);
  assert.equal(moved.request().postDataJSON().parentId, north.id);
  const actual = (await tree.json()).data;
  assert.equal(actual.find(node => node.id === other.id).parentId, north.id);
  await hidden(move);
  await row(page, other.code).waitFor();
  await capture(page, "a07-moved");
  console.log("PASS A07 顶级传 null，新增下级预选父节点，移动排除自身、下级和停用组织，非叶父节点按字符串 ID 提交");
  return { north, east, beijing, other };
}

async function employeeWorkflow(adminPage, warehouseId, org) {
  stage = "A08/A10 员工只能维护北京，上海仅查看";
  const page = await login(employee);
  const fullTree = count(page, "GET", /\/admin\/organizations(?:\/|$)/);
  const choices = count(page, "GET", "/api/admin/warehouses/organizations");
  const list = await action(page, menu(page, "仓库管理"), "GET", "/api/admin/warehouses");
  const bj = row(page, "北京仓库");
  const sh = row(page, "上海仓库");
  await button(bj, "编辑").waitFor();
  assert.deepEqual(list.items.map(x => [x.code, x.canEdit, x.canToggle]).sort(), [["BJ", true, false], ["SH", false, false]]);
  assert.equal(await menu(page, "商品管理").count() + await menu(page, "组织管理").count(), 0);
  for (const label of ["新增仓库", "停用", "启用"]) assert.equal(await button(page, label).count(), 0);
  await sh.getByText("只读", { exact: true }).waitFor();
  assert.equal(await button(sh, "编辑").count(), 0);
  await capture(page, "a10-two-warehouses");
  await button(sh, "详情").click();
  const detail = dialog(page, "仓库详情");
  await detail.getByText("上海仓库").waitFor();
  await page.keyboard.press("Escape");
  await hidden(detail);
  assert.equal(choices(), 0);
  const options = "/api/admin/warehouses/organizations";
  const [response] = await Promise.all([wait(page, "GET", options), button(bj, "编辑").click()]);
  assert.equal(new URL(response.url()).searchParams.get("warehouseId"), warehouseId);
  const rows = (await response.json()).data;
  for (const item of rows) {
    assert.deepEqual(Object.keys(item).sort(), ["code", "id", "name", "parentId"]);
    assert.ok(item.parentId === null || rows.some(node => node.id === item.parentId));
  }
  assert.equal(rows.find(x => x.code === org.north.code).parentId, null);
  assert.equal(rows.find(x => x.code === org.other.code).parentId, org.north.id);
  assert.equal(rows.some(x => x.code === "WP03CLOSED"), false);
  stage = "A08 新选归属变为无效，刷新后保留其余草稿";
  const form = dialog(page, "编辑仓库");
  const input = form.locator("#warehouse-organization");
  await form.locator("#warehouse-address").fill("东门收货区");
  await input.click();
  await input.fill(org.east.code);
  await orgOption(page, org.east.code).locator(".org-label").click();
  await form.locator(".org-selection").filter({ hasText: org.east.code }).waitFor();
  await disableOrg(adminPage, org.east.code);
  await action(page, button(form, "刷新组织"), "GET", options);
  await form.getByText(/所选组织已不可用/).waitFor();
  assert.equal(await form.locator("#warehouse-address").inputValue(), "东门收货区");
  assert.ok(await button(form, "保存").isDisabled());
  stage = "A07/A10 同路径组织按编码区分，维护北京仓";
  await input.click();
  await input.fill("配送部");
  for (const code of [org.beijing.code, org.other.code]) {
    await orgOption(page, code).locator(".org-path").filter({ hasText: "华北分公司 / 配送部" }).waitFor();
  }
  await capture(page, "a07-same-path");
  const refreshButton = await button(form, "刷新组织").boundingBox();
  const field = await input.boundingBox();
  assert.ok(refreshButton && field && refreshButton.y + refreshButton.height <= field.y);
  await input.fill(org.beijing.code);
  await hidden(orgOption(page, org.other.code));
  await input.fill("华北分公司 / 配送部");
  await orgOption(page, org.other.code).waitFor();
  await orgOption(page, org.beijing.code).locator(".org-label").click();
  const selection = form.locator(".org-selection");
  await selection.filter({ hasText: "华北分公司 / 配送部 · WP03BEIJING" }).waitFor();
  await input.click();
  await input.fill("配送部");
  await orgOption(page, org.other.code).waitFor();
  await input.clear();
  await form.locator(".el-dialog__header").click();
  await hidden(orgOption(page, org.other.code));
  assert.ok((await selection.innerText()).includes(org.beijing.code));
  await capture(page, "a10-selected");
  const [save] = await Promise.all([
    wait(page, "PUT", "/api/admin/warehouses/" + warehouseId), button(form, "保存").click()
  ]);
  assert.equal(save.status(), 200);
  assert.equal(save.request().postDataJSON().organizationId, org.beijing.id);
  await hidden(form);
  await bj.getByText("东门收货区").waitFor();
  assert.equal(fullTree(), 0);
  assert.equal(choices(), 2);
  await page.close();
  console.log("PASS A07/A08/A10 上海只读，编辑北京按具体仓库取四字段，无整树读取，失效重选保留草稿，同名路径按编码提交");
}

async function restricted(role) {
  stage = "A04 缩减目录读取及个人分配资格，保留合法角色绑定";
  const viewer = await login(admin, ["permission:read", "user:role:manage"]);
  const catalogReads = count(viewer, "GET", "/api/admin/permissions");
  const memberReads = count(viewer, "GET", /\/users\/\d+\/roles$/);
  assert.equal(await menu(viewer, "权限目录").count(), 0);
  await menu(viewer, "角色管理").click();
  await button(row(viewer, role.code), "配置权限").click();
  const drawer = dialog(viewer, role.name + " · 配置权限");
  await button(permission(drawer, "warehouse:update"), "解除").waitFor();
  assert.equal(await drawer.locator(".permission-row").count(), 2);
  assert.equal(await button(drawer, "添加").count(), 0);
  await closePanel(drawer);
  await menu(viewer, "用户管理").click();
  await row(viewer, employee.username).waitFor();
  assert.equal(await button(row(viewer, employee.username), "角色").count(), 0);
  assert.equal(catalogReads() + memberReads(), 0);
  await viewer.close();

  stage = "A04/A05 缩减角色配置资格，无摘要仍可单项分配";
  const page = await login(admin, ["role:permission:manage"]);
  const reads = count(page, "GET", /\/roles\/\d+\/permissions$/);
  await menu(page, "角色管理").click();
  await row(page, role.code).waitFor();
  assert.equal(await button(page, "配置权限").count(), 0);
  const form = await roleForm(page, "wp03-handoff", "空角色交接");
  const empty = await action(page, button(form, "保存"), "POST", "/api/admin/roles");
  await hidden(form);
  await page.getByText(/角色已创建.*ID/).first().waitFor();
  await page.getByText("请由有权人员继续配置权限。", { exact: true }).waitFor();
  assert.equal(await button(page, "继续配置权限").count(), 0);
  await menu(page, "用户管理").click();
  await button(row(page, employee.username), "角色").click();
  const panel = page.getByRole("dialog", { name: /分配角色/ });
  const candidate = row(panel, empty.code);
  await button(candidate, "授予").waitFor();
  assert.equal(await button(panel, "查看配置").count(), 0);
  const impact = await action(page, button(candidate, "授予"), "GET", /\/roles\/\d+\/impact$/);
  assert.equal(impact.kind, "NONE");
  const path = /\/users\/\d+\/roles\/\d+$/;
  const confirm = dialog(page, "确认授予角色");
  assert.equal(await action(page, button(confirm, "确认授予角色"), "PUT", path), true);
  await hidden(confirm);
  await button(candidate, "解除").click();
  const remove = page.locator(".el-message-box");
  assert.equal(await action(page, button(remove, "确认解除"), "DELETE", path), true);
  await button(candidate, "授予").waitFor();
  assert.equal(reads(), 0);
  // 解除还会刷新会话动作。先等本页已发起的受控上下文读取完成，避免关闭页面打断 route.fetch。
  await page.unrouteAll({ behavior: "wait" });
  await page.close();
  console.log("PASS A04/A05 前端缩减目录、个人分配、角色关系读取资格，零越界请求，无续办和摘要，真实授予、解除空角色");
}

async function incompleteBindings(page, role) {
  stage = "A04 关系读取异常与目录异常分别处理";
  const panel = dialog(page, role.name + " · 配置权限");
  const truncated = route => route.fulfill({ status: 200, json: { code: "0", message: "success", data: {} } });
  await page.route("**" + relation(role), truncated, { times: 1 });
  await button(row(page, role.code), "配置权限").click();
  const retry = button(panel, "重新读取");
  await retry.waitFor();
  await panel.locator(".binding-summary").filter({ hasText: "数量尚未核实" }).waitFor();
  assert.equal(await panel.locator(".permission-row").count(), 0);
  await page.route("**/api/admin/permissions?*", truncated, { times: 1 });
  await retry.click();
  await button(permission(panel, "warehouse:read"), "解除").waitFor();
  await panel.getByText(/权限目录尚未加载/).waitFor();
  assert.equal(await panel.locator(".permission-row").count(), 2);
  assert.equal(await button(panel, "添加").count(), 0);

  stage = "A01/A06 模拟 101 项，保留当页合法操作，错误预览不写入";
  // 只变更目录总数。角色关系、当页候选、实际写入和回读仍来自隔离服务。
  const oversized = async route => {
    const response = await route.fetch();
    const json = await response.json();
    json.data.totalItems = 101;
    await route.fulfill({ response, json });
  };
  const catalog = "**/api/admin/permissions?*";
  await page.route(catalog, oversized);
  await retry.click();
  await panel.getByText(/全目录搜索和统计暂不可用/).waitFor();
  const candidate = permission(panel, "user:read");
  const addButton = button(candidate, "添加");
  const target = /\/roles\/\d+\/permissions\/\d+$/;
  const writes = count(page, "PUT", target);
  await page.route("**/permissions/*/impact", truncated, { times: 1 });
  await addButton.click();
  const prompt = dialog(page, "确认绑定权限");
  await prompt.getByText(/响应格式异常/).waitFor();
  assert.equal(await button(prompt, "确认绑定权限").count(), 0);
  await button(prompt.locator(".el-dialog__footer"), "关闭").click();
  await hidden(prompt);
  assert.equal(writes(), 0);

  stage = "A06 真实预览后模拟字符串 false，拒绝虚假成功";
  const preview = await action(page, addButton, "GET", /\/permissions\/\d+\/impact$/);
  assert.equal(preview.kind, "NONE");
  await page.route(target, route => route.fulfill({ status: 200,
    json: { code: "0", message: "success", data: "false" } }), { times: 1 });
  await button(prompt, "确认绑定权限").click();
  await prompt.getByText(/操作结果尚未确认/).waitFor();
  await button(prompt.locator(".el-dialog__footer"), "关闭").click();
  await hidden(prompt);
  assert.equal(writes(), 1);
  // 结果未知后先独立重读。核对无新增关系，再由经办人另行发起一次完整办理。
  await closePanel(panel);
  await button(row(page, role.code), "配置权限").click();
  await panel.getByText(/全目录搜索和统计暂不可用/).waitFor();
  await addButton.waitFor();
  assert.equal(writes(), 1);
  await add(page, panel, role, "user:read", ["user:read", ...warehouseCodes]);
  stage = "A01 超限分页下真实解除，回读恢复原绑定";
  await panel.getByText(/全目录搜索和统计暂不可用/).waitFor();
  const deletes = count(page, "DELETE", target);
  await button(candidate, "解除").click();
  const [refresh, removed] = await Promise.all([
    wait(page, "GET", relation(role)),
    action(page, button(page.locator(".el-message-box"), "确认解除"), "DELETE", target)
  ]);
  assert.equal(removed, true);
  assert.deepEqual((await refresh.json()).data.map(p => p.code).sort(), warehouseCodes);
  await addButton.waitFor();
  assert.equal(writes(), 2);
  assert.equal(deletes(), 1);
  await page.unroute(catalog, oversized);
  await closePanel(panel);
  console.log("PASS A01/A04/A06 模拟关系或目录缺失、不完整预览和错形回执，无自动重试。模拟 101 项时当页真实添加、解除各一次，回读恢复原两项");
}

// 受控响应只验证异常呈现，不替代真实操作的业务终态。每次安全停访都在新的浏览器上下文进行。
async function revokedSummary(keeper, mixed) {
  stage = "A04 展开后动态撤销摘要资格";
  const page = await login(admin);
  await menu(page, "用户管理").click();
  await button(row(page, employee.username), "角色").click();
  const panel = page.getByRole("dialog", { name: /分配角色/ });
  await button(row(panel, keeper.code).first(), "查看配置").click();
  await panel.locator(".role-summary").getByText(/修改仓库/).first().waitFor();
  await page.route("**/api/auth/access-context", async route => {
    const response = await route.fetch();
    const json = await response.json();
    json.data.permissions = json.data.permissions.filter(value => value !== "role:permission:manage");
    await route.fulfill({ response, json });
  });
  await page.route("**" + relation(mixed), route => route.fulfill({ status: 403, json: {} }), { times: 1 });
  await button(row(panel, mixed.code), "查看配置").click();
  await panel.getByText(/当前无法查看角色配置/).first().waitFor();
  assert.equal(await panel.locator(".role-summary").count(), 0);
  assert.equal(await button(panel, "查看配置").count(), 0);
  await button(row(panel, mixed.code), "授予").waitFor();
  await page.close();
  console.log("PASS A04 受控 403 后清除已展开的摘要和入口，保留合法个人分配入口");
}

async function faults(role) {
  stage = "A04 可选配置摘要读 503，安全停访清除内容";
  const summary = await login(admin);
  await menu(summary, "用户管理").click();
  await button(row(summary, employee.username), "角色").click();
  const panel = summary.getByRole("dialog", { name: /分配角色/ });
  await summary.route("**" + relation(role), route => route.fulfill({ status: 503, json: {} }), { times: 1 });
  await button(row(panel, role.code).first(), "查看配置").click();
  await summary.waitForURL("**/login");
  await summary.getByRole("status").filter({ hasText: "已暂停访问" }).waitFor();
  assert.equal(await summary.getByText(role.code).count(), 0);
  await summary.close();

  const page = await login(admin);
  await menu(page, "角色管理").click();
  await incompleteBindings(page, role);
  stage = "A05 模拟错配角色回执不续办、不重试";
  const posts = count(page, "POST", "/api/admin/roles");
  const unknown = await roleForm(page, "wp03-unknown", "错配回执");
  await page.route("**/api/admin/roles", route => route.fulfill({ status: 200,
    json: { code: "0", message: "success", data: role } }), { times: 1 });
  await button(unknown, "保存").click();
  await page.getByText(/操作结果尚未确认/).first().waitFor();
  assert.equal(await button(page, "继续配置权限").count(), 0);
  assert.equal(posts(), 1);
  await button(unknown, "取消").click();
  await hidden(unknown);
  stage = "A05 角色真实创建后，模拟列表刷新失败";
  const form = await roleForm(page, "wp03-receipt", "刷新失败核对");
  await page.route("**/api/admin/roles?*", route => route.fulfill({ status: 503, json: {} }), { times: 1 });
  const created = await action(page, button(form, "保存"), "POST", "/api/admin/roles");
  assert.equal(created.code, "wp03-receipt");
  await page.waitForURL("**/login");
  await page.getByRole("status").filter({ hasText: "本次已保存，刷新失败" }).waitFor();
  assert.equal(await page.getByText(created.code).count(), 0);
  assert.equal(posts(), 2);
  await page.close();
  stage = "A06 单项绑定成功后关系回读 503，仅提示刷新失败";
  const single = await login(admin);
  await menu(single, "角色管理").click();
  await button(row(single, created.code), "配置权限").click();
  const drawer = dialog(single, created.name + " · 配置权限");
  const target = /\/roles\/\d+\/permissions\/\d+$/;
  const writes = count(single, "PUT", target);
  await button(permission(drawer, "warehouse:read"), "添加").click();
  const confirm = dialog(single, "确认绑定权限");
  await button(confirm, "确认绑定权限").waitFor();
  await single.route("**" + relation(created), route => route.fulfill({ status: 503, json: {} }), { times: 1 });
  assert.equal(await action(single, button(confirm, "确认绑定权限"), "PUT", target), true);
  await single.waitForURL("**/login");
  await single.getByRole("status").filter({ hasText: "本次已保存，刷新失败" }).waitFor();
  assert.equal(await single.getByText(created.code).count(), 0);
  assert.equal(writes(), 1);
  await single.close();
  console.log("PASS A06 真实绑定一次，注入关系回读 503 后仅保留通用提示");
  console.log("PASS A04/A05 注入摘要 503、错配回执、真实创建后的刷新 503，原停访优先，无明细遗留和重复提交");
}

try {
  const page = await login(admin);
  await directory(page);
  const keeper = await keeperRole(page);
  const mixed = await mixedRole(page);
  await assign(page, keeper, mixed);
  const warehouseId = await scope(page);
  const org = await organizations(page);
  await employeeWorkflow(page, warehouseId, org);
  await revokedSummary(keeper, mixed);
  await restricted(keeper);
  await faults(mixed);
  assert.deepEqual(failures, []);
  console.log("PASS WP03 浏览器，未捕获脚本异常数为 0");
} catch (error) {
  const lines = error.stack?.split("\n").filter(line => line.includes("wp03-browser.mjs"))
    .map(line => line.split(":").slice(-2).join(":"));
  console.log("WP03 失败阶段", stage, error.name, lines);
  process.exitCode = 1;
} finally {
  await browser.close();
}
