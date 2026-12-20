// 仅供 wp05_manual.prepare 的独占合成库。三岗凭据来自私有管道，员工新口令只在内存中使用。
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import {
  both, browser, button, click, complete, desk, dir, enter, faults, fit, hidden, input,
  login, matches, phone, row, search, shot, stage, step, submit, target, users
} from "./wp05-browser-base.mjs";

const previous = process.env.UX_PREVIOUS === "1";
const reset = "user:reset-password";
const worker = "staff006";

async function one(p, username, id = "") {
  const result = await search(p, id ? "" : username, id);
  assert.equal(result.totalItems, 1);
  const [person] = result.items;
  assert.equal(person.username, username);
  if (id) assert.equal(person.id, id);
  await fit(target(p, person), username, person.id);
  return person;
}

async function scope() {
  step("F020 管理员打开原始范围");
  const p = await login(input["管理员"]);
  const list = await enter(p);
  assert.equal(list.totalItems, 45);
  const person = await one(p, worker);
  const path = users + "/" + person.id + "/warehouse-scope";
  // 通用写入计数不含预览，另记本窗口的全部范围请求。
  const methods = [];
  p.on("request", r => {
    if (/\/warehouse-scope(?:\/impact)?$/.test(new URL(r.url()).pathname)) methods.push(r.method());
  });
  const initial = await click(p, button(target(p, person), "仓库授权"), "GET", path);
  assert.equal(initial.subjectId, person.id);
  for (const range of [initial.read, initial.write]) assert.deepEqual(range, { mode: "NONE", warehouseIds: [] });
  const panel = await both(p, "仓库授权", [person.id, person.username, "仓库查看范围"]);
  const review = button(panel, "核对变更");
  const restore = button(panel, "恢复原授权");
  const open = button(target(p, person), "仓库授权");
  const mode = panel.locator(".modes .el-radio-group").first();
  assert.equal(await review.isEnabled(), previous);
  if (!previous) assert.equal(await button(panel, "重新读取当前授权").count(), 0);
  await shot(p, "f020-unchanged");

  step("F020 指定两仓、切换全部、改回原值");
  await mode.getByText("指定仓库", { exact: true }).click();
  assert.ok(await review.isDisabled());
  for (const code of ["EAST", "WEST"]) await row(panel, code).locator("label.el-checkbox").first().click();
  assert.ok(await review.isEnabled());
  if (!previous) {
    assert.ok(await restore.isEnabled());
    await p.setViewportSize(phone);
    assert.ok((await restore.boundingBox()).height >= 40);
    await p.setViewportSize(desk);
  }
  await mode.getByText("全部仓库", { exact: true }).click();
  assert.ok(await review.isEnabled());
  await mode.getByText("不分配", { exact: true }).click();
  assert.equal(await review.isEnabled(), previous);
  assert.deepEqual(methods, ["GET"]);
  await p.setViewportSize(phone);
  await shot(p, "f020-reverted-mobile");
  await fit(panel, person.username, person.id, "核对变更");

  step("F020 核对未变配置并重读");
  if (previous) {
    const impact = await click(p, review, "POST", path + "/impact");
    assert.equal(impact.changed, false);
    await panel.getByText("当前配置未发生变化", { exact: true }).waitFor();
    assert.deepEqual(await panel.locator(".receipt dd").allTextContents(), ["未分配", "未分配"]);
  } else {
    assert.ok(await review.isDisabled());
    assert.equal(await restore.count(), 0);
    assert.equal(await review.getAttribute("aria-describedby"), "scope-unchanged");
    await panel.getByText(/范围未变。修改查看或维护范围后可核对变更/).waitFor();
  }
  assert.equal(await button(panel, "确认保存").count(), 0);
  if (!previous) {
    await button(panel, "取消").click();
    await hidden(panel);
  }
  const actual = await click(p, previous ? button(panel, "查看当前授权") : open, "GET", path);
  assert.deepEqual(actual, initial);
  if (previous) await panel.getByText("当前配置符合预期。").waitFor();
  else {
    await hidden(panel.locator(".account .is-loading"));
    assert.ok(await review.isDisabled());
    assert.equal(await restore.count(), 0);
  }
  await button(panel, previous ? "完成" : "取消").click();
  await hidden(panel);
  await complete(p);
  assert.deepEqual(methods, previous ? ["GET", "POST", "GET"] : ["GET", "GET"]);
  assert.equal(p.metrics.writes, 0);
  await p.close();
  console.log("PASS F020 范围请求", methods.join(" → "), "保存 0");
}

async function invalidId(p) {
  step("F027 两项同时无效，首错先定位用户名");
  const before = p.metrics.directory;
  const name = p.locator("#user-keyword");
  const id = p.locator("#user-id");
  const message = p.locator("#query-error");
  const query = button(p, "查询");
  await name.fill("名".repeat(65));
  await id.fill("012345");
  await query.click();
  await p.locator("#user-keyword:focus").waitFor();
  assert.equal(await name.getAttribute("aria-invalid"), "true");
  assert.equal(await name.getAttribute("aria-describedby"), "query-error");
  assert.notEqual(await id.getAttribute("aria-invalid"), "true");
  assert.match(await message.innerText(), /用户名或昵称最多 64 个字符/);
  await name.fill("");
  await hidden(message);

  step("F027 无效编号不查目录，按字段标错并聚焦");
  const hint = previous ? "账户 ID 须为不带前导零的正整数，最大为 9223372036854775807。"
    : "请输入有效的账户 ID，例如 123。";
  for (const value of ["012345", "abc", "-2", "0", "9223372036854775808"]) {
    await id.fill(value);
    await query.click();
    await p.locator("#user-id:focus").waitFor();
    assert.equal(await message.innerText(), hint);
    assert.equal(await id.getAttribute("aria-invalid"), "true");
    assert.equal(await id.getAttribute("aria-describedby"), "query-error");
    assert.notEqual(await name.getAttribute("aria-invalid"), "true");
    assert.equal(p.metrics.directory, before);
    if (value === "012345") await shot(p, "f027-invalid");
  }
  if (!previous) {
    await name.fill("别名");
    assert.equal(await message.innerText(), hint);
    assert.equal(await id.getAttribute("aria-invalid"), "true");
    await name.fill("");
    assert.equal(p.metrics.directory, before);
  }
  step("F027 改正后直接按回车查长编号");
  await id.fill("9007199254740993");
  await hidden(message);
  assert.notEqual(await id.getAttribute("aria-invalid"), "true");
  assert.equal(await id.getAttribute("aria-describedby"), "query-state");
  const corrected = await submit(p, () => id.press("Enter"));
  assert.equal(p.metrics.directory, before + 1);
  assert.deepEqual(corrected.items.map(x => [x.username, x.id]), [["night_043", "9007199254740993"]]);
  await shot(p, "f027-corrected");
  console.log("PASS F027 多字段首错，5 种非法编号均零发送，改正后一次命中长编号");
}

async function restricted(p, username, id) {
  const person = await one(p, username, id);
  assert.equal(person.protectedAccount, null);
  assert.ok(!person.actions.includes(reset));
  const record = target(p, person);
  assert.doesNotMatch(await record.innerText(), /受保护|保护来源|敏感/);
  for (const label of ["重置密码", "详情", "编辑资料", "角色", "仓库授权"]) {
    assert.equal(await button(record, label).count(), 0);
  }
}

async function guidance(p) {
  step("F023 IT 本人、系统账户与受限员工");
  await restricted(p, input.IT.username);
  await restricted(p, input["管理员"].username, "12344");
  await restricted(p, "staff005");
  const before = p.metrics.directory;
  const guide = button(p, "办理与转办说明");
  if (!previous) assert.ok((await guide.boundingBox()).height >= 36);
  await guide.click();
  const panel = await both(p, "办理与转办说明", ["不得共享账户", "系统管理员"]);
  const copy = await panel.innerText();
  assert.doesNotMatch(copy, /受保护|保护来源|敏感/);
  if (previous) assert.match(copy, /密码重置请联系 IT/);
  else {
    assert.match(copy, /个人中心.*系统账户只能由本人改密/);
    assert.match(copy, /IT 运维.*其他账户.*工单.*用户名.*账户 ID.*原有会话失效.*停用状态不变/);
    assert.match(copy, /没有重置入口.*工单.*账户 ID.*未办理结果.*系统管理员独立核对.*反馈/);
    assert.match(copy, /结果不明.*勿重复提交/);
    assert.match(copy, /管理员无法办理或功能停用时.*暂停并联系负责人/);
    assert.match(copy, /登记接手人和处理结果.*恢复后复核目标、权限和既有结果.*仅办理尚未完成/);
  }
  await shot(p, "f023-handoff");
  await p.setViewportSize({ width: 320, height: 720 });
  await shot(p, "f023-handoff-mobile");
  await fit(panel, "办理与转办说明", "不得共享账户");
  if (!previous) {
    const body = panel.locator(".handoff");
    await fit(body, "受限转办", "值守中断");
    await body.focus();
    await body.press("End");
    await body.locator("dd").last().scrollIntoViewIfNeeded();
    assert.ok(await button(panel, "知道了").evaluate(b => b.getBoundingClientRect().bottom <= innerHeight));
  }
  await button(panel, "知道了").click();
  await hidden(panel);
  await p.setViewportSize(desk);
  assert.equal(p.metrics.directory, before);
  assert.equal(p.metrics.writes, 0);
}

async function replacePassword(p, person) {
  const password = randomBytes(24).toString("hex");
  await button(target(p, person), "重置密码").click();
  const form = await both(p, "重置密码", [person.username, person.id]);
  await form.locator("#admin-password").fill(password);
  await Promise.all([
    p.waitForResponse(r => matches(r, "GET", dir) && r.status() === 200),
    click(p, button(form, "确认重置密码"), "POST", users + "/" + person.id + "/reset-password", 204)
  ]);
  await hidden(form);
  await complete(p);
  await p.locator(".admin-page .el-alert").filter({ hasText: /密码已重置，原有会话已失效/ }).waitFor();
  await fit(target(p, person), person.id, person.username, "正常");
  return { username: person.username, password };
}

async function ordinaryEmployee(p) {
  // 夹具不外传普通员工初始密码。由 IT 首次重置建立员工页面，再次重置核对原页面失效。
  step("F023 普通员工首次重置与登录");
  const person = await one(p, worker);
  assert.ok(person.actions.includes(reset));
  const current = await login(await replacePassword(p, person), false);
  await current.locator(".workbench .account").getByText(person.id, { exact: true }).waitFor();
  step("F023 再次重置，原页面刷新后要求重新登录");
  const replacement = await replacePassword(p, person);
  await click(current, () => current.reload(), "POST", "/api/auth/refresh", 401);
  await current.locator("#login-username").waitFor();
  assert.equal(await current.locator(".identity,.workbench").count(), 0);
  await current.close();
  const fresh = await login(replacement, false);
  await fresh.locator(".workbench .account").getByText(person.id, { exact: true }).waitFor();
  await fresh.close();
  assert.equal(p.metrics.writes, 2);
  assert.equal(p.metrics.detail + p.metrics.legacy, 0);
  console.log("PASS F023 IT 受限三类无入口，转办说明，普通员工重置两次，原页面刷新 401，新密码登录，完整资料读取 0");
}

try {
  await scope();
  step("IT 仅目录与重置");
  const it = await login(input.IT);
  assert.deepEqual([...it.rights].sort(), ["user:directory:read", reset]);
  await enter(it);
  await invalidId(it);
  await guidance(it);
  await ordinaryEmployee(it);
  await it.close();
  step("F023 人事可停用普通员工但不可重置");
  const hr = await login(input["人事"]);
  assert.deepEqual([...hr.rights].sort(), ["user:directory:read", "user:disable"]);
  await enter(hr);
  const person = await one(hr, worker);
  await button(target(hr, person), "停用").waitFor();
  assert.equal(await button(target(hr, person), "重置密码").count(), 0);
  assert.ok(!person.actions.includes(reset));
  assert.equal(hr.metrics.writes + hr.metrics.detail + hr.metrics.legacy, 0);
  await hr.close();
  assert.deepEqual(faults, []);
  console.log("PASS F023 人事无重置入口，写入 0，页面异常 0");
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/(ux-r3-forms|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, lines.join(", "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
