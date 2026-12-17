import { test } from "node:test";
import assert from "node:assert/strict";
import { readReceipt } from "../src/api/receipts.ts";
import { navigation, parseAccess, routeAllowed, readData } from "../src/api/access.ts";
import { user, page, role, permission, grantImpact } from "../src/api/administration.ts";
import { catalogText } from "../src/api/input.ts";

const node = (route, order = 10, children = []) => ({ route, title: route, order, children });

test("UX18 工作台仅展示过滤后的业务入口，无空系统分组，原受控菜单与资格不变", () => {
  const menus = [node("PersonalCenter", 30), node("Overview"), node("SystemManagement", 20, [
    node("UserManagement", 5), node("WarehouseManagement", 30), node("ProductManagement", 20), node("ExtraModule")
  ])];
  assert.deepEqual(navigation(null).map(m => m.route), ["Overview"]);
  for (const [permissions, expected] of [
    [[], []], [["warehouse:create"], []], [["warehouse:read"], ["WarehouseManagement"]],
    [["product:read", "warehouse:read", "user:directory:read"], ["ProductManagement", "WarehouseManagement", "SystemManagement"]]
  ]) {
    const context = parseAccess({ permissions, menus });
    const source = structuredClone(context);
    const visible = navigation(context);
    assert.equal(visible[0].title, "工作台");
    assert.deepEqual(visible.map(m => m.route), ["Overview", ...expected, "PersonalCenter"]);
    assert.deepEqual(visible.flatMap(m => m.children.map(c => c.route)), permissions.includes("user:directory:read") ? ["UserManagement"] : []);
    assert.deepEqual(context, source);
    assert.equal(routeAllowed(context, "WarehouseManagement"), expected.includes("WarehouseManagement"));
    assert.equal(routeAllowed(context, "UserManagement"), expected.includes("SystemManagement"));
  }
  assert.deepEqual(navigation(parseAccess({ permissions: ["user:read"], menus: [] })), []);
});

test("角色搜索按码点校验普通文本，编码片段、特殊字符和长角色 ID 原样保留", () => {
  const term = input => catalogText(input, "角色检索关键词", 120, true);
  assert.equal(term("\u3000  "), "");
  assert.equal(term("  _Night!%  "), "_Night!%");
  assert.equal(term("📦".repeat(120)), "📦".repeat(120));
  assert.throws(() => term("📦".repeat(121)), /120/);
  assert.throws(() => term("\ud800"), /无效编码/);
  const hit = { id: "9007199254740993", name: "夜班", code: "night_sort", description: null,
    enabled: false, protectedRole: false };
  const response = { totalItems: 21, items: [hit] };
  assert.deepEqual(page(response, role), response);
});

test("角色检索的重复参数提示仅用于匹配的查询入口，不把跨接口错误当作可信校验", () => {
  const body = { code: "CORE_INVALID_ARGUMENT", message: "角色检索关键词只能指定一次", data: null };
  const path = "/admin/roles?keyword=a&keyword=b";
  assert.throws(() => readData(400, body, path),
    error => error.stage === "rejected" && error.message.includes(body.message));
  for (const other of ["/admin/roles/1", "/admin/users", "/admin/products"]) {
    assert.throws(() => readData(400, body, other),
      error => error.stage === "read" && !error.message.includes(body.message));
  }
  assert.throws(() => readReceipt("post", "/admin/roles", {}, 400, body),
    error => error.stage === "unknown" && !error.message.includes(body.message));
});

test("菜单和直达路由同时受本地白名单、服务端目录和最新动作权限约束", () => {
  const value = { permissions: ["user:read"], menus: [
    node("SystemManagement", 20, [node("UserManagement"), node("RoleManagement"), node("https://example.invalid/page"), node("__proto__")]),
    node("Overview")
  ] };
  const context = parseAccess(value);
  assert.deepEqual(context.menus.map(item => item.route), ["Overview", "SystemManagement"]);
  assert.deepEqual(context.menus[1].children.map(item => item.route), ["UserManagement"]);
  assert.equal(routeAllowed(context, "UserManagement"), true);
  assert.equal(routeAllowed(context, "RoleManagement"), false);
  assert.equal(routeAllowed(parseAccess({ permissions: [], menus: value.menus }), "UserManagement"), false);
  assert.equal(routeAllowed(parseAccess({ permissions: value.permissions, menus: [] }), "UserManagement"), false);
  assert.equal(routeAllowed(null, "PersonalCenter"), true);
  assert.throws(() => parseAccess({ permissions: null, menus: [] }));
});

test("分页保留字符串 ID、可空保护标识和目录委派状态，非法响应不得被作为空列表", () => {
  const first = { id: "9007199254740993", username: "demo", status: "NORMAL", protectedAccount: null, actions: [],
    profile: { nickname: "测试", phone: null, email: null, avatar: null } };
  assert.equal(page({ totalItems: 1, items: [first] }, user).items[0].id, first.id);
  assert.throws(() => user({ ...first, id: 2 }));
  assert.throws(() => user({ ...first, actions: [true] }));
  const item = { id: "2", code: "user:read", name: "读", description: null, enabled: true,
    delegable: true, sensitive: false, statusMutable: false, delegationMutable: true, protectionMutable: true };
  assert.equal(permission(item).protectionMutable, true);
  assert.throws(() => permission({ ...item, sensitive: null }));
  assert.throws(() => page({ totalItems: 0 }, role));
  assert.throws(() => permission({ id: "1", code: "user:read", name: "读", description: null, enabled: true }));
});

test("业务拒绝、HTTP 故障与成功结果可区分，代理原文不进入错误消息", () => {
  assert.equal(readReceipt("put", "/account/password", {}, 204, undefined), null);
  assert.equal(readData(200, { code: "0", message: "success", data: false }, "/admin/roles"), false);
  assert.throws(() => readData(403, { code: "PERMISSION_ACCESS_DENIED", message: "权限操作未获授权", data: null }, "/admin/roles"),
    error => error.code === "PERMISSION_ACCESS_DENIED" && error.message.includes("未获授权") && !error.message.includes(error.code));
  assert.throws(() => readData(503, "proxy-private", "/admin/users"), e => !e.message.includes("proxy-private"));
  const rejected = { code: "USER_PASSWORD_TOO_SHORT", message: "新密码长度不能少于15个字符", data: null };
  assert.throws(() => readData(400, rejected, "/account/password"), /新密码长度不能少于15个字符/);
  assert.throws(() => readData(200, rejected, "/account/password"), e => !e.message.includes(rejected.message));
});

test("批量风险预览拒绝不完整或矛盾的影响范围", () => {
  const view = { label: "人事", sensitive: ["user:update"], descriptions: ["修改用户资料"], accounts: 3, effective: 2,
    kind: "TEXT", fingerprint: "a".repeat(64), warehouseImpact: null };
  assert.deepEqual(grantImpact(view), view);
  assert.equal(grantImpact({ ...view, warehouseImpact: "核对集中建档条件" }).warehouseImpact, "核对集中建档条件");
  assert.throws(() => grantImpact({ ...view, warehouseImpact: false }));
  for (const change of [{ kind: "UNKNOWN" }, { accounts: 1 }, { effective: -1 }, { fingerprint: null }, { sensitive: [] }]) {
    assert.throws(() => grantImpact({ ...view, ...change }));
  }
});
