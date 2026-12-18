// 岗位实办与失败转办。每次登录独立上下文，禁止通过测试令牌替代页面操作。
import assert from "node:assert/strict";
import { input, button, menu, dialog, row, target, users, dir, desk, phone, step, hidden, complete,
  shot, fit, click, login, enter, search, status, close, fault, both, matches } from "./wp05-browser-base.mjs";

const { seats, secret, roles } = input;
const same = async p => {
  const data = await search(p, "林舟");
  assert.equal(data.totalItems, 6);
  for (const item of data.items) {
    const box = target(p, item);
    await fit(box, item.id, item.username);
    if (!p.rights.includes("user:read")) {
      assert.equal(item.protectedAccount, null);
      assert.doesNotMatch(await box.innerText(), /受保护|敏感|保护来源/);
      assert.equal(await button(box, "详情").count(), 0);
    }
  }
};
async function open(p, who, title) {
  await button(target(p, who), title === "分配角色" ? "角色" : title).click();
  return both(p, title, [who.username, who.id]);
}
async function assign(p, who, name, roleId, kind) {
  const panel = await open(p, who, "分配角色");
  const entry = row(panel, name);
  const path = users + "/" + who.id + "/roles/" + roleId;
  const preview = await click(p, button(entry, "授予"), "GET", path + "/impact");
  assert.equal(preview.kind, kind);
  const prompt = await both(p, "确认授予角色", [who.id, who.username, name]);
  const save = button(prompt, "确认授予角色");
  if (kind === "CHECK") {
    assert.ok(await save.isDisabled());
    await prompt.locator("label.el-checkbox").click();
  }
  await shot(p, name + "-preview");
  if (name === "east-query") {
    await p.setViewportSize(phone);
    await fit(prompt, who.username, who.id, name);
    await shot(p, name + "-preview-mobile");
    await p.setViewportSize(desk);
  }
  assert.equal(await click(p, save, "PUT", path), true);
  await hidden(prompt);
  await button(entry.first(), "解除").waitFor();
  await close(panel);
  await complete(p);
}

async function createIt(p) {
  await menu(p, "角色管理").click();
  await button(p, "创建角色").click();
  await p.locator("#role-code").fill("help-desk");
  await p.locator("#role-name").fill("IT 值守（应急）→转办");
  const role = await click(p, button(dialog(p, "创建普通角色"), "保存"), "POST", "/api/admin/roles");
  await button(p, "继续配置权限").click();
  const panel = dialog(p, role.name + " · 配置权限");
  for (const code of ["user:directory:read", "user:reset-password"]) {
    const item = panel.locator('.permission-row[data-code="' + code + '"]');
    const preview = await click(p, button(item, "添加"), "GET", /\/permissions\/\d+\/impact$/);
    assert.equal(preview.kind, code === "user:reset-password" ? "NOTICE" : "NONE");
    const prompt = dialog(p, "确认添加权限");
    await click(p, button(prompt, "确认添加权限"), "PUT", /\/roles\/\d+\/permissions\/\d+$/);
    await hidden(prompt);
    await button(item, "解除").waitFor();
  }
  await button(panel, "完成").click();
  await hidden(panel);
  await enter(p);
  await search(p, "", seats.it.id);
  await assign(p, seats.it, role.code, role.id, "CHECK");
  step("A13 当前员工筛选之外的真实敏感预览");
  await menu(p, "角色管理").click();
  await button(row(p, "reader"), "配置权限").click();
  const readers = dialog(p, "reader · 配置权限");
  const edit = readers.locator('.permission-row[data-code="user:update"]');
  const before = p.metrics.writes;
  const preview = await click(p, button(edit, "添加"), "GET", /\/permissions\/\d+\/impact$/);
  assert.equal(preview.accounts, 2);
  assert.equal(preview.effective, 2);
  const confirm = dialog(p, "确认添加权限");
  await confirm.getByText(/已关联 2 个账户/).waitFor();
  await shot(p, "outside-filter");
  await button(confirm, "取消").click();
  await hidden(confirm);
  assert.equal(p.metrics.writes, before);
  await button(readers, "完成").click();
  await hidden(readers);
}

async function reset(p, person) {
  const before = p.metrics.detail;
  const win = await open(p, person, "重置密码");
  await win.getByText(/林舟/).first().waitFor();
  await win.locator("#admin-password").fill(person.replacement);
  const reload = p.waitForResponse(r => matches(r, "GET", dir));
  await click(p, button(win, "确认重置密码"), "POST", users + "/" + person.id + "/reset-password", 204);
  await reload;
  await hidden(win);
  await complete(p);
  assert.equal(p.metrics.detail, before);
}

async function disable(p, person) {
  await button(target(p, person), "停用").click();
  const confirm = p.locator(".el-message-box");
  await confirm.waitFor();
  await fit(confirm, person.username, person.id);
  assert.match(await confirm.innerText(), /保留|不.*解除/);
  const reload = p.waitForResponse(r => matches(r, "GET", dir));
  await click(p, button(confirm, "确认"), "PUT", users + "/" + person.id + "/status", 204);
  await reload;
  await hidden(confirm);
  await complete(p);
}

async function restricted(p, person, action) {
  await target(p, person).waitFor();
  assert.equal(await button(target(p, person), action).count(), 0);
  assert.match(await p.locator(".admin-page").innerText(), /管理员|转办|值守/);
}

export async function office() {
  step("第1路 管理员配置IT");
  const admin = await login();
  await createIt(admin);
  await button(admin, "退出登录").click();
  await admin.waitForURL("**/login**");
  await admin.close();
  step("第1路 IT普通重置及停用目标重置");
  const it = await login(seats.it);
  assert.deepEqual(it.rights.sort(), ["user:directory:read", "user:reset-password"]);
  await enter(it);
  await it.getByText(/可查询全局账户目录/).first().waitFor();
  await same(it);
  await restricted(it, seats.dutyreset, "重置密码");
  await shot(it, "it-handoff");
  await search(it, seats.reset.username);
  await reset(it, seats.reset);
  await search(it, "", seats.former.id);
  await reset(it, seats.former);
  assert.equal(it.metrics.detail, 0);
  assert.equal(it.metrics.writes, 2);
  await it.close();
  step("第3路 人事同名复核及离职后筛选");
  const hr = await login(seats.hr);
  await enter(hr);
  await same(hr);
  await restricted(hr, seats.dutystop, "停用");
  await status(hr, "正常");
  await search(hr, "林舟");
  await disable(hr, seats.stop);
  assert.equal(await target(hr, seats.stop).count(), 0);
  await target(hr, seats.peer).waitFor();
  await status(hr, "停用");
  await search(hr, "林舟");
  await target(hr, seats.stop).waitFor();
  assert.equal(await target(hr, seats.peer).count(), 0);
  await shot(hr, "hr-offboard");
  assert.equal(hr.metrics.writes, 1);
  assert.equal(hr.metrics.detail, 0);
  console.log("PASS 第1、3路 IT两项配置、授予 CHECK、重置2次、离职1次，普通经办人完整资料0");
}

export async function paused() {
  step("第5路 唯一管理员退出后只能转办");
  for (const [actor, key, action] of [["it", "dutyreset", "重置密码"], ["hr", "dutystop", "停用"]]) {
    const p = await login(seats[actor]);
    await enter(p);
    await same(p);
    await restricted(p, seats[key], action);
    assert.equal(p.metrics.writes, 0);
    await p.close();
  }
  console.log("PASS 两条合成工单等待值守，未给替补增加权限，未提交业务写入");
}

async function suspended(key, action) {
  step("第5路 暂停全局动作 " + action);
  const p = await login();
  await enter(p);
  await search(p, "", seats[key].id);
  await target(p, seats[key]).waitFor();
  assert.equal(await button(target(p, seats[key]), action).count(), 0);
  assert.equal(p.metrics.writes, 0);
  await shot(p, "paused-" + key);
}
export const dutyreset = () => suspended("dutyreset", "重置密码");
export const dutystop = () => suspended("dutystop", "停用");

export async function resume() {
  step("第5路 值守独立复办");
  const p = await login();
  await enter(p);
  await same(p);
  for (const who of [seats.dutyreset, seats.dutystop]) {
    await target(p, who).getByText(/受保护/).first().waitFor();
  }
  await reset(p, seats.dutyreset);
  await disable(p, seats.dutystop);
  assert.equal(p.metrics.writes, 2);
  await shot(p, "duty-handled");
  console.log("PASS 值守管理员重新核对两个受保护对象，人工重置1次、停用1次");
}

async function scopeReview(p, who, broken) {
  const path = users + "/" + who.id + "/warehouse-scope";
  const before = p.metrics.writes;
  if (broken === "subject") await fault(p, "**" + path, x => { x.subjectId = seats.peer.id; });
  const panel = await open(p, who, "仓库授权");
  if (broken !== "subject") {
    await panel.locator(".modes .el-radio-group").first().getByText("指定仓库", { exact: true }).click();
    await row(panel, "EAST").locator("label.el-checkbox").first().click();
    if (broken === "proposal") await fault(p, "**" + path + "/impact", x => { x.proposal.version = "8"; });
    await click(p, button(panel, "核对变更"), "POST", path + "/impact");
  }
  const submit = button(panel, "确认保存");
  if (broken) {
    await panel.locator(".el-alert--error").first().waitFor();
    assert.equal(await submit.count(), 0);
    assert.equal(p.metrics.writes, before);
    await close(panel);
    return;
  }
  await submit.waitFor();
  await p.setViewportSize(phone);
  await shot(p, "east-mobile");
  const layout = await panel.locator(".scope").evaluate(e =>
    [e.clientWidth, e.scrollWidth, e.getBoundingClientRect().right, innerWidth]);
  console.log("仓库确认宽度、内容宽度、右缘、视口", ...layout);
  await fit(panel.locator(".scope"), who.id, who.username, "东仓");
  await p.setViewportSize(desk);
  await shot(p, "east-desktop");
  if (await submit.isDisabled()) await panel.locator("label.el-checkbox:visible").click();
  assert.equal(await click(p, submit, "PUT", path), true);
  await panel.getByText("本次仓库授权已保存").waitFor();
  const latest = await click(p, button(panel, "查看当前授权"), "GET", path);
  assert.deepEqual(latest.read.warehouseIds, [input.east]);
  assert.equal(latest.write.mode, "NONE");
  await close(panel);
}

export async function onboard() {
  step("第2路 回执定位");
  const p = await login();
  // 先安装目录监听，和后续仅一次的角色、范围预览替换彼此独立。
  let failAfterCancel = false;
  await p.route(/\/api\/admin\/user-directory(?:\?.*)?$/, r => {
    if (!failAfterCancel) return r.continue();
    failAfterCancel = false;
    return r.fulfill({ status: 503, json: {
      code: "USER_STORAGE_FAILURE", message: "PRIVATE_FAILURE", traceId: "wp05-after-cancel"
    }});
  });
  await enter(p);
  await status(p, "停用");
  await search(p, "林舟");
  await button(p, "创建用户").click();
  await p.locator("#admin-username").fill("case.new");
  await p.locator("#profile-nickname").fill("林舟");
  await p.locator("#admin-password").fill(secret);
  const form = dialog(p, "创建用户");
  const who = await click(p, button(form, "保存"), "POST", users);
  await hidden(form);
  await p.getByText(/未分配初始角色/).first().waitFor();
  await complete(p);
  await shot(p, "onboarding");
  const hit = await click(p, button(p, "定位新账户"), "GET", dir);
  assert.deepEqual(hit.items.map(item => item.id), [who.id]);
  assert.equal(await p.locator("#user-keyword").inputValue(), "");
  assert.equal(await p.locator("#user-id").inputValue(), who.id);
  step("A13 角色预览同名失配");
  const panel = await open(p, who, "分配角色");
  const path = users + "/" + who.id + "/roles/" + roles["east-query"];
  for (const change of [
    x => { x.accountImpact.subjectId = seats.peer.id; },
    x => { x.accountImpact.roleId = roles.reader; },
    x => { x.label = x.label.replace("林舟", "已改名（新）→交接"); }
  ]) {
    await fault(p, "**" + path + "/impact", change);
    await click(p, button(row(panel, "east-query"), "授予"), "GET", path + "/impact");
    const prompt = dialog(p, "确认授予角色");
    await prompt.locator(".el-alert--error").first().waitFor();
    assert.equal(await prompt.locator("button:enabled").filter({ hasText: "确认授予角色" }).count(), 0);
    assert.equal(p.metrics.writes, 1);
    await close(prompt);
  }
  await close(panel);
  await complete(p);
  step("第2路 真实授予东仓查询");
  await assign(p, who, "east-query", roles["east-query"], "NONE");
  for (const kind of ["subject", "proposal", ""]) {
    step("A13 仓库目标/版本 " + kind);
    await scopeReview(p, who, kind);
  }
  assert.equal(p.metrics.writes, 3);
  step("A14 先前授权成功，本次关闭未保存窗口后回读失败");
  await complete(p);
  const revisit = await open(p, who, "分配角色");
  await button(row(revisit, "east-query").first(), "解除").waitFor();
  const priorReads = p.metrics.directory;
  failAfterCancel = true;
  await click(p, () => close(revisit), "GET", dir, 503);
  assert.equal(failAfterCancel, false);
  await p.locator("#login-username").waitFor();
  await p.getByText(/读取服务异常，已暂停访问/).first().waitFor();
  assert.doesNotMatch(await p.locator("body").innerText(), /已保存|PRIVATE_FAILURE/);
  assert.equal(p.metrics.writes, 3);
  assert.equal(p.metrics.directory, priorReads + 1);
  console.log("PASS A14 真实授权后重开、取消，目录回读 503 无误报已保存、无追加写入");
  step("第2路 员工核实东仓");
  const employee = await login({ username: "case.new", password: secret }, false);
  assert.equal(await menu(employee, "系统管理").count(), 0);
  const warehouses = await click(employee, menu(employee, "仓库管理"), "GET", "/api/admin/warehouses");
  assert.deepEqual(warehouses.items.map(w => w.code), ["EAST"]);
  await row(employee, "东仓").waitFor();
  assert.equal(await row(employee, "西仓").count(), 0);
  await shot(employee, "employee-east");
  console.log("PASS 第2路 回执定位，预览同名、范围同名和版本失配零写入，合法角色和范围各一次");
}
