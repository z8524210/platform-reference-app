// 与第一阶段同一工单、同一系统岗位，从已登录菜单开始，不含准备样本和截图时间。
import assert from "node:assert/strict";
import { browser, button, click, dialog, dir, enter, faults, login, search, shot, target, users }
  from "./wp05-browser-base.mjs";

let stage = "登录";
try {
  const p = await login();
  assert.equal(p.rights.length, 28);
  let otherApi = 0, errors = 0;
  const id = "9007199254740993";
  const detail = users + "/" + id;
  p.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/api/") && ![dir, detail, users].includes(path)) otherApi++;
  });
  p.on("response", response => { if (response.status() >= 400) errors++; });
  stage = "首页";
  const start = performance.now();
  const page = await enter(p);
  assert.equal(page.items.length, 20);
  assert.equal(page.totalItems, 45);
  stage = "用户名直查";
  const found = await search(p, "night_043", "", true);
  assert.equal(found.totalItems, 1);
  assert.equal(found.items[0].id, id);
  assert.equal(found.items[0].username, "night_043");
  const row = target(p, { id });
  for (const part of [id, "林舟", "正常", "night_043"]) assert.ok((await row.innerText()).includes(part));
  const locatedMs = Math.round(performance.now() - start);
  assert.deepEqual(p.metrics, { directory: 2, legacy: 0, detail: 0, writes: 0 });
  stage = "人工选择详情";
  const person = await click(p, button(row, "详情"), "GET", detail);
  assert.equal(person.id, id);
  const panel = dialog(p, "用户详情");
  await panel.waitFor();
  for (const part of [id, "林舟", "night_043"]) assert.ok((await panel.innerText()).includes(part));
  const confirmedMs = Math.round(performance.now() - start);
  await shot(p, "confirmed");
  assert.deepEqual(p.metrics, { directory: 2, legacy: 0, detail: 1, writes: 0 });
  assert.equal(faults.length + errors, 0);
  console.log(JSON.stringify({ version: browser.version(), locatedMs, confirmedMs, otherApi, errors, ...p.metrics }));
} catch {
  console.error("对照失败", stage);
  process.exitCode = 1;
} finally {
  await browser.close();
}
