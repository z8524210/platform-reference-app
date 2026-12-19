import { test } from "node:test";
import assert from "node:assert/strict";
import { parseAccess, routeAllowed } from "../src/api/access.ts";
import {
  accountNotice, removalNotice, unknownAccountImpact, permissionStatusNotice, roleSuspensionNotice, unknownRemovalImpact
} from "../src/api/accountImpact.ts";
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
  assert.match(queryRemoval(both[0], both), /保留完整资料读取.*仍可进入.*其他角色/s);
  assert.match(queryRemoval(both[1], both), /含联系方式.*保留目录.*其他角色.*详情和编辑/s);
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
    const rule = ids.permissionId ? permissionStatusNotice(false) : roleSuspensionNotice;
    const detail = notice({ ...ids, direction: "SUSPEND", codes: [update] }, path + "/disable-impact");
    assert.match(rule + detail, /绑定.*账户保护.*编辑/);
  }
  assert.match(notice({ roleId: null, direction: "RESTORE" }, "/admin/users/9007199254740993/restore-impact"), /恢复/);
});

test("F021 目录全局停用包括系统管理员，不因另一个角色而继续生效，重新启用保留绑定与保护", () => {
  const path = "/admin/permissions/3/disable-impact";
  const suspend = { direction: "SUSPEND", subjectId: null, roleId: null, permissionId: "3" };
  for (const codes of [[update], []]) {
    const text = permissionStatusNotice(false) + notice({ ...suspend, codes }, path);
    assert.match(text, /所有角色.*系统管理员.*暂停.*原有绑定保留.*账户保护不变.*符合条件.*恢复生效/);
    assert.doesNotMatch(text, /其他角色|其他授权|其他来源|降低账户保护/);
    if (codes.length) assert.match(text, /无法.*编辑账户资料/);
  }
  assert.match(permissionStatusNotice(true), /符合条件的原有绑定将恢复生效.*账户保护不变/);
  assert.match(roleSuspensionNotice, /所有成员.*其他角色仍可能提供.*原有分配.*绑定.*账户保护保留/);
  assert.equal(notice({ ...suspend, verified: false, codes: [] }, path), unknownAccountImpact);
});

const role = { id: "8", enabled: true, name: "任意岗位", code: "any", description: null, protectedRole: false };
const boundPermission = (code, id) => ({
  ...permission(code), id, description: null, sensitive: true, delegable: true, statusMutable: false,
  delegationMutable: false, protectionMutable: false
});
const read = boundPermission(full, "3");
const summary = boundPermission(directory, "4");
const reset = boundPermission("user:reset-password", "5");
const binding = { role, permission: read, bound: [read, summary, reset] };
const removal = { direction: "REMOVE", roleId: role.id, subjectId: null, permissionId: read.id,
  verified: true, codes: [full], protectionMayDecrease: true };
const resource = "/admin/roles/8";
const review = (selection, overrides = {}, get = async path => path === resource ? selection.role : selection.bound) =>
  removalNotice({ accountImpact: { ...removal, ...overrides } }, resource + "/permissions/3/removal-impact", selection, get);

test("F024 解除完整读取合并配置、编辑和保护提示，不按角色或权限名称推断其他授权", async () => {
  const message = await review(binding);
  assert.match(message, /不再提供全局账户完整资料.*联系方式.*保留目录查询.*密码重置.*目标账户.*允许重置/s);
  assert.match(message, /未从其他角色获得完整读取.*无法查看详情和编辑资料.*仍有敏感配置.*最后一项敏感配置.*降低账户保护/s);
  assert.doesNotMatch(message, /旧列表|任意岗位|客户保留名称|已收权/);
  for (const token of ["编辑", "其他角色", "降低账户保护"]) assert.equal(message.split(token).length, 2);
  const only = await review({ ...binding, bound: [read] });
  assert.match(only, /可能无法进入.*解除最后一项敏感配置可能降低账户保护/s);
  assert.doesNotMatch(only, /保留目录|密码重置|仍有敏感配置/);
  let reads = 0;
  const unexpected = async () => { reads++; };
  for (const changed of [{ codes: [directory] }, { codes: [] }, { protectionMayDecrease: false }, { roleId: "9" }]) {
    await assert.rejects(review(binding, changed, unexpected));
  }
  await assert.rejects(review({ ...binding, permission: { ...read, id: "4" } }, {}, unexpected));
  assert.equal(await review(binding, { verified: false, codes: [], protectionMayDecrease: false }, unexpected), unknownAccountImpact);
  assert.equal(reads, 0);
  assert.match(unknownRemovalImpact, /尚未核实.*其他角色.*可能降低账户保护/);
});

test("F024 角色和完整关系各重读一次，任一变化、缺失或读取失败均不可沿用旧结论", async () => {
  const requests = [];
  const check = (current, rows) => review(binding, {}, async path => {
    requests.push(path);
    return path === resource ? current : rows;
  });
  assert.match(await check(role, [reset, read, summary]), /本次读取.*办理后请复核.*保留密码重置/s);
  assert.deepEqual(requests.sort(), [resource, resource + "/permissions"]);
  for (const change of [{ id: "9" }, { name: "改名" }, { enabled: false }, { protectedRole: true }, { code: "changed" }]) {
    await assert.rejects(check({ ...role, ...change }, binding.bound));
  }
  for (const rows of [[read, summary], [reset, summary], [read, summary, summary], null,
    [read, summary, { ...reset, enabled: false }], [read, summary, { ...reset, sensitive: false }],
    [read, summary, { ...reset, id: "8" }], [read, summary, { ...reset, code: "user:create" }],
    [read, summary, reset, boundPermission(update, "6")]]) {
    await assert.rejects(check(role, rows));
  }
  await assert.rejects(review(binding, {}, async () => { throw new Error("读取失败"); }));
});

test("F021/F024 已全局停用的绑定不会因其他角色继续生效，停用角色按重新启用后的配置说明", async () => {
  for (const code of [update, "user:reset-password"]) {
    const disabled = { ...read, code, enabled: false };
    const text = await review({ role, permission: disabled, bound: [disabled] }, { codes: code === update ? [update] : [] });
    assert.match(text, /已全局停用.*重新启用.*本角色也不再提供.*可能降低账户保护/s);
    assert.doesNotMatch(text, /其他角色|仍可能提供|可能失去编辑/);
  }
  const dormant = { ...role, enabled: false };
  assert.match(await review({ ...binding, role: dormant }), /本角色已停用.*重新启用.*保留密码重置/s);
});
