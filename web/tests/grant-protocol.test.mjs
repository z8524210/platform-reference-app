import { test } from "node:test";
import assert from "node:assert/strict";
import { active, execution, grantSearchPage, grantViewPage, historyPage, receipt, recent, registered, registration, review, sealBody, targetFor, targetFrom }
  from "../src/api/grantProtocol.ts";
import { browsePages, grantPageButtons, grantSearchPath, validGrantSearch, validGrantDate, validGrantPage, SEARCH, verbs } from "../src/api/grantQuery.ts";
import { responseError } from "../src/api/feedback.ts";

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

function searched(query, n, more = false) {
  const items = Array.from({ length: n }, (_, i) => ({
    receipt: { ...closed(unbind, "CHANGED"), operationId: (i + 1).toString(16).padStart(32, "0") },
    roleName: null, roleCode: null, permissionName: null, permissionCode: null
  }));
  return { ...query, items, hasNext: more, currentUsers: [] };
}

test("按部署地登记日和八类办理动作筛选，严格区分首页与定位及其稳定冲突码", () => {
  const changed = { code: "REFERENCE_GRANT_CHANGED", message: "办理状态已变化，请重新核对。", data: null };
  const reason = (path, method, extra) => responseError(path, 409, { ...changed, ...extra }, "", method).code;
  const valid = SEARCH + "?mode=fast&position=after";
  assert.equal(reason(valid), changed.code);
  assert.equal(reason(valid, "post"), "");
  assert.equal(reason(valid, undefined, { message: "并非公开消息" }), "");
  assert.equal(reason(valid, undefined, { code: "REFERENCE_GRANT_ACTIVE", message: "该目标有未决办理，请先核对或联系值守人员。" }), "");
  for (const date of ["1000-01-01", "2028-02-29", "9999-12-31"]) assert.ok(validGrantDate(date));
  for (const date of ["", "0000-01-01", "0999-12-01", "2027-02-29", "2028-01-32", "2028-04-31", "2028-2-9",
    "2028-03-01Z", "2028-02-29T00:00", "10000-01-01"]) assert.ok(!validGrantDate(date));
  for (const action of paths.flatMap(([, a, b]) => [a, b])) {
    assert.ok(verbs[action]);
    const path = grantSearchPath({ mode: "fast", position: "after", action, from: "2028-02-29", to: "2028-02-29" });
    assert.ok(validGrantSearch(path, true));
    assert.ok(!validGrantSearch(path, false));
  }
  for (const extra of ["&position=first", "&from=0001-02-01", "&from=2027-02-29", "&from=2028-03-01&to=2028-02-29",
    "&mode=exact", "&action=all", "&action=constructor", "&to=", "&actor=1", "&scope=0", "&page=1", "#test"]) {
    assert.ok(!validGrantSearch(valid + extra));
    assert.equal(reason(valid + extra), "");
  }
  for (const v of ["", "0", "+1", "01", "1.0", "1e2", " 1", "461168601842738792"]) assert.ok(!validGrantPage(v));
  assert.ok(validGrantPage("461168601842738791"));
  assert.ok(validGrantSearch(SEARCH + "?mode=exact&page=50"));
  assert.ok(!validGrantSearch(SEARCH + "?mode=exact&page=51"));
});

test("响应必须与生效条件、模式和请求位置逐项相同，早登晚结按登记日，旧接口不接受新页", () => {
  const request = { mode: "fast", position: "first", from: "2028-02-29", to: "2028-02-29", action: unbind.action };
  const response = searched(request, 1);
  assert.equal(grantSearchPage(response, request).rows[0].action, unbind.action);
  assert.equal(grantSearchPage(response, request).statistics, undefined);
  rejected(() => historyPage(response));
  for (const field of Object.keys(response)) {
    const incomplete = { ...response };
    delete incomplete[field];
    rejected(() => grantSearchPage(incomplete, request));
  }
  for (const bad of [{ position: "after" }, { available: true }, { page: "1" }, { total: "1" }, { mode: "exact" },
    { currentUsers: null }, { from: null }, { action: binding.action }, { to: "2028-03-01" }]) {
    rejected(() => grantSearchPage({ ...response, ...bad }, request));
  }
  for (const bad of [{ from: "2028-03-01" }, { to: "2028-02-28" }, { action: binding.action }]) {
    const wrong = { mode: "fast", position: "first", ...bad };
    rejected(() => grantSearchPage(searched(wrong, 1), wrong));
  }
});

test("精确页核对页长、总量、越界和长整数。空集、页消失、末页分别判定", () => {
  for (const [page, total, pages, size, more, gone] of [
    ["1", "0", "0", 0, false, false], ["2", "0", "0", 0, false, true], ["1", "1", "1", 1, false, false],
    ["1", "20", "1", 20, false, false], ["1", "21", "2", 20, true, false], ["2", "21", "2", 1, false, false],
    ["3", "40", "2", 0, false, true], ["3", "41", "3", 1, false, false],
    ["49", "999", "50", 20, true, false], ["50", "999", "50", 19, false, false],
    ["50", "1000", "50", 20, false, false], ["50", "1001", "51", 20, true, false],
    ["50", "1023", "52", 20, true, false], ["51", "1023", "52", 0, false, true],
    ["52", "1023", "52", 0, false, true], ["1", "10001", "501", 20, true, false],
    ["50", "9223372036854775807", "461168601842738791", 20, true, false],
    ["461168601842738791", "9223372036854775807", "461168601842738791", 0, false, true]
  ]) {
    const query = { mode: "exact", page };
    const response = { ...searched(query, size, more), total, totalPages: pages, outOfRange: gone };
    const decoded = grantSearchPage(response, query);
    assert.deepEqual(decoded.statistics, { total: BigInt(total), totalPages: BigInt(pages), outOfRange: gone });
    assert.equal(decoded.rows.length, size);
    for (const bad of [{ total: Number(total) }, { total: "-" + total }, { total: "0" + total }, { totalPages: "1.0" },
      { totalPages: String(BigInt(pages) + 1n) }, { total: "9223372036854775808" }, { outOfRange: !gone },
      { page: String(BigInt(page) + 1n) }, { position: "first" }, { hasNext: !more }, { items: searched(query, size ? 0 : 1).items }]) {
      rejected(() => grantSearchPage({ ...response, ...bad }, query));
    }
  }
});

test("无条件和独立待核均须回显视图与位置，首读拒绝旧版范围和额外线索", () => {
  const read = (data, after = false) => grantViewPage(data, "retained", undefined, after);
  const page = { ...searched({}, 1), view: "retained" };
  const pendingRows = Array.from({ length: 20 }, (_, i) => ({
    ...pending(unbind), operationId: (i + 11).toString(16).padStart(32, "0"),
    target: { ...view(unbind), permissionId: String(i + 1) }
  }));
  const items = rows => rows.map(receipt => ({ ...page.items[0], receipt }));
  const first = { ...page, position: "first", items: items(pendingRows) };
  assert.deepEqual(read(first).rows, pendingRows);
  assert.equal(read(page), undefined);
  for (const view of ["pending", undefined, "recent"]) assert.equal(read({ ...first, view }), undefined);
  assert.deepEqual(read({ ...first, position: "after" }, true).rows, pendingRows);
  rejected(() => read(first, true));
  rejected(() => read({ ...first, position: "after" }));
  rejected(() => read({ ...first, earlierPending: [] }));
  const row = pendingRows[0];
  for (const bad of [[...pendingRows, pending(enable)], [closed(unbind, "CHANGED"), row],
    [row, row], [row, { ...row, operationId: "d".repeat(32) }], [{ ...row, proof: "x" }],
    [row, { ...row, target: view(binding) }]]) {
    rejected(() => read({ ...first, items: items(bad) }));
  }
  const activePage = { ...page, view: "pending", position: "first", items: [{ ...page.items[0], receipt: row }] };
  const all = data => grantViewPage(data, "pending", undefined, false);
  assert.deepEqual(all(activePage).rows, [row]);
  const next = { ...activePage, position: "after" };
  assert.deepEqual(grantViewPage(next, "pending", undefined, true).rows, [row]);
  rejected(() => all(next));
  rejected(() => all({ ...activePage, position: undefined }));
  rejected(() => grantViewPage(activePage, "pending", undefined, true));
  rejected(() => all({ ...page, view: "pending", position: "first" }));
  assert.equal(all(page), undefined);
  assert.equal(all({ ...page, view: "pending" }), undefined);
  rejected(() => all({ ...activePage, earlierPending: [] }));
  rejected(() => all({ ...activePage, total: "1" }));
});

test("统计按保留期完整可见结果计，拒绝截断页数、旧视图、待核和错误回显", () => {
  const query = { mode: "exact", page: "50" };
  const page = { ...searched(query, 20), view: "retained", total: "1000", totalPages: "50", outOfRange: false };
  const read = data => grantViewPage(data, "retained", query, false);
  assert.equal(read(page).statistics.total, 1000n);
  assert.equal(read({ ...page, view: undefined }), undefined);
  assert.equal(read({ ...page, view: "pending" }), undefined);
  rejected(() => read({ ...page, earlierPending: [] }));
  assert.equal(read({ ...page, view: "recent" }), undefined);
  assert.equal(read({ ...page, total: "1001", totalPages: "51", hasNext: true }).statistics.total, 1001n);
  rejected(() => read({ ...page, total: "1001", totalPages: "50", hasNext: false }));
  rejected(() => read({ ...page, total: "1001", totalPages: "51", hasNext: false }));
  rejected(() => grantViewPage(page, "retained", query, true));
  rejected(() => grantViewPage({ ...page, view: "pending" }, "pending", query, false));
});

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
test("页码窗口只生成有限个合法入口，含首页末页、大整数、无结果和原页消失", () => {
  const max = 461168601842738791n;
  for (const pages of [0n, 1n, 2n, 3n, 5n, 7n, 8n, 11n, 91n, 501n, max]) {
    for (const current of [1n, 2n, 3n, 8n, 199n, pages || 1n, max]) {
      const slots = grantPageButtons(current, pages);
      const online = grantPageButtons(current, browsePages(pages));
      assert.equal(online.at(-1)?.number ?? 0n, pages > 50n ? 50n : pages);
      assert.ok(online.every(item => item.number <= 50n));
      if (!pages) { assert.deepEqual(slots, []); continue; }
      assert.equal(slots[0].number, 1n);
      assert.equal(slots.at(-1).number, pages);
      assert.equal(slots.filter(s => s.number === current && s.nearby).length, Number(current <= pages));
      assert.ok(slots.length <= 7 && slots.filter(s => s.nearby).length <= 3);
      for (const [i, item] of slots.entries()) {
        assert.ok(validGrantPage(String(item.number)) && item.number <= pages);
        if (i) assert.ok(item.number > slots[i - 1].number);
        assert.equal(item.gap, i > 0 && item.number > slots[i - 1].number + 1n);
      }
    }
  }
  assert.deepEqual(grantPageButtons(1n, 5n).map(s => s.number), [1n, 2n, 3n, 4n, 5n]);
});
