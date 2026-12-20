// F019-A 与 review-04 共用真实登录、生产预览和独占合成库。只保存脱敏截图、计数和时长。
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { Socket } from "node:net";
import { performance } from "node:perf_hooks";
import {
  browser, button, click, desk, dialog, enter, faults, hidden, input, login, matches, phone, shot, stage, step
} from "./wp05-browser-base.mjs";

const ops = "/api/admin/grants/v1/operations";
const history = ops + "/history";
const context = "/api/auth/access-context";
const panel = "我的授权办理";
const current = !input.previous;
const pause = new Socket({ fd: Number(process.env.F019_SIGNAL), readable: true, writable: true });
async function signal(code) {
  pause.write(code);
  const [answer] = await once(pause, "data");
  assert.equal(answer.toString(), "!");
}
async function capture(p, name) {
  await shot(p, name);
  if (input.inspect) {
    console.log("审查", name);
    await signal("#");
  }
}
const paint = p => p.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))));
const focused = el => el.evaluate(e => e === document.activeElement);
const text = (box, value) => box.getByText(value, { exact: true }).waitFor();

function ordered(pages) {
  const ids = pages.flatMap(r => r.items.map(x => x.receipt.operationId));
  assert.equal(new Set(ids).size, ids.length);
  assert.ok(createHash("sha256").update(ids.join("")).digest("hex") === input.order);
}

async function rendered(cards, items) {
  const actions = { ASSIGN_ROLE: "授予角色", REVOKE_ROLE: "解除角色", BIND_PERMISSION: "添加权限",
    UNBIND_PERMISSION: "解除权限", ENABLE_ROLE: "启用角色", DISABLE_ROLE: "停用角色",
    ENABLE_PERMISSION: "启用权限", DISABLE_PERMISSION: "停用权限" };
  const actual = await cards.evaluateAll(rows => rows.map(row => [
    row.querySelector("header strong").textContent, row.querySelector("time").dateTime,
    [...row.querySelectorAll(".history-ids")].map(e => e.textContent).join(" · ")
  ]));
  assert.deepEqual(actual, items.map(({ receipt: r }) => {
    const { subjectId, roleId, permissionId } = r.target;
    const ids = [subjectId && "账户 ID " + subjectId, roleId && "角色 ID " + roleId,
      permissionId && "权限 ID " + permissionId].filter(Boolean);
    return [actions[r.action], r.createdAt, ids.join(" · ")];
  }));
}

async function open() {
  const p = await login(input["管理员"]);
  const list = dialog(p, panel);
  const summary = list.locator(".page-status");
  const cards = list.locator(".grant-record");
  const entry = button(p.locator(".grant-summary"), panel);
  const control = name => button(list, name);
  const counts = { history: 0, context: 0, result: 0 };
  p.on("request", req => {
    const path = new URL(req.url()).pathname;
    if (path === history) counts.history++;
    if (path === context) counts.context++;
    if (path === ops + "/result") counts.result++;
  });
  const [initial] = await Promise.all([
    p.waitForResponse(r => matches(r, "GET", history) && r.status() === 200), enter(p)
  ]);
  const start = (await initial.json()).data;
  assert.equal(initial.request().headers()["x-reference-grant-directory"], undefined);
  await paint(p);
  const entryReads = counts.history;
  async function go(trigger, number, painted) {
    const before = counts.history;
    const result = await click(p, trigger, "GET", history);
    await text(list, "第 " + number + " 页");
    await paint(p);
    painted?.();
    assert.equal(counts.history - before, 1);
    assert.equal(await cards.count(), result.items.length);
    await rendered(cards, result.items);
    assert.equal(await control("下一页").isEnabled(), result.hasNext);
    assert.equal(await control("上一页").isEnabled(), number > 1);
    if (current) {
      await text(summary, "本页 " + result.items.length + " 条");
      await text(summary, result.hasNext ? "还有下一页" : "已到末页");
      const total = number === 1 && !result.hasNext;
      assert.equal(await summary.getByText(/本次可见共/).count(), Number(total));
      if (total) await text(summary, "本次可见共 " + result.items.length + " 条");
    }
    return result;
  }
  const page = await go(entry, 1);
  const { currentUsers, ...records } = page;
  assert.deepEqual(records, start);
  if (Object.hasOwn(page, "currentUsers")) {
    assert.ok(Array.isArray(currentUsers));
    const subjects = new Set(page.items.map(i => i.receipt.target.subjectId).filter(Boolean));
    for (const user of currentUsers) assert.ok(subjects.delete(user.userId));
  }
  assert.equal(counts.history, entryReads + 1);
  console.log("进入用户管理、打开弹窗历史 GET", entryReads, counts.history - entryReads);
  return { p, list, cards, summary, entry, control, counts, page, go };
}

async function layout(p, list, width, height) {
  await p.setViewportSize({ width, height });
  await paint(p);
  const problems = await list.locator(".grant-history").evaluate(el => {
    const clipped = item => {
      const rect = item.getBoundingClientRect();
      return rect.left < -1 || rect.right > innerWidth + 1 || item.scrollWidth > item.clientWidth + 1;
    };
    const errors = [el, ...el.querySelectorAll(".el-dialog__body,.el-dialog__footer,.page-actions,button,input,.page-status")]
      .filter(e => !e.matches(".skip-records:not(:focus)") && clipped(e))
      .map(e => [e.tagName, e.className, e.clientWidth, e.scrollWidth]);
    if (innerHeight > 400 && el.getBoundingClientRect().bottom > innerHeight + 1) errors.push(["bottom"]);
    return errors;
  });
  if (problems.length) console.error("布局异常", width, height, JSON.stringify(problems));
  assert.deepEqual(problems, []);
  // 跳过记录的辅助按钮平时按设计裁剪，须在键盘焦点到达时单独验证完整可见。
  await p.keyboard.press("Tab");
  const skip = list.locator(".skip-records");
  await skip.focus();
  assert.ok(await skip.evaluate(e => e === document.activeElement && e.clientWidth >= e.scrollWidth &&
    e.getBoundingClientRect().left >= 0 && e.getBoundingClientRect().right <= innerWidth));
  await skip.press("Enter");
  assert.ok(await focused(list.locator(".page-status")));
}

async function tabTo(p, el, limit = 6) {
  for (let n = 0; n < limit && !(await focused(el)); n++) await p.keyboard.press("Tab");
  assert.ok(await focused(el));
  assert.ok(await el.evaluate(e => {
    const scroller = e.closest(".el-dialog__body")?.getBoundingClientRect();
    const rect = e.getBoundingClientRect();
    return rect.top >= (scroller?.top ?? 0) - 1 && rect.bottom <= (scroller?.bottom ?? innerHeight) + 1;
  }));
}

async function boundary({ p, list, page, go, control }) {
  assert.equal(page.items.length, Math.min(20, input.count));
  assert.equal(page.hasNext, input.count > 20);
  if (!input.count) await text(list, "本页没有可查看的办理记录。");
  await capture(p, "01-first");
  const pages = [page];
  for (let offset = 20; offset < input.count; offset += 20) {
    const next = await go(control("下一页"), pages.length + 1);
    assert.equal(next.items.length, Math.min(20, input.count - offset));
    assert.equal(next.hasNext, input.count > offset + 20);
    pages.push(next);
  }
  ordered(pages);
  if (page.hasNext) {
    await capture(p, "02-last");
    assert.deepEqual(await go(control("返回首页"), 1), page);
  }
  await layout(p, list, 320, 568);
  await capture(p, "03-narrow");
  if (input.pending) {
    await tabTo(p, list.locator(".skip-records"));
    await tabTo(p, control("核对本次提交"));
    await tabTo(p, control("停止尚未执行的申请"));
  }
}

const rounded = value => Number(value.toFixed(1));
async function compare({ p, entry, counts, list, page, control, go }) {
  const pages = [page];
  const measurements = [];
  // 只累计操作到页码可见后两帧的时间。逐页校验和截图都在各段计时之外。
  let elapsed, start;
  const record = async (label, action) => {
    const reads = counts.history;
    elapsed = 0;
    start = performance.now();
    await action();
    measurements.push([label, counts.history - reads, rounded(elapsed)]);
    start = undefined;
  };
  async function visit(trigger, n) {
    const result = await go(trigger, n, () => {
      if (start !== undefined) elapsed += performance.now() - start;
    });
    if (pages[n - 1]) assert.deepEqual(result, pages[n - 1]);
    else pages.push(result);
    if (start !== undefined) start = performance.now();
  }
  await capture(p, "01-first");
  await record("reopen", async () => {
    await control("关闭").click();
    await hidden(list);
    await visit(entry, 1);
  });
  for (let i = 0; i <= input.rounds; i++) {
    step("跨五页直接回首页和回访第二页");
    await record("next", () => visit(control("下一页"), 2));
    for (let n = 3; n <= 5; n++) await visit(control("下一页"), n);
    if (!i) {
      ordered(pages);
      await capture(p, "02-last");
    }
    await record("home", async () => {
      if (current) return visit(control("返回首页"), 1);
      for (let n = 4; n >= 1; n--) await visit(control("上一页"), n);
    });
    for (let n = 2; n <= 5; n++) await visit(control("下一页"), n);
    await record("second", async () => {
      if (current) {
        const field = list.locator('input[name="visited-page"]');
        await field.fill("2");
        await visit(() => field.press("Enter"), 2);
      } else {
        for (let n = 4; n >= 2; n--) await visit(control("上一页"), n);
      }
    });
    if (!i) await capture(p, "03-revisit");
    await visit(control("上一页"), 1);
  }
  assert.equal(counts.history, 3 + (input.rounds + 1) * (current ? 11 : 16));
  console.log("对照", current ? "A" : "review-04", JSON.stringify({ counts, measurements }));
}

async function flow({ p, list, control, cards, summary, entry, go, counts, page }) {
  step("分页状态和键盘导航");
  await capture(p, "01-first");
  const advance = control("下一页");
  const back = control("返回首页");
  const retry = control("刷新列表");
  const field = list.locator('input[name="visited-page"]');
  await tabTo(p, list.locator(".skip-records"));
  await p.keyboard.press("Enter");
  assert.ok(await focused(summary));
  await p.keyboard.press("Tab");
  assert.ok(await focused(advance));
  const second = await go(() => p.keyboard.press("Enter"), 2);
  assert.ok(await focused(summary));
  await capture(p, "02-next");
  await go(advance, 3);
  await go(advance, 4);
  await go(advance, 5);
  await capture(p, "03-last");
  step("窄屏、低高度与焦点");
  for (const size of [[320, 568], [375, 667], [390, 844], [768, 1024], [568, 320]]) {
    await layout(p, list, ...size);
    if (size[0] === 320) await capture(p, "04-narrow");
  }
  await go(() => retry.press("Enter"), 5);
  assert.ok(await summary.evaluate(el => document.activeElement === el &&
    el.getBoundingClientRect().top >= 0 && el.getBoundingClientRect().bottom <= innerHeight));
  await p.setViewportSize(phone);
  step("非法页码零请求，纠正后断线保留输入");
  const reads = counts.history;
  for (const value of ["", "0", "5", "1.1", "2e0", "99999999999999999999"]) {
    await field.fill(value);
    await field.press("Enter");
    await list.getByRole("alert").waitFor();
    assert.ok(await focused(field));
    assert.equal(counts.history, reads);
  }
  await field.fill("5");
  await field.press("Enter");
  await capture(p, "05-invalid");
  await field.fill("2");
  await p.route("**" + history, route => route.fulfill({ status: 503, json: {
    code: "CORE_UNAVAILABLE", message: "服务暂不可用。", data: null
  } }), { times: 1 });
  await click(p, () => field.press("Enter"), "GET", history, 503);
  await summary.getByText(/读取失败/).waitFor();
  await list.getByText(/未能读取第 2 页，仍显示第 5 页/).waitFor();
  assert.equal(await field.inputValue(), "2");
  assert.equal(await cards.count(), 1);
  assert.doesNotMatch(await summary.innerText(), /已到末页|共|本页/);
  await list.locator(".grant-clue").waitFor();
  await capture(p, "06-retry");
  assert.deepEqual(await go(control("返回该页"), 2), second);
  assert.equal(await field.count(), 0);
  await capture(p, "07-revisit");
  await p.setViewportSize(desk);
  step("一次首页读取，慢响应不能重复提交或抢走用户移开的焦点");
  const waiting = Promise.withResolvers(), release = Promise.withResolvers();
  await p.route("**" + history, async route => {
    waiting.resolve();
    await release.promise;
    await route.continue();
  }, { times: 1 });
  const returning = go(() => back.press("Enter"), 1);
  try {
    await waiting.promise;
    await summary.getByText(/正在核对本人办理记录… 第 1 页/).waitFor();
    for (const ctrl of [back, advance, retry, control("上一页")]) assert.ok(await ctrl.isDisabled());
    await p.keyboard.press("Enter");
    await control("关闭").focus();
    // 只冻结响应取等待态，不能为逐图检查延长实际请求或改变生产超时时间。
    await shot(p, "08-reading");
  } finally {
    release.resolve();
  }
  assert.deepEqual(await returning, page);
  assert.ok(await focused(control("关闭")));
  await p.keyboard.press("Escape");
  await hidden(list);
  assert.ok(await focused(entry));
  await go(entry, 1);
  assert.deepEqual(await go(advance, 2), second);
  assert.deepEqual(await go(back, 1), page);
  assert.ok(await focused(summary));
  await capture(p, "09-home");
  step("真实动作权限变化，服务拒绝旧位置并按现权从首页恢复");
  await go(advance, 2);
  await signal("?");
  const prior = counts.history;
  const [first] = await Promise.all([
    p.waitForResponse(r => matches(r, "GET", history) && r.status() === 200),
    click(p, retry, "GET", history, 409)
  ]);
  const resolved = (await first.json()).data;
  assert.ok(resolved.items.length === 3 && resolved.items.every(x => x.receipt.action === "ASSIGN_ROLE"));
  await list.getByText(/办理记录已变化，已返回第一页/).waitFor();
  assert.equal(counts.history - prior, 2);
  assert.equal(await cards.count(), 3);
  assert.equal(await summary.getByText(/共/).count(), 0);
  await capture(p, "10-current-rights");
  const clue = list.locator(".grant-clue");
  await click(p, button(clue, "核对本次提交"), "GET", ops + "/result", 403);
  await hidden(list);
  assert.equal(await p.locator(".grant-record:visible, .grant-clue:visible").count(), 0);
  await p.locator(".grant-feedback").filter({ hasText: /当前权限已变化，已关闭办理记录/ }).waitFor();
  await capture(p, "11-denied");
}

async function settle({ p, list, control, counts, cards, go }) {
  assert.equal(await list.locator(".grant-record.unresolved").count(), 3);
  await signal("?");
  const before = counts.context;
  const result = await go(control("刷新列表"), 1);
  assert.equal(result.items.filter(x => x.receipt.result === "NOT_EXECUTED").length, 3);
  await p.waitForLoadState("networkidle");
  assert.equal(counts.context - before, 3);
  assert.equal(await cards.count(), 12);
  assert.equal(await list.locator(".grant-record.unresolved").count(), 0);
  console.log("一次刷新确认三笔终态，权限上下文读取", counts.context - before);
}

async function parallel({ p, list, control, counts, cards, go, entry }) {
  step("两笔按号查证后发先至，列表补读故障仍保留两个独立结果");
  const active = list.locator(".grant-record.unresolved");
  assert.equal(await active.count(), 2);
  await signal("?");
  const held = Promise.withResolvers(), release = Promise.withResolvers();
  await p.route("**" + ops + "/result", async route => {
    held.resolve();
    await release.promise;
    await route.continue();
  }, { times: 1 });
  await p.route("**" + history, route => route.fulfill({ status: 503, json: {} }), { times: 2 });
  const results = list.locator(".history-result").filter({ hasText: "本次未执行" });
  const before = counts.history;
  try {
    await button(active.first(), "核对本次提交").click();
    await held.promise;
    await click(p, button(active.last(), "核对本次提交"), "GET", ops + "/result");
    await results.first().waitFor();
    await list.getByText(/暂未取得本人办理记录/).waitFor();
  } finally {
    release.resolve();
  }
  await results.nth(1).waitFor();
  await list.getByText(/暂未取得本人办理记录/).waitFor();
  assert.equal(counts.history - before, 2);
  assert.equal(counts.result, 2);
  assert.equal(await cards.count(), 0);
  const retained = await results.allInnerTexts();
  assert.equal(new Set(retained).size, 2);
  await capture(p, "13-parallel");
  await button(results.first(), "知道了").click();
  assert.deepEqual(await results.allInnerTexts(), retained.slice(1));
  await control("关闭").click();
  await hidden(list);
  assert.equal(await p.locator(".grant-feedback").filter({ hasText: "本次未执行" }).count(), 1);
  await go(entry, 1);
  assert.equal(await results.count(), 0);
  assert.equal(await active.count(), 0);
}

async function late({ p, list, control, counts, go, entry }) {
  step("发起两笔查证，先翻页关窗，终态返回后重开列表失败");
  const active = list.locator(".grant-record.unresolved");
  assert.equal(await active.count(), 2);
  const release = Promise.withResolvers();
  await p.route("**" + ops + "/result", async route => {
    await release.promise;
    await route.continue();
  }, { times: 2 });
  try {
    for (const row of [active.first(), active.last()]) {
      await Promise.all([
        p.waitForRequest(r => new URL(r.url()).pathname === ops + "/result"),
        button(row, "核对本次提交").click()
      ]);
    }
    await go(control("下一页"), 2);
    await control("关闭").click();
    await hidden(list);
    await signal("?");
  } finally {
    release.resolve();
  }
  const outside = p.locator(".grant-feedback").filter({ hasText: "本次未执行" });
  await outside.nth(1).waitFor();
  const retained = await outside.allInnerTexts();
  assert.equal(new Set(retained).size, 2);
  await p.route("**" + history, route => route.fulfill({ status: 503, json: {} }), { times: 1 });
  await click(p, entry, "GET", history, 503);
  await list.getByText(/暂未取得本人办理记录，请重试返回首页/).waitFor();
  const results = list.locator(".history-result").filter({ hasText: "本次未执行" });
  assert.deepEqual(await results.allInnerTexts(), retained);
  for (const name of ["下一页", "上一页", "刷新列表"]) assert.ok(await control(name).isDisabled());
  await capture(p, "14-late");
  await go(control("返回首页"), 1);
  assert.equal(await results.count(), 0);
  assert.equal(counts.history, 5);
  assert.equal(counts.result, 2);
}

async function stop({ p, list, page, cards, control }) {
  step("明确停止，已提交后丢失响应，按原号核对，重登复查");
  const row = cards.first();
  const original = page.items[0].receipt;
  assert.equal(original.state, "PENDING");
  await button(row, "停止尚未执行的申请").click();
  await button(p, "继续保留").click();
  assert.equal(p.metrics.writes, 0);
  await button(row, "停止尚未执行的申请").click();
  await p.route("**" + ops + "/seal", async route => {
    const response = await route.fetch({ maxRetries: 0 });
    assert.equal(response.status(), 200);
    await route.abort("failed");
  }, { times: 1 });
  const [verified] = await Promise.all([
    p.waitForResponse(r => matches(r, "GET", ops + "/result")),
    button(p, "确认停止").click()
  ]);
  const final = (await verified.json()).data;
  assert.equal(final.operationId, original.operationId);
  assert.equal(final.result, "NOT_EXECUTED");
  await list.getByText(/已按最新顺序/).waitFor();
  assert.equal(p.metrics.writes, 1);
  await capture(p, "12-confirmed");
  await control("关闭").click();
  await hidden(list);
  await click(p, button(p, "退出登录"), "POST", "/api/auth/logout", 204);
  await p.locator("#login-username").waitFor();
  assert.equal(await p.locator(".grant-record, .grant-clue").count(), 0);
  await p.close();
  const again = await open();
  assert.ok(again.page.items.every(i => i.receipt.state === "CLOSED"));
  let found = false;
  for (let n = 2; n <= 4; n++) {
    const result = await again.go(again.control("下一页"), n);
    if (result.items.some(i => i.receipt.operationId === original.operationId && i.receipt.result === "NOT_EXECUTED")) {
      found = true;
    }
  }
  assert.ok(found);
  const last = await again.go(again.control("下一页"), 5);
  assert.equal(last.items.length, 1);
  const recovered = await again.go(() => again.list.locator('input[name="visited-page"]').fill("2")
    .then(() => again.control("返回该页").click()), 2);
  assert.ok(recovered.items.every(i => i.receipt.state === "CLOSED"));
  assert.equal(again.p.metrics.writes, 0);
  await again.p.close();
}

try {
  step(input.scene);
  const state = await open();
  await ({ boundary, flow, compare, settle, parallel, late, stop })[input.scene](state);
  assert.equal(state.p.metrics.writes, input.scene === "stop" ? 1 : 0);
  assert.deepEqual(faults, []);
  console.log("PASS", input.scene, input.count ?? "", JSON.stringify(state.counts), "业务写", state.p.metrics.writes);
} catch (error) {
  const lines = [...String(error.stack).matchAll(/(f019-browser|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, error.name, lines.join(","));
  process.exitCode = 1;
} finally {
  pause.destroy();
  await browser.close();
}
