// 仅以两个独立合成会话和人工入口的真实服务操作，不在客户端推断授权结果。
import assert from "node:assert/strict";
import {
  browser, button, dialog, click, menu, input, matches, row, target, step, stage,
  desk, phone, dir, users, faults, login, enter, search, close, complete, hidden, shot
} from "./wp05-browser-base.mjs";

const roles = "/api/admin/roles";
const grants = "/api/admin/grants/v1";
const ops = grants + "/operations";
const east = "east-query";
const worker = "staff006";

async function one(p) {
  const page = await search(p, worker);
  assert.equal(page.items.length, 1);
  assert.equal(page.items[0].username, worker);
  return page.items[0];
}

async function toggle(other, person, disable) {
  const targetRow = await one(other);
  assert.equal(targetRow.id, person.id);
  assert.equal(targetRow.status, disable ? "NORMAL" : "DISABLED");
  await button(target(other, targetRow), disable ? "停用" : "恢复").click();
  const win = other.locator(".el-message-box");
  await win.getByText(/确认.*账户「staff006」/).waitFor();
  assert.ok((await win.boundingBox()).width <= 560);
  await Promise.all([
    other.waitForResponse(r => matches(r, "GET", dir)),
    click(other, button(win, disable ? "确认" : "确认恢复"), "PUT", users + "/" + person.id + "/status", 204)
  ]);
  await hidden(win);
  await complete(other);
  assert.equal((await one(other)).status, disable ? "DISABLED" : "NORMAL");
}

async function recover(p, person) {
  const action = button(p, "按账户 ID 重新核对");
  await action.waitFor();
  assert.equal(await p.locator(".el-dialog:visible").count(), 0);
  assert.equal(await p.locator(".user-row").count(), 0);
  const current = await click(p, action, "GET", dir);
  await complete(p);
  assert.deepEqual(current.items.map(r => [r.id, r.status]), [[person.id, "DISABLED"]]);
  assert.equal(await p.locator("#user-id").inputValue(), person.id);
  return current.items[0];
}

async function rolesFor(p, person) {
  const panel = dialog(p, "分配角色");
  const [assigned, full] = await Promise.all([
    click(p, button(target(p, person), "角色"), "GET", users + "/" + person.id + "/roles"),
    p.waitForResponse(r => matches(r, "GET", roles))
  ]);
  assert.equal(full.status(), 200);
  const catalog = (await full.json()).data;
  assert.equal(catalog.totalItems, 28);
  await panel.locator("#assignment-keyword").waitFor();
  await panel.locator(".btn-next").waitFor();
  return { panel, assigned };
}

async function usedFilters(p, panel) {
  step("个人分配窗口独立分页、输入法和重置");
  const field = panel.locator("#assignment-keyword");
  let requests = 0;
  const track = r => { if (new URL(r.url()).pathname === roles) requests++; };
  p.on("request", track);
  await field.fill("choice-");
  await field.dispatchEvent("compositionstart");
  await field.press("Enter");
  await field.dispatchEvent("compositionend");
  assert.equal(requests, 0);
  const first = await click(p, () => field.press("Enter"), "GET", roles);
  assert.equal(first.totalItems, 22);
  assert.equal(first.items.length, 20);
  await field.fill(east);
  const hint = panel.locator("#assignment-keyword-state");
  await hint.filter({ hasText: /回车或查询.*choice-/ }).waitFor();
  assert.ok(await hint.evaluate(e => e.offsetWidth <= 1 && getComputedStyle(e).position === "absolute"));
  assert.doesNotMatch(await panel.locator(".role-search").textContent(), /显示上次结果|尚未查询/);
  const next = await click(p, panel.locator(".btn-next"), "GET", roles);
  assert.deepEqual(next.items.map(r => r.code), ["choice-20", "choice-21"]);
  assert.equal(requests, 2);
  assert.equal(await field.inputValue(), east);
  await p.setViewportSize(phone);
  await row(panel, "choice-21").waitFor();
  await shot(p, "race-01-page");
  await p.setViewportSize(desk);
  await field.fill("核".repeat(121));
  await field.press("Enter");
  await panel.locator("#assignment-keyword-error").waitFor();
  assert.equal(requests, 2);
  const all = await click(p, button(panel, "重置"), "GET", roles);
  assert.equal(all.totalItems, 28);
  assert.equal(await field.inputValue(), "");
  const role = all.items.find(item => item.code === east);
  assert.ok(role);
  await field.fill(east);
  const data = await click(p, () => field.press("Enter"), "GET", roles);
  assert.deepEqual(data.items.map(item => item.id), [role.id]);
  assert.equal(requests, 4);
  p.off("request", track);
  console.log("PASS 角色目录 28 项、关键词分页 20+2，草稿不参与翻页，超长拒绝及重置");
  return role;
}

async function disabled(p, other, person) {
  const { panel, assigned } = await rolesFor(p, person);
  assert.deepEqual(assigned, []);
  const role = await usedFilters(p, panel);
  step("分配进行中另一经办人停用目标");
  await toggle(other, person, true);
  const path = grants + "/users/" + person.id + "/roles/" + role.id;
  await click(p, button(row(panel, east), "授予"), "GET", path + "/impact", 409);
  await p.locator(".admin-page .el-alert").filter({ hasText: "账户已停用，无法授予角色" }).waitFor();
  await shot(p, "race-02-stopped");
  await recover(p, person);
  await toggle(other, person, false);
  assert.equal((await one(p)).status, "NORMAL");
  assert.equal(p.metrics.writes, 0);
  step("仓库范围预览或保存时目标已停用");
  const scope = users + "/" + person.id + "/warehouse-scope";
  for (const late of [false, true]) {
    const initial = await click(p, button(target(p, person), "仓库授权"), "GET", scope);
    assert.equal(initial.read.mode, "NONE");
    const win = dialog(p, "仓库授权");
    await win.locator(".modes .el-radio-group").first().getByText("指定仓库", { exact: true }).click();
    await row(win, "EAST").locator("label.el-checkbox").first().click();
    if (late) await click(p, button(win, "核对变更"), "POST", scope + "/impact");
    await toggle(other, person, true);
    if (late) await click(p, button(win, "确认保存"), "PUT", scope, 409);
    else await click(p, button(win, "核对变更"), "POST", scope + "/impact", 409);
    await p.locator(".admin-page .el-alert").filter({ hasText: "账户已停用，只能缩小或撤销" }).waitFor();
    const stopped = await recover(p, person);
    const actual = await click(p, button(target(p, stopped), "仓库授权"), "GET", scope);
    assert.deepEqual(actual.read, initial.read);
    assert.deepEqual(actual.write, initial.write);
    assert.equal(actual.version, initial.version);
    await win.getByText(/停用期间无法新增/).waitFor();
    assert.equal(await button(win, "核对变更").count(), 0);
    if (late) await shot(p, "race-03-unchanged");
    await close(win);
    await complete(p);
    await toggle(other, person, false);
    assert.equal((await one(p)).status, "NORMAL");
  }
  assert.equal(p.metrics.writes, 1);
  console.log("PASS 停用时角色预览、范围预览和保存各拒绝 409，原窗口关闭，准确回查，范围和版本不变");
  return role;
}

async function beforeConfirm(p, other, person, role) {
  step("角色预览通过后另一经办人停用目标，确认拒绝且不可再授予");
  const { panel } = await rolesFor(p, person);
  const item = grants + "/users/" + person.id + "/roles/" + role.id;
  await click(p, button(row(panel, east), "授予"), "GET", item + "/impact");
  const confirm = dialog(p, "确认授予角色");
  await button(confirm, "确认授予角色").waitFor();
  await toggle(other, person, true);
  const before = p.metrics.writes;
  const [registration] = await Promise.all([
    p.waitForResponse(r => matches(r, "POST", ops)),
    click(p, button(confirm, "确认授予角色"), "PUT", item, 409)
  ]);
  assert.equal(registration.status(), 200);
  const history = dialog(p, "我的授权办理");
  const cards = history.locator(".grant-record");
  const account = "账户 ID " + person.id, identity = "角色 ID " + role.id;
  const record = cards.filter({ has: p.getByText(account, { exact: true }) })
    .filter({ has: p.getByText(identity, { exact: true }) })
    .or(cards.filter({ has: p.getByText(account + " · " + identity, { exact: true }) }));
  await record.getByText("本次未执行").waitFor();
  assert.equal(await button(record, "核对本次提交").count(), 0);
  const final = await click(p, button(record, "复查回执"), "GET", ops + "/result");
  assert.equal(final.operationId, (await registration.json()).data.receipt.operationId);
  assert.equal(final.result, "NOT_EXECUTED");
  assert.equal(final.action, "ASSIGN_ROLE");
  await button(history, "关闭").click();
  await hidden(history);
  await p.locator(".admin-page .el-alert").filter({ hasText: "账户已停用，无法授予角色" }).waitFor();
  const disabled = await recover(p, person);
  const assigned = await click(p, button(target(p, disabled), "角色"), "GET", users + "/" + person.id + "/roles");
  assert.deepEqual(assigned, []);
  await panel.getByText(/不可授予/).waitFor();
  assert.equal(await button(panel, "授予").count(), 0);
  await shot(p, "race-04-declined");
  await close(panel);
  await complete(p);
  assert.equal(p.metrics.writes - before, 2);
  await toggle(other, person, false);
  assert.equal((await one(p)).status, "NORMAL");
  console.log("PASS 角色确认前被停用，旧窗口作废，仅登记和执行各一次，原号未执行，关系为空");
}

async function scopeLost(p, person) {
  step("同账户第二次仓库授权保存丢失回执");
  const path = users + "/" + person.id + "/warehouse-scope";
  const win = dialog(p, "仓库授权");
  const locate = button(target(p, person), "仓库授权");
  const mode = name => win.locator(".modes .el-radio-group").first().getByText(name, { exact: true });
  const save = button(win, "确认保存");
  const before = p.metrics.writes;
  const initial = await click(p, locate, "GET", path);
  assert.equal(initial.read.mode, "NONE");
  await mode("指定仓库").click();
  await row(win, "EAST").locator("label.el-checkbox").first().click();
  await click(p, button(win, "核对变更"), "POST", path + "/impact");
  await click(p, save, "PUT", path);
  await button(win, "完成").click();
  await hidden(win);
  await complete(p);
  const content = p.locator(".admin-page");
  await content.locator(".el-alert").filter({ hasText: "仓库授权已保存" }).waitFor();
  const saved = await click(p, locate, "GET", path);
  assert.equal(saved.read.mode, "SPECIFIED");
  await mode("不分配").click();
  await click(p, button(win, "核对变更"), "POST", path + "/impact");
  const answer = Promise.withResolvers();
  await p.route("**" + path, async r => {
    const response = await r.fetch();
    answer.resolve(response.status());
    await r.abort("failed");
  }, { times: 1 });
  await save.click();
  await win.getByText(/暂时无法确认本次保存结果/).waitFor();
  assert.equal(await answer.promise, 200);
  await button(win, "取消").click();
  await hidden(win);
  await complete(p);
  await content.getByText(/仓库授权结果待核实/).first().waitFor();
  assert.doesNotMatch(await content.innerText(), /仓库授权已保存/);
  await shot(p, "race-05-uncertain");
  const same = await click(p, button(content, "定位账户"), "GET", dir);
  assert.deepEqual(same.items.map(r => r.id), [person.id]);
  const now = await click(p, locate, "GET", path);
  assert.deepEqual(now.read, initial.read);
  assert.deepEqual(now.write, initial.write);
  assert.equal(BigInt(now.version), BigInt(saved.version) + 1n);
  await close(win);
  await complete(p);
  assert.equal(p.metrics.writes - before, 2);
  console.log("PASS 二次修改范围后丢回执，提示原号核对，未显示前次成功，按原账户核实仅递增一版");
}

async function lost(p, person, role) {
  step("解除真实提交后中断回执，原授予提示不能继续出现");
  const { panel } = await rolesFor(p, person);
  const path = users + "/" + person.id + "/roles";
  const item = grants + "/users/" + person.id + "/roles/" + role.id;
  const entry = row(panel, east);
  const preview = await click(p, button(entry, "授予"), "GET", item + "/impact");
  assert.equal(preview.kind, "NONE");
  const grant = dialog(p, "确认授予角色");
  const [result] = await Promise.all([
    click(p, button(grant, "确认授予角色"), "PUT", item),
    p.waitForResponse(r => matches(r, "GET", path))
  ]);
  assert.equal(result.result, "CHANGED");
  await button(entry, "解除").waitFor();
  await p.locator(".admin-page .el-alert").filter({ hasText: "已授予角色 " + role.code }).waitFor();
  assert.equal(await p.locator(".grant-feedback").count(), 0);
  await click(p, button(entry, "解除"), "GET", item + "/withdrawal");
  const revoke = dialog(p, "确认解除角色");
  const before = p.metrics.writes;
  let saves = 0, lookups = 0;
  p.on("request", r => {
    const address = new URL(r.url()).pathname;
    if (address === item && r.method() === "DELETE") saves++;
    if (address === ops + "/result" && r.method() === "GET") lookups++;
  });
  const original = Promise.withResolvers();
  await p.route("**" + item, async r => {
    const real = await r.fetch();
    original.resolve(real.status());
    await r.abort("failed");
  }, { times: 1 });
  // 查证前、查证后和关窗重开时列表均不可用。单号仍从真实服务取得，不能丢失结果。
  const releasePage = Promise.withResolvers();
  const current = input.version === "s4";
  const manualPath = ops + (current ? "/search" : "/history");
  let pages = 0;
  const unavailable = async r => {
    if (++pages === 2) await releasePage.promise;
    await r.fulfill({ status: 503, json: {} });
  };
  // 结果未知时的两次读取沿用原恢复入口。关窗后由本人按 Enter 重开才统计。
  await p.route("**" + ops + "/history", unavailable, { times: current ? 2 : 3 });
  if (current) await p.route("**" + manualPath + "?*", unavailable, { times: 1 });
  const [check] = await Promise.all([
    p.waitForResponse(r => matches(r, "GET", ops + "/result")),
    button(revoke, "确认解除角色").click()
  ]);
  assert.equal(await original.promise, 200);
  const answer = (await check.json()).data;
  assert.equal(check.status(), 200);
  assert.equal(answer.state, "CLOSED");
  assert.equal(answer.result, "CHANGED");
  assert.equal(answer.action, "REVOKE_ROLE");
  assert.equal(answer.target.subjectId, person.id);
  assert.equal(answer.target.roleId, role.id);
  const history = dialog(p, "我的授权办理");
  step("原号查到终态，列表仍在补读时关窗，重开后 503 也保留回执");
  const verified = history.locator(".history-result").filter({ hasText: "本次已解除角色" });
  // 先前直接收到的授予回执只有 ID，补读失败不能误报登记时没有快照。
  const assigned = history.locator(".grant-record").filter({ hasText: "本次已授予角色" })
    .filter({ has: p.getByText("账户 ID " + person.id, { exact: true }) })
    .filter({ has: p.getByText("角色 ID " + role.id, { exact: true }) });
  async function checkMissingLabel() {
    await assigned.getByText("暂未取得历史名称", { exact: true }).waitFor();
    assert.equal(await assigned.getByText("历史名称未留存", { exact: true }).count(), 0);
  }
  try {
    await verified.waitFor();
    await history.getByText(current ? /正在核对第 1 页…/ : /正在核对本人办理记录/).waitFor();
    if (current) await checkMissingLabel();
    await button(history, "关闭").click();
    await hidden(history);
  } finally {
    releasePage.resolve();
  }
  await p.locator(".grant-feedback").filter({ hasText: "本次已解除角色" }).waitFor();
  if (input.version === "s4") {
    // S4 关窗立即终止补读。窗外必须呈现中断与已核实结果，重开遇到第三次受控 503 仍须明示失败。
    const interrupted = p.locator(".grant-feedback").filter({ hasText: "办理结果已核实，列表补读已中断。请重新打开并刷新列表。" });
    await interrupted.waitFor();
    await button(interrupted, "查看办理").waitFor();
    assert.equal(pages, 2);
    const warning = panel.getByRole("status").filter({ hasText: "办理列表未更新，请在「我的授权办理」核对。" });
    const reopen = button(panel, "我的授权办理");
    await warning.waitFor();
    assert.equal(await reopen.getAttribute("aria-describedby"), await warning.getAttribute("id"));
    for (const size of [desk, { width: 320, height: 568 }]) {
      await p.setViewportSize(size);
      await shot(p, "race-04a-interrupted-" + size.width);
      assert.ok(await warning.evaluate(el => {
        const r = el.getBoundingClientRect();
        return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight &&
          el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
      }));
    }
    await p.setViewportSize(desk);
    // 从销毁的确认窗自动打开记录。关窗后可直接用 Enter 重试，不能先穿过背景导航。
    assert.ok(await reopen.evaluate(el => el.matches(":focus")));
    await p.keyboard.press("Shift+Tab");
    assert.ok(await panel.evaluate(el => el.contains(document.activeElement)));
    await p.keyboard.press("Tab");
    assert.ok(await reopen.evaluate(el => el.matches(":focus")));
  } else {
    await p.locator(".grant-feedback").filter({ hasText: "暂未取得本人办理记录" }).waitFor();
  }
  const retry = current ? () => p.keyboard.press("Enter") : button(panel, "我的授权办理");
  const failure = await click(p, retry, "GET", manualPath, 503);
  if (current) {
    assert.deepEqual([...new URL(failure.url()).searchParams].sort(), [["mode", "exact"], ["page", "1"]]);
    const status = history.locator(".page-status");
    await status.filter({ hasText: "读取失败" }).waitFor();
    assert.doesNotMatch(await status.textContent(), /共|本页|末页/);
    assert.equal(await history.locator(".grant-record").count(), 0);
  } else {
    await history.getByText(/暂未取得本人办理记录/).waitFor();
    await checkMissingLabel();
  }
  await verified.waitFor();
  assert.equal(pages, 3);
  if (input.version === "s4") await shot(p, "race-04b-reopened");
  const restored = await click(p, button(history, "刷新列表"), "GET", manualPath);
  if (current) {
    assert.equal(restored.mode, "exact");
    assert.equal(restored.page, "1");
  }
  await history.locator(".grant-record").filter({ hasText: "本次已解除角色" }).first().waitFor();
  await assigned.getByText(role.code, { exact: true }).waitFor();
  assert.equal(await assigned.getByText("暂未取得历史名称", { exact: true }).count(), 0);
  await hidden(verified);
  const repeated = await click(p, button(history, "刷新列表"), "GET", manualPath);
  if (current) assert.deepEqual(repeated, restored);
  await button(history, "关闭").click();
  await hidden(history);
  await panel.getByText("暂未分配角色").waitFor();
  if (input.version === "s4") assert.equal(await panel.locator("#assignment-history-warning").count(), 0);
  await button(entry, "授予").waitFor();
  await button(panel, "完成").click();
  await hidden(panel);
  await complete(p);
  assert.doesNotMatch(await p.locator(".admin-page").innerText(), /已授予角色/);
  assert.equal(await p.locator(".grant-feedback").count(), 0);
  assert.equal(p.metrics.writes - before, 2);
  assert.equal(saves, 1);
  assert.equal(lookups, 1);
  console.log("PASS 解除已真实提交，丢回执且列表 503 后按号查证一次，解除仅发一次，原授予提示已清理");
}

async function depart(p) {
  step("等待请求校验期间离开商品页");
  const products = "/api/admin/products";
  await click(p, menu(p, "商品管理"), "GET", products);
  await complete(p);
  await button(p, "新增商品").click();
  const win = dialog(p, "新增商品");
  await win.locator("#product-name").fill("离开前资料");
  await win.locator("#product-code").fill("NO-SAVE");
  await win.locator("#product-unit").fill("件");
  const block = Promise.withResolvers();
  const before = p.metrics.writes;
  await p.route("**/api/auth/csrf", async r => {
    await block.promise;
    await r.continue();
  }, { times: 1 });
  try {
    await Promise.all([
      p.waitForRequest(r => new URL(r.url()).pathname === "/api/auth/csrf"),
      button(win, "保存").click()
    ]);
    await p.goBack();
    await hidden(win);
    await p.locator("#user-keyword").waitFor();
  } finally {
    block.resolve();
  }
  await p.locator(".operation-notice").filter({ hasText: /请求尚未发出/ }).waitFor();
  const fresh = await click(p, menu(p, "商品管理"), "GET", products);
  assert.equal(fresh.totalItems, 0);
  assert.equal(p.metrics.writes, before);
  assert.equal(await p.locator("#product-code").count(), 0);
  console.log("PASS 等待请求校验期间页面卸载，旧写入零发送，重新进入没有恢复旧表单");
}

try {
  const p = await login(input["管理员"]);
  const other = await login(input["管理员"]);
  await enter(p);
  await enter(other);
  const person = await one(p);
  const role = await disabled(p, other, person);
  await beforeConfirm(p, other, person, role);
  await other.close();
  await lost(p, person, role);
  await scopeLost(p, person);
  await depart(p);
  assert.deepEqual(faults, []);
  await p.close();
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/(ux-race|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, lines.join(", "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
