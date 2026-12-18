// 三岗合成库。只报告步骤与脚本行号。敏感表单不截图，不保存请求或字段值。
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import {
  browser, input, click, button, menu, dialog, target, users, dir, desk, phone, step, stage,
  faults, matches, hidden, shot, enter, search, complete
} from "./wp05-browser-base.mjs";

const account = input["管理员"];
const password = () => randomBytes(24).toString("hex");
const focus = (p, id) => p.waitForFunction(name => document.activeElement?.id === name, id);
const failure = { status: 503, headers: { "x-request-id": "ux-read-503" }, json: { message: "PRIVATE" } };
const noSecrets = async box => assert.ok(await box.locator('input[id$="-password"]').evaluateAll(
  fields => fields.length > 0 && fields.every(field => field.value === "" && field.type === "password")));
async function reveal(box, id) {
  const action = box.locator('button[aria-controls="' + id + '"]');
  await action.click();
  assert.equal(await box.locator("#" + id).getAttribute("type"), "text");
  assert.equal(await action.getAttribute("aria-pressed"), "true");
}
const verified = p => p.locator(".workbench .health").filter({ hasText: /^UP$/ }).waitFor();

async function identity(p, operator, name) {
  await p.locator(".identity .operator").waitFor();
  assert.equal(await p.locator(".identity .operator").textContent(), operator);
  if (name) assert.equal(await p.locator(".identity .nickname").textContent(), name);
  assert.equal(await p.locator(".identity").getAttribute("href"), "/account");
}
async function tab(context) {
  const p = await context.newPage();
  p.setDefaultTimeout(8000);
  p.on("pageerror", () => faults.push(stage));
  p.metrics = { directory: 0, legacy: 0, writes: 0 };
  p.on("request", r => {
    const path = new URL(r.url()).pathname;
    if (path === dir) p.metrics.directory++;
    if (path === users && r.method() === "GET") p.metrics.legacy++;
    if (path.startsWith("/api/admin/") && r.method() !== "GET") p.metrics.writes++;
  });
  return p;
}
async function prompted() {
  step("窄屏登录空提交、多字段纠错及真实拒绝");
  const context = await browser.newContext({ viewport: phone, locale: "zh-CN", reducedMotion: "reduce" });
  const p = await tab(context);
  let logins = 0;
  p.on("request", request => {
    if (new URL(request.url()).pathname === "/api/auth/login") logins++;
  });
  await p.goto(process.env.WP05_ORIGIN + "/login");
  const username = p.locator("#login-username");
  const secret = p.locator("#login-password");
  await button(p, "登录").click();
  await focus(p, "login-username");
  assert.equal(await p.locator(".login-panel input[aria-invalid=true]").count(), 2);
  assert.equal(await username.getAttribute("aria-describedby"), "login-username-help");
  assert.equal(logins, 0);
  await username.fill(account.username);
  await secret.fill(password());
  await reveal(p, "login-password");
  await click(p, () => secret.press("Enter"), "POST", "/api/auth/login", 401);
  await p.locator(".feedback").filter({ hasText: /登录未成功.*联系管理员/ }).waitFor();
  await focus(p, "login-password");
  await noSecrets(p);
  assert.equal(logins, 1);
  await secret.fill(account.password);
  await click(p, button(p, "登录"), "GET", "/api/auth/access-context");
  await p.waitForURL("**/overview");
  await p.setViewportSize(desk);
  console.log("PASS 登录前端纠错零发送，合成身份登录一次拒绝，清密并聚焦");
  return p;
}

async function system(p) {
  step("工作台入口、诊断字段和请求编号");
  await verified(p);
  await identity(p, account.username);
  const overview = p.locator(".workbench");
  assert.equal(await overview.locator(".entry").count(), 6);
  await overview.getByRole("button", { name: /^服务状态/ }).click();
  const panel = dialog(p, "服务状态");
  await panel.getByText("应用标识", { exact: true }).waitFor();
  await panel.getByText("运行状态", { exact: true }).waitFor();
  await panel.locator("#status-filter").fill("状态");
  await hidden(panel.getByText("应用标识", { exact: true }));
  await click(p, button(panel, "刷新"), "GET", "/api/system/status");
  await panel.locator(".trace code").waitFor();
  await shot(p, "identity-01-status");
  await button(panel, "关闭").click();
  await hidden(panel);
  const shortcut = overview.locator("a.entry").filter({ hasText: "用户管理" });
  const page = await click(p, shortcut, "GET", dir);
  await complete(p);
  await menu(p, "用户管理").waitFor();
  const me = page.items.find(person => person.username === account.username);
  assert.ok(me);
  assert.equal(await p.locator(".user-row").getByText("本人", { exact: true }).count(), 1);
  await target(p, me).getByText("本人", { exact: true }).waitFor();
  return me;
}

async function create(p) {
  step("开户逐栏纠错、清密、重名错误和原输入保留");
  const username = "handoff.name".padEnd(32, "x");
  const credential = password();
  const nickname = "仓储经办".repeat(16);
  await button(p, "创建用户").click();
  const win = dialog(p, "创建用户");
  const name = win.locator("#admin-username"), nick = win.locator("#profile-nickname");
  const key = win.locator("#admin-password");
  const save = button(win, "保存");
  const before = p.metrics.writes;
  await name.fill("-wrong");
  await nick.fill("　");
  const help = win.locator("#admin-password-help");
  assert.match(await help.innerText(), /默认至少 15 个字符。提交后清空/);
  assert.doesNotMatch(await help.innerText(), /UTF-8/);
  await key.fill("密".repeat(342));
  await reveal(win, "admin-password");
  await save.click();
  await focus(p, "admin-username");
  assert.equal(await win.locator("input[aria-invalid=true]").count(), 3);
  assert.match(await help.innerText(), /1024 个 UTF-8 字节/);
  await noSecrets(win);
  assert.equal(p.metrics.writes, before);
  await name.fill(account.username);
  await nick.fill(nickname);
  await key.fill(password());
  await click(p, save, "POST", users, 409);
  await win.locator("#admin-username-help").filter({ hasText: /^用户名已存在，请更换。$/ }).waitFor();
  await focus(p, "admin-username");
  await noSecrets(win);
  assert.equal(await nick.inputValue(), nickname);
  await name.fill(username.toUpperCase());
  await key.fill(credential);
  const [person] = await Promise.all([click(p, save, "POST", users), p.waitForResponse(r => matches(r, "GET", dir))]);
  await hidden(win);
  await complete(p);
  assert.equal(person.username, username);
  assert.equal(p.metrics.writes, before + 2);
  const fresh = await click(p, button(p, "定位新账户"), "GET", dir);
  await complete(p);
  assert.deepEqual(fresh.items.map(r => r.id), [person.id]);
  assert.equal(await target(p, person).getByText("本人", { exact: true }).count(), 0);
  await shot(p, "identity-02-created");
  return { username, nickname, password: credential };
}

async function form(p, person, nickname) {
  await click(p, button(target(p, person), "编辑资料"), "GET", users + "/" + person.id);
  const win = dialog(p, "编辑资料");
  await win.locator("#profile-nickname").fill(nickname);
  return button(win, "保存");
}

async function rename(p, person, nickname) {
  const save = await form(p, person, "　" + nickname + "　");
  const [data, list] = await Promise.all([
    click(p, save, "PUT", users + "/" + person.id + "/profile"),
    p.waitForResponse(r => matches(r, "GET", dir))
  ]);
  if (list.status() === 200) await complete(p);
  else assert.equal(list.status(), 503);
  assert.equal(data.id, person.id);
  assert.equal(data.profile.nickname, nickname);
}

async function outage(p, person) {
  step("已确认写入后两次独立读取故障");
  const next = "复核窗口";
  const writes = p.metrics.writes;
  await p.route("**/api/admin/user-directory?*", r => r.fulfill(failure), { times: 1 });
  await rename(p, person, next);
  const gate = button(p, "重新核验当前会话");
  await gate.waitFor();
  await p.locator(".feedback").filter({ hasText: /本次已保存.*ux-read-503/ }).waitFor();
  assert.equal(await p.locator(".user-row,.identity,.workbench").count(), 0);
  assert.doesNotMatch(await p.locator("body").innerText(), /PRIVATE|复核窗口/);
  await p.route("**/api/system/status", r => r.fulfill(failure), { times: 1 });
  await click(p, gate, "GET", "/api/system/status", 503);
  await gate.waitFor();
  await p.locator(".feedback").filter({ hasText: /本次已保存.*工作台.*联系管理员/ }).waitFor();
  const [me, access] = await Promise.all([
    p.waitForResponse(r => matches(r, "GET", "/api/auth/me")),
    click(p, gate, "GET", "/api/auth/access-context")
  ]);
  assert.equal(me.status(), 200);
  assert.ok(access.permissions.includes("user:read"));
  await verified(p);
  await identity(p, account.username, next);
  assert.equal(p.metrics.writes, writes + 1);
  const note = p.locator(".operation-notice");
  await note.filter({ hasText: /本次已保存.*勿重复提交/ }).waitFor();
  await shot(p, "identity-04-restored");
  await note.locator(".el-alert__close-btn").click();
  await hidden(note);
  console.log("PASS 保存后目录与工作台连续中断，人工重新核验本人和权限，保留已保存事实，未重放");
}

async function concurrent(p, other, me) {
  step("其他标签改名触发核验时并发写入，身份读取先失败");
  if (!await menu(p, "用户管理").isVisible()) await menu(p, "系统管理").click();
  await enter(p);
  const person = (await search(p, "staff006")).items[0];
  assert.equal(person.username, "staff006");
  const name = "收货岗位";
  const save = await form(p, person, name);
  const reading = Promise.withResolvers(), releaseRead = Promise.withResolvers();
  const writing = Promise.withResolvers(), releaseWrite = Promise.withResolvers();
  const delay = (gate, ms = 9000) => Promise.race([
    gate.promise, new Promise((_, reject) => { setTimeout(() => reject(new Error()), ms).unref(); })
  ]);
  let count = 0;
  const readUrl = "**/api/auth/me";
  const writeUrl = "**" + users + "/" + person.id + "/profile";
  const ended = Promise.withResolvers();
  // 两条请求故意交叠，在两者全部交付前保留拦截器，防止浏览器提早取消请求拦截。
  await p.route(readUrl, async r => {
    reading.resolve();
    await releaseRead.promise;
    await r.fulfill(failure);
  });
  await p.route(writeUrl, async r => {
    count++;
    try {
      const response = await r.fetch();
      writing.resolve(response.status());
      await releaseWrite.promise;
      await r.fulfill({ response });
      ended.resolve(true);
    } catch {
      writing.resolve(0);
      ended.resolve(false);
    }
  });
  try {
    await menu(other, "系统管理").click();
    await enter(other);
    await rename(other, me, "本人已核对");
    await delay(reading);
    await save.click();
    assert.equal(await delay(writing), 200);
    step("真实写入已经返回 200，先交付读取故障");
    releaseRead.resolve();
    await p.locator(".feedback").filter({ hasText: /操作结果待核对.*勿重复提交/ }).waitFor();
    assert.doesNotMatch(await p.locator(".feedback").innerText(), /已保存|staff006|收货岗位/);
  } finally {
    releaseRead.resolve();
    releaseWrite.resolve();
  }
  assert.ok(await delay(ended));
  await p.unroute(readUrl);
  await p.unroute(writeUrl);
  step("手动核验后按原人重查");
  await button(p, "重新核验当前会话").click();
  await verified(p);
  await identity(p, account.username, "本人已核对");
  await p.locator(".operation-notice").filter({ hasText: /操作结果待核对/ }).waitFor();
  await menu(p, "系统管理").click();
  await enter(p);
  const actual = await search(p, "", person.id);
  assert.equal(actual.items[0].nickname, name);
  assert.equal(count, 1);
  await shot(p, "identity-05-review");
  await click(p, button(p, "退出登录"), "POST", "/api/auth/logout", 204);
  await other.locator("#login-username").waitFor();
  await p.locator("#login-username").waitFor();
  for (const tab of [p, other]) {
    assert.equal(await tab.locator(".operation-notice,.identity,.user-row,.workbench").count(), 0);
    assert.doesNotMatch(await tab.locator("body").innerText(), /本人已核对|收货岗位|staff006/);
  }
  console.log("PASS 跨页读取先故障，在途写不误报成功，同人核对原结果且仅执行一次，双页退出清理");
}

async function profile(p, me) {
  step("同一浏览器双标签资料更新");
  const other = await tab(p.context());
  await other.setViewportSize(desk);
  await other.goto(process.env.WP05_ORIGIN + "/overview");
  await verified(other);
  const newName = "同名员工核对";
  const [synced] = await Promise.all([
    other.waitForResponse(r => matches(r, "GET", "/api/auth/me")),
    rename(p, me, newName)
  ]);
  assert.equal(synced.status(), 200);
  await other.locator(".account dd").filter({ hasText: newName }).waitFor();
  await identity(p, account.username, newName);
  await identity(other, account.username, newName);
  await shot(other, "identity-03-profile");
  console.log("PASS 本人资料按原号验证，双标签独立回读，工作台与顶栏同步");
  await outage(p, me);
  await concurrent(p, other, me);
  await other.close();
}

async function personal(p, fresh) {
  step("切换账户、32 位用户名和 64 位昵称的窄屏辨认");
  await p.setViewportSize({ width: 320, height: 695 });
  const signIn = async credential => {
    await p.locator("#login-username").fill(fresh.username);
    await p.locator("#login-password").fill(credential);
    const data = await click(p, button(p, "登录"), "GET", "/api/auth/access-context");
    assert.equal(data.permissions.length, 0);
    await verified(p);
    await identity(p, fresh.username);
    await p.getByText("当前账户暂无业务入口").waitFor();
    assert.equal(await p.locator(".entry,.grant-summary,.operation-notice").count(), 0);
    assert.doesNotMatch(await p.locator("body").innerText(), /本人已核对|收货岗位|staff006/);
    assert.ok(await p.locator(".identity .operator").evaluate(e =>
      e.scrollWidth <= e.clientWidth + 1 && e.getBoundingClientRect().right <= innerWidth));
    assert.ok((await p.locator(".navbar").boundingBox()).height < 92);
  };
  await signIn(fresh.password);
  await shot(p, "identity-06-long");
  await p.locator(".identity").click();
  await p.locator("#current-password").waitFor();
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  const identityCard = p.locator(".account-identity");
  assert.equal(await identityCard.locator("h2").textContent(), fresh.nickname);
  assert.equal(await identityCard.locator("dd").first().textContent(), fresh.username);
  assert.ok(await identityCard.locator("h2, dd").evaluateAll(nodes =>
    nodes.every(el => el.scrollWidth <= el.clientWidth + 1)));
  step("个人中心校验拒绝清密、真实改密及重新登录");
  const save = button(p, "修改密码并重新登录");
  const put = "/api/account/password";
  let writes = 0;
  p.on("request", r => { if (r.method() === "PUT" && new URL(r.url()).pathname === put) writes++; });
  const fill = async (first, second = first) => {
    await p.locator("#current-password").fill(fresh.password);
    await p.locator("#next-password").fill(first);
    await p.locator("#confirm-password").fill(second);
  };
  const valid = password();
  await fill(valid, password());
  await reveal(p, "next-password");
  await save.click();
  await focus(p, "confirm-password");
  await noSecrets(p);
  await fill("密".repeat(342));
  await save.click();
  await focus(p, "next-password");
  await noSecrets(p);
  assert.equal(writes, 0);
  await fill(password().slice(0, 8));
  await click(p, save, "PUT", put, 400);
  await p.locator("#next-password-help[role=alert]").waitFor();
  await noSecrets(p);
  await focus(p, "next-password");
  await fill(valid);
  await p.locator("#current-password").fill(password());
  await reveal(p, "current-password");
  await click(p, save, "PUT", put, 403);
  await p.locator("#current-password-help[role=alert]").filter({ hasText: "核对原密码" }).waitFor();
  await focus(p, "current-password");
  await noSecrets(p);
  assert.equal(await p.locator(".operation-notice").count(), 0);
  assert.equal(writes, 2);
  step("改密等待请求校验时离开页面，业务请求不应发出");
  const checked = Promise.withResolvers();
  await p.route("**/api/auth/csrf", async r => {
    await checked.promise;
    await r.continue();
  }, { times: 1 });
  await fill(valid);
  try {
    await Promise.all([p.waitForRequest("**/api/auth/csrf"), save.click()]);
    await p.goBack();
    await verified(p);
  } finally {
    checked.resolve();
  }
  const note = p.locator(".operation-notice");
  await note.filter({ hasText: "尚未发出" }).waitFor();
  assert.equal(writes, 2);
  await note.locator(".el-alert__close-btn").click();
  await hidden(note);
  await p.locator(".identity").click();
  await fill(valid);
  await click(p, save, "PUT", put, 204);
  await p.locator(".feedback").filter({ hasText: /密码已修改/ }).waitFor();
  await noSecrets(p);
  assert.equal(writes, 3);
  await signIn(valid);
  console.log("PASS 无业务资格、32 位用户名及长昵称，前后端拒绝均清密且恢复掩码，离开后零发送，真实修改后新密码登录");
  step("改密已送出后离开页面，服务端成功但客户端失去回执");
  await p.locator(".identity").click();
  const arrived = Promise.withResolvers();
  const actual = Promise.withResolvers();
  await p.route("**" + put, async r => {
    await arrived.promise;
    const response = await r.fetch();
    actual.resolve(response.status());
    await r.abort("failed");
  }, { times: 1 });
  const next = password();
  await fill(next);
  await p.locator("#current-password").fill(valid);
  try {
    await Promise.all([p.waitForRequest("**" + put), save.click()]);
    await p.goBack();
    await verified(p);
  } finally {
    arrived.resolve();
  }
  await note.filter({ hasText: /尚未确认.*勿重复修改密码/ }).waitFor();
  assert.equal(await actual.promise, 204);
  assert.equal(writes, 4);
  await p.reload();
  await p.locator("#login-username").waitFor();
  await signIn(next);
  assert.equal(writes, 4);
  console.log("PASS 已送出改密丢失回执，跨页提示核对，原会话失效，按实际新密码重登，未重复提交");
}

try {
  const p = await prompted();
  const me = await system(p);
  const fresh = await create(p);
  await click(p, button(p, "重置"), "GET", dir);
  await complete(p);
  await profile(p, me);
  await personal(p, fresh);
  assert.deepEqual(faults, []);
  await p.close();
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/(ux-identity|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, lines.join(", "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
