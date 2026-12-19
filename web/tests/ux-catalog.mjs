// 仅用于 wp05_manual 合成样本的独占回环测试库。通过页面提交并核对服务端回执及重读。
import assert from "node:assert/strict";
import {
  browser, button, click, close, complete, desk, dialog, faults, fit, hidden, input, login, matches, menu, phone,
  row, shot, stage, step
} from "./wp05-browser-base.mjs";

const products = "/api/admin/products";
const organizations = "/api/admin/organizations";
const warehouses = "/api/admin/warehouses";
const roles = "/api/admin/roles";
const permissions = "/api/admin/permissions";
const grants = "/api/admin/grants/v1";
const miss = "ux-no-such-item";
const table = p => p.locator(".admin-page .el-table");
const field = (p, id) => p.locator("#" + id);
const save = win => button(win, "保存");
const confirmation = p => button(p.locator(".el-message-box:visible"), "确认");
const read = (p, path) => p.waitForResponse(r => matches(r, "GET", path));

async function body(response) {
  assert.equal(response.status(), 200);
  const value = await response.json();
  assert.equal(value.code, "0");
  return value.data;
}

async function visit(p, name, path) {
  if (!await menu(p, name).isVisible()) await menu(p, "系统管理").click();
  const result = await click(p, menu(p, name), "GET", path);
  await p.locator(".admin-page").getByRole("heading", { name, exact: true }).waitFor();
  await complete(p);
  return result;
}

async function filter(p, path, value) {
  const box = path === roles ? field(p, "role-keyword") : p.locator(".catalog-search input").first();
  await box.fill(value);
  const data = await click(p, () => box.press("Enter"), "GET", path);
  await complete(p);
  return data.items;
}

async function invalid(p, id, message) {
  await p.locator("#" + id + "-help[role=alert]").filter({ hasText: message }).waitFor();
}

async function saved(p, trigger, method, path, list = path, keyword) {
  const count = p.metrics.writes;
  const [response, receipt] = await Promise.all([read(p, list), click(p, trigger, method, path)]);
  const data = await body(response);
  if (keyword !== undefined) assert.equal(new URL(response.url()).searchParams.get("keyword"), keyword);
  assert.match(receipt.id, /^[1-9]\d*$/);
  await complete(p);
  assert.equal(p.metrics.writes, count + 1);
  return { receipt, rows: list === organizations ? data : data.items };
}

async function status(p, path, item, enabled) {
  await button(row(table(p), item.code), enabled ? "启用" : "停用").click();
  const { rows } = await saved(p, confirmation(p), "PUT", path + "/" + item.id + "/status", path);
  assert.equal(rows.find(record => record.id === item.id)?.enabled, enabled);
  await button(row(table(p), item.code), enabled ? "停用" : "启用").waitFor();
}

async function mobile(p, name, box, ...labels) {
  await p.setViewportSize(phone);
  await shot(p, "catalog-" + name + "-mobile");
  await fit(box, ...labels);
  await p.setViewportSize(desk);
}

async function productFlow(p, other) {
  step("商品空表单、字段纠错、排除筛选");
  await visit(p, "商品管理", products);
  assert.equal((await filter(p, products, miss)).length, 0);
  const code = "UX-P01";
  const name = "盘点标签";
  await button(p, "新增商品").click();
  const create = dialog(p, "新增商品");
  await field(p, "product-name").fill("备用标签");
  await field(p, "product-code").fill("UX-P00");
  await field(p, "product-unit").fill("包");
  await saved(p, save(create), "POST", products, products, miss);
  await hidden(create);
  await p.getByText(/商品已创建.*备用标签.*UX-P00/).first().waitFor();
  await button(p, "继续新增").click();
  for (const id of ["product-name", "product-code", "product-unit"]) assert.equal(await field(p, id).inputValue(), "");
  const before = p.metrics.writes;
  await field(p, "product-code").fill("!bad");
  await field(p, "product-description").fill("商".repeat(501));
  await save(create).click();
  await invalid(p, "product-name", /请输入/);
  await invalid(p, "product-code", /编码/);
  await invalid(p, "product-unit", /请输入/);
  await invalid(p, "product-description", /500/);
  await p.locator("#product-name:focus").waitFor();
  assert.equal(p.metrics.writes, before);
  await shot(p, "catalog-product-validation");
  await field(p, "product-name").fill(name);
  await field(p, "product-code").fill(code);
  await field(p, "product-unit").fill("卷");
  await field(p, "product-description").fill("小号");
  const { receipt, rows } = await saved(p, save(create), "POST", products, products, miss);
  assert.equal(rows.length, 0);
  await hidden(create);
  await p.getByText(/商品已创建/).filter({ hasText: code }).first().waitFor();
  const path = products + "/" + receipt.id;
  const detail = await click(p, button(p, "查看商品详情"), "GET", path);
  assert.equal(detail.id, receipt.id);
  assert.equal(detail.code, code);
  const view = dialog(p, "商品详情");
  await view.waitFor();
  assert.equal(await p.locator(".admin-page .receipt-actions").count(), 0);
  assert.equal(await p.locator(".catalog-search input").first().inputValue(), miss);
  await mobile(p, "product-detail", view, code, name, "小号");
  await click(p, button(view, "编辑商品"), "GET", path);
  const edit = dialog(p, "编辑商品");
  await edit.waitFor();
  assert.ok(await field(p, "product-code").isDisabled());
  assert.ok(await field(p, "product-unit").isDisabled());
  await field(p, "product-name").fill("未提交修改");

  step("商品双会话版本冲突与重新读取");
  await visit(other, "商品管理", products);
  await click(other, button(row(table(other), code), "编辑"), "GET", path);
  await field(other, "product-name").fill("另一人已修订");
  const newer = await saved(other, save(dialog(other, "编辑商品")), "PUT", path, products);
  assert.ok(newer.receipt.version > receipt.version);
  await click(p, save(edit), "PUT", path, 409);
  const discard = button(edit, "放弃修改并重新读取");
  await discard.waitFor();
  assert.equal(await save(edit).count(), 0);
  assert.equal(await field(p, "product-name").inputValue(), "未提交修改");
  await shot(p, "catalog-product-conflict");
  const latest = await click(p, discard, "GET", path);
  assert.equal(latest.version, newer.receipt.version);
  await save(edit).waitFor();
  assert.equal(await field(p, "product-name").inputValue(), "另一人已修订");
  await field(p, "product-name").fill(name);
  const revised = await saved(p, save(edit), "PUT", path, products, miss);
  assert.ok(revised.receipt.version > latest.version);
  const found = await filter(p, products, code);
  assert.deepEqual(found.map(item => item.id), [receipt.id]);
  assert.equal(found[0].name, name);
  await status(p, products, found[0], false);
  await status(p, products, found[0], true);

  step("商品重码纠错、真实提交后中断响应、只读核对");
  await button(p, "新增商品").click();
  await field(p, "product-name").fill(name);
  await field(p, "product-code").fill(code);
  await field(p, "product-unit").fill("包");
  await click(p, save(create), "POST", products, 409);
  await invalid(p, "product-code", /编码已使用/);
  assert.equal(await field(p, "product-unit").inputValue(), "包");
  const second = "UX-P02";
  await field(p, "product-code").fill(second);
  const writes = p.metrics.writes;
  // 真实 POST 已完成，仅向页面中断此次回执，随后恢复原服务。
  const sent = Promise.withResolvers();
  await p.route("**" + products, async route => {
    try {
      assert.equal(route.request().method(), "POST");
      const result = await body(await route.fetch());
      await route.abort("failed");
      sent.resolve(result.id);
    } catch (cause) {
      sent.reject(cause);
      await route.abort().catch(() => {});
    }
  }, { times: 1 });
  const [id] = await Promise.all([sent.promise, save(create).click(), hidden(create)]);
  assert.notEqual(id, receipt.id);
  await p.getByText("本次创建结果尚未确认", { exact: true }).waitFor();
  assert.equal(await button(p, "继续新增").count(), 0);
  const checked = await click(p, button(p, "按编码核对"), "GET", products);
  assert.deepEqual(checked.items.map(item => [item.id, item.code]), [[id, second]]);
  await row(table(p), second).waitFor();
  assert.equal(await p.getByText(/商品已创建/).count(), 0);
  assert.equal(p.metrics.writes, writes + 1);
  await shot(p, "catalog-product-uncertain");
  console.log("PASS 商品字段纠错、筛选外定位、双会话版本冲突、启停、重码及响应丢失后单次写入");
}

async function chooseOrganization(p, win, code) {
  await win.locator(".el-select").click();
  await p.locator(".organization-tree-options:visible .org-code").filter({ hasText: code }).click();
  await win.locator(".org-selection").filter({ hasText: code }).waitFor();
}

async function organizationFlow(p) {
  step("组织排序与重码纠错、同名节点筛选外定位");
  await visit(p, "组织管理", organizations);
  const key = field(p, "organization-keyword");
  await key.fill("SUPPLY");
  await key.press("Enter");
  const results = p.locator(".org-results");
  await row(results, "SUPPLY").waitFor();
  await key.fill("切换前的查询草稿");
  const units = [];
  const name = "驻点配送";
  for (const code of ["UX-ORG-A", "UX-ORG-B"]) {
    await button(p, "新增组织").click();
    const form = dialog(p, "新增组织");
    await field(p, "organization-name").fill(name);
    await field(p, "organization-code").fill(units[0]?.code ?? code);
    if (!units.length) {
      const count = p.metrics.writes;
      await field(p, "organization-order").fill("2.5");
      await save(form).click();
      await invalid(p, "organization-order", /整数/);
      assert.equal(p.metrics.writes, count);
      await field(p, "organization-order").fill("-2");
    } else {
      await click(p, save(form), "POST", organizations, 409);
      await invalid(p, "organization-code", /编码已使用/);
      await field(p, "organization-code").fill(code);
    }
    const { rows, receipt } = await saved(p, save(form), "POST", organizations);
    await hidden(form);
    const unit = rows.find(item => item.id === receipt.id);
    assert.equal(unit.code, code);
    assert.equal(unit.name, name);
    assert.equal(unit.sortOrder, units.length ? 0 : -2);
    assert.equal(unit.parentId, null);
    units.push(unit);
    assert.equal(await row(results, code).count(), 0);
    if (units.length === 1) {
      // 仅本次回读模拟未包含新组织的有效树，不能借同名节点认定定位成功。
      await p.route("**" + organizations, async route => {
        const response = await route.fetch();
        const json = await response.json();
        json.data = json.data.filter(item => item.id !== unit.id);
        await route.fulfill({ response, json });
      }, { times: 1 });
      await click(p, button(p, "刷新"), "GET", organizations);
      await complete(p);
      await button(p, "定位新组织").click();
      await p.getByText(/未在当前组织树中找到/).waitFor();
      assert.ok(await button(p, "定位新组织").isEnabled());
      assert.equal(await p.locator(".org-tree tr.is-located").count(), 0);
      await click(p, button(p, "刷新"), "GET", organizations);
      await complete(p);
    }
    await button(p, "定位新组织").click();
    await p.locator('.org-tree tr.is-located [data-org-id="' + unit.id + '"]:focus').waitFor();
    await p.locator(".org-target").filter({ hasText: code }).waitFor();
    assert.equal(await p.locator(".org-tree tr.is-located").count(), 1);
    assert.equal(await button(p, "定位新组织").count(), 0);
    assert.equal(await p.locator(".receipt-actions").count(), 0);
    assert.ok(await p.locator(".org-tree tr.is-located").evaluate(r => {
      const rect = r.getBoundingClientRect();
      return rect.top >= 0 && rect.bottom <= innerHeight;
    }));
    if (units.length === 2) await shot(p, "catalog-organization-located");
    await button(p, "返回搜索结果").click();
    await row(results, "SUPPLY").waitFor();
    assert.equal(await key.inputValue(), "切换前的查询草稿");
  }
  const [parent, child] = units;
  assert.notEqual(parent.id, child.id);
  await key.fill(name);
  await key.press("Enter");
  await row(results, child.code).waitFor();
  assert.equal(await results.locator("tbody tr").count(), 2);
  await mobile(p, "organization-results", results, child.code, parent.code);

  step("组织移动、排除自身和下级、编辑后重读");
  await button(row(results, child.code), "在树中定位").click();
  await button(row(table(p), child.code), "移动").click();
  const move = dialog(p, "移动组织");
  assert.ok(await button(move, "确认移动").isDisabled());
  await chooseOrganization(p, move, parent.code);
  const path = organizations + "/" + child.id;
  const moved = await saved(p, button(move, "确认移动"), "PUT", path + "/move", organizations);
  assert.equal(moved.rows.find(item => item.id === child.id).parentId, parent.id);
  await hidden(move);
  await button(row(table(p), parent.code), "移动").click();
  await move.locator(".el-select").click();
  const choices = p.locator(".organization-tree-options:visible .org-code");
  await choices.filter({ hasText: "SUPPLY" }).waitFor();
  for (const unit of units) assert.equal(await choices.filter({ hasText: unit.code }).count(), 0);
  await p.keyboard.press("Escape");
  await button(move, "取消").click();
  await hidden(move);
  await button(row(table(p), child.code), "编辑").click();
  const edit = dialog(p, "编辑组织");
  assert.ok(await field(p, "organization-code").isDisabled());
  await field(p, "organization-name").fill("配送二部");
  const edited = await saved(p, save(edit), "PUT", path, organizations);
  assert.equal(edited.rows.find(item => item.id === child.id).name, "配送二部");
  await hidden(edit);
  step("连续新增同级组织，核对父级、取消定位与窄屏长路径");
  await button(p, "重置").click();
  await button(row(table(p), parent.code), "新增下级").click();
  const create = dialog(p, "新增组织");
  for (const suffix of ["C", "D"]) {
    const code = "UX-ORG-" + suffix;
    await create.locator(".org-selection").filter({ hasText: parent.code }).waitFor();
    assert.equal(await field(p, "organization-name").inputValue(), "");
    assert.equal(await field(p, "organization-code").inputValue(), "");
    await field(p, "organization-name").fill("同级配送点" + suffix);
    await field(p, "organization-code").fill(code);
    const next = await saved(p, save(create), "POST", organizations);
    await hidden(create);
    assert.equal(next.rows.find(item => item.id === next.receipt.id).parentId, parent.id);
    if (suffix === "C") await button(p, "继续新增").click();
  }
  await button(p, "定位新组织").click();
  const position = p.locator(".org-target");
  await position.filter({ hasText: "UX-ORG-D" }).waitFor();
  const cancel = button(position, "取消定位");
  const pathBox = await position.locator("span").first().boundingBox();
  const actionBox = await cancel.boundingBox();
  assert.ok(Math.abs(pathBox.y - actionBox.y) < 12 && actionBox.x >= pathBox.x + pathBox.width);
  await shot(p, "catalog-organization-unfiltered");
  await mobile(p, "organization-path", position, "UX-ORG-D", "取消定位");
  await cancel.click();
  await hidden(position);
  assert.equal(await p.locator(".org-tree tr.is-located").count(), 0);
  await p.locator("#organization-keyword:focus").waitFor();
  console.log("PASS 组织排序和重码、定位失败重试、同名节点精确定位、原筛选与草稿恢复、移动编辑、同级续办和取消定位");
  return units;
}

async function warehouseFlow(p, other, [parent, child]) {
  step("仓库表单必填项、重码及组织失效");
  await visit(p, "仓库管理", warehouses);
  assert.equal((await filter(p, warehouses, miss)).length, 0);
  const candidates = warehouses + "/organizations";
  const items = await click(p, button(p, "新增仓库"), "GET", candidates);
  assert.ok(items.some(item => item.id === child.id));
  const form = dialog(p, "新增仓库");
  await field(p, "warehouse-name").fill("备用仓");
  await field(p, "warehouse-code").fill("UX-W00");
  await chooseOrganization(p, form, parent.code);
  await click(p, save(form), "POST", warehouses);
  const success = dialog(p, "仓库创建成功");
  await success.getByText("UX-W00", { exact: true }).waitFor();
  await click(p, button(success, "继续新增"), "GET", candidates);
  await form.waitFor();
  assert.equal(await field(p, "warehouse-code").inputValue(), "");
  assert.equal(await field(p, "warehouse-name").inputValue(), "");
  assert.equal(await form.locator(".org-selection").count(), 0);
  const count = p.metrics.writes;
  const code = "UX-W01";
  await field(p, "warehouse-name").fill("周转仓");
  await field(p, "warehouse-code").fill("EAST");
  await save(form).click();
  await invalid(p, "warehouse-organization", /请选择/);
  assert.equal(p.metrics.writes, count);
  await chooseOrganization(p, form, child.code);
  await click(p, save(form), "POST", warehouses, 409);
  await invalid(p, "warehouse-code", /编码已使用/);
  await field(p, "warehouse-code").fill(code);
  await visit(other, "组织管理", organizations);
  await status(other, organizations, child, false);
  await click(p, save(form), "POST", warehouses, 409);
  await form.getByText(/上级组织已停用/).first().waitFor();
  const current = await click(p, button(form, "刷新组织"), "GET", candidates);
  assert.ok(!current.some(item => item.id === child.id));
  await form.getByText(/所选组织已不可用/).waitFor();
  assert.ok(await save(form).isDisabled());
  assert.equal(await field(p, "warehouse-code").inputValue(), code);
  await shot(p, "catalog-warehouse-stale");
  await chooseOrganization(p, form, parent.code);
  const receipt = await click(p, save(form), "POST", warehouses);
  assert.match(receipt.id, /^[1-9]\d*$/);
  const win = dialog(p, "仓库创建成功");
  await win.waitFor();
  await mobile(p, "warehouse-receipt", win, parent.code, code);
  const path = warehouses + "/" + receipt.id;
  const detail = await click(p, button(win, "查看仓库详情"), "GET", path);
  assert.equal(detail.code, code);
  assert.equal(detail.organizationId, parent.id);
  const [response] = await Promise.all([read(p, warehouses), close(dialog(p, "仓库详情"))]);
  assert.equal(new URL(response.url()).searchParams.get("keyword"), miss);
  assert.equal((await body(response)).items.length, 0);
  await complete(p);

  assert.equal(await p.getByText(/仓库已创建/).count(), 0);
  assert.equal(await p.locator(".catalog-search input").first().inputValue(), miss);
  console.log("PASS 商品、同级组织和仓库连续新增，筛选、详情和定位返回无重复成功条");
  step("仓库定位、更新与启停，阻止停用仍被占用的组织");
  const [found] = await filter(p, warehouses, code);
  assert.equal(found.id, receipt.id);
  await click(p, button(row(table(p), code), "编辑"), "GET", candidates);
  const edit = dialog(p, "编辑仓库");
  assert.ok(await field(p, "warehouse-code").isDisabled());
  await field(p, "warehouse-address").fill("配送区北门");
  const changed = await saved(p, save(edit), "PUT", path, warehouses, code);
  assert.equal(changed.rows.find(item => item.id === receipt.id).address, "配送区北门");
  await hidden(edit);
  await status(p, warehouses, found, false);
  await status(p, warehouses, found, true);
  await button(row(table(other), parent.code), "停用").click();
  await click(other, confirmation(other), "PUT", organizations + "/" + parent.id + "/status", 409);
  await other.getByText(/该组织仍有启用的仓库/).first().waitFor();
  await status(other, organizations, child, true);
  console.log("PASS 仓库必填、重码、跨会话归属失效重选、详情续办、编辑启停及关联组织冲突");
}

const roleCode = "ux-catalog";
const roleName = "商品核对员";
const right = "product:read";

async function relation(p, panel, roleId, bind) {
  const before = p.metrics.writes;
  await field(panel, "permission-keyword").fill(right);
  const entry = panel.locator('.permission-row[data-code="' + right + '"]');
  const id = await entry.getAttribute("data-id");
  assert.match(id, /^[1-9]\d*$/);
  const path = grants + "/roles/" + roleId + "/permissions/" + id;
  const action = bind ? "BIND_PERMISSION" : "UNBIND_PERMISSION";
  const label = bind ? "确认添加权限" : "确认解除权限";
  const preview = await click(p, button(entry, bind ? "添加" : "解除"), "GET", path + (bind ? "/impact" : "/withdrawal"));
  assert.equal(preview.protocol, "grant-v1");
  assert.equal(preview.action, action);
  assert.equal(preview.ready, true);
  assert.equal(preview.kind, "NONE");
  assert.equal(preview.target.roleId, roleId);
  assert.equal(preview.target.permissionId, id);
  const prompt = dialog(p, label);
  await prompt.getByText(new RegExp(roleCode)).first().waitFor();
  assert.equal(p.metrics.writes, before);
  const [registered, refreshed, result] = await Promise.all([
    p.waitForResponse(r => matches(r, "POST", grants + "/operations")),
    read(p, roles + "/" + roleId + "/permissions"),
    click(p, button(prompt, label), bind ? "PUT" : "DELETE", path)
  ]);
  assert.equal(registered.status(), 200);
  assert.equal(result.action, action);
  assert.deepEqual(result.target, preview.target);
  assert.equal(result.state, "CLOSED");
  assert.equal(result.result, "CHANGED");
  assert.deepEqual((await body(refreshed)).map(item => item.code), bind ? [right] : []);
  await hidden(prompt);
  await button(entry, bind ? "解除" : "添加").waitFor();
  assert.equal(p.metrics.writes, before + 2);
  return id;
}

async function policy(p, id, expected, delegable) {
  const before = p.metrics.writes;
  const entry = p.locator('tr[data-row="' + id + '"]');
  const control = entry.locator('td[data-field="delegable"] .el-switch');
  await control.locator(".el-switch__core").click();
  const prompt = p.locator(".el-message-box:visible");
  await prompt.getByText(right, { exact: false }).first().waitFor();
  await prompt.getByText(expected === 204 && delegable ? /不会自动授予任何人/ : /请先解除所有角色的已有绑定/).waitFor();
  assert.equal(p.metrics.writes, before);
  // 合成权限目录跨页，必须核对含目标 ID 的分片。
  const [response] = await Promise.all([
    p.waitForResponse(async r => matches(r, "GET", permissions) && (await body(r)).items.some(item => item.id === id)),
    click(p, confirmation(p), "PUT", permissions + "/" + id + "/policy", expected)
  ]);
  const updated = (await body(response)).items.find(item => item.id === id);
  assert.equal(updated.delegable, delegable);
  assert.equal(updated.enabled, true);
  await complete(p);
  await entry.locator('td[data-field="delegable"] .el-switch:not(.is-disabled)' +
    (delegable ? ".is-checked" : ":not(.is-checked)")).waitFor();
  assert.equal(p.metrics.writes, before + 1);
}

async function roleFlow(p) {
  step("受保护角色、搜索边界、角色表单纠错与重码");
  await visit(p, "角色管理", roles);
  const system = row(table(p), "system-admin");
  await button(system, "查看权限").waitFor();
  for (const action of ["编辑", "停用", "配置权限"]) assert.equal(await button(system, action).count(), 0);
  const key = field(p, "role-keyword");
  await key.fill("角".repeat(121));
  await key.press("Enter");
  await p.locator(".role-input-error").waitFor();
  assert.equal((await filter(p, roles, miss)).length, 0);
  await button(p, "创建角色").click();
  const create = dialog(p, "创建普通角色");
  const before = p.metrics.writes;
  await field(p, "role-code").fill("Invalid");
  await field(p, "role-description").fill("角".repeat(501));
  await save(create).click();
  await invalid(p, "role-name", /请输入/);
  await invalid(p, "role-code", /小写/);
  await invalid(p, "role-description", /500/);
  assert.equal(p.metrics.writes, before);
  await field(p, "role-name").fill(roleName);
  await field(p, "role-code").fill("reader");
  await field(p, "role-description").fill("比对盘点标签");
  await click(p, save(create), "POST", roles, 409);
  await invalid(p, "role-code", /编码.*存在/);
  assert.equal(await field(p, "role-name").inputValue(), roleName);
  await field(p, "role-code").fill(roleCode);
  const { receipt, rows } = await saved(p, save(create), "POST", roles, roles, miss);
  assert.equal(rows.length, 0);
  await hidden(create);

  step("筛选外按新角色 ID 续办，授权回执及绑定重读");
  const path = roles + "/" + receipt.id;
  const initial = await click(p, button(p, "继续配置权限"), "GET", path + "/permissions");
  assert.deepEqual(initial, []);
  const panel = dialog(p, roleName + " · 配置权限");
  const id = await relation(p, panel, receipt.id, true);
  await button(panel, "查看全部已配置").click();
  await panel.getByText("全部已配置 1 项").waitFor();
  await panel.getByText("显示编码", { exact: true }).click();
  await panel.getByText(right, { exact: true }).waitFor();
  await mobile(p, "role-configured", panel, roleCode, right);
  await button(panel, "返回原筛选").click();
  assert.equal(await field(panel, "permission-keyword").inputValue(), right);
  await button(panel, "完成").click();
  await hidden(panel);

  step("已有绑定时禁止关闭权限分配并指明相关角色");
  await visit(p, "权限目录", permissions);
  await field(p, "permission-keyword").fill(right);
  await policy(p, id, 409, true);
  const message = p.locator(".conflict");
  await message.filter({ hasText: roleCode }).waitFor();
  assert.ok((await message.innerText()).includes(roleName));
  await shot(p, "catalog-permission-conflict");

  step("角色编辑后复核原绑定，单项解除并重读");
  await visit(p, "角色管理", roles);
  const [found] = await filter(p, roles, roleCode);
  assert.equal(found.id, receipt.id);
  const item = row(table(p), roleCode);
  await button(item, "编辑").click();
  const edit = dialog(p, "编辑角色");
  assert.ok(!await field(p, "role-code").isEditable());
  await field(p, "role-description").fill("交接后停止查询");
  const changed = await saved(p, save(edit), "PUT", path, roles, roleCode);
  assert.equal(changed.rows[0].description, "交接后停止查询");
  await hidden(edit);
  const bindings = await click(p, button(item, "配置权限"), "GET", path + "/permissions");
  assert.deepEqual(bindings.map(value => value.id), [id]);
  assert.equal(await relation(p, panel, receipt.id, false), id);
  await button(panel, "完成").click();
  await hidden(panel);
  console.log("PASS 角色搜索边界、重码纠错、筛选外续办、受保护入口、角色编辑和绑定解除回执");

  step("解除普通角色绑定后调整并还原分配策略");
  await visit(p, "权限目录", permissions);
  await p.getByText(/此处管理权限的全局设置。仅调整单个角色/).waitFor();
  await field(p, "permission-keyword").fill(right);
  await policy(p, id, 204, false);
  await policy(p, id, 204, true);
  console.log("PASS 权限查询、已有绑定冲突指引、解绑后调整分配策略并恢复原值");
}

try {
  step("两个独立合成管理员会话");
  const p = await login(input["管理员"], false);
  const other = await login(input["管理员"], false);
  await productFlow(p, other);
  const units = await organizationFlow(p);
  await warehouseFlow(p, other, units);
  await other.close();
  await roleFlow(p);
  step("浏览器页面错误核对");
  assert.deepEqual(faults, []);
  console.log("PASS 五个管理页面无脚本异常");
} catch (error) {
  const lines = [...String(error?.stack).matchAll(/(ux-catalog|wp05-browser-base)\.mjs:(\d+):/g)]
    .map(([, file, line]) => file + ".mjs:" + line);
  console.error("FAIL", stage, lines.join(", "));
  process.exitCode = 1;
} finally {
  await browser.close();
}
