import { test } from "node:test";
import assert from "node:assert/strict";
import { directoryConflict, filterBindings, queryRemoval, relatedQuery } from "../src/api/rolePermissions.ts";

const make = (code, index, overrides = {}) => ({
  id: String(9007199254740992n + BigInt(index)), code, name: code, description: null, enabled: true,
  sensitive: false, delegable: true, statusMutable: false, protectionMutable: false, delegationMutable: false,
  ...overrides
});
const read = make("warehouse:read", 0);
const write = make("warehouse:update", 1, { sensitive: true });
const product = make("product:update", 2, { enabled: false });
const locked = make("role:create", 3, { delegable: false });
const other = make("future:read", 4);
const stock = [read, write];
const bindings = [...stock, product];
const directory = { complete: true, rows: [...bindings, locked, other] };
const codes = result => result.groups.flatMap(group => group.items.map(item => item.code));

test("A02 筛选外误配与角色全部关系独立，解除后恢复模块、关键词和原视图", () => {
  const current = rows => filterBindings(rows, directory, "仅已配置", "仓库管理", " WAREHOUSE: ");
  const result = current(bindings);
  assert.deepEqual([result.configured.size, result.shown, result.hidden, result.outside], [3, 2, 1, "商品管理"]);
  assert.deepEqual(codes(result), ["warehouse:read", "warehouse:update"]);
  assert.deepEqual(codes(filterBindings(bindings, undefined, "仅已配置", "", "")),
    ["product:update", "warehouse:read", "warehouse:update"]);
  assert.equal(current(stock).hidden, 0);
  assert.equal(current(stock).configured.size, 2);
  assert.equal(current(stock).shown, 2);
});

test("A03 绑定停用及受限项始终保留，未知分组使用实际策略，只有可添加项默认出现", () => {
  const view = (bound, mode, keyword = "") => filterBindings(bound, directory, mode, "", keyword);
  assert.deepEqual(codes(view([locked, product], "已配置及可添加")),
    ["role:create", "product:update", "warehouse:read", "warehouse:update", "future:read"]);
  const noHit = view([], "已配置及可添加", "product");
  assert.equal(noHit.restrictedMatches, 1);
  assert.equal(codes(noHit).length, 0);
  assert.equal(codes(view([], "全部获准目录")).length, 5);
});

test("A01/A04 合并不丢失其他页的绑定，身份或策略冲突不可按候选办理", () => {
  const partial = { complete: false, rows: [read, other] };
  assert.equal(directoryConflict(bindings, partial), false);
  assert.equal(directoryConflict(bindings, { ...partial, complete: true }), true);
  assert.deepEqual(codes(filterBindings(bindings, partial, "已配置及可添加", "", "")),
    ["product:update", "warehouse:read", "warehouse:update", "future:read"]);
  for (const change of [{ id: "15" }, { code: "another:read" }, { enabled: false }, { sensitive: true }, { delegable: false }]) {
    assert.equal(directoryConflict(bindings, { ...partial, rows: [{ ...read, ...change }] }), true);
  }
  assert.equal(directoryConflict(bindings, directory), false);
});

test("关联条件仅提示适用业务动作，不自动改变绑定或推断员工全部资格", () => {
  assert.equal(relatedQuery(locked), undefined);
  assert.equal(relatedQuery(other), undefined);
  assert.equal(relatedQuery(product).code, "product:read");
  assert.equal(relatedQuery(make("user:reset-password", 8)).code, "user:directory:read");
  assert.match(relatedQuery(write).hint, /其他角色.*维护范围/);
  assert.match(relatedQuery(make("warehouse:create", 9)).hint, /全部仓库查看/);
  assert.match(queryRemoval(read, bindings), /warehouse:update.*其他角色/);
  assert.equal(queryRemoval(read, [read, product]), "");
  assert.equal(bindings.length, 3);
});

test("未添加的候选不提示缺少查询。同模块已添加的动作共用一次提示，按全部绑定核对查询", () => {
  const create = make("warehouse:create", 10);
  const source = { complete: true, rows: [...stock, create] };
  const group = (bound, keyword = "") =>
    filterBindings(bound, source, "已配置及可添加", "仓库管理", keyword).groups[0];
  assert.equal(group([]).query, undefined);
  assert.equal(group([read, write], "update").query, undefined);
  const query = group([write, create]).query;
  assert.equal(query.code, "warehouse:read");
  assert.match(query.hint, /其他角色.*全部仓库查看范围.*维护范围/);
  assert.equal(group([create, write], "update").query.hint.includes("新增"), false);
});

test("定位查询权限按完整编码匹配，不把相似动作或同名说明列为目标", () => {
  const similar = make("warehouse:read-other", 11);
  const source = { complete: true, rows: [read, similar, write] };
  const locate = bound => filterBindings(bound, source, "全部获准目录", "", "", read.code);
  assert.deepEqual(codes(locate([write])), [read.code]);
  assert.deepEqual(codes(locate([read, similar, write])), [read.code]);
});

test("F024 按筛选外的完整配置说明解除后保留的目录和密码重置，区分角色及功能停用", () => {
  const full = make("user:read", 15, { name: "账户详情" });
  const summary = make("user:directory:read", 16, { name: "名单" });
  const reset = make("user:reset-password", 17, { name: "运维处理", enabled: false });
  const all = [full, summary, reset];
  const filtered = filterBindings(all, undefined, "仅已配置", "", "账户详情");
  assert.equal(filtered.hidden, 2);
  const notice = queryRemoval(full, all, false);
  assert.match(notice, /本角色已停用.*重新启用.*保留目录查询.*保留密码重置配置，该功能已停用/s);
  assert.doesNotMatch(notice, /仍须核对目标账户是否允许重置|已获得|已解除/);
  assert.doesNotMatch(queryRemoval(full, [full, { ...reset, code: "future:reset", name: "密码重置" }]), /密码重置/);
});
