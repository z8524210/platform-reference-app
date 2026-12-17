// 实际页面负责提交。受控错配仅替换指定一次响应，不模拟登录、授权和最终存储。
import assert from "node:assert/strict";
import { browser, input, button, menu, dialog, target, users, dir, desk, phone, stage, step, faults,
  results, hidden, shot, fit, click, login, enter, search, submit, status, fault, both, matches }
  from "./wp05-browser-base.mjs";
import * as work from "./wp05-browser-work.mjs";

const sample = input.sample;
const one = (rows, account) => {
  assert.equal(rows.totalItems, 1);
  assert.deepEqual(rows.items.map(x => x.id), [account.id]);
};
const route = /\/api\/admin\/user-directory(?:\?.*)?$/;
const notice = p => p.locator(".el-alert--error:visible,.el-message--error:visible").first();

async function fixed() {
  step("A01 首页");
  const p = await login();
  const initial = await enter(p);
  assert.equal(initial.totalItems, 45);
  assert.equal(initial.items.length, 20);
  await p.getByText(/可查看完整资料/).first().waitFor();
  const top = sample[43], twin = sample[2];
  step("A11 输入组词与回车");
  const field = p.locator("#user-keyword");
  await field.fill("夜");
  await field.dispatchEvent("compositionstart");
  await field.dispatchEvent("keydown", { key: "Enter", isComposing: true });
  await field.evaluate(node => node.closest("form").requestSubmit());
  await field.dispatchEvent("compositionend");
  assert.equal(p.metrics.directory, 1);
  const started = performance.now();
  one(await search(p, "NIGHT_043", "", true), top);
  assert.deepEqual(p.metrics, { directory: 2, detail: 0, legacy: 0, writes: 0 });
  assert.equal(new URL(p.url()).search, "");
  assert.equal(await p.evaluate(() => [localStorage, sessionStorage].some(s =>
    JSON.stringify(s).toLowerCase().includes("night_043"))), false);
  console.log("PASS A01 首页20/45，键盘直查第43人目录1次、详情0、翻页0，自动化耗时ms", Math.round(performance.now() - started));
  step("A16 同名与长编号复制");
  const same = await search(p, "林舟");
  assert.deepEqual(same.items.map(i => [i.id, i.status]), [[twin.id, "DISABLED"], [top.id, "NORMAL"]]);
  for (const [name, viewport] of [["desktop", desk], ["mobile", phone]]) {
    await p.setViewportSize(viewport);
    for (const item of [twin, top]) {
      const box = target(p, item);
      await box.scrollIntoViewIfNeeded();
      await fit(box, item.id, item.username, "林舟", item === twin ? "停用" : "正常");
      const id = box.getByText(item.id, { exact: true }).first();
      await id.focus();
      const copied = await p.evaluate(() => window.getSelection().toString());
      assert.equal(copied, item.id);
    }
    await shot(p, "same-" + name);
  }
  await p.setViewportSize(desk);
  one(await search(p, "", twin.id), twin);
  one(await search(p, "", top.id), top);
  one(await search(p, "12345"), sample[24]);
  one(await search(p, "", "12345"), twin);
  one(await search(p, sample[30].nickname), sample[30]);
  await p.setViewportSize(phone);
  await fit(target(p, sample[30]), sample[30].nickname, sample[30].id);
  await shot(p, "long-nickname");
  await p.setViewportSize(desk);
  const noReads = p.metrics.directory;
  await field.fill(sample[30].nickname + "末");
  await field.press("Enter");
  await p.getByText(/64 个字符/).first().waitFor();
  assert.equal(p.metrics.directory, noReads);
  step("A11 草稿、分页和状态交集");
  const first = await search(p, "拣货");
  assert.equal(first.totalItems, 21);
  await field.fill("草稿未提交");
  const second = await submit(p, p.locator(".btn-next"), 2);
  assert.deepEqual(second.items.map(x => x.id), [sample[23].id]);
  assert.deepEqual((await submit(p, button(p, "刷新"), 2)).items, second.items);
  await status(p, "正常");
  assert.equal((await search(p, "拣货")).totalItems, 20);
  await status(p, "停用");
  one(await search(p, "拣货"), sample[23]);
  assert.equal((await search(p, "拣货", top.id)).totalItems, 0);
  await p.getByText(/没有符合|未找到/).first().waitFor();
  await shot(p, "filtered-empty");
  assert.equal((await submit(p, button(p, "重置"))).totalItems, 45);
  step("A11 空末页只补读一次");
  await search(p, "拣货");
  const calls = p.metrics.directory;
  await fault(p, route, data => { data.totalItems = 20; data.items = []; });
  await click(p, p.locator(".btn-next"), "GET", dir);
  await target(p, sample[3]).waitFor();
  assert.equal(p.metrics.directory, calls + 2);

  step("A11/A14 迟到读与切换查询");
  const hold = Promise.withResolvers(), seen = Promise.withResolvers();
  await p.route(route, async r => {
    const response = await r.fetch();
    seen.resolve();
    await hold.promise;
    await r.fulfill({ response }).catch(() => {});
  }, { times: 1 });
  await field.fill("林舟");
  await button(p, "查询").click();
  await seen.promise;
  assert.equal(await p.locator(".user-row").count(), 0);
  assert.equal(await p.locator(".el-pagination").count(), 0);
  assert.doesNotMatch(await p.locator(".admin-page").innerText(), /21\s*条/);
  try {
    one(await search(p, "NIGHT_043"), top);
  } finally { hold.resolve(); }
  await target(p, top).waitFor();
  assert.equal(await target(p, twin).count(), 0);
  console.log("PASS A11/A16 组词、回车、同名与数字分流、390px、草稿翻页、状态、重置、补读1及慢请求");
  step("A14 整页错配");
  for (const [kind, change] of [
    ["page", data => { data.request.pageNumber = 2; }],
    ["size", data => { data.request.pageSize = 10; }],
    ["profile", data => { data.items[0].profile = {}; }],
    ["subject", data => { data.items[0] = same.items[0]; }]
  ]) {
    step("A14 错配 " + kind);
    await fault(p, route, change);
    await searchBroken(p, top);
    assert.equal(await p.locator(".user-row").count(), 0);
    assert.equal(p.metrics.writes, 0);
    if (kind === "subject") await shot(p, "mismatch-account");
    one(await search(p, "", top.id), top);
  }
  const path = users + "/" + top.id;
  for (const [kind, change] of [["id", data => {
    data.id = twin.id; data.username = twin.username; data.status = twin.status;
  }], ["action", data => { data.actions = []; }]]) {
    step("A12 拒绝详情 " + kind);
    await fault(p, "**" + path, change);
    await click(p, button(target(p, top), "编辑资料"), "GET", path);
    await notice(p).waitFor();
    assert.equal(await dialog(p, "编辑资料").count(), 0);
    assert.equal(p.metrics.writes, 0);
    one(await search(p, "", top.id), top);
  }
  step("A13 同名账户恢复预览失配");
  one(await search(p, "", twin.id), twin);
  const restore = users + "/" + twin.id + "/restore-impact";
  await fault(p, "**" + restore, data => { data.accountImpact.subjectId = top.id; });
  await click(p, button(target(p, twin), "恢复"), "GET", restore);
  await notice(p).waitFor();
  assert.equal(await p.locator(".el-message-box:visible").count(), 0);
  assert.equal(p.metrics.writes, 0);
  await shot(p, "restore-mismatch");
  one(await search(p, "", twin.id), twin);
  await click(p, button(target(p, twin), "恢复"), "GET", restore);
  const confirm = p.locator(".el-message-box");
  await confirm.waitFor();
  await fit(confirm, twin.id, twin.username);
  await button(confirm, "取消").click();
  await hidden(confirm);
  assert.equal(p.metrics.writes, 0);
  console.log("PASS A13 恢复预览错配未进入确认，重查后用真实预览复核并取消，状态写入0");
  one(await search(p, "", top.id), top);
  step("A15 详情可信路径和伪造正文");
  await p.route("**" + path, r => r.fulfill({ status: 404, json: {
    code: "USER_ACCOUNT_UNAVAILABLE", message: "用户不可用", data: null, traceId: "wp05-neutral"
  }}), { times: 1 });
  await click(p, button(target(p, top), "详情"), "GET", path, 404);
  await p.getByText(/当前无法读取该账户/).first().waitFor();
  one(await search(p, "", top.id), top);
  await p.route("**" + path, r => r.fulfill({ status: 404, json: {
    code: "USER_ACCOUNT_UNAVAILABLE", message: "FAKE_PRIVATE_REASON", data: null, traceId: "wp05-untrusted"
  }}), { times: 1 });
  await click(p, button(target(p, top), "详情"), "GET", path, 404);
  await p.getByText(/未取得可信响应/).first().waitFor();
  assert.doesNotMatch(await p.locator("body").innerText(), /FAKE_PRIVATE_REASON/);
  assert.equal(await p.getByRole("dialog").count(), 0);
  assert.equal(p.metrics.writes, 0);
  console.log("PASS A12/A14/A15 控制错页、大小、资料混入、同名失配、编辑撤回及中性404，写入0");
  await p.close();
}

async function searchBroken(p, account) {
  await p.locator("#user-keyword").fill("");
  await p.locator("#user-id").fill(account.id);
  await click(p, button(p, "查询"), "GET", dir);
  await notice(p).waitFor();
}

async function edit(p, who, nickname) {
  one(await search(p, "", who.id), who);
  const data = await click(p, button(target(p, who), "编辑资料"), "GET", users + "/" + who.id);
  assert.equal(data.id, who.id);
  const win = await both(p, "编辑资料", [who.username, who.id]);
  await win.locator("#profile-nickname").fill(nickname);
  return button(win, "保存");
}

async function edits() {
  step("A12 两个真实会话原值冲突");
  const top = sample[43];
  const p = await login(), q = await login();
  await enter(p); await enter(q);
  const first = await edit(p, top, "已核对改名");
  const other = await edit(q, top, "试图覆盖");
  const endpoint = users + "/" + top.id + "/profile";
  const request = p.waitForRequest(r => r.method() === "PUT" && new URL(r.url()).pathname === endpoint);
  await click(p, first, "PUT", endpoint);
  assert.equal((await request).postDataJSON().original.nickname, "林舟");
  await click(q, other, "PUT", endpoint, 409);
  await notice(q).waitFor();
  assert.equal(p.metrics.writes, 1);
  assert.equal(q.metrics.writes, 1);
  await q.close();
  await hidden(dialog(p, "编辑资料"));
  one(await search(p, "林舟"), sample[2]);
  step("A14 丢回执");
  const action = await edit(p, sample[42], "回执未到");
  const saved = Promise.withResolvers();
  await p.route("**/users/" + sample[42].id + "/profile", async r => {
    const reply = await r.fetch();
    saved.resolve(reply.status());
    await r.abort("failed");
  }, { times: 1 });
  await action.click();
  assert.equal(await saved.promise, 200);
  await p.getByText(/结果尚未确认|结果未知|无法确认/).first().waitFor();
  assert.equal(p.metrics.writes, 2);
  await shot(p, "lost-write");
  await p.close();

  step("A14 成功后刷新故障");
  const after = await login();
  await enter(after);
  const save = await edit(after, sample[44], "回读失败");
  await after.route(route, r => r.fulfill({ status: 503, json: {
    code: "USER_STORAGE_FAILURE", message: "PRIVATE_FAILURE", traceId: "wp05-after-save"
  }}), { times: 1 });
  const failed = after.waitForResponse(r => matches(r, "GET", dir) && r.status() === 503);
  await click(after, save, "PUT", users + "/" + sample[44].id + "/profile");
  await failed;
  await after.getByText(/已保存，刷新失败/).first().waitFor();
  assert.doesNotMatch(await after.locator("body").innerText(), /PRIVATE_FAILURE/);
  assert.equal(after.metrics.writes, 1);
  // 5xx 后停访并回到认证入口。只核对已保存提示，不能截取登录表单。
  await after.locator("#login-username").waitFor();
  console.log("PASS A12/A14 两个独立会话保存 200/409、丢回执及回读失败，均无重放");
}

async function mismatch() {
  step("A10/A15 第三阶段服务与第四阶段页面");
  const p = await login();
  const [response] = await Promise.all([p.waitForResponse(r => matches(r, "GET", dir)), menu(p, "用户管理").click()]);
  assert.equal(response.status(), 404);
  await p.getByText(/版本|配套/).first().waitFor();
  assert.equal(await p.locator(".user-row").count(), 0);
  assert.equal(p.metrics.legacy, 0);
  await shot(p, "old-service");
  console.log("PASS 第三阶段服务真实404，页面提示核对版本，完整列表回退0");
}

try {
  const scenario = { fixed, edits, mismatch, ...work }[input.scene];
  const start = performance.now();
  console.log("Chromium", browser.version(), input.scene);
  await scenario();
  assert.deepEqual(faults, []);
  assert.ok(results.every(r => r.legacy === 0));
  const total = key => results.reduce((sum, r) => sum + r[key], 0);
  console.log("PASS", input.scene, "自动化ms", Math.round(performance.now() - start),
    "目录", total("directory"), "详情", total("detail"), "旧列表", total("legacy"), "业务写", total("writes"));
} catch (error) {
  const lines = (error.stack || "").match(/wp05-browser[-a-z]*\.mjs:\d+:\d+/g);
  console.error("FAIL", input.scene, stage, error.name, lines?.join(" "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
