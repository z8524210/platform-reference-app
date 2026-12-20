// 两版均由独占库启动。先完成真实流程和截图。新版另在末尾做只读故障注入，不保存模拟画面。
import assert from "node:assert/strict";
import {
  browser, button, click, desk, dialog, enter, faults, fit, hidden, input, matches,
  login, phone, shot, stage, step
} from "./wp05-browser-base.mjs";

const previous = process.env.UX_PREVIOUS === "1";
const stopLabel = input.version === "s4" ? "停止本次申请" : "停止尚未执行的申请";
const more = input.more;
const root = "/api/admin/grants/v1/operations";
const url = root + (previous ? "/recent" : "/history");
const direct = !previous && input.version === "s4";
const search = root + "/search";
const rows = result => previous ? result : result.items.map(item => item.receipt);
const resultUrl = root + "/result";

async function position(list, number) {
  const label = "第 " + number + " 页";
  if (direct) await list.locator(".page-status").filter({ hasText: label }).waitFor();
  else await list.getByText(label, { exact: true }).waitFor();
}

async function descriptions(cards) {
  // 仅回传布尔结果。每个操作须引用本行唯一的上下文，不能将操作号用于 DOM 标识。
  assert.ok(await cards.evaluateAll(records => records.length > 0 && records.every(card => {
    const expected = ["strong", "time"].map(selector => card.querySelector(selector)?.innerText);
    const identities = [...card.querySelectorAll(".history-ids")];
    if (!identities.length) return false;
    expected.push(...identities.map(e => e.innerText));
    const actions = [...card.querySelectorAll("button")];
    return actions.length > 0 && actions.every(control => {
      const id = control.getAttribute("aria-describedby");
      if (!/^g-row-\d+$/.test(id) || document.querySelectorAll("#" + id).length !== 1) return false;
      const detail = document.getElementById(id);
      return card.contains(detail) && expected.every(part => part && detail.textContent.includes(part));
    });
  })));
}

async function exclusive(p, list, cards, entries) {
  step("F026 同一资源不同回执互斥，键盘复查原号");
  const selected = entries[1];
  const peer = entries[2];
  assert.deepEqual(selected.target, peer.target);
  assert.notEqual(selected.operationId, peer.operationId);
  assert.notEqual(selected.action, peer.action);
  const read = button(cards.nth(1), "复查回执");
  const other = button(cards.nth(2), "复查回执");
  const release = Promise.withResolvers();
  // 仅延迟一次真实查号 GET。保留原请求及原服务响应，不构造回执。
  await p.route("**" + resultUrl, async route => {
    if (route.request().method() !== "GET") return route.fallback();
    await release.promise;
    await route.continue();
  }, { times: 1 });
  async function checkBusy() {
    try {
      await read.press("Enter");
      await cards.nth(1).locator("button.is-loading").waitFor();
      assert.equal(await list.locator(".grant-record button.is-loading").count(), 1);
      assert.ok(await other.isDisabled());
      assert.ok(await button(cards.first(), "核对本次提交").isEnabled());
    } finally {
      release.resolve();
    }
  }
  const [response] = await Promise.all([p.waitForResponse(r => matches(r, "GET", resultUrl)), checkBusy()]);
  assert.equal(response.status(), 200);
  assert.deepEqual((await response.json()).data, selected);
  const feedback = "已复查，回执与原办理记录一致。";
  await cards.nth(1).getByText(feedback, { exact: true }).waitFor();
  assert.equal(await list.getByText(feedback, { exact: true }).count(), 1);
  assert.ok(await other.isEnabled());
  assert.ok(await read.isEnabled());
}

async function injectHistory(p, status, body) {
  await p.route("**" + url, async route => {
    if (route.request().method() !== "GET") return route.fallback();
    await route.fulfill({ status, headers: { "cache-control": "no-store" }, json: body });
  }, { times: 1 });
}

// 先用真实统计页完成操作与截图。此后仅让重开时的统计失败一次，显式改从首页逐页读。
async function sequential(p, list, entry, first) {
  step("F019 统计暂不可用，人工选择逐页查看，保留真实续查和恢复场景");
  await button(list, "关闭").click();
  await hidden(list);
  await p.route("**" + search + "?*", r => r.fulfill({ status: 503, json: {} }), { times: 1 });
  const failed = await click(p, entry, "GET", search, 503);
  assert.deepEqual([...new URL(failed.url()).searchParams].sort(), [["mode", "exact"], ["page", "1"]]);
  const status = list.locator(".page-status");
  await status.filter({ hasText: "读取失败" }).waitFor();
  assert.doesNotMatch(await status.textContent(), /共|本页|末页/);
  assert.equal(await list.locator(".grant-record").count(), 0);
  const page = await click(p, button(list, "逐页查看"), "GET", url);
  assert.deepEqual(page.items, first.items);
  assert.equal(page.view, "retained");
  assert.equal(page.position, "first");
  assert.ok(!Object.hasOwn(page, "earlierPending"));
  assert.equal(page.hasNext, first.hasNext);
  assert.equal(Object.hasOwn(page, "total"), false);
  await status.filter({ hasText: "本页 " + page.items.length + " 条" }).waitFor();
  assert.equal(await list.locator(".grant-record").count(), page.items.length);
  return page;
}

async function failedPage(p, list, cards, entries, go) {
  step("F019 受控 GET 异常前先进入真实第二页");
  const refresh = button(list, "刷新列表");
  const next = button(list, "下一页");
  const second = await go(next, 2);
  assert.equal(second.length, 1);
  const secondText = await cards.first().innerText();
  const anchor = "C" + entries.at(-1).operationId;
  const reads = [];
  function track(request) {
    if (request.method() !== "GET" || new URL(request.url()).pathname !== url) return;
    const after = request.headers()["x-grant-after"];
    reads.push(after === undefined ? "首页" : after === anchor ? "原页" : "未知位置");
  }
  p.on("request", track);
  try {
    const message = "办理状态已变化，请重新核对。";
    for (const [status, code, text] of [[503, "CORE_UNAVAILABLE", "服务暂不可用。"],
      [409, "REFERENCE_GRANT_MISMATCH", "办理参数或确认信息不一致，请核对原办理记录。"],
      [409, "REFERENCE_GRANT_MISMATCH", message], [409, "REFERENCE_GRANT_CHANGED", "状态未知。"]]) {
      step("F019 受控 GET 异常，旧页保留并手动恢复");
      reads.length = 0;
      await injectHistory(p, status, { code, message: text, data: null });
      await click(p, refresh, "GET", url, status);
      await list.getByText(/暂未取得本人办理记录/).waitFor();
      await position(list, 2);
      assert.equal(await cards.count(), 1);
      assert.equal(await cards.first().innerText(), secondText);
      assert.ok(await refresh.isEnabled());
      assert.ok(await next.isDisabled());
      assert.deepEqual(reads, ["原页"]);
      assert.deepEqual(await go(refresh, 2), second);
      await hidden(list.getByText(/暂未取得本人办理记录/));
      assert.deepEqual(reads, ["原页", "原页"]);
    }
    step("F019 代理遗失定位时，保留第二页和明确的失败提示");
    reads.length = 0;
    await p.route("**" + url, async route => {
      const headers = { ...route.request().headers() };
      delete headers["x-grant-after"];
      await route.continue({ headers });
    }, { times: 1 });
    assert.deepEqual(rows(await click(p, refresh, "GET", url)), entries);
    await list.getByText(/未能定位下一页/).waitFor();
    await position(list, 2);
    assert.equal(await cards.count(), 1);
    assert.equal(await cards.first().innerText(), secondText);
    assert.deepEqual(await go(refresh, 2), second);
    step("F019 受控 GET 409 稳定码及原提示，仅一次真实无锚首页");
    reads.length = 0;
    await injectHistory(p, 409, { code: "REFERENCE_GRANT_CHANGED", message, data: null });
    const [homepage] = await Promise.all([
      p.waitForResponse(r => matches(r, "GET", url) && r.status() === 200),
      click(p, refresh, "GET", url, 409)
    ]);
    assert.deepEqual(rows((await homepage.json()).data), entries);
    await list.getByText(/办理记录已变化，已返回第一页/).waitFor();
    await position(list, 1);
    await cards.nth(entries.length - 1).waitFor();
    assert.ok(await button(list, "上一页").isDisabled());
    assert.ok(await next.isEnabled());
    assert.deepEqual(reads, ["原页", "首页"]);
  } finally {
    p.off("request", track);
  }
}

async function absent(p, list, cards, first) {
  step("F019 受控 GET 暂缺本号，只按号核对，不允许直接停止");
  // 只从先前真实短页中暂时去掉一项。两次查号走真实服务，第一次自动重读模拟暂时不可用。
  const rest = first.items.slice(1);
  if (direct) {
    assert.equal(first.view, "retained");
    assert.equal(first.position, "first");
    assert.ok(!Object.hasOwn(first, "earlierPending"));
    assert.ok(Array.isArray(first.currentUsers));
  }
  const subjects = new Set(rest.map(item => item.receipt.target.subjectId));
  const partial = direct ? { ...first, items: rest, currentUsers: first.currentUsers.filter(u => subjects.has(u.userId)) }
    : { items: rest, hasNext: false };
  await injectHistory(p, 200, { code: "0", message: "success", data: partial });
  await click(p, button(list, "刷新列表"), "GET", url);
  const clue = list.locator(".grant-clue");
  await clue.waitFor();
  if (direct) {
    // 未筛选的完整首页意外缺少原号，核对入口应主动展开，允许键盘收起和重开。
    assert.ok(await clue.evaluate(el => el.open));
    await clue.getByText(/核对对象或停止办理.*全部待核.*登记日期、动作/).waitFor();
    const toggle = clue.locator("summary");
    await toggle.press("Enter");
    assert.ok(!await clue.evaluate(el => el.open));
    await toggle.press("Enter");
    assert.ok(await clue.evaluate(el => el.open));
  }
  assert.equal(await cards.count(), rest.length);
  assert.equal(await button(list, stopLabel).count(), 0);
  assert.equal(await button(list, "尝试停止本次办理").count(), 0);
  await injectHistory(p, 503, { code: "CORE_UNAVAILABLE", message: "服务暂不可用。", data: null });
  const [verified] = await Promise.all([
    click(p, button(clue, "核对本次提交"), "GET", resultUrl),
    p.waitForResponse(r => matches(r, "GET", url) && r.status() === 503)
  ]);
  assert.deepEqual(verified, first.items[0].receipt);
  await clue.getByText(/已核对，已登记，尚未执行/).waitFor();
  await list.getByText(/暂未取得本人办理记录/).waitFor();
  if (direct) assert.ok(await clue.evaluate(el => el.open));
  assert.equal(await list.getByText(/配套升级/).count(), 0);
  assert.equal(await button(list, stopLabel).count(), 0);
  assert.equal(await button(list, "尝试停止本次办理").count(), 0);
  const [receipt, page] = await Promise.all([
    click(p, button(clue, "核对本次提交"), "GET", resultUrl),
    p.waitForResponse(r => matches(r, "GET", url))
  ]);
  assert.deepEqual(receipt, first.items[0].receipt);
  assert.equal(page.status(), 200);
  assert.deepEqual((await page.json()).data, first);
  await hidden(clue);
  await button(cards.first(), stopLabel).waitFor();
  assert.equal(await cards.count(), first.items.length);
  await fit(cards.first(), "已登记，尚未执行", "desk-check", "user:directory:read");
}

async function run() {
  step("管理员检索并核对本人办理");
  const p = await login(input["管理员"]);
  await enter(p);
  const list = dialog(p, "我的授权办理");
  const panel = p.locator(".grant-summary");
  await panel.getByText(/1 项办理待核对/).waitFor();
  const entry = button(panel, "我的授权办理");
  const reads = [];
  function track(request) {
    const address = new URL(request.url());
    if (address.pathname !== search && address.pathname !== url) return;
    const headers = request.headers();
    reads.push([request.method(), address.pathname, [...address.searchParams].sort(),
      headers["x-reference-grant-directory"] === "current", Object.hasOwn(headers, "x-grant-after"), headers["x-grant-view"]]);
  }
  if (direct) p.on("request", track);
  async function read(trigger, number, exact) {
    if (!exact) return click(p, trigger, "GET", url);
    const before = reads.length;
    const page = await click(p, trigger, "GET", search);
    assert.equal(page.view, "retained");
    assert.equal(page.mode, "exact");
    assert.ok(!Object.hasOwn(page, "position") && !Object.hasOwn(page, "earlierPending"));
    assert.equal(page.page, String(number));
    assert.equal(page.total, more ? "21" : "10");
    assert.equal(page.totalPages, more ? "2" : "1");
    assert.equal(page.outOfRange, false);
    const status = list.locator(".page-status");
    await status.filter({ hasText: "本页 " + page.items.length + " 条" }).waitFor();
    assert.ok((await status.textContent()).includes("共 " + page.total + " 条"));
    assert.deepEqual(reads.slice(before),
      [["GET", search, [["mode", "exact"], ["page", String(number)]], true, false, "retained"]]);
    return page;
  }
  const first = await read(entry, 1, direct);
  const entries = rows(first);
  assert.equal(entries.length, more ? 20 : 10);
  assert.equal(entries.filter(item => item.state !== "CLOSED").length, 1);
  assert.equal(entries[0].state, "PENDING");
  if (!previous) assert.equal(first.hasNext, more);
  const cards = list.locator(".grant-record");
  const next = button(list, "下一页");
  const last = button(list, "上一页");
  const refresh = button(list, "刷新列表");
  await cards.nth(entries.length - 1).waitFor();
  assert.ok(await last.isDisabled());
  assert.equal(await next.isEnabled(), previous || more);
  const { roleId, permissionId } = input.expected;
  await fit(cards.first(), previous ? "绑定权限" : "添加权限", "角色 ID " + roleId,
    "权限 ID " + permissionId, "已登记，尚未执行");
  if (!previous) await fit(cards.first(), "desk-check", "user:directory:read");
  const go = async (btn, number, exact = direct) => {
    const result = await read(btn, number, exact);
    await position(list, number);
    const values = rows(result);
    if (values.length) await cards.nth(values.length - 1).waitFor();
    assert.equal(await cards.count(), values.length);
    return values;
  };
  if (more) {
    step("F019 翻页、刷新、上一页");
    const second = await go(next, 2);
    assert.equal(second.length, 1);
    assert.equal(new Set([...entries, ...second].map(v => v.operationId)).size, 21);
    assert.equal(await next.isDisabled(), !previous);
    assert.ok(await last.isEnabled());
    assert.deepEqual(await go(refresh, 2), second);
    await shot(p, "f019-last");
    assert.deepEqual(await go(last, 1), entries);
    await fit(cards.first(), "已登记");
    assert.ok(await next.isEnabled());
  } else {
    step("F025 登记时名称、编号与未决优先");
    await shot(p, "f025-history");
    await p.setViewportSize(phone);
    await fit(cards.first(), "角色 ID " + roleId, "权限 ID " + permissionId);
    await shot(p, "f025-history-mobile");
    await p.setViewportSize(desk);
    step("F026 终态复查只读");
    const closed = cards.nth(1);
    const receipt = await click(p, button(closed, "复查回执"), "GET", root + "/result");
    assert.deepEqual(receipt, entries[1]);
    const feedback = previous ? "已核对，结果未变。" : "已复查，回执与原办理记录一致。";
    await closed.getByText(feedback, { exact: true }).waitFor();
    await shot(p, "f026-checked");
    await p.setViewportSize(phone);
    await closed.getByText(feedback, { exact: true }).scrollIntoViewIfNeeded();
    await shot(p, "f026-checked-mobile");
    await p.setViewportSize(desk);
    step("F019 末页按钮和空翻");
    if (previous) {
      assert.equal((await go(next, 2)).length, 0);
      await list.getByText("本页没有可查看的办理记录。").waitFor();
      await shot(p, "f019-end");
    } else {
      assert.ok(await next.isDisabled());
      assert.deepEqual(await go(refresh, 1), entries);
      assert.ok(await next.isDisabled());
      await shot(p, "f019-end");
    }
  }
  assert.equal(p.metrics.writes, 0);
  assert.deepEqual(faults, []);
  console.log("PASS", previous ? "review-03" : direct ? "S4" : "review-04",
    more ? "21 笔逐号一致" : "10 笔历史与原号复查", "写入 0");
  if (!previous) {
    step("F025 真实历史操作按钮的时间、动作及目标说明");
    await descriptions(cards);
    if (more) await exclusive(p, list, cards, entries);
    console.log("PASS 真实历史按钮上下文", more ? "同资源互斥，仅本号显示复查中" : "含未决核对与停止");
    const before = reads.length;
    const initial = direct ? await sequential(p, list, entry, first) : first;
    if (direct) {
      p.off("request", track);
      assert.deepEqual(reads.slice(before), [
        ["GET", search, [["mode", "exact"], ["page", "1"]], true, false, "retained"],
        ["GET", url, [], true, false, "retained"]
      ]);
    }
    if (more) await failedPage(p, list, cards, entries, (trigger, number) => go(trigger, number, false));
    else await absent(p, list, cards, initial);
    assert.equal(p.metrics.writes, 0);
    assert.deepEqual(faults, []);
    console.log("PASS 受控 GET 模拟", more ? "异常保留原页，稳定 409 仅返回一次首页" : "未决暂缺，按原号找回", "写入 0");
  }
  await p.close();
}
try {
  await run();
} catch (error) {
  const lines = [...String(error.stack).matchAll(/(ux-r3-history|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, error.name, lines.join(","));
  process.exitCode = 1;
} finally {
  await browser.close();
}
