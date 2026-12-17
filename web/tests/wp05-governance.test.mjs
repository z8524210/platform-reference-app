import { test } from "node:test";
import assert from "node:assert/strict";
import { parseAccess, routeAllowed } from "../src/api/access.ts";
import { accountNotice, unknownAccountImpact } from "../src/api/accountImpact.ts";
import { matchesPermission, permissionDescription, permissionMeta } from "../src/api/permissionDirectory.ts";
import { filterBindings, queryRemoval, relatedQuery } from "../src/api/rolePermissions.ts";

const directory = "user:directory:read", full = "user:read", update = "user:update";
const permission = code => ({ code, name: "客户保留名称", id: code, enabled: true });
const menus = [{ route: "UserManagement", title: "用户管理", order: 1, children: [] }];

test("WP05 菜单依赖服务端路由与任一真实读取权，不合成完整读取", () => {
  for (const permissions of [[], [update], [directory], [full], [full, directory]]) {
    const before = [...permissions];
    const context = parseAccess({ permissions, menus });
    assert.equal(routeAllowed(context, "UserManagement"), before.includes(directory) || before.includes(full));
    assert.deepEqual(context.permissions, before);
    assert.equal(routeAllowed(parseAccess({ permissions, menus: [] }), "UserManagement"), false);
  }
});

test("WP05 两种读取均可用保留名、标准含义、模块和编码定位", () => {
  for (const code of [directory, full]) {
    const row = permission(code);
    assert.equal(permissionMeta(code).kind, "进入与查询");
    for (const term of [row.name, code.toUpperCase(), "用户管理", code === directory ? "查询全局账户目录" : "查看全局账户完整资料"]) {
      assert.equal(matchesPermission(row, term, "组织与权限"), true);
    }
    assert.match(permissionDescription(row), code === directory ? /全局.*停用/ : /联系方式.*旧分页列表/);
    assert.equal(row.name, "客户保留名称");
  }
});

test("WP05 最小入口与编辑双权独立提示，考虑筛选外的已有读取", () => {
  const reset = "user:reset-password";
  for (const code of [reset, "user:create", "user:disable", "user:restore"]) {
    assert.equal(relatedQuery(permission(code)).code, directory);
    for (const entry of [directory, full]) assert.equal(relatedQuery(permission(code), new Set([entry])), undefined);
  }
  assert.equal(relatedQuery(permission("user:role:manage")), undefined);
  const hint = (codes, keyword = "") => filterBindings(codes.map(permission), undefined, "仅已配置", "", keyword).groups[0].query;
  assert.equal(hint([reset, update]).code, full);
  assert.equal(hint([directory, reset, update]).code, full);
  assert.equal(hint([full, update], update), undefined);
  assert.equal(hint([directory, reset], reset), undefined);
  const both = [directory, full].map(permission);
  assert.match(queryRemoval(both[0], both), /仍可进入.*其他角色/);
  assert.match(queryRemoval(both[1], both), /保留目录.*详情和编辑/);
  for (const row of both) assert.match(queryRemoval(row, [row]), /可能无法进入/);
});

const assignment = "/admin/users/9007199254740993/roles/8";
const target = { direction: "GRANT", subjectId: "9007199254740993", roleId: "8", permissionId: null,
  verified: true, codes: [full], protectionMayDecrease: false };
const notice = (overrides, path = assignment) => accountNotice({ accountImpact: { ...target, ...overrides } }, path);
test("WP05 来自本次配置的方向与目标须匹配，未知不能当成无影响", () => {
  assert.match(notice({}), /全局.*联系方式.*旧列表.*跨角色.*编辑/);
  assert.match(notice({ codes: [update] }), /仅有目录权不能编辑/);
  assert.match(notice({ codes: [directory] }), /停用及系统账户/);
  assert.equal(notice({ codes: [], verified: false }), unknownAccountImpact);
  assert.equal(notice({ codes: [] }), "");
  assert.throws(() => accountNotice({}, assignment));
  for (const bad of [{ subjectId: 9007199254740992 }, { subjectId: "9007199254740992" }, { roleId: "9" },
    { permissionId: "7" }, { direction: "RESTORE" }, { verified: false }, { codes: [full, full] }, { codes: ["other"] },
    { protectionMayDecrease: true }, { roleId: null }, { verified: "true" }]) assert.throws(() => notice(bad));
});

test("WP05 移除、停用与恢复分别核实，解除其他敏感配置也可能降低保护", () => {
  const remove = { direction: "REMOVE", protectionMayDecrease: true };
  assert.match(notice(remove, assignment + "/removal-impact"), /失去编辑.*其他角色.*降低账户保护/);
  assert.match(notice({ ...remove, codes: [], subjectId: null, permissionId: "3" },
    "/admin/roles/8/permissions/3/removal-impact"), /降低账户保护/);
  assert.match(notice({ subjectId: null, permissionId: "3" }, "/admin/roles/8/permissions/3"), /授予/);
  for (const [ids, path] of [[{ subjectId: null }, "/admin/roles/8"],
    [{ subjectId: null, roleId: null, permissionId: "3" }, "/admin/permissions/3"]]) {
    assert.match(notice({ ...ids, direction: "RESTORE" }, path + "/status"), /原凭据和有效会话/);
    assert.match(notice({ ...ids, direction: "SUSPEND" }, path + "/disable-impact"), /停用保留绑定/);
  }
  assert.match(notice({ roleId: null, direction: "RESTORE" }, "/admin/users/9007199254740993/restore-impact"), /恢复/);
});
