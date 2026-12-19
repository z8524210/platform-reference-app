// 与 wp05_manual.py 的隔离样本配套。仅通过页面办理，保留 desk-check 的原有未决项。
import assert from "node:assert/strict";
import {
  browser, button, click, desk, dialog, enter, fault, faults, fit, hidden, input, login, matches,
  menu, phone, row, search, shot, stage, step, target
} from "./wp05-browser-base.mjs";

const previous = process.env.UX_PREVIOUS === "1";
const grants = "/api/admin/grants/v1";
const retained = ["user:directory:read", "user:reset-password"];
const full = "user:read";

function luminance(color) {
  assert.match(color, /^rgb\(\d+, \d+, \d+\)$/);
  const [r, g, b] = color.match(/\d+/g).map(Number).map(value => value / 255)
    .map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

async function contrast(control, state) {
  const colors = await control.evaluate((e, state) => {
    const style = getComputedStyle(e);
    const panel = getComputedStyle(e.closest(".grant-dialog"));
    return {
      active: e.matches(state), foreground: style.color, background: style.backgroundColor,
      outline: style.outlineColor, width: parseFloat(style.outlineWidth), offset: parseFloat(style.outlineOffset),
      outside: panel.backgroundColor
    };
  }, state);
  assert.ok(colors.active);
  assert.ok((luminance(colors.foreground) + 0.05) / (luminance(colors.background) + 0.05) >= 4.5);
  if (state === ":focus-visible") {
    assert.ok(colors.width >= 2 && colors.offset >= 1);
    assert.ok((luminance(colors.outside) + 0.05) / (luminance(colors.outline) + 0.05) >= 3);
  }
}

async function capture(p, win, title, name) {
  await shot(p, name);
  if (!previous) {
    await p.setViewportSize({ width: 320, height: 390 });
    await fit(win, title);
    const notice = win.locator(".withdrawal");
    await notice.focus();
    await notice.press("End");
    await p.waitForFunction(() => {
      const body = document.querySelector(".grant-dialog .el-dialog__body");
      return body && body.scrollTop + body.clientHeight >= body.scrollHeight - 1;
    });
    await p.keyboard.press("Tab");
    assert.ok(await button(win, "取消").evaluate(e => e === document.activeElement));
    await p.keyboard.press("Tab");
    await contrast(button(win, title), ":focus-visible");
  }
  await p.setViewportSize(phone);
  await fit(win, title);
  for (const control of [button(win, "取消"), button(win, title)]) {
    await control.click({ trial: true });
    const box = await control.boundingBox();
    assert.ok(box && box.x >= 0 && box.y >= 0 &&
      box.x + box.width <= phone.width && box.y + box.height <= phone.height);
  }
  if (!previous) {
    await button(win, title).hover();
    await contrast(button(win, title), ":hover");
  }
  await shot(p, name + "-mobile");
}

async function globalStatus(p) {
  step("F021 全局停用的作用范围、绑定与保护");
  await menu(p, "权限目录").click();
  await p.locator("#permission-keyword").fill("user:update");
  const item = row(p.locator('table[aria-label="全局权限设置"]'), "user:update");
  const id = await item.getAttribute("data-row");
  assert.match(id, /^[1-9]\d*$/);
  const toggle = item.locator('td[data-field="enabled"] .el-switch.is-checked:not(.is-disabled) .el-switch__core');
  const review = await click(p, toggle, "GET", grants + "/permissions/" + id + "/status/withdrawal");
  assert.equal(review.action, "DISABLE_PERMISSION");
  assert.equal(review.target.permissionId, id);
  assert.equal(review.kind, "NONE");
  const title = "确认停用权限";
  const win = dialog(p, title);
  await button(win, title).waitFor();
  await fit(win, "user:update", "所有角色（包括系统管理员）都将暂停", "原有绑定保留");
  const text = await win.innerText();
  if (previous) {
    assert.match(text, /其他授权来源仍可能生效/);
    assert.match(text, /请核对其他角色/);
  } else {
    assert.match(text, /账户保护不变.*重新启用后.*符合条件.*恢复生效/);
    assert.match(text, /所有角色都无法通过用户管理编辑账户资料/);
    assert.doesNotMatch(text, /其他授权|其他角色|其他来源|降低账户保护/);
  }
  await capture(p, win, title, "f021-global");
  await button(win, "取消").click();
  await hidden(win);
  await p.setViewportSize(desk);
  await toggle.waitFor();
  assert.equal(p.metrics.writes, 0);
}

async function unbindNotice(p, win, title) {
  const text = await win.innerText();
  assert.match(text, /所有成员/);
  if (previous) {
    assert.match(text, /旧列表/);
    assert.match(text, /其他授权来源仍可能生效/);
    assert.doesNotMatch(text, /保留密码重置/);
    for (const token of ["编辑", "其他角色"]) assert.ok(text.split(token).length - 1 >= 2);
  } else {
    await fit(win, "本角色不再提供全局账户完整资料（含联系方式）", "保留目录查询，仍可进入用户管理",
      "保留密码重置权限，仍须核对目标账户是否允许重置", "未从其他角色获得完整读取的成员将无法查看详情和编辑资料",
      "本角色仍有敏感配置", "只有解除最后一项敏感配置才可能降低账户保护");
    for (const token of ["编辑", "其他角色", "降低账户保护"]) assert.equal(text.split(token).length - 1, 1);
    assert.doesNotMatch(text, /旧列表|其他授权来源|尚未核实|it-reset（it-reset）/);
    assert.equal(await win.getByRole("list", { name: "解除影响" }).count(), 1);
  }
  await capture(p, win, title, "f024-unbind");
}

async function changedOrUnknown(p, entry, path, list, id) {
  const title = "确认解除权限";
  const before = p.metrics.writes;
  const role = list.slice(0, -"/permissions".length);
  const impact = list + "/" + id + "/removal-impact";
  const checks = [];
  function count(request) {
    const endpoint = new URL(request.url()).pathname;
    if ([role, list, impact].includes(endpoint)) checks.push([request.method(), endpoint]);
  }
  p.on("request", count);
  for (const changed of [false, true]) {
    step(changed ? "F024 筛选外绑定已变化，不沿用抽屉快照" : "F024 影响未核实，不补查也不阻断独立解除");
    checks.length = 0;
    if (changed) {
      await fault(p, "**" + list, rows => {
        const index = rows.findIndex(row => row.code === "user:reset-password");
        if (index >= 0) rows.splice(index, 1);
      });
    } else {
      await fault(p, "**" + impact, result => {
        Object.assign(result.accountImpact, { verified: false, codes: [], protectionMayDecrease: false });
      });
    }
    await click(p, button(entry, "解除"), "GET", path + "/withdrawal");
    const win = dialog(p, title);
    await button(win, title).waitFor();
    await fit(win, "尚未核实本次解除的影响", "请由有权人员核对成员的其他角色");
    assert.doesNotMatch(await win.innerText(), /保留目录查询|保留密码重置|仍有敏感配置|本次读取的配置/);
    assert.ok(await button(win, title).isEnabled());
    const expected = changed ? [role, list, impact] : [impact];
    assert.deepEqual(checks.sort(), expected.sort().map(url => ["GET", url]));
    await button(win, "取消").click();
    await hidden(win);
    assert.equal(p.metrics.writes, before);
  }
  p.off("request", count);
}

async function roleBinding(p) {
  const name = "it-reset";
  step("F024 核对 IT 岗的原始配置");
  const roles = await click(p, menu(p, "角色管理"), "GET", "/api/admin/roles");
  const role = roles.items.find(item => item.code === name);
  assert.ok(role?.enabled);
  const relation = "/roles/" + role.id + "/permissions";
  const list = "/api/admin" + relation;
  const initial = await click(p, button(row(p, name), "配置权限"), "GET", list);
  assert.deepEqual(initial.map(item => item.code).sort(), retained);
  const panel = dialog(p, name + " · 配置权限");
  // 特意让目录与重置不在当前筛选内，影响说明仍须按完整关系生成。
  await panel.locator("#permission-keyword").fill(full);
  const entry = panel.locator('.permission-row[data-code="' + full + '"]');
  const id = await entry.getAttribute("data-id");
  assert.match(id, /^[1-9]\d*$/);
  const path = grants + relation + "/" + id;
  for (const add of [true, false]) {
    if (!add && !previous) await changedOrUnknown(p, entry, path, list, id);
    step(add ? "F024 添加完整读取与敏感确认" : "F024 小屏解除完整读取和保留项复核");
    const before = p.metrics.writes;
    const review = await click(p, button(entry, add ? "添加" : "解除"), "GET", path + (add ? "/impact" : "/withdrawal"));
    assert.equal(review.protocol, "grant-v1");
    assert.equal(review.action, add ? "BIND_PERMISSION" : "UNBIND_PERMISSION");
    assert.equal(review.ready, true);
    assert.equal(review.kind, add ? "TEXT" : "NONE");
    assert.equal(review.target.roleId, role.id);
    assert.equal(review.target.permissionId, id);
    const title = add ? "确认添加权限" : previous ? "确认解绑权限" : "确认解除权限";
    const win = dialog(p, title);
    const save = button(win, title);
    await save.waitFor();
    await fit(win, name, full, "角色 ID " + role.id, "权限 ID " + id);
    if (add) {
      assert.equal(review.preview.accounts, 1);
      assert.equal(review.preview.effective, 1);
      assert.ok(await save.isDisabled());
      const field = win.locator("#risk-text");
      await field.fill("我已了解");
      assert.ok(await save.isDisabled());
      await field.fill("我已了解该风险");
    } else {
      await unbindNotice(p, win, title);
    }
    assert.equal(p.metrics.writes, before);
    const [registration, refresh, receipt] = await Promise.all([
      p.waitForResponse(r => matches(r, "POST", grants + "/operations")),
      p.waitForResponse(r => matches(r, "GET", list)),
      click(p, save, add ? "PUT" : "DELETE", path)
    ]);
    assert.equal(registration.status(), 200);
    assert.equal(receipt.state, "CLOSED");
    assert.equal(receipt.action, review.action);
    assert.deepEqual(receipt.target, review.target);
    assert.equal(receipt.result, "CHANGED");
    const refreshed = await refresh.json();
    assert.equal(refreshed.code, "0");
    assert.deepEqual(refreshed.data.map(item => item.code).sort(), add ? [...retained, full].sort() : retained);
    await hidden(win);
    await button(entry, add ? "解除" : "添加").waitFor();
    assert.equal(p.metrics.writes, before + 2);
  }
  await button(panel, "完成").click();
  await hidden(panel);
}

async function itAccess() {
  step("F024 IT 重新登录核实目录、重置资格及详情限制");
  const p = await login(input.IT ?? input.it);
  assert.deepEqual([...p.rights].sort(), retained);
  await enter(p);
  const twins = await search(p, "林舟", "", true);
  const person = target(p, twins.items.find(item => item.status === "NORMAL"));
  await button(person, "重置密码").waitFor();
  assert.equal(await button(person, "详情").count(), 0);
  const protectedAccount = await search(p, "staff005");
  assert.equal(protectedAccount.items.length, 1);
  assert.equal(await button(target(p, protectedAccount.items[0]), "重置密码").count(), 0);
  assert.equal(p.metrics.writes, 0);
  await p.close();
}

try {
  step("管理员登录");
  const page = await login(input["管理员"] ?? input.admin);
  await globalStatus(page);
  await roleBinding(page);
  assert.equal(page.metrics.writes, 4);
  await page.close();
  await itAccess();
  assert.deepEqual(faults, []);
  console.log("PASS", previous ? "旧版复现" : "新版核验", "F021 停用预览取消零写入，F024 添加及解除各一次，IT 重登录核实保留项");
} catch (error) {
  const lines = [...String(error.stack).matchAll(/(?:ux-r3-impact|wp05-browser-base)\.mjs:(\d+):/g)].map(match => match[1]);
  console.error("FAIL", stage, error.name, lines.join(","));
  process.exitCode = 1;
} finally {
  await browser.close();
}
