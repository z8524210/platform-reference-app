import { test } from "node:test";
import assert from "node:assert/strict";
import { createPinia } from "pinia";
import { useAuthStore } from "../src/store/modules/auth.ts";
import { markerKey } from "../src/utils/http/session.ts";
import { http } from "../src/utils/http/index.ts";

function gate() {
  let release;
  const promise = new Promise(resolve => { release = resolve; });
  return { promise, release };
}

// 只测试客户端的调度边界。适配器按调用消费凭据，真实 Cookie 及服务端撤销另由浏览器联调验证。
function setup(t) {
  const contents = new Map();
  const browser = Object.assign(new EventTarget(), { isSecureContext: true });
  const storage = {
    getItem: key => contents.get(key) ?? null,
    setItem: (key, value) => contents.set(key, value),
    removeItem: key => contents.delete(key)
  };
  let queue = Promise.resolve();
  let locked = false;
  const locks = {
    request(_key, action) {
      const result = queue.then(async () => {
        locked = true;
        try { return await action(); } finally { locked = false; }
      });
      queue = result.catch(() => {});
      return result;
    }
  };
  Object.defineProperties(globalThis, {
    window: { value: browser, configurable: true },
    localStorage: { value: storage, configurable: true },
    navigator: { value: { locks }, configurable: true }
  });

  const tokens = new Map();
  let cookieOwner = null;
  let expectedCsrf = "";
  const counts = { refresh: 0, logout: 0, login: 0, status: 0 };
  const hooks = {};
  const account = name => ({ userId: name === "first" ? "1" : "2", username: name, nickname: null });
  const ok = data => ({ status: 200, data: { code: "0", message: "success", data }, headers: {} });
  const denied = status => ({ status, data: {}, headers: {} });
  const defaultAdapter = http.defaults.adapter;
  http.defaults.adapter = async config => {
    const path = config.url;
    const key = config.headers.get("Authorization")?.replace(/^Bearer /, "");
    if (hooks.business && path.startsWith("/admin/")) {
      assert.ok(tokens.has(key), "仓库读取仍需核对主体");
      return hooks.business(path);
    }
    if (path === "/system/status") {
      counts.status++;
      return hooks.status ? hooks.status(tokens.get(key)) : ok({ application: "reference", status: "UP" });
    }
    if (path === "/auth/access-context") return hooks.context ? hooks.context() : ok({ permissions: [], menus: [] });
    if (path === "/admin/users" || path === "/account/password") {
      assert.ok(locked, "管理写入与 Cookie 轮换互斥");
      assert.ok(tokens.has(key), "写入需绑定已核对主体");
      assert.equal(config.headers.get("X-XSRF-TOKEN"), expectedCsrf);
      return hooks.write();
    }
    if (path === "/auth/me") return tokens.has(key) ? ok(account(tokens.get(key))) : denied(401);
    assert.ok(locked, "所有涉及共享 Cookie 的操作都须持锁");
    if (path === "/auth/csrf") {
      expectedCsrf = crypto.randomUUID();
      return ok({ token: expectedCsrf });
    }
    assert.equal(config.headers.get("X-XSRF-TOKEN"), expectedCsrf);
    expectedCsrf = null;
    if (path === "/auth/logout") {
      counts.logout++;
      if (hooks.logout) return hooks.logout();
      assert.equal(tokens.get(key), cookieOwner);
      cookieOwner = null;
      tokens.clear();
      return { status: 204, headers: {} };
    }
    if (path === "/auth/login") {
      counts.login++;
      cookieOwner = JSON.parse(config.data).username;
    } else {
      assert.equal(path, "/auth/refresh");
      counts.refresh++;
      if (hooks.refresh) await hooks.refresh();
      if (!cookieOwner) return denied(401);
    }
    const token = crypto.randomUUID();
    tokens.set(token, cookieOwner);
    const lifetime = hooks.lifetime?.(path) ?? 60000;
    return ok({ accessToken: token, accessExpiresAt: new Date(Date.now() + lifetime).toISOString() });
  };
  t.after(() => { http.defaults.adapter = defaultAdapter; });
  return {
    tab: () => useAuthStore(createPinia()), counts, hooks, contents,
    announce: () => browser.dispatchEvent(Object.assign(new Event("storage"), { key: markerKey })),
    marker: () => JSON.parse(contents.get(markerKey)),
    ok, denied, changeCookieOwner: value => { cookieOwner = value; }
  };
}
const login = async (tab, name = "first") => {
  await tab.initialize();
  assert.ok(await tab.requests.login(name, crypto.randomUUID()));
};
const status = tab => tab.requests.getStatus(new AbortController().signal);

test("同页面过期读取共享一次轮换，其他标签在锁内使用下一代 Cookie 并各自从 /me 核对账户", async t => {
  const s = setup(t);
  s.hooks.lifetime = path => path.endsWith("login") ? -1000 : 60000;
  const first = s.tab();
  await login(first);
  const other = s.tab();
  await Promise.all([status(first), status(first), status(first), other.initialize()]);
  assert.equal(s.counts.refresh, 2);
  assert.equal(s.counts.status, 3);
  assert.deepEqual(first.account, other.account);
  assert.deepEqual(Object.keys(s.marker()).sort(), ["epoch", "state", "userId"]);
  assert.ok(!("access" in first.$state));
});

test("403 不刷新，读请求持续 401 至多重试一次，5xx 使受保护视图失效", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.hooks.status = () => s.denied(403);
  assert.equal((await status(tab)).status, 403);
  assert.equal(s.counts.refresh, 0);
  s.hooks.status = () => s.denied(401);
  assert.equal((await status(tab)).status, 401);
  assert.equal(s.counts.refresh, 1);
  assert.equal(tab.canAccess, false);
  assert.equal(s.counts.status, 3);
  await login(tab);
  s.hooks.status = () => s.denied(503);
  assert.equal((await status(tab)).status, 503);
  assert.equal(tab.canAccess, false);
  assert.equal(s.counts.refresh, 1);
});

test("仓库业务重读失败保留已确认结果的页面，不能把失败当空配置，也不能绕过身份校验", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const read = path => tab.requests.read(path, new AbortController().signal);
  const scope = "/admin/users/2/warehouse-scope";
  s.hooks.business = () => s.denied(503);
  for (const path of [scope, "/admin/warehouses?pageNumber=1", "/admin/warehouses/12", "/admin/users/2/restore-impact",
      "/admin/roles/3/disable-impact", "/admin/roles/3/permissions/2/removal-impact"]) {
    await assert.rejects(read(path), error => error.status === 503);
    assert.ok(tab.canAccess);
  }
  s.hooks.business = () => { throw new Error("disconnected"); };
  await assert.rejects(read(scope));
  assert.ok(tab.canAccess);
  s.hooks.business = () => s.denied(403);
  await assert.rejects(read(scope), error => error.status === 403);
  assert.equal(s.counts.refresh, 0);
  s.hooks.business = () => s.denied(401);
  await assert.rejects(read(scope), error => error.status === 401);
  assert.equal(s.counts.refresh, 1);
  assert.equal(tab.canAccess, false);

  await login(tab);
  s.hooks.business = () => s.denied(503);
  await assert.rejects(read("/admin/users?pageNumber=1"), error => error.status === 503);
  assert.equal(tab.canAccess, false);
});

test("旧读取返回 401 时即使 storage 事件尚未派发也不能以另一身份重试", async t => {
  const s = setup(t);
  const first = s.tab();
  await login(first);
  const switching = s.tab();
  await switching.initialize();
  const started = gate(), delayed = gate();
  const owners = [];
  s.hooks.status = async owner => {
    owners.push(owner);
    started.release();
    await delayed.promise;
    return s.denied(401);
  };
  const pending = status(first);
  await started.promise;
  assert.ok(await switching.requests.login("second", crypto.randomUUID()));
  delayed.release();
  await assert.rejects(pending, /登录状态已更改/);
  assert.deepEqual(owners, ["first"]);
  assert.equal(first.canAccess, false);
  assert.equal(switching.account.userId, "2");
});

test("已提交的延迟轮换不能恢复本页已退出的身份，注销持锁并同步其他标签", async t => {
  const s = setup(t);
  const first = s.tab();
  await login(first);
  const other = s.tab();
  await other.initialize();
  const started = gate(), delayed = gate();
  s.hooks.status = () => s.denied(401);
  s.hooks.refresh = async () => { started.release(); await delayed.promise; };
  const pending = status(first);
  await started.promise;
  const logout = first.logout();
  assert.equal(first.canAccess, false);
  delayed.release();
  await assert.rejects(pending);
  await logout;
  s.announce();
  assert.equal(first.phase, "anonymous");
  assert.equal(other.canAccess, false);
  assert.equal(s.marker().state, "signed-out");
  assert.equal(s.counts.logout, 1);
});

test("轮换响应丢失及浏览器中断的遗留标记阻止后续页面盲目消费", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.hooks.status = () => s.denied(401);
  s.hooks.refresh = () => { throw new Error("connection interrupted"); };
  await assert.rejects(status(tab));
  assert.equal(tab.canAccess, false);
  assert.equal(s.marker().state, "uncertain");
  for (const state of ["uncertain", "refreshing", "logging-out", "logging-in"]) {
    s.contents.set(markerKey, JSON.stringify({ epoch: crypto.randomUUID(), state, userId: "1" }));
    const recovering = s.tab();
    await recovering.initialize();
    assert.equal(recovering.canAccess, false);
    assert.match(recovering.message, /确认/);
  }
  assert.equal(s.counts.refresh, 1);
});

test("过期注销仅在锁内轮换并校验原主体，失败及重开页面均保留未确认提示", async t => {
  const s = setup(t);
  s.hooks.lifetime = () => -1000;
  const tab = s.tab();
  await login(tab);
  s.changeCookieOwner("second");
  await tab.logout();
  assert.equal(s.counts.refresh, 1);
  assert.equal(s.counts.logout, 0);
  assert.equal(tab.account, null);
  assert.match(tab.message, /服务端会话是否已撤销尚未确认/);
  const reopened = s.tab();
  await reopened.initialize();
  assert.match(reopened.message, /服务端会话是否已撤销尚未确认/);
});

test("注销响应不确定后其他标签立即清除且不能恢复", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const other = s.tab();
  await other.initialize();
  s.hooks.logout = () => { throw new Error("connection interrupted"); };
  await tab.logout();
  s.announce();
  assert.equal(other.account, null);
  assert.match(other.message, /服务端会话是否已撤销尚未确认/);
  assert.equal(s.marker().state, "logout-uncertain");
});

test("不支持 Web Locks 时显示明确提示并在提交登录前终止", async t => {
  const s = setup(t);
  navigator.locks = undefined;
  const tab = s.tab();
  await tab.initialize();
  assert.equal(tab.phase, "unavailable");
  assert.match(tab.message, /Web Locks/);
  assert.equal(await tab.requests.login("first", crypto.randomUUID()), false);
  assert.deepEqual(Object.values(s.counts), [0, 0, 0, 0]);
});

test("两个已有标签同时过期，各自轮换前等待锁，均得到经核对的身份", async t => {
  const s = setup(t);
  s.hooks.lifetime = () => -1000;
  const first = s.tab();
  await login(first);
  const second = s.tab();
  await second.initialize();
  s.hooks.lifetime = () => 60000;
  await Promise.all([status(first), status(second)]);
  assert.equal(s.counts.refresh, 3);
  assert.equal(s.counts.status, 2);
  assert.deepEqual(first.account, second.account);
});

test("服务端先判定 Bearer 过期且刷新凭据也无效时，仅补充刷新一次并结束登录", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.changeCookieOwner(null);
  s.hooks.logout = () => s.denied(401);
  await tab.logout();
  assert.equal(s.counts.refresh, 1);
  assert.equal(s.counts.logout, 1);
  assert.equal(s.marker().state, "signed-out");
  assert.match(tab.message, /凭据已失效/);
});

test("另一账户的刷新 Cookie 无法认领原标签的过期读取", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.changeCookieOwner("second");
  s.hooks.status = () => s.denied(401);
  await assert.rejects(status(tab), /登录状态已更改/);
  assert.equal(s.counts.status, 1);
  assert.equal(s.marker().state, "uncertain");
  assert.equal(tab.account, null);
});

test("Pinia 动作记录与状态返回对象均不包含凭据", async t => {
  const s = setup(t);
  const tab = s.tab();
  const names = [];
  tab.$onAction(({ name }) => names.push(name));
  await login(tab);
  const response = await status(tab);
  assert.deepEqual(names, ["initialize"]);
  assert.deepEqual(Object.keys(response).sort(), ["body", "requestId", "status"]);
  assert.ok(!("requests" in tab.$state));
});


test("管理写入结果未知或被拒绝时不重复提交，403 重新读取权限且不轮换 Token", async t => {
  const s = setup(t);
  const tab = s.tab();
  let contextReads = 0, submissions = 0;
  s.hooks.context = () => s.ok({ permissions: contextReads++ === 0 ? ["user:create"] : [], menus: [] });
  await login(tab);
  assert.ok(tab.has("user:create"));
  s.hooks.write = () => { submissions++; return s.denied(403); };
  await assert.rejects(tab.requests.write("post", "/admin/users", {}), /未获授权/);
  assert.equal(tab.has("user:create"), false);
  assert.equal(contextReads, 2);
  s.hooks.write = () => { submissions++; throw new Error("connection reset"); };
  await assert.rejects(tab.requests.write("post", "/admin/users", {}), /结果尚未确认/);
  assert.equal(submissions, 2);
  assert.equal(s.counts.refresh, 0);
});

test("本人改密只提交一次且清除本页、其他页的旧身份，Pinia 动作不记录密码", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const other = s.tab();
  await other.initialize();
  const actions = [];
  tab.$onAction(action => actions.push(action));
  const secret = crypto.randomUUID();
  s.hooks.write = () => ({ status: 204, headers: {} });
  await tab.requests.write("put", "/account/password", { currentPassword: secret, newPassword: crypto.randomUUID() });
  s.announce();
  assert.equal(tab.account, null);
  assert.equal(tab.context, null);
  assert.equal(other.canAccess, false);
  assert.equal(s.marker().state, "signed-out");
  assert.equal(actions.length, 0);
  assert.ok(!JSON.stringify([...s.contents.values()]).includes(secret));
});
