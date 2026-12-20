import { test } from "node:test";
import assert from "node:assert/strict";
import { setImmediate as settle } from "node:timers/promises";
import { effectScope, reactive, ref, watch } from "vue";
import { readData } from "../src/api/access.ts";
import { AuthError, responseError, stoppedAssignment } from "../src/api/feedback.ts";
import { OPS, review, targetFor } from "../src/api/grantProtocol.ts";
import { createDesk, formatGrantTime, outcome } from "../src/store/grantDesk.ts";

// 仅有角色管理动作的合成岗位。独立撤销不要求完整读取权。
const path = "/admin/users/14/roles/7";
const target = targetFor(path, false);
const pending = {
  protocol: "grant-v1", action: target.action, target: { ...target.target, permissionId: null },
  operationId: "a".repeat(32), state: "PENDING", result: null,
  createdAt: "2027-01-01T02:00:00", expiresAt: "2027-01-01T02:05:00", claimedAt: null, closedAt: null
};
const claimed = { ...pending, state: "CLAIMED", claimedAt: "2027-01-01T02:00:02" };
const changed = { ...claimed, state: "CLOSED", closedAt: "2027-01-01T02:00:03", result: "CHANGED" };
const stopped = { ...changed, claimedAt: null, result: "NOT_EXECUTED" };
const sealed = { ...changed, result: "SEALED" };
const withdraw = review({
  protocol: pending.protocol, fingerprintVersion: "grant-account-v4", action: target.action,
  target: pending.target, expected: false, ready: true, kind: "NONE", fingerprint: null,
  predecessor: "b".repeat(144), preview: null
}, target);

function clock(t) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  return async ms => {
    t.mock.timers.tick(ms);
    await settle();
  };
}

function pageOf(entries, more = false) {
  return { items: entries.map(receipt => ({ receipt, roleName: null, roleCode: null,
    permissionName: null, permissionCode: null })), hasNext: more };
}
function fullPage(first) {
  return pageOf([first, ...Array.from({ length: 19 }, (_, n) =>
    ({ ...changed, operationId: (n + 1).toString(16).padStart(32, "0") }))], true);
}
const searchPage = (query, page) => ({ view: "retained", ...query, ...page, currentUsers: [] });
function exactResult(query, total, items) {
  const totalPages = total === 0 ? 0 : Math.ceil(total / 20);
  const outOfRange = Number(query.page) > Math.min(50, Math.max(totalPages, 1));
  return { ...searchPage(query, { items, hasNext: !outOfRange && Number(query.page) < totalPages }),
    total: String(total), totalPages: String(totalPages), outOfRange };
}
const lastPage = { ...changed, operationId: "f".repeat(32) };

// 使用真实 Vue 生命周期及办理状态机。只模拟请求边界，不建立会话、网络或持久化。
function setup(t, records = []) {
  const calls = [];
  let key;
  const location = ref("员工");
  const hooks = {
    list: () => records,
    search: () => { throw new Error("非预期筛选"); },
    register: body => ({ created: true, registrationKey: body.registrationKey, proof: "d".repeat(64), receipt: pending }),
    execute: () => changed,
    result: () => changed,
    active: () => ({ receipt: pending, credential: "e".repeat(144) }),
    seal: () => stopped
  };
  const auth = reactive({
    canAccess: true,
    account: { userId: "1" },
    context: { permissions: ["user:role:manage"] },
    has: code => auth.context.permissions.includes(code),
    refreshContext: async () => {},
    requests: {
      async read(url, signal, purpose, guard, headers) {
        if (url === OPS + "/history") {
          const response = await hooks.list(signal, headers, purpose, guard);
          if (response && Object.hasOwn(response, "view")) return response;
          const page = Array.isArray(response) ? pageOf(response) : response;
          return { ...page, view: purpose === "grantPending" ? "pending" : "retained", position: headers ? "after" : "first" };
        }
        if (url.startsWith(OPS + "/search?")) {
          assert.equal(purpose, "grantHistory");
          return hooks.search(Object.fromEntries(new URLSearchParams(url.split("?")[1])), headers, signal, guard);
        }
        if (url.startsWith(OPS + "/active?")) {
          calls.push("查活动项");
          return hooks.active();
        }
        if (url !== OPS + "/result") throw new Error("非预期读取入口");
        if (Object.keys(headers).length !== 1) calls.push("查证参数不符");
        if (headers["X-Grant-Operation"] === pending.operationId) calls.push("按号查");
        else if (headers["X-Grant-Registration"] && headers["X-Grant-Registration"] === key) calls.push("按登记键查");
        else calls.push("查证对象不符");
        return hooks.result(signal, guard);
      },
      async grantWrite(method, url, body, _guard, headers) {
        if (method === "post" && url === OPS) {
          calls.push("登记");
          key = body.registrationKey;
          return hooks.register(body);
        }
        if (method === "post" && url === OPS + "/seal") {
          calls.push("停止");
          return hooks.seal();
        }
        if (method === "delete" && url === target.path && body === undefined &&
            headers["X-Grant-Operation"] === pending.operationId && headers["X-Grant-Proof"] === "d".repeat(64)) {
          calls.push("执行");
          return hooks.execute();
        }
        calls.push("入口不符");
        throw new Error("非预期办理入口");
      }
    }
  });
  const scope = effectScope();
  const desk = scope.run(() => createDesk(auth, () => location.value));
  t.after(() => scope.stop());
  const guard = { current: () => true, denied: () => {} };
  const submit = () => desk.submit(target, withdraw, "", guard);
  const item = () => [...desk.pending.value.values()].find(entry => entry.target.resource === path);
  return { auth, desk, hooks, calls, guard, location, submit, item, scope };
}

test("父窗只显示本次中断的实际发送阶段，重开或查清不继承提醒", async t => {
  for (const phase of ["登记前", "登记未知", "执行前", "执行未知"]) {
    const { desk, hooks, calls, guard } = setup(t);
    await settle();
    const panel = Symbol();
    const register = phase.startsWith("登记");
    const before = phase.endsWith("前");
    hooks[register ? "register" : "execute"] = () => {
      guard.current = () => false;
      throw new AuthError("窗口已关闭", 0, before ? "preflight" : "unknown");
    };
    const send = desk.submit(target, withdraw, "", guard, panel);
    if (phase === "登记前") await assert.rejects(send, /窗口已关闭/);
    else await send;
    const warning = desk.panelWarning(panel);
    assert.equal(desk.panelWarning(Symbol()), "");
    assert.equal(desk.listWarning.value, "");
    assert.equal(desk.pending.value.size, phase === "登记前" ? 0 : 1);
    assert.deepEqual(calls, register ? ["登记"] : ["登记", "执行"]);
    if (before) assert.match(warning, register ? /登记请求尚未发出/ : /已登记，业务请求尚未发出/);
    else {
      assert.match(warning, /待核对.*勿重复提交/);
      assert.doesNotMatch(warning, /尚未发出/);
    }
    if (phase === "执行前") {
      hooks.list = () => [claimed];
      await desk.load();
      assert.match(desk.panelWarning(panel), /结果待核对/);
      assert.doesNotMatch(desk.panelWarning(panel), /尚未发出/);
    }
    if (register) {
      desk.visible.value = true;
      desk.visible.value = false;
      assert.deepEqual(calls, ["登记"]);
    } else {
      await desk.verify(desk.pending.value.get(pending.operationId));
      assert.deepEqual(calls, ["登记", "执行", "按号查"]);
    }
    assert.equal(desk.panelWarning(panel), "");
  }
});

test("子窗关闭后登记被拒与执行被拒分别提示，登记成功的原号仍需查证", async t => {
  for (const registered of [true, false]) {
    const { desk, guard, hooks, calls, item } = setup(t);
    await settle();
    const panel = Symbol();
    const rejection = registered
      ? responseError(target.path, 409, { code: "REFERENCE_GRANT_EXPIRED", data: null,
        message: "已超过受理期限，请核对待办并明确停止。" }, null, "delete")
      : responseError(OPS, 409, { code: "REFERENCE_GRANT_ACTIVE", data: null,
        message: "该目标有未决办理，请先核对或联系值守人员。" }, null, "post");
    assert.equal(rejection.stage, "rejected");
    hooks[registered ? "execute" : "register"] = () => {
      guard.current = () => false;
      throw rejection;
    };
    const send = desk.submit(target, withdraw, "", guard, panel);
    if (registered) await send;
    else await assert.rejects(send, rejection);
    const notice = desk.panelWarning(panel);
    assert.doesNotMatch(notice, /尚未发出/);
    if (registered) {
      assert.match(notice, /结果待核对.*勿重复提交/);
      assert.ok(desk.blocked(path));
      assert.equal(item().row.operationId, pending.operationId);
      hooks.result = () => stopped;
      await desk.verify(item());
      assert.equal(desk.panelWarning(panel), "");
      assert.equal(desk.pending.value.size, 0);
      assert.deepEqual(calls, ["登记", "执行", "按号查"]);
    } else {
      assert.match(notice, /登记请求未获准/);
      assert.equal(desk.pending.value.size, 0);
      assert.deepEqual(calls, ["登记"]);
    }
  }
});

test("离开后迟到的未发送提示不能写回当前窗口或换人后的页面", async t => {
  for (const leave of ["离开", "换人"]) {
    const { desk, auth, hooks, calls, location, guard } = setup(t);
    await settle();
    const panel = Symbol();
    hooks.register = () => {
      guard.current = () => false;
      if (leave === "离开") location.value = "角色";
      else auth.account.userId = "2";
      throw new AuthError("窗口已关闭", 0, "preflight");
    };
    const send = desk.submit(target, withdraw, "", guard, panel);
    if (leave === "离开") await assert.rejects(send, /窗口已关闭/);
    else await send;
    assert.equal(desk.panelWarning(panel), "");
    assert.equal(desk.pending.value.size, 0);
    assert.deepEqual(calls, ["登记"]);
  }
});

test("全范围快查与已提交条件相互隔离，未变、非法、重复点击不请求，清空回无条件首页", async t => {
  const { desk, hooks, calls } = setup(t);
  const first = fullPage(changed);
  const all = [], searches = [];
  hooks.list = (_signal, after, purpose) => { all.push([after, purpose]); return first; };
  const condition = { action: changed.action, from: "2027-01-01", to: "2027-01-01" };
  const delay = Promise.withResolvers();
  hooks.search = async (query, headers) => {
    searches.push([query, headers]);
    await delay.promise;
    return searchPage(query, headers ? pageOf([lastPage]) : first);
  };
  await settle();
  await desk.applyFilter(condition);
  assert.equal(searches.length, 0, "不能在后台请求目录");
  desk.visible.value = true;
  await desk.load();
  await desk.load(2);
  for (const invalid of [{}, { action: "UNKNOWN" }, { ...condition, to: "2026-12-31" }, { actor: "1" }]) {
    await desk.applyFilter(invalid);
  }
  assert.equal(searches.length, 0);
  const request = desk.applyFilter(condition);
  assert.ok(desk.loading.value);
  assert.equal(desk.history.value.length + desk.labels.value.size, 0, "新条件下不能出现旧记录");
  await desk.applyFilter({ action: changed.action });
  delay.resolve();
  await request;
  await desk.applyFilter({ ...condition });
  assert.equal(searches.length, 1);
  assert.equal(desk.page.value, 1);
  assert.equal(desk.pageCount.value, 20);
  assert.equal(desk.total.value, undefined);
  await desk.load(2);
  assert.deepEqual(desk.history.value, [lastPage]);
  assert.equal(desk.page.value, 2);
  assert.equal(desk.total.value, undefined);
  assert.deepEqual(searches, [
    [{ ...condition, mode: "fast", position: "first" }, undefined],
    [{ ...condition, mode: "fast", position: "after" }, { "X-Grant-After": "C" + first.items[19].receipt.operationId }]
  ]);
  await desk.applyFilter({});
  assert.equal(desk.filtered.value, false);
  assert.equal(desk.page.value, 1);
  assert.equal(all.length, 3);
  assert.deepEqual(all.at(-1), [undefined, "grantHistory"]);
  assert.deepEqual(calls, []);
});

test("首读失败时筛选空集、命中和刷新均不能解锁，清除条件后原首读恢复", async t => {
  const { desk, hooks, location, submit, calls } = setup(t);
  await settle();
  hooks.list = () => { throw new Error("断线"); };
  location.value = "权限";
  await settle();
  desk.visible.value = true;
  await desk.load();
  assert.ok(desk.error.value);
  let rows = [];
  hooks.search = query => searchPage(query, pageOf(rows));
  await desk.applyFilter({ action: target.action });
  assert.equal(desk.total.value, 0);
  await submit();
  rows = [changed];
  await desk.load();
  assert.equal(desk.total.value, 1);
  assert.equal(desk.ready.value, false);
  await submit();
  assert.deepEqual(calls, []);
  hooks.list = () => [];
  await desk.applyFilter({});
  assert.equal(desk.ready.value, true);
});

test("筛选外原号按号核实，不推定隐藏原因，既不释放占用也不向已筛列表追加", async t => {
  const { desk, hooks, calls, submit } = setup(t, [pending]);
  await settle();
  desk.visible.value = true;
  const seen = [];
  hooks.search = query => {
    seen.push(query);
    return searchPage(query, pageOf([]));
  };
  await desk.applyFilter({ action: "ENABLE_ROLE" });
  assert.equal(desk.otherPending.value.length, 1);
  assert.ok(desk.blocked(path));
  await submit();
  hooks.result = () => claimed;
  await desk.verify(desk.otherPending.value[0]);
  assert.equal(desk.otherPending.value[0].row.state, "CLAIMED");
  hooks.result = () => changed;
  await desk.verify(desk.otherPending.value[0]);
  assert.deepEqual(calls, ["按号查", "按号查"]);
  assert.equal(seen.length, 1);
  assert.equal(desk.history.value.length + desk.pending.value.size, 0);
  assert.deepEqual([...desk.confirmed.value.keys()], [pending.operationId]);
  assert.equal(desk.total.value, undefined);
  assert.equal(desk.blocked(path), false);
});

test("选定条件快查定位失效只重读一次相同条件，丢头、服务器不支持和越权分别处理", async t => {
  const { desk, hooks } = setup(t);
  await settle();
  desk.visible.value = true;
  const condition = { from: "2027-01-01" };
  const seen = [];
  let fault = 409;
  hooks.search = query => {
    seen.push(query);
    if (query.position === "after" && fault) throw new AuthError("变化", fault, "rejected", "REFERENCE_GRANT_CHANGED");
    return searchPage(query, fullPage(changed));
  };
  await desk.applyFilter(condition);
  await desk.load(2);
  assert.equal(desk.page.value, 1);
  assert.match(desk.notice.value, /已返回第一页/);
  assert.deepEqual(seen, ["first", "after", "first"].map(position => ({ ...condition, mode: "fast", position })));
  fault = 0;
  await desk.load(2);
  assert.match(desk.error.value, /未能定位/);
  assert.equal(desk.pageCount.value, undefined);
  fault = 404;
  await desk.load(2);
  assert.match(desk.error.value, /配套升级/);
  assert.equal(desk.history.value.length, 0);
  assert.ok(!desk.ready.value && desk.blocked(path));
  fault = 403;
  await desk.load();
  assert.equal(desk.history.value.length, 20);
  await desk.load(2);
  assert.equal(desk.visible.value || desk.filtered.value || desk.ready.value, false);
  assert.equal(desk.history.value.length + desk.labels.value.size + desk.pending.value.size, 0);
});

test("关闭筛选中的窗口作废条件、位置和目录，旧响应晚于重开不得污染新页", async t => {
  const { desk, hooks, auth } = setup(t, [pending]);
  auth.context.permissions.push("user:directory:read");
  await settle();
  desk.visible.value = true;
  let signal;
  const delay = Promise.withResolvers();
  hooks.search = async (query, _headers, request) => {
    signal = request;
    await delay.promise;
    return { ...searchPage(query, pageOf([changed])), currentUsers: [{ userId: "14", username: "sample", nickname: "示例" }] };
  };
  const request = desk.applyFilter({ action: target.action });
  desk.visible.value = false;
  assert.ok(signal.aborted);
  assert.ok(!desk.loading.value && !desk.filtered.value);
  desk.visible.value = true;
  await desk.load();
  delay.resolve();
  await request;
  assert.equal(desk.currentUsers.value.size, 0);
  assert.deepEqual(desk.history.value, [pending]);
  assert.ok(desk.blocked(path));
});

test("同号换目标或登记时间漂移不得触发整页的任何结算、人员揭示和刷新", async t => {
  const { desk, hooks, auth } = setup(t, [pending]);
  auth.context.permissions.push("user:directory:read");
  await settle();
  desk.visible.value = true;
  const refreshes = [];
  auth.refreshContext = async () => refreshes.push(true);
  for (const bad of [{ target: { ...changed.target, roleId: "9" } }, { action: "ASSIGN_ROLE" },
    { createdAt: "2027-01-01T01:59:59", expiresAt: "2027-01-01T02:04:59" }]) {
    hooks.list = () => ({ ...pageOf([{ ...changed, ...bad }]),
      currentUsers: [{ userId: "14", username: "sample", nickname: "示例" }] });
    await desk.load();
    assert.ok(desk.error.value && desk.blocked(path));
    assert.equal(desk.currentUsers.value.size, 0);
    assert.deepEqual(refreshes, []);
  }
});

test("快速首页已完整不另行统计。精确从第 1 页开始，跳未访问页、刷新、回上一页均单次核量，不带定位头", async t => {
  const { desk, hooks, calls } = setup(t, [changed]);
  await settle();
  desk.visible.value = true;
  const full = fullPage(changed), rows = pageOf([lastPage]);
  const searches = [], lists = [];
  hooks.search = (query, headers) => {
    searches.push([query, headers]);
    return exactResult(query, 41, query.page === "3" ? rows.items : full.items);
  };
  hooks.list = (_signal, after) => { lists.push(after); return full; };
  assert.equal(desk.total.value, 1);
  await desk.readExact();
  assert.equal(searches.length, 0);
  await desk.load();
  await desk.load(2);
  await desk.readExact(2n);
  assert.equal(searches.length, 0);
  await desk.readExact();
  assert.deepEqual(desk.statistics.value, { total: 41n, totalPages: 3n, outOfRange: false });
  assert.equal(desk.total.value, undefined);
  for (const invalid of [0n, -1n, 4n, 461168601842738792n, 1, "2"]) await desk.readExact(invalid);
  await desk.load();
  assert.equal(searches.length, 1);
  await desk.readExact(3n);
  assert.equal(desk.exactPage.value, 3n);
  assert.equal(desk.pageCount.value, 1);
  assert.equal(desk.hasNext.value, false);
  await desk.readExact(3n);
  await desk.readExact(2n);
  assert.equal(desk.hasNext.value, true);
  await desk.readExact(1n);
  assert.deepEqual(searches, ["1", "3", "3", "2", "1"].map(page => [{ mode: "exact", page }, undefined]));
  await desk.quick();
  assert.equal(desk.exact.value, false);
  assert.equal(desk.page.value, 1);
  assert.equal(desk.statistics.value, undefined);
  assert.equal(lists.length, 3);
  assert.equal(lists.at(-1), undefined);
  assert.deepEqual(calls, []);
});

test("精确保留原筛选，直达时 41→40→0 清旧页且不暗跳。修改条件与清空均回快速首页", async t => {
  const { desk, hooks } = setup(t);
  await settle();
  desk.visible.value = true;
  const full = fullPage(changed);
  const queries = [];
  let total = 41;
  hooks.search = query => {
    queries.push(query);
    return query.mode === "fast" ? searchPage(query, full) :
      exactResult(query, total, total && query.page !== "3" ? full.items : []);
  };
  const filter = { from: "2027-01-01", action: target.action };
  await desk.applyFilter(filter);
  await desk.readExact();
  total = 40;
  await desk.readExact(3n);
  assert.deepEqual(desk.statistics.value, { total: 40n, totalPages: 2n, outOfRange: true });
  assert.equal(desk.pageCount.value, 0);
  assert.equal(desk.history.value.length, 0);
  assert.equal(desk.exactPage.value, 3n);
  assert.equal(desk.hasNext.value, false);
  await desk.readExact(2n);
  total = 0;
  await desk.readExact(2n);
  assert.deepEqual(desk.statistics.value, { total: 0n, totalPages: 0n, outOfRange: true });
  assert.equal(desk.pageCount.value, 0);
  await desk.applyFilter({ ...filter });
  assert.deepEqual(queries, [{ mode: "fast", position: "first", ...filter },
    ...["1", "3", "2", "2"].map(page => ({ mode: "exact", page, ...filter }))]);
  await desk.quick();
  assert.deepEqual(queries.at(-1), queries[0]);
  await desk.readExact();
  assert.deepEqual(desk.statistics.value, { total: 0n, totalPages: 0n, outOfRange: false });
  await desk.applyFilter({ to: "2027-01-01" });
  assert.equal(desk.exact.value, false);
  assert.deepEqual(queries.at(-1), { mode: "fast", position: "first", to: "2027-01-01" });
  await desk.readExact();
  const count = queries.length;
  await desk.applyFilter({});
  assert.equal(queries.length, count);
  assert.ok(!desk.filtered.value && !desk.exact.value && desk.ready.value);
});

test("统计失败或响应不完整时撤旧页、旧量和人员。重试复用请求页，409 不重复整扫", async t => {
  const { desk, hooks, auth } = setup(t);
  auth.context.permissions.push("user:directory:read");
  await settle();
  desk.visible.value = true;
  const queries = [];
  const full = fullPage(changed);
  hooks.list = () => full;
  await desk.load();
  let failure;
  hooks.search = query => {
    queries.push(query.page);
    if (typeof failure === "number") throw new AuthError("失败", failure, "rejected", "REFERENCE_GRANT_CHANGED");
    return { ...exactResult(query, 41, full.items),
      currentUsers: [{ userId: "14", username: "sample", nickname: "示例" }], ...failure };
  };
  await desk.readExact();
  for (const bad of [409, 503, 404, { page: "3" }, { total: "21" }, { items: full.items.slice(1) }]) {
    assert.equal(desk.currentUsers.value.size, 1);
    const count = queries.length;
    failure = bad;
    await desk.readExact(2n);
    assert.equal(queries.length, count + 1);
    assert.ok(desk.error.value && !desk.hasNext.value);
    assert.equal(desk.statistics.value, undefined);
    assert.equal(desk.exactPage.value, 2n);
    assert.equal(desk.history.value.length + desk.currentUsers.value.size + desk.labels.value.size, 0);
    failure = undefined;
    await desk.readExact(desk.exactPage.value);
    assert.equal(desk.statistics.value.total, 41n);
    assert.ok(!desk.error.value);
  }
  assert.ok(queries.slice(1).every(page => page === "2"));
});

test("精确首读、空集或筛选即使命中可见数据都不能替代恢复。慢响应期间不重复读取，关窗后不接收", async t => {
  const { desk, hooks, location, calls, submit } = setup(t);
  await settle();
  hooks.list = () => { throw new AuthError("断线", 503); };
  location.value = "角色";
  await settle();
  desk.visible.value = true;
  const delay = Promise.withResolvers();
  const signals = [];
  hooks.search = async (query, _headers, signal) => {
    signals.push(signal);
    if (signals.length > 1) await delay.promise;
    return exactResult(query, 0, []);
  };
  await desk.readExact();
  assert.equal(desk.statistics.value.total, 0n);
  assert.equal(desk.ready.value, false);
  await submit();
  const reading = desk.readExact();
  await desk.readExact();
  await desk.quick();
  await desk.applyFilter({ action: target.action });
  assert.equal(signals.length, 2);
  desk.visible.value = false;
  assert.ok(signals[1].aborted);
  delay.resolve();
  await reading;
  assert.ok(!desk.exact.value && !desk.filtered.value && !desk.ready.value && !desk.statistics.value);
  assert.deepEqual(calls, []);
});

test("精确查阅收到同号终态立即撤量，慢页不恢复旧状态，不自动再次统计或提交", async t => {
  const { desk, hooks, calls } = setup(t, [pending]);
  await settle();
  desk.visible.value = true;
  const delay = Promise.withResolvers();
  const signals = [];
  hooks.list = () => fullPage(pending);
  await desk.load();
  hooks.search = async (query, _headers, signal) => {
    signals.push(signal);
    if (signals.length > 1) await delay.promise;
    return exactResult(query, 40, fullPage(pending).items);
  };
  await desk.readExact();
  assert.equal(desk.statistics.value.total, 40n);
  const reading = desk.readExact(2n);
  await desk.verify(desk.pending.value.get(pending.operationId));
  assert.ok(signals[1].aborted);
  delay.resolve();
  await reading;
  assert.equal(signals.length, 2);
  assert.equal(desk.pending.value.size, 0);
  assert.equal(desk.history.value[0].state, "CLOSED");
  assert.ok(!desk.statistics.value && !desk.hasNext.value && !desk.loading.value);
  assert.deepEqual(calls, ["按号查"]);
});

test("精确读取 401、403 和同一人变权均清除条件、旧量和所有展示资料", async t => {
  for (const status of [401, 403, "变权"]) {
    const { desk, hooks, auth } = setup(t, [pending]);
    await settle();
    desk.visible.value = true;
    hooks.search = query => query.mode === "fast" ? searchPage(query, fullPage(pending))
      : exactResult(query, 40, fullPage(pending).items);
    await desk.applyFilter({ action: target.action });
    await desk.readExact();
    assert.ok(desk.statistics.value && desk.filtered.value);
    hooks.search = () => { throw new AuthError("失权", status); };
    if (status === "变权") auth.context.permissions.push("user:directory:read");
    else await desk.readExact(2n);
    assert.ok(!desk.visible.value && !desk.exact.value && !desk.filtered.value && !desk.statistics.value);
    assert.equal(desk.history.value.length + desk.labels.value.size + desk.pending.value.size, 0);
  }
});

test("列表和回执拒绝在权限刷新之前撤下员工、统计、明细与旧查证线索，迟到的拒绝不影响下一代", async t => {
  for (const read of ["history", "search", "result"]) {
    const { desk, auth, hooks } = setup(t);
    const user = { userId: "14", username: "employee", nickname: "员工甲" };
    const page = fullPage(changed);
    Object.assign(page.items[0], { roleName: "登记角色", roleCode: "saved" });
    const wait = Promise.withResolvers();
    let active, old;
    hooks.list = (_signal, _headers, _purpose, guard) => { old = guard; return fullPage(changed); };
    auth.context.permissions.push("user:directory:read");
    await settle();
    desk.visible.value = true;
    hooks.search = query => ({ ...exactResult(query, 21, page.items), currentUsers: [user] });
    await desk.readExact();
    assert.ok(!old.current() && desk.currentUsers.value.size && desk.history.value.length && desk.statistics.value);
    function reject(guard) {
      active = guard;
      assert.ok(guard.current());
      guard.denied();
      return wait.promise;
    }
    hooks.list = (_signal, _headers, _purpose, guard) => reject(guard);
    hooks.search = (_query, _headers, _signal, guard) => reject(guard);
    hooks.result = (_signal, guard) => reject(guard);
    const job = read === "result" ? desk.verify({ row: changed, target, sending: false })
      : read === "search" ? desk.readExact() : desk.quick();
    assert.ok(active && !active.current());
    assert.equal(desk.history.value.length + desk.currentUsers.value.size + desk.pending.value.size +
      desk.labels.value.size + desk.checking.value.size + desk.confirmed.value.size, 0);
    assert.ok(!desk.visible.value && !desk.ready.value && !desk.statistics.value && desk.accessChanged.value);
    hooks.list = () => [];
    auth.context.permissions = ["role:enable"];
    await settle();
    assert.ok(desk.accessChanged.value);
    assert.match(desk.listWarning.value, /当前权限已变化.*原申请.*勿重复提交/);
    desk.visible.value = true;
    await desk.load();
    wait.reject(new AuthError("已失权", 403));
    await job;
    assert.ok(desk.visible.value && desk.ready.value && !desk.error.value && !desk.accessChanged.value);
    assert.equal(desk.total.value, 0);
  }
});

test("当前员工仅在打开的已授权列表中展示，资料变化、缺项和读取失败不沿用旧值", async t => {
  const { auth, desk, hooks, calls } = setup(t);
  const user = { userId: "14", username: "employee", nickname: "员工甲" };
  const page = pageOf([changed]);
  Object.assign(page.items[0], { roleName: "登记角色", roleCode: "saved" });
  hooks.list = () => ({ ...page, currentUsers: [user] });
  desk.visible.value = true;
  await desk.load();
  assert.equal(desk.currentUsers.value.size, 0);
  assert.deepEqual(desk.history.value, [changed]);
  auth.context.permissions.push("user:directory:read");
  await settle();
  assert.equal(desk.currentUsers.value.size, 0);
  desk.visible.value = true;
  await desk.load();
  assert.deepEqual(desk.currentUsers.value.get("14"), user);
  const newer = { ...user, nickname: "员工乙" };
  hooks.list = () => ({ ...page, currentUsers: [newer] });
  await desk.load();
  assert.deepEqual(desk.currentUsers.value.get("14"), newer);
  hooks.list = () => ({ ...page, currentUsers: [] });
  await desk.load();
  assert.equal(desk.currentUsers.value.size, 0);
  for (const failure of [() => { throw new Error(); }, () => ({ ...page, currentUsers: [user, user] })]) {
    hooks.list = () => ({ ...page, currentUsers: [newer] });
    await desk.load();
    assert.equal(desk.currentUsers.value.size, 1);
    hooks.list = failure;
    await desk.load();
    assert.ok(desk.error.value);
    assert.equal(desk.currentUsers.value.size, 0);
    assert.equal(desk.labels.value.get(changed.operationId).roleName, "登记角色");
    assert.deepEqual(desk.history.value, [changed]);
  }
  assert.deepEqual(calls, []);
});

test("员工摘要随列表世代、弹窗、页面和身份失效，延迟响应不能带回旧资料", async t => {
  const { auth, desk, hooks, location } = setup(t);
  auth.context.permissions.push("user:read");
  await settle();
  const page = { ...pageOf([changed]), currentUsers: [{ userId: "14", username: "employee", nickname: "本次资料" }] };
  for (const leave of [() => { desk.visible.value = false; }, () => { location.value = "角色"; },
    () => { auth.account.userId = "2"; }, () => { auth.context.permissions = ["user:role:manage"]; }]) {
    desk.visible.value = true;
    hooks.list = () => page;
    await desk.load();
    assert.equal(desk.currentUsers.value.size, 1);
    const late = Promise.withResolvers();
    hooks.list = () => late.promise;
    const loading = desk.load();
    assert.equal(desk.currentUsers.value.size, 0);
    hooks.list = () => page;
    await desk.load();
    assert.equal(desk.currentUsers.value.size, 1);
    leave();
    assert.equal(desk.currentUsers.value.size, 0);
    late.resolve(page);
    await loading;
    await settle();
    assert.equal(desk.currentUsers.value.size, 0);
  }
});

test("仅有回执且首页补读失败不能推定未留存快照，刷新后以同号历史为准", async t => {
  const { desk, hooks, submit, calls } = setup(t);
  await settle();
  const receipt = await submit();
  assert.deepEqual(receipt, changed);
  desk.visible.value = true;
  hooks.list = () => { throw new AuthError("服务暂不可用", 503); };
  await desk.load();
  assert.ok(desk.error.value);
  assert.deepEqual(desk.history.value, [changed]);
  assert.equal(desk.listWarning.value, "");
  desk.visible.value = false;
  assert.equal(desk.listWarning.value, "办理列表未更新，请在「我的授权办理」核对。");
  desk.visible.value = true;
  assert.equal(desk.listWarning.value, "");
  const snapshot = () => desk.labels.value.get(receipt.operationId);
  assert.equal(snapshot(), undefined);
  const retained = pageOf([changed, lastPage]);
  Object.assign(retained.items[0], { roleName: "登记角色", roleCode: "saved" });
  hooks.list = () => retained;
  await desk.load();
  assert.equal(snapshot().roleCode, "saved");
  desk.visible.value = false;
  assert.equal(desk.listWarning.value, "");
  assert.equal(desk.labels.value.get(lastPage.operationId).roleCode, null);
  assert.deepEqual(calls, ["登记", "执行"]);
});

test("后台核对不申请目录，打开窗口只替换在途的列表读取，同号回执照常完成", async t => {
  const { auth, desk, hooks, calls } = setup(t, [changed]);
  auth.context.permissions.push("user:directory:read");
  await settle();
  const hidden = Promise.withResolvers(), receipt = Promise.withResolvers();
  const reads = [];
  hooks.list = (signal, _headers, purpose) => {
    reads.push({ signal, purpose });
    if (!purpose) return hidden.promise;
    return { ...pageOf([changed]), currentUsers: [{ userId: "14", username: "abc", nickname: "本次资料" }] };
  };
  hooks.result = () => receipt.promise;
  const check = desk.verify({ row: changed, target });
  const old = desk.load();
  desk.visible.value = true;
  assert.deepEqual(reads.map(r => r.purpose), [false, "grantHistory"]);
  assert.ok(reads[0].signal.aborted && !reads[1].signal.aborted);
  await settle();
  hidden.resolve([]);
  receipt.resolve(changed);
  await Promise.all([old, check]);
  assert.deepEqual(calls, ["按号查"]);
  assert.match(desk.rowNote.value.text, /回执与原办理记录一致/);
  assert.equal(desk.currentUsers.value.get("14").nickname, "本次资料");
});

test("首页仍在读取时关窗、立即重开，旧窗口的目录响应不得进入新窗口", async t => {
  const { auth, desk, hooks } = setup(t);
  auth.context.permissions.push("user:directory:read");
  await settle();
  desk.visible.value = true;
  const late = Promise.withResolvers();
  hooks.list = () => late.promise;
  const loading = desk.load();
  desk.visible.value = false;
  const response = nickname => ({ ...pageOf([changed]), currentUsers: [{ userId: "14", username: "abc", nickname }] });
  let reads = 0;
  hooks.list = () => { reads++; return response("新资料"); };
  desk.visible.value = true;
  late.resolve(response("旧资料"));
  await loading;
  await settle();
  assert.equal(reads, 1);
  assert.equal(desk.currentUsers.value.get("14").nickname, "新资料");
});

test("同页多笔终态分别命中经办对象，合并重读不丢失已保存事实", async t => {
  const row = (base, subjectId, roleId, key) => ({
    ...base, target: { ...base.target, subjectId, roleId }, operationId: key.repeat(32)
  });
  const { auth, desk, hooks, scope } = setup(t, [claimed, row(pending, "14", "8", "b"), row(pending, "15", "9", "c")]);
  const refreshes = [];
  auth.refreshContext = async afterGrant => { refreshes.push(afterGrant); };
  await settle();
  assert.equal(desk.pending.value.size, 3);
  assert.deepEqual(refreshes, []);
  const calls = [];
  scope.run(() => {
    for (const id of ["14", "15", "16"]) {
      desk.onRevision(item => item.target.subjectId === id, saved => calls.push([id, saved]));
    }
  });
  hooks.list = () => [changed, row(stopped, "14", "8", "b"), row(stopped, "15", "9", "c")];
  await desk.load();
  await settle();
  assert.deepEqual(calls, [["14", true], ["15", false]]);
  assert.equal(desk.pending.value.size, 0);
  assert.deepEqual(refreshes, [true], "只合并本次列表结算后的权限刷新");
  await desk.load();
  await settle();
  assert.equal(calls.length, 2);
  assert.deepEqual(refreshes, [true], "重复读同一页不得再次刷新");
});

test("列表结算先阻断旧权提交，最后一笔结算后刷新，刷新失败不发出登记", async t => {
  const { auth, desk, hooks, scope, submit, calls } = setup(t, [pending]);
  await settle();
  const checking = Promise.withResolvers();
  let attempts = 0;
  auth.refreshContext = async () => {
    attempts++;
    auth.checkingAccess = true;
    await checking.promise;
    auth.context.permissions = [];
    auth.checkingAccess = false;
  };
  // 同步观察者比下一帧的真实按钮更早触发。移除占用到开始核权之间也不允许使用旧权限。
  scope.run(() => watch(desk.pending, () => {
    if (!desk.pending.value.size) void submit();
  }, { flush: "sync" }));
  hooks.list = () => [changed];
  await desk.load();
  assert.equal(attempts, 1);
  assert.ok(desk.blocked(path));
  await submit();
  assert.deepEqual(calls, []);
  checking.resolve();
  await settle();
  assert.equal(desk.ready.value, false);
  assert.equal(desk.history.value.length, 0);
  await submit();
  assert.deepEqual(calls, []);
});

test("同一资源先返回新的活动项再返回原项终态时，原项结束不能解开新项占用", async t => {
  const { desk, submit, item, hooks, calls } = setup(t, [claimed]);
  await settle();
  const next = { ...pending, operationId: "f".repeat(32) };
  hooks.list = () => [next, changed];
  await desk.load();
  assert.equal(item()?.row?.operationId, next.operationId);
  assert.ok(desk.blocked(path));
  await submit();
  assert.deepEqual(calls, []);
});

test("登记因已有办理被明确拒绝时先找回未决，不继续执行", async t => {
  const { desk, submit, item, hooks, calls } = setup(t);
  await settle();
  hooks.register = () => { throw new AuthError("请先核对", 409, "rejected", "REFERENCE_GRANT_ACTIVE"); };
  hooks.list = () => [claimed];
  await assert.rejects(submit, /请先核对/);
  await settle();
  assert.equal(item()?.row?.state, "CLAIMED");
  assert.ok(desk.blocked(path));
  assert.deepEqual(calls, ["登记"]);
});

test("业务策略冲突先核实已登记的旧项，终态只解除占用，不代替重新核对和确认", async t => {
  const tick = clock(t);
  const { desk, submit, hooks, calls } = setup(t);
  await settle();
  hooks.execute = () => { throw new AuthError("范围变化", 409, "rejected", "REFERENCE_POLICY_CONFLICT"); };
  hooks.result = () => stopped;
  await submit();
  assert.ok(desk.blocked(path));
  assert.match(desk.notice.value, /重新确认/);
  await submit();
  await tick(1000);
  assert.equal(desk.blocked(path), false);
  assert.match(desk.notice.value, /本次未执行/);
  assert.deepEqual(calls, ["登记", "执行", "按号查"]);
});

test("首次进入先核对本人办理，未决按资源阻断，空页不能证明原项结束", async t => {
  const { desk, submit, item, hooks, calls } = setup(t, [claimed]);
  assert.ok(desk.blocked(path));
  await submit();
  await settle();
  assert.equal(item().row.state, "CLAIMED");
  hooks.list = () => [];
  await desk.load();
  await submit();
  assert.ok(desk.blocked(path));
  assert.deepEqual(calls, []);
});

test("初始读取失败时保留办理入口但不发送，人工恢复并核对资格后才能办理", async t => {
  const read = Promise.withResolvers();
  const { desk, hooks, calls, submit } = setup(t, read.promise);
  read.reject(new AuthError("查证稍后再试", 503));
  await settle();
  assert.ok(desk.capable.value && desk.blocked(path));
  await submit();
  assert.deepEqual(calls, []);
  hooks.list = () => [changed];
  await desk.load();
  assert.equal(desk.history.value[0].result, "CHANGED");
  assert.equal(desk.blocked(path), false);
});

test("仅有管理动作仍能独立撤销，登记未确认前业务零发，连续确认只办一次", async t => {
  const { desk, submit, calls, hooks } = setup(t);
  const wait = Promise.withResolvers();
  const register = hooks.register;
  hooks.register = async body => { await wait.promise; return register(body); };
  await settle();
  assert.ok(desk.allowed(target));
  assert.ok(!desk.allowed(targetFor(path, true)));
  const first = submit();
  await submit();
  assert.deepEqual(calls, ["登记"]);
  wait.resolve();
  assert.equal((await first).result, "CHANGED");
  assert.deepEqual(calls, ["登记", "执行"]);
  assert.equal(desk.blocked(path), false);
});

test("登记等待中关窗、离页或收到重复登记回执，均不能继续执行", async t => {
  for (const event of ["关窗", "离页", "重复"]) {
    const { submit, guard, location, hooks, item, calls } = setup(t);
    const register = hooks.register;
    hooks.register = body => {
      if (event === "关窗") guard.current = () => false;
      if (event === "离页") location.value = "其他岗位";
      const entry = register(body);
      return event === "重复" ? { ...entry, proof: null, created: false } : entry;
    };
    await settle();
    await submit();
    assert.deepEqual(calls, ["登记"]);
    assert.equal(item().row.state, "PENDING");
  }
});

test("切换人员、撤权或退出后，旧登记回执不执行也不回填", async t => {
  for (const event of ["换人", "撤权", "退出"]) {
    const { auth, submit, calls, desk } = setup(t);
    await settle();
    const task = submit();
    if (event === "换人") auth.account = { userId: "2" };
    if (event === "撤权") auth.context = { permissions: [] };
    if (event === "退出") auth.canAccess = false;
    await task;
    assert.deepEqual(calls, ["登记"]);
    assert.equal(desk.pending.value.size + desk.history.value.length, 0);
    assert.equal(desk.notice.value, "");
  }
});

test("执行已经发出后切换人员，迟到的成功回执不能展示给新人员", async t => {
  const { auth, submit, hooks, calls, desk } = setup(t);
  const wait = Promise.withResolvers();
  hooks.execute = () => wait.promise;
  await settle();
  const task = submit();
  await settle();
  assert.deepEqual(calls, ["登记", "执行"]);
  auth.account = { userId: "2" };
  wait.resolve(changed);
  await task;
  assert.equal(desk.pending.value.size + desk.history.value.length, 0);
  assert.equal(desk.notice.value, "");
  assert.equal(desk.revision.value, undefined);
});

test("登记响应丢失，不能按同一资源认领别号，只按原登记键找回，不代执行", async t => {
  const { submit, desk, hooks, item, calls } = setup(t);
  hooks.register = () => { throw new AuthError("登记待查", 0, "unknown"); };
  hooks.list = () => [{ ...changed, operationId: "f".repeat(32) }];
  hooks.result = () => pending;
  await settle();
  await submit();
  await desk.load();
  assert.equal(item().row, undefined);
  await desk.verify(item());
  assert.equal(item().row.state, "PENDING");
  assert.deepEqual(calls, ["登记", "按登记键查"]);
});

test("执行回执破损或错号时保留未决，并行查证合并，完成后不再发送", async t => {
  for (const bad of ["false", null, { ...changed, operationId: "f".repeat(32) }]) {
    const { submit, desk, hooks, calls, item } = setup(t);
    hooks.execute = () => bad;
    await settle();
    await submit();
    await submit();
    assert.ok(desk.blocked(path));
    await Promise.all([desk.verify(item()), desk.verify(item())]);
    assert.equal(desk.history.value[0].result, "CHANGED");
    assert.equal(desk.blocked(path), false);
    assert.deepEqual(calls, ["登记", "执行", "按号查"]);
  }
});

test("查证临时失败只按 1、2、4、8 秒退避，保留未决及人工查证", async t => {
  const tick = clock(t);
  const { submit, desk, calls, hooks, item } = setup(t);
  hooks.execute = () => { throw new AuthError("执行待查", 0, "unknown"); };
  hooks.result = () => { throw new AuthError("稍后核对", 503); };
  await settle();
  await submit();
  let count = 2;
  for (const ms of [1000, 2000, 4000, 8000]) {
    await tick(ms - 1);
    assert.equal(calls.length, count);
    await tick(1);
    assert.equal(calls.length, ++count);
  }
  await tick(30000);
  assert.equal(calls.length, count);
  assert.ok(desk.blocked(path));
  hooks.result = () => changed;
  await desk.verify(item());
  assert.equal(desk.blocked(path), false);
  assert.deepEqual(calls, ["登记", "执行", ...Array(5).fill("按号查")]);
});

test("查证总时限覆盖已在途的读取，导航同样停止自动观察", async t => {
  const tick = clock(t);
  for (const exit of ["到期", "导航"]) {
    const { submit, desk, calls, hooks, location } = setup(t);
    hooks.execute = () => null;
    let signal;
    hooks.result = current => new Promise((resolve, reject) => {
      signal = current;
      current.addEventListener("abort", () => reject(new Error("观察结束")), { once: true });
    });
    await settle();
    await submit();
    await tick(1000);
    if (exit === "导航") location.value = "其他页";
    else {
      await tick(28999);
      assert.equal(signal.aborted, false);
      await tick(1);
    }
    assert.equal(signal.aborted, true);
    await tick(30000);
    assert.deepEqual(calls, ["登记", "执行", "按号查"]);
    assert.ok(desk.blocked(path));
  }
});

test("查证已明确失权则清空原办理详情，恢复资格后才按当前身份重新核对", async t => {
  const { desk, hooks, item } = setup(t, [pending]);
  await settle();
  hooks.result = () => { throw new AuthError("已失权", 403); };
  await desk.verify(item());
  assert.equal(desk.ready.value, false);
  assert.equal(desk.pending.value.size + desk.history.value.length, 0);
  assert.match(desk.error.value, /资格/);
  assert.match(desk.error.value, /恢复资格后.*原申请核对.*勿重复提交.*联系值守/);
});

test("窗外按号结果能分辨动作与对象，已含方向的生效反馈不重复，不附人员资料", async t => {
  for (const [receipt, description] of [
    [changed, "本次已解除角色"],
    [stopped, "解除角色 · 本次未执行"],
    [sealed, "解除角色 · 本次已停止，未生效"],
    [{ ...changed, result: "ROLLED_BACK" }, "解除角色 · 本次已回滚，未生效"],
    [{ ...changed, result: "UNCHANGED" }, "解除角色 · 本次未发生变更"]
  ]) {
    const { desk, item, hooks } = setup(t, [pending]);
    await settle();
    hooks.result = () => receipt;
    await desk.verify(item());
    assert.equal(desk.notice.value, description + " · 账户 ID 14 · 角色 ID 7 · " + formatGrantTime(pending.createdAt));
  }
});

test("本人列表与单号查证并发，较早取得的未决不得覆盖已确认终态", async t => {
  for (const slower of ["列表", "单号"]) {
    const { desk, item, hooks } = setup(t, [pending]);
    await settle();
    const wait = Promise.withResolvers();
    hooks.list = () => slower === "列表" ? wait.promise : [changed];
    hooks.result = () => slower === "单号" ? wait.promise : changed;
    const slow = slower === "列表" ? desk.load() : desk.verify(item());
    if (slower === "列表") await desk.verify(item());
    else await desk.load();
    assert.equal(desk.blocked(path), false);
    wait.resolve(slower === "列表" ? [pending] : pending);
    await slow;
    assert.equal(desk.history.value[0].result, "CHANGED", slower);
    assert.equal(desk.blocked(path), false);
    assert.ok(desk.notice.value.includes(outcome(changed)), "页面仍应显示本次完成的事实");
  }
});

for (const [view, late] of [
  ["待核空页", pending], ["筛选空页", claimed], ["同目标新号", pending],
  ["同号终态", changed], ["暂未取得", 503], ["失权拒绝", 403]
]) test("列表已核清原号再换页，迟到查证不重占或冒领，拒绝仍清场：" + view, async t => {
  const { desk, hooks, calls, item } = setup(t, [pending]);
  await settle();
  const wait = Promise.withResolvers();
  const reads = [];
  let rows = [pending];
  hooks.result = () => wait.promise;
  hooks.search = query => {
    reads.push(query);
    return exactResult(query, rows.length, pageOf(rows).items);
  };
  hooks.list = () => { reads.push("待核"); return rows; };
  await desk.openHistory();
  const original = item();
  const request = desk.verify(original);
  rows = [changed];
  await desk.readExact();
  assert.deepEqual(desk.history.value, [changed]);
  assert.equal(desk.blocked(path), false);
  const revision = desk.revision.value;
  const newer = { ...pending, operationId: "f".repeat(32) };
  rows = view === "同目标新号" ? [newer] : [];
  if (view === "待核空页" || rows.length) await desk.switchView();
  else await desk.applyFilter({ action: "ENABLE_ROLE" }, true);
  const stats = desk.statistics.value;
  if (!desk.pendingOnly.value) assert.equal(stats.total, 0n);
  if (typeof late === "number") wait.reject(new AuthError("查证失败", late));
  else wait.resolve(late);
  await request;
  assert.equal(desk.checking.value.size, 0);
  if (late === 403) {
    assert.ok(!desk.visible.value && !desk.ready.value && desk.blocked(path));
    assert.equal(desk.statistics.value, undefined);
    assert.equal(desk.history.value.length + desk.labels.value.size + desk.pending.value.size, 0);
  } else {
    assert.deepEqual([...desk.pending.value.keys()], rows.map(row => row.operationId));
    assert.equal(desk.blocked(path), !!rows.length);
    assert.ok(!desk.canStop(original));
    assert.deepEqual(desk.history.value, rows);
    assert.equal(desk.pageCount.value, rows.length);
    assert.equal(desk.statistics.value, stats);
    assert.equal(desk.revision.value, revision);
    assert.equal(desk.rowNote.value, undefined);
    assert.equal(desk.notice.value, "");
    assert.equal(desk.confirmed.value.size, 0);
    await desk.verify(original);
  }
  assert.equal(reads.length, 3);
  assert.deepEqual(calls, ["按号查"]);
});

test("本人查证已受理后，同号列表的旧待执行记录不能使状态倒退", async t => {
  const { desk, hooks, item } = setup(t, [claimed]);
  await settle();
  hooks.list = () => [pending];
  await desk.load();
  assert.equal(item().row.state, "CLAIMED");
  assert.equal(desk.history.value[0].state, "CLAIMED");
});

test("R10 确认框打开后，退避查证更新同一待执行项，明确停止仍只发一次", async t => {
  const tick = clock(t);
  const { desk, hooks, calls, item, submit, guard } = setup(t);
  hooks.execute = () => { throw new AuthError("执行待查", 0, "unknown"); };
  hooks.result = () => pending;
  await settle();
  await submit();
  await desk.verify(item());
  const opened = item();
  await tick(1000);
  assert.notEqual(opened, item());
  await Promise.all([desk.stop(opened, guard), desk.stop(opened, guard)]);
  assert.deepEqual(calls, ["登记", "执行", "按号查", "按号查", "查活动项", "停止"]);
  assert.equal(desk.history.value[0].result, "NOT_EXECUTED");
  assert.equal(desk.blocked(path), false);
});

test("R10 点击时查证在途，等原号查清再核对；受理、终态或其他申请不得沿用确认", async t => {
  for (const next of [pending, claimed, changed, "其他申请", "离开"]) {
    const { desk, hooks, calls, item, guard } = setup(t, [pending]);
    await settle();
    const opened = item();
    const wait = Promise.withResolvers();
    hooks.result = () => wait.promise;
    const read = desk.verify(opened);
    const stop = desk.stop(opened, guard);
    assert.deepEqual(calls, ["按号查"]);
    if (next === "其他申请") {
      hooks.list = () => [{ ...pending, operationId: "f".repeat(32) }, changed];
      await desk.load();
    }
    if (next === "离开") guard.current = () => false;
    wait.resolve(typeof next === "string" ? pending : next);
    await Promise.all([read, stop]);
    if (next === pending) {
      assert.deepEqual(calls, ["按号查", "查活动项", "停止"]);
      assert.equal(item(), undefined);
    } else {
      assert.deepEqual(calls, ["按号查"]);
      if (next === "其他申请") assert.equal(item().row.operationId, "f".repeat(32));
      if (next === claimed) assert.equal(item().row.state, "CLAIMED");
      if (next === changed) assert.equal(item(), undefined);
      if (next !== "离开") assert.match(desk.notice.value, /停止.*未发出|本次已/);
    }
  }
});

test("R10 活动项核对时关闭办理记录，未发停止也不放开冲突命令", async t => {
  const { desk, hooks, calls, item, guard } = setup(t, [pending]);
  await settle();
  const active = hooks.active;
  hooks.active = () => { guard.current = () => false; return active(); };
  await desk.stop(item(), guard);
  assert.deepEqual(calls, ["查活动项"]);
  assert.equal(desk.blocked(path), true);
  assert.ok(!item().sending);
  assert.match(desk.notice.value, /停止.*未发出/);
});

test("停止前核对当前活动号和状态，发生变化只查证，停止响应异常仅回读", async t => {
  for (const problem of ["换号", "已受理", "坏回执"]) {
    const { desk, guard, calls, hooks, item } = setup(t, [pending]);
    await settle();
    const row = problem === "已受理" ? claimed : { ...pending, operationId: "f".repeat(32) };
    if (problem !== "坏回执") hooks.active = () => ({ receipt: row, credential: "e".repeat(144) });
    hooks.seal = () => changed;
    hooks.result = () => claimed;
    await desk.stop(item(), guard);
    assert.deepEqual(calls, problem === "坏回执" ? ["查活动项", "停止", "按号查"] : ["查活动项", "按号查"]);
    assert.equal(item().row.state, "CLAIMED");
  }
});

test("同号方向反转、登记或受理时刻变化不能沿用停止确认，明确失权或身份切换立即失效", async t => {
  for (const bad of [{ action: "ASSIGN_ROLE" }, { claimedAt: "2027-01-01T02:00:01" },
    { createdAt: "2027-01-01T01:59:59", expiresAt: "2027-01-01T02:04:59" }]) {
    const { desk, guard, hooks, item, auth, calls } = setup(t, [claimed]);
    await settle();
    const opened = item();
    assert.ok(desk.canStop(opened));
    hooks.active = () => ({ receipt: { ...claimed, ...bad }, credential: "e".repeat(144) });
    hooks.result = () => claimed;
    await desk.stop(opened, guard);
    assert.deepEqual(calls, ["查活动项", "按号查"]);
    assert.ok(desk.blocked(path));
    auth.checkingAccess = true;
    assert.equal(desk.canStop(opened), false);
    auth.checkingAccess = false;
    auth.account.userId = "2";
    assert.equal(desk.canStop(opened), false);
    auth.context.permissions = [];
    await desk.stop(opened, guard);
    assert.deepEqual(calls, ["查活动项", "按号查"]);
  }
});

test("活动项或写锁等待期间同号进入已受理，不能发出旧停止或恢复更早状态", async t => {
  for (const waitForLock of [false, true]) {
    const { desk, guard, hooks, item, calls, auth } = setup(t, [pending]);
    await settle();
    const opened = item();
    const stageChange = async () => {
      hooks.list = () => [claimed];
      await desk.load();
    };
    hooks.result = () => claimed;
    let maySend;
    if (waitForLock) {
      auth.requests.grantWrite = async (_method, _url, _body, check) => {
        await stageChange();
        maySend = check.canSend();
        throw new AuthError("检查未通过", 0, "preflight");
      };
    } else {
      const read = hooks.active;
      hooks.active = async () => { await stageChange(); return read(); };
    }
    await desk.stop(opened, guard);
    if (waitForLock) assert.equal(maySend, false);
    assert.equal(desk.canStop(opened), false);
    assert.equal(item().row.state, "CLAIMED");
    assert.ok(desk.blocked(path));
    assert.deepEqual(calls, ["查活动项", "按号查"]);
  }
});

for (const [opened, next, final] of [[pending, pending, stopped], [claimed, claimed, sealed], [pending, claimed, sealed]]) {
  test("停止回执未知后保留原号，自动查证与刷新不引导重发 " + opened.state + " → " + next.state, async t => {
    const { desk, hooks, calls, guard, item } = setup(t, [opened]);
    await settle();
    desk.visible.value = true;
    hooks.active = () => ({ receipt: opened, credential: "e".repeat(144) });
    hooks.seal = () => { throw new AuthError("中断", 0, "unknown"); };
    hooks.result = () => next;
    const original = item();
    const uncertain = () => {
      assert.equal(item().row.state, next.state);
      assert.equal(desk.blocked(path), true);
      assert.match(item().hint, /停止结果待核对/);
      assert.doesNotMatch(desk.notice.value + (desk.rowNote.value?.text || ""), /保留或停止|尝试停止/);
      assert.equal(desk.canStop(item()), false);
    };
    await desk.stop(original, guard);
    uncertain();
    await desk.stop(original, guard);
    await desk.stop(item(), guard);
    hooks.list = () => [next];
    desk.visible.value = false;
    await desk.load();
    desk.visible.value = true;
    uncertain();
    assert.deepEqual(calls, ["查活动项", "停止", "按号查"]);
    await desk.verify(item());
    assert.equal(desk.canStop(original), false);
    assert.ok(desk.canStop(item()));
    assert.match(item().hint, /上次停止.*未确认/);
    assert.equal(desk.blocked(path), true);
    hooks.result = () => final;
    await desk.verify(item());
    assert.deepEqual(calls, ["查活动项", "停止", "按号查", "按号查", "按号查"]);
    assert.equal(item(), undefined);
    assert.equal(desk.blocked(path), false);
    assert.doesNotMatch(desk.notice.value + (desk.clueHint.value || ""), /停止结果|请勿重新发送/);
    assert.equal(desk.history.value[0].result, final.result);
  });
}

test("停止回读失败或迟到只保护同号，人工重核允许独立新确认，不继承旧确认", async t => {
  const { desk, hooks, calls, guard, item } = setup(t, [pending]);
  await settle();
  desk.visible.value = true;
  hooks.seal = () => { throw new AuthError("中断", 503, "unknown"); };
  hooks.result = () => { throw new AuthError("断网"); };
  await desk.stop(item(), guard);
  assert.match(item().hint, /停止结果待核对/);
  assert.equal(desk.canStop(item()), false);
  hooks.list = () => [];
  await desk.load();
  assert.match(desk.otherPending.value[0].hint, /停止结果待核对/);
  hooks.result = () => pending;
  await desk.verify(item());
  const reviewed = item();
  assert.ok(desk.canStop(reviewed));
  hooks.result = () => { throw new AuthError("断网"); };
  await desk.verify(reviewed);
  assert.equal(desk.canStop(reviewed), false);
  hooks.list = () => [claimed];
  await desk.load();
  hooks.result = () => pending;
  await desk.verify(item());
  assert.equal(item().row.state, "CLAIMED");
  assert.equal(desk.canStop(item()), false);
  hooks.result = () => claimed;
  await desk.verify(item());
  assert.equal(desk.canStop(reviewed), false);
  assert.ok(desk.canStop(item()));
  hooks.active = () => ({ receipt: claimed, credential: "f".repeat(144) });
  hooks.seal = () => sealed;
  await desk.stop(item(), guard);
  assert.deepEqual(calls, ["查活动项", "停止", "按号查", "按号查", "按号查", "按号查", "按号查", "查活动项", "停止"]);
  assert.equal(desk.history.value[0].result, "SEALED");
  assert.equal(desk.pending.value.size, 0);
});

test("停止回执异常按号区分，同号终态与换人清理，不污染同资源新号或明确拒绝", async t => {
  for (const reason of ["坏回执", "换人", "拒绝"]) {
    const { auth, desk, hooks, calls, guard, item } = setup(t, [pending]);
    await settle();
    desk.visible.value = true;
    hooks.seal = () => {
      if (reason === "拒绝") throw new AuthError("状态变化", 409, "rejected");
      return changed;
    };
    hooks.result = () => pending;
    await desk.stop(item(), guard);
    assert.deepEqual(calls, ["查活动项", "停止", "按号查"]);
    if (reason === "拒绝") {
      assert.doesNotMatch(desk.notice.value, /停止结果待核对|未发出/);
      assert.ok(desk.canStop(item()));
      continue;
    }
    assert.match(item().hint, /停止结果待核对/);
    if (reason === "换人") {
      auth.account.userId = "2";
      assert.equal(desk.pending.value.size, 0);
    } else {
      const another = { ...pending, operationId: "f".repeat(32) };
      hooks.list = () => [another, stopped];
      await desk.load();
      assert.equal(item().row.operationId, another.operationId);
      assert.ok(desk.canStop(item()));
    }
    assert.doesNotMatch(desk.notice.value + (desk.clueHint.value || ""), /停止结果|请勿重新发送/);
  }
});

test("独立停止在途变为已受理，不能沿用待执行的人工核对", async t => {
  const { desk, hooks, item, guard, calls } = setup(t, [pending]);
  await settle();
  desk.visible.value = true;
  hooks.seal = () => { throw new AuthError("中断", 0, "unknown"); };
  hooks.result = () => pending;
  await desk.stop(item(), guard);
  await desk.verify(item());
  const reviewed = item();
  assert.ok(desk.canStop(reviewed));
  const active = hooks.active;
  hooks.active = async () => {
    hooks.list = () => [claimed];
    await desk.load();
    return active();
  };
  hooks.result = () => claimed;
  await desk.stop(reviewed, guard);
  assert.deepEqual(calls, ["查活动项", "停止", "按号查", "按号查", "查活动项", "按号查"]);
  assert.equal(item().row.state, "CLAIMED");
  assert.equal(desk.canStop(reviewed), false);
  assert.equal(desk.canStop(item()), false);
  assert.match(item().hint, /停止结果待核对/);
  await desk.verify(item());
  assert.ok(desk.canStop(item()));
  assert.equal(desk.canStop(reviewed), false);
});

test("主动查证页外原申请，按停止号显示目标，翻页后撤下", async t => {
  const { desk, hooks, item, guard } = setup(t, [pending]);
  await settle();
  desk.visible.value = true;
  hooks.seal = () => { throw new AuthError("断网", 0, "unknown"); };
  hooks.result = () => pending;
  await desk.stop(item(), guard);
  hooks.search = query => exactResult(query, 0, []);
  await desk.applyFilter({ action: "ASSIGN_ROLE" }, true);
  assert.equal(desk.history.value.length, 0);
  assert.equal(desk.otherPending.value[0].row.operationId, pending.operationId);
  assert.equal(desk.rowNote.value, undefined);
  await desk.verify(item());
  assert.equal(desk.rowNote.value?.id, pending.operationId);
  assert.match(desk.rowNote.value.text, /账户 ID 14.*角色 ID 7/);
  const slow = Promise.withResolvers();
  hooks.result = () => slow.promise;
  const work = desk.verify(item());
  await desk.readExact();
  slow.resolve(pending);
  await work;
  assert.equal(desk.rowNote.value, undefined);
});

test("同号开始新处置或读到终态，撤下原停止未发或拒绝提示，保留其他反馈", async t => {
  for (const reason of ["未发出", "未获准"]) for (const result of ["查清", "新处置", "无关提示"]) {
    const { desk, hooks, item, guard } = setup(t, [pending]);
    await settle();
    desk.visible.value = true;
    const active = hooks.active;
    hooks.result = () => pending;
    if (reason === "未发出") hooks.active = () => { throw new AuthError("断网"); };
    else hooks.seal = () => { throw new AuthError("已拒绝", 409, "rejected"); };
    await desk.stop(item(), guard);
    assert.match(desk.notice.value, new RegExp(reason));
    if (result === "无关提示") desk.notice.value = "请核实其他办理。";
    if (result === "新处置") {
      hooks.active = active;
      hooks.seal = () => { throw new AuthError("中断", 0, "unknown"); };
      await desk.stop(item(), guard);
      assert.match(item().hint, /停止结果待核对/);
    } else {
      hooks.result = () => stopped;
      await desk.verify(item());
    }
    assert.equal(desk.notice.value, result === "无关提示" ? "请核实其他办理。" : "");
  }
});

test("停止响应遗失后只查原号。小页已查清终态时不再同时提示结果待核", async t => {
  for (const [row, result] of [[pending, stopped], [claimed, sealed], [claimed, changed]]) {
    const { desk, guard, hooks, item, calls } = setup(t, [row]);
    await settle();
    desk.visible.value = true;
    hooks.active = () => ({ receipt: row, credential: "e".repeat(144) });
    hooks.seal = () => { throw new AuthError("中断", 0, "unknown"); };
    hooks.result = () => result;
    await desk.stop(item(), guard);
    assert.deepEqual(calls, ["查活动项", "停止", "按号查"]);
    assert.equal(desk.history.value[0].result, result.result);
    assert.doesNotMatch(desk.notice.value, /待核对/);
    assert.equal(desk.pending.value.size, 0);
  }
});

test("同一终态号在刷新或复查时返回另一种结果，不能把相同状态误认为回执一致", async t => {
  const { desk, hooks } = setup(t, [changed]);
  await settle();
  desk.visible.value = true;
  hooks.list = () => [sealed];
  await desk.load();
  assert.ok(desk.error.value);
  assert.equal(desk.total.value, undefined);
  assert.equal(desk.history.value[0].result, "CHANGED");
  hooks.list = () => [changed];
  await desk.load();
  assert.equal(desk.total.value, 1);
  hooks.result = () => sealed;
  await desk.verify({ target, row: desk.history.value[0] });
  assert.match(desk.rowNote.value.text, /不一致/);
  assert.equal(desk.total.value, undefined);
  assert.equal(desk.history.value[0].result, "CHANGED");
});

for (const [record, instruction] of [
  [pending, "可保留或停止本次申请，请勿重提。"],
  [claimed, "可稍后再查或尝试停止，请勿重提。"]
]) {
  test("主动核对按原回执区分保留申请与尝试停止 · " + record.state, async t => {
    const { desk, hooks, calls, item } = setup(t, [record]);
    await settle();
    hooks.result = () => record;
    desk.visible.value = true;
    await desk.verify(item());
    assert.deepEqual(desk.rowNote.value, { id: record.operationId, text: "已核对。" + instruction });
    desk.visible.value = false;
    await desk.verify(item());
    assert.equal(desk.notice.value, outcome(record) + "。" + instruction);
    assert.ok(desk.blocked(path));
    assert.deepEqual(calls, ["按号查", "按号查"]);
  });
}

test("明确停止先核原项，待执行和已受理分别报告未执行与封存", async t => {
  for (const [row, final] of [[pending, stopped], [claimed, sealed]]) {
    const { desk, guard, calls, hooks, item } = setup(t, [row]);
    hooks.active = () => ({ receipt: row, credential: "e".repeat(144) });
    hooks.seal = () => final;
    await settle();
    await desk.stop(item(), guard);
    assert.deepEqual(calls, ["查活动项", "停止"]);
    assert.equal(desk.history.value[0].result, final.result);
    assert.equal(desk.blocked(path), false);
  }
});

test("窗口按原号核对待办，原行更新不重复公告，不移动相邻回执，再查终态不触发重读", async t => {
  const other = { ...pending, operationId: "c".repeat(32), target: { ...target.target, subjectId: "19", permissionId: null } };
  const { desk, hooks, item, calls } = setup(t, [other, pending]);
  await settle();
  desk.visible.value = true;
  await desk.verify(item());
  assert.equal(desk.pending.value.size, 1);
  assert.equal(item(), undefined);
  assert.deepEqual(desk.history.value, [other, changed]);
  assert.equal(desk.notice.value, "");
  const revision = desk.revision.value;
  const closed = { row: changed, target };
  await desk.verify(closed);
  assert.deepEqual(desk.history.value, [other, changed]);
  assert.equal(desk.notice.value, "");
  assert.equal(desk.revision.value, revision);
  assert.deepEqual(desk.rowNote.value, { id: changed.operationId, text: "已复查，回执与原办理记录一致。" });
  hooks.result = () => { throw new Error("断网"); };
  await desk.verify(closed);
  assert.match(desk.rowNote.value.text, /未取得结果/);
  assert.equal(desk.history.value[1].result, "CHANGED");
  assert.equal(desk.notice.value, "");
  assert.deepEqual(calls, ["按号查", "按号查", "按号查"]);
  desk.visible.value = false;
  assert.equal(desk.rowNote.value, undefined);
});

test("翻页期间旧回执核对返回，不插入新页或污染新页提示", async t => {
  const { desk, hooks, calls } = setup(t, fullPage(changed));
  await settle();
  desk.visible.value = true;
  const slow = Promise.withResolvers();
  hooks.result = () => slow.promise;
  const work = desk.verify({ row: changed, target });
  hooks.list = () => [lastPage];
  await desk.load(2);
  slow.resolve(changed);
  await work;
  assert.equal(desk.page.value, 2);
  assert.deepEqual(desk.history.value, [lastPage]);
  assert.equal(desk.rowNote.value, undefined);
  assert.equal(desk.notice.value, "");
  assert.deepEqual(calls, ["按号查"]);
});

test("在其他页收到待办终态后，返回首页成功读取时收起返回提示", async t => {
  const { desk, hooks, item, calls } = setup(t, fullPage(pending));
  await settle();
  desk.visible.value = true;
  const slow = Promise.withResolvers();
  hooks.result = () => slow.promise;
  const work = desk.verify(item());
  hooks.list = () => [lastPage];
  await desk.load(2);
  slow.resolve(changed);
  await work;
  assert.deepEqual(desk.history.value, [lastPage]);
  assert.match(desk.notice.value, /请返回首页核对/);
  hooks.list = () => { throw new Error("离线"); };
  await desk.load();
  assert.equal(desk.page.value, 2);
  assert.match(desk.notice.value, /请返回首页核对/);
  hooks.list = () => [changed];
  await desk.load();
  assert.deepEqual(desk.history.value, [changed]);
  assert.equal(desk.notice.value, "");
  assert.deepEqual(calls, ["按号查"]);
});

test("只有可见下一条才续页，翻页只带可见页尾，刷新保留位置，换人清除", async t => {
  const { desk, auth, hooks } = setup(t, fullPage(changed));
  await settle();
  const anchor = "C" + (19).toString(16).padStart(32, "0");
  const sent = [];
  hooks.list = (_signal, headers) => { sent.push(headers); return [lastPage]; };
  assert.ok(desk.hasNext.value);
  await desk.load(3);
  await desk.load(2);
  assert.equal(desk.page.value, 2);
  assert.equal(desk.hasNext.value, false);
  await desk.load(3);
  await desk.load(2);
  assert.deepEqual(sent, [{ "X-Grant-After": anchor }, { "X-Grant-After": anchor }]);
  assert.equal(desk.labels.value.size, 1);
  auth.canAccess = false;
  assert.equal(desk.labels.value.size, 0);
  assert.equal(desk.page.value, 1);
  assert.equal(desk.history.value.length, 0);
});

test("续页失权或数据变化直接回到首页，禁止重复落入空页", async t => {
  for (const stale of [true, false]) {
    const { desk, hooks, calls } = setup(t, fullPage(changed));
    await settle();
    let requests = 0;
    hooks.list = (_signal, headers) => {
      requests++;
      if (!headers) return [lastPage];
      if (stale) return readData(409, {
        code: "REFERENCE_GRANT_CHANGED", message: "办理状态已变化，请重新核对。", data: null
      }, OPS + "/history");
      return [];
    };
    await desk.load(2);
    assert.equal(desk.page.value, 1);
    assert.deepEqual(desk.history.value, [lastPage]);
    assert.equal(desk.hasNext.value, false);
    assert.match(desk.notice.value, /已返回第一页/);
    assert.equal(requests, 2);
    assert.deepEqual(calls, []);
  }
});

test("收紧历史续页错误不改变授予预览和执行的停用拒绝语义", () => {
  const resource = "/admin/grants/v1/users/2/roles/1";
  const rejection = { code: "REFERENCE_POLICY_CONFLICT", message: "账户已停用，无法授予角色。", data: null };
  assert.ok(stoppedAssignment(responseError(resource + "/impact", 409, rejection)));
  assert.ok(stoppedAssignment(responseError(resource, 409, rejection, undefined, "put")));
  assert.ok(!stoppedAssignment(responseError(OPS + "/history", 409, rejection)));
});

test("历史续页仅接受只读入口的稳定冲突码及消息，不能用其他原因重定位", () => {
  const body = { code: "REFERENCE_GRANT_CHANGED", message: "办理状态已变化，请重新核对。", data: null };
  const reason = (payload, method) => responseError(OPS + "/history", 409, payload, undefined, method).code;
  assert.equal(reason(body), body.code);
  assert.equal(reason({ ...body, message: "不可信" }), "");
  assert.equal(reason({ ...body, data: {} }), "");
  assert.equal(reason({ ...body, code: "REFERENCE_GRANT_ACTIVE", message: "该目标有未决办理，请先核对或联系值守人员。" }), "");
  assert.equal(reason(body, "post"), "");
});

test("丢执行回执且列表暂不可用，退避结束仍有原号入口，核实后只重读一遍首页取登记名", async t => {
  const tick = clock(t);
  const { desk, hooks, submit, calls } = setup(t);
  await settle();
  hooks.execute = () => { throw new AuthError("待查", 0, "unknown"); };
  hooks.result = hooks.list = () => { throw new AuthError("稍后核对", 503); };
  await submit();
  for (const delay of [1000, 2000, 4000, 8000]) await tick(delay);
  desk.visible.value = true;
  await desk.load();
  assert.ok(desk.error.value);
  assert.equal(desk.unlisted.value.length, 1);
  assert.equal(desk.unlisted.value[0].row.operationId, pending.operationId);
  hooks.result = () => changed;
  let reads = 0;
  hooks.list = () => {
    reads++;
    const first = pageOf([changed]);
    Object.assign(first.items[0], { roleName: "登记时名称", roleCode: "OPERATOR" });
    return first;
  };
  await desk.verify(desk.unlisted.value[0]);
  await settle();
  assert.equal(reads, 1);
  assert.equal(desk.labels.value.get(changed.operationId).roleName, "登记时名称");
  assert.equal(desk.unlisted.value.length, 0);
  assert.ok(!desk.blocked(path));
  assert.deepEqual(calls, ["登记", "执行", ...Array(5).fill("按号查")]);
});

test("旧号未在首页且同目标另有新号，两条线索各自核实，原号核对不会清除新占用", async t => {
  const { desk, hooks, submit, calls } = setup(t, [claimed]);
  await settle();
  const newer = { ...pending, operationId: "d".repeat(32) };
  hooks.list = () => fullPage(newer);
  await desk.load();
  desk.visible.value = true;
  assert.equal(desk.pending.value.size, 2);
  assert.deepEqual(desk.history.value[0], newer);
  assert.deepEqual(desk.unlisted.value.map(item => item.row.operationId), [pending.operationId]);
  const wait = Promise.withResolvers();
  hooks.result = () => wait.promise;
  const work = desk.verify(desk.unlisted.value[0]);
  assert.equal(desk.checking.value.get(path), pending.operationId);
  assert.notEqual(desk.checking.value.get(path), newer.operationId);
  wait.resolve(changed);
  await work;
  await settle();
  assert.equal(desk.pending.value.size, 1);
  assert.deepEqual(desk.pending.value.get(newer.operationId).row, newer);
  assert.equal(desk.checking.value.size, 0);
  assert.equal(desk.unlisted.value.length, 0);
  assert.equal(desk.history.value[0].operationId, newer.operationId);
  await submit();
  assert.ok(desk.blocked(path));
  assert.deepEqual(calls, ["按号查"]);
});

test("旧登记键与同资源在其他窗口的新号同时存在，原键得到终态也不认领新号", async t => {
  const { desk, submit, hooks, calls } = setup(t);
  await settle();
  hooks.register = () => { throw new AuthError("待核对", 0, "unknown"); };
  const newer = { ...pending, operationId: "d".repeat(32) };
  await submit();
  hooks.list = () => [newer];
  await desk.load();
  assert.ok(desk.pending.value.has(newer.operationId));
  assert.equal(desk.unlisted.value.length, 1);
  assert.equal(desk.unlisted.value[0].row, undefined);
  await desk.verify(desk.unlisted.value[0]);
  assert.deepEqual([...desk.pending.value.keys()], [newer.operationId]);
  assert.ok(desk.blocked(path));
  assert.deepEqual(calls, ["登记", "按登记键查"]);
});

for (const scene of ["登记键换页", "反向新号", "他号终态", "有效终态", "同号不符", "同号终态冲突", "登记响应"]) {
  test("登记键查证或登记返回前列表已换页，不倒退、不认领同目标其他申请 · " + scene, async t => {
    const { auth, desk, hooks, submit, calls } = setup(t);
    auth.context.permissions.push("user:read");
    await settle();
    const wait = Promise.withResolvers();
    const registration = scene === "登记响应";
    const register = hooks.register;
    hooks.register = async body => {
      if (!registration) throw new AuthError("待核对", 0, "unknown");
      await wait.promise;
      return register(body);
    };
    hooks.result = () => wait.promise;
    let rows = [];
    const reads = [];
    hooks.search = query => {
      reads.push(query);
      return exactResult(query, rows.length, pageOf(rows).items);
    };
    await desk.openHistory();
    const sent = submit();
    if (!registration) await sent;
    const draft = desk.pending.value.get(path);
    assert.ok(draft && !draft.row && desk.blocked(path));
    const lookup = registration ? sent : desk.verify(draft);
    const unrelated = { ...stopped, operationId: "c".repeat(32) };
    const newer = { ...pending, operationId: "d".repeat(32), action: "ASSIGN_ROLE" };
    if (scene === "他号终态" || scene === "有效终态") rows = [unrelated];
    else if (scene === "同号不符") rows = [{ ...stopped, createdAt: "2027-01-01T01:59:59", expiresAt: "2027-01-01T02:04:59" }];
    else rows = [stopped];
    await desk.readExact();
    assert.deepEqual(desk.history.value, rows);
    assert.equal(desk.pending.value.get(path), draft);
    if (scene === "同号终态冲突") {
      // 同屏矛盾先由整页校验拒绝，旧明细和数量都不可保留。
      rows = [changed];
      await desk.readExact();
      assert.match(desk.error.value, /未能核清/);
      assert.deepEqual(desk.history.value, []);
      assert.equal(desk.statistics.value, undefined);
      assert.equal(desk.pending.value.get(path), draft);
      // 离开原页后仍需记得本次查证期间已见的终态。反复切页不能抹掉冲突。
      for (const page of [[changed], [], [stopped]]) {
        rows = page;
        await desk.readExact();
        assert.deepEqual(desk.history.value, rows);
        assert.equal(desk.pending.value.get(path), draft);
      }
    }
    rows = scene === "反向新号" ? [newer] : [];
    await desk.readExact();
    assert.equal(desk.pending.value.get(path), draft);
    wait.resolve(scene === "有效终态" ? changed : pending);
    await lookup;
    assert.equal(reads.length, scene === "同号终态冲突" ? 7 : 3);
    assert.deepEqual(calls, registration ? ["登记"] : ["登记", "按登记键查"]);
    assert.deepEqual(desk.history.value, rows);
    if (scene === "同号不符" || scene === "同号终态冲突") {
      assert.ok(desk.pending.value.has(path) && desk.blocked(path));
      assert.equal(desk.confirmed.value.size, 0);
      hooks.result = () => changed;
      await desk.verify(desk.pending.value.get(path));
      assert.deepEqual(calls, ["登记", "按登记键查", "按登记键查"]);
      assert.ok(!desk.blocked(path));
      assert.match(desk.confirmed.value.get(changed.operationId), /本次已解除角色/);
    } else if (scene === "他号终态") {
      assert.deepEqual([...desk.pending.value.keys()], [pending.operationId]);
      assert.equal(desk.confirmed.value.size, 0);
      assert.ok(desk.blocked(path));
    } else {
      assert.deepEqual([...desk.pending.value.keys()], rows.map(row => row.operationId));
      assert.equal(desk.blocked(path), !!rows.length);
      if (rows.length) assert.deepEqual(desk.pending.value.get(newer.operationId).row, newer);
      assert.match(desk.confirmed.value.get(pending.operationId), scene === "有效终态" ? /本次已解除角色/ : /本次未执行/);
    }
  });
}

test("关窗优先说明尚未核实的申请，不用较早已核对的提示遮蔽登记未知", async t => {
  const { desk, hooks, item, guard, calls } = setup(t, [pending]);
  await settle();
  hooks.search = query => exactResult(query, 0, []);
  await desk.openHistory();
  hooks.result = () => pending;
  await desk.verify(item());
  assert.match(desk.clueHint.value, /已核对/);
  const other = targetFor("/admin/users/14/roles/8", false);
  hooks.register = () => { throw new AuthError("待核对", 0, "unknown"); };
  await desk.submit(other, { ...withdraw, resource: other.resource }, "", guard);
  desk.visible.value = false;
  assert.equal(desk.pending.value.size, 2);
  assert.match(desk.clueHint.value, /登记结果待核对.*勿重复提交/);
  assert.ok(desk.blocked(path) && desk.blocked(other.resource));
  assert.deepEqual(calls, ["按号查", "登记"]);
});

test("登记键查证期间当前列表同号却指向另一对象，保留原键与占用，先核对再释放", async t => {
  const { desk, hooks, submit, calls } = setup(t);
  await settle();
  hooks.register = () => { throw new AuthError("待核对", 0, "unknown"); };
  await submit();
  const wait = Promise.withResolvers();
  hooks.result = () => wait.promise;
  const job = desk.verify(desk.pending.value.get(path));
  const other = { ...stopped, target: { ...stopped.target, roleId: "8" } };
  hooks.list = () => [other];
  await desk.load();
  wait.resolve(pending);
  await job;
  assert.ok(desk.blocked(path) && desk.pending.value.has(path));
  assert.equal(desk.revision.value, undefined);
  assert.deepEqual(desk.history.value, [other]);
  assert.equal(desk.confirmed.value.size, 0);
  hooks.list = () => [];
  await desk.load();
  hooks.result = () => stopped;
  await desk.verify(desk.pending.value.get(path));
  assert.ok(!desk.blocked(path));
  assert.deepEqual(calls, ["登记", "按登记键查", "按登记键查"]);
});

test("第二页离开后重进首读断线，刷新只从首页恢复，不用后页解锁", async t => {
  const { desk, hooks, location } = setup(t, fullPage(changed));
  await settle();
  hooks.list = () => [lastPage];
  await desk.load(2);
  assert.equal(desk.page.value, 2);
  hooks.list = () => { throw new AuthError("稍后核对", 503); };
  location.value = "角色";
  await settle();
  assert.equal(desk.page.value, 1);
  assert.equal(desk.hasNext.value, false);
  assert.equal(desk.history.value.length, 0);
  assert.ok(desk.blocked(path));
  const sent = [];
  hooks.list = (_signal, headers) => { sent.push(headers); return [changed]; };
  await desk.load(desk.page.value);
  assert.deepEqual(sent, [undefined]);
  assert.equal(desk.ready.value, true);
  assert.equal(desk.error.value, "");
});

test("上页较早登记的未决在本窗口办结，向后翻页前按新排序重新定位", async t => {
  const old = { ...pending, createdAt: "2027-01-01T01:57:00", expiresAt: "2027-01-01T02:02:00" };
  const done = { ...changed, createdAt: old.createdAt, expiresAt: old.expiresAt };
  const { desk, hooks, item, calls } = setup(t, fullPage(old));
  await settle();
  desk.visible.value = true;
  const pages = [];
  hooks.result = () => done;
  hooks.list = (_signal, headers) => {
    pages.push(headers);
    return headers ? [done] : fullPage(lastPage);
  };
  await desk.verify(item());
  await settle();
  assert.deepEqual(pages, [undefined]);
  assert.equal(desk.history.value[0].operationId, lastPage.operationId);
  assert.match(desk.notice.value, /已按最新顺序/);
  await desk.load(2);
  assert.deepEqual(desk.history.value, [done]);
  assert.equal(desk.notice.value, "");
  assert.deepEqual(calls, ["按号查"]);
});

test("登记已知、执行在途时打开历史只有同一未决，查证、停止和再提交都不得另发请求", async t => {
  const { desk, submit, hooks, item, calls, guard } = setup(t);
  await settle();
  const execution = Promise.withResolvers();
  hooks.execute = () => execution.promise;
  const sent = submit();
  await settle();
  desk.visible.value = true;
  hooks.list = () => [claimed];
  await desk.load();
  assert.equal(desk.unlisted.value.length, 0);
  assert.deepEqual([...desk.pending.value.keys()], [pending.operationId]);
  assert.ok(desk.sending(path));
  await desk.verify(item());
  await desk.stop(item(), guard);
  await submit();
  assert.deepEqual(calls, ["登记", "执行"]);
  execution.resolve(changed);
  await sent;
  assert.ok(!desk.blocked(path));
  assert.deepEqual(desk.history.value, [changed]);
  assert.deepEqual(calls, ["登记", "执行"]);
});

test("执行响应丢失前已在列表见到同号终态，不恢复陈旧未决", async t => {
  const { desk, submit, hooks, calls } = setup(t);
  await settle();
  const execution = Promise.withResolvers();
  hooks.execute = () => execution.promise;
  const sent = submit();
  await settle();
  desk.visible.value = true;
  hooks.list = () => fullPage(changed);
  await desk.load();
  assert.equal(desk.pending.value.get(changed.operationId).row.state, "CLOSED");
  hooks.list = () => [lastPage];
  await desk.load(2);
  execution.reject(new AuthError("执行结果未知", 0, "unknown"));
  await sent;
  assert.equal(desk.pending.value.size, 0);
  assert.equal(desk.sending(path), false);
  assert.deepEqual(desk.history.value, [lastPage]);
  assert.deepEqual([...desk.confirmed.value.keys()], [changed.operationId]);
  assert.deepEqual(calls, ["登记", "执行"]);
});

test("单号已查到成功、自动补列表暂时不可用，仍保留已确认的结果", async t => {
  const { desk, hooks, item, calls } = setup(t, [claimed]);
  await settle();
  desk.visible.value = true;
  hooks.list = () => [];
  await desk.load();
  const reread = Promise.withResolvers();
  hooks.list = () => reread.promise;
  await desk.verify(item());
  assert.equal(desk.loading.value, true);
  desk.visible.value = false;
  assert.match(desk.confirmed.value.get(changed.operationId), /本次已解除角色/);
  reread.reject(new AuthError("服务暂不可用", 503));
  await settle();
  assert.match(desk.error.value, /刷新列表/);
  assert.doesNotMatch(desk.error.value, /配套升级/);
  assert.equal(desk.pending.value.size, 0);
  assert.ok(!desk.blocked(path));
  desk.visible.value = true;
  await desk.load();
  assert.match(desk.confirmed.value.get(changed.operationId), /本次已解除角色/);
  assert.match(desk.error.value, /刷新列表/);
  hooks.list = () => [changed];
  await desk.load();
  assert.equal(desk.confirmed.value.size, 0);
  assert.deepEqual(desk.history.value, [changed]);
  assert.deepEqual(calls, ["按号查"]);
});

test("续页定位被丢弃时不能把原页显示为第二页，恢复后可以继续", async t => {
  const { desk, hooks } = setup(t, fullPage(changed));
  await settle();
  await desk.load(2);
  assert.equal(desk.page.value, 1);
  assert.equal(desk.history.value.length, 20);
  assert.match(desk.error.value, /未能定位/);
  hooks.list = () => [lastPage];
  await desk.load(2);
  assert.equal(desk.page.value, 2);
  assert.deepEqual(desk.history.value, [lastPage]);
  assert.equal(desk.error.value, "");
});

test("第三页被代理错返首页也要提示，不能把首页再次留作后续位置", async t => {
  const { desk, hooks } = setup(t, fullPage(changed));
  await settle();
  const second = Array.from({ length: 20 }, (_, i) =>
    ({ ...changed, operationId: (i + 24).toString(16).padStart(32, "0") }));
  hooks.list = () => pageOf(second, true);
  await desk.load(2);
  hooks.list = () => fullPage(changed);
  await desk.load(3);
  assert.equal(desk.page.value, 2);
  assert.deepEqual(desk.history.value, second);
  assert.match(desk.error.value, /未能定位/);
});

test("A 版只在单次完整首页确认总数，窗口线索、单号改动、重读和失败不计", async t => {
  const { desk, hooks, item } = setup(t);
  await settle();
  assert.equal(desk.pageCount.value, 0);
  assert.equal(desk.total.value, 0);
  hooks.list = () => ({ ...fullPage(pending), hasNext: false });
  await desk.load();
  assert.equal(desk.total.value, 20);
  hooks.list = () => [];
  await desk.load();
  assert.equal(desk.pageCount.value, 0);
  assert.equal(desk.unlisted.value.length, 1);
  assert.equal(desk.total.value, undefined);
  hooks.list = () => [pending];
  await desk.load();
  assert.equal(desk.total.value, 1);
  desk.visible.value = true;
  await desk.verify(item());
  assert.equal(desk.history.value[0].state, "CLOSED");
  assert.equal(desk.pageCount.value, undefined);
  assert.equal(desk.total.value, undefined);
  hooks.list = () => [changed];
  await desk.load();
  assert.equal(desk.total.value, 1);
  hooks.list = () => { throw new Error("暂不可用"); };
  const work = desk.load();
  assert.equal(desk.requestedPage.value, 1);
  assert.equal(desk.total.value, undefined);
  await work;
  assert.equal(desk.pageCount.value, undefined);
  assert.equal(desk.total.value, undefined);
  assert.ok(desk.ready.value && desk.error.value);
  assert.deepEqual(desk.history.value, [changed]);
});

test("A 版只回读有依据的前缀，回访后丢弃更远位置，换权前发出的请求不得污染新列表", async t => {
  const pages = Array.from({ length: 4 }, (_, n) => pageOf(Array.from({ length: n === 3 ? 1 : 20 },
    (_, i) => ({ ...changed, operationId: (20 * n + i + 1).toString(16).padStart(32, "0") })), n < 3));
  const { desk, auth, hooks, calls } = setup(t, pages[0]);
  await settle();
  const tails = pages.slice(0, 3).map(p => "C" + p.items.at(-1).receipt.operationId);
  const seen = [];
  hooks.list = (_, headers) => {
    const cursor = headers?.["X-Grant-After"];
    seen.push(cursor);
    return pages[tails.indexOf(cursor) + 1];
  };
  for (const n of [0, -1, 1.5, NaN, 3, Number.MAX_SAFE_INTEGER + 1]) await desk.load(n);
  assert.deepEqual(seen, []);
  for (const n of [2, 3, 4]) {
    await desk.load(n);
    assert.equal(desk.page.value, n);
    assert.equal(desk.pageCount.value, n === 4 ? 1 : 20);
    assert.equal(desk.total.value, undefined);
  }
  await desk.load(2);
  await desk.load(4);
  assert.deepEqual(seen, [...tails, tails[0]]);
  assert.equal(desk.page.value, 2);
  const slow = Promise.withResolvers();
  hooks.list = (_, headers) => headers ? slow.promise : [];
  const later = desk.load(3);
  auth.context.permissions.push("user:read");
  await settle();
  slow.resolve(pages[2]);
  await later;
  assert.equal(desk.total.value, 0);
  assert.equal(desk.page.value, 1);
  assert.equal(desk.hasNext.value, false);
  assert.equal(desk.history.value.length + desk.labels.value.size, 0);
  assert.deepEqual(calls, []);
});

test("A 版自动回首页失败不能预告成功，重试不带旧定位，明确失权后撤下统计", async t => {
  const { desk, hooks, calls } = setup(t, fullPage(changed));
  await settle();
  let first = 0;
  hooks.list = (_, headers) => {
    if (headers) return [];
    if (++first === 1) throw new Error("首页断线");
    return [lastPage];
  };
  await desk.load(2);
  assert.ok(desk.error.value);
  assert.doesNotMatch(desk.notice.value, /已返回/);
  assert.equal(desk.pageCount.value, undefined);
  assert.equal(desk.hasNext.value, false);
  assert.equal(desk.history.value.length, 0);
  await desk.load(desk.page.value);
  assert.equal(first, 2);
  assert.equal(desk.total.value, 1);
  hooks.list = () => { throw new AuthError("资格已变更", 403); };
  await desk.load();
  assert.equal(desk.total.value, undefined);
  assert.equal(desk.ready.value, false);
  assert.equal(desk.history.value.length, 0);
  assert.deepEqual(calls, []);
});

test("A 版仅向原窗口同一人解释权限变化。换人、失去入口和旧响应不能带出原提示或详情", async t => {
  const { desk, auth, hooks } = setup(t, [pending]);
  await settle();
  desk.visible.value = true;
  const wait = Promise.withResolvers();
  hooks.list = () => wait.promise;
  const previous = desk.load();
  hooks.list = () => [];
  auth.context.permissions = ["role:enable"];
  assert.ok(!desk.visible.value && desk.accessChanged.value);
  await settle();
  wait.resolve([pending]);
  await previous;
  assert.equal(desk.pending.value.size + desk.labels.value.size + desk.history.value.length, 0);
  assert.equal(desk.total.value, 0);
  desk.visible.value = true;
  assert.equal(desk.accessChanged.value, false);
  auth.account.userId = "2";
  assert.ok(!desk.visible.value && !desk.accessChanged.value);
  await settle();
  desk.visible.value = true;
  auth.context.permissions = [];
  assert.ok(!desk.visible.value && !desk.accessChanged.value);
  assert.equal(desk.pageCount.value, undefined);
});

test("A 版单号晚到改变前页顺序时，保留确认和眼前记录，只允许从首页重新定位", async t => {
  const { desk, hooks, item, calls } = setup(t, fullPage(pending));
  await settle();
  desk.visible.value = true;
  const slow = Promise.withResolvers();
  hooks.result = () => slow.promise;
  const check = desk.verify(item());
  const second = pageOf(Array.from({ length: 20 }, (_, i) =>
    ({ ...changed, operationId: (40 + i).toString(16).padStart(32, "0") })), true);
  hooks.list = () => second;
  await desk.load(2);
  slow.resolve(changed);
  await check;
  assert.ok(desk.needsHome.value);
  assert.deepEqual([...desk.confirmed.value.keys()], [changed.operationId]);
  assert.equal(desk.pageCount.value, undefined);
  assert.equal(desk.hasNext.value, false);
  assert.equal(desk.history.value.length, 20);
  const requested = [];
  hooks.list = (_, headers) => { requested.push(headers); return [changed]; };
  await desk.load(2);
  await desk.load(3);
  await desk.load();
  assert.deepEqual(requested, [undefined]);
  assert.equal(desk.needsHome.value, false);
  assert.equal(desk.total.value, 1);
  assert.equal(desk.confirmed.value.size, 0);
  assert.deepEqual(calls, ["按号查"]);
});

test("A 版自动重排断线不能抹掉已核实的结果，关窗重开后按同号收起", async t => {
  const { desk, hooks, item, calls } = setup(t, fullPage(pending));
  await settle();
  desk.visible.value = true;
  hooks.list = () => { throw new Error("补读断线"); };
  await desk.verify(item());
  await settle();
  assert.equal(desk.history.value.length, 0);
  assert.equal(desk.pageCount.value, undefined);
  assert.equal(desk.notice.value, "");
  assert.deepEqual([...desk.confirmed.value.keys()], [changed.operationId]);
  assert.ok(desk.confirmed.value.get(changed.operationId).includes(outcome(changed)));
  desk.visible.value = false;
  desk.visible.value = true;
  hooks.list = () => [lastPage];
  await desk.load();
  assert.deepEqual([...desk.confirmed.value.keys()], [changed.operationId]);
  hooks.list = () => [changed];
  await desk.load();
  assert.equal(desk.confirmed.value.size, 0);
  assert.deepEqual(calls, ["按号查"]);
});

for (const close of [false, true]) test("不同目标按号并行，后发先至与补读故障均不得覆盖已知终态 · " +
    (close ? "翻页关窗再返回" : "弹窗内重排"), async t => {
  const other = { ...pending, operationId: "b".repeat(32), target: { ...pending.target, roleId: "8" } };
  const first = fullPage(pending);
  first.items[1].receipt = other;
  const { desk, auth, hooks, item } = setup(t, first);
  await settle();
  desk.visible.value = true;
  const a = Promise.withResolvers(), b = Promise.withResolvers(), stale = Promise.withResolvers();
  const read = auth.requests.read;
  const ids = [];
  auth.requests.read = (url, ...args) => {
    if (url !== OPS + "/result") return read(url, ...args);
    const id = args.at(-1)["X-Grant-Operation"];
    ids.push(id);
    return id === other.operationId ? b.promise : a.promise;
  };
  const firstRead = desk.verify(item());
  const secondRead = desk.verify(desk.pending.value.get(other.operationId));
  assert.deepEqual(ids, [pending.operationId, other.operationId]);
  if (close) {
    hooks.list = () => [lastPage];
    await desk.load(2);
    desk.visible.value = false;
  }
  hooks.list = () => stale.promise;
  b.resolve({ ...stopped, operationId: other.operationId, target: other.target });
  await secondRead;
  assert.equal(desk.loading.value, !close);
  hooks.list = () => { throw new Error("补读失败"); };
  a.resolve(changed);
  await firstRead;
  stale.resolve(first);
  await settle();
  if (close) {
    desk.visible.value = true;
    await desk.load();
    assert.deepEqual(desk.history.value, [lastPage]);
  } else assert.equal(desk.history.value.length, 0);
  assert.ok(desk.error.value && !desk.loading.value);
  assert.equal(desk.pending.value.size, 0);
  assert.match(desk.confirmed.value.get(other.operationId), /本次未执行/);
  assert.match(desk.confirmed.value.get(other.operationId), /^解除角色 · 本次未执行 · 账户 ID 14 · 角色 ID 8 · /);
  assert.match(desk.confirmed.value.get(pending.operationId), /本次已解除角色/);
  desk.visible.value = false;
  desk.visible.value = true;
  hooks.list = () => [changed];
  await desk.load();
  assert.deepEqual([...desk.confirmed.value.keys()], [other.operationId]);
  assert.equal(desk.pageCount.value, 1);
  assert.equal(desk.total.value, undefined);
  auth.account.userId = "2";
  assert.equal(desk.confirmed.value.size, 0);
});

test("原办理窗口已取得成功响应，深页关窗时不重复挂出待查回执", async t => {
  const { desk, hooks, submit } = setup(t, fullPage({ ...stopped, operationId: "d".repeat(32) }));
  await settle();
  hooks.list = () => [lastPage];
  await desk.load(2);
  assert.deepEqual(await submit(), changed);
  assert.equal(desk.confirmed.value.size, 0);
});

test("回访失败后原申请办结，旧的重试指引取消，其他线索保留且只能从首页恢复", async t => {
  const other = { ...pending, operationId: "b".repeat(32), target: { ...pending.target, roleId: "8" } };
  const first = fullPage(pending);
  first.items[1].receipt = other;
  const { desk, auth, hooks, item } = setup(t, first);
  await settle();
  desk.visible.value = true;
  for (const n of [2, 3, 4]) {
    hooks.list = () => pageOf(Array.from({ length: 20 }, (_, i) =>
      ({ ...changed, operationId: (20 * n + i).toString(16).padStart(32, "0") })), n < 4);
    await desk.load(n);
  }
  hooks.list = () => { throw new Error("离线"); };
  await desk.load(2);
  assert.match(desk.error.value, /重试刚才的翻页/);
  const read = auth.requests.read;
  auth.requests.read = async (url, ...args) =>
    url === OPS + "/result" && args.at(-1)["X-Grant-Operation"] === other.operationId ? other : read(url, ...args);
  await desk.verify(desk.pending.value.get(other.operationId));
  await desk.verify(item());
  assert.ok(desk.needsHome.value);
  assert.doesNotMatch(desk.error.value, /重试刚才的翻页/);
  assert.match(desk.notice.value, /请返回首页核对/);
  assert.equal(desk.unlisted.value.length, 1);
  assert.doesNotMatch(desk.unlisted.value[0].hint, /刷新列表/);
  await desk.load();
  assert.match(desk.error.value, /重试返回首页/);
  await desk.verify(desk.unlisted.value[0]);
  assert.match(desk.unlisted.value[0].hint, /已核对，已登记/);
  assert.doesNotMatch(desk.unlisted.value[0].hint, /刷新列表/);
  hooks.list = () => [other, changed];
  await desk.load();
  assert.equal(desk.needsHome.value, false);
  assert.equal(desk.notice.value + desk.error.value, "");
  assert.equal(desk.total.value, 2);
});

test("待核原号状态未变，较晚到达的按号结果不能打断翻页", async t => {
  const { desk, hooks, item } = setup(t, fullPage(pending));
  await settle();
  desk.visible.value = true;
  const result = Promise.withResolvers(), next = Promise.withResolvers();
  hooks.result = () => result.promise;
  const work = desk.verify(item());
  hooks.list = () => next.promise;
  const navigation = desk.load(2);
  result.resolve(pending);
  await work;
  assert.equal(desk.requestedPage.value, 2);
  next.resolve([lastPage]);
  await navigation;
  assert.deepEqual(desk.history.value, [lastPage]);
  assert.equal(desk.page.value, 2);
  assert.equal(desk.pending.value.size, 1);
  assert.equal(desk.rowNote.value, undefined);
});

test("A 版深页返回失败，仍可按原申请核对，未变的待办不作废位置，失权清除", async t => {
  const { desk, hooks, calls } = setup(t, fullPage(pending));
  await settle();
  desk.visible.value = true;
  hooks.list = (_, headers) => {
    if (!headers) throw new Error("首页断线");
    return [lastPage];
  };
  await desk.load(2);
  assert.equal(desk.unlisted.value.length, 0);
  await desk.load();
  assert.match(desk.error.value, /重试返回首页/);
  assert.equal(desk.unlisted.value.length, 1);
  hooks.result = () => pending;
  await desk.verify(desk.unlisted.value[0]);
  assert.equal(desk.needsHome.value, false);
  await desk.load(2);
  assert.equal(desk.pageCount.value, 1);
  assert.equal(desk.unlisted.value.length, 0);
  await desk.load();
  hooks.result = () => { throw new AuthError("已失权", 403); };
  await desk.verify(desk.unlisted.value[0]);
  assert.equal(desk.unlisted.value.length + desk.pending.value.size + desk.history.value.length, 0);
  assert.deepEqual(calls, ["按号查", "按号查"]);
});

test("登记时间保留部署日历，浏览器本地夏令时切换不移动一小时", () => {
  assert.match(formatGrantTime("2027-03-14T02:30:00.987654"), /02:30:00/);
});
test("人工开窗直接查一次，完整小页和后台目录缺省不能替代人工查阅，重复打开无副作用", async t => {
  for (const total of [0, 1, 20, 21, 41, 82]) {
    const full = fullPage(changed).items.slice(0, Math.min(20, total));
    const { auth, desk, hooks, calls } = setup(t, full.map(item => item.receipt));
    auth.context.permissions.push("user:directory:read");
    await settle();
    const queries = [];
    hooks.list = () => { throw new Error("不应重读后台列表"); };
    hooks.search = (query, after) => {
      queries.push([query, after]);
      return { ...exactResult(query, total, full),
        currentUsers: total ? [{ userId: "14", username: "abc", nickname: "本次资料" }] : [] };
    };
    for (let n = 1; n <= 2; n++) {
      const request = desk.openHistory();
      await desk.openHistory();
      await request;
      assert.ok(desk.ready.value && desk.exact.value);
      assert.equal(desk.statistics.value.total, BigInt(total));
      assert.equal(desk.currentUsers.value.get("14")?.nickname, total ? "本次资料" : undefined);
      assert.equal(queries.length, n);
      assert.deepEqual(queries.at(-1), [{ mode: "exact", page: "1" }, undefined]);
      desk.visible.value = false;
      assert.equal(desk.currentUsers.value.size, 0);
      assert.equal(desk.statistics.value, undefined);
    }
    assert.deepEqual(calls, []);
  }
});

test("首读在途时手工开窗不取消、不抢读。先关窗、离页或更换身份不再补查", async t => {
  for (const action of ["成功", "失败", "先关闭", "换人", "离页"]) {
    const { desk, auth, hooks, calls, location } = setup(t);
    await settle();
    const initial = Promise.withResolvers();
    let reads = 0, searches = 0, first;
    hooks.list = (signal, _headers, purpose) => {
      assert.equal(purpose, false);
      if (++reads > 1) return [];
      first = signal;
      return initial.promise;
    };
    hooks.search = query => { searches++; return exactResult(query, 0, []); };
    location.value = "办理";
    desk.openHistory();
    assert.equal(searches, 0);
    assert.equal(reads, 1);
    assert.ok(!desk.ready.value && !first.aborted && desk.loading.value);
    if (action === "先关闭") desk.visible.value = false;
    if (action === "离页") location.value = "切换";
    if (action === "换人") auth.account.userId = "2";
    if (action === "失败") initial.reject(new AuthError("断线", 503));
    else initial.resolve([]);
    await settle();
    const open = action === "成功" || action === "失败";
    assert.equal(searches, open ? 1 : 0);
    assert.equal(desk.visible.value, open);
    assert.equal(desk.ready.value, action !== "失败");
    assert.equal(desk.blocked(path), action === "失败");
    assert.equal(desk.statistics.value?.total, open ? 0n : undefined);
    assert.deepEqual(calls, []);
  }
});

test("主动查询和重置都只读目标范围的统计首页。筛选、清空及精确总数不能代替待办核对", async t => {
  const { desk, hooks, location, calls, submit } = setup(t);
  await settle();
  let original = 0;
  hooks.list = () => { if (++original === 1) throw new AuthError("断线", 503); return [pending]; };
  location.value = "再次进入";
  await settle();
  const queries = [];
  hooks.search = query => { queries.push(query); return exactResult(query, 0, []); };
  const filters = { to: "2027-12-31", action: "UNBIND_PERMISSION" };
  await desk.openHistory();
  for (const value of [filters, filters, {}, filters]) {
    await desk.applyFilter(value, true);
    assert.equal(desk.statistics.value.totalPages, 0n);
    assert.ok(!desk.ready.value && desk.blocked(path));
    await submit();
  }
  assert.deepEqual(queries, [{}, filters, filters, {}, filters].map(q => ({ mode: "exact", page: "1", ...q })));
  await desk.recover();
  assert.equal(original, 2);
  assert.ok(desk.ready.value && !desk.exact.value && !desk.filtered.value && desk.blocked(path));
  assert.ok(desk.pending.value.has(pending.operationId));
  assert.deepEqual(calls, []);
});

test("暂不可用时不补请求、不沿用数量。旧服务不能退回无界列表，401、403、409 和坏回显不降级", async t => {
  for (const status of [503, 400, 404, 409, 401, 403, 200]) {
    const { desk, hooks, calls } = setup(t, [changed]);
    await settle();
    let original = 0, queries = 0;
    hooks.list = () => { original++; return [changed]; };
    hooks.search = query => {
      queries++;
      if (status !== 200) throw new AuthError("受控错误", status);
      return { ...exactResult(query, 0, []), total: "81" };
    };
    await desk.openHistory();
    assert.equal(queries, 1);
    assert.equal(original, 0);
    assert.equal(desk.statistics.value, undefined);
    assert.equal(desk.currentUsers.value.size + desk.history.value.length, 0);
    assert.equal(desk.sequentialAvailable.value, status === 503);
    if (status === 400 || status === 404 || status === 503) {
      await desk.applyFilter({ action: "REVOKE_ROLE" }, true);
      assert.equal(desk.sequentialAvailable.value, status === 503);
      if (status !== 503) {
        await desk.applyFilter({}, true);
        assert.equal(original, 0);
        assert.ok(!desk.sequentialAvailable.value && !desk.ready.value && desk.blocked(path));
        assert.match(desk.error.value, /配套升级/);
        await desk.recover();
        assert.equal(original, 1);
        assert.ok(desk.ready.value);
        assert.equal(desk.total.value, 1);
      } else {
        desk.visible.value = false;
        assert.match(desk.listWarning.value, /办理列表未更新/);
      }
    }
    assert.deepEqual(calls, []);
  }
});

test("精确页核清原号时，保留独立回执到本人刷新，不自动重算，也不把旧页当作最新顺序", async t => {
  const { desk, hooks, calls } = setup(t, [pending]);
  await settle();
  let reads = 0;
  hooks.search = query => exactResult(query, 41, fullPage(++reads === 1 ? pending : changed).items);
  await desk.openHistory();
  await desk.verify(desk.pending.value.get(pending.operationId));
  assert.equal(reads, 1);
  assert.equal(desk.statistics.value, undefined);
  assert.ok(desk.confirmed.value.has(pending.operationId));
  await desk.readExact(1n);
  assert.ok(!desk.confirmed.value.size && desk.statistics.value.total === 41n);
  assert.deepEqual(calls, ["按号查"]);
});

test("同一查询保留全量、只开放前 50 页。缩小条件可找回原先超页的记录，收权撤量", async t => {
  const { desk, hooks, calls, auth } = setup(t);
  auth.context.permissions.push("user:read");
  await settle();
  const queries = [];
  // 30 笔解除中 20 笔在未筛选查询的 50 页以外。
  const records = Array.from({ length: 1023 }, (_, i) => ({
    ...changed, operationId: (i + 1).toString(16).padStart(32, "0"),
    action: i >= 990 && i < 1020 ? "REVOKE_ROLE" : "ASSIGN_ROLE"
  }));
  hooks.search = (query, headers) => {
    queries.push([query, headers]);
    const subset = records.filter(row => !query.action || query.action === row.action);
    const offset = (Number(query.page) - 1) * 20;
    return exactResult(query, subset.length, pageOf(subset.slice(offset, offset + 20)).items);
  };
  await desk.openHistory();
  assert.deepEqual(desk.statistics.value, { total: 1023n, totalPages: 52n, outOfRange: false });
  assert.ok(desk.hasNext.value && !desk.limitReached.value);
  await desk.readExact(50n);
  assert.ok(desk.hasNext.value && desk.limitReached.value);
  assert.equal(desk.pageCount.value, 20);
  assert.deepEqual(desk.history.value, records.slice(980, 1000));
  for (const page of [51n, 52n, 999n]) await desk.readExact(page);
  assert.equal(desk.exactPage.value, 50n);
  assert.equal(queries.length, 2);
  const filter = { action: "REVOKE_ROLE" };
  await desk.applyFilter(filter, true);
  assert.deepEqual(desk.statistics.value, { total: 30n, totalPages: 2n, outOfRange: false });
  assert.deepEqual(desk.history.value, records.slice(990, 1010));
  assert.ok(desk.hasNext.value && !desk.limitReached.value);
  await desk.readExact(2n);
  assert.deepEqual(desk.history.value, records.slice(1010, 1020));
  assert.ok(!desk.hasNext.value && !desk.limitReached.value);
  assert.deepEqual(queries, [["1", {}], ["50", {}], ["1", filter], ["2", filter]]
    .map(([page, scope]) => [{ mode: "exact", page, ...scope }, undefined]));
  records.length = 1000;
  await desk.applyFilter({}, true);
  await desk.readExact(50n);
  assert.deepEqual(desk.statistics.value, { total: 1000n, totalPages: 50n, outOfRange: false });
  assert.ok(!desk.hasNext.value && !desk.limitReached.value);
  hooks.search = () => { throw new AuthError("拒绝", 403); };
  await desk.readExact(50n);
  assert.equal(desk.statistics.value, undefined);
  assert.equal(desk.history.value.length + desk.labels.value.size, 0);
  assert.ok(!desk.visible.value && !desk.ready.value && desk.blocked(path));
  assert.deepEqual(calls, []);
});

test("逐页、筛选快查及独立待核到达上限后不能继续取数，已知原号继续占用", async t => {
  for (const mode of ["retained", "fast", "pending"]) {
    const { desk, hooks, calls } = setup(t, [pending]);
    await settle();
    const reads = [];
    const active = mode === "pending";
    function slice(after) {
      const first = after ? parseInt(after["X-Grant-After"].slice(1), 16) : 0;
      reads.push(first);
      return pageOf(Array.from({ length: 20 }, (_, i) => ({
        ...(active ? claimed : changed), operationId: (first + i + 1).toString(16).padStart(32, "0"),
        target: { ...pending.target, roleId: String(first + i + 10) }
      })), true);
    }
    hooks.list = (_signal, after) => slice(after);
    hooks.search = (query, after) => {
      if (query.mode === "exact") throw new AuthError("暂不可用", 503);
      return searchPage(query, slice(after));
    };
    await desk.openHistory();
    assert.ok(desk.sequentialAvailable.value);
    if (mode === "fast") await desk.applyFilter({ action: target.action }, true);
    if (active) await desk.switchView();
    else await desk.quick();
    for (let page = 2; page <= 50; page++) await desk.load(page);
    assert.equal(desk.page.value, 50);
    assert.ok(desk.hasNext.value && desk.limitReached.value);
    assert.equal(desk.statistics.value, undefined);
    assert.equal(desk.pending.value.size, active ? 1001 : 1);
    await desk.load(51);
    assert.equal(desk.page.value, 50);
    assert.deepEqual(reads, Array.from({ length: 50 }, (_, i) => 20 * i));
    await desk.load(49);
    assert.equal(desk.page.value, 49);
    assert.ok(desk.hasNext.value && !desk.limitReached.value);
    assert.equal(reads.at(-1), 960);
    assert.ok(desk.blocked(path));
    assert.deepEqual(calls, []);
  }
});

test("待核优先首读接回原号，零条统计、待核查空和单号暂缺均不能释放占用", async t => {
  const { desk, hooks, item, calls, submit } = setup(t, [pending]);
  await settle();
  assert.ok(desk.ready.value && desk.blocked(path));
  assert.deepEqual(desk.history.value, [pending]);
  assert.equal(desk.labels.value.size, 1);
  assert.equal(desk.pageCount.value, 1);
  assert.equal(item().row.operationId, pending.operationId);
  const reads = [];
  hooks.list = (_signal, after, purpose) => { reads.push([purpose, after]); return []; };
  hooks.search = query => { reads.push(query); return exactResult(query, 0, []); };
  await desk.openHistory();
  assert.equal(desk.statistics.value.total, 0n);
  await desk.switchView();
  assert.ok(desk.pendingOnly.value && !desk.exact.value);
  assert.equal(desk.history.value.length, 0);
  assert.equal(desk.total.value, undefined);
  assert.equal(desk.statistics.value, undefined);
  hooks.result = () => { throw new AuthError("暂缺", 404); };
  await desk.verify(item());
  assert.match(item().hint, /勿重复提交/);
  await submit();
  await desk.switchView();
  assert.deepEqual(reads, [{ mode: "exact", page: "1" }, ["grantPending", undefined], { mode: "exact", page: "1" }]);
  assert.ok(desk.blocked(path));
  hooks.result = () => changed;
  await desk.verify(item());
  assert.equal(desk.history.value.length + desk.pending.value.size, 0);
  assert.equal(desk.statistics.value, undefined);
  assert.ok(desk.confirmed.value.has(changed.operationId));
  assert.equal(reads.length, 3);
  await desk.readExact();
  assert.equal(desk.statistics.value.total, 0n);
  assert.equal(reads.length, 4);
  assert.deepEqual(calls, ["按号查", "按号查"]);
});

test("23 笔待核中筛选命中 1 笔，其他已知线索默认收起；异常和未筛选完整首页缺项仍突出", async t => {
  const { desk, hooks, item, calls, auth } = setup(t, [pending]);
  auth.context.permissions.push("role:enable");
  await settle();
  const others = Array.from({ length: 22 }, (_, i) => ({
    ...pending, operationId: (i + 1).toString(16).padStart(32, "0"), action: "ENABLE_ROLE",
    target: { ...pending.target, subjectId: null, roleId: String(20 + i) }
  }));
  hooks.search = query => {
    const subset = [pending, ...others].filter(row => !query.action || row.action === query.action);
    const offset = (Number(query.page) - 1) * 20;
    return exactResult(query, subset.length, pageOf(subset.slice(offset, offset + 20)).items);
  };
  await desk.openHistory();
  await desk.readExact(2n);
  assert.equal(desk.otherPending.value.length, 20);
  assert.ok(!desk.expandClues.value);
  hooks.result = () => pending;
  await desk.verify(item());
  assert.match(item().hint, /已核对/);
  await desk.applyFilter({ action: "REVOKE_ROLE" }, true);
  assert.deepEqual(desk.history.value, [pending]);
  assert.equal(desk.otherPending.value.length, 22);
  assert.ok(!desk.expandClues.value, "22 条普通筛选外线索应保持收起");
  await desk.applyFilter({ action: "ENABLE_ROLE" }, true);
  assert.equal(desk.otherPending.value.length, 3);
  assert.ok(!desk.expandClues.value);
  await desk.applyFilter({}, true);
  assert.equal(desk.otherPending.value.length, 3);
  assert.ok(!desk.expandClues.value);
  await desk.readExact(2n);
  hooks.result = () => { throw new AuthError("暂缺", 503); };
  await desk.verify(item());
  assert.ok(desk.expandClues.value && desk.blocked(path));
  hooks.result = () => claimed;
  await desk.verify(item());
  assert.ok(!desk.expandClues.value && desk.blocked(path));
  await desk.applyFilter({ action: "ENABLE_ROLE" }, true);
  assert.match(item().hint, /已核对/);
  assert.ok(!desk.expandClues.value);
  hooks.search = query => exactResult(query, 0, []);
  await desk.applyFilter({}, true);
  assert.ok(desk.expandClues.value && desk.blocked(path));
  assert.deepEqual(calls, ["按号查", "按号查", "按号查"]);
});

test("办理发送中或登记未知时，即使已筛选也默认展开核对入口，不用查询解锁", async t => {
  const { desk, hooks, submit, calls } = setup(t);
  await settle();
  hooks.search = query => exactResult(query, 0, []);
  await desk.openHistory();
  await desk.applyFilter({ action: "ENABLE_ROLE" }, true);
  const gate = Promise.withResolvers();
  hooks.register = () => gate.promise;
  const send = submit();
  assert.ok(desk.sending(path) && desk.expandClues.value);
  gate.reject(new AuthError("登记结果未知", 0, "unknown"));
  await send;
  await desk.readExact();
  assert.equal(desk.otherPending.value.length, 1);
  assert.ok(!desk.sending(path) && desk.expandClues.value && desk.blocked(path));
  assert.deepEqual(calls, ["登记"]);
});

test("独立待核不带日期动作或总量，超过一页只循活动项定位，换回时仅重查原条件的精确首页", async t => {
  const { desk, hooks, calls } = setup(t);
  await settle();
  const filter = { action: "ENABLE_ROLE", from: "2027-01-01" };
  const searches = [], reads = [];
  hooks.search = query => { searches.push(query); return exactResult(query, 0, []); };
  const first = Array.from({ length: 20 }, (_, i) => ({ ...pending, operationId: (i + 1).toString(16).padStart(32, "0"),
    target: { ...pending.target, roleId: String(i + 10) } }));
  hooks.list = (_signal, after, purpose) => {
    reads.push([purpose, after]);
    return after ? [claimed] : pageOf(first, true);
  };
  await desk.openHistory();
  await desk.applyFilter(filter, true);
  await desk.switchView();
  await desk.applyFilter({}, true);
  await desk.readExact();
  assert.ok(desk.pendingOnly.value && !desk.filtered.value && desk.hasNext.value);
  await desk.load(2);
  assert.deepEqual(desk.history.value, [claimed]);
  assert.ok(desk.blocked(path));
  await desk.load(1);
  assert.deepEqual(reads, [["grantPending", undefined],
    ["grantPending", { "X-Grant-After": "A" + first.at(-1).operationId }], ["grantPending", undefined]]);
  assert.equal(desk.pending.value.size, 21);
  assert.equal(desk.total.value, undefined);
  await desk.switchView();
  assert.ok(!desk.pendingOnly.value && desk.filtered.value && desk.exact.value);
  assert.equal(desk.statistics.value.total, 0n);
  assert.deepEqual(searches, [{}, filter, filter].map(value => ({ mode: "exact", page: "1", ...value })));
  assert.deepEqual(calls, []);
});

test("较早原号核对返回时，旧列表只能结算原申请，不可把目标 ID 贴回重查后的线索", async t => {
  const { desk, hooks, item, calls } = setup(t, [pending]);
  await settle();
  hooks.search = query => exactResult(query, 0, []);
  await desk.openHistory();
  hooks.result = () => pending;
  await desk.verify(item());
  assert.deepEqual(desk.rowNote.value, { id: pending.operationId, text: "账户 ID 14 · 角色 ID 7" });
  const slow = Promise.withResolvers();
  hooks.result = () => slow.promise;
  const work = desk.verify(item());
  await desk.readExact();
  assert.equal(desk.rowNote.value, undefined);
  slow.resolve(pending);
  await work;
  assert.equal(desk.rowNote.value, undefined);
  assert.ok(desk.blocked(path));
  assert.equal(desk.statistics.value.total, 0n);
  const final = Promise.withResolvers();
  hooks.result = () => final.promise;
  const settled = desk.verify(item());
  await desk.readExact();
  final.resolve(changed);
  await settled;
  assert.equal(desk.rowNote.value, undefined);
  assert.equal(desk.pending.value.size, 0);
  assert.ok(desk.confirmed.value.has(changed.operationId));
  assert.deepEqual(calls, ["按号查", "按号查", "按号查"]);
});

test("普通、待核续页丢失定位且刚有新登记，缺少旧尾锚的首页也不接收，不提前认领新办理", async t => {
  for (const view of ["retained", "pending"]) {
    const { desk, hooks, calls } = setup(t);
    await settle();
    const all = Array.from({ length: 21 }, (_, i) => ({ ...pending, operationId: (i+1).toString(16).padStart(32, "0"),
      target: { ...pending.target, roleId: String(i+10) } }));
    hooks.search = query => exactResult(query, 0, []);
    hooks.list = () => pageOf(all.slice(1), true);
    await desk.openHistory();
    if (view === "pending") await desk.switchView();
    else await desk.quick();
    hooks.list = (_signal, headers) => {
      assert.equal(headers["X-Grant-After"], "A" + all.at(-1).operationId);
      return { ...pageOf(all.slice(0, 20), true), view, position: "first" };
    };
    await desk.load(2);
    assert.equal(desk.page.value, 1);
    assert.deepEqual(desk.history.value, all.slice(1));
    assert.match(desk.error.value, /未能定位下一页/);
    assert.equal(desk.pending.value.size, 20);
    assert.equal(desk.pending.value.has(all[0].operationId), false);
    assert.equal(desk.currentUsers.value.size, 0);
    assert.deepEqual(calls, []);
  }
});

test("全部待核按本号和原状态定位后只停止一次，不向待核或办理记录页插入终态", async t => {
  for (const [row, final] of [[pending, stopped], [claimed, sealed]]) {
    const { desk, hooks, item, calls, guard } = setup(t, [row]);
    await settle();
    const reads = [];
    hooks.list = (_signal, after, purpose) => { reads.push([purpose, after]); return [row]; };
    hooks.search = query => exactResult(query, 0, []);
    hooks.active = () => ({ receipt: row, credential: "e".repeat(144) });
    hooks.seal = () => final;
    await desk.openHistory();
    await desk.switchView();
    const selected = item();
    assert.ok(desk.canStop(selected));
    await Promise.all([desk.stop(selected, guard), desk.stop(selected, guard)]);
    assert.equal(desk.history.value.length + desk.pending.value.size, 0);
    assert.match(desk.confirmed.value.get(row.operationId), new RegExp(outcome(final)));
    assert.ok(!desk.blocked(path));
    await desk.load(); // 旧活动响应不能让原号重新占用
    assert.ok(desk.error.value);
    assert.equal(desk.history.value.length + desk.pending.value.size, 0);
    await desk.switchView();
    assert.equal(desk.history.value.length, 0);
    assert.equal(desk.statistics.value.total, 0n);
    assert.deepEqual(reads, [["grantPending", undefined], ["grantPending", undefined]]);
    assert.deepEqual(calls, ["查活动项", "停止"]);
  }
});

test("旧服、错视图和未核实位置均不公布首读。全部待核与正常统计均不能代替无条件恢复", async t => {
  for (const bad of [{ view: undefined }, { view: "pending", position: "first" }, { view: "recent", earlierPending: [claimed] },
    { view: "retained" }, { view: "retained", position: "after" },
    { view: "retained", position: "first", earlierPending: [claimed, changed] }]) {
    const { desk, hooks, calls, submit } = setup(t, { ...pageOf([lastPage]), ...bad });
    await settle();
    assert.ok(!desk.ready.value && desk.error.value);
    assert.equal(desk.history.value.length + desk.pending.value.size + desk.labels.value.size, 0);
    hooks.search = query => exactResult(query, 0, []);
    hooks.list = (_signal, after, purpose) => purpose === "grantPending" ? [] :
      { ...pageOf([claimed]), view: "retained", position: "first" };
    await desk.openHistory();
    await desk.switchView();
    assert.ok(!desk.ready.value && desk.blocked(path));
    await submit();
    await desk.recover();
    assert.ok(!desk.pendingOnly.value && desk.ready.value && desk.blocked(path));
    assert.equal(desk.pending.value.get(pending.operationId).row.state, "CLAIMED");
    assert.deepEqual(calls, []);
  }
});

test("核对视图关窗或变权后，不回填迟到的人员和活动项，不改变新窗口统计", async t => {
  for (const switched of [false, true]) {
    const { desk, hooks, auth, calls } = setup(t);
    auth.context.permissions.push("user:directory:read");
    await settle();
    hooks.search = query => exactResult(query, 0, []);
    await desk.openHistory();
    const wait = Promise.withResolvers();
    let signal;
    hooks.list = (request, _after, purpose) => {
      if (purpose !== "grantPending") return [];
      signal = request;
      return wait.promise;
    };
    const slow = desk.switchView();
    await desk.switchView();
    if (switched) auth.account.userId = "2";
    else desk.visible.value = false;
    await settle();
    assert.ok(signal.aborted && !desk.pendingOnly.value);
    await desk.openHistory();
    wait.resolve({ ...pageOf([claimed]), currentUsers: [{ userId: "14", username: "abc", nickname: "旧资料" }] });
    await slow;
    assert.equal(desk.history.value.length + desk.currentUsers.value.size + desk.pending.value.size, 0);
    assert.equal(desk.statistics.value.total, 0n);
    assert.deepEqual(calls, []);
  }
});
