import { test } from "node:test";
import assert from "node:assert/strict";
import {
  loadPermissionDirectory, matchesPermission, permissionDescription, permissionList, permissionMeta,
  inModule, permissionCategories, permissionModules, permissionPage, permissionPageSize
} from "../src/api/permissionDirectory.ts";
import { creationRule } from "../src/api/warehouseScope.ts";

const modules = [
  ["用户管理", "user", ["create", "update", "disable", "restore", "reset-password", "role:manage"]],
  ["角色管理", "role", ["create", "update", "enable", "disable", "permission:manage"]],
  ["权限管理", "permission", ["status:manage", "policy:manage"]],
  ["组织管理", "organization", ["manage"]],
  ["商品管理", "product", ["create", "update", "status"]],
  ["仓库管理", "warehouse", ["create", "update", "status", "scope:manage"]]
];
const codes = modules.flatMap(([, prefix, actions]) => [...(prefix === "user" ? ["directory:read"] : []), "read", ...actions].map(action => prefix + ":" + action));
function sample(count) {
  return Array.from({ length: count }, (_, index) => ({
    id: String(9007199254740993n + BigInt(index)), code: codes[index] ?? "new:" + index,
    name: codes[index] === "warehouse:update" ? "修改仓库" : "操作" + index, description: "原说明",
    enabled: true, delegable: true, sensitive: false, statusMutable: false,
    delegationMutable: true, protectionMutable: true
  }));
}

test("二级分类只决定浏览范围，编码和模块筛选取交集，未知项保留", () => {
  const rows = sample(29);
  assert.deepEqual(permissionCategories.flatMap(group => group.modules), permissionModules.slice(0, -1));
  const find = (module, keyword = "") => rows.filter(row => matchesPermission(row, keyword, module));
  assert.equal(find("组织与权限").length, 19);
  assert.equal(find("基础资料").length, 9);
  assert.equal(find("基础资料", " WAREHOUSE: ").length, 5);
  assert.equal(find("组织与权限", "修改仓库").length, 0);
  assert.deepEqual(find("其他权限"), [rows.at(-1)]);
  assert.equal(inModule("其他权限", "基础资料"), false);
  assert.equal(find("").length, 29);
});

test("先过滤后分页，拆分模块不丢行、提示或顺序，缩小结果时页码有效", () => {
  const rows = sample(28);
  const groups = [
    { module: "前置", items: rows.slice(0, 19) },
    { module: "商品管理", items: rows.slice(19, 23), query: { code: "product:read" } },
    { module: "仓库管理", items: rows.slice(23) }
  ];
  const first = permissionPage(groups, 1, 20);
  const last = permissionPage(groups, 2, 20);
  assert.equal(first.total, 28);
  assert.deepEqual(first.groups.map(group => group.items.length), [19, 1]);
  assert.deepEqual(last.groups.map(group => group.items.length), [3, 5]);
  assert.equal(last.groups[0].query.code, "product:read");
  assert.deepEqual([...first.groups, ...last.groups].flatMap(group => group.items), rows);
  assert.deepEqual(permissionPage(groups, 7, 20), last);
  assert.equal(permissionPage(groups.slice(1), 2, 20).number, 1);
  assert.deepEqual(permissionPage([], 2, 10), { groups: [], total: 0, number: 1 });
  for (const size of [10, 20, 50, 100]) {
    const pages = Array.from({ length: Math.ceil(rows.length / size) }, (_, index) => permissionPage(groups, index + 1, size));
    assert.deepEqual(pages.flatMap(page => page.groups.flatMap(group => group.items)), rows);
  }
});

// 受控响应只用于验证分页协议、规模边界及故障保护，不代表服务端会提供额外权限。
function fixture(rows, adjust = () => {}) {
  const controller = new AbortController();
  const calls = [];
  async function read(path, signal, afterSave) {
    const url = new URL(path, "https://example.invalid");
    assert.equal(url.pathname, "/admin/permissions");
    assert.equal(signal, controller.signal);
    const number = Number(url.searchParams.get("pageNumber"));
    const size = Number(url.searchParams.get("pageSize"));
    assert.equal(size, 20);
    calls.push([number, afterSave]);
    const response = { request: { pageNumber: number, pageSize: size }, totalItems: rows.length,
      items: rows.slice((number - 1) * size, number * size) };
    adjust(response, number);
    return response;
  }
  return { calls, controller, load: (number, afterSave) => loadPermissionDirectory(read, controller.signal, number, afterSave) };
}

test("六模块 28 项顺序稳定，分类仅作展示，未知权限不覆盖服务端说明或分配策略", () => {
  assert.deepEqual(permissionModules, [...modules.map(([name]) => name), "其他权限"]);
  const kinds = [];
  for (const [module, prefix] of modules) {
    const entries = codes.filter(code => code.startsWith(prefix + ":")).map(permissionMeta);
    assert.ok(entries.every(meta => meta.module === module));
    assert.equal(entries[0].kind, "进入与查询");
    kinds.push(...entries.map(meta => meta.kind));
  }
  assert.deepEqual(codes.map(code => permissionMeta(code).order), codes.map((_, index) => index));
  assert.deepEqual(["进入与查询", "业务操作", "系统管理"].map(kind => kinds.filter(item => item === kind).length), [7, 11, 10]);
  const row = { ...sample(1)[0], code: "warehouse:new" };
  assert.equal(permissionMeta(row.code).module, "其他权限");
  assert.equal(permissionMeta("constructor").kind, "未分类");
  assert.equal(permissionDescription(row), "原说明");
  assert.equal(permissionDescription({ ...row, code: "warehouse:create" }), creationRule);
  assert.match(permissionDescription({ ...row, code: "warehouse:update" }), /维护范围/);
  assert.equal(permissionDescription({ ...row, code: "product:update", description: null }), "");
});

test("完整获准关系保留大 ID、受保护与停用绑定，拒绝重复、无效字段和不完整策略", () => {
  const rows = sample(27);
  Object.assign(rows.at(-1), { delegable: false, sensitive: true, delegationMutable: false });
  rows.at(-3).enabled = false;
  assert.deepEqual(permissionList(rows), rows);
  assert.deepEqual(permissionList([]), []);
  for (const edit of [{ id: 3 }, { id: "9223372036854775808" }, { id: rows[0].id },
    { code: rows[0].code }, { code: " " }, { name: "" }, { sensitive: null }, { enabled: 1 }]) {
    assert.throws(() => permissionList([rows[0], { ...rows[1], ...edit }]));
  }
  assert.throws(() => permissionList(null));
});

test("一次读取两页，按名称、模块或不区分大小写编码搜索第二页，不重复请求", async () => {
  const source = sample(28);
  const api = fixture(source);
  const result = await api.load(1, true);
  assert.deepEqual(result, { number: 1, total: 28, rows: source, complete: true });
  const find = (term, module = "") => result.rows.filter(row => matchesPermission(row, term, module)).map(row => row.code);
  assert.deepEqual(find("  WaReHouSe:UPdate "), ["warehouse:update"]);
  assert.deepEqual(find("修改仓库"), ["warehouse:update"]);
  assert.deepEqual(find("仓库管理"), codes.slice(-5));
  assert.deepEqual(find("修改仓库", "商品管理"), []);
  assert.deepEqual(find("", "仓库管理"), codes.slice(-5));
  assert.deepEqual(api.calls, [[1, true], [2, true]]);
});

test("总数 0、20、100 完整加载，101 项仅按需浏览指定页，保留合法分页候选", async () => {
  assert.equal(permissionPageSize, 20);
  for (const count of [0, 20, 100]) {
    const source = sample(count);
    const api = fixture(source);
    assert.deepEqual(await api.load(), { number: 1, total: count, rows: source, complete: true });
    assert.equal(api.calls.length, count === 100 ? 5 : 1);
  }
  const source = sample(101);
  const api = fixture(source);
  for (const number of [1, 6]) {
    assert.deepEqual(await api.load(number), { number, total: 101, complete: false,
      rows: source.slice((number - 1) * 20, number * 20) });
  }
  assert.deepEqual(api.calls, [[1, false], [6, false]]);
  await assert.rejects(api.load(7));
});

test("拒绝跨页漏项、重复身份、错误页码、数据总数变化、解码失败，不返回部分目录", async () => {
  const rows = sample(27);
  for (const corrupt of [
    data => { delete data.request; }, data => { data.request.pageNumber = 1; },
    data => { data.request.pageSize = 7; }, data => { data.items.pop(); },
    data => { data.totalItems += 1; data.items.push(sample(28).at(-1)); },
    data => { data.items[0] = { ...rows.at(-7), id: rows[0].id }; },
    data => { data.items[0] = { ...rows.at(-7), code: rows[0].code }; },
    data => { data.items[0] = { ...rows.at(-7), statusMutable: undefined }; },
    () => { throw new Error("读取失败"); }
  ]) {
    const api = fixture(rows, (data, number) => { if (number === 2) corrupt(data); });
    await assert.rejects(api.load());
    assert.equal(api.calls.length, 2);
  }
  await assert.rejects(fixture(rows, data => { data.items.pop(); }).load());
  const overflow = sample(101);
  overflow[1] = overflow[0];
  await assert.rejects(fixture(overflow).load());
});

test("身份切换或页面关闭后，即使读取返回也不发下一次请求、不接纳迟到结果", async () => {
  for (const count of [20, 27, 28]) {
    const api = fixture(sample(count), () => api.controller.abort());
    await assert.rejects(api.load(), { name: "AbortError" });
    await assert.rejects(api.load(), { name: "AbortError" });
    assert.equal(api.calls.length, 1);
  }
});
