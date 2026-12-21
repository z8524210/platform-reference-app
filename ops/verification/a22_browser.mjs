// A22 在实际页面暂停第一个或第二个准备请求。只在独立对照中拦截两次空探针。
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { writeFile } from "node:fs/promises";
import { Socket } from "node:net";
import path from "node:path";
const boot = performance.now();
const {
  browser, input, login, step, stage, faults, enter, search, target, button, menu,
  dialog, row, hidden, click, matches, shot
} = await import("../../web/tests/wp05-browser-base.mjs");

const channel = new Socket({ fd: Number(process.env.F019_SIGNAL), readable: true, writable: true });
const personal = input.case === "A22-01";
const registered = input.case === "A22-03";
const base = "/api/admin/grants/v1";
const ops = base + "/operations";
const resource = base + (personal ? "/users/" + input.staff.id + "/roles/" + input.role
  : "/roles/" + input.role + "/permissions/" + input.permission);
const observation = { registration: 0, business: 0, other: 0, samePending: false,
  browserMs: Math.round(performance.now() - boot) };
const entry = panel => panel.locator('.permission-row[data-code="user:directory:read"]');

async function observe(p) {
  step("同路径观察器对照");
  const counts = [0, 0];
  p.on("request", request => {
    const key = request.method() + " " + new URL(request.url()).pathname;
    if (request.method() === "GET" || !new URL(request.url()).pathname.startsWith("/api/admin/")) return;
    const i = ["POST " + ops, "PUT " + resource].indexOf(key);
    if (!observation.begin && i >= 0) counts[i]++;
    else observation[["registration", "business"][i] ?? "other"]++;
  });
  // 不送达服务，禁用凭据，无业务数据。使用相同监听器并在实际确认前撤销路由。
  for (const [method, url] of [["POST", ops], ["PUT", resource]]) {
    await p.route("**" + url, route => route.fulfill({ status: 204 }), { times: 1 });
    const status = await p.evaluate(async ([url, method]) =>
      (await fetch(url, { method, credentials: "omit" })).status, [url, method]);
    assert.equal(status, 204);
  }
  assert.deepEqual(counts, [1, 1]);
  observation.control = counts;
  observation.begin = input.case;
}

async function configure(p) {
  await menu(p, "角色管理").click();
  await button(row(p, input.name), "配置权限").click();
  const panel = dialog(p, input.name + " · 配置权限");
  await entry(panel).waitFor();
  return panel;
}

async function changeRights(p, panel, restored) {
  channel.write("?");
  const [reply] = await once(channel, "data");
  assert.equal(reply.toString(), "!");
  const ctx = await click(p, await panel.isVisible()
    ? () => p.evaluate(() => document.dispatchEvent(new Event("visibilitychange")))
    : button(p, "刷新"),
    "GET", "/api/auth/access-context");
  assert.equal(ctx.permissions.includes("role:read"), restored);
  assert.ok(ctx.permissions.includes("user:role:manage"));
}

async function run(p) {
  step("定位对象");
  let panel, control;
  if (personal) {
    await enter(p);
    const people = await search(p, input.staff.username);
    assert.equal(people.totalItems, 1);
    assert.equal(people.items[0].id, input.staff.id);
    await button(target(p, input.staff), "角色").click();
    panel = dialog(p, "分配角色");
    control = button(row(panel, input.name), "授予");
  } else {
    panel = await configure(p);
    control = button(entry(panel), "添加");
  }
  step("核对预览");
  const review = await click(p, control, "GET", resource + "/impact");
  assert.equal(review.action, personal ? "ASSIGN_ROLE" : "BIND_PERMISSION");
  assert.equal(review.kind, personal ? "CHECK" : "NONE");
  assert.ok(review.ready && review.expected);
  const title = personal ? "确认授予角色" : "确认添加权限";
  const win = dialog(p, title);
  const commit = button(win, title);
  if (personal) {
    assert.ok(await commit.isDisabled());
    await win.locator("label.el-checkbox").click();
  }
  step("等待发送边界");
  const hold = Promise.withResolvers();
  const arrived = Promise.withResolvers();
  const limit = registered ? 2 : 1;
  let seen = 0;
  await p.route(url => url.pathname === "/api/auth/csrf", async route => {
    if (++seen === limit) {
      arrived.resolve();
      await hold.promise;
    }
    await route.continue();
  });
  // 若准备事件缺失，记录违规发送并阻止它进入服务。
  await p.route(url => url.pathname === ops || url.pathname === resource, route => {
    const r = route.request();
    if (r.method() === "GET" || (registered && seen === 1 && r.method() === "POST"
        && new URL(r.url()).pathname === ops && observation.registration === 1)) return route.continue();
    observation.unexpected = true;
    return route.abort();
  });
  await observe(p);
  step("等待发送边界");
  const timer = setTimeout(() => arrived.reject(new Error("未到达受控点")), 12000);
  let operation;
  try {
    await commit.click();
    await arrived.promise;
    clearTimeout(timer);
    observation.pausedAt = seen;
    assert.equal(observation.registration, Number(registered));
    assert.equal(observation.business, 0);
    if (personal) {
      step("失权及原身份恢复");
      await changeRights(p, panel, false);
      await hidden(win);
      await hidden(control);
      await changeRights(p, panel, true);
    } else {
      step("关窗及冻结期核对");
      await button(win, "关闭").click();
      await hidden(win);
      if (registered) {
        const list = await click(p, button(panel, "我的授权办理"), "GET", ops + "/search");
        assert.equal(list.items.length, 1);
        const receipt = list.items[0].receipt;
        assert.equal(receipt.state, "PENDING");
        assert.deepEqual(receipt.target, review.target);
        operation = receipt.operationId;
        assert.match(operation, /^[a-f0-9]{32}$/);
        const records = dialog(p, "我的授权办理");
        const active = records.locator(".grant-record.unresolved");
        assert.equal(await active.count(), 1);
        await active.getByText(/正在办理，请勿重复提交/).waitFor();
        assert.ok(await button(active, "核对本次提交").isDisabled());
        assert.ok(await button(active, "停止本次申请").isDisabled());
        await button(records, "关闭").click();
        await hidden(records);
      }
    }
  } finally {
    clearTimeout(timer);
    hold.resolve();
  }
  step("作废提示");
  await p.waitForLoadState("networkidle");
  await hidden(win);
  const message = registered ? /已登记，业务请求尚未发出/ : /登记请求尚未发出/;
  if (personal) {
    await p.locator(".el-alert").filter({ hasText: /尚未发出/ }).first().waitFor();
    await hidden(win);
    observation.notice = "尚未发出";
  } else {
    const warning = panel.locator("#permission-history-warning");
    await warning.waitFor();
    assert.match(await warning.innerText(), message);
    assert.match(await p.locator(".operation-notice").innerText(), message);
    observation.notice = message.source;
    if (registered) {
      assert.equal(await button(panel, "我的授权办理").getAttribute("aria-describedby"), await warning.getAttribute("id"));
      assert.ok(await button(entry(panel), "添加").isDisabled());
    } else assert.equal(await button(panel, "我的授权办理").count(), 0);
  }
  const startShot = performance.now();
  await shot(p, input.case);
  observation.shotMs = Math.round(performance.now() - startShot);
  if (registered) {
    step("刷新重开原申请");
    await button(panel, "完成").click();
    await hidden(panel);
    const badge = p.locator(".grant-summary").getByText(/1 项办理待核对/);
    await badge.waitFor();
    const history = await click(p, () => p.reload(), "GET", ops + "/history");
    await badge.waitFor();
    assert.equal(history.items.length, 1);
    assert.equal(history.items[0].receipt.operationId, operation);
    assert.equal(history.items[0].receipt.state, "PENDING");
    const reopened = await configure(p);
    assert.ok(await button(entry(reopened), "添加").isDisabled());
    assert.equal(await reopened.locator("#permission-history-warning").count(), 0);
    observation.samePending = true;
    await writeFile(input.proofPath, createHash("sha256").update(operation).digest("hex"), { flag: "wx", mode: 0o600 });
  }
  await p.waitForLoadState("networkidle");
  await hidden(win);
  await p.close();
  assert.ok(!observation.unexpected);
  assert.deepEqual(faults, []);
  observation.end = true;
}

try {
  await run(await login());
} catch (error) {
  observation.failure = { stage, type: error.name,
    lines: [...String(error.stack).matchAll(/a22_browser\.mjs:(\d+):/g)].map(m => m[1]) };
  console.error("A22", observation.failure);
  process.exitCode = 1;
} finally {
  channel.destroy();
  await writeFile(path.join(process.env.WP05_EVIDENCE, "window.json"), JSON.stringify(observation), { flag: "wx", mode: 0o600 });
  await browser.close();
}
