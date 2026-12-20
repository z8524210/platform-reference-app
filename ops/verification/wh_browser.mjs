// 经 f019_browser 私有管道传入合成身份。两个管理员上下文独立，员工使用第三个上下文。
import assert from "node:assert/strict";
import { once } from "node:events";
import { writeFile } from "node:fs/promises";
import { Socket } from "node:net";
import path from "node:path";
const {
  browser, button, click, complete, dialog, enter, faults, input, login, menu,
  row, search, shot, stage, step, target, users
} = await import("../../web/tests/wp05-browser-base.mjs").catch(() => {
  console.error("浏览器或输入初始化失败");
  process.exit(1);
});

const channel = new Socket({ fd: Number(process.env.F019_SIGNAL), readable: true, writable: true });
const endpoint = users + "/" + input.uid + "/warehouse-scope";
const { east, west, ids } = input;
const observation = { target: input.uid, method: "PUT", controls: [], started: 0, delivered: 0, received: 0 };
const isSave = request => request.method() === "PUT" && new URL(request.url()).pathname === endpoint;

async function edit(p) {
  await enter(p);
  const people = await search(p, input.employee.username);
  assert.equal(people.totalItems, 1);
  const person = people.items[0];
  assert.equal(person.id, input.uid);
  const panel = dialog(p, "仓库授权");
  const current = await click(p, button(target(p, person), "仓库授权"), "GET", endpoint);
  assert.equal(current.version, "0");
  const mode = label => panel.locator(".el-radio-group").first().getByText(label, { exact: true }).click();
  const pick = (code, i = 0) => row(panel, code).locator("label.el-checkbox").nth(i).click();
  const confirm = button(panel, "确认保存");
  const preview = async (version, all = false) => {
    const impact = await click(p, button(panel, "核对变更"), "POST", endpoint + "/impact");
    assert.equal(impact.requiresCheck, true);
    assert.equal(impact.changed, true);
    const { read, write } = impact.proposal;
    assert.equal(impact.proposal.version, version);
    assert.equal(read.mode, all ? "ALL" : "SPECIFIED");
    assert.deepEqual([...read.warehouseIds].sort(), all ? [] : [...ids].sort());
    assert.deepEqual(write, all ? { mode: "NONE", warehouseIds: [] } : { mode: "SPECIFIED", warehouseIds: [ids[1]] });
    await confirm.waitFor();
    assert.ok(await confirm.isDisabled());
    await panel.locator(".scope > label.el-checkbox").click();
    assert.ok(await confirm.isEnabled());
    return impact.proposal;
  };
  p.on("request", request => {
    if (!isSave(request)) return;
    if (observation.begin) observation.started++;
    else observation.controls.push(request.postDataJSON().version);
  });
  p.on("response", response => {
    if (observation.begin && isSave(response.request())) observation.received++;
  });
  return { panel, mode, pick, confirm, preview };
}

async function concurrent(p) {
  step("跨页同名仓与草稿");
  const { panel, mode, pick, confirm, preview } = await edit(p);
  await mode("指定仓库");
  await pick(west);
  await pick(west, 1);
  await panel.locator(".el-pagination .btn-next").click();
  await pick(east);
  await mode("全部仓库");
  await mode("指定仓库");
  await button(panel, "查看已选（2）").click();
  for (const code of [east, west]) assert.match(await row(panel, code).innerText(), /同名库/);
  await shot(p, "same-name");
  await preview("0");
  step("乙先提交，甲冲突");
  const other = await login(input.admin);
  const b = await edit(other);
  await b.mode("全部仓库");
  await b.preview("0", true);
  assert.equal(await click(other, b.confirm, "PUT", endpoint), true);
  await other.close();
  await click(p, confirm, "PUT", endpoint, 409);
  assert.deepEqual(observation.controls, ["0", "0"]);
  observation.conflict = 409;
  // 让父进程在重读前查主库和事件，不靠最终状态推断冲突没有写入。
  channel.write("?");
  assert.equal((await once(channel, "data"))[0].toString(), "!");
  const reload = button(panel, "重新读取当前授权");
  await reload.waitFor();
  assert.equal(await button(panel, "恢复原授权").count(), 0);
  step("受控首次重读失败");
  await p.route("**/warehouse-scope", route => {
    assert.equal(route.request().method(), "GET");
    return route.fulfill({ status: 503, json: {} });
  }, { times: 1 });
  await click(p, reload, "GET", endpoint, 503);
  await panel.getByText(/暂时无法核实授权情况/).waitFor();
  assert.equal(await confirm.count(), 0);
  observation.simulatedRead = 503;
  const latest = await click(p, reload, "GET", endpoint);
  assert.deepEqual([latest.version, latest.read.mode, latest.write.mode], ["1", "ALL", "NONE"]);
  await shot(p, "conflict");
  await button(panel, "保留草稿重新核对").click();
  const revised = await preview("1");
  step("最终提交应答中断");
  await p.evaluate(() => {
    const watch = () => {
      if (document.body.innerText.includes("仓库授权已保存")) window.falseSuccess = true;
    };
    new MutationObserver(watch).observe(document.body, { subtree: true, childList: true, characterData: true });
    watch();
  });
  await p.route("**/warehouse-scope", async route => {
    assert.ok(isSave(route.request()));
    const reply = await route.fetch({ maxRetries: 0, maxRedirects: 0 });
    assert.equal(reply.status(), 200);
    assert.equal((await reply.json()).data, true);
    observation.delivered++;
    observation.serverStatus = reply.status();
    await route.abort();
  }, { times: 1 });
  observation.begin = "v1 重新确认前";
  await confirm.click();
  await panel.getByText(/暂时无法确认本次保存结果/).waitFor();
  assert.equal(await confirm.count(), 0);
  const actual = await click(p, reload, "GET", endpoint);
  assert.equal(actual.version, "2");
  assert.equal(actual.read.mode, revised.read.mode);
  assert.deepEqual([...actual.read.warehouseIds].sort(), [...revised.read.warehouseIds].sort());
  assert.deepEqual(actual.write, revised.write);
  await panel.getByText(/当前配置符合预期.*本次提交结果尚未独立确认/).waitFor();
  await shot(p, "lost");
  assert.equal(await confirm.count(), 0);
  step("返回父页仍待核实");
  await button(panel, "取消").click();
  await panel.waitFor({ state: "hidden" });
  await p.getByText("账户 ID " + input.uid + " 有一笔仓库授权结果待核实", { exact: false }).first().waitFor();
  assert.equal(await p.getByText(/仓库授权已保存/).count(), 0);
  observation.parentPending = true;
  step("员工实际编辑入口");
  const worker = await login(input.employee, false);
  const list = await click(worker, menu(worker, "仓库管理"), "GET", "/api/admin/warehouses");
  await complete(worker);
  assert.equal(list.totalItems, 2);
  assert.deepEqual(list.items.map(x => x.id), [ids[1], ids[0]]);
  assert.deepEqual(list.items.filter(x => x.canEdit).map(x => x.id), [ids[1]]);
  await button(row(worker, west), "编辑").waitFor();
  await row(worker, east).getByText("只读").waitFor();
  await shot(worker, "employee");
  await worker.close();
  assert.equal(await p.evaluate(() => Boolean(window.falseSuccess)), false);
  observation.end = "v2 重读及员工观察完成";
  assert.deepEqual([observation.started, observation.delivered, observation.received], [1, 1, 0]);
  observation.user = "本次提交结果尚未独立确认";
  observation.falseSuccess = false;
}
try {
  const page = await login(input.admin);
  await concurrent(page);
  assert.deepEqual(faults, []);
  await page.close();
} catch (error) {
  observation.failure = { stage, type: error.name,
    lines: [...String(error.stack).matchAll(/wh_browser\.mjs:(\d+):/g)].map(m => m[1]) };
  process.exitCode = 1;
} finally {
  await writeFile(path.join(process.env.WP05_EVIDENCE, "window.json"), JSON.stringify(observation), { flag: "wx", mode: 0o600 });
  channel.destroy();
  await browser.close();
}
