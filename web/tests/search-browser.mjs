// 仅在 t05.py search 的独占新装环境下运行。故障注入与实际业务响应分开记录。
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const { T05_ORIGIN: origin, T05_WORK: work, T05_EVIDENCE: evidence } = process.env;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
assert.ok(path.isAbsolute(evidence) && path.resolve(evidence).startsWith(path.resolve("../.local/evidence/search") + path.sep));
const input = async file => JSON.parse(await readFile(path.join(work, file), "utf8"));
const admin = await input("browser-input.json");
const employee = await input("search.json");
const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
const desktop = { width: 1500, height: 980 };
const mobile = { width: 390, height: 844 };
const units = "/api/admin/organizations";
const roles = "/api/admin/roles";
const code = "night_sort_043";
const button = (scope, name) => scope.getByRole("button", { name, exact: true });
const row = (scope, value) => scope.getByRole("row").filter({ hasText: value });
const menu = (page, name) => page.getByRole("navigation").getByRole("menuitem", { name, exact: true });
const dialog = (page, name) => page.getByRole("dialog", { name, exact: true });
const hidden = locator => locator.waitFor({ state: "hidden" });
const errors = [];
let stage = "初始化";

async function login(account, existing) {
  const page = existing || await browser.newPage({ viewport: desktop, locale: "zh-CN", reducedMotion: "reduce" });
  if (!existing) {
    page.setDefaultTimeout(12000);
    page.on("pageerror", () => errors.push(stage));
    await page.goto(origin + "/login");
  }
  await page.locator("#login-username").fill(account.username);
  await page.locator("#login-password").fill(account.password);
  await button(page, "登录").click();
  await page.waitForURL("**/overview");
  await menu(page, "系统管理").click();
  return page;
}

async function capture(page, name, compact) {
  assert.equal(await page.locator('input[type="password"]').count(), 0);
  await hidden(page.locator(".el-message:visible").last());
  if (compact) {
    await page.waitForFunction(node => node.clientWidth > 0 && node.scrollWidth <= node.clientWidth + 1
      && document.documentElement.scrollWidth <= window.innerWidth + 1, await compact.elementHandle());
  }
  await writeFile(path.join(evidence, name + ".png"), await page.screenshot({ animations: "disabled" }),
    { flag: "wx", mode: 0o600 });
}

async function action(page, trigger, method, endpoint, status = 200) {
  const [response] = await Promise.all([page.waitForResponse(r => {
    const pathname = new URL(r.url()).pathname;
    return r.request().method() === method && (typeof endpoint === "string" ? pathname === endpoint : endpoint.test(pathname));
  }), trigger()]);
  assert.equal(response.status(), status);
  if (status === 200) return (await response.json()).data;
}

async function organizations(page) {
  stage = "A01 两级折叠和同路径重名";
  const requests = [];
  const record = request => {
    if (new URL(request.url()).pathname.startsWith(units)) requests.push(request.method());
  };
  page.on("request", record);
  await menu(page, "组织管理").click();
  const tree = page.locator(".org-tree");
  const results = page.locator(".org-results");
  const field = page.locator("#organization-keyword");
  const form = page.locator(".org-search");
  async function search(value, count) {
    await field.fill(value);
    await field.press("Enter");
    await page.getByText("找到 " + count + " 个组织", { exact: true }).waitFor();
    assert.equal(await results.locator("tbody tr").count(), count);
  }
  await row(tree, "SHIP-B").waitFor();
  assert.equal(await tree.locator("tbody tr:visible").count(), 5);
  for (const ancestor of ["NORTH", "HQ"]) {
    await row(tree, ancestor).locator(".el-table__expand-icon").click();
  }
  await hidden(row(tree, "NORTH"));
  await hidden(row(tree, "SHIP-B"));
  await search(" 配送部 ", 3);
  await search(" 华北/配送 ", 2);
  assert.deepEqual(await results.locator(".org-path").allTextContents(), ["总部 / 华北 / 配送部", "总部 / 华北 / 配送部"]);
  await capture(page, "a01-same-path");

  stage = "A03 定位与返回保持焦点";
  const match = button(row(results, "SHIP-B"), "在树中定位");
  const selected = tree.locator('tr.is-located [data-org-id="' + employee.target + '"]');
  await match.press("Enter");
  await selected.waitFor();
  await page.waitForFunction(node => document.activeElement === node && node.getBoundingClientRect().top > 0
    && node.getBoundingClientRect().bottom <= window.innerHeight, await selected.elementHandle());
  assert.equal(await tree.locator("tr.is-located").count(), 1);
  await capture(page, "a03-located");
  await button(page, "返回搜索结果").press("Enter");
  await page.waitForFunction(node => document.activeElement === node, await match.elementHandle());
  assert.equal(await field.inputValue(), " 华北/配送 ");
  await page.setViewportSize(mobile);
  await row(results, "SHIP-B").getByText("SHIP-B · 启用").waitFor();
  await capture(page, "a13-organization-390", results);
  await page.setViewportSize(desktop);

  stage = "A02 单状态、交集、重置和编码";
  await button(form, "重置").click();
  await row(tree, "SHIP-B").waitFor();
  assert.equal(await field.inputValue(), "");
  await form.locator(".el-select").click();
  await page.locator(".el-select-dropdown:visible").getByText("停用", { exact: true }).click();
  await button(form, "查询").click();
  await row(results, "SHIP-X").waitFor();
  assert.equal(await results.locator("tbody tr").count(), 1);
  await search("配送", 1);
  await search("ship-b", 0);
  await page.getByText(/没有匹配的组织/).waitFor();
  await button(form, "重置").click();
  await row(tree, "SHIP-B").waitFor();
  assert.equal(await tree.locator("tbody tr:visible").count(), 5);
  assert.equal(await tree.locator("tr.is-located").count(), 0);
  await search("ship-b", 1);
  await match.waitFor();
  assert.deepEqual(requests, ["GET"]);
  console.log("PASS A01/A02/A03/A13 组织初次 GET 1，折叠两级后路径检索、键盘定位返回、状态交集、重置、编码检索额外请求 0");

  stage = "A03 真实更名后移除失效定位";
  await search("华北 / 配送", 2);
  await match.click();
  await button(row(tree, "SHIP-B"), "编辑").click();
  await page.locator("#organization-name").fill("转运部");
  await action(page, () => button(dialog(page, "编辑组织"), "保存").click(), "PUT", units + "/" + employee.target);
  await page.getByText("原定位组织已不符合查询条件。").waitFor();
  await row(results, "SHIP-A").waitFor();
  assert.equal(await results.locator("tbody tr").count(), 1);
  assert.equal(await tree.locator("tr.is-located").count(), 0);
  await search("转运", 1);
  assert.equal(await row(results, "SHIP-B").locator(".org-path").innerText(), "总部 / 华北 / 转运部");
  assert.deepEqual(requests, ["GET", "PUT", "GET"]);
  page.off("request", record);

  stage = "A05 移动候选不含自身和后代";
  await button(form, "重置").click();
  await button(row(tree, "NORTH"), "移动").click();
  const move = dialog(page, "移动组织");
  await move.locator(".el-select").click();
  const choices = page.locator(".organization-tree-options:visible .org-code");
  await choices.filter({ hasText: "HQ" }).waitFor();
  assert.equal(await choices.count(), 1);
  await page.keyboard.press("Escape");
  await button(move, "取消").click();
  await hidden(move);
  console.log("PASS A03/A05 真实 PUT 后重读 1 次，旧定位清除且路径更新，移动候选不含自己、后代或停用组织");
}

const roleField = page => page.locator("#role-keyword");
async function query(page, keyword) {
  await roleField(page).fill(keyword);
  return action(page, () => roleField(page).press("Enter"), "GET", roles);
}

async function roleForm(page, value) {
  await button(page, "创建角色").click();
  await page.locator("#role-code").fill(value);
  await page.locator("#role-name").fill("检索续办");
  return dialog(page, "创建普通角色");
}

async function roleList(page) {
  stage = "A06 首次读取与全局查询";
  const reads = [];
  const record = request => {
    const url = new URL(request.url());
    if (request.method() === "GET" && url.pathname === roles) {
      reads.push([url.searchParams.get("keyword"), Number(url.searchParams.get("pageNumber")),
        Number(url.searchParams.get("pageSize"))]);
    }
  };
  page.on("request", record);
  const first = await action(page, () => menu(page, "角色管理").click(), "GET", roles);
  await row(page, "system-admin").waitFor();
  assert.equal(first.items.length, 20);
  assert.equal(first.totalItems, 47);
  assert.equal(await row(page, code).count(), 0);
  const found = await query(page, " " + code + " ");
  await row(page, code).waitFor();
  assert.equal(found.totalItems, 1);
  assert.deepEqual(found.items.map(item => item.code), [code]);
  assert.deepEqual(reads, [[null, 1, 20], [code, 1, 20]]);
  await capture(page, "a06-role-43");
  await page.setViewportSize(mobile);
  await row(page, code).getByText(code + " · 启用").waitFor();
  assert.ok((await row(page, code).innerText()).includes("Night 夜班分拣员"));
  await capture(page, "a13-role-390", page.locator(".admin-page .el-table__body-wrapper .el-scrollbar__wrap"));
  await page.setViewportSize(desktop);

  stage = "A08/A11 超长拒绝及翻页沿用已提交条件";
  await roleField(page).fill("😀".repeat(121));
  await roleField(page).press("Enter");
  await page.locator(".role-input-error").waitFor();
  assert.equal(reads.length, 2);
  const pickers = await query(page, "拣货");
  assert.equal(pickers.totalItems, 21);
  assert.equal(pickers.items.length, 20);
  await row(page, "picker-03").getByText("停用", { exact: true }).first().waitFor();
  await roleField(page).fill("只改草稿");
  const hint = page.locator(".role-search-summary");
  await hint.filter({ hasText: /回车或查询.*拣货/ }).waitFor();
  assert.ok(await hint.evaluate(e => e.offsetWidth <= 1 && getComputedStyle(e).position === "absolute"));
  assert.doesNotMatch(await hint.textContent(), /显示上次结果|尚未查询/);
  const last = await action(page, () => page.locator(".el-pagination .btn-next").click(), "GET", roles);
  assert.equal(last.totalItems, 21);
  assert.deepEqual(last.items.map(item => item.code), ["picker-22"]);
  await row(page, "picker-22").waitFor();
  await capture(page, "a11-page-2");
  const again = await action(page, () => button(page, "刷新").click(), "GET", roles);
  assert.deepEqual(again, last);
  assert.deepEqual(reads.slice(2), [["拣货", 1, 20], ["拣货", 2, 20], ["拣货", 2, 20]]);
  console.log("PASS A06/A08/A11/A13 首页、检索第 43 条、检索拣货、翻页、刷新分别 GET 1，页大小 20，超长本地拒绝 GET 0");

  stage = "A11 改名后末页仅补读一次";
  await button(row(page, "picker-22"), "编辑").click();
  await page.locator("#role-name").fill("复核员");
  await action(page, () => button(dialog(page, "编辑角色"), "保存").click(), "PUT", roles + "/" + last.items[0].id);
  await row(page, "picker-02").waitFor();
  assert.deepEqual(reads.slice(5), [["拣货", 2, 20], ["拣货", 1, 20]]);
  assert.match(await page.locator(".el-pagination__total").innerText(), /\b20\b/);
  assert.ok(await page.locator(".el-pagination .btn-next").isDisabled());
  await action(page, () => button(page.locator(".role-search"), "重置").click(), "GET", roles);
  await row(page, "system-admin").waitFor();
  assert.deepEqual(reads.slice(7), [[null, 1, 20]]);
  assert.equal(await roleField(page).inputValue(), "");
  page.off("request", record);

  stage = "A11 受保护角色与筛选外成员影响";
  await query(page, "system-admin");
  const protectedRole = row(page, "system-admin");
  await button(protectedRole, "查看权限").waitFor();
  assert.equal(await button(protectedRole, "编辑").count() + await button(protectedRole, "停用").count(), 0);
  await query(page, "search-creator");
  const impact = await action(page, () => button(row(page, "search-creator"), "停用").click(),
    "GET", /\/roles\/\d+\/disable-impact$/);
  assert.match(impact.warehouseImpact, /1 个账户将失去新增仓库资格/);
  const prompt = page.locator(".el-message-box");
  await prompt.getByText(/1 个账户将失去新增仓库资格/).first().waitFor();
  await button(prompt, "取消").click();
  await hidden(prompt);
  stage = "A11 筛选中预览敏感绑定";
  await button(row(page, "search-creator"), "配置权限").click();
  const drawer = dialog(page, "search-creator · 配置权限");
  // 权限目录独立分页，检索角色不保证仓库动作会出现在目录第一页。
  await drawer.locator("#permission-keyword").fill("warehouse:update");
  const item = drawer.locator('.permission-row[data-code="warehouse:update"]');
  const risk = await action(page, () => button(item, "添加").click(), "GET", /\/permissions\/\d+\/impact$/);
  assert.equal(risk.kind, "TEXT");
  assert.equal(risk.accounts, 1);
  assert.equal(risk.effective, 1);
  const confirm = dialog(page, "确认添加权限");
  const submit = button(confirm, "确认添加权限");
  await confirm.getByText(/已关联 1 个账户，当前 1 个账户/).waitFor();
  await confirm.locator("#risk-text").fill("已知悉");
  assert.ok(await submit.isDisabled());
  await confirm.locator("#risk-text").fill("我已了解该风险");
  assert.ok(await submit.isEnabled());
  await button(confirm, "取消").click();
  await hidden(confirm);
  await button(drawer, "完成").click();
  await hidden(drawer);
  console.log("PASS A11 末页消失仅补读 1 次，受保护角色无编辑启停，仓库影响及敏感绑定预览计入员工，核对文字确认后取消");
}

// 拦截已完成的真实响应，待新条件返回或账户切换后才放行。
async function hold(page, endpoint, trigger) {
  const ready = Promise.withResolvers();
  const release = Promise.withResolvers();
  const done = Promise.withResolvers();
  await page.route(endpoint, async route => {
    try {
      const response = await route.fetch();
      ready.resolve(response.status());
      await release.promise;
      await route.fulfill({ response });
      done.resolve();
    } catch (error) {
      if (route.request().failure()?.errorText === "net::ERR_ABORTED") done.resolve();
      else done.reject(error);
      ready.reject(error);
    }
  }, { times: 1 });
  await trigger();
  assert.equal(await ready.promise, 200);
  return async () => {
    release.resolve();
    await done.promise;
  };
}

async function staleQuery(page) {
  stage = "A12 慢响应迟到";
  const release = await hold(page, "**" + roles + "?*", async () => {
    await roleField(page).fill("拣货");
    await roleField(page).press("Enter");
  });
  try {
    assert.equal(await page.locator(".el-pagination").count(), 0);
    assert.equal(await row(page, "search-creator").count(), 0);
    await query(page, code);
    await row(page, code).waitFor();
  } finally {
    await release();
  }
  await page.unrouteAll({ behavior: "wait" });
  assert.equal(await row(page, "picker-02").count(), 0);
  assert.match(await page.locator(".el-pagination__total").innerText(), /\b1\b/);
  assert.equal(await row(page, code).count(), 1);
  console.log("PASS A12 受控时序延迟真实拣货响应，等待期间隐藏旧计数和行，新检索结果未被覆盖");
}

async function continuation(page) {
  stage = "A11 筛选中创建并续办实际绑定";
  const form = await roleForm(page, "search-created");
  const [created, refreshed] = await Promise.all([
    action(page, () => button(form, "保存").click(), "POST", roles),
    page.waitForResponse(r => r.request().method() === "GET" && new URL(r.url()).pathname === roles)
  ]);
  assert.equal(new URL(refreshed.url()).searchParams.get("keyword"), code);
  assert.equal((await refreshed.json()).data.totalItems, 1);
  await row(page, code).waitFor();
  const path = roles + "/" + created.id + "/permissions";
  const initial = await action(page, () => button(page, "继续配置权限").click(), "GET", path);
  assert.deepEqual(initial, []);
  await page.locator("#permission-keyword").fill("warehouse:read");
  const item = page.locator('.permission-row[data-code="warehouse:read"]');
  const impact = await action(page, () => button(item, "添加").click(), "GET", /\/permissions\/\d+\/impact$/);
  assert.equal(impact.kind, "NONE");
  const confirm = dialog(page, "确认添加权限");
  const changed = await action(page, () => button(confirm, "确认添加权限").click(), "PUT", /\/permissions\/\d+$/);
  assert.equal(changed, true);
  await button(item, "解除").waitFor();
  await page.close();
  console.log("PASS A11 筛选下真实创建，保留原查询与回执，按新角色 ID 继续配置并确认绑定");
}

async function revoke() {
  stage = "A12 组织慢响应与同页切换账号";
  const staff = await login(admin);
  await menu(staff, "组织管理").click();
  await row(staff, "SHIP-B").waitFor();
  const field = staff.locator("#organization-keyword");
  await field.fill("转运部");
  await field.press("Enter");
  await row(staff.locator(".org-results"), "SHIP-B").waitFor();
  const release = await hold(staff, "**" + units, () => button(staff, "刷新").click());
  try {
    await button(staff, "退出登录").click();
    await staff.waitForURL("**/login");
    await login(employee, staff);
  } finally {
    await release();
  }
  assert.equal(await staff.locator(".org-results, .org-tree").count(), 0);
  await menu(staff, "组织管理").click();
  await row(staff, "SHIP-B").waitFor();
  assert.equal(await field.inputValue(), "");
  assert.equal(await button(staff, "新增组织").count(), 0);
  await field.fill("转运部");
  await field.press("Enter");
  await row(staff.locator(".org-results"), "SHIP-B").waitFor();

  stage = "A12 员工组织与角色查询动态撤权";
  const viewer = await login(employee);
  await menu(viewer, "角色管理").click();
  await row(viewer, "system-admin").waitFor();
  await query(viewer, code);
  await row(viewer, code).waitFor();
  assert.equal(await button(viewer, "创建角色").count(), 0);
  const manager = await login(admin);
  await menu(manager, "用户管理").click();
  await button(row(manager, employee.username), "角色").click();
  const panel = manager.getByRole("dialog", { name: /分配角色/ });
  await button(row(panel, "search-reader"), "解除").click();
  const removed = await action(manager, () => button(manager.locator(".el-message-box"), "确认解除").click(),
    "DELETE", "/api/admin/users/" + employee.uid + "/roles/" + employee.reader);
  assert.equal(removed, true);
  for (const [page, path] of [[staff, units], [viewer, roles]]) {
    await action(page, () => button(page, "刷新").click(), "GET", path, 403);
    await page.waitForURL("**/overview");
    assert.equal(await page.locator(".org-results, .org-tree, .role-search-summary, .el-pagination").count(), 0);
    assert.equal(await menu(page, "角色管理").count() + await menu(page, "组织管理").count(), 0);
    assert.doesNotMatch(await page.locator("body").innerText(), /SHIP-B|night_sort_043/);
    await page.close();
  }
  await manager.close();
  console.log("PASS A12 受控延迟组织树跨账号返回，旧条件清空，实际解除角色后两个读取均 403，菜单、行与计数清除");
}

async function failedRefresh() {
  stage = "A12 真实写入后受控列表 503";
  const page = await login(admin);
  await menu(page, "角色管理").click();
  await row(page, "system-admin").waitFor();
  await query(page, code);
  await row(page, code).waitFor();
  const form = await roleForm(page, "search-receipt");
  let posts = 0;
  page.on("request", request => {
    if (request.method() === "POST" && new URL(request.url()).pathname === roles) posts++;
  });
  await page.route("**" + roles + "?*", route => route.fulfill({ status: 503, json: {} }), { times: 1 });
  const created = await action(page, () => button(form, "保存").click(), "POST", roles);
  assert.equal(created.code, "search-receipt");
  await page.waitForURL("**/login");
  await page.getByRole("status").filter({ hasText: "本次已保存，刷新失败" }).waitFor();
  assert.equal(posts, 1);
  assert.equal(await page.locator(".role-search-summary, .el-pagination, .created").count(), 0);
  await page.close();
  console.log("PASS A12 真实创建后模拟列表刷新 503，确认保存、暂停访问，旧结果清除，POST 1 次");
}

try {
  const page = await login(admin);
  await organizations(page);
  await roleList(page);
  await staleQuery(page);
  await continuation(page);
  await revoke();
  await failedRefresh();
  if (errors.length) stage = "页面异常 · " + errors[0];
  assert.equal(errors.length, 0);
} catch (error) {
  // 不回显错误正文、原始请求或页面内容，仅输出本文件行号及静态阶段。
  const lines = [...String(error.stack).matchAll(/search-browser\.mjs:(\d+):\d+/g)].map(match => match[1]);
  console.log("检索失败阶段 " + stage + " " + error.name + " 行 " + lines.join(","));
  process.exitCode = 1;
} finally {
  await browser.close();
}
