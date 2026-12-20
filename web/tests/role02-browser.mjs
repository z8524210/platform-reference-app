// 三版共用独占合成库、真实登录和本人历史。身份、回执、目录及操作号仅在内存中比对。
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { Socket } from "node:net";
import { performance } from "node:perf_hooks";
import {
  browser, button, click, complete, desk, dialog, fault, faults, hidden, input, login, matches, menu, phone, shot, stage, step
} from "./wp05-browser-base.mjs";

const root = "/api/admin/grants/v1/operations";
const history = root + "/history";
const result = root + "/result";
const extended = input.version === "role02";
const negotiated = extended && !input.previousService;
const actions = {
  ASSIGN_ROLE: "授予角色", REVOKE_ROLE: "解除角色", BIND_PERMISSION: "添加权限", UNBIND_PERMISSION: "解除权限",
  ENABLE_ROLE: "启用角色", DISABLE_ROLE: "停用角色", ENABLE_PERMISSION: "启用权限", DISABLE_PERMISSION: "停用权限"
};
const outcomes = {
  UNCHANGED: "本次未发生变更", SAVED: "本次状态已保存", NOT_EXECUTED: "本次未执行",
  ROLLED_BACK: "本次已回滚，未生效", SEALED: "本次已停止，未生效"
};
const channel = new Socket({ fd: Number(process.env.F019_SIGNAL), readable: true, writable: true });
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
const painted = p => p.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))));
const focused = el => el.evaluate(e => e === document.activeElement);

function lines(item, users) {
  const { subjectId, roleId, permissionId } = item.receipt.target;
  const user = users.find(row => row.userId === subjectId);
  const label = (name, code) => !code ? "" : name?.trim() && name !== code ? name + "（" + code + "）" : code;
  return [
    subjectId && ["员工", label(user?.nickname, user?.username), "账户 ID " + subjectId],
    roleId && ["角色", label(item.roleName, item.roleCode) || "历史名称未留存", "角色 ID " + roleId],
    permissionId && ["权限", label(item.permissionName, item.permissionCode) || "历史名称未留存", "权限 ID " + permissionId]
  ].filter(Boolean);
}

async function rendered(cards, page) {
  const rows = await cards.evaluateAll(items => items.map(card => {
    const header = card.querySelector("header");
    const controls = [...card.querySelectorAll("button")];
    return {
      verb: header.querySelector("strong").innerText,
      time: header.querySelector("time").dateTime,
      ids: [...header.querySelectorAll(".history-ids")].map(e => e.textContent).join(" · "),
      objects: [...header.querySelectorAll("dl > div")].map(e => [
        e.querySelector("dt").innerText, e.querySelector("dd span:not(.history-ids)")?.textContent.trim() ?? "",
        e.querySelector(".history-ids").textContent
      ]),
      described: /^g-row-\d+$/.test(header.id) && document.querySelectorAll("#" + header.id).length === 1 &&
        controls.length > 0 && controls.every(c => c.getAttribute("aria-describedby") === header.id),
      text: card.innerText
    };
  }));
  assert.equal(rows.length, page.items.length);
  for (const [i, item] of page.items.entries()) {
    const r = item.receipt;
    const actual = rows[i];
    const expected = lines(item, page.currentUsers ?? []);
    assert.equal(actual.verb, actions[r.action]);
    assert.equal(actual.time, r.createdAt);
    assert.equal(actual.ids, expected.map(line => line[2]).join(" · "));
    assert.ok(actual.described);
    if (extended) assert.deepEqual(actual.objects, expected);
    else {
      for (const [, label] of expected) if (label) assert.ok(actual.text.includes(label));
      if (r.target.subjectId === input.subject.userId) assert.ok(!actual.text.includes(input.subject.username));
    }
    if (r.state === "CLOSED") {
      const message = r.result === "CHANGED" ? "本次已" + actions[r.action] : outcomes[r.result];
      assert.ok(message && actual.text.includes(message) && actual.text.includes("复查回执"));
    } else {
      assert.ok(actual.text.includes(r.state === "CLAIMED" ? "已受理，结果待核对" : "已登记，尚未执行"));
      assert.ok(actual.text.includes("核对本次提交") && actual.text.includes("停止尚未执行的申请"));
    }
  }
}

async function layout(p, list, viewport) {
  await p.setViewportSize(viewport);
  await painted(p);
  assert.ok(await list.locator(".grant-history").evaluate(win => {
    const elements = win.querySelectorAll(".el-dialog__body,.el-dialog__footer,.grant-record,header,dt,dd,.history-name,.history-ids,button");
    return [...elements].every(el => {
      if (el.matches(".skip-records:not(:focus)")) return true;
      const rect = el.getBoundingClientRect();
      return rect.left >= -1 && rect.right <= innerWidth + 1 && el.scrollWidth <= el.clientWidth + 1;
    });
  }));
}

async function run() {
  step("三版真实登录和角色管理入口，避免背景用户目录干扰核对");
  assert.equal(input.scene, "role02");
  assert.ok(["review-04", "a05", "role02"].includes(input.version));
  const p = await login(input["管理员"]);
  const list = dialog(p, "我的授权办理");
  const entry = button(p.locator(".grant-summary"), "我的授权办理");
  const cards = list.locator(".grant-record");
  const control = name => button(list, name);
  const summary = list.locator(".page-status");
  const requests = [];
  const stats = { history: 0, result: 0, controlled: 0, samples: [] };
  p.on("request", request => {
    const path = new URL(request.url()).pathname;
    const fields = request.headers();
    if (path === history) stats.history++;
    if (path === result) stats.result++;
    requests.push({ path, method: request.method(), marker: fields["x-reference-grant-directory"],
      reserved: fields["x-grant-directory"],
      after: fields["x-grant-after"], operation: fields["x-grant-operation"] });
  });
  const [initial] = await Promise.all([p.waitForResponse(r => matches(r, "GET", history) && r.status() === 200),
    click(p, menu(p, "角色管理"), "GET", "/api/admin/roles")]);
  const initialPage = (await initial.json()).data;
  await complete(p);
  await painted(p);
  assert.equal(stats.history, 1);
  const background = requests.find(r => r.path === history);
  assert.deepEqual(Object.keys(initialPage).sort(), ["hasNext", "items"]);

  async function read(trigger, number, { sample = false, anchor, omitted = false } = {}) {
    const before = stats.history;
    const start = performance.now();
    const page = await click(p, trigger, "GET", history);
    await list.getByText("第 " + number + " 页", { exact: true }).waitFor();
    await painted(p);
    if (sample) stats.samples.push({ page: number, ms: Math.round((performance.now() - start) * 10) / 10,
      bytes: Buffer.byteLength(JSON.stringify(page)) });
    assert.equal(stats.history, before + 1);
    assert.equal(requests.findLast(r => r.path === history).after, anchor);
    assert.deepEqual(Object.keys(page).sort(), negotiated && !omitted ? ["currentUsers", "hasNext", "items"] : ["hasNext", "items"]);
    if (negotiated && !omitted) {
      const subjects = new Set(page.items.map(i => i.receipt.target.subjectId).filter(Boolean));
      for (const user of page.currentUsers) {
        assert.deepEqual(Object.keys(user).sort(), ["nickname", "userId", "username"]);
        assert.ok(subjects.delete(user.userId));
      }
    }
    if (extended) {
      await summary.getByText("本页 " + page.items.length + " 条", { exact: true }).waitFor();
      assert.equal(await control("下一页").isEnabled(), page.hasNext);
    }
    await rendered(cards, page);
    return page;
  }
  step("首页八动作、历史快照和同一员工双向办理");
  const first = await read(entry, 1, { sample: true });
  assert.deepEqual({ hasNext: first.hasNext, items: first.items }, initialPage);
  assert.equal(first.items.length, 20);
  assert.ok(first.hasNext);
  assert.deepEqual(new Set(first.items.map(i => i.receipt.action)), new Set(Object.keys(actions)));
  const pair = first.items.slice(0, 2).map(i => i.receipt);
  assert.deepEqual(new Set(pair.map(r => r.action)), new Set(["ASSIGN_ROLE", "REVOKE_ROLE"]));
  assert.ok(pair.every(r => r.target.subjectId === input.subject.userId && r.state === "CLOSED"));
  const subject = page => page.currentUsers.find(u => u.userId === input.subject.userId);
  if (extended) {
    if (negotiated) assert.deepEqual(subject(first), input.subject);
    await list.getByText(/本次可读的目录资料.*仅列账户 ID.*登记时/).waitFor();
  }
  await capture(p, "01-first");
  await layout(p, list, phone);
  await capture(p, "02-phone");
  if (extended) {
    step("窄屏与键盘跳转");
    await layout(p, list, { width: 320, height: 568 });
    await capture(p, "03-narrow");
    await layout(p, list, { width: 568, height: 320 });
  }
  await layout(p, list, desk);
  if (extended) {
    const skip = list.locator(".skip-records");
    for (let i = 0; i < 6 && !(await focused(skip)); i++) await p.keyboard.press("Tab");
    assert.ok(await focused(skip));
    await p.keyboard.press("Enter");
    assert.ok(await focused(summary));
    await p.keyboard.press("Tab");
    assert.ok(await focused(control("下一页")));
  }
  step("连续续页和排序逐号比对");
  const ids = first.items.map(i => i.receipt.operationId);
  let previous = first;
  for (let number = 2; ids.length < input.count; number++) {
    const last = previous.items.at(-1).receipt;
    const anchor = (last.state === "CLOSED" ? "C" : "A") + last.operationId;
    const next = control("下一页");
    const trigger = extended && number === 2 ? () => p.keyboard.press("Enter") : next;
    const page = await read(trigger, number, { sample: number === 2, anchor });
    assert.equal(page.items.length, Math.min(20, input.count - ids.length));
    ids.push(...page.items.map(i => i.receipt.operationId));
    assert.equal(page.hasNext, ids.length < input.count);
    if (extended && number === 2) {
      assert.ok(await focused(summary));
      await capture(p, "04-next");
    }
    previous = page;
  }
  assert.equal(new Set(ids).size, input.count);
  assert.equal(createHash("sha256").update(ids.join("")).digest("hex"), input.order);
  if (extended) {
    step("返回首页，业务记录与起始页一致");
    assert.deepEqual(await read(control("返回首页"), 1), first);
  }
  if (negotiated) {
    step("按原号复查，不能附带目录标记或发起重读");
    const before = stats.history;
    const check = button(cards.first(), "复查回执");
    const receipt = await click(p, () => check.press("Enter"), "GET", result);
    assert.deepEqual(receipt, pair[0]);
    assert.equal(requests.findLast(r => r.path === result).operation, pair[0].operationId);
    const note = "已复查，回执与原办理记录一致。";
    await cards.first().getByText(note, { exact: true }).waitFor();
    assert.equal(await list.getByText(note, { exact: true }).count(), 1);
    await painted(p);
    assert.ok(await focused(check));
    step("键盘再次查号，在途主动移焦，真实回执到达不抢焦点");
    const release = Promise.withResolvers();
    await p.route("**" + result, async route => {
      await release.promise;
      await route.continue();
    }, { times: 1 });
    let moved;
    const next = await click(p, async () => {
      try {
        await p.keyboard.press("Enter");
        await cards.first().locator("button.is-loading").waitFor();
        await p.keyboard.press("Tab");
        await list.locator("button:focus").waitFor();
        assert.ok(!(await focused(check)));
        moved = await list.locator("button:focus").elementHandle();
      } finally {
        release.resolve();
      }
    }, "GET", result);
    assert.deepEqual(next, pair[0]);
    await cards.first().getByText(note, { exact: true }).waitFor();
    await painted(p);
    assert.ok(await focused(moved));
    await moved.dispose();
    assert.equal(stats.history, before);
    step("受控 503，原办理事实保留，旧目录资料消失，刷新恢复");
    const refresh = control("刷新列表");
    await p.route("**" + history, r => r.fulfill({ status: 503, json: {} }), { times: 1 });
    await click(p, refresh, "GET", history, 503);
    stats.controlled++;
    await summary.getByText(/读取失败/).waitFor();
    await rendered(cards, { ...first, currentUsers: [] });
    await capture(p, "05-failed");
    assert.deepEqual(await read(refresh, 1), first);
    step("只读模拟旧协议、未留存快照、超长名称和窄屏，均不取图");
    await fault(p, "**" + history, page => {
      delete page.currentUsers;
      Object.assign(page.items[0], { roleName: null, roleCode: null });
    });
    await read(refresh, 1, { omitted: true });
    stats.controlled++;
    await fault(p, "**" + history, page => {
      subject(page).nickname = "𠀋".repeat(64);
      page.items[0].roleName = "长".repeat(120);
      page.items[0].roleCode = "r".repeat(80);
    });
    await read(refresh, 1);
    stats.controlled++;
    await layout(p, list, { width: 320, height: 568 });
    await layout(p, list, desk);
    step("真实改名，历史快照和受理事实不随目录改变");
    await signal("?");
    const renamed = await read(refresh, 1);
    assert.deepEqual(renamed.items, first.items);
    assert.notEqual(input.renamed, input.subject.nickname);
    assert.deepEqual(subject(renamed), { ...input.subject, nickname: input.renamed });
    await capture(p, "06-renamed");
    step("仅保留目录资格，授予不可见，解除仍有当前摘要");
    await signal("?");
    const limited = await read(refresh, 1);
    const original = first.items.filter(i => i.receipt.action !== "ASSIGN_ROLE");
    assert.deepEqual(limited.items.slice(0, original.length), original);
    assert.ok(limited.items.every(i => i.receipt.action !== "ASSIGN_ROLE"));
    assert.deepEqual(subject(limited), subject(renamed));
    await capture(p, "07-directory");
    step("无目录资格，保留有权读取的解除记录和账户 ID，重开不带出旧资料");
    await signal("?");
    const masked = await read(refresh, 1);
    assert.deepEqual(masked.items, limited.items);
    assert.deepEqual(masked.currentUsers, []);
    await capture(p, "08-ids");
    await control("关闭").click();
    await hidden(list);
    assert.deepEqual(await read(entry, 1), masked);
  }
  for (const request of requests) {
    const listRead = request.path === history && request.method === "GET";
    assert.equal(request.marker, extended && listRead && request !== background ? "current" : undefined);
    assert.equal(request.reserved, undefined);
    if (!listRead) assert.equal(request.after, undefined);
  }
  assert.equal(stats.result, negotiated ? 2 : 0);
  assert.deepEqual(p.metrics, { directory: 0, legacy: 0, detail: 0, writes: 0 });
  assert.deepEqual(faults, []);
  console.log("PASS", input.version, input.previousService ? "旧服" : "新服", Object.keys(actions).length, "动作", input.count, "条",
    JSON.stringify(stats), "额外目录、详情、业务写", p.metrics.directory, p.metrics.detail, p.metrics.writes);
}

try {
  await run();
} catch (error) {
  const lines = [...String(error.stack).matchAll(/(role02-browser|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, error.name, lines.join(","));
  process.exitCode = 1;
} finally {
  channel.destroy();
  await browser.close();
}
