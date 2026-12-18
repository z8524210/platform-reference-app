// 混合权限和跨页验证，只允许在 ux_browser 的独占样本上运行。
import assert from "node:assert/strict";
import {
  browser, button, click, close, complete, dialog, faults, hidden, input, login, menu, row, shot, stage, step
} from "./wp05-browser-base.mjs";

const path = "/api/admin/warehouses";
const table = p => p.locator(".admin-page .el-table");
async function checkPage(p, data, editable) {
  await complete(p);
  assert.equal(data.items.filter(item => item.canEdit).length, editable);
  assert.ok(data.items.every(item => !item.canToggle));
  assert.equal(await button(table(p), "编辑").count(), editable);
  assert.equal(await table(p).getByText("只读", { exact: true }).count(), data.items.length - editable);
  assert.equal(await p.locator(".readonly-hint").count(), 0);
  assert.doesNotMatch(await p.locator(".admin-page").innerText(), /没有可维护|未分配维护|没有维护范围|修改或启停需要/);
  assert.equal(await p.locator(".creation-note").count(), Number(data.items.length > editable));
  assert.ok(await button(p, "新增仓库").isEnabled());
}

try {
  step("首屏部分可编辑，另一页全部只读");
  const p = await login(input.operator, false);
  const first = await click(p, menu(p, "仓库管理"), "GET", path);
  assert.equal(first.totalItems, 23);
  await checkPage(p, first, 1);
  const maintained = first.items.find(item => item.canEdit);
  await button(row(table(p), maintained.code), "编辑").waitFor();
  await shot(p, "warehouse-mixed");
  const second = await click(p, p.locator(".el-pagination .btn-next"), "GET", path);
  assert.equal(second.items.length, 3);
  await checkPage(p, second, 0);
  const item = second.items[0];
  const detail = await click(p, button(row(table(p), item.code), "详情"), "GET", path + "/" + item.id);
  assert.equal(detail.canEdit, false);
  const win = dialog(p, "仓库详情");
  await win.getByText("修改或启停需要相应权限和该仓库的维护范围。").waitFor();
  await close(win);
  assert.equal((await p.locator(".el-pager .is-active").innerText()).trim(), "2");
  await shot(p, "warehouse-page2");

  step("筛选全页只读、重置后仍可编辑原仓");
  const query = p.getByRole("search", { name: "查询仓库" });
  await query.getByRole("textbox", { name: "仓库编码或名称" }).fill(item.code);
  const filtered = await click(p, button(query, "查询"), "GET", path);
  assert.deepEqual(filtered.items.map(x => x.id), [item.id]);
  await checkPage(p, filtered, 0);
  const reset = await click(p, button(query, "重置"), "GET", path);
  await checkPage(p, reset, 1);
  assert.equal(reset.items.find(x => x.canEdit).id, maintained.id);

  step("建仓后只读，列表回读失败保留创建结果，刷新成功清除旧提示");
  await click(p, button(p, "新增仓库"), "GET", path + "/organizations");
  const form = dialog(p, "新增仓库");
  await form.locator("#warehouse-name").fill("新中转仓");
  await form.locator("#warehouse-code").fill("TRANSFER");
  await form.locator(".el-select").click();
  await p.locator(".organization-tree-options:visible .org-code").filter({ hasText: "MIXED" }).click();
  await form.locator(".org-selection").filter({ hasText: "MIXED" }).waitFor();
  const saved = await click(p, button(form, "保存"), "POST", path);
  const receipt = dialog(p, "仓库创建成功");
  await receipt.getByText(/创建仓库不会改变你的维护范围/).waitFor();
  const created = await click(p, button(receipt, "查看仓库详情"), "GET", path + "/" + saved.id);
  assert.equal(created.code, "TRANSFER");
  assert.ok(!created.canEdit && !created.canToggle);
  await win.getByText("只读", { exact: true }).waitFor();
  await p.route("**" + path + "?*", route => route.fulfill({ status: 503, json: {} }), { times: 1 });
  await close(win);
  const retained = p.getByText("仓库已创建，最新列表暂未加载");
  await retained.waitFor();
  await shot(p, "warehouse-read-failure");
  const latest = await click(p, button(p, "刷新"), "GET", path);
  await checkPage(p, latest, 1);
  assert.equal(latest.totalItems, 24);
  await hidden(retained);
  await row(table(p), "TRANSFER").getByText("只读").waitFor();
  assert.equal(p.metrics.writes, 1);
  assert.deepEqual(faults, []);
  console.log("PASS 两页 23 仓、仅一仓可编辑，筛选重置、只读详情，新增一次未扩权，回读 503 后刷新共 24 仓");
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/(ux-warehouse|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ":" + line);
  console.error("FAIL", stage, lines.join(", "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
