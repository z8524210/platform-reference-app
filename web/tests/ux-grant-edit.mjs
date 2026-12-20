// 仅在独占合成环境比较 W22 与本轮页面。阻塞真实请求观察中间帧，不替换响应。
import assert from "node:assert/strict";
import {
  browser, button, click, complete, desk, dialog, enter, faults, hidden, input, login, matches, menu, phone,
  row, search, shot, stage, step, target, users
} from "./wp05-browser-base.mjs";

async function history(p) {
  step("办理筛选与加载");
  const path = "/api/admin/grants/v1/operations/search";
  await p.waitForLoadState("networkidle");
  await click(p, menu(p, "角色管理"), "GET", "/api/admin/roles");
  await complete(p);
  await p.waitForLoadState("networkidle");
  let requests = 0;
  p.on("request", r => { if (new URL(r.url()).pathname === path) requests++; });
  await click(p, button(p.locator(".grant-summary"), "我的授权办理"), "GET", path);
  const list = dialog(p, "我的授权办理");
  const field = list.locator('select[name="action"]');
  const geometry = () => list.locator(".el-dialog").evaluate(el => {
    const box = el.getBoundingClientRect();
    return [box.y, box.height, el.querySelector("select").getBoundingClientRect().y,
      el.querySelector(".el-dialog__footer > button:last-child").getBoundingClientRect().y];
  });
  await list.locator(".grant-record").first().waitFor();
  await shot(p, "01-open");
  const start = await geometry();
  await field.selectOption("ENABLE_PERMISSION");
  await shot(p, "02-draft");
  const edited = await geometry();
  if (!input.before) {
    assert.equal(await list.locator(".applied").count(), 0);
    assert.ok(await list.locator("#grant-filter-status").evaluate(el =>
      el.offsetHeight <= 1 && getComputedStyle(el).position === "absolute"));
    assert.equal(await list.locator(".history-heading").getByText(/未查询|未应用/).count(), 0);
  }
  assert.equal(requests, 1);
  assert.equal(await button(list, "撤销更改").count(), input.before ? 1 : 0);
  if (!input.before) assert.deepEqual(edited, start);
  for (const [action, file] of [["查询", "03-search"], ["重置", "05-reset"]]) {
    step("办理" + action);
    const hold = Promise.withResolvers();
    await p.route("**" + path + "**", async route => {
      await hold.promise;
      await route.continue();
    }, { times: 1 });
    const frame = list.locator(".el-dialog");
    await frame.evaluate(el => {
      const samples = [];
      function measure() {
        const { top, height } = el.getBoundingClientRect();
        samples.push([top, height, el.querySelector("select").getBoundingClientRect().top,
          el.querySelector(".el-dialog__footer > button:last-child").getBoundingClientRect().top]);
        el.animation = requestAnimationFrame(measure);
      }
      el.samples = samples;
      measure();
    });
    await button(list, action).click();
    await list.locator(".page-status").filter({ hasText: "正在核对" }).waitFor();
    const response = p.waitForResponse(r => matches(r, "GET", path));
    await shot(p, file);
    const during = await geometry();
    assert.equal(await list.locator(".grant-record").count(), 0);
    assert.ok(await button(list, "查询").isDisabled());
    hold.resolve();
    assert.equal((await response).status(), 200);
    await list.locator(action === "查询" ? ".history-empty" : ".grant-record").first().waitFor();
    await shot(p, action === "查询" ? "04-empty" : "06-full");
    const end = await geometry();
    const samples = await frame.evaluate(el => {
      cancelAnimationFrame(el.animation);
      return el.samples;
    });
    assert.ok(samples.length > 2);
    if (!input.before) for (const sample of samples) {
      assert.ok(sample.every((n, i) => Math.abs(n - start[i]) <= 1));
    }
    console.log(action, JSON.stringify({ start, edited, during, end, frames: samples.length }));
    if (input.before) assert.ok(start[1] - during[1] > 100);
    else for (const state of [during, end]) assert.deepEqual(state, start);
  }
  assert.equal(requests, 3);
  await button(list, "关闭").click();
  await hidden(list);
}

async function scope(p) {
  step("仓库授权原值");
  await enter(p);
  const person = (await search(p, "staff006")).items[0];
  const path = users + "/" + person.id + "/warehouse-scope";
  const panel = dialog(p, "仓库授权");
  const open = () => click(p, button(target(p, person), "仓库授权"), "GET", path);
  const review = button(panel, "核对变更");
  const restore = button(panel, "恢复原授权");
  const modes = panel.locator(".modes .el-radio-group");
  const mode = (index, label) => modes.nth(index).getByText(label, { exact: true }).click();
  const box = (code, index = 0) => row(panel, code).locator("label.el-checkbox").nth(index);
  const checked = (code, index) => box(code, index).locator("input").isChecked();
  const save = async (full = false) => {
    await click(p, review, "POST", path + "/impact");
    const confirm = button(panel, "确认保存");
    await confirm.waitFor();
    if (await confirm.isDisabled()) await panel.locator(".scope > label.el-checkbox").click();
    assert.equal(await click(p, confirm, "PUT", path), true);
    await panel.getByText("本次仓库授权已保存").waitFor();
    if (full) {
      assert.deepEqual(await panel.locator(".receipt dd").allTextContents(), ["全部仓库（含未来新增）", "未分配"]);
      assert.equal(await panel.locator(".tags").count(), 0);
      await shot(p, "all-receipt");
    }
    await button(panel, "完成").click();
    await hidden(panel);
    await complete(p);
  };
  const calls = [];
  p.on("request", r => {
    if ([path, path + "/impact"].includes(new URL(r.url()).pathname)) calls.push(r.method());
  });
  assert.equal((await open()).read.mode, "NONE");
  if (!input.before) {
    await mode(0, "指定仓库");
    for (const code of ["EAST", "WEST"]) await box(code).click();
    await mode(0, "全部仓库");
    const impact = await click(p, review, "POST", path + "/impact");
    assert.deepEqual(impact.proposal.read, { mode: "ALL", warehouseIds: [] });
    assert.deepEqual(impact.proposal.write, { mode: "NONE", warehouseIds: [] });
    await button(panel, "返回修改").click();
    await restore.click();
    assert.ok(await review.isDisabled());
    assert.deepEqual(calls, ["GET", "POST"]);
  }
  await mode(0, "指定仓库");
  await box("EAST").click();
  await save();
  assert.equal((await open()).read.mode, "SPECIFIED");
  await box("EAST").waitFor();
  assert.ok(await checked("EAST"));
  await shot(p, "07-initial");
  step("指定两仓再切回");
  await box("WEST").click();
  await shot(p, "08-edited");
  await mode(0, "全部仓库");
  await mode(0, "指定仓库");
  await box("WEST").waitFor();
  await shot(p, "09-return");
  for (const code of ["EAST", "WEST"]) assert.equal(await checked(code), !input.before);
  const initialCalls = input.before ? ["GET", "POST", "PUT", "GET"] : ["GET", "POST", "POST", "PUT", "GET"];
  assert.deepEqual(calls, initialCalls);
  if (input.before) return;
  step("恢复原授权、本地回焦与维护前置条件");
  await restore.click();
  await hidden(restore);
  assert.ok(await modes.first().locator("input:checked").evaluate(el => el === document.activeElement));
  assert.ok(await checked("EAST") && !await checked("WEST"));
  assert.ok(await box("WEST", 1).locator("input").isDisabled());
  await box("WEST", 1).evaluate(label => label.click());
  assert.ok(!await checked("WEST", 1) && await review.isDisabled());
  await shot(p, "10-restored");
  await mode(0, "全部仓库");
  await mode(0, "指定仓库");
  await box("WEST").waitFor();
  assert.ok(!await checked("WEST") && await review.isDisabled());
  await box("EAST", 1).click();
  await box("EAST", 1).click();
  assert.ok(await modes.last().locator("input[value=SPECIFIED]").isChecked());
  assert.ok(await review.isDisabled());
  await shot(p, "11-empty-write");
  await mode(1, "不分配");
  assert.equal(await restore.count(), 0);
  await box("WEST").click();
  assert.ok(!await checked("WEST", 1) && await box("WEST", 1).locator("input").isEnabled());
  await button(panel, "将已选查看仓库全部设为可维护").click();
  await mode(1, "不分配");
  await box("WEST").click();
  step("暂存维护越界，确认和取消");
  await mode(1, "指定仓库");
  const confirm = button(p, "确认同步缩小");
  await confirm.waitFor();
  await p.locator(".el-message-box").getByText(/西仓.*WEST/).waitFor();
  await shot(p, "12-shrink");
  await button(p, "保留原选择").click();
  await hidden(confirm);
  assert.ok(await modes.last().locator("input[value=NONE]").isChecked());
  assert.ok(!await checked("EAST", 1) && !await checked("WEST", 1));
  await mode(1, "指定仓库");
  await confirm.click();
  await hidden(confirm);
  assert.ok(await checked("EAST", 1) && !await checked("WEST", 1));
  await box("EAST").click();
  await button(p, "保留原选择").click();
  await hidden(confirm);
  assert.ok(await checked("EAST") && await checked("EAST", 1));
  await shot(p, "13-gated");
  await box("EAST").click();
  await confirm.click();
  await hidden(confirm);
  assert.ok(!await checked("EAST", 1) && await review.isDisabled());
  await mode(0, "全部仓库");
  await mode(0, "指定仓库");
  await box("EAST").waitFor();
  assert.ok(!await checked("EAST") && await review.isDisabled());
  await restore.click();
  assert.deepEqual(calls, initialCalls);
  step("已选返回、预览返回、全部仓库提交");
  await box("WEST").click();
  await box("WEST", 1).click();
  await button(panel, "查看已选（2）").click();
  await mode(1, "不分配");
  await click(p, review, "POST", path + "/impact");
  await button(panel, "返回修改").click();
  await mode(1, "指定仓库");
  assert.ok(await checked("WEST", 1));
  await mode(1, "不分配");
  await mode(0, "全部仓库");
  await shot(p, "14-all");
  const bodies = [];
  p.on("request", r => {
    if ([path, path + "/impact"].includes(new URL(r.url()).pathname) && r.method() !== "GET") {
      const { read, write } = r.postDataJSON();
      bodies.push([read, write]);
    }
  });
  await save(true);
  const all = { mode: "ALL", warehouseIds: [] };
  const none = { mode: "NONE", warehouseIds: [] };
  assert.deepEqual(bodies, [[all, none], [all, none]]);
  const latest = await open();
  assert.deepEqual([latest.read, latest.write, latest.warehouses], [all, none, []]);
  await mode(0, "指定仓库");
  await box("EAST").waitFor();
  assert.ok(!await checked("EAST") && !await checked("WEST"));
  for (const code of ["EAST", "WEST"]) await box(code).click();
  await mode(0, "全部仓库");
  assert.ok(await review.isDisabled());
  assert.equal(await restore.count(), 0);
  await shot(p, "15-unchanged");
  await mode(0, "指定仓库");
  await box("EAST").waitFor();
  assert.ok(await checked("EAST") && await checked("WEST"));
  await p.setViewportSize(phone);
  await shot(p, "16-mobile");
  await button(panel, "取消").click();
  await hidden(panel);
  assert.deepEqual(calls, [...initialCalls, "POST", "POST", "PUT", "GET"]);
  console.log("PASS 两次独立保存，恢复、切换及取消无授权请求，预览和保存无暂存 ID");
}
try {
  const p = await login(input["管理员"]);
  await history(p);
  await scope(p);
  assert.deepEqual(faults, []);
  await p.close();
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/(ux-grant-edit|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, lines.join(", "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
