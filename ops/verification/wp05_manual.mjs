// 隔离练习环境自检。登录资料经标准输入传递，只保留脱敏断言和无密码窗口截图。
import assert from "node:assert/strict";
import {
  browser, button, click, enter, faults, input, login, search, shot, target
} from "../../web/tests/wp05-browser-base.mjs";

const ops = "/api/admin/grants/v1/operations";
let stage = "管理员登录";
try {
  const page = await login(input["管理员"]);
  const all = await enter(page);
  assert.equal(all.totalItems, 45);
  assert.equal(all.items.length, 20);
  stage = "查证并停止唯一待执行项";
  const panel = page.locator(".grant-summary");
  await panel.getByText(/1 项办理待核对/).waitFor();
  const first = await click(page, button(panel, "我的授权办理"), "GET", ops + "/history");
  assert.equal(first.hasNext, !!input.expected.more);
  assert.equal(first.items[0].roleCode, "desk-check");
  assert.equal(first.items[0].permissionCode, "user:directory:read");
  const rows = first.items.map(item => item.receipt);
  assert.equal(rows.filter(row => row.state !== "CLOSED").length, 1);
  const list = page.locator(".grant-history");
  if (input.expected.more) {
    stage = "本人办理首尾页与返回";
    assert.equal(rows.length, 20);
    const next = button(list, "下一页");
    const second = await click(page, next, "GET", ops + "/history");
    await list.getByText("第 2 页", { exact: true }).waitFor();
    assert.equal(second.items.length, 1);
    assert.equal(second.hasNext, false);
    assert.equal(new Set([...rows, second.items[0].receipt].map(r => r.operationId)).size, 21);
    assert.ok(await next.isDisabled());
    const restored = await click(page, button(list, "上一页"), "GET", ops + "/history");
    await list.getByText("第 1 页", { exact: true }).waitFor();
    assert.deepEqual(restored, first);
    stage = "查证并停止唯一待执行项";
  }
  const record = list.locator(".grant-record").filter({ hasText: "已登记" });
  const { roleId, permissionId } = input.expected;
  await record.getByText("添加权限", { exact: true }).waitFor();
  await record.getByText("角色 ID " + roleId + " · 权限 ID " + permissionId, { exact: true }).waitFor();
  const pending = await click(page, button(record, "核对本次提交"), "GET", ops + "/result");
  assert.equal(pending.state, "PENDING");
  assert.equal(pending.action, "BIND_PERMISSION");
  assert.equal(pending.target.roleId, roleId);
  assert.equal(pending.target.permissionId, permissionId);
  assert.equal(await button(list, "下一页").isEnabled(), !!input.expected.more);
  await record.getByText(/desk-check.*user:directory:read/).waitFor();
  await shot(page, "manual-pending");
  await button(record, "停止尚未执行的申请").click();
  const stopped = await click(page, button(page, "确认停止"), "POST", ops + "/seal");
  assert.ok(stopped.operationId === pending.operationId);
  assert.equal(stopped.result, "NOT_EXECUTED");
  await list.getByText(/本次未执行/).first().waitFor();
  assert.equal(page.metrics.writes, 1);
  const reviewed = await click(page, button(list.locator(".grant-record").filter({ hasText: "本次未执行" }), "复查回执"),
    "GET", ops + "/result");
  assert.deepEqual(reviewed, stopped);
  await list.getByText("已复查，回执与原办理记录一致。", { exact: true }).waitFor();
  assert.equal(page.metrics.writes, 1);
  await shot(page, "manual-closed");
  await page.close();

  for (const [name, right, action] of [["IT", "user:reset-password", "重置密码"], ["人事", "user:disable", "停用"]]) {
    stage = name + " 检索与职责";
    const desk = await login(input[name]);
    assert.deepEqual(desk.rights.sort(), ["user:directory:read", right]);
    await enter(desk);
    const twins = await search(desk, "林舟", "", true);
    assert.deepEqual(twins.items.map(row => row.status), ["DISABLED", "NORMAL"]);
    assert.equal(twins.items[1].id, "9007199254740993");
    await button(target(desk, twins.items[1]), action).waitFor();
    const protectedPerson = await search(desk, "staff005");
    assert.equal(protectedPerson.items.length, 1);
    assert.equal(await button(target(desk, protectedPerson.items[0]), action).count(), 0);
    assert.deepEqual(desk.metrics, { directory: 3, detail: 0, legacy: 0, writes: 0 });
    await desk.close();
  }
  assert.equal(faults.length, 0);
  console.log("PASS 45 户，同号停止，IT 与人事同名、长编号和受保护目标");
} catch (error) {
  console.error("FAIL", stage, error.name);
  process.exitCode = 1;
} finally {
  await browser.close();
}
