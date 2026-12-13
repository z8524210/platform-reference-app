import { test } from "node:test";
import assert from "node:assert/strict";
import { parseAccess, routeAllowed } from "../src/api/access.ts";
import { product, warehouse, organizationTree, parentChoices } from "../src/api/catalog.ts";
import { scopeChange, scopeImpact, warehouseScope, selectionLimit } from "../src/api/warehouseScope.ts";

const node = (route, children = []) => ({ route, title: route, order: 1, children });
const row = { id: "9007199254740993", name: "主仓", code: "west", description: null, version: 1, enabled: true };

test("商品、仓库、组织入口按各自的查询权限显示，创建仓库另需服务端确认全仓资格", () => {
  const pages = ["ProductManagement", "WarehouseManagement", "OrganizationManagement"];
  const menus = [node("SystemManagement", pages.map(name => node(name)))];
  for (const [index, area] of ["product", "warehouse", "organization"].entries()) {
    const access = parseAccess({ permissions: [area + ":read"], menus, canCreateWarehouse: true });
    assert.deepEqual(access.menus[0].children.map(child => child.route), [pages[index]]);
    assert.equal(access.canCreateWarehouse, false);
    for (const page of pages) assert.equal(routeAllowed(access, page), page === pages[index]);
  }
  const current = { permissions: ["warehouse:read", "warehouse:create"], menus };
  for (const value of [undefined, false, "true", 1, true]) {
    assert.equal(parseAccess({ ...current, canCreateWarehouse: value }).canCreateWarehouse, value === true);
  }
});

test("资料保留字符串 ID 和可空字段，不接受缺失的版本、单位或组织", () => {
  assert.equal(product({ ...row, unit: "台" }).unit, "台");
  assert.throws(() => product(row));
  const view = { ...row, address: null, organizationName: "物流部", organizationId: "9007199254740995" };
  assert.deepEqual(warehouse(view), view);
  for (const change of [{ version: 0 }, { version: null }, { version: 2 ** 53 }, { organizationId: 7 }, { id: 9 }, { organizationName: null }]) {
    assert.throws(() => warehouse({ ...view, ...change }));
  }
});

test("组织树识别多根和停用祖先，移动时禁止选择本节点或其下级，破损树不能当作空结果", () => {
  const org = (id, parentId, enabled = true) => ({ ...row, id, parentId, enabled, sortOrder: 0 });
  const tree = organizationTree([org("1", null, false), org("2", null), org("3", "1"), org("4", "3")]);
  assert.equal(tree.length, 2);
  assert.equal(tree[0].children[0].children[0].effective, false);
  assert.equal(tree[1].effective, true);
  assert.deepEqual(parentChoices(tree, "3").map(n => n.id), ["1", "2"]);
  assert.throws(() => organizationTree([org("1", null), org("1", null)]));
  assert.throws(() => organizationTree([org("1", "2")]));
  assert.throws(() => organizationTree([org("1", "2"), org("2", "1")]));
});

test("指定范围不会因全选而升级，切换为全部或撤销不携带残留明细", () => {
  const choices = Array.from({ length: selectionLimit }, (_, i) => ({ ...row, id: String(i + 1) }));
  const change = scopeChange("SPECIFIED", choices, 4);
  assert.equal(change.mode, "SPECIFIED");
  assert.equal(change.warehouseIds.length, selectionLimit);
  assert.deepEqual(scopeChange("ALL", choices, 4), { mode: "ALL", warehouseIds: [], version: 4 });
  assert.deepEqual(scopeChange("NONE", choices, 4), { mode: "NONE", warehouseIds: [], version: 4 });
  assert.throws(() => scopeChange("SPECIFIED", [], 4));
  assert.throws(() => scopeChange("SPECIFIED", [...choices, row], 4));
  assert.throws(() => scopeChange("SPECIFIED", [row, row], 4));
});

test("范围响应区分初始和已撤销，无效明细和不完整风险预览不得用于提交", () => {
  const initial = { mode: "NONE", version: 0, warehouseIds: [], warehouses: [] };
  assert.deepEqual(warehouseScope(initial), initial);
  assert.equal(warehouseScope({ ...initial, version: 3 }).version, 3);
  const saved = { mode: "SPECIFIED", version: 1, warehouseIds: [row.id], warehouses: [row] };
  assert.equal(warehouseScope(saved).warehouses[0].id, row.id);
  for (const change of [{ mode: "ALL" }, { mode: "NONE" }, { mode: "NEW" }, { warehouseIds: ["2"] }, { warehouses: [] }]) {
    assert.throws(() => warehouseScope({ ...saved, ...change }));
  }
  const impact = { changed: true, requiresCheck: true, sensitive: ["warehouse:update"], fingerprint: "f".repeat(64) };
  assert.deepEqual(scopeImpact(impact), impact);
  for (const change of [{ requiresCheck: null }, { sensitive: [1] }, { changed: "false" }, { fingerprint: null }]) {
    assert.throws(() => scopeImpact({ ...impact, ...change }));
  }
});
