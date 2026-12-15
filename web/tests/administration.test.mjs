import { test } from "node:test";
import assert from "node:assert/strict";
import { readReceipt } from "../src/api/receipts.ts";
import { parseAccess, routeAllowed, readData } from "../src/api/access.ts";
import { user, page, role, permission, grantImpact } from "../src/api/administration.ts";

const node = (route, order = 10, children = []) => ({ route, title: route, order, children });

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
