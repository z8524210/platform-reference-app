// 仅在 wp05_manual.prepare 刚完成的独占合成库运行。口令只经私有管道或内存传入页面。
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import {
  both, browser, button, click, close, complete, dialog, dir, enter, faults, fit, hidden,
  input, login, matches, menu, row, search, shot, stage, status, step, target, users
} from "./wp05-browser-base.mjs";

const grants = "/api/admin/grants/v1";
const ops = grants + "/operations";
const roles = "/api/admin/roles";
const warehouses = "/api/admin/warehouses";
const east = "east-query";
const backup = "handoff-backup";
const read = "warehouse:read";

// 人工查阅和刷新均取当前可见首页。历史交接夹具仍验证原续页协议。
async function firstPage(p, trigger) {
  if (input.version !== "s4") return click(p, trigger, "GET", ops + "/history");
  const page = await click(p, trigger, "GET", ops + "/search");
  assert.equal(page.mode, "exact");
  assert.equal(page.page, "1");
  assert.equal(page.outOfRange, false);
  assert.equal(page.hasNext, BigInt(page.total) > 20n);
  await p.locator(".grant-history .page-status").filter({ hasText: "共 " + page.total + " 条" }).waitFor();
  return page;
}

async function one(p, username) {
  const page = await search(p, username);
  assert.equal(page.totalItems, 1);
  const [person] = page.items;
  assert.equal(person.username, username);
  await fit(target(p, person), username, person.id);
  return person;
}

async function pending() {
  step("查证并停止开局唯一待执行项");
  const p = await login(input["管理员"]);
  const all = await enter(p);
  assert.equal(all.totalItems, 45);
  assert.equal(all.items.length, 20);
  const panel = p.locator(".grant-summary");
  await panel.getByText(/1 项办理待核对/).waitFor();
  const first = await firstPage(p, button(panel, "我的授权办理"));
  const rows = first.items.map(item => item.receipt);
  assert.equal(rows.filter(item => item.state !== "CLOSED").length, 1);
  const list = p.locator(".grant-history");
  const record = list.locator(".grant-record").filter({ hasText: "已登记" });
  const { roleId, permissionId } = input.expected;
  await record.getByText("添加权限", { exact: true }).waitFor();
  assert.equal((await record.locator(".history-ids").allTextContents()).join(" · "),
    "角色 ID " + roleId + " · 权限 ID " + permissionId);
  const original = await click(p, button(record, "核对本次提交"), "GET", ops + "/result");
  assert.equal(original.state, "PENDING");
  assert.equal(original.action, "BIND_PERMISSION");
  assert.equal(original.target.roleId, roleId);
  assert.equal(original.target.permissionId, permissionId);
  await shot(p, "handoff-01-pending");
  await button(record, input.version === "s4" ? "停止本次申请" : "停止尚未执行的申请").click();
  const stopped = await click(p, button(p, "确认停止"), "POST", ops + "/seal");
  assert.ok(stopped.operationId === original.operationId);
  assert.equal(stopped.state, "CLOSED");
  assert.equal(stopped.result, "NOT_EXECUTED");
  const ended = list.locator(".grant-record").filter({ hasText: "本次未执行" }).first();
  async function checkStopped() {
    const note = list.locator(".history-result");
    if (input.version !== "s4") return assert.equal(await note.count(), 0);
    assert.equal(await note.count(), 1);
    const text = await note.textContent();
    for (const part of ["添加权限", "本次未执行", "角色 ID " + roleId, "权限 ID " + permissionId]) {
      assert.ok(text.includes(part));
    }
    const status = await list.locator(".page-status").textContent();
    assert.match(status, /记录已更新/);
    assert.doesNotMatch(status, /共\s*\d+|末页|本页/);
  }
  await ended.waitFor();
  await checkStopped();
  assert.equal(await button(ended, "核对本次提交").count(), 0);
  const check = button(ended, "复查回执");
  await p.route("**" + ops + "/result", r => r.fulfill({ status: 503, json: {} }), { times: 1 });
  await click(p, check, "GET", ops + "/result", 503);
  await ended.getByText(/本次未取得结果/).waitFor();
  for (let i = 0; i < 2; i++) {
    const again = await click(p, check, "GET", ops + "/result");
    assert.deepEqual(again, stopped);
    await ended.getByText("已复查，回执与原办理记录一致。").waitFor();
    await checkStopped();
  }
  await shot(p, "handoff-rechecked");
  assert.equal(first.hasNext, false);
  assert.ok(await button(list, "下一页").isDisabled());
  const refreshed = await firstPage(p, button(list, "刷新列表"));
  assert.equal(refreshed.hasNext, false);
  if (input.version === "s4") assert.equal(refreshed.total, String(rows.length));
  assert.ok(refreshed.items.some(item => item.receipt.operationId === stopped.operationId &&
    item.receipt.result === "NOT_EXECUTED"));
  if (input.version === "s4") await list.locator(".page-status").filter({ hasText: "第 1 页" }).waitFor();
  else await list.getByText("第 1 页").waitFor();
  assert.ok(await button(list, "上一页").isDisabled());
  await ended.waitFor();
  assert.equal(await list.locator(".history-result").count(), 0);
  assert.equal(p.metrics.writes, 1);
  await shot(p, "handoff-02-closed");
  await button(list, "关闭").click();
  await hidden(list);
  await hidden(panel.locator(".count"));
  await shot(p, "handoff-directory-cleared");
  await click(p, menu(p, "角色管理"), "GET", roles);
  await button(row(p, "system-admin"), "查看权限").click();
  const drawer = p.locator(".role-drawer");
  await drawer.locator(".permission-list[aria-busy=false]").waitFor();
  await p.setViewportSize({ width: 390, height: 844 });
  assert.equal(await button(drawer, "我的授权办理").count(), 0);
  await button(drawer, "查看全部已配置").click();
  await drawer.getByText("全部已配置 28 项", { exact: true }).waitFor();
  await shot(p, "handoff-bound-mobile");
  await button(drawer, "返回原筛选").click();
  await drawer.locator(".el-drawer__close-btn").click();
  await hidden(drawer);
  assert.equal(p.metrics.writes, 1);
  await p.close();
}

async function office(name, right, action) {
  step(name + " 同名、长编号与受保护账户");
  const p = await login(input[name]);
  assert.deepEqual([...p.rights].sort(), ["user:directory:read", right].sort());
  await enter(p);
  const twins = await search(p, "林舟", "", true);
  assert.deepEqual(twins.items.map(item => item.status), ["DISABLED", "NORMAL"]);
  assert.equal(twins.items[1].id, "9007199254740993");
  await button(target(p, twins.items[1]), action).waitFor();
  const person = await one(p, "staff005");
  assert.equal(person.protectedAccount, null);
  assert.doesNotMatch(await target(p, person).innerText(), /受保护|敏感|保护来源/);
  for (const text of [action, "详情", "编辑资料", "角色", "仓库授权"]) {
    assert.equal(await button(target(p, person), text).count(), 0);
  }
  assert.deepEqual(p.metrics, { directory: 3, detail: 0, legacy: 0, writes: 0 });
  await p.locator(".user-context").getByRole("button", { name: /说明/ }).click();
  const help = p.getByRole("dialog", { name: /说明/ });
  await help.getByText(/不得共享账户/).waitFor();
  await help.getByText(/系统管理员/).first().waitFor();
  if (name === "人事") await shot(p, "handoff-03-transfer");
  await button(help, "知道了").click();
  await hidden(help);
  return p;
}

async function move(p, username, enabling, retained = false) {
  const action = enabling ? "恢复" : "停用";
  const person = await one(p, username);
  assert.equal(person.status, enabling ? "DISABLED" : "NORMAL");
  const path = users + "/" + person.id;
  const trigger = button(target(p, person), action);
  const win = p.locator(".el-message-box");
  if (enabling) {
    const impact = await click(p, trigger, "GET", path + "/restore-impact");
    assert.equal(impact.accountImpact.subjectId, person.id);
    assert.equal(impact.accountImpact.direction, "RESTORE");
    assert.equal(impact.accountImpact.verified, true);
    if (retained) {
      const effect = "恢复后，该账户只能查看指定仓库，不能新增、修改或启停仓库。";
      assert.equal(impact.warehouseImpact, effect);
      await win.getByText(effect).waitFor();
      const copy = await win.innerText();
      assert.ok(copy.indexOf(effect) < copy.indexOf("请按复岗职责"));
      assert.doesNotMatch(copy, /新增 1 人|仍不满足|仍有效/);
      await shot(p, "handoff-09-restore");
    } else assert.equal(impact.warehouseImpact, null);
  } else await trigger.click();
  await win.waitFor();
  await fit(win, username, person.id, "保留");
  const [reload] = await Promise.all([
    p.waitForResponse(r => matches(r, "GET", dir)),
    click(p, button(win, enabling ? "确认恢复" : "确认"), "PUT", path + "/status", 204)
  ]);
  assert.equal(reload.status(), 200);
  await hidden(win);
  await complete(p);
  const after = await one(p, username);
  assert.equal(after.id, person.id);
  assert.equal(after.status, enabling ? "NORMAL" : "DISABLED");
}

async function transfer() {
  const it = await office("IT", "user:reset-password", "重置密码");
  step("IT 区分数字用户名和账户编号，仅按摘要重置");
  assert.deepEqual((await search(it, "", "12345")).items.map(item => item.username), ["staff002"]);
  assert.deepEqual((await search(it, "12345")).items.map(item => item.username), ["12345"]);
  const person = await one(it, "staff006");
  await button(target(it, person), "重置密码").click();
  const reset = await both(it, "重置密码", [person.username, person.id]);
  await reset.locator("#admin-password").fill(randomBytes(22).toString("hex"));
  await Promise.all([
    it.waitForResponse(r => matches(r, "GET", dir) && r.status() === 200),
    click(it, button(reset, "确认重置密码"), "POST", users + "/" + person.id + "/reset-password", 204)
  ]);
  await hidden(reset);
  await complete(it);
  assert.equal(it.metrics.detail, 0);
  assert.equal(it.metrics.writes, 1);
  await it.close();
  const hr = await office("人事", "user:disable", "停用");
  step("人事停用后不可越权恢复");
  await move(hr, person.username, false);
  assert.equal(await button(target(hr, person), "恢复").count(), 0);
  assert.equal(hr.metrics.detail, 0);
  assert.equal(hr.metrics.writes, 1);
  await hr.close();
  step("停用且尚无角色和范围时不可新增");
  const p = await login(input["管理员"]);
  await enter(p);
  await one(p, person.username);
  await withoutCandidates(p, async () => {
    await button(target(p, person), "角色").click();
    const assigned = await both(p, "分配角色", [person.id, "暂未分配角色", "不可授予"]);
    assert.equal(await button(assigned, "授予").count(), 0);
    await finish(p, assigned);
    await button(target(p, person), "仓库授权").click();
    const ranges = await both(p, "仓库授权", [person.id, "停用期间无法新增"]);
    assert.equal(await ranges.locator(".modes").count(), 0);
    assert.equal(await button(ranges, "核对变更").count(), 0);
    await finish(p, ranges);
  });
  step("管理员恢复及转办核对后取消");
  await move(p, person.username, true);
  const special = await one(p, "staff005");
  await button(target(p, special), "停用").click();
  const win = p.locator(".el-message-box");
  await win.waitFor();
  await fit(win, special.username, special.id);
  await button(win, "取消").click();
  await hidden(win);
  assert.equal((await one(p, special.username)).status, "NORMAL");
  assert.equal(p.metrics.writes, 1);
  console.log("PASS 开局同号停止，IT 与人事只读目录，数字名、长编号、重置、停用、恢复与转办取消");
  return p;
}

// 对每一笔明确操作核对目标、方向、登记和执行次数。仅保留业务目标供后续按经办人复核。
async function grant(p, trigger, resource, action, label, labels, capture) {
  const enabling = action !== "REVOKE_ROLE";
  const path = grants + resource;
  const before = p.metrics.writes;
  const preview = await click(p, trigger, "GET", path + (enabling ? "/impact" : "/withdrawal"));
  assert.equal(preview.action, action);
  assert.equal(preview.ready, true);
  assert.equal(preview.kind, "NONE");
  const prompt = await both(p, "确认" + label, labels);
  if (capture) await shot(p, capture);
  assert.equal(p.metrics.writes, before);
  const [registered, done] = await Promise.all([
    p.waitForResponse(r => matches(r, "POST", ops)),
    click(p, button(prompt, "确认" + label), enabling ? "PUT" : "DELETE", path)
  ]);
  assert.equal(registered.status(), 200);
  assert.equal(done.protocol, "grant-v1");
  assert.equal(done.state, "CLOSED");
  assert.equal(done.action, action);
  assert.deepEqual(done.target, preview.target);
  assert.equal(done.result, "CHANGED");
  await hidden(prompt);
  assert.equal(p.metrics.writes, before + 2);
  return done.target;
}

async function anotherSource(p) {
  step("独立创建备用角色，只绑定仓库查询");
  const catalog = await click(p, menu(p, "角色管理"), "GET", roles);
  const main = catalog.items.find(role => role.code === east);
  assert.ok(main?.enabled);
  await button(p, "创建角色").click();
  await p.locator("#role-name").fill("轮岗查询");
  await p.locator("#role-code").fill(backup);
  const created = await click(p, button(dialog(p, "创建普通角色"), "保存"), "POST", roles);
  assert.equal(created.code, backup);
  await button(p, "继续配置权限").click();
  const panel = dialog(p, created.name + " · 配置权限");
  await panel.locator("#permission-keyword").fill(read);
  const item = panel.locator('.permission-row[data-code="warehouse:read"]');
  const id = await item.getAttribute("data-id");
  const result = await grant(p, button(item, "添加"), "/roles/" + created.id + "/permissions/" + id,
    "BIND_PERMISSION", "添加权限", [created.code, created.id, id]);
  assert.equal(result.roleId, created.id);
  assert.equal(result.permissionId, id);
  await button(item, "解除").waitFor();
  await button(panel, "完成").click();
  await hidden(panel);
  await enter(p);
  return [main, created];
}

async function onboard(p, identity) {
  step("筛选停用及同名后开户，按回执定位");
  await status(p, "停用");
  await search(p, "林舟");
  await button(p, "创建用户").click();
  const form = dialog(p, "创建用户");
  await form.locator("#admin-username").fill(identity.username);
  await form.locator("#profile-nickname").fill("林舟");
  await form.locator("#admin-password").fill(identity.password);
  const created = await click(p, button(form, "保存"), "POST", users);
  await hidden(form);
  await p.getByText(/未分配初始角色/).first().waitFor();
  await complete(p);
  assert.equal(await target(p, created).count(), 0);
  const hit = await click(p, button(p, "定位新账户"), "GET", dir);
  await complete(p);
  assert.deepEqual(hit.items.map(item => item.id), [created.id]);
  assert.equal(hit.items[0].username, identity.username);
  assert.equal(await p.locator("#user-id").inputValue(), created.id);
  await shot(p, "handoff-04-created");
  return hit.items[0];
}

async function finish(p, panel) {
  await click(p, button(panel, "完成"), "GET", dir);
  await hidden(panel);
  await complete(p);
}

async function withoutCandidates(p, work) {
  let catalogs = 0;
  const observe = request => {
    if ([roles, warehouses].includes(new URL(request.url()).pathname)) catalogs++;
  };
  p.on("request", observe);
  try {
    const result = await work();
    assert.equal(catalogs, 0);
    return result;
  } finally {
    p.off("request", observe);
  }
}

async function change(p, employee, role, add, effect, disabled = false) {
  step((disabled ? "停用期间" : "") + (add ? "授予" : "解除") + role.code);
  const path = "/users/" + employee.id + "/roles";
  const assigned = await click(p, button(target(p, employee), "角色"), "GET", "/api/admin" + path);
  assert.equal(assigned.some(item => item.id === role.id), !add);
  const panel = await both(p, "分配角色", [employee.username, employee.id]);
  const entry = row(panel, role.code);
  if (disabled) {
    await panel.getByText("已停用 · 仅可解除").waitFor();
    assert.equal(await panel.locator("#assignment-keyword").count(), 0);
    assert.equal(await button(panel, "授予").count(), 0);
    await shot(p, "handoff-07-disabled");
  } else if (add) {
    // 初始目录读取完再用回车搜索，已分配区须独立保留。
    await button(entry, "授予").waitFor();
    const field = panel.locator("#assignment-keyword");
    await field.fill(role.code);
    const hits = await click(p, () => field.press("Enter"), "GET", roles);
    assert.deepEqual(hits.items.map(item => item.id), [role.id]);
    if (assigned.length) await button(row(panel, assigned[0].code), "解除").waitFor();
    await button(entry, "查看配置").click();
    const summary = panel.locator(".role-summary");
    await summary.getByText("实际绑定 1 项").waitFor();
    await summary.getByText("显示编码").click();
    await summary.getByText(read, { exact: true }).waitFor();
    if (!assigned.length) await shot(p, "handoff-05-assignment");
    await button(summary, "收起配置").click();
  }
  const result = await grant(p, button(entry, add ? "授予" : "解除"), path + "/" + role.id,
    add ? "ASSIGN_ROLE" : "REVOKE_ROLE", add ? "授予角色" : "解除角色",
    [employee.username, employee.id, role.code, role.id, effect],
    effect.includes("其他角色") ? "handoff-06-sources" : undefined);
  assert.equal(result.subjectId, employee.id);
  assert.equal(result.roleId, role.id);
  if (add) await button(entry, "解除").waitFor();
  else if (disabled) {
    await button(row(panel, east), "解除").waitFor();
    assert.equal(await button(panel, "授予").count(), 0);
    assert.equal(await entry.count(), 0);
  } else await button(entry, "授予").waitFor();
  await finish(p, panel);
}

async function scope(p, employee, previous) {
  step(previous ? "停用期间禁止扩权，收回西仓" : "独立授予两仓查看，不分配维护");
  const path = users + "/" + employee.id + "/warehouse-scope";
  const start = await click(p, button(target(p, employee), "仓库授权"), "GET", path);
  assert.equal(start.subjectId, employee.id);
  const panel = await both(p, "仓库授权", [employee.username, employee.id]);
  const modes = panel.locator(".modes .el-radio-group");
  const toggle = code => row(panel, code).locator("label.el-checkbox").first();
  if (previous) {
    assert.deepEqual(start.read, previous.read);
    await panel.getByText("已停用 · 仅可收缩").waitFor();
    await row(panel, "WEST").waitFor();
    assert.ok(await modes.first().locator('input[value="ALL"]').isDisabled());
    for (const value of ["SPECIFIED", "ALL"]) {
      assert.ok(await modes.last().locator('input[value="' + value + '"]').isDisabled());
    }
    assert.ok(await row(panel, "EAST").locator('input[type="checkbox"]').last().isDisabled());
    assert.equal(await panel.locator(".catalog-search").count(), 0);
    await toggle("WEST").click();
    await shot(p, "handoff-08-shrink");
  } else {
    assert.equal(start.read.mode, "NONE");
    await modes.first().getByText("指定仓库", { exact: true }).click();
    const guide = panel.locator(".selection-hint[role=status]");
    const review = button(panel, "核对变更");
    assert.match(await guide.innerText(), /查看范围/);
    assert.ok(await review.isDisabled());
    for (const code of ["EAST", "WEST"]) {
      await toggle(code).click();
      assert.equal(await guide.count(), 0);
    }
    await modes.last().getByText("指定仓库", { exact: true }).click();
    assert.match(await guide.innerText(), /「维护」列/);
    assert.ok(await review.isDisabled());
    await modes.last().getByText("不分配", { exact: true }).click();
    assert.equal(await guide.count(), 0);
    assert.ok(await review.isEnabled());
  }
  const impact = await click(p, button(panel, "核对变更"), "POST", path + "/impact");
  assert.equal(impact.subjectId, employee.id);
  assert.equal(impact.proposal.version, start.version);
  assert.equal(impact.changed, true);
  assert.equal(impact.requiresCheck, false);
  assert.equal(impact.creationAfter, false);
  const diff = panel.locator(".changes");
  await diff.getByText(previous ? /移除 1/ : /新增 2/).first().waitFor();
  await diff.getByText(/西仓.*WEST/).first().waitFor();
  assert.equal(await click(p, button(panel, "确认保存"), "PUT", path), true);
  await panel.getByText("本次仓库授权已保存").waitFor();
  const latest = await click(p, button(panel, "查看当前授权"), "GET", path);
  await panel.getByText("当前配置符合预期。").waitFor();
  assert.equal(latest.subjectId, employee.id);
  assert.equal(latest.read.mode, "SPECIFIED");
  assert.equal(latest.write.mode, "NONE");
  assert.deepEqual(latest.warehouses.map(item => item.code).sort(), previous ? ["EAST"] : ["EAST", "WEST"]);
  assert.equal(impact.proposal.read.mode, "SPECIFIED");
  assert.deepEqual([...latest.read.warehouseIds].sort(), [...impact.proposal.read.warehouseIds].sort());
  assert.deepEqual(latest.write, impact.proposal.write);
  await finish(p, panel);
  return latest;
}

async function employeeView(identity, expectedIds) {
  // 未传范围代表无查询权限，空数组代表可进入仓库管理但看不到任何仓库。
  step(expectedIds ? "员工核对独立菜单和实际仓库范围" : "员工核对无业务资格");
  const p = await login(identity, false);
  await menu(p, "工作台").waitFor();
  assert.deepEqual(p.rights, expectedIds ? [read] : []);
  for (const text of ["系统管理", "用户管理", "角色管理", "权限目录", "组织管理", "商品管理"]) {
    assert.equal(await menu(p, text).count(), 0);
  }
  const link = menu(p, "仓库管理");
  assert.equal(await link.count(), expectedIds ? 1 : 0);
  if (!expectedIds) {
    await p.close();
    return;
  }
  let candidates = 0;
  p.on("request", r => { if (new URL(r.url()).pathname === warehouses + "/organizations") candidates++; });
  const list = await click(p, link, "GET", warehouses);
  await complete(p);
  assert.equal(list.totalItems, expectedIds.length);
  assert.deepEqual(list.items.map(item => item.id).sort(), [...expectedIds].sort());
  if (!expectedIds.length) await p.getByText(/当前授权范围内暂无可显示的仓库/).waitFor();
  assert.ok(list.items.every(item => item.canEdit === false && item.canToggle === false));
  for (const action of ["新增仓库", "编辑", "停用", "启用"]) assert.equal(await button(p, action).count(), 0);
  if (list.items.length === 1) {
    assert.equal(list.items[0].code, "EAST");
    assert.equal(await row(p, "西仓").count(), 0);
    await row(p, "东仓").getByText("只读").waitFor();
    await shot(p, "handoff-10-east");
    const detail = await click(p, button(row(p, "东仓"), "详情"), "GET", warehouses + "/" + list.items[0].id);
    assert.equal(detail.code, "EAST");
    assert.equal(await p.locator(".readonly-hint, .creation-note").count(), 0);
    await close(await both(p, "仓库详情", ["东仓", "EAST", "只读", "修改或启停需要相应权限和该仓库的维护范围。"]));
    const form = p.getByRole("search", { name: "查询仓库" });
    await form.getByRole("textbox", { name: "仓库编码或名称" }).fill("WEST");
    const excluded = await click(p, button(form, "查询"), "GET", warehouses);
    assert.equal(excluded.totalItems, 0);
    await complete(p);
    assert.equal(await row(p, "西仓").count(), 0);
  }
  assert.equal(candidates, 0);
  assert.equal(p.metrics.writes, 0);
  return p;
}

async function afterRestore(worker, role, eastId) {
  step("恢复后单项敏感权限预览与取消");
  const admin = await login(input["管理员"]);
  await click(admin, menu(admin, "角色管理"), "GET", roles);
  await button(row(admin, role.code), "配置权限").click();
  const panel = dialog(admin, role.name + " · 配置权限");
  await panel.locator("#permission-keyword").fill("warehouse:update");
  const edit = panel.locator('.permission-row[data-code="warehouse:update"]');
  const id = await edit.getAttribute("data-id");
  const path = grants + "/roles/" + role.id + "/permissions/" + id;
  const change = await click(admin, button(edit, "添加"), "GET", path + "/impact");
  assert.equal(change.kind, "TEXT");
  assert.equal(change.target.roleId, role.id);
  assert.equal(change.target.permissionId, id);
  assert.equal(change.preview.accounts, 1);
  assert.equal(change.preview.effective, 1);
  const effect = "1 个账户将获得修改仓库权限。该账户尚未分配维护范围，暂时无法修改任何仓库。";
  assert.equal(change.preview.warehouseImpact, effect);
  const prompt = await both(admin, "确认添加权限", [role.code, "warehouse:update", role.id, id, effect, "所有成员", "原密码", "有效会话", "重置密码"]);
  const confirm = button(prompt, "确认添加权限");
  assert.ok(await confirm.isDisabled());
  await shot(admin, "handoff-12-sensitive");
  await admin.setViewportSize({ width: 390, height: 560 });
  const field = prompt.locator("#risk-text");
  await field.fill("我已了解");
  assert.ok(await confirm.isDisabled());
  await field.fill("我已了解该风险");
  assert.ok(await confirm.isEnabled());
  await button(prompt, "取消").click();
  await hidden(prompt);
  await button(edit, "添加").waitFor();
  assert.equal(admin.metrics.writes, 0);
  await button(panel, "完成").click();
  await hidden(panel);
  await admin.setViewportSize({ width: 1540, height: 1000 });

  step("复岗后另建仓库，核对原员工实际可用范围");
  await click(admin, menu(admin, "仓库管理"), "GET", warehouses);
  const orgs = await click(admin, button(admin, "新增仓库"), "GET", warehouses + "/organizations");
  const org = orgs.find(unit => unit.code === "SUPPLY");
  assert.ok(org);
  const form = dialog(admin, "新增仓库");
  await form.locator("#warehouse-name").fill("复岗后新增仓");
  await form.locator("#warehouse-code").fill("LATER");
  await form.locator(".el-select").click();
  await admin.locator(".organization-tree-options:visible .org-code").filter({ hasText: org.code }).click();
  await form.locator(".org-selection").filter({ hasText: org.code }).waitFor();
  const created = await click(admin, button(form, "保存"), "POST", warehouses);
  assert.notEqual(eastId, created.id);
  assert.match(created.id, /^[1-9]\d*$/);
  const success = await both(admin, "仓库创建成功", ["LATER", "复岗后新增仓"]);
  await button(success, "返回列表").click();
  await row(admin, "LATER").waitFor();
  const latest = await click(admin, button(admin, "刷新"), "GET", warehouses);
  assert.equal(latest.items.find(x => x.id === created.id).code, "LATER");
  assert.equal(admin.metrics.writes, 1);
  await admin.close();

  const filter = worker.getByRole("search", { name: "查询仓库" });
  await filter.getByRole("textbox", { name: "仓库编码或名称" }).fill("LATER");
  const none = await click(worker, button(filter, "查询"), "GET", warehouses);
  assert.equal(none.totalItems, 0);
  const visible = await click(worker, button(filter, "重置"), "GET", warehouses);
  assert.equal(visible.totalItems, 1);
  assert.deepEqual(visible.items.map(x => [x.id, x.code, x.canEdit, x.canToggle]), [[eastId, "EAST", false, false]]);
  assert.equal(worker.metrics.writes, 0);
  console.log("PASS 第 11 项复岗后只查指定东仓，西仓和后增仓均不可见，编辑和启停均不可用。敏感授权未提交");
}

async function journey() {
  await pending();
  const p = await transfer();
  const [primary, alternate] = await anotherSource(p);
  const identity = { username: "case.new", password: randomBytes(24).toString("hex") };
  const employee = await onboard(p, identity);
  await employeeView(identity);
  await change(p, employee, primary, true, "没有可查看的仓库");
  const noRange = await employeeView(identity, []);
  await noRange.close();
  const all = await scope(p, employee);
  await change(p, employee, alternate, true, "仍有仓库查询权限");
  await change(p, employee, alternate, false, "其他角色仍提供仓库查询权限");
  const active = await employeeView(identity, all.read.warehouseIds);
  await change(p, employee, alternate, true, "仍有仓库查询权限");
  const refreshTab = await employeeView(identity, all.read.warehouseIds);
  step("停用后两个独立会话分别查询、刷新，核对拒绝提示");
  await move(p, employee.username, false);
  const query = active.getByRole("search", { name: "查询仓库" });
  await click(active, button(query, "查询"), "GET", warehouses, 401);
  await active.waitForURL("**/login**");
  await button(refreshTab, "刷新").click();
  await refreshTab.waitForURL("**/login**");
  for (const old of [active, refreshTab]) {
    const reason = await old.locator(".feedback").innerText();
    assert.match(reason, /登录已失效，请重新登录。如无法登录，请联系管理员/);
    assert.doesNotMatch(reason, /停用|提交|已保存|待核对|上次操作/);
    assert.equal(await old.locator(".admin-page, .identity").count(), 0);
    assert.equal(old.metrics.writes, 0);
    await old.close();
  }
  console.log("PASS 停用后原会话查询与页内刷新，只提示重新登录，无业务内容和写入提醒");
  const narrowed = await withoutCandidates(p, async () => {
    await change(p, employee, alternate, false, "仓库查询权限未生效", true);
    return scope(p, employee, all);
  });
  step("按最新角色和已收缩范围复岗");
  await move(p, employee.username, true, true);
  const worker = await employeeView(identity, narrowed.read.warehouseIds);
  await afterRestore(worker, primary, narrowed.read.warehouseIds[0]);
  await worker.close();
  console.log("PASS 筛选开户与定位，重复来源解除仍可查两仓，停用后旧会话失效，无候选请求，可解除和缩小，复岗仅东仓只读");
  await change(p, employee, primary, false, "将失去仓库查询权限");
  await employeeView(identity);
  step("末项解除后按经办人核对全部终态");
  const history = await firstPage(p, button(p.locator(".grant-summary"), "我的授权办理"));
  const records = history.items.map(item => item.receipt);
  const related = records.filter(item => item.target.subjectId === employee.id);
  assert.deepEqual(related.map(item => item.action), [
    "REVOKE_ROLE", "REVOKE_ROLE", "ASSIGN_ROLE", "REVOKE_ROLE", "ASSIGN_ROLE", "ASSIGN_ROLE"
  ]);
  assert.deepEqual(related.map(item => item.target.roleId), [
    primary.id, alternate.id, alternate.id, alternate.id, alternate.id, primary.id
  ]);
  assert.ok(related.every(item => item.state === "CLOSED" && item.result === "CHANGED"));
  await p.locator(".grant-history").getByText(/本次已解除角色/).first().waitFor();
  await shot(p, "handoff-11-history");
  await p.close();
  assert.equal(faults.length, 0);
  console.log("PASS 最后一项解除后无仓库权限和入口，六笔个人办理对象、动作及终态一致");
}

try {
  await journey();
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/ux-handoff\.mjs:(\d+):/g)].map(match => match[1]);
  console.error("FAIL", stage, lines.join(","));
  process.exitCode = 1;
} finally {
  await browser.close();
}
