// 只配合 f019_s4_pages.py 运行。原号仅在内存逐项比对，不作为截图名、计量标签或日志。
import assert from "node:assert/strict";
import { performance } from "node:perf_hooks";
import {
  browser, faults, input, login, button, menu, dialog, click, complete, shot, desk, matches, hidden
} from "../../web/tests/wp05-browser-base.mjs";

const root = "/api/admin/grants/v1/operations/";
const size = input.size;
const last = Math.min(50, Math.ceil(size / 20));
const paint = p => p.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
const whole = trigger => typeof trigger === "function" ? trigger() : trigger.click();
const round = n => Math.round(n * 10) / 10;
let step = 0;
const rows = [];
const widths = [];
const http = [];
const pending = input.earlier ?? [];

// 记录请求发出时所处的步骤。只记类别和状态码，即使 HTTP 错误页没有 JSON 也能追溯首败。
function observe(p) {
  const requests = [];
  p.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (!path.startsWith(root)) return;
    const kind = path.slice(root.length);
    requests.push(request);
    http.push([step, ["history", "search", "result", "active", "seal"].includes(kind) ? kind : "other", 0]);
  });
  p.on("response", response => {
    const index = requests.indexOf(response.request());
    if (index >= 0) http[index][2] = response.status();
  });
  return requests;
}

function listRequest(request, view, directory, after) {
  const headers = request.headers();
  assert.equal(request.method(), "GET");
  assert.equal(headers["x-grant-view"], view);
  assert.equal(headers["x-reference-grant-directory"], directory ? "current" : undefined);
  assert.equal(headers["x-grant-after"], after);
  assert.equal(headers["x-grant-operation"], undefined);
}

function retained(data, number, directory, action) {
  assert.equal(data.view, "retained");
  assert.ok(!Object.hasOwn(data, "earlierPending"));
  assert.equal(data.position, directory ? undefined : "first");
  const unresolved = action ? pending.filter(row => row.receipt.action === action) : pending;
  const active = unresolved.slice((number - 1) * 20, number * 20);
  assert.deepEqual(data.items.slice(0, active.length), active);
  const facts = (action && input.selections ? input.selections : input.pages)[number].slice(active.length);
  const closed = data.items.slice(active.length);
  assert.deepEqual(closed.map(x => x.receipt.operationId), facts.map(row => row[0]));
  const projection = new Map();
  for (const { receipt } of active) {
    const userId = receipt.target.subjectId;
    if (userId) projection.set(userId, { userId, username: "window.agent", nickname: "window.agent" });
  }
  for (const [index, { receipt }] of closed.entries()) {
    const [, verb, key1, key2] = facts[index];
    assert.equal(receipt.state, "CLOSED");
    assert.equal(receipt.action, verb);
    if (verb === "REVOKE_ROLE") {
      assert.equal(receipt.result, "NOT_EXECUTED");
      assert.deepEqual(receipt.target, { subjectId: key1, roleId: key2, permissionId: null });
      projection.set(key1, { userId: key1, username: "sample" + (Number(key1) - 330000), nickname: "模拟员工" });
    } else {
      assert.ok(verb === "BIND_PERMISSION" || verb === "UNBIND_PERMISSION");
      assert.equal(receipt.result, "CHANGED");
      assert.deepEqual(receipt.target, { subjectId: null, roleId: key1, permissionId: key2 });
    }
  }
  if (directory) {
    assert.deepEqual(data.currentUsers, [...projection.values()].sort((a, b) => Number(a.userId) - Number(b.userId)));
  } else assert.ok(!Object.hasOwn(data, "currentUsers"));
}

async function exercise() {
  const p = await login();
  await p.waitForLoadState("networkidle");
  const reads = observe(p);
  const [initial] = await Promise.all([
    p.waitForResponse(r => matches(r, "GET", root + "history")),
    click(p, menu(p, "角色管理"), "GET", "/api/admin/roles")
  ]);
  await complete(p);
  await p.waitForLoadState("networkidle");
  assert.deepEqual(reads.map(r => new URL(r.url()).pathname), [root + "history"]);
  listRequest(initial.request(), "retained", false);
  assert.equal(new URL(initial.url()).search, "");
  assert.equal(initial.status(), 200);
  const first = (await initial.json()).data;
  assert.equal(first.hasNext, true);
  retained(first, 1, false);
  assert.ok([1000, 10001, 1060, 1023].includes(size));
  assert.equal(last, 50);
  const list = dialog(p, "我的授权办理");
  const summary = list.locator(".page-status");
  const field = list.locator('input[name="exact-page"]');
  const footer = list.locator(".el-dialog__footer");
  const pick = number => button(list, "第 " + number + " 页");
  const go = number => async () => {
    await field.fill(String(number));
    await field.press("Enter");
  };
  async function visit(trigger, number, action) {
    const total = action && input.selections ? input.selectionSize : size;
    const pageCount = Math.ceil(total / 20);
    const capped = number === 50 && pageCount > 50;
    step++;
    const before = reads.length;
    const start = performance.now();
    const [res] = await Promise.all([
      p.waitForResponse(r => new URL(r.url()).pathname === root + "search"), whole(trigger)
    ]);
    assert.equal(res.status(), 200);
    const data = (await res.json()).data;
    const received = performance.now();
    await pick(number).and(list.locator('[aria-current="page"]')).waitFor();
    await summary.filter({ hasText: "共 " + total + " 条" }).waitFor();
    await paint(p);
    const ready = performance.now();
    assert.equal(reads.length, before + 1);
    const request = reads.at(-1);
    listRequest(request, "retained", true);
    const query = {
      mode: "exact", page: String(number), ...(action && { action })
    };
    assert.deepEqual([...new URL(request.url()).searchParams].sort(), Object.entries(query).sort());
    assert.equal(data.mode, "exact");
    assert.equal(data.action, query.action);
    assert.equal(data.outOfRange, false);
    assert.equal(data.page, String(number));
    assert.equal(data.total, String(total));
    assert.equal(data.totalPages, String(pageCount));
    retained(data, number, true, action);
    assert.equal(data.hasNext, number < pageCount);
    assert.equal(await list.locator(".grant-record").count(), data.items.length);
    const status = await summary.textContent();
    assert.ok(status.includes("本页 " + data.items.length + " 条"));
    assert.ok(status.includes("共 " + pageCount + " 页"));
    assert.ok(status.includes("第 " + number + " 页"));
    assert.equal(status.includes("已筛选"), !!action);
    assert.equal(status.includes("已到末页"), number === pageCount);
    assert.equal(status.includes("还有下一页"), number < Math.min(pageCount, 50));
    assert.equal(status.includes("可查前 50 页"), pageCount > 50 && !capped);
    assert.equal(status.includes("已达 50 页上限"), capped);
    assert.equal(await list.locator(".history-rows").getByText("可尝试按日期或动作缩小查询范围。", { exact: true }).isVisible(), capped);
    assert.equal(await button(list, "下一页").isEnabled(), number < Math.min(pageCount, 50));
    assert.ok(await footer.locator("button.number").evaluateAll(nodes => nodes.every(b => Number(b.innerText) <= 50)));
    assert.equal(await pick(51).count(), 0);
    assert.equal(await list.locator("#grant-page-error").count(), 0);
    const elapsed = request.timing().responseEnd;
    assert.ok(elapsed > 0);
    rows.push([step, number, round(elapsed), round(received - start), round(ready - start)]);
  }
  async function check(name, viewport = desk) {
    await p.setViewportSize(viewport);
    if (viewport.height <= 320) await footer.scrollIntoViewIfNeeded();
    await paint(p);
    const box = await footer.evaluate(el => {
      const rect = el.getBoundingClientRect();
      const [state, nav, form, close] = [...el.children];
      const parts = [state, nav, form, close].map(x => x.getBoundingClientRect());
      const centers = parts.map(x => x.y + x.height / 2);
      const overflow = [...el.querySelectorAll("button,input"), el, nav, state].some(x => {
        const b = x.getBoundingClientRect();
        return b.width && (b.left < -1 || b.right > innerWidth + 1 || x.scrollWidth > x.clientWidth + 1);
      });
      return [Math.round(rect.width), Math.round(rect.height), Math.round(Math.max(...centers) - Math.min(...centers)),
        Math.round(rect.right - parts[3].right), Number(overflow)];
    });
    widths.push([name, ...box]);
    await shot(p, name);
    assert.equal(box[4], 0);
    if (input.strict && viewport === desk) {
      assert.ok(box[2] <= 2);
      assert.ok(box[3] <= 1);
    }
  }
  await visit(button(p.locator(".grant-summary"), "我的授权办理"), 1);
  await list.locator(".guide strong").filter({ hasText: "本人在保留期内可查看的办理记录。" }).waitFor();
  if (pending.length) {
    await restore(p, list, summary, reads, visit);
    assert.deepEqual(p.metrics, { directory: 0, detail: 0, legacy: 0, writes: 2 });
  } else {
    if (input.filtered) await older();
    else await pages();
    assert.equal(reads.length, 1 + rows.length);
    assert.deepEqual(p.metrics, { directory: 0, detail: 0, legacy: 0, writes: 0 });
  }
  assert.ok(http.every(([, type, status]) => type !== "other" && status === 200));
  assert.deepEqual(faults, []);
  await p.close();

  async function older() {
    assert.equal(size, 1060);
    await shot(p, "retained-first");
    await list.locator('select[name="action"]').selectOption("UNBIND_PERMISSION");
    await visit(button(list, "查询"), 1, "UNBIND_PERMISSION");
    const records = list.locator(".grant-record");
    assert.equal(await records.filter({ hasText: "本次已解除权限" }).count(), 20);
    await shot(p, "filtered-30");
    await visit(() => pick(2).press("Enter"), 2, "UNBIND_PERMISSION");
    assert.ok(await summary.evaluate(el => el === document.activeElement));
    assert.equal(await records.filter({ hasText: "本次已解除权限" }).count(), 10);
    assert.equal(await records.filter({ hasText: "历史查询示例岗" }).count(), 10);
    await shot(p, "older-ten");
    await visit(button(list, "重置"), 1);
    await shot(p, "reset");
  }

  async function pages() {
    await check("first");
    await visit(go(last), last);
    assert.ok(await summary.evaluate(el => el === document.activeElement));
    await check("last");
    // 边界重选、键盘重复及越界都只能本地反馈，不能再发一次精确统计。
    const before = reads.length;
    await pick(last).click();
    for (const [n, expected] of [[50, "已在第 50 页"], [51, "请输入 1 到 50 之间的整数页码。"]]) {
      await go(n)();
      await list.locator("#grant-page-error[role=alert]").filter({ hasText: expected }).waitFor();
      assert.equal(await field.getAttribute("aria-describedby"), "grant-page-error");
      assert.ok(await field.evaluate(el => el === document.activeElement));
      await field.press("Enter");
      await paint(p);
      assert.equal(reads.length, before);
      assert.equal(await pick(last).getAttribute("aria-current"), "page");
    }
    await visit(go(25), 25);
    await check("middle");
    await visit(pick(1), 1);
    await list.locator('select[name="action"]').selectOption("REVOKE_ROLE");
    await visit(button(list, "查询"), 1, "REVOKE_ROLE");
    await visit(pick(last), last, "REVOKE_ROLE");
    await check("filtered");
    await check("narrow", { width: 320, height: 568 });
    await check("landscape", { width: 568, height: 320 });
    await p.setViewportSize(desk);
    await visit(button(list, "重置"), 1);
  }
}

// 23 笔较早未决应在保留期内优先，切换筛选不丢原号和待核入口。
async function restore(p, list, summary, reads, visit) {
  const cards = list.locator(".grant-record");
  const control = label => button(list, label);
  const clues = list.locator(".grant-clue");
  const entries = list.locator(".grant-clue > div");
  const entry = p.locator(".grant-summary .count");
  // 列表已更新且有筛选外的已知线索时，首条匹配项仍应在可视区，无需翻越线索。
  async function firstInView(count) {
    assert.equal(await entries.count(), count);
    assert.equal(await clues.locator("summary").innerText(), "本页外待核线索（" + count + " 项）");
    assert.equal(await clues.evaluate(el => el.open), false);
    assert.equal(await cards.first().evaluate(el => {
      const box = el.closest(".el-dialog__body").getBoundingClientRect();
      const header = el.querySelector("header").getBoundingClientRect();
      return header.top >= Math.max(box.top, 0) - 1 && header.bottom <= Math.min(box.bottom, innerHeight) + 1 &&
        el.contains(document.elementFromPoint(header.left + header.width / 2, header.top + header.height / 2));
    }), true);
  }
  assert.equal(size, 1023);
  assert.equal(pending.length, 23);
  assert.match(await entry.innerText(), /本窗口已知\s*20\s*项办理待核对/);
  assert.equal(await entry.locator("span").first().isVisible(), true);
  assert.equal(await entry.locator("xpath=ancestor::button").getAttribute("aria-describedby"), "grant-entry-status");
  assert.equal(await entries.count(), 0);
  assert.equal(await list.locator(".grant-record.unresolved").count(), 20);
  assert.match(await cards.first().innerText(), /window\.agent/);
  assert.match(await cards.nth(1).innerText(), /window-21/);
  await shot(p, "earlier");
  await visit(control("第 2 页"), 2);
  assert.equal(await list.locator(".grant-record.unresolved").count(), 3);
  assert.equal(await cards.filter({ hasText: "本次未执行" }).count(), 17);
  assert.equal(await entries.count(), 20);
  assert.equal(await clues.evaluate(el => el.open), false);
  assert.doesNotMatch(await list.innerText(), /window\.agent/);
  assert.match(await cards.nth(2).innerText(), /window-0/);
  assert.equal(await clues.locator("summary").innerText(), "本页外待核线索（20 项）");
  await shot(p, "retained-second");
  await clues.locator("summary").click();
  assert.equal(await clues.evaluate(el => el.open), true);
  const labels = await entries.locator("span[id^=g-clue-]").allInnerTexts();
  assert.equal(new Set(labels).size, 20);
  for (const [i, text] of labels.entries()) {
    assert.ok(text.startsWith("线索 " + (i + 1) + " ·"));
    assert.ok(text.includes(pending[i].receipt.state === "PENDING" ? "已登记，尚未执行" : "已受理，结果待核对"));
  }
  const lead = entries.first();
  await verify(lead, pending[0].receipt);
  await lead.getByText(/已核对，已登记，尚未执行/).waitFor();
  const { subjectId, roleId } = pending[0].receipt.target;
  await lead.getByText("账户 ID " + subjectId + " · 角色 ID " + roleId, { exact: true }).waitFor();
  assert.equal(await cards.count(), 20);
  assert.match(await summary.innerText(), /共 1023 条/);
  assert.doesNotMatch(await list.innerText(), /window\.agent|window-22\b/);
  assert.equal(await clues.evaluate(el => el.open), true);
  await shot(p, "clue-verified");

  // 解除角色仍命中员工待核一笔。连同 1,000 笔合成已结，筛选后仍须报告 51 页。
  await list.locator('select[name="action"]').selectOption("REVOKE_ROLE");
  await visit(control("查询"), 1, "REVOKE_ROLE");
  assert.equal(input.selectionSize, 1001);
  assert.equal(await list.locator(".grant-record.unresolved").count(), 1);
  await firstInView(22);
  assert.match(await cards.first().innerText(), /window\.agent/);
  await shot(p, "retained-filtered");
  await visit(control("重置"), 1);
  await firstInView(3);
  await page("全部待核", 1);
  await firstInView(3);
  await shot(p, "pending-first");
  await page("下一页", 2);
  assert.match(await entry.textContent(), /本窗口已知\s*23\s*项办理待核对/);
  await firstInView(20);
  await shot(p, "pending-last");
  await stop(cards.last(), pending.at(-1), false);
  await page("返回首页", 1);
  await stop(cards.nth(1), pending[1], true);
  await page("刷新列表", 1);
  await page("下一页", 2);
  assert.equal(await cards.count(), 1);
  await shot(p, "pending-remaining");
  await visit(control("返回办理记录"), 1);
  assert.match(await entry.textContent(), /本窗口已知\s*21\s*项办理待核对/);
  assert.equal(await entries.count(), 1);
  assert.equal(await list.locator(".grant-record.unresolved").count(), 20);
  assert.match(await cards.first().innerText(), /window\.agent/);
  assert.equal(await cards.filter({ hasText: /window-(?:0|21)\b/ }).count(), 0);
  await firstInView(1);
  await shot(p, "retained-return");
  assert.deepEqual(http.map(([, kind]) => kind), [
    "history", "search", "search", "result", "search", "search", "history", "history", "result", "active", "seal",
    "history", "result", "active", "seal", "history", "history", "search"
  ]);

  async function page(label, number) {
    step++;
    const first = number === 1;
    const offset = (number - 1) * 20;
    const items = pending.slice(offset, offset + 20);
    const data = await click(p, control(label), "GET", root + "history");
    const request = reads.at(-1);
    listRequest(request, "pending", true, first ? undefined : "A" + pending[offset - 1].receipt.operationId);
    assert.equal(new URL(request.url()).search, "");
    const currentUsers = first ? [{ userId: pending[0].receipt.target.subjectId,
      username: "window.agent", nickname: "window.agent" }] : [];
    assert.deepEqual(data, { view: "pending", position: first ? "first" : "after", items, hasNext: first, currentUsers });
    await summary.filter({ hasText: "全部待核" }).filter({ hasText: "第 " + number + " 页" }).waitFor();
    await paint(p);
    const status = await summary.textContent();
    assert.ok(status.includes("本页 " + items.length + " 条"));
    assert.equal(status.includes("已到末页"), !first);
    assert.doesNotMatch(status, /共\s*\d+|已筛选|待办未核实/);
    assert.equal(await control("下一页").isEnabled(), first);
    assert.equal(await list.locator('#grant-filters,input[name="exact-page"],[aria-current="page"]').count(), 0);
    assert.equal((await list.innerText()).includes("window.agent"), first);
    assert.deepEqual(await cards.evaluateAll(nodes => nodes.map(el => [
      el.querySelector("time").dateTime,
      [...el.querySelectorAll(".history-ids")].map(id => id.textContent)
    ])), items.map(({ receipt: r }) => [r.createdAt, [
      r.target.subjectId && "账户 ID " + r.target.subjectId, "角色 ID " + r.target.roleId
    ].filter(Boolean)]));
  }

  async function verify(container, receipt) {
    step++;
    assert.deepEqual(await click(p, button(container, "核对本次提交"), "GET", root + "result"), receipt);
    const request = reads.at(-1);
    assert.equal(request.headers()["x-grant-operation"], receipt.operationId);
    assert.equal(new URL(request.url()).search, "");
  }

  async function stop(card, item, claimed) {
    const original = item.receipt;
    assert.equal(original.action, "DISABLE_ROLE");
    assert.equal(original.state, claimed ? "CLAIMED" : "PENDING");
    await verify(card, original);
    const note = claimed
      ? "已核对。可稍后再查或尝试停止，请勿重提。"
      : "已核对。可保留或停止本次申请，请勿重提。";
    await card.getByText(note, { exact: true }).waitFor();
    assert.doesNotMatch(await card.innerText(), /请继续等待或明确停止/);
    const label = claimed ? "尝试停止本次办理" : "停止本次申请";
    const prefix = claimed ? "claimed" : "expired";
    await shot(p, prefix + "-checked");
    const prompt = dialog(p, label);
    await button(card, label).press("Enter");
    await prompt.locator("button:focus").waitFor();
    assert.ok(await button(prompt, "继续保留").evaluate(el => el === document.activeElement));
    assert.equal(await prompt.locator("time").getAttribute("datetime"), original.createdAt);
    assert.equal(await prompt.locator(".history-objects").innerText(), await card.locator(".history-objects").innerText());
    await shot(p, prefix + "-confirm");
    step++;
    const [active, closed] = await Promise.all([
      p.waitForResponse(r => matches(r, "GET", root + "active")),
      click(p, button(prompt, claimed ? "确认尝试停止" : "确认停止"), "POST", root + "seal")
    ]);
    assert.equal(active.status(), 200);
    assert.deepEqual((await active.json()).data.receipt, original);
    assert.ok(closed.closedAt);
    assert.deepEqual(closed, { ...original, state: "CLOSED", result: claimed ? "SEALED" : "NOT_EXECUTED",
      closedAt: closed.closedAt });
    await hidden(prompt);
    const message = list.locator(".history-result").filter({ hasText: claimed ? "本次已停止，未生效" : "本次未执行" });
    await message.waitFor();
    assert.ok((await message.innerText()).includes("角色 ID " + original.target.roleId));
    await summary.filter({ hasText: claimed ? "请刷新列表核对" : "请返回首页重新核对" }).waitFor();
    await p.waitForLoadState("networkidle");
    assert.ok(await control("下一页").isDisabled());
    assert.equal(await cards.count(), claimed ? 19 : 2);
    assert.equal(await cards.filter({ hasText: item.roleCode }).count(), 0);
    // 停止后总数已撤回，列表里仍有未决。不能把折叠区数字当作窗口全部待核。
    const outside = claimed ? 2 : 20;
    assert.equal(await entries.count(), outside);
    assert.equal(await clues.locator("summary").innerText(), "本页外待核线索（" + outside + " 项）");
    pending.splice(pending.indexOf(item), 1);
    assert.equal(await cards.count() + outside, pending.length);
    await message.scrollIntoViewIfNeeded();
    await shot(p, prefix + "-closed");
  }
}

try {
  await exercise();
  console.log(JSON.stringify({ rows, widths, http }));
} catch (error) {
  console.log(JSON.stringify({ step, widths, http, line: Number(error.stack?.match(/f019_s4_pages\.mjs:(\d+)/)?.[1] ?? 0) }));
  process.exitCode = 1;
} finally {
  await browser.close();
}
