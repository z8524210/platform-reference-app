// 只使用 wp05_reliability_browser.py 建立的回环代理、独占库与合成身份。
// 不读取或保存请求头、凭据、持久存储、操作号。异常只记录阶段、类型和脚本行号。
import assert from "node:assert/strict";
import { performance } from "node:perf_hooks";
import {
  browser, faults, input, step, stage, login, enter, button, menu, dialog, row, target, search,
  phone, desk, shot, click, hidden, close, matches, fit
} from "./wp05-browser-base.mjs";

const G = "/api/admin/grants/v1";
const ops = G + "/operations";
const stopLabel = input.version === "s4" ? "停止本次申请" : "停止尚未执行的申请";
const name = "ops-office";
const { staff, role, codes } = input;
const D = "user:directory:read";
const R = "user:read";
const U = "user:update";
const relation = code => "/roles/" + role + "/permissions/" + codes[code];
const assignment = "/users/" + staff.id + "/roles/" + role;
const roleStatus = "/roles/" + role + "/status";
const permStatus = "/permissions/" + codes[U] + "/status";
const roleRow = p => row(p, name);
const entry = (panel, code) => panel.locator('.permission-row[data-code="' + code + '"]');
const title = "确认绑定权限";
const verdict = ["添加权限", "解除权限", "授予角色", "解除角色", "停用角色", "启用角色", "停用权限", "启用权限"];

async function admin() {
  const p = await login();
  p.calls = [];
  p.on("request", r => {
    const path = new URL(r.url()).pathname;
    if (path.startsWith("/api/admin/") && r.method() !== "GET") p.calls.push([r.method(), path]);
  });
  return p;
}

async function configure(p) {
  await menu(p, "角色管理").click();
  await button(roleRow(p), "配置权限").click();
  const panel = dialog(p, name + " · 配置权限");
  await panel.locator('.permission-list [aria-busy="false"], .permission-list[aria-busy="false"]').first().waitFor();
  return panel;
}

async function finishPanel(panel) {
  await button(panel, "完成").click();
  await hidden(panel);
}

// 每一个方向先确认点击对象和服务端事实，再核对风险输入及登记、执行次数。
async function review(p, control, resource, action, kind, text) {
  step(text + "核对");
  const expected = !action.startsWith("DISABLE") && !["UNBIND_PERMISSION", "REVOKE_ROLE"].includes(action);
  const path = G + resource + (expected ? "/impact" : "/withdrawal");
  let pressed = false;
  const summary = await click(p, async () => {
    await control.click();
    pressed = true;
  }, "GET", path).catch(async error => {
    console.error("FAIL", text, "已点击", pressed, "确认窗", await p.locator(".grant-dialog:visible").count(),
      "脚本异常", faults.length, "控件", await control.count());
    if (resource === permStatus) await shot(p, "switch-error");
    throw error;
  });
  assert.equal(summary.protocol, "grant-v1");
  assert.equal(summary.fingerprintVersion, "grant-account-v4");
  assert.equal(summary.action, action);
  assert.equal(summary.expected, expected);
  assert.equal(summary.kind, kind);
  assert.equal(summary.ready, true);
  if (!expected) assert.equal(summary.preview, null);
  const title = "确认" + text;
  const win = dialog(p, title);
  await win.waitFor();
  if (action === "DISABLE_PERMISSION") await win.getByText(/使用该权限的所有角色.*原有绑定保留/).waitFor();
  if (action === "ENABLE_PERMISSION") await win.getByText(/使用该权限的角色中.*原有绑定将恢复生效/).waitFor();
  const commit = button(win, title);
  await commit.waitFor();
  assert.ok(verdict.includes(text));
  const ids = resource.match(/\d+/g);
  assert.ok(ids.length >= 1 && ids.every(id => Object.values(summary.target).includes(id)));
  if (kind === "CHECK" || kind === "TEXT") assert.ok(await commit.isDisabled());
  if (kind === "CHECK") await win.locator("label.el-checkbox").click();
  if (kind === "TEXT") {
    assert.equal(summary.preview.accounts, 1);
    assert.equal(summary.preview.effective, 1);
    await win.locator("input").fill("我已了解");
    assert.ok(await commit.isDisabled());
    await win.locator("input").fill("我已了解该风险");
  }
  return { win, commit, action, resource, text };
}

async function submit(p, { win, commit, action, resource, text }) {
  step(text + "办理");
  const method = action === "REVOKE_ROLE" || action === "UNBIND_PERMISSION" ? "DELETE" : "PUT";
  const offset = p.calls.length;
  const [registered, result] = await Promise.all([
    p.waitForResponse(r => matches(r, "POST", ops)),
    click(p, commit, method, G + resource)
  ]);
  assert.equal(registered.status(), 200);
  assert.equal(result.protocol, "grant-v1");
  assert.equal(result.state, "CLOSED");
  assert.equal(result.action, action);
  assert.equal(result.result, resource.endsWith("/status") ? "SAVED" : "CHANGED");
  assert.deepEqual(p.calls.slice(offset), [["POST", ops], [method, G + resource]]);
  await hidden(win);
  console.log("PASS", text, "登记和业务发送各 1，终态", result.result);
}

async function staffAccess(expected) {
  const p = await login(staff, false);
  assert.deepEqual([...p.rights].sort(), expected);
  await p.close();
}

async function paired(p) {
  let panel = await configure(p);
  const first = await review(p, button(entry(panel, R), "添加"), relation(R), "BIND_PERMISSION", "NOTICE", "添加权限");
  await shot(p, "notice");
  await submit(p, first);
  await button(entry(panel, R), "解除").waitFor();
  await finishPanel(panel);
  await enter(p);
  const selected = await search(p, staff.username, "", true);
  assert.equal(selected.totalItems, 1);
  assert.equal(selected.items[0].id, staff.id);
  await button(target(p, staff), "角色").click();
  const assignments = dialog(p, "分配角色");
  const personal = await review(p, button(roleRow(assignments), "授予"), assignment, "ASSIGN_ROLE", "CHECK", "授予角色");
  await p.setViewportSize(phone);
  await fit(personal.win, staff.username, staff.id, name, role);
  await shot(p, "assign-mobile");
  await p.setViewportSize(desk);
  await submit(p, personal);
  await button(roleRow(assignments), "解除").waitFor();
  await close(assignments);
  await staffAccess([R]);

  panel = await configure(p);
  const change = await review(p, button(entry(panel, U), "添加"), relation(U), "BIND_PERMISSION", "TEXT", "添加权限");
  await change.win.locator("input").fill("");
  await shot(p, "affected");
  await change.win.locator("input").fill("我已了解该风险");
  await submit(p, change);
  await button(entry(panel, U), "解除").waitFor();
  await finishPanel(panel);
  await staffAccess([R, U]);
  await submit(p, await review(p, button(roleRow(p), "停用"), roleStatus, "DISABLE_ROLE", "NONE", "停用角色"));
  await staffAccess([]);
  await submit(p, await review(p, button(roleRow(p), "启用"), roleStatus, "ENABLE_ROLE", "CHECK", "启用角色"));
  await staffAccess([R, U]);

  await click(p, menu(p, "权限目录"), "GET", ops + "/history");
  await p.locator("#permission-keyword").fill(U);
  const enabled = p.locator('tr[data-row="' + codes[U] + '"] td[data-field="enabled"] .el-switch:not(.is-disabled) .el-switch__core');
  await enabled.waitFor();
  await submit(p, await review(p, enabled, permStatus, "DISABLE_PERMISSION", "NONE", "停用权限"));
  await staffAccess([R]);
  await submit(p, await review(p, enabled, permStatus, "ENABLE_PERMISSION", "CHECK", "启用权限"));
  await staffAccess([R, U]);

  panel = await configure(p);
  await submit(p, await review(p, button(entry(panel, U), "解除"), relation(U), "UNBIND_PERMISSION", "NONE", "解除权限"));
  await button(entry(panel, U), "添加").waitFor();
  await finishPanel(panel);
  await staffAccess([R]);
  await enter(p);
  await button(target(p, staff), "角色").click();
  await submit(p, await review(p, button(roleRow(assignments), "解除"), assignment, "REVOKE_ROLE", "NONE", "解除角色"));
  await button(roleRow(assignments), "授予").waitFor();
  await close(assignments);
  await staffAccess([]);
  assert.equal(p.calls.length, 18);
  console.log("PASS 八个方向、四类确认、键盘目录检索、移动核对与八次员工新登录实权");
}

async function limited(p) {
  step("无完整读取");
  assert.ok(!p.rights.includes(R));
  const data = await enter(p);
  assert.ok(data.items.every(item => item.protectedAccount === null));
  await target(p, staff).waitFor();
  for (const label of ["角色", "详情", "仓库授权"]) assert.equal(await button(target(p, staff), label).count(), 0);
  const panel = await configure(p);
  let extras = 0;
  p.on("request", r => { if (new URL(r.url()).pathname.endsWith("/removal-impact")) extras++; });
  const withdraw = await review(p, button(entry(panel, R), "解除"), relation(R), "UNBIND_PERMISSION", "NONE", "解除权限");
  await withdraw.win.getByText(/尚未核实对仓库查看/).first().waitFor();
  assert.equal(extras, 0);
  await shot(p, "limited-withdrawal");
  await submit(p, withdraw);
  await button(entry(panel, R), "添加").waitFor();
  console.log("PASS 保留目录，角色、详情及仓库入口隐藏，原职责可独立解绑");
}

async function ordinary(p, panel) {
  return review(p, button(entry(panel, D), "添加"), relation(D), "BIND_PERMISSION", "NONE", "添加权限");
}

// 仅手点开的窗口读取统计。路由恢复仍先走不带条件的原首读。
async function openRecords(p, panel) {
  const entry = button(panel, "我的授权办理");
  if (input.version !== "s4") return click(p, entry, "GET", ops + "/history");
  const page = await click(p, entry, "GET", ops + "/search");
  assert.equal(page.mode, "exact");
  assert.equal(page.page, "1");
  assert.equal(page.outOfRange, false);
  assert.equal(page.hasNext, false);
  assert.equal(page.total, String(page.items.length));
  assert.equal(page.totalPages, page.items.length ? "1" : "0");
  return page;
}

// 失效提示和本人处置入口必须能同时看清。父窗仍打开时先核底层位置，不代替后续真实按钮操作。
async function checkNotice(p, expected) {
  const notice = p.locator(".operation-notice");
  await notice.getByText(expected).first().waitFor();
  const entry = button(p.locator(".grant-summary"), "我的授权办理");
  for (const viewport of [desk, phone]) {
    await p.setViewportSize(viewport);
    const [alert, control] = await Promise.all([notice.boundingBox(), entry.boundingBox()]);
    assert.ok(alert && control);
    const gap = alert.y - control.y - control.height;
    console.log("办理入口与提示间距", viewport.width, gap);
    assert.ok(gap >= 0);
    assert.ok(alert.x >= 0 && alert.x + alert.width <= viewport.width + 1);
  }
  await p.setViewportSize(desk);
}

// 仅在隔离页面短时暂停准备步骤。既不获取请求内容，也不代浏览器发起办理。
async function leaveBeforeSend(p, panel, targetStep) {
  const { win, commit } = await ordinary(p, panel);
  step(targetStep === 1 ? "登记前离开" : "执行前离开");
  const arrived = Promise.withResolvers();
  const timeout = setTimeout(() => arrived.reject(new Error("准备步骤超时")), 10000);
  const release = Promise.withResolvers();
  let seen = 0;
  await p.route("**/api/auth/csrf", async route => {
    if (++seen === targetStep) {
      arrived.resolve();
      await release.promise;
    }
    await route.continue();
  }, { times: targetStep });
  try {
    await commit.click();
    await arrived.promise;
    await button(win, "关闭").click();
    await hidden(win);
    if (targetStep === 2) {
      step("登记成功后执行准备中，关子窗查历史只显示一笔且不可处置");
      const page = await openRecords(p, panel);
      assert.equal(page.items.filter(item => item.receipt.state !== "CLOSED").length, 1);
      const list = dialog(p, "我的授权办理");
      const active = list.locator(".grant-record.unresolved");
      await active.getByText(/正在办理，请勿重复提交/).waitFor();
      assert.equal(await active.count(), 1);
      assert.equal(await list.locator(".grant-clue").count(), 0);
      assert.ok(await button(active, "核对本次提交").isDisabled());
      assert.ok(await button(active, stopLabel).isDisabled());
      await button(list, "关闭").click();
      await hidden(list);
      console.log("PASS 执行准备期间同号唯一，查证和停止均不可重复发起");
    }
  } finally {
    clearTimeout(timeout);
    release.resolve();
  }
  await p.waitForLoadState("networkidle");
}

// 父抽屉会遮住底页。除了原来的间距断言，还要核对前景提示与入口。
async function checkPanel(p, panel, registered) {
  const warning = panel.locator("#permission-history-warning");
  const entry = button(panel, "我的授权办理");
  await warning.waitFor();
  assert.match(await warning.innerText(), registered ? /已登记，业务请求尚未发出/ : /登记请求尚未发出/);
  if (registered) assert.equal(await entry.getAttribute("aria-describedby"), await warning.getAttribute("id"));
  else assert.equal(await entry.count(), 0);
  for (const viewport of [desk, phone, { width: 320, height: 568 }]) {
    await p.setViewportSize(viewport);
    await warning.scrollIntoViewIfNeeded();
    for (const item of registered ? [entry, warning] : [warning]) {
      assert.ok(await item.evaluate(el => {
        const r = el.getBoundingClientRect();
        return r.left >= 0 && r.right <= innerWidth + 1 && r.top >= 0 && r.bottom <= innerHeight + 1 &&
          el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
      }));
    }
    if (viewport.width === 320) await shot(p, registered ? "child-registered" : "child-unissued");
  }
  await p.setViewportSize(desk);
}

async function cancel(p) {
  const panel = await configure(p);
  await leaveBeforeSend(p, panel, 1);
  assert.deepEqual(p.calls, []);
  await checkNotice(p, /登记请求尚未发出/);
  if (input.version === "s4") await checkPanel(p, panel, false);
  await leaveBeforeSend(p, panel, 2);
  assert.deepEqual(p.calls, [["POST", ops]]);
  await checkNotice(p, /已登记，业务请求尚未发出/);
  if (input.version === "s4") await checkPanel(p, panel, true);
  assert.ok(await button(entry(panel, D), "添加").isDisabled());
  await shot(p, "child-closed");
  await finishPanel(panel);
  await p.locator(".grant-summary").getByText(/1 项办理待核对/).waitFor();
  await p.reload();
  await p.locator(".grant-summary").getByText(/1 项办理待核对/).waitFor();
  const reopened = await configure(p);
  assert.ok(await button(entry(reopened, D), "添加").isDisabled());
  if (input.version === "s4") assert.equal(await reopened.locator("#permission-history-warning").count(), 0);
  assert.deepEqual(p.calls, [["POST", ops]]);
  console.log("PASS 按目标阻止冲突写，关父窗、整页刷新再进仍保留待核且未重发");
  console.log("PASS 登记准备期关子窗零登记，业务准备期关子窗只登记一次、业务零发送");
}

async function history(p) {
  await menu(p, "角色管理").click();
  await roleRow(p).first().waitFor();
  await p.waitForLoadState("networkidle");
  const values = await openRecords(p, p.locator(".grant-summary"));
  assert.ok(Array.isArray(values.items) && typeof values.hasNext === "boolean");
  console.log("WP05R 最近列表本人可查看条数", values.items.length);
  const history = p.locator(".grant-history");
  await history.waitFor();
  await p.waitForLoadState("networkidle");
  if (input.version === "s4") {
    await history.locator(".page-status").filter({ hasText: "共 " + values.total + " 条" }).waitFor();
    assert.equal(await history.locator(".grant-record").count(), values.items.length);
  }
  return history;
}

async function paused(p) {
  step("无权期间暂停");
  assert.ok(!p.rights.includes("role:permission:manage"));
  const list = await history(p);
  await shot(p, "paused");
  await list.getByText("本页没有可查看的办理记录。").waitFor();
  assert.equal(await list.locator(".grant-record").count(), 0);
  assert.equal(await button(list, stopLabel).count(), 0);
  assert.equal(await button(list, "尝试停止本次办理").count(), 0);
  assert.equal(p.calls.length, 0);
  console.log("PASS 原岗位权限中断后不展示该登记，不代办、不封存");
}

async function stop(p) {
  step("重登找回并停止");
  const list = await history(p);
  const record = list.locator(".grant-record").filter({ hasText: "已登记" });
  await record.first().waitFor();
  const pending = await click(p, button(record.first(), "核对本次提交"), "GET", ops + "/result");
  assert.equal(pending.state, "PENDING");
  await shot(p, "found-after-login");
  await button(record.first(), stopLabel).click();
  const stopped = await click(p, button(p, "确认停止"), "POST", ops + "/seal");
  assert.equal(stopped.result, "NOT_EXECUTED");
  await list.getByText(/本次未执行/).first().waitFor();
  assert.deepEqual(p.calls, [["POST", ops + "/seal"]]);
  console.log("PASS 原权恢复后重新登录，无号找回、本人查证、主动停止，零业务发送");
}

async function timeout(p) {
  const panel = await configure(p);
  const { commit } = await ordinary(p, panel);
  step("十秒超时");
  const start = performance.now();
  const failed = p.waitForEvent("requestfailed", {
    predicate: r => new URL(r.url()).pathname === G + relation(D) && r.method() === "PUT",
    timeout: 18000
  });
  await commit.click();
  await failed;
  const elapsed = performance.now() - start;
  assert.ok(elapsed >= 9900);
  await p.getByText(/待核对|尚未确认/).first().waitFor();
  assert.deepEqual(p.calls, [["POST", ops], ["PUT", G + relation(D)]]);
  console.log("PASS 页面实际超时，待核提示，业务仅发送一次，点击至超时毫秒", elapsed.toFixed(2));
}

async function reopen(p) {
  step("超时后重新进入");
  const list = await history(p);
  const changed = list.locator(".grant-record").filter({ hasText: "本次已添加权限" });
  await changed.first().waitFor();
  const receipt = await click(p, button(changed.first(), "复查回执"), "GET", ops + "/result");
  assert.equal(receipt.state, "CLOSED");
  assert.equal(receipt.result, "CHANGED");
  assert.equal(receipt.action, "BIND_PERMISSION");
  assert.equal(receipt.target.roleId, role);
  assert.equal(receipt.target.permissionId, codes[D]);
  await changed.first().getByText("已复查，回执与原办理记录一致。").waitFor();
  assert.equal(await list.locator(".history-result").count(), 0);
  assert.equal(await button(changed.first(), "核对本次提交").count(), 0);
  await p.setViewportSize(phone);
  await fit(changed.first(), "添加权限", "角色", role);
  await shot(p, "closed-mobile");
  assert.equal(p.calls.length, 0);
  console.log("PASS 关闭浏览器后原业务提交成功，重登查证本次已绑定，未重发");
}

async function oldPage(p) {
  step("旧页面连接新服务");
  const panel = await configure(p);
  const path = "/api/admin" + relation(D);
  const old = await click(p, button(entry(panel, D), "添加"), "GET", path + "/impact");
  assert.equal(old.kind, "NONE");
  const response = await click(p, button(dialog(p, title), title), "PUT", path, 409);
  assert.equal((await response.json()).code, "REFERENCE_GRANT_PROTOCOL_REQUIRED");
  await p.waitForLoadState("networkidle");
  assert.deepEqual(p.calls, [["PUT", path]]);
  await shot(p, "cached-page");
  console.log("PASS 原 WP05 预览可读，旧写明确拒绝，页面未自动转交新版");
}

async function oldService(p) {
  step("新页面连接旧服务");
  await menu(p, "角色管理").click();
  await p.locator(".grant-summary").getByText(/配套升级/).first().waitFor();
  await button(roleRow(p), "配置权限").click();
  const panel = dialog(p, name + " · 配置权限");
  await entry(panel, D).waitFor();
  const add = button(entry(panel, D), "添加");
  assert.ok(!await add.count() || await add.isDisabled());
  await shot(p, "previous-service");
  assert.equal(p.calls.length, 0);
}

try {
  console.log("Chromium", browser.version());
  const p = await admin();
  await ({ paired, limited, cancel, paused, stop, timeout, reopen, "old-page": oldPage, "old-service": oldService })[input.scene](p);
  assert.deepEqual(faults, []);
} catch (error) {
  const lines = [...String(error.stack).matchAll(/wp05-(?:reliability|browser-base)\.mjs:(\d+):/g)].map(match => match[1]);
  console.error("FAIL", stage, error.name, lines.join(","));
  process.exitCode = 1;
} finally {
  await browser.close();
}
