import { test } from "node:test";
import assert from "node:assert/strict";
import { parseAccess, routeAllowed } from "../src/api/access.ts";
import { product, warehouse, organizationTree, parentChoices, choice, warehouseOrganizations,
  organizationOptions, findOrganization, matchesOrganization, searchOrganizations } from "../src/api/catalog.ts";
import { scopeChange, scopeImpact, warehouseScope, selectionLimit, sameRanges, rangeDifference, creationMessage } from "../src/api/warehouseScope.ts";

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
  assert.equal(parseAccess({ permissions: ["warehouse:create"], menus, canCreateWarehouse: true }).canCreateWarehouse, false);
  assert.equal(parseAccess({ permissions: ["warehouse:read", "warehouse:create"], menus }).warehouseCreationKnown, false);
  const current = { permissions: ["warehouse:read", "warehouse:create"], menus };
  for (const value of [undefined, false, "true", 1, true]) {
    assert.equal(parseAccess({ ...current, canCreateWarehouse: value }).canCreateWarehouse, value === true);
  }
});

test("资料保留字符串 ID 和可空字段，不接受缺失的版本、单位或组织", () => {
  assert.equal(product({ ...row, unit: "台" }).unit, "台");
  assert.throws(() => product(row));
  const view = { ...row, canEdit: false, canToggle: true, address: null, organizationName: "物流部", organizationId: "9007199254740995" };
  assert.deepEqual(warehouse(view), view);
  for (const change of [{ canEdit: undefined }, { canToggle: 0 }, { version: 0 }, { version: null }, { version: 2 ** 53 }, { organizationId: 7 }, { id: 9 }, { organizationName: null }]) {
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

test("过滤后的上级选择树不能通过展开或搜索找回被移动子树及失效分支", () => {
  const org = (id, parentId, enabled = true) => ({ ...row, id, parentId, enabled, sortOrder: 0 });
  const tree = organizationTree([org("1", null), org("2", "1"), org("3", "2"), org("4", "1", false),
    org("5", "4"), org("6", "1")]);
  const options = organizationOptions(parentChoices(tree, "2").filter(node => node.effective));
  assert.deepEqual(options[0].children.map(child => child.id), ["6"]);
  assert.deepEqual(searchOrganizations(options, row.name).map(node => node.id), ["1", "6"]);
  for (const id of ["2", "3", "4", "5"]) assert.equal(findOrganization(options, id), undefined);
  assert.equal(findOrganization(options, "1").id, "1");
});

test("组织搜索平铺所有同名项，名称和编码排在路径命中之前，清空恢复原树", () => {
  const north = { id: "1", code: "north", name: "华北分部", parentId: null };
  const east = { id: "2", code: "east", name: "华东分部", parentId: null };
  const tree = organizationOptions([north, east,
    { id: "3", code: "north-delivery", name: "配送部", parentId: north.id },
    { id: "4", code: "team", name: "一组", parentId: "3" },
    { id: "9007199254740993", code: "east-delivery", name: "配送部", parentId: east.id }
  ]);
  const matches = searchOrganizations(tree, " 配送部 ");
  assert.deepEqual(matches.map(node => node.id), ["3", "9007199254740993", "4"]);
  assert.deepEqual(matches.map(node => node.path), ["华北分部 / 配送部", "华东分部 / 配送部", "华北分部 / 配送部 / 一组"]);
  assert.ok(matches.every(node => !node.children.length));
  assert.deepEqual(searchOrganizations(tree, "EAST-delivery").map(node => node.id), ["9007199254740993"]);
  assert.deepEqual(searchOrganizations(tree, "华东分部/配送部").map(node => node.code), ["east-delivery"]);
  assert.deepEqual(searchOrganizations(tree, "没有匹配"), []);
  assert.equal(searchOrganizations(tree, "   "), tree);
  assert.equal(tree[0].children[0].children[0].id, "4");
});

test("仓库候选保持大 ID、同名同路径不同编码，原三字段解码忽略新字段，反向缺字段须报错", () => {
  const root = { id: "9007199254740993", code: "HQ", name: "公司总部", parentId: null };
  const branch = { id: "2", code: "East", name: "华东区域", parentId: root.id };
  const depot = { id: "9223372036854775807", code: "DC1", name: "仓储部", parentId: branch.id };
  const other = { ...depot, id: "4", code: "DC2" };
  assert.deepEqual(choice(depot), { id: depot.id, code: "DC1", name: "仓储部" });
  const tree = warehouseOrganizations([root, branch, depot, other]);
  assert.deepEqual(searchOrganizations(tree, "仓储部").map(node => node.code), ["DC1", "DC2"]);
  const selected = findOrganization(tree, depot.id);
  assert.equal(selected.path, "公司总部 / 华东区域 / 仓储部");
  assert.equal(selected.label, "仓储部 · DC1");
  assert.equal(findOrganization(tree, other.id).label, "仓储部 · DC2");
  assert.equal(tree[0].children[0].parentId, root.id);
  for (const keyword of ["  仓储部 ", "dc1", "公司总部/华东区域", "华东区域 / 仓储部", ""]) {
    assert.ok(matchesOrganization(keyword, selected.label, selected.path));
  }
  assert.ok(!matchesOrganization("DC2", selected.label, selected.path));
  assert.deepEqual(warehouseOrganizations([]), []);
  for (const invalid of [[choice(root)], [root, root], [branch], [{ ...root, parentId: root.id }],
    [{ ...root, parentId: branch.id }, branch], [{ ...root, id: "9223372036854775808" }],
    [{ ...root, id: 1 }], [root, { ...branch, parentId: 1 }], [root, { ...branch, parentId: "" }]]) {
    assert.throws(() => warehouseOrganizations(invalid), /版本/);
  }
});

test("选择树保留全部 64 层或 4096 个节点，超限整批拒绝", () => {
  const nodes = Array.from({ length: 4097 }, (_, index) => ({
    id: String(index + 1), code: "N" + index, name: "部门" + index, parentId: null
  }));
  const wide = warehouseOrganizations(nodes.slice(0, 4096));
  assert.equal(wide.length, 4096);
  assert.equal(searchOrganizations(wide, "部门").length, 4096);
  assert.throws(() => warehouseOrganizations(nodes));
  const chain = nodes.slice(0, 65).map((node, index) => ({ ...node, parentId: index ? String(index) : null }));
  const tree = warehouseOrganizations(chain.slice(0, 64));
  assert.equal(findOrganization(tree, "64").path.split(" / ").length, 64);
  assert.equal(searchOrganizations(tree, "部门63")[0].id, "64");
  assert.throws(() => warehouseOrganizations(chain));
});

const none = { mode: "NONE", warehouseIds: [] };
const all = { mode: "ALL", warehouseIds: [] };
const specified = (...ids) => ({ mode: "SPECIFIED", warehouseIds: ids });
const range = specified(row.id);

test("两套范围必须同时提供，六种合法组合均完整保留；全选也不升级为全部仓库", () => {
  for (const [read, write] of [[none, none], [range, none], [range, range], [all, none], [all, range], [all, all]]) {
    const data = { read, write, version: "9007199254740994", warehouses: read === range || write === range ? [row] : [] };
    const parsed = warehouseScope(data);
    assert.equal(parsed.warehouses.length, data.warehouses.length);
    assert.deepEqual(scopeChange(parsed), { read, write, version: data.version });
  }
  const max = Array.from({ length: selectionLimit }, (_, i) => String(i + 1));
  const draft = { read: specified(...max), write: specified(...max), version: "0" };
  assert.deepEqual(scopeChange(draft), draft);
  const snapshot = scopeChange(draft);
  draft.read.warehouseIds.pop();
  assert.equal(snapshot.read.warehouseIds.length, selectionLimit);
  assert.throws(() => scopeChange(draft));
  assert.throws(() => scopeChange({ ...draft, read: specified(...max, row.id) }));
  for (const invalid of [specified(), specified("1", "1"), specified(1), specified("0"), specified("01"),
      specified("9223372036854775808"), { ...range, mode: "NONE" }, { ...range, mode: "ALL" }, { ...none, mode: "NEW" }]) {
    assert.throws(() => scopeChange({ read: all, write: invalid, version: "1" }));
    assert.throws(() => scopeChange({ read: invalid, write: none, version: "1" }));
  }
});

test("范围响应区分初始和已撤销，拒绝旧协议、越界、缺项、重复及截断的仓库明细", () => {
  const initial = { read: none, write: none, version: "0", warehouses: [] };
  assert.deepEqual(warehouseScope(initial), initial);
  assert.equal(warehouseScope({ ...initial, version: "3" }).version, "3");
  const saved = { read: range, write: range, version: "1", warehouses: [row] };
  assert.equal(warehouseScope(saved).warehouses[0].id, row.id);
  assert.throws(() => warehouseScope({ ...none, version: 1, warehouses: [] }));
  for (const change of [{ read: undefined }, { write: undefined }, { version: 2 ** 53 }, { version: "0" }, { version: "01" },
      { version: "9223372036854775808" }, { read: none }, { write: all }, { write: specified("2") },
      { read: specified("2", row.id), warehouses: [row, row] }, { warehouses: [] }]) {
    assert.throws(() => warehouseScope({ ...saved, ...change }));
  }
  assert.throws(() => warehouseScope({ ...initial, write: all }));
});

test("100 个指定仓库只改 1 个，准确区分增减、重排以及未来覆盖变化", () => {
  const ids = Array.from({ length: selectionLimit }, (_, i) => String(i + 1));
  const read = specified(...ids);
  const write = specified("1", "2");
  const diff = rangeDifference(read, specified(...ids.slice(1), "101"));
  assert.deepEqual(diff.added, ["101"]);
  assert.deepEqual(diff.removed, ["1"]);
  assert.ok(sameRanges({ read, write }, { read: specified(...ids.reverse()), write: specified("2", "1") }));
  assert.equal(sameRanges({ read, write }, { read, write: specified("2") }), false);
  assert.deepEqual(rangeDifference(read, all), { changed: true, added: [], removed: [], allAdded: true, allRemoved: false });
  assert.deepEqual(rangeDifference(all, read), { changed: true, added: [], removed: [], allAdded: false, allRemoved: true });
});

test("新增仓库资格按预览区分获得、失去、两种未变及未知，缺少关键风险字段不得提交", () => {
  const impact = { changed: true, requiresCheck: true, sensitive: ["warehouse:update"], fingerprint: "f".repeat(64),
    creationBefore: false, creationAfter: true };
  assert.deepEqual(scopeImpact(impact), impact);
  const notice = (creationBefore, creationAfter) => creationMessage({ ...impact, creationBefore, creationAfter }, "王五");
  const gain = notice(false, true);
  assert.equal(gain.title, "保存后，王五将获得新增仓库资格。");
  assert.match(gain.detail, /查询和新增权限.*全部仓库.*核对其角色.*仍须选择有效组织/);
  const loss = notice(true, false);
  assert.equal(loss.title, "保存后，王五将失去新增仓库资格。");
  assert.match(loss.detail, /不再覆盖全部仓库.*交接/);
  assert.match(notice(true, true).title, /仍具备新增仓库资格.*有效组织/);
  assert.match(notice(false, false).title, /仍不具备新增仓库资格/);
  for (const [before, after] of [[null, true], [false, null], [null, null]]) {
    assert.match(notice(before, after).title, /暂时无法核实新增仓库资格的变化/);
    assert.match(notice(before, after).detail, /有权.*管理员确认/);
  }
  for (const change of [{ requiresCheck: null }, { sensitive: [1] }, { changed: "false" }, { fingerprint: null },
      { creationBefore: undefined }, { creationAfter: "false" }]) {
    assert.throws(() => scopeImpact({ ...impact, ...change }));
  }
});
