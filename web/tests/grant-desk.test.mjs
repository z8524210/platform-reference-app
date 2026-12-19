import { test } from "node:test";
import assert from "node:assert/strict";
import { setImmediate as settle } from "node:timers/promises";
import { effectScope, reactive, ref } from "vue";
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
const lastPage = { ...changed, operationId: "f".repeat(32) };

// 使用真实 Vue 生命周期及办理状态机。只模拟请求边界，不建立会话、网络或持久化。
function setup(t, records = []) {
  const calls = [];
  let key;
  const location = ref("员工");
  const hooks = {
    list: () => records,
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
      async read(url, signal, _after, _guard, headers) {
        if (url === OPS + "/history") {
          const response = await hooks.list(signal, headers);
          return Array.isArray(response) ? pageOf(response) : response;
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
        return hooks.result(signal);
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

test("同页多笔终态分别命中经办对象，合并重读不丢失已保存事实", async t => {
  const row = (base, subjectId, roleId, key) => ({
    ...base, target: { ...base.target, subjectId, roleId }, operationId: key.repeat(32)
  });
  const { desk, hooks, scope } = setup(t, [claimed, row(pending, "14", "8", "b"), row(pending, "15", "9", "c")]);
  await settle();
  assert.equal(desk.pending.value.size, 3);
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
  await desk.load();
  await settle();
  assert.equal(calls.length, 2);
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
  assert.equal(desk.confirmed.value.id, changed.operationId);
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
  assert.match(desk.confirmed.value.text, /本次已解除角色/);
  reread.reject(new AuthError("服务暂不可用", 503));
  await settle();
  assert.match(desk.error.value, /刷新列表/);
  assert.doesNotMatch(desk.error.value, /配套升级/);
  assert.equal(desk.pending.value.size, 0);
  assert.ok(!desk.blocked(path));
  desk.visible.value = true;
  await desk.load();
  assert.match(desk.confirmed.value.text, /本次已解除角色/);
  assert.match(desk.error.value, /刷新列表/);
  hooks.list = () => [changed];
  await desk.load();
  assert.equal(desk.confirmed.value, undefined);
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

test("登记时间保留部署日历，浏览器本地夏令时切换不移动一小时", () => {
  assert.match(formatGrantTime("2027-03-14T02:30:00.987654"), /02:30:00/);
});
