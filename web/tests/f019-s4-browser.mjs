// 仅由 f019_browser.browse 传入独占合成样本。仅在内存比对原号、定位和人员投影，不记录原文。
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { Socket } from "node:net";
import { performance } from "node:perf_hooks";
import {
  browser, button, click, complete, desk, dialog, fault, faults, hidden, input, login, matches, menu, phone, shot, stage, step
} from "./wp05-browser-base.mjs";

const ops = "/api/admin/grants/v1/operations";
const history = ops + "/history";
const search = ops + "/search";
const oldService = input.scene === "search-previous";
const narrow = { width: 320, height: 568 };
const actions = {
  ASSIGN_ROLE: "授予角色", REVOKE_ROLE: "解除角色", BIND_PERMISSION: "添加权限", UNBIND_PERMISSION: "解除权限",
  ENABLE_ROLE: "启用角色", DISABLE_ROLE: "停用角色", ENABLE_PERMISSION: "启用权限", DISABLE_PERMISSION: "停用权限"
};
const channel = new Socket({ fd: Number(process.env.F019_SIGNAL), readable: true, writable: true });
const samples = [];
const text = (box, label) => box.getByText(label, { exact: true }).waitFor();
const focused = el => el.evaluate(e => e === document.activeElement);
const paint = p => p.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
const fast = (filter, position = "first") => ({ mode: "fast", position, ...filter });
const exact = (page, filter = {}) => ({ mode: "exact", page: String(page), ...filter });
const tail = page => {
  const row = page.items.at(-1).receipt;
  return (row.state === "CLOSED" ? "C" : "A") + row.operationId;
};
async function signal(code) {
  channel.write(code);
  const [answer] = await once(channel, "data");
  assert.equal(answer.toString(), "!");
}
async function capture(p, name) {
  await shot(p, name);
  if (input.inspect) {
    console.log("审查", name);
    await signal("#");
  }
}

// 主题在浏览器内重算浅深阶。直接核悬停结束后的文字和实际实色底，避免只检查变量名。
async function readableHover(p, control) {
  await control.hover();
  await paint(p);
  const ratio = await control.evaluate(async el => {
    await Promise.allSettled(el.getAnimations().map(animation => animation.finished));
    const brightness = color => {
      if (!/^(rgb\(|color\(srgb )/.test(color)) throw Error("需要实色");
      const rgb = color.match(/[\d.]+/g).map(Number);
      if (rgb.length !== 3) throw Error("需要三通道颜色");
      return rgb.map(c => color.startsWith("rgb(") ? c / 255 : c)
        .map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
        .reduce((value, c, i) => value + [0.2126, 0.7152, 0.0722][i] * c, 0);
    };
    if (!el.matches(":hover") || el.disabled) throw Error("未悬停在可用操作上");
    let parent = el;
    while (getComputedStyle(parent).backgroundColor === "rgba(0, 0, 0, 0)") parent = parent.parentElement;
    const text = brightness(getComputedStyle(el).color);
    const bg = brightness(getComputedStyle(parent).backgroundColor);
    return (Math.max(text, bg) + 0.05) / (Math.min(text, bg) + 0.05);
  });
  assert.ok(ratio >= 4.5);
  await p.mouse.move(2, 2);
}
async function layout(p, box, viewport) {
  await p.setViewportSize(viewport);
  await paint(p);
  const bad = await box.evaluate(win => {
    const parts = win.querySelectorAll(".el-dialog,.el-dialog__body,.el-dialog__footer,.grant-record,.history-filter," +
      ".page-actions,.page-status,.history-objects,button,input,select");
    return [...parts].filter(el => {
      if (el.matches(".skip-records:not(:focus)")) return false;
      const rect = el.getBoundingClientRect();
      return rect.left < -1 || rect.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1;
    }).map(el => [el.tagName, el.className, el.scrollWidth, el.clientWidth]);
  });
  if (bad.length) console.error("布局异常", viewport, JSON.stringify(bad));
  assert.deepEqual(bad, []);
}
function controlFailure(p, url, status, times = 1) {
  return p.route("**" + url, route => route.fulfill({ status, json: {} }), { times });
}

const compact = value => value.replace(/\s+/g, "");
const summaryText = async summary => compact(await summary.textContent());
const landscape = { width: 568, height: 320 };

// 页脚的读屏补充与视觉数量一起校验。不能把旧页的统计或“本页 0 条”当作失败态。
async function pagination(list, summary, data, query) {
  const nav = list.locator('nav[aria-label="办理记录分页"]');
  const current = nav.locator('[aria-current="page"]');
  const jump = list.locator('input[name="exact-page"]');
  const status = await summaryText(summary);
  assert.ok(status.includes("本页" + data.items.length + "条"));
  assert.equal(status.includes("已到末页"), !data.hasNext && data.items.length > 0);
  if (query?.mode === "exact") {
    assert.equal(BigInt(data.totalPages), (BigInt(data.total) + 19n) / 20n);
    assert.ok(BigInt(query.page) >= 1n && BigInt(query.page) <= 50n);
    const limited = BigInt(data.totalPages) > 50n;
    assert.equal(status.includes("可查前50页"), limited && query.page !== "50");
    assert.equal(status.includes("已达50页上限"), limited && query.page === "50");
    if (limited && query.page === "50") assert.doesNotMatch(status, /还有下一页|已到末页/);
    assert.equal(await nav.locator('[aria-label="第 51 页"]').count(), 0);
    assert.ok(status.includes("共" + data.total + "条"));
    assert.ok(status.includes("共" + data.totalPages + "页"));
    assert.equal(await list.locator('input[name="visited-page"]').count(), 0);
    assert.equal(await current.count(), Number(data.items.length > 0));
    if (data.items.length) {
      assert.ok(status.includes("第" + query.page + "页"));
      assert.equal(await current.getAttribute("aria-label"), "第 " + query.page + " 页");
    }
    if (data.total === "0") assert.equal(await jump.count(), 0);
    if (BigInt(data.totalPages) > 1n) assert.equal(await jump.count(), 1);
  } else {
    assert.ok(!Object.hasOwn(data, "total"));
    assert.equal(await jump.count(), 0);
    if (data.hasNext || query?.position === "after") assert.doesNotMatch(status, /共\d+条/);
  }
  const next = button(nav, "下一页");
  if (data.hasNext || await next.count()) assert.equal(await next.isEnabled(), data.hasNext && query?.page !== "50");
}

// 普通列表和待核首续页都核实位置，不能把代理丢失续页头后的首页接到旧页。
function checkView(data, view, position) {
  assert.equal(data.view, view);
  assert.equal(data.position, position);
  assert.ok(!Object.hasOwn(data, "earlierPending"));
  if (view === "pending") {
    assert.ok(data.items.every(({ receipt }) => ["PENDING", "CLAIMED"].includes(receipt.state)));
  }
}

async function open(failed = false) {
  const p = await login(input["管理员"]);
  // 登录后工作台也可能有在途首读。等其完成再为本次进入角色管理的首读登记监听与故障。
  await p.waitForLoadState("networkidle");
  const list = dialog(p, "我的授权办理");
  const entry = button(p.locator(".grant-summary"), "我的授权办理");
  const cards = list.locator(".grant-record");
  const summary = list.locator('.page-status[role="status"]');
  const control = name => button(list, name);
  const requests = [];
  p.on("request", request => {
    const url = new URL(request.url());
    const headers = request.headers();
    const view = headers["x-grant-view"];
    if (url.pathname !== search && url.pathname !== history) {
      if (view !== undefined || headers["x-reference-grant-directory"] !== undefined) faults.push(stage);
      return;
    }
    if (view !== "retained" && !(url.pathname === history && view === "pending")) faults.push(stage);
    if (headers["x-grant-directory"] !== undefined || headers["x-grant-operation"] !== undefined) faults.push(stage);
    requests.push({ path: url.pathname, method: request.method(), query: [...url.searchParams],
      marker: headers["x-reference-grant-directory"], after: headers["x-grant-after"], view });
  });
  // 冻结失败首读，趁后台核对尚未结束开窗。开窗必须等原读取退出，不能取消它或另起一次核对。
  const release = Promise.withResolvers();
  if (failed) await p.route("**" + history, async route => {
    await release.promise;
    await route.fulfill({ status: 503, json: {} });
  }, { times: 1 });
  const background = p.waitForResponse(r => matches(r, "GET", history));
  await Promise.all([p.waitForRequest(r => new URL(r.url()).pathname === history),
    click(p, menu(p, "角色管理"), "GET", "/api/admin/roles")]);
  await complete(p);
  if (!failed) assert.equal((await background).status(), oldService ? 400 : 200);
  assert.deepEqual(requests, [{ path: history, method: "GET", query: [], marker: undefined, after: undefined, view: "retained" }]);
  const original = failed || oldService ? undefined : (await (await background).json()).data;
  if (!failed && !oldService) {
    assert.ok(original);
    checkView(original, "retained", "first");
    assert.ok(!Object.hasOwn(original, "currentUsers"));
  }

  // 单次页面操作只准一次列表读取，不以连续拉取前页实现跳转。登录重认证路径另外计数。
  async function read(trigger, query, { after, sample, status = 200, malformed = false, view = "retained",
    unconfirmed = false } = {}) {
    const start = performance.now(), before = requests.length;
    const path = query ? search : history;
    const data = await click(p, trigger, "GET", path, status);
    await paint(p);
    assert.equal(requests.length - before, 1);
    const request = requests.at(-1);
    assert.deepEqual({ ...request, query: request.query.sort() },
      { path, method: "GET", marker: "current", after, query: Object.entries(query ?? {}).sort(), view });
    if (status !== 200 || malformed || unconfirmed) {
      await summary.filter({ hasText: /读取失败|未能核清/ }).waitFor();
      assert.doesNotMatch(await summaryText(summary), /共\d+|末页|本页\d+|第\d+页共/);
      assert.equal(await list.locator(".history-name,[aria-current=page]").count(), 0);
      if (query?.mode === "exact") assert.equal(await cards.count(), 0);
      if (status === 400 || status === 404 || unconfirmed) {
        if (unconfirmed) assert.ok(data.view !== view ||
          (path === history && !Object.hasOwn(data, "position")));
        await list.getByText(/未能确认办理记录范围，请先完成配套升级/).waitFor();
        await summary.filter({ hasText: /待办未核实/ }).waitFor();
        assert.ok(await control("重试核对待办").isEnabled());
        assert.equal(await control("逐页查看").count(), 0);
        assert.equal(await list.locator(".grant-record,.history-objects,input[name=exact-page],input[name=visited-page]").count(), 0);
      }
      assert.equal(requests.length - before, 1);
      return;
    }
    checkView(data, view, path === history ? (after ? "after" : "first") : query.position);
    assert.ok(Array.isArray(data.currentUsers));
    await summary.filter({ hasText: /本页\s*\d+\s*条/ }).waitFor();
    if (sample) samples.push({ sample, ms: Math.round((performance.now() - start) * 10) / 10,
      bytes: Buffer.byteLength(JSON.stringify(data)) });
    for (const [k, v] of Object.entries(query ?? {})) assert.equal(data[k], v);
    await pagination(list, summary, data, query);
    assert.equal(await cards.count(), data.items.length);
    const actual = await cards.evaluateAll(rows => rows.map(el => [
      el.querySelector("strong").innerText, el.querySelector("time").dateTime,
      [...el.querySelectorAll(".history-ids")].map(id => id.textContent)
    ]));
    assert.deepEqual(actual, data.items.map(({ receipt }) => {
      const { subjectId, roleId, permissionId } = receipt.target;
      return [actions[receipt.action], receipt.createdAt, [subjectId && "账户 ID " + subjectId,
        roleId && "角色 ID " + roleId, permissionId && "权限 ID " + permissionId].filter(Boolean)];
    }));
    assert.equal(requests.length - before, 1);
    return data;
  }

  const first = await read(failed ? async () => {
    try {
      await entry.click();
      await list.waitFor();
      await paint(p);
      assert.equal(requests.length, 1);
    } finally {
      release.resolve();
    }
    assert.equal((await background).status(), 503);
  } : entry, exact(1), oldService ? { status: 404 } : { sample: failed ? undefined : "开窗精确首页" });
  if (first && original) assert.deepEqual(first.items, original.items);

  const form = list.locator("#grant-filters");
  const start = form.locator('input[type="date"][name="from"]'), end = form.locator('input[type="date"][name="to"]');
  const selection = form.locator('select[name="action"]');
  const apply = button(form, "查询"), clear = button(form, "重置"), refresh = control("刷新列表");
  const field = list.locator('input[name="exact-page"]');
  const pageButton = page => control("第 " + page + " 页");
  const dirty = list.locator("#grant-filter-status.sr-only");
  await form.waitFor();
  await list.locator(".guide").filter({ hasText: /本人在保留期内可查看的办理记录/ }).waitFor();
  for (const el of [start, end, selection, apply, clear, refresh]) assert.ok(await el.isVisible());
  assert.equal(await list.getByRole("button", { name: /统计与跳页|返回快速|^筛选$/ }).count(), 0);
  assert.equal(await dirty.count(), 0);

  async function values(filter = {}) {
    assert.equal(await start.inputValue(), filter.from ?? "");
    assert.equal(await end.inputValue(), filter.to ?? "");
    assert.equal(await selection.inputValue(), filter.action ?? "");
  }
  await values();
  async function draft({ from, to, action } = {}) {
    const before = requests.length;
    await start.fill(from ?? "");
    await end.fill(to ?? "");
    await selection.selectOption(action ?? "");
    await values({ from, to, action });
    await dirty.waitFor();
    assert.ok(await refresh.isDisabled());
    assert.ok(await apply.isEnabled() && await clear.isEnabled());
    if (await field.count()) assert.ok(await field.isDisabled());
    if (await cards.count()) assert.ok(await cards.first().getByRole("button").first().isDisabled());
    assert.equal(await list.locator('nav[aria-label="办理记录分页"] button:enabled').count(), 0);
    assert.equal(requests.length, before);
  }
  async function jump(page, filter = {}, options) {
    await field.fill(String(page));
    return read(() => field.press("Enter"), exact(page, filter), options);
  }
  return { p, list, cards, summary, control, requests, first, read, form, start, end, selection, draft,
    apply, clear, dirty, values, pageButton, refresh, field, jump, entry };
}

async function filters(s) {
  const { p, list, requests, draft, start, end, apply, selection, form, field, values, dirty, cards } = s;
  step("常驻查询条件。非法与未应用草稿禁止翻页、核对，Esc 还原原条件且不请求");
  const before = requests.length;
  const oldRows = await cards.allTextContents();
  await draft({ from: "2026-12-21", to: "2026-12-20" });
  assert.equal(await selection.locator("option").count(), 9);
  assert.ok(await s.control("全部待核").isDisabled());
  assert.ok(await field.isDisabled());
  await apply.click();
  await form.getByRole("alert").waitFor();
  assert.ok(await focused(end));
  await selection.selectOption("ENABLE_ROLE");
  assert.equal(await end.getAttribute("aria-invalid"), "true");
  await form.getByText("登记止日不能早于登记起日。").waitFor();
  await start.fill("");
  await hidden(form.getByRole("alert"));
  await end.fill("");
  for (const [field, invalid] of [[start, "0999-01-01"], [end, "10000-01-01"]]) {
    await field.evaluate((el, value) => {
      el.value = value;
      el.dispatchEvent(new Event("input", { bubbles: true }));
    }, invalid);
    assert.ok(await field.evaluate(el => !el.validity.valid));
    await apply.click();
    await form.getByRole("alert").waitFor();
    assert.ok(await focused(field));
    await field.fill("");
  }
  assert.deepEqual(await cards.allTextContents(), oldRows);
  await layout(p, list, narrow);
  await start.press("Escape");
  await hidden(dirty);
  await values();
  assert.ok(await form.isVisible() && await field.isEnabled());
  await draft({ action: "ASSIGN_ROLE" });
  await end.press("Escape");
  await hidden(dirty);
  await values();
  assert.deepEqual(await cards.allTextContents(), oldRows);
  assert.equal(requests.length, before);
  await layout(p, list, desk);
}

async function compareSelection(s, all, filter, sample) {
  const { p, list, draft, apply, read, summary, control, clear, values, jump, dirty, start, selection } = s;
  const matched = all.filter(({ receipt }) => {
    const day = receipt.createdAt.slice(0, 10);
    return (!filter.action || receipt.action === filter.action) && (!filter.from || day >= filter.from) &&
      (!filter.to || day <= filter.to);
  });
  await draft(filter);
  if (sample) {
    await readableHover(p, apply);
    await capture(p, "s4-05-filter");
    await layout(p, list, phone);
    await capture(p, "s4-06-filter-phone");
    await layout(p, list, desk);
  }
  const first = await read(sample ? () => apply.press("Enter") : apply, exact(1, filter), { sample });
  await values(filter);
  await hidden(dirty);
  assert.deepEqual(first.items, matched.slice(0, 20));
  assert.equal(first.total, String(matched.length));
  assert.equal(first.totalPages, String(Math.ceil(matched.length / 20)));
  if (!sample) return;

  await readableHover(p, clear);
  await capture(p, "s4-07-filtered");
  // 已生效条件与草稿不相混。取消后保留原范围，确认没有偷偷恢复到全部。
  const before = s.requests.length;
  await draft({ action: "ENABLE_ROLE" });
  const applied = compact(await dirty.innerText());
  for (const expected of [actions[filter.action], filter.from, filter.to]) assert.ok(applied.includes(expected));
  await capture(p, "s4-07-draft");
  assert.equal(await control("撤销更改").count(), 0);
  await selection.press("Escape");
  assert.ok(await focused(selection));
  await hidden(dirty);
  await values(filter);
  await draft({ action: "ENABLE_ROLE" });
  await start.press("Escape");
  await hidden(dirty);
  await values(filter);
  assert.equal(s.requests.length, before);

  for (const size of [narrow, landscape]) {
    await layout(p, list, size);
    await list.locator(".grant-record").last().scrollIntoViewIfNeeded();
    await summary.scrollIntoViewIfNeeded();
    assert.ok(await summary.evaluate(el => el.getBoundingClientRect().top >= 0 && el.getBoundingClientRect().bottom <= innerHeight));
    assert.match(await summaryText(summary), /筛选/);
    await capture(p, size === narrow ? "s4-07-filtered-narrow" : "s4-07-filtered-landscape");
  }
  const second = await read(control("下一页"), exact(2, filter));
  assert.deepEqual(second.items, matched.slice(20, 40));
  const region = list.locator(".history-rows");
  assert.ok(await focused(region));
  assert.ok(await region.locator(".grant-record").first().evaluate(el => {
    const box = el.getBoundingClientRect();
    return box.top >= 0 && box.top < innerHeight / 2;
  }));
  await capture(p, "s4-07-landscape-start");
  await layout(p, list, desk);
  assert.deepEqual(await read(apply, exact(1, filter), { sample: "同条件精确重查" }), first);
  const last = Math.ceil(matched.length / 20);
  const exactLast = await jump(last, filter, { sample: "筛选末页直达" });
  assert.deepEqual(exactLast.items, matched.slice((last - 1) * 20));
  await capture(p, "s4-08-combined");

  step("只在精确读取故障后显式逐页查看，同一筛选序列与精确页逐笔匹配");
  await controlFailure(p, search + "?*", 503);
  await read(s.refresh, exact(last, filter), { status: 503 });
  await values(filter);
  const fallback = await read(control("逐页查看"), fast(filter));
  assert.deepEqual(fallback.items, first.items);
  const next = await read(control("下一页"), fast(filter, "after"), { after: tail(fallback) });
  assert.deepEqual(next.items, second.items);
  assert.deepEqual(await read(apply, exact(1, filter)), first);
}

async function searchFlow(s) {
  const { p, list, requests, first, read, pageButton, summary, field, control, refresh, jump, clear, cards, entry, values } = s;
  step("常驻查询与直接数字页。重新开窗独立取数，不复用后台首读，故障下与原逐页顺序对照");
  const all = [...first.items];
  await readableHover(p, control("关闭"));
  await readableHover(p, button(cards.first(), "复查回执"));
  assert.equal(first.total, String(input.count));
  assert.equal(first.totalPages, "5");
  for (let n = 1; n <= 5; n++) assert.ok(await pageButton(n).isVisible());
  await capture(p, "s4-01-first");
  const opened = requests.length;
  if (await pageButton(1).isEnabled()) await pageButton(1).click();
  await paint(p);
  assert.equal(requests.length, opened);
  const direct = await read(pageButton(5), exact(5));
  assert.equal(direct.items.length, 2);
  await control("关闭").click();
  await hidden(list);
  assert.deepEqual(await read(entry, exact(1)), first);
  await controlFailure(p, search + "?*", 503);
  await read(refresh, exact(1), { status: 503 });
  await capture(p, "s4-01-unavailable");
  let previous = await read(control("逐页查看"), undefined, { sample: "故障后逐页首页" });
  assert.deepEqual(previous.items, first.items);
  while (previous.hasNext && all.length < input.count) {
    previous = await read(control("下一页"), undefined, { after: tail(previous) });
    all.push(...previous.items);
  }
  assert.equal(all.length, input.count);
  assert.equal(new Set(all.map(i => i.receipt.operationId)).size, input.count);
  assert.ok(createHash("sha256").update(all.map(i => i.receipt.operationId).join("")).digest("hex") === input.order);
  const last = Math.ceil(input.count / 20);
  assert.equal(last, 5);
  assert.deepEqual(direct.items, previous.items);
  step("同条件查询回首页，键盘拒绝非法页码，直达并重核前后页");
  const one = await read(s.apply, exact(1), { sample: "全部精确首页" });
  assert.deepEqual(one.items, first.items);
  assert.equal(one.total, String(input.count));
  assert.equal(one.totalPages, String(last));
  await capture(p, "s4-02-count");
  const before = requests.length;
  for (const value of ["", "0", "01", "-1", "1.1", "1e1", " 2", "2 ", "６", "6", "1", "461168601842738792"]) {
    await field.fill(value);
    await field.press("Enter");
    await list.locator("#grant-page-error").waitFor();
    assert.ok(await focused(field));
    assert.equal(await field.inputValue(), value);
    assert.equal(await field.getAttribute("aria-invalid"), "true");
  }
  // 十八位越界输入在原生单行框内滚动。核对外框与提示均可见，键盘全选纠正后再逐控件检查。
  await p.setViewportSize(narrow);
  await paint(p);
  assert.ok(await field.evaluate(el => el.getBoundingClientRect().left >= 0 &&
    el.getBoundingClientRect().right <= innerWidth && el.value.length === 18));
  assert.ok(await list.locator("#grant-page-error").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await field.selectText();
  await field.press("6");
  await field.press("Enter");
  await list.locator("#grant-page-error").waitFor();
  assert.equal(await field.inputValue(), "6");
  assert.equal(requests.length, before);
  await layout(p, list, narrow);
  await layout(p, list, desk);
  assert.deepEqual(await read(refresh, exact(1)), one);
  assert.equal(await field.inputValue(), "");
  assert.equal(await field.getAttribute("aria-invalid"), "false");
  assert.equal(await list.locator("#grant-page-error").count(), 0);
  const five = await jump(last, {}, { sample: "全部末页直达" });
  assert.deepEqual(five.items, previous.items);
  assert.match(await summaryText(summary), /已到末页/);
  assert.ok(await focused(summary));
  const bar = await list.locator(".el-dialog__footer").boundingBox();
  const close = await control("关闭").boundingBox();
  const status = await summary.boundingBox();
  assert.ok(Math.abs(close.x + close.width - bar.x - bar.width) < 1);
  assert.ok(Math.abs(close.y + close.height / 2 - status.y - status.height / 2) < 2);
  await capture(p, "s4-03-jump");
  await layout(p, list, narrow);
  await capture(p, "s4-04-narrow");
  await layout(p, list, landscape);
  await layout(p, list, { width: 770, height: 500 }); // 同宽桌面的两倍放大等效视口
  await layout(p, list, desk);
  await field.fill("3");
  const three = await read(control("前往"), exact(3));
  assert.deepEqual(three.items, all.slice(40, 60));
  assert.deepEqual(await read(pageButton(5), exact(5)), five);
  const four = await read(control("上一页"), exact(4));
  assert.deepEqual(four.items, all.slice(60, 80));
  assert.deepEqual(await read(refresh, exact(4)), four);
  assert.deepEqual(await read(control("下一页"), exact(5)), five);
  const check = button(cards.first(), "复查回执");
  const views = requests.length;
  const receipt = await click(p, check, "GET", ops + "/result");
  assert.deepEqual(receipt, five.items[0].receipt);
  await cards.first().getByText(/回执与原办理记录一致/).waitFor();
  assert.equal(requests.length, views);
  await filters(s);
  step("跨页的按日、单边和日期动作交集。各方向单选与全部逐页序列按号核对");
  const action = "UNBIND_PERMISSION";
  const day = all.find(i => i.receipt.action === action).receipt.createdAt.slice(0, 10);
  await compareSelection(s, all, { from: day, to: day, action }, "日期与动作交集");
  for (const selected of Object.keys(actions)) await compareSelection(s, all, { action: selected });
  for (const filter of [{ from: day }, { to: day }, { from: "1000-01-01", to: "9999-12-31" }, { to: "1000-01-01" }]) {
    await compareSelection(s, all, filter);
  }
  await list.getByText(/没有符合条件的可见记录/).waitFor();
  await capture(p, "s4-09-empty");
  assert.deepEqual(await read(clear, exact(1)), first);
  await values();
  assert.ok(await clear.isVisible());

  step("受控空集、范围缩小、503 与回显错误仅用于验证前端分支，不代替真实服务证据");
  const target = "**" + search + "?*";
  await fault(p, target, page => { page.total = "41"; page.totalPages = "3"; });
  await read(refresh, exact(1));
  await fault(p, target, page => Object.assign(page,
    { total: "40", totalPages: "2", outOfRange: true, items: [], currentUsers: [], hasNext: false }));
  await jump(3);
  assert.match(await summaryText(summary), /第3页已不存在/);
  assert.equal(await cards.count(), 0);
  assert.ok(await control("上一页").isDisabled());
  await fault(p, target, page => Object.assign(page,
    { total: "0", totalPages: "0", outOfRange: true, items: [], currentUsers: [], hasNext: false }));
  await jump(2);
  assert.match(await summaryText(summary), /第2页已不存在.*当前范围没有可见记录/);
  assert.doesNotMatch(await summary.innerText(), /已到末页/);
  assert.equal(await summary.locator("strong").filter({ hasText: /第 \d+ 页/ }).count(), 0);
  assert.equal(await field.count(), 0);
  await read(refresh, exact(2));
  await controlFailure(p, search + "?*", 503);
  await jump(1, {}, { status: 503 });
  assert.equal(await cards.count(), 0);
  await list.getByText(/未能核清第 1 页/).waitFor();
  await read(refresh, exact(1));
  await fault(p, target, page => { page.page = "2"; });
  await read(refresh, exact(1), { malformed: true });
  assert.equal(await cards.count(), 0);
  await read(refresh, exact(1));

  step("精确等待时禁止重复、禁止换范围，移焦后不抢焦点");
  const started = Promise.withResolvers(), release = Promise.withResolvers();
  await p.route(target, async route => {
    started.resolve();
    await release.promise;
    await route.continue();
  }, { times: 1 });
  const loading = read(control("下一页"), exact(2));
  try {
    await started.promise;
    await summary.filter({ hasText: /正在.*第\s*2\s*页/ }).waitFor();
    for (const el of [s.apply, clear, refresh, s.start, s.end, s.selection, control("全部待核")]) assert.ok(await el.isDisabled());
    assert.equal(await list.locator('nav[aria-label="办理记录分页"] button:enabled').count(), 0);
    await p.keyboard.press("Enter");
    await control("关闭").focus();
  } finally {
    release.resolve();
  }
  await loading;
  assert.ok(await focused(control("关闭")));
  await read(pageButton(1), exact(1));
  step("真实撤去完整读取资格，重核全部与单选授予，两次独立重读均不再显示授予");
  await signal("?");
  const limited = await read(refresh, exact(1));
  const expected = all.filter(i => i.receipt.action !== "ASSIGN_ROLE");
  assert.equal(limited.total, String(expected.length));
  assert.deepEqual(limited.items, expected.slice(0, 20));
  assert.equal(await cards.getByText("授予角色", { exact: true }).count(), 0);
  await capture(p, "s4-10-current");
  await compareSelection(s, expected, { action: "ASSIGN_ROLE" });
  assert.match(await summaryText(summary), /共0条/);
  await capture(p, "s4-11-authorized");
  assert.equal(await field.count(), 0);
  assert.equal(await cards.count(), 0);
  assert.equal(await list.locator(".history-name").count(), 0);
}

// 拒绝后立即撤下旧资料。冻结的是下一次权限读取，绝不等它成功后才检查窗口。
async function deniedWhileRefreshing(s, trigger, path) {
  const { p, list, summary, cards } = s;
  await controlFailure(p, path + (path === search ? "?*" : ""), 403);
  const context = "/api/auth/access-context";
  const release = Promise.withResolvers();
  await p.route("**" + context, async route => {
    await release.promise;
    await route.continue();
  }, { times: 1 });
  const refreshed = p.waitForResponse(r => matches(r, "GET", context));
  try {
    await Promise.all([
      p.waitForRequest(r => new URL(r.url()).pathname === context),
      click(p, trigger, "GET", path, 403)
    ]);
    await paint(p);
    assert.equal(await cards.count(), 0);
    assert.equal(await list.locator(".history-name,.grant-clue,.history-result").count(), 0);
    assert.doesNotMatch((await summary.allTextContents()).join(""), /共|可见|末页|本页/);
    await hidden(list);
    assert.equal(await p.locator(".grant-record:visible,.history-objects:visible,.page-status:visible").count(), 0);
  } finally {
    release.resolve();
    assert.equal((await refreshed).status(), 200);
  }
}

// 两个测试库分别有 0 或 1 项未决。待核视图不继承日期或动作筛选，返回只重读已提交的查询。
async function pendingVisit(s, items, applied, filter) {
  const { p, list, read, control, summary, form, requests, values } = s;
  const before = requests.length;
  const pending = await read(control("全部待核"), undefined, { view: "pending" });
  assert.deepEqual(pending.items, items);
  // 两个样本都没有员工对象，不得捎带最近查询中的目录资料。
  assert.deepEqual(pending.currentUsers, []);
  assert.equal(pending.hasNext, false);
  await hidden(form);
  await list.locator(".guide").filter({ hasText: /全部待核，不限登记时间/ }).waitFor();
  assert.match(await summaryText(summary), /全部待核/);
  assert.doesNotMatch(await summaryText(summary), /已筛选|共\d+条|共\d+页/);
  if (!items.length) {
    await list.getByText(/当前没有可查看的待核申请.*请勿重提/).waitFor();
    assert.ok(await control("重试核对待办").isEnabled());
  } else {
    await capture(p, "s4-claimed-pending");
  }
  assert.deepEqual(await read(control("返回办理记录"), exact(1, filter)), applied);
  await form.waitFor();
  await values(filter);
  const views = requests.slice(before).map(r => r.view);
  assert.deepEqual(views, ["pending", "retained"]);
  assert.equal(p.metrics.writes, 0);
  console.log("全部待核、返回办理记录首页 GET", views.join(" → "));
}

async function interrupted() {
  step("在途首读失败。开窗、筛选和精确空集都不能替代原无条件恢复");
  const s = await open(true);
  const { p, draft, apply, list, control, clear, read, refresh, requests, entry, cards, values } = s;
  const waiting = list.getByText(/尚未核实本人待办，新办理已暂停/);
  const recover = control("重试核对待办");
  await waiting.waitFor();
  const filter = { action: "BIND_PERMISSION" };
  await draft(filter);
  const applied = await read(apply, exact(1, filter));
  await waiting.waitFor();
  await pendingVisit(s, [], applied, filter);
  await waiting.waitFor();
  await draft({ to: "1000-01-01" });
  assert.equal((await read(apply, exact(1, { to: "1000-01-01" }))).total, "0");
  await waiting.waitFor();
  await read(clear, exact(1));
  await waiting.waitFor();
  await capture(p, "s4-00-recovery-held");
  await controlFailure(p, history, 503);
  await read(recover, undefined, { status: 503 });
  await waiting.waitFor();
  await read(recover);
  await hidden(waiting);
  await hidden(recover);
  await values();
  await read(apply, exact(1));

  step("受控丢失范围回显、旧视图、错视图和首读缺位置均拒绝。最后仅由真实原首读恢复");
  await fault(p, "**" + search + "?*", data => { delete data.view; });
  await read(refresh, exact(1), { unconfirmed: true });
  await fault(p, "**" + search + "?*", data => { data.view = "recent"; });
  await read(refresh, exact(1), { unconfirmed: true });
  await fault(p, "**" + history, data => { data.view = "pending"; });
  await read(recover, undefined, { unconfirmed: true });
  await fault(p, "**" + history, data => { delete data.position; });
  await read(recover, undefined, { unconfirmed: true });
  await read(recover);
  await hidden(waiting);
  await hidden(recover);
  await read(apply, exact(1));

  step("受控整次拒绝使旧展示、人员和统计消失。两次 401 后不再读取，回到身份核实流程");
  await deniedWhileRefreshing(s, refresh, search);
  await read(entry, exact(1));
  await controlFailure(p, search + "?*", 503);
  await read(refresh, exact(1), { status: 503 });
  await read(control("逐页查看"));
  assert.ok(await list.locator(".history-name").count());
  await deniedWhileRefreshing(s, control("下一页"), history);
  await read(entry, exact(1));
  assert.ok(await list.locator(".history-name").count());
  await deniedWhileRefreshing(s, button(cards.first(), "复查回执"), ops + "/result");
  await read(entry, exact(1));
  await controlFailure(p, search + "?*", 401, 2);
  const before = requests.length;
  await click(p, refresh, "GET", search, 401);
  await hidden(list);
  await p.waitForLoadState("networkidle");
  assert.equal(requests.length - before, 2);
  assert.deepEqual(requests.at(-1), requests.at(-2));
  assert.equal(await p.locator(".grant-record,.page-status,.history-objects").count(), 0);
  assert.deepEqual(p.metrics, { directory: 0, detail: 0, legacy: 0, writes: 0 });
  await p.close();
}

async function previous(s) {
  step("旧服原首读 400、开窗及带条件查询 404。保留升级提示，禁止回退未限定范围的历史");
  const { p, requests, read, draft, apply, control, clear, values } = s;
  await capture(p, "s4-old-count-unavailable");
  const filter = { action: "UNBIND_PERMISSION" };
  await draft(filter);
  await read(apply, exact(1, filter), { status: 404 });
  await values(filter);
  await capture(p, "s4-old-filter-unavailable");
  await read(clear, exact(1), { status: 404 });
  await values();
  await read(control("重试核对待办"), undefined, { status: 400 });
  await values();
  // 沿用旧服第三张取证位置，改核窗口约定无法确认时，重置和显式核对也不能解锁。
  await capture(p, "s4-old-compatible");
  assert.deepEqual(requests.map(request => request.path), [history, search, search, search, history]);
}

async function claimed(s) {
  step("真实全部待核入口。只读同一笔已受理记录，返回办理记录重取第一页");
  const { p, list, cards, first } = s;
  assert.equal(first.items.length, 1);
  await pendingVisit(s, first.items, first);
  step("已受理原号先核对，再检查确认范围、安全焦点、键盘循环与取消");
  const card = cards.first();
  const original = first.items[0].receipt;
  assert.equal(original.state, "CLAIMED");
  const check = button(card, "核对本次提交");
  assert.deepEqual(await click(p, check, "GET", ops + "/result"), original);
  const stop = button(card, "尝试停止本次办理");
  const prompt = dialog(p, "尝试停止本次办理");
  const confirm = button(prompt, "确认尝试停止"), cancel = button(prompt, "继续保留");
  await stop.press("Enter");
  await prompt.locator("button:focus").waitFor();
  assert.ok(await focused(cancel));
  await readableHover(p, confirm);
  assert.ok(await focused(cancel));
  await prompt.getByText(/尚不确定本次是否已提交.*已提交的结果会保留.*不会撤销已生效的授权.*封存/).waitFor();
  await text(prompt, "已受理，结果待核对");
  assert.equal(await prompt.locator("strong").innerText(), actions[original.action]);
  assert.equal(await prompt.locator("time").getAttribute("datetime"), original.createdAt);
  assert.equal(await prompt.locator(".history-objects").innerText(), await card.locator(".history-objects").innerText());
  await capture(p, "s4-claimed");
  await layout(p, prompt, narrow);
  await capture(p, "s4-claimed-narrow");
  await p.keyboard.press("Tab");
  assert.ok(await focused(confirm));
  await p.keyboard.press("Tab");
  assert.ok(await focused(cancel));
  await p.keyboard.press("Escape");
  await hidden(prompt);
  await paint(p);
  assert.ok(await focused(stop));
  assert.equal(p.metrics.writes, 0);
  await layout(p, list, desk);
  step("已受理明确停止，真实同号封存与复查，不重放写请求");
  await stop.click();
  const [active, stopped] = await Promise.all([
    p.waitForResponse(r => matches(r, "GET", ops + "/active")),
    click(p, confirm, "POST", ops + "/seal")
  ]);
  assert.equal(active.status(), 200);
  assert.equal((await active.json()).data.receipt.operationId, original.operationId);
  assert.equal(stopped.operationId, original.operationId);
  assert.equal(stopped.result, "SEALED");
  await hidden(prompt);
  const closed = cards.filter({ hasText: "本次已停止，未生效" }).first();
  await closed.waitFor();
  assert.equal(await button(closed, "尝试停止本次办理").count(), 0);
  assert.deepEqual(await click(p, button(closed, "复查回执"), "GET", ops + "/result"), stopped);
  await closed.getByText(/回执与原办理记录一致/).waitFor();
  await capture(p, "s4-sealed");
}

try {
  assert.equal(input.version, "s4");
  assert.ok(["search", "search-previous", "claimed"].includes(input.scene));
  if (input.scene === "search") await interrupted();
  step("真实登录，核对后台首读和打开窗口的目录偏好");
  const s = await open();
  await ({ search: searchFlow, "search-previous": previous, claimed })[input.scene](s);
  assert.deepEqual(s.p.metrics, { directory: 0, detail: 0, legacy: 0, writes: input.scene === "claimed" ? 1 : 0 });
  assert.deepEqual(faults, []);
  console.log("PASS", input.scene, "实测样本", JSON.stringify(samples), "额外目录、详情、业务写",
    s.p.metrics.directory, s.p.metrics.detail, s.p.metrics.writes);
} catch (error) {
  const lines = [...String(error.stack).matchAll(/(f019-s4-browser|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, error.name, lines.join(","));
  process.exitCode = 1;
} finally {
  channel.destroy();
  await browser.close();
}
