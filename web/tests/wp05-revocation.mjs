// 两个独立浏览器身份，另由同库 HTTP 夹具精确安排授权变化。标准输出只传固定场景指令。
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import { once } from "node:events";
import { createInterface } from "node:readline";
import path from "node:path";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.R02_ORIGIN;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
const input = JSON.parse(await readFile(path.join(process.env.R02_WORK, "a22.json"), "utf8"));
const replies = createInterface({ input: process.stdin });
const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE });
const directory = "/api/admin/user-directory";
const context = "/api/auth/access-context";
const users = "/api/admin/users/";
const target = users + input.target;
const edit = target + "/profile";
const roles = users + input.staff + "/roles/";
const button = (root, name) => root.getByRole("button", { name, exact: true });
const menu = (page, name) => page.getByRole("navigation").getByRole("menuitem", { name, exact: true });
const row = (page, id = input.target) => page.locator('.user-row[data-id="' + id + '"]');
const editButton = page => button(row(page), "编辑资料");
const modal = page => page.getByRole("dialog").first();
const nickname = page => page.locator("#profile-nickname");
const save = page => button(modal(page), "保存");
const endpoint = request => new URL(request.url()).pathname;
const hidden = locator => locator.waitFor({ state: "hidden" });
const pass = message => console.error("PASS", message);
let stage = "初始化";
let pageError = false;
const writes = [];
const issued = [];

async function control(action) {
  process.stdout.write(action + "\n");
  const [reply] = await once(replies, "line");
  assert.equal(reply, "ok");
}

async function capture(page, name) {
  assert.equal(await page.locator('input[type="password"]').count(), 0);
  const file = path.join(process.env.R02_EVIDENCE, name + ".png");
  await writeFile(file, await page.screenshot({ animations: "disabled" }), { flag: "wx", mode: 0o600 });
}

async function request(page, method, resource, action, status = 200) {
  const wait = page.waitForResponse(r => r.request().method() === method && endpoint(r.request()) === resource);
  const [response] = await Promise.all([wait, action()]);
  assert.equal(response.status(), status);
  const body = await response.json();
  if (status === 200) assert.equal(body.code, "0");
  return body.data;
}

async function openUsers(admin = false) {
  const page = await browser.newPage({ viewport: { width: 1540, height: 1000 }, locale: "zh-CN" });
  page.setDefaultTimeout(11000);
  page.on("pageerror", () => { pageError = true; });
  page.on("request", request => {
    const path = endpoint(request);
    if (!path.startsWith("/api/admin/")) return;
    issued.push({ admin, path, method: request.method() });
    if (!admin && path === edit && request.method() === "PUT") writes.push(true);
  });
  await page.goto(origin + "/login");
  await page.locator("#login-username").fill(admin ? input.username : "post.staff");
  await page.locator("#login-password").fill(admin ? input.password : input.staffPassword);
  await request(page, "GET", context, () => button(page, "登录").click());
  await page.waitForURL("**/overview");
  await menu(page, "系统管理").click();
  await request(page, "GET", directory, () => menu(page, "用户管理").click());
  await row(page).waitFor();
  return page;
}

// 真实请求已到达服务并返回。只控制浏览器收到响应的时机，或模拟回执中断和刷权故障。
async function pause(page, path) {
  const incoming = Promise.withResolvers();
  const decision = Promise.withResolvers();
  const done = Promise.withResolvers();
  const timeout = setTimeout(() => incoming.reject(new Error("未观察到预期请求")), 9500);
  await page.route(url => url.pathname === path, async route => {
    try {
      const response = await route.fetch();
      clearTimeout(timeout);
      incoming.resolve(response.status());
      const mode = await decision.promise;
      if (mode === "lost") await route.abort();
      else if (mode === "invalid") await route.fulfill({ response, json: { code: "0", message: "success", data: {} } });
      else await route.fulfill({ response });
      done.resolve();
    } catch (error) {
      clearTimeout(timeout);
      incoming.reject(error);
      // 页面作废旧读取时允许原请求已被浏览器取消。
      if (route.request().failure() && route.request().method() === "GET") done.resolve();
      else done.reject(error);
    }
  }, { times: 1 });
  return {
    received: async (expected = 200) => assert.equal(await incoming.promise, expected),
    release: async mode => { decision.resolve(mode); await done.promise; }
  };
}

async function recheck(page, read, active = true) {
  const latest = await request(page, "GET", context, () => active
    ? page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")))
    : button(page, "刷新").click());
  assert.equal(latest.permissions.includes("user:read"), read);
  assert.ok(latest.permissions.includes("user:directory:read"));
  await row(page).waitFor();
  if (read) await editButton(page).waitFor();
  else {
    await hidden(editButton(page));
    await hidden(modal(page));
    await hidden(nickname(page));
    assert.doesNotMatch(await page.locator("body").innerText(), /demo@example\.invalid|不应提交的草稿/);
  }
}

async function openEditor(page, draft) {
  await request(page, "GET", target, () => editButton(page).click());
  await nickname(page).fill(draft);
}

async function remove(manager, key) {
  await button(row(manager, input.staff), "角色").click();
  const panel = manager.getByRole("dialog", { name: /分配角色/ });
  const item = panel.getByRole("row").filter({ hasText: "post-" + key });
  const resource = roles + input.roles[key];
  const review = await request(manager, "GET", resource + "/removal-impact",
    () => button(item, "解除").click());
  assert.equal(review.accountImpact.subjectId, input.staff);
  assert.equal(review.accountImpact.roleId, input.roles[key]);
  assert.equal(review.accountImpact.protectionMayDecrease, true);
  await request(manager, "GET", context, async () => {
    assert.equal(await request(manager, "DELETE", resource,
      () => button(manager.locator(".el-message-box"), "确认解除").click()), true);
  });
  await button(item, "授予").and(panel.locator("button:enabled")).waitFor();
  await panel.getByRole("button", { name: /关闭|Close/i }).first().click();
  await hidden(panel);
}

async function handoff(manager, page) {
  stage = "两会话多来源收权";
  await openEditor(page, "不应提交的草稿");
  await remove(manager, "other");
  await control("multisource");
  await recheck(page, true);
  if (!await nickname(page).isVisible()) await openEditor(page, "不应提交的草稿");
  stage = "停用最后读取角色";
  await control("suspend");
  await recheck(page, false);
  await control("restore");
  await recheck(page, true, false);
  await openEditor(page, "不应提交的草稿");
  stage = "真实界面收回最终来源";
  await remove(manager, "profile");
  await control("restricted");
  await recheck(page, false);
  await capture(page, "04-restricted");
  await control("grant");
  await recheck(page, true, false);
  await request(page, "GET", target, () => editButton(page).click());
  assert.equal(await nickname(page).inputValue(), "待核对员工");
  await modal(page).getByRole("button", { name: /关闭|Close/i }).first().click();
  await hidden(modal(page));
  pass("A22 真实双会话多来源保留、停用和恢复、管理员收回最终来源，保留目录，重开编辑无旧草稿");
}

async function governance(manager) {
  for (const name of ["角色", "仓库授权"]) {
    stage = "系统管理员治理窗口失权 " + name;
    await button(row(manager), name).click();
    const modalBody = name === "角色" ? "角色目录" : "仓库查看范围";
    await modal(manager).getByText(modalBody, { exact: true }).first().waitFor();
    await manager.waitForLoadState("networkidle");
    const before = issued.length;
    await control("admin-restrict");
    await recheck(manager, false);
    await hidden(button(row(manager), "角色"));
    await hidden(button(row(manager), "仓库授权"));
    assert.equal(issued.slice(before).filter(r => r.admin && (r.path.includes("/roles") ||
      r.path.includes("/warehouse-scope"))).length, 0);
    await control("admin-restore");
    await recheck(manager, true, false);
  }
  pass("A13/A22 受控撤下系统管理员完整读取后，角色和仓库窗口清空，不再探测治理数据");
}

async function switchEmployee(page) {
  stage = "角色确认预览切换人员";
  const assignment = page.getByRole("dialog", { name: "分配角色" });
  const confirm = page.getByRole("dialog", { name: "确认授予角色" });
  const open = async id => {
    await button(row(page, id), "角色").click();
    await button(assignment.getByRole("row").filter({ hasText: "post-other" }), "授予").click();
  };
  const cancel = async () => {
    await button(confirm, "取消").click();
    await hidden(confirm);
    await assignment.getByRole("button", { name: /关闭|Close/i }).first().click();
    await hidden(assignment);
  };
  const before = issued.length;
  const prior = await pause(page, target + "/roles/" + input.roles.other + "/impact");
  await open(input.target);
  await prior.received();
  await cancel();
  await open(input.staff);
  await confirm.getByText("账户 ID " + input.staff, { exact: true }).waitFor();
  await prior.release();
  await page.waitForLoadState("networkidle");
  const summary = await confirm.innerText();
  assert.match(summary, /post\.staff/);
  assert.match(summary, /post-other/);
  assert.doesNotMatch(summary, /post\.target/);
  assert.equal(await confirm.getByRole("checkbox").isChecked(), false);
  await cancel();
  const actions = issued.slice(before).filter(r => r.admin);
  assert.equal(actions.filter(r => r.path.endsWith("/impact")).length, 2);
  assert.equal(actions.filter(r => r.method !== "GET").length, 0);
  pass("A13/A14 切换账户后迟到的角色预览不能覆盖新对象，两次预览、未提交");
}

async function clearNotice(page, text) {
  const notice = page.locator(".el-alert").filter({ hasText: text }).first();
  await notice.waitFor();
  const close = notice.locator(".el-alert__close-btn");
  await close.waitFor();
  await close.evaluate(async node => {
    await Promise.all(node.getAnimations({ subtree: true }).map(animation => animation.finished));
  });
  await close.click();
  await hidden(notice);
}

async function rolePreflight(page) {
  stage = "个人授予已确认，CSRF 期间失去角色目录读取";
  const before = issued.length;
  const resource = target + "/roles/" + input.roles.other;
  await button(row(page), "角色").click();
  const panel = page.getByRole("dialog", { name: "分配角色" });
  const action = button(panel.getByRole("row").filter({ hasText: "post-other" }), "授予");
  const review = await request(page, "GET", resource + "/impact", () => action.click());
  assert.equal(review.kind, "CHECK");
  const dialog = page.getByRole("dialog", { name: "确认授予角色" });
  await dialog.locator("label.el-checkbox").click();
  const csrf = await pause(page, "/api/auth/csrf");
  await button(dialog, "确认授予角色").click();
  await csrf.received();
  await control("role-restrict");
  await recheck(page, true);
  await hidden(dialog);
  await hidden(action);
  await control("admin-restore");
  await recheck(page, true, await panel.isVisible());
  await csrf.release();
  await clearNotice(page, /尚未发出/);
  assert.equal(issued.slice(before).filter(r => r.admin && r.method === "PUT").length, 0);
  await hidden(dialog);
  pass("A13/A22 个人授权预览已确认，CSRF 期间单独撤回角色目录读取并恢复，旧授予 PUT 0 次");
}

async function delayRead(page) {
  stage = "详情延迟后再授权";
  const pending = await pause(page, target);
  await editButton(page).click();
  await pending.received();
  await control("revoke");
  await recheck(page, false);
  await control("grant");
  await recheck(page, true, false);
  await pending.release();
  await page.waitForLoadState("networkidle");
  await hidden(nickname(page));
  assert.equal(writes.length, 0);
  pass("A22 受控延迟详情，撤权和恢复后无旧对象、无写入");
}

async function waiting(page, phase) {
  stage = "等待发送 " + phase;
  await openEditor(page, "不应提交的草稿");
  const prior = writes.length;
  let preparation;
  if (phase === "lock") {
    await page.evaluate(async () => {
      const acquired = Promise.withResolvers();
      const release = Promise.withResolvers();
      window.releaseCookieLock = release.resolve;
      void navigator.locks.request("reference.auth.cookie.v1", async () => {
        acquired.resolve();
        await release.promise;
      });
      await acquired.promise;
    });
  } else {
    preparation = await pause(page, "/api/auth/" + phase);
    if (phase === "refresh") {
      // 仅推进当前测试页的时钟，触发原续期路径。刷新仍使用真实 HttpOnly Cookie 和服务。
      await page.clock.setFixedTime(Date.now() + 25 * 60 * 1000);
    }
  }
  await save(page).click();
  if (preparation) await preparation.received();
  else await page.waitForFunction(async () =>
    (await navigator.locks.query()).pending.some(lock => lock.name === "reference.auth.cookie.v1"));
  await control("revoke");
  if (phase === "refresh") {
    await page.clock.setFixedTime(Date.now());
    await preparation.release();
    await hidden(nickname(page));
    await hidden(editButton(page));
    await row(page).waitFor();
  } else {
    await recheck(page, false);
    if (phase === "lock") {
      // 还在原等待队列时恢复同一项资格，不能让旧表单重新获得发送资格。
      await control("grant");
      await recheck(page, true, false);
      await page.evaluate(() => window.releaseCookieLock());
    } else await preparation.release();
  }
  if (phase === "refresh") {
    await page.getByText(/尚未发出/).first().waitFor();
    await capture(page, "04-not-sent");
  }
  await clearNotice(page, /尚未发出/);
  assert.equal(writes.length, prior);
  if (phase !== "lock") {
    await control("grant");
    await recheck(page, true, false);
  }
  await hidden(nickname(page));
  pass("A22 等待 " + phase + " 时获知降权，旧业务请求 0 次，已给出未发出提示");
}

async function responseTiming(page, phase, value) {
  stage = "已发送 " + phase;
  await openEditor(page, value);
  const prior = writes.length;
  const pending = await pause(page, phase === "reload" ? directory : edit);
  await save(page).click();
  await pending.received();
  await control("revoke");
  await recheck(page, false);
  await control("grant");
  await recheck(page, true, false);
  await pending.release(phase === "lost" ? "lost" : undefined);
  await clearNotice(page, phase === "lost" ? /尚未确认/ : /已保存/);
  await hidden(nickname(page));
  assert.equal(writes.length, prior + 1);
  await request(page, "GET", target, () => editButton(page).click());
  assert.equal(await nickname(page).inputValue(), value);
  await modal(page).getByRole("button", { name: /关闭|Close/i }).first().click();
  await hidden(modal(page));
  pass("A14/A22 " + phase + " 真实提交 1 次，受控延迟期间撤权再授权，独立重读确认实际终态");
}

async function denied(page, write) {
  stage = "403 先清后刷 " + (write ? "写" : "读");
  if (write) await openEditor(page, "不应提交的草稿");
  const prior = writes.length;
  await control("revoke");
  const pending = await pause(page, context);
  await request(page, write ? "PUT" : "GET", write ? edit : target,
    () => (write ? save(page) : editButton(page)).click(), 403);
  await pending.received();
  await hidden(nickname(page));
  await hidden(modal(page));
  await hidden(editButton(page));
  assert.doesNotMatch(await page.locator("body").innerText(), /demo@example\.invalid|不应提交的草稿/);
  assert.equal(writes.length, prior + Number(write));
  if (write) await capture(page, "04-denied");
  await pending.release("invalid");
  await page.waitForLoadState("networkidle");
  await hidden(nickname(page));
  await hidden(editButton(page));
  assert.equal(writes.length, prior + Number(write));
  await page.close();
  await control("grant");
  pass("A22 " + (write ? "写 403，提交 1 次" : "读 403，未提交") + "，先清后刷，受控刷权失败不恢复");
}

try {
  const manager = await openUsers(true);
  const page = await openUsers();
  await handoff(manager, page);
  await switchEmployee(manager);
  await governance(manager);
  await delayRead(page);
  for (const step of ["refresh", "lock", "csrf"]) await waiting(page, step);
  await rolePreflight(manager);
  await responseTiming(page, "receipt", "回执延迟后核对");
  await responseTiming(page, "reload", "重读延迟后核对");
  await responseTiming(page, "lost", "回执中断后核对");
  await denied(page, false);
  await denied(await openUsers(), true);
  stage = "失去入口";
  const final = await openUsers();
  await openEditor(final, "不应提交的草稿");
  await control("revoke");
  await recheck(final, false);
  await control("leave");
  await request(final, "GET", context, () => button(final, "刷新").click());
  await hidden(row(final));
  await hidden(final.locator("#user-keyword"));
  await hidden(menu(final, "用户管理"));
  assert.equal(writes.length, 4);
  assert.equal(issued.filter(r => r.path === "/api/admin/users" && r.method === "GET").length, 0);
  assert.equal(pageError, false);
  pass("A22 失去两项读取，退出列表，旧完整列表请求 0，累计写 4 次（成功 3，拒绝 1）");
} catch (error) {
  const lines = [...error.stack.matchAll(/wp05-revocation\.mjs:(\d+)/g)].map(match => match[1]);
  console.error("FAIL A22", stage, error.name, lines.join("/"), "业务写次数", writes.length);
  process.exitCode = 1;
} finally {
  replies.close();
  await browser.close();
}
