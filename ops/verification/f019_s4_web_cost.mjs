// 仅由 f019_s4_web_cost.py 调用。固定 12 个方向和复原顺序，日志只输出经过约束的动作和时间。
import assert from "node:assert/strict";
import { performance } from "node:perf_hooks";
import {
  browser, faults, input, login, enter, button, menu, dialog, row, target, search,
  shot, click, hidden, close, matches
} from "../../web/tests/wp05-browser-base.mjs";

const base = "/api/admin/grants/v1";
const ops = base + "/operations";
const { role, staff, codes, size, steps } = input;
const name = "wp05-scan";
const D = "user:directory:read", R = "user:read", U = "user:update";
const now = () => performance.now();
const ms = value => Number(value.toFixed(2));
const log = sample => console.log(JSON.stringify(sample));
const relation = code => "/roles/" + role + "/permissions/" + codes[code];
const assignment = "/users/" + staff.id + "/roles/" + role;
const roleStatus = "/roles/" + role + "/status";
const permStatus = "/permissions/" + codes[U] + "/status";
const add = (code, kind) => ["permissions", "BIND_PERMISSION", kind, "添加权限", relation(code), code];
const del = code => ["permissions", "UNBIND_PERMISSION", "NONE", "解除权限", relation(code), code];
const paths = {
  D: add(D, "NONE"), "D-remove": del(D), R: add(R, "TEXT"), "R-remove": del(R),
  "role-off": ["role", "DISABLE_ROLE", "NONE", "停用角色", roleStatus],
  restore: ["role", "ENABLE_ROLE", "CHECK", "启用角色", roleStatus],
  assign: ["staff", "ASSIGN_ROLE", "CHECK", "授予角色", assignment],
  revoke: ["staff", "REVOKE_ROLE", "NONE", "解除角色", assignment],
  U: add(U, "TEXT"), "U-remove": del(U),
  "perm-off": ["catalog", "DISABLE_PERMISSION", "NONE", "停用权限", permStatus],
  "perm-on": ["catalog", "ENABLE_PERMISSION", "CHECK", "启用权限", permStatus]
};

async function available(control) {
  await control.waitFor();
  const until = now() + 10000;
  while (!(await control.isEnabled())) {
    assert.ok(now() < until);
    await control.page().waitForTimeout(20);
  }
}

// 切换岗位界面和搜索不混入授权预览。保留同一登录、同一操作窗口内的连续办理。
function visits(p) {
  let section, panel;
  return async next => {
    if (section === next) return panel;
    if (section === "permissions") {
      await button(panel, "完成").click();
      await hidden(panel);
      section = "role";
    } else if (section === "staff") await close(panel);
    panel = undefined;
    if (next === "role" || next === "permissions") {
      if (section !== "role") await menu(p, "角色管理").click();
      if (next === "permissions") {
        await button(row(p, name), "配置权限").click();
        panel = dialog(p, name + " · 配置权限");
        await panel.locator('.permission-list [aria-busy="false"],.permission-list[aria-busy="false"]').first().waitFor();
      }
    } else if (next === "staff") {
      await enter(p);
      const chosen = await search(p, staff.username, "", true);
      assert.equal(chosen.totalItems, 1);
      assert.equal(chosen.items[0].id, staff.id);
      await button(target(p, staff), "角色").click();
      panel = dialog(p, "分配角色");
    } else if (next === "catalog") {
      await click(p, menu(p, "权限目录"), "GET", ops + "/history");
      await p.locator("#permission-keyword").fill(U);
    }
    section = next;
    return panel;
  };
}

function pair(p, panel, section, code, expected) {
  if (section === "catalog") {
    const selector = 'tr[data-row="' + codes[U] + '"] td[data-field="enabled"] .el-switch:not(.is-disabled)';
    const toggle = p.locator(selector + " .el-switch__core");
    return [toggle, toggle, p.locator(selector + (expected ? ".is-checked" : ":not(.is-checked)"))];
  }
  const line = code ? panel.locator('.permission-row[data-code="' + code + '"]') : row(panel ?? p, name);
  const enable = code ? "添加" : panel ? "授予" : "启用";
  const disable = code || panel ? "解除" : "停用";
  return [button(line, expected ? enable : disable), button(line, expected ? disable : enable)];
}

async function review(p, control, action, resource, kind, text, expected) {
  const summary = await click(p, control, "GET", base + resource + (expected ? "/impact" : "/withdrawal"));
  assert.equal(summary.protocol, "grant-v1");
  assert.equal(summary.fingerprintVersion, "grant-account-v4");
  assert.equal(summary.action, action);
  assert.equal(summary.expected, expected);
  assert.equal(summary.kind, kind);
  assert.equal(summary.ready, true);
  if (!expected) assert.equal(summary.preview, null);
  const ids = resource.match(/\d+/g);
  assert.ok(ids.length && ids.every(id => Object.values(summary.target).includes(id)));
  const title = "确认" + text;
  const win = dialog(p, title), commit = button(win, title);
  await win.waitFor();
  if (action === "DISABLE_PERMISSION") await win.getByText(/使用该权限的所有角色.*原有绑定保留/).waitFor();
  if (action === "ENABLE_PERMISSION") await win.getByText(/使用该权限的角色中.*原有绑定将恢复生效/).waitFor();
  await commit.waitFor();
  const readable = now();
  if (kind === "TEXT" || action === "ENABLE_ROLE") {
    assert.equal(summary.preview.accounts, size / 10);
    assert.equal(summary.preview.effective, size * 9 / 100);
  }
  if (kind !== "NONE") assert.ok(await commit.isDisabled());
  if (kind === "CHECK") await win.locator("label.el-checkbox").click();
  if (kind === "TEXT") await win.locator("input").fill("我已了解该风险");
  await available(commit);
  return { win, commit, readable };
}

// 正常成功由当前操作窗口交付结果。顶栏仅在待核或迟到时保留反馈。
// 在计时前取本次目标及已有提示，连续切换状态时不把上一条成功消息当成新回执。
async function outcome(p, panel, section, code, expected) {
  if (section === "permissions") {
    const title = await panel.locator('.permission-row[data-code="' + code + '"] .entry > strong').innerText();
    assert.ok(title.trim());
    const text = expected ? `已为「${name}」添加「${title}」。` : `已从「${name}」解除「${title}」。`;
    return panel.locator("p.outcome[role=status]").and(p.getByText(text, { exact: true }));
  }
  if (section === "staff") {
    const text = expected ? `已授予「${name}」。` : `已解除「${name}」的分配。`;
    return panel.locator("p.result[role=status]").and(p.getByText(text, { exact: true }));
  }
  const prior = await p.locator(".el-message--success").evaluateAll(nodes => nodes.map(node => node.id));
  assert.ok(prior.every(id => /^message_\d+$/.test(id)));
  const fresh = ".el-message--success" + prior.map(id => `:not(#${id})`).join("");
  return p.locator(fresh).getByText("本次状态已保存", { exact: true });
}

let current;
async function runOne(p, visit, spec) {
  const [section, action, kind, text, resource, code] = paths[spec.id];
  current = { ...spec, size, action, kind, start: ms(now()) };
  const panel = await visit(section);
  const expected = !/^(?:UNBIND|REVOKE|DISABLE)/.test(action);
  const method = /^(?:UNBIND|REVOKE)/.test(action) ? "DELETE" : "PUT";
  const [control, next, switched] = pair(p, panel, section, code, expected);
  await available(control);
  const feedback = await outcome(p, panel, section, code, expected);
  const events = {};
  const stamp = (req, suffix) => {
    const path = new URL(req.url()).pathname;
    if (req.method() === "POST" && path === ops) events["register" + suffix] = now();
    if (req.method() === method && path === base + resource) events["write" + suffix] = now();
  };
  const request = req => stamp(req, "Start"), response = r => stamp(r.request(), "End");
  p.on("request", request);
  p.on("response", response);
  try {
    const start = now();
    current.start = ms(start);
    const { win, commit, readable } = await review(p, control, action, resource, kind, text, expected);
    const offset = p.calls.length;
    const confirm = now();
    const refresh = p.waitForResponse(r => matches(r, "GET", "/api/auth/access-context"))
      .then(response => response.status(), () => 0);
    const [registration, result] = await Promise.all([
      p.waitForResponse(r => matches(r, "POST", ops)),
      click(p, commit, method, base + resource)
    ]);
    assert.equal(registration.status(), 200);
    const original = (await registration.json()).data;
    assert.equal(original.created, true);
    assert.equal(original.receipt.state, "PENDING");
    assert.ok(original.receipt.operationId && original.receipt.operationId === result.operationId);
    assert.equal(result.protocol, "grant-v1");
    assert.equal(result.state, "CLOSED");
    assert.equal(result.action, action);
    assert.equal(result.result, resource.endsWith("/status") ? "SAVED" : "CHANGED");
    assert.deepEqual(p.calls.slice(offset), [["POST", ops], [method, base + resource]]);
    await hidden(win);
    await feedback.waitFor({ state: "visible" });
    const shown = now();
    assert.equal(await refresh, 200);
    await available(next);
    if (switched) await switched.waitFor();
    const live = now();
    log({ ...current, preview: ms(confirm - start), input: ms(confirm - readable), prepare: ms(events.registerStart - confirm),
      register: ms(events.registerEnd - events.registerStart), write: ms(events.writeEnd - events.writeStart),
      confirm: ms(shown - confirm), refresh: ms(live - shown), usable: ms(live - confirm), end: ms(live), status: "ok" });
    current = undefined;
  } finally {
    p.off("request", request);
    p.off("response", response);
  }
}

try {
  assert.ok([1000, 10000].includes(size) && steps.length > 0);
  const p = await login();
  p.setDefaultTimeout(15500);
  p.calls = [];
  p.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/api/admin/") && request.method() !== "GET") p.calls.push([request.method(), path]);
  });
  const visit = visits(p);
  for (const [index, spec] of steps.entries()) {
    await runOne(p, visit, spec);
    if (spec.phase === "cold" && steps[index + 1]?.phase !== "cold") await shot(p, "first-round");
  }
  assert.equal(p.calls.length, steps.length * 2);
  await visit(null);
  assert.deepEqual(faults, []);
  await p.close();
} catch (error) {
  if (current) log({ ...current, elapsed: ms(now() - current.start), status: "failed",
    line: Number(error.stack?.match(/f019_s4_web_cost\.mjs:(\d+):/)?.[1] ?? 0) });
  process.exitCode = 1;
} finally {
  await browser.close();
}
