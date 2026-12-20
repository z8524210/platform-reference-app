import { test } from "node:test";
import assert from "node:assert/strict";
import { active, execution, historyPage, receipt, recent, registered, registration, review, sealBody, targetFor, targetFrom }
  from "../src/api/grantProtocol.ts";

const employee = "9007199254740993";
const paths = [
  ["/admin/roles/12/permissions/9", "BIND_PERMISSION", "UNBIND_PERMISSION", { roleId: "12", permissionId: "9" }],
  [`/admin/users/${employee}/roles/12`, "ASSIGN_ROLE", "REVOKE_ROLE", { subjectId: employee, roleId: "12" }],
  ["/admin/roles/12/status", "ENABLE_ROLE", "DISABLE_ROLE", { roleId: "12" }],
  ["/admin/permissions/9/status", "ENABLE_PERMISSION", "DISABLE_PERMISSION", { permissionId: "9" }]
];
const binding = targetFor(paths[0][0], true);
const unbind = targetFor(paths[0][0], false);
const enable = targetFor(paths[2][0], true);
const rejected = run => assert.throws(run, /服务响应格式异常/);
const view = t => ({ subjectId: null, roleId: null, permissionId: null, ...t.target });

function envelope(t, kind = "NONE") {
  const fingerprint = kind === "NONE" ? null : "a".repeat(64);
  const accounts = kind === "NOTICE" ? 0 : 1;
  const preview = !t.expected ? null : {
    label: "资料维护", warehouseImpact: null, kind, fingerprint, accounts, effective: accounts,
    sensitive: kind === "NONE" ? [] : ["user:update"],
    descriptions: kind === "NONE" ? [] : ["修改资料"],
    accountImpact: { ...view(t), direction: t.resource.endsWith("/status") ? "RESTORE" : "GRANT",
      verified: true, codes: ["user:update"], protectionMayDecrease: false }
  };
  return { protocol: "grant-v1", fingerprintVersion: "grant-account-v4", action: t.action, target: view(t),
    expected: t.expected, ready: true, kind, fingerprint, predecessor: "b".repeat(144), preview };
}

function pending(t) {
  return { protocol: "grant-v1", operationId: "c".repeat(32), action: t.action, target: view(t),
    state: "PENDING", result: null, createdAt: "2028-02-29T23:59:00.000001", expiresAt: "2028-03-01T00:04:00.000001",
    claimedAt: null, closedAt: null };
}

function closed(t, result) {
  return { ...pending(t), state: "CLOSED", result, claimedAt: "2028-03-01T00:04:00", closedAt: "2028-03-01T00:06:00" };
}

test("grant-v1 四对资源方向独立，共用冲突键，关系与启停的正文和终态分别匹配", () => {
  for (const [path, add, remove, target] of paths) {
    const status = path.endsWith("/status");
    for (const expected of [true, false]) {
      const t = targetFor(path, expected);
      assert.equal(t.action, expected ? add : remove);
      assert.equal(t.resource, path);
      assert.equal(t.path, path.replace("/admin/", "/admin/grants/v1/"));
      assert.equal(t.method, !expected && !status ? "delete" : "put");
      assert.deepEqual(t.target, target);
      const r = review(envelope(t), t);
      assert.equal(!!r.preview, expected);
      assert.deepEqual(execution(t, r, ""), status ? { enabled: expected } : undefined);
      const row = closed(t, status ? "SAVED" : "CHANGED");
      assert.deepEqual(targetFrom(receipt(row, t, row.operationId)), t);
      rejected(() => receipt(row, targetFor(path, !expected)));
      rejected(() => receipt(closed(t, status ? "CHANGED" : "SAVED"), t));
    }
  }
});

test("grant-v1 不把其他状态、附加路径或非规范 Long 当成授权办理", () => {
  for (const path of ["/admin/users/2/status", "/admin/roles/0/status", "/admin/permissions/01/status",
    "/admin/roles/9223372036854775808/status", "/admin/roles/12/status?enabled=true", "/admin/roles/12/status/",
    "/admin/roles/12/permissions/9/impact", binding.path, "/admin/permissions/9/policy"]) {
    rejected(() => targetFor(path, false));
  }
  rejected(() => targetFor(binding.resource, "false"));
});

test("grant-v1 前序和预览须同版本、同动作和同对象，收权拒绝附带多余信息", () => {
  const data = envelope(binding, "TEXT");
  for (const change of [{ protocol: "" }, { fingerprintVersion: undefined }, { fingerprintVersion: "grant-account-v3" },
    { ready: "true" }, { expected: "true" }, { action: unbind.action }, { predecessor: "a".repeat(143) },
    { target: { ...data.target, roleId: "15" } }, { target: binding.target }, { preview: null },
    { fingerprint: "b".repeat(64) }, { kind: "NONE" }, { preview: { ...data.preview, accountImpact: {} } },
    { preview: { ...data.preview, accountImpact: { ...data.preview.accountImpact, roleId: "15" } } }]) {
    rejected(() => review({ ...data, ...change }, binding));
  }
  for (const change of [{ preview: data.preview }, { target: { ...data.target, subjectId: employee } },
    { expected: "false" }, { kind: "TEXT" }, { fingerprint: data.fingerprint }, { detail: {} }]) {
    rejected(() => review({ ...envelope(unbind), ...change }, unbind));
  }
});

test("grant-v1 校验提示、勾选和文字确认与相应方向、人数一致，保留无新增生效的恢复", () => {
  rejected(() => review(envelope(binding, "CHECK"), binding));
  rejected(() => review(envelope(enable, "TEXT"), enable));
  const bindingNotice = envelope(binding, "NOTICE");
  bindingNotice.preview.accounts = 1;
  rejected(() => review(bindingNotice, binding));
  const assignment = targetFor(paths[1][0], true);
  assert.equal(review(envelope(assignment, "CHECK"), assignment).kind, "CHECK");
  const restored = envelope(enable, "CHECK");
  restored.preview.effective = 0;
  rejected(() => review(restored, enable));
  restored.kind = restored.preview.kind = "NONE";
  restored.fingerprint = restored.preview.fingerprint = null;
  assert.equal(review(restored, enable).kind, "NONE");
});

test("grant-v1 登记使用独立随机关联键，预览、执行答案、展示内容不进入登记", () => {
  for (const [t, kind, answer] of [[binding, "TEXT", "我已了解该风险"], [binding, "NOTICE", "NOTICE"], [enable, "CHECK", "CHECK"]]) {
    const r = review(envelope(t, kind), t);
    assert.match(r.accountNotice, /修改资料/);
    const first = registration(t, r);
    assert.ok(/^[a-f0-9]{32}$/.test(first.registrationKey) && first.registrationKey !== "0".repeat(32));
    assert.ok(first.registrationKey !== registration(t, r).registrationKey);
    assert.deepEqual(Object.keys(first).sort(), ["action", "expected", "fingerprint", "kind", "predecessor", "registrationKey", "target"]);
    assert.deepEqual(first.target, t.target);
    const confirmation = { fingerprint: r.fingerprint, answer };
    assert.deepEqual(execution(t, r, answer), t === enable ? { enabled: true, confirmation } : confirmation);
    rejected(() => execution(t, r, ""));
    rejected(() => execution(unbind, r, answer));
    rejected(() => registration(unbind, r));
  }
});

test("grant-v1 首次发送资格仅来自同键的待执行登记，重包只返回可查证事实", () => {
  const key = "d".repeat(32);
  const first = { created: true, registrationKey: key, receipt: pending(binding), proof: "e".repeat(64) };
  assert.ok(registered(first, binding, key).proof === first.proof);
  for (const change of [{ created: "false" }, { created: false }, { proof: "" }, { proof: null },
    { registrationKey: "f".repeat(32) }, { receipt: pending(unbind) }, { receipt: closed(binding, "CHANGED") }]) {
    rejected(() => registered({ ...first, ...change }, binding, key));
  }
  const repeat = registered({ ...first, created: false, proof: null, receipt: closed(binding, "UNCHANGED") }, binding, key);
  assert.equal(repeat.created, false);
  assert.equal(repeat.proof, undefined);
  assert.equal(repeat.receipt.result, "UNCHANGED");
});

test("grant-v1 错号、错对象、旧式布尔、假成功及状态不一致均不能判定已保存", () => {
  const row = closed(binding, "CHANGED");
  rejected(() => receipt(row, binding, "f".repeat(32)));
  for (const item of [null, true, "false", "", {}, { ...row, protocol: undefined }, { ...row, operationId: "0".repeat(32) },
    { ...row, action: "UNKNOWN" }, { ...row, target: { ...row.target, subjectId: employee } }, { ...row, result: false },
    { ...row, result: null }, { ...row, state: "CLAIMED" }, { ...row, claimedAt: null }, { ...row, closedAt: null },
    { ...row, operationId: null }, { ...row, proof: null }, { ...pending(binding), result: "UNCHANGED" },
    { ...pending(binding), state: "CLAIMED" }]) {
    rejected(() => receipt(item, binding));
  }
  for (const result of ["NOT_EXECUTED", "SEALED", "ROLLED_BACK", "UNCHANGED"]) {
    assert.equal(receipt(closed(binding, result), binding).result, result);
  }
  assert.equal(receipt({ ...closed(binding, "NOT_EXECUTED"), claimedAt: null }, binding).result, "NOT_EXECUTED");
});

test("grant-v1 按主库本地时间和微秒精度核对五分钟半开受理期，办结可晚于截止", () => {
  const row = closed(binding, "CHANGED");
  assert.equal(receipt(row).state, "CLOSED");
  for (const change of [{ claimedAt: row.expiresAt }, { claimedAt: "2028-02-29T23:59:00" },
    { closedAt: "2028-03-01T00:03:59.999999" }, { expiresAt: "2028-03-01T00:04:00.000002" },
    { createdAt: "2028-02-30T23:59:00" }, { claimedAt: "2028-03-01T00:03:59Z" }, { closedAt: true }]) {
    rejected(() => receipt({ ...row, ...change }));
  }
});

test("grant-v1 本人最近记录未决优先，同资源活动项唯一，封存只针对实际操作及状态", () => {
  const item = { ...pending(unbind), state: "CLAIMED", claimedAt: "2028-03-01T00:03:00" };
  const done = { ...closed(binding, "CHANGED"), operationId: "f".repeat(32) };
  assert.equal(recent([item, done]).length, 2);
  rejected(() => recent([done, item]));
  rejected(() => recent([item, { ...pending(binding), operationId: done.operationId }]));
  rejected(() => recent([done, done]));
  const rows = Array.from({ length: 21 }, (_, index) => ({
    ...done, operationId: (index + 1).toString(16).padStart(32, "0")
  }));
  assert.equal(recent(rows.slice(0, 20)).length, 20);
  rejected(() => recent(rows));
  const value = { receipt: item, credential: "d".repeat(144) };
  const stop = sealBody(active(value, binding));
  assert.equal(stop.action, "UNBIND_PERMISSION");
  assert.deepEqual(stop.target, unbind.target);
  assert.equal(stop.state, "CLAIMED");
  assert.equal(stop.reason, "STOP");
  assert.ok(stop.credential === value.credential && stop.operationId === item.operationId);
  rejected(() => active({ ...value, receipt: done }, binding));
  rejected(() => active(value, enable));
  rejected(() => active({ ...value, credential: undefined }, binding));
});

test("本人历史的四字段按路由配对，旧记录全空；人员资料、错域维度与假续页整页拒收", () => {
  const empty = { roleName: null, roleCode: null, permissionName: null, permissionCode: null };
  const read = (item, extra = {}) => historyPage({ items: [item], hasNext: false, ...extra });
  for (const [path] of paths) {
    for (const direction of [true, false]) {
      const receipt = pending(targetFor(path, direction));
      const legacy = { receipt, ...empty };
      const filled = { ...legacy,
        ...(receipt.target.roleId ? { roleName: "业务角色", roleCode: "normal" } : {}),
        ...(receipt.target.permissionId ? { permissionName: "查看目录", permissionCode: "user:directory:read" } : {}) };
      assert.deepEqual(read(legacy).labels.get(receipt.operationId), empty);
      assert.deepEqual(read(filled).rows, [receipt]);
      rejected(() => read({ ...legacy, roleName: "多余" }));
      rejected(() => read({ ...filled, roleName: " " }));
      rejected(() => read({ ...filled, roleCode: "\u00a0" }));
      if (receipt.target.roleId) {
        for (const roleName of ["\u00a0", "\u202f", "\ufeff", "𠀋".repeat(120)]) {
          assert.equal(read({ ...filled, roleName }).labels.get(receipt.operationId).roleName, roleName);
        }
        rejected(() => read({ ...filled, roleName: "\u3000" }));
        rejected(() => read({ ...filled, roleName: "𠀋".repeat(121) }));
      }
      rejected(() => read({ ...filled, permissionCode: "a".repeat(121) }));
      rejected(() => read({ ...filled, username: "无关" }));
      rejected(() => read({ ...legacy, roleCode: undefined }));
      rejected(() => read(filled, { hasNext: true }));
      rejected(() => read(filled, { total: 0 }));
      rejected(() => read(filled, { items: [filled, filled] }));
    }
  }
  rejected(() => historyPage([]));
  rejected(() => historyPage({ items: [], hasNext: "false" }));
});

test("历史页仅接收本页关联员工的最小当前摘要，旧版与缺项均按 ID 保留", () => {
  const item = (path, expected, key) => ({
    receipt: { ...closed(targetFor(path, expected), "CHANGED"), operationId: key.repeat(32) },
    roleName: "登记时角色", roleCode: "recorded", permissionName: null, permissionCode: null
  });
  const page = { items: [item(paths[1][0], true, "a"), item(paths[1][0], false, "b"),
    item("/admin/users/4/roles/9", false, "c")], hasNext: false };
  const first = { userId: employee, username: "staff.a-1", nickname: "𠀋".repeat(64) };
  const other = { userId: "4", username: "a_2", nickname: "同事" };
  const parse = currentUsers => historyPage({ ...page, currentUsers });
  assert.equal(historyPage(page).currentUsers.size, 0);
  assert.equal(parse([]).currentUsers.size, 0);
  assert.deepEqual(parse([first]).rows, page.items.map(i => i.receipt));
  assert.deepEqual(parse([first]).currentUsers.get(employee), first);
  assert.equal(parse([first]).currentUsers.has("4"), false);
  assert.deepEqual(parse([other, first]).currentUsers.get("4"), other);
  assert.equal(parse([first]).labels.get("a".repeat(32)).roleName, "登记时角色");
  for (const invalid of [null, undefined, {}, [undefined], [first, first], [other, first, other],
    [{ ...first, userId: "12" }], [{ ...first, userId: "04" }], [{ ...first, userId: 4 }],
    [{ ...first, status: "NORMAL" }], [{ ...first, phone: "" }], [{ userId: employee, username: "abc" }]]) {
    rejected(() => parse(invalid));
  }
  for (const username of ["ab", "Aaa", "_a2", "foo@bar", "a".repeat(33), null]) {
    rejected(() => parse([{ ...first, username }]));
  }
  for (const nickname of ["", "　", " 前导", "后置\n", "a\tb", "a\ud800", "𠀋".repeat(65), null]) {
    rejected(() => parse([{ ...first, nickname }]));
  }
  rejected(() => historyPage({ items: [], hasNext: false, currentUsers: [other] }));
  rejected(() => historyPage({ ...page, currentUsers: [], total: 3 }));
  rejected(() => historyPage({ ...page, items: [{ ...page.items[0], currentUsers: [first] }] }));
});
