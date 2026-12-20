import { test } from "node:test";
import assert from "node:assert/strict";
import { createPinia } from "pinia";
import { AxiosError } from "axios";
import { useAuthStore } from "../src/store/modules/auth.ts";
import { markerKey } from "../src/utils/http/session.ts";
import { http } from "../src/utils/http/index.ts";

function gate() {
  let release;
  const promise = new Promise(resolve => { release = resolve; });
  return { promise, release };
}

// 只测试客户端的调度边界。适配器按调用消费凭据，真实 Cookie 及服务端撤销另由浏览器联调验证。
function setup(t, withNotifications = false) {
  const contents = new Map();
  const browser = Object.assign(new EventTarget(), { isSecureContext: true });
  const notices = [];
  if (withNotifications) {
    const listeners = new Set();
    browser.BroadcastChannel = class {
      constructor(name) { this.name = name; listeners.add(this); }
      postMessage(data) {
        notices.push(data);
        for (const listener of listeners) {
          if (listener === this || listener.name !== this.name) continue;
          queueMicrotask(() => listener.onmessage({ data }));
        }
      }
      close() { listeners.delete(this); }
    };
  }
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
  const ok = data => ({ status: 200, data: { code: "0", message: "success", data }, headers: { "content-type": "application/json" } });
  const denied = status => ({ status, data: {}, headers: { "content-type": "application/json" } });
  const defaultAdapter = http.defaults.adapter;
  http.defaults.adapter = async config => {
    const path = config.url;
    const key = config.headers.get("Authorization")?.replace(/^Bearer /, "");
    if (hooks.business && path.startsWith("/admin/")) {
      assert.ok(tokens.has(key), "仓库读取仍需核对主体");
      return hooks.business(path, config);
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
    if (path === "/auth/me") {
      if (!tokens.has(key)) return denied(401);
      const owner = account(tokens.get(key));
      return hooks.me ? hooks.me(owner) : ok(owner);
    }
    assert.ok(locked, "所有涉及共享 Cookie 的操作都须持锁");
    if (path === "/auth/csrf") {
      if (hooks.csrf) return hooks.csrf();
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
      if (hooks.login) return hooks.login();
      cookieOwner = JSON.parse(config.data).username;
    } else {
      assert.equal(path, "/auth/refresh");
      counts.refresh++;
      if (hooks.refresh) await hooks.refresh();
      if (!cookieOwner) return {
        status: 401, data: { code: "AUTH_SESSION_REJECTED", message: "认证会话无效", data: null }, headers: { "content-type": "application/json" }
      };
    }
    const token = crypto.randomUUID();
    tokens.set(token, cookieOwner);
    const lifetime = hooks.lifetime?.(path) ?? 60000;
    return ok({ accessToken: token, accessExpiresAt: new Date(Date.now() + lifetime).toISOString() });
  };
  t.after(() => { http.defaults.adapter = defaultAdapter; });
  return {
    tab: () => useAuthStore(createPinia()), counts, hooks, contents, notices,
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

test("F024 仅解除前两项核对可局部失败，断网或 5xx 不冒充已保存，普通详情仍按原规则停访", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const read = (path, purpose = "removalReview") => tab.requests.read(path, new AbortController().signal, purpose);
  const role = "/admin/roles/8";
  const requests = [];
  s.hooks.business = (path, config) => {
    requests.push([path, config.method]);
    return s.denied(503);
  };
  for (const other of ["/admin/roles", "/admin/users/8", "/admin/roles/0", role + "/permissions/1", role + "?pageNumber=1"]) {
    await assert.rejects(read(other), /解除核对入口不匹配/);
  }
  assert.equal(requests.length, 0);
  const paths = [role, role + "/permissions"];
  for (const path of paths) await assert.rejects(read(path), error => error.status === 503);
  assert.deepEqual(requests, paths.map(path => [path, "get"]));
  s.hooks.business = () => { throw new AxiosError("offline", "ERR_NETWORK"); };
  for (const path of paths) {
    await assert.rejects(read(path), /无法连接/);
    assert.ok(tab.canAccess);
    assert.equal(tab.operationNotice, "");
  }
  s.hooks.business = () => s.denied(503);
  await assert.rejects(read(role, true), error => error.status === 503);
  assert.ok(tab.canAccess);
  await assert.rejects(read(role, false), error => error.status === 503);
  assert.equal(tab.canAccess, false);
});

test("F024 可选核对的 403 仍更新权限，持续 401 仅重试一次后退出", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const read = path => tab.requests.read(path, new AbortController().signal, "removalReview");
  let contexts = 0, reads = 0;
  s.hooks.context = () => { contexts++; return s.ok({ permissions: [], menus: [] }); };
  s.hooks.business = () => s.denied(403);
  await assert.rejects(read("/admin/roles/8"), error => error.status === 403);
  assert.equal(contexts, 1);
  assert.equal(s.counts.refresh, 0);
  s.hooks.business = () => { reads++; return s.denied(401); };
  await assert.rejects(read("/admin/roles/8/permissions"), error => error.status === 401);
  assert.equal(reads, 2);
  assert.equal(s.counts.refresh, 1);
  assert.equal(tab.canAccess, false);
  assert.doesNotMatch(tab.message, /已保存/);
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
  s.hooks.logout = () => ({
    status: 401, data: { code: "CORE_UNAUTHENTICATED", message: "Authentication required", data: null }, headers: { "content-type": "application/json" }
  });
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
  s.hooks.write = () => {
    submissions++;
    return { status: 403, data: { data: null, code: "USER_ACCESS_DENIED", message: "无权执行用户操作" }, headers: { "content-type": "application/json" } };
  };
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

test("A01 认证拒绝、依赖不可用和登录前置失败的表达互异，未发送不误报密码错误", async t => {
  const s = setup(t);
  const tab = s.tab();
  await tab.initialize();
  s.hooks.csrf = () => s.denied(403);
  assert.equal(await tab.requests.login("first", crypto.randomUUID()), false);
  assert.equal(s.counts.login, 0);
  assert.match(tab.message, /登录请求尚未发出/);
  s.hooks.csrf = undefined;
  s.hooks.login = () => ({
    status: 401, data: { code: "AUTH_LOGIN_REJECTED", message: "登录失败", data: null }, headers: { "content-type": "application/json" }
  });
  assert.equal(await tab.requests.login("first", crypto.randomUUID()), false);
  assert.match(tab.message, /核对登录信息/);
  s.hooks.login = () => ({
    status: 503, data: { code: "AUTH_UNAVAILABLE", message: "private", data: null, traceId: "auth-1" }, headers: { "content-type": "application/json" }
  });
  assert.equal(await tab.requests.login("first", crypto.randomUUID()), false);
  assert.match(tab.message, /服务暂不可用.*auth-1/);
  assert.doesNotMatch(tab.message, /private|核对登录信息/);
  assert.equal(tab.canAccess, false);
});

test("UX09 登录求助、会话失效及来源不明的拒绝分别说明，不推测账户状态", async t => {
  const s = setup(t);
  const tab = s.tab();
  const rejected = (status, code, message) => ({
    status, headers: { "content-type": "application/json" }, data: { code, message, data: null, traceId: "support-1" }
  });
  await tab.initialize();
  s.hooks.login = () => rejected(401, "AUTH_LOGIN_REJECTED", "登录失败");
  assert.equal(await tab.requests.login("first", crypto.randomUUID()), false);
  assert.match(tab.message, /核对登录信息.*稍后.*联系管理员/);
  assert.doesNotMatch(tab.message, /停用|不存在|锁定|密码错误|失效/);
  s.hooks.login = () => rejected(403, "CORE_FORBIDDEN", "Access denied");
  assert.equal(await tab.requests.login("first", crypto.randomUUID()), false);
  assert.match(tab.message, /正式入口.*support-1/);
  assert.doesNotMatch(tab.message, /密码错误|失效|权限不足/);
  s.hooks.login = undefined;
  await login(tab);
  s.changeCookieOwner(null);
  s.hooks.status = () => s.denied(401);
  await assert.rejects(status(tab));
  assert.match(tab.message, /登录已失效.*重新登录.*联系管理员/);
  assert.doesNotMatch(tab.message, /停用|提交|核对结果|已保存/);
  assert.equal(tab.canRecheck, false);
  assert.equal(await tab.requests.recheck(), false);
  assert.equal(s.counts.refresh, 1);
});

test("F009 重复读取拒绝不伪造提交，保存后回读失效仍承认已保存", async t => {
  const s = setup(t);
  const tab = s.tab();
  for (const saved of [false, true]) {
    await login(tab);
    s.hooks.business = () => s.denied(401);
    await assert.rejects(tab.requests.read("/admin/products", new AbortController().signal, saved));
    assert.equal(tab.message.includes("本次已保存"), saved);
    assert.match(tab.message, /身份未能核实.*重新登录/);
    assert.doesNotMatch(tab.message, /停用|核对结果|重复提交|待核对/);
    assert.equal(tab.canRecheck, false);
  }
  assert.equal(s.counts.refresh, 2);
  await login(tab, "second");
  assert.equal(tab.message, "");
  assert.equal(tab.operationNotice, "");
});

test("F009 续期被拒时保留本页已保存事实，换号后清空", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.changeCookieOwner(null);
  s.hooks.business = () => s.denied(401);
  await assert.rejects(tab.requests.read("/admin/products", new AbortController().signal, true));
  assert.match(tab.message, /本次已保存.*登录已失效/);
  assert.doesNotMatch(tab.message, /待核对|核对结果|重复提交/);
  await login(tab, "second");
  assert.equal(tab.message, "");
  assert.equal(tab.operationNotice, "");
});

test("F009 查询中断后重新核验被拒，原在途请求仍提示核对且不重放", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const sent = gate(), done = gate();
  let count = 0;
  s.hooks.write = async () => {
    count++;
    sent.release();
    await done.promise;
    throw new AxiosError("PRIVATE", "ERR_NETWORK");
  };
  const attempt = tab.requests.write("post", "/admin/users", {});
  await sent.promise;
  s.hooks.status = () => s.denied(503);
  await status(tab);
  done.release();
  await assert.rejects(attempt);
  s.changeCookieOwner(null);
  assert.equal(await tab.requests.recheck(), false);
  assert.match(tab.message, /操作结果待核对.*勿重复提交.*登录已失效/);
  assert.doesNotMatch(tab.message, /PRIVATE|已保存/);
  assert.equal(count, 1);
  await login(tab);
  assert.equal(tab.message, "");
});

test("UX09 区分登录请求的断网和异常响应，都不认定正确与否也不复用", async t => {
  const s = setup(t);
  const tab = s.tab();
  await tab.initialize();
  for (const [reply, message] of [
    [() => { throw new AxiosError("PRIVATE", "ERR_NETWORK"); }, /检查网络/],
    [() => s.ok({ extra: "PRIVATE" }), /未收到有效的登录响应/]
  ]) {
    s.hooks.login = reply;
    assert.equal(await tab.requests.login("first", crypto.randomUUID()), false);
    assert.match(tab.message, message);
    assert.match(tab.message, /登录结果无法确认.*重新登录/);
    assert.doesNotMatch(tab.message, /PRIVATE|密码错误|核对登录信息/);
    assert.equal(tab.canRecheck, false);
    assert.equal(s.marker().state, "uncertain");
  }
  assert.equal(s.counts.refresh, 0);
});

const profile = (nickname, id = "1", username = "first") => ({
  id, username, status: "NORMAL", protectedAccount: null, actions: [],
  profile: { nickname, phone: "PRIVATE", email: null, avatar: null }
});
const edit = (tab, nickname, id = "1") => tab.requests.write("put", "/admin/users/" + id + "/profile", { nickname });
const nextTurn = () => new Promise(resolve => setImmediate(resolve));

test("UX08 本人更新只同步昵称，其他标签独立读取 /me，不存储或广播资料，不重置现有资格", async t => {
  const s = setup(t, true);
  const first = s.tab(), sibling = s.tab();
  s.hooks.context = () => s.ok({ permissions: ["user:update"], menus: [] });
  await login(first);
  await sibling.initialize();
  const previous = s.marker();
  const before = first.context;
  const started = gate(), release = gate();
  let reads = 0;
  s.hooks.me = async owner => {
    reads++;
    started.release();
    await release.promise;
    return s.ok({ ...owner, nickname: "在线最新昵称" });
  };
  s.hooks.business = () => s.ok(profile("甲"));
  await edit(first, " 甲　");
  await started.promise;
  assert.deepEqual(first.account, { username: "first", userId: "1", nickname: "甲" });
  assert.equal(first.context, before);
  assert.equal(sibling.account.nickname, null);
  assert.deepEqual(s.notices, [previous.epoch]);
  assert.deepEqual(s.marker(), previous);
  assert.doesNotMatch(JSON.stringify([...s.contents.values()]), /甲|PRIVATE/);
  release.release();
  await nextTurn();
  assert.equal(reads, 1);
  assert.deepEqual(sibling.account, { username: "first", userId: "1", nickname: "在线最新昵称" });
});

test("UX08 编辑他人、错配或不完整的本人回执不会冒认身份或通知其他标签", async t => {
  const s = setup(t, true);
  const tab = s.tab();
  await login(tab);
  const original = tab.account;
  s.hooks.business = () => s.ok(profile("他人", "2", "second"));
  await edit(tab, "他人", "2");
  for (const saved of [profile("本人", "2"), profile("本人", "1", "second"), profile(""), profile("旧昵称"),
    { ...profile("本人"), status: "DISABLED" }]) {
    s.hooks.business = () => s.ok(saved);
    await assert.rejects(edit(tab, "本人"), e => e.stage === "unknown");
  }
  assert.deepEqual(s.notices, []);
  assert.equal(tab.account, original);
  assert.ok(tab.canAccess);
});

test("历史定位头只随固定本人历史请求发送，不进结果或其他读请求", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const root = "/admin/grants/v1/operations";
  const anchor = "A" + "e".repeat(32);
  let sends = 0;
  s.hooks.business = (endpoint, config) => {
    sends++;
    assert.equal(endpoint, root + "/history");
    assert.equal(config.headers.get("X-Grant-View"), "retained");
    assert.equal(config.headers.get("X-Reference-Grant-Directory"), "current");
    assert.equal(config.headers.has("X-Grant-Directory"), false);
    assert.equal(config.headers.get("X-Grant-After"), anchor);
    assert.equal(config.headers.has("X-Grant-Operation"), false);
    return s.ok({ items: [], hasNext: false });
  };
  const send = (path, headers) => tab.requests.read(root + path, new AbortController().signal, "grantHistory", undefined, headers);
  const after = { "X-Grant-After": anchor };
  await send("/history", after);
  for (const path of ["/result", "/recent", "/history?actor=1"]) {
    await assert.rejects(send(path, after), /查证入口不匹配/);
    await assert.rejects(tab.requests.read(root + path, new AbortController().signal, false, undefined, after), /查证入口不匹配/);
    await assert.rejects(send(path), /查证入口不匹配/);
  }
  for (const headers of [{ "X-Grant-After": "C" + "0".repeat(32) }, { "X-Grant-Operation": "sample" },
      { "X-Reference-Grant-Directory": "current" }, { ...after, "X-Reference-Grant-Directory": "other" },
      { "X-Grant-After": "1" }, { ...after, "X-Grant-Operation": "sample" }, { ...after, extra: "test" }]) {
    await assert.rejects(send("/history", headers), /查证入口不匹配/);
  }
  assert.equal(sends, 1);
});

test("全部待核只能用本人 /history 和活动项定位，视图及目录头由发送层独立设置", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const root = "/admin/grants/v1/operations";
  const anchors = [];
  s.hooks.business = (endpoint, config) => {
    assert.equal(endpoint, root + "/history");
    assert.equal(config.headers.get("X-Grant-View"), "pending");
    assert.equal(config.headers.get("X-Reference-Grant-Directory"), "current");
    anchors.push(config.headers.get("X-Grant-After"));
    return s.ok({ view: "pending", items: [], hasNext: false });
  };
  const send = (path, headers) => tab.requests.read(root + path, new AbortController().signal, "grantPending", undefined, headers);
  const id = "e".repeat(32);
  await send("/history");
  await send("/history", { "X-Grant-After": "A" + id });
  for (const path of ["/history?actor=1", "/result", "/recent", "/search?mode=exact&page=1"]) {
    await assert.rejects(send(path), /查证入口不匹配/);
  }
  for (const headers of [{ "X-Grant-View": "recent" }, { "X-Grant-View": "retained" }, { "X-Grant-After": "C" + id },
      { "X-Grant-Operation": id }, { "X-Grant-After": "A" + id, "X-Grant-View": "pending" }]) {
    await assert.rejects(send("/history", headers), /查证入口不匹配/);
  }
  assert.deepEqual(anchors, [undefined, "A" + id]);
});

test("筛选和统计只允许已核实的读取组合，快速续页头不能丢失或串入精确页", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const root = "/admin/grants/v1/operations/search?";
  const requests = [];
  s.hooks.business = (endpoint, config) => {
    requests.push([endpoint, config.headers.get("X-Grant-After")]);
    assert.equal(config.headers.get("X-Grant-View"), "retained");
    assert.equal(config.headers.get("X-Reference-Grant-Directory"), "current");
    return s.ok({ items: [], hasNext: false });
  };
  const send = (query, headers) => tab.requests.read(root + query, new AbortController().signal, "grantHistory", undefined, headers);
  const anchor = "C" + "e".repeat(32);
  const after = { "X-Grant-After": anchor };
  const first = "mode=fast&position=first&from=2026-12-20&action=REVOKE_ROLE";
  const next = first.replace("first", "after");
  const exact = "mode=exact&page=2";
  await send(first);
  await send(next, after);
  await send(exact);
  await assert.rejects(send(next), /查证入口不匹配/);
  await assert.rejects(send(next, { ...after, "X-Grant-Operation": "id" }), /查证入口不匹配/);
  for (const query of [first, exact]) await assert.rejects(send(query, after), /查证入口不匹配/);
  for (const query of [first + "&page=1", first + "&action=REVOKE_ROLE", exact + "&actor=1", exact + "&page=3",
    exact + "&to=2026-02-29", "mode=exact&page=0", "mode=exact&page=51", "mode=fast"]) {
    await assert.rejects(send(query), /查证入口不匹配/);
  }
  assert.deepEqual(requests, [[root + first, undefined], [root + next, anchor], [root + exact, undefined]]);
});

test("本人历史窗口的目录标记不扩散到后台待核、查号、旧列表或其他入口", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const root = "/admin/grants/v1/operations";
  const requests = [];
  s.hooks.business = (endpoint, config) => {
    requests.push([endpoint, config.headers.get("X-Reference-Grant-Directory")]);
    assert.equal(config.headers.get("X-Grant-View"), endpoint === root + "/history" ? "retained" : undefined);
    assert.equal(config.headers.has("X-Grant-After"), false);
    return s.ok({ items: [], hasNext: false });
  };
  await tab.requests.read(root + "/history", new AbortController().signal, "grantHistory");
  for (const path of ["/history", "/recent", "/result", "/history?actor=1"]) {
    const key = path === "/result" ? { "X-Grant-Operation": "a".repeat(32) } : undefined;
    await tab.requests.read(root + path, new AbortController().signal, false, undefined, key);
  }
  assert.deepEqual(requests, [[root + "/history", "current"], [root + "/history", undefined], [root + "/recent", undefined],
    [root + "/result", undefined], [root + "/history?actor=1", undefined]]);
});

test("UX08 浏览器未提供跨页通知时，切回窗口与缓存恢复均在线核对，卸载后停止", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const context = tab.context;
  let reads = 0;
  s.hooks.me = owner => s.ok({ ...owner, nickname: "昵称" + ++reads, phone: "PRIVATE" });
  window.dispatchEvent(new Event("focus"));
  await nextTurn();
  assert.deepEqual(tab.account, { userId: "1", username: "first", nickname: "昵称1" });
  window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: true }));
  await nextTurn();
  assert.deepEqual(tab.account, { userId: "1", username: "first", nickname: "昵称2" });
  assert.equal(tab.context, context);
  tab.$dispose();
  window.dispatchEvent(new Event("focus"));
  await nextTurn();
  assert.equal(reads, 2);
});

test("UX08 本人资料回执迟于换号且尚无存储事件，不得显示成功或通知新身份", async t => {
  const s = setup(t, true);
  const tab = s.tab();
  await login(tab);
  const started = gate(), release = gate();
  s.hooks.business = async () => {
    started.release();
    await release.promise;
    return s.ok(profile("甲"));
  };
  const pending = edit(tab, "甲");
  await started.promise;
  s.contents.set(markerKey, JSON.stringify({ epoch: crypto.randomUUID(), state: "active", userId: "2" }));
  release.release();
  await assert.rejects(pending, error => error.stage === "unknown");
  assert.equal(tab.account, null);
  assert.deepEqual(s.notices, []);
  assert.doesNotMatch(tab.message + tab.operationNotice, /已保存|甲/);
});

test("UX08 另一标签较早的资料读取不能覆盖本页新改名、退出或换号后的身份", async t => {
  const s = setup(t, true);
  for (const mode of ["edit", "logout", "switch"]) {
    const first = s.tab(), other = s.tab();
    await login(first);
    await other.initialize();
    const started = gate(), release = gate();
    s.hooks.me = async owner => {
      started.release();
      await release.promise;
      return s.ok({ ...owner, nickname: "早先的昵称" });
    };
    s.hooks.business = () => s.ok(profile("甲"));
    await edit(first, "甲");
    await started.promise;
    s.hooks.me = undefined;
    if (mode === "edit") {
      s.hooks.business = () => s.ok(profile("乙"));
      await edit(other, "乙");
    } else if (mode === "logout") {
      await other.logout();
    } else {
      await login(other, "second");
    }
    release.release();
    await nextTurn();
    if (mode === "logout") assert.equal(other.account, null);
    else if (mode === "edit") assert.equal(other.account.nickname, "乙");
    else assert.deepEqual(other.account, { username: "second", userId: "2", nickname: null });
    first.$dispose();
    other.$dispose();
  }
});

test("UX08 在线核对异号、响应异常时旧标签停访，原页保留已核实结果", async t => {
  const s = setup(t, true);
  const first = s.tab();
  await login(first);
  for (const reply of [s.ok({ username: "second", userId: "2", nickname: "PRIVATE" }), s.denied(503)]) {
    const other = s.tab();
    await other.initialize();
    s.hooks.me = () => reply;
    s.hooks.business = () => s.ok(profile("甲"));
    await edit(first, "甲");
    await nextTurn();
    assert.equal(other.canAccess, false);
    assert.equal(other.account, null);
    assert.match(other.message, /暂停访问/);
    assert.doesNotMatch(other.message, /PRIVATE/);
    assert.equal(first.account.nickname, "甲");
    other.$dispose();
    s.hooks.me = undefined;
  }
});

test("A03 注销收到非契约 401 不重提，不承诺服务端已清除", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.hooks.logout = () => s.denied(401);
  await tab.logout();
  assert.equal(s.counts.logout, 1);
  assert.equal(s.counts.refresh, 0);
  assert.equal(s.marker().state, "logout-uncertain");
  assert.match(tab.message, /尚未确认/);
});

test("A04 非预期 200 不报告改密完成，不重复提交，不复制 Axios 明文", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  let calls = 0;
  s.hooks.write = () => { calls++; return s.ok(true); };
  await assert.rejects(tab.requests.write("put", "/account/password", { newPassword: "PRIVATE" }),
    error => error.stage === "unknown" && !JSON.stringify(error).includes("PRIVATE"));
  assert.equal(calls, 1);
  assert.equal(tab.canAccess, true);
  assert.doesNotMatch(tab.message, /密码已修改/);
});

test("A25 区分前置 CSRF、明确拒绝和契约外 403，目标请求仅发一次", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  let calls = 0;
  const submit = () => tab.requests.write("post", "/admin/warehouses", {});
  const rejection = { status: 403, data: { code: "CORE_FORBIDDEN", message: "Access denied", data: null }, headers: { "content-type": "application/json" } };
  s.hooks.business = () => { calls++; return rejection; };
  s.hooks.csrf = () => rejection;
  await assert.rejects(submit(), error => error.stage === "preflight" && error.message.includes("尚未发出"));
  assert.equal(calls, 0);
  s.hooks.csrf = undefined;
  await assert.rejects(submit(), error => error.stage === "rejected" && error.message.includes("未获授权"));
  s.hooks.business = () => {
    calls++;
    return { ...rejection, data: { ...rejection.data, message: "PRIVATE" }, headers: { "content-type": "application/json", "x-request-id": "wh-3" } };
  };
  await assert.rejects(submit(), error => error.stage === "unknown" && error.reference === "wh-3" && !error.message.includes("PRIVATE"));
  assert.equal(calls, 2);
  assert.equal(s.counts.refresh, 0);
});

test("A05/A22 成功后读取 5xx 或断网仍停访，只给无明细完成提示，换号后清除", async t => {
  const s = setup(t);
  for (const path of ["/admin/users", "/admin/products"]) {
    const tab = s.tab();
    await login(tab);
    const account = { id: "12", username: "staff", status: "NORMAL", profile: { nickname: "PRIVATE", avatar: null, phone: null,
      email: null }, protectedAccount: false, actions: [] };
    let calls = 0;
    s.hooks.business = url => {
      if (url === path) {
        calls++;
        return s.ok(path.endsWith("users") ? account : { id: "12", version: 1 });
      }
      if (path.endsWith("users")) return { ...s.denied(503), headers: { "x-request-id": "read-1" } };
      throw new Error("PRIVATE");
    };
    assert.equal((await tab.requests.write("post", path, {})).id, "12");
    await assert.rejects(tab.requests.read(path + "?pageNumber=1", new AbortController().signal, true));
    assert.equal(calls, 1);
    assert.equal(tab.canAccess, false);
    assert.equal(tab.account, null);
    assert.match(tab.message, /已保存，刷新失败/);
    if (path.endsWith("users")) assert.match(tab.message, /read-1/);
    assert.doesNotMatch(tab.message, /PRIVATE|staff/);
    await login(tab, "second");
    assert.doesNotMatch(tab.message, /已保存/);
  }
});

test("UX14 普通读取中断后主动核验，恢复前不暴露原页或已撤资格，只保留已保存事实", async t => {
  const s = setup(t);
  const tab = s.tab();
  s.hooks.context = () => s.ok({ permissions: ["product:read"], menus: [] });
  await login(tab);
  const original = s.marker();
  let writes = 0, reads = 0;
  s.hooks.business = (_, config) => {
    if (config.method === "post") {
      writes++;
      return s.ok({ id: "23", version: 1 });
    }
    reads++;
    return { ...s.denied(503), headers: { "x-request-id": "after-save-1" } };
  };
  await tab.requests.write("post", "/admin/products", {});
  await assert.rejects(tab.requests.read("/admin/products?pageNumber=1", new AbortController().signal, true));
  assert.equal(tab.account, null);
  assert.equal(tab.context, null);
  assert.equal(tab.canRecheck, true);
  assert.match(tab.message, /已保存，刷新失败.*after-save-1/);
  assert.equal(s.counts.refresh, 0);
  const started = gate(), release = gate();
  s.hooks.me = owner => s.ok({ ...owner, nickname: "最新昵称" });
  s.hooks.context = async () => {
    started.release();
    await release.promise;
    return s.ok({ permissions: ["organization:read"], menus: [] });
  };
  const pending = tab.requests.recheck();
  await started.promise;
  assert.equal(tab.canRecheck, false);
  assert.equal(tab.canAccess, false);
  assert.equal(tab.account, null);
  assert.equal(tab.context, null);
  assert.equal(await tab.requests.recheck(), false);
  assert.equal(await tab.requests.login("second", crypto.randomUUID()), false);
  release.release();
  assert.equal(await pending, true);
  assert.equal(tab.canAccess, true);
  assert.equal(tab.account.nickname, "最新昵称");
  assert.equal(tab.has("product:read"), false);
  assert.equal(tab.has("organization:read"), true);
  assert.match(tab.operationNotice, /已保存.*勿重复提交/);
  assert.equal(s.counts.refresh, 1);
  assert.equal(s.counts.login, 1);
  assert.equal(writes, 1);
  assert.equal(reads, 1);
  assert.deepEqual(s.marker(), original);
  assert.equal(await tab.requests.recheck(), false);
});

test("UX14 再次停访沿用本人未关闭的保存提醒，核对后不再提示", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.hooks.business = () => s.denied(503);
  const outage = saved => assert.rejects(tab.requests.read("/admin/products", new AbortController().signal, saved));
  await outage(true);
  assert.equal(await tab.requests.recheck(), true);
  await outage(false);
  assert.match(tab.message, /本次已保存/);
  assert.equal(await tab.requests.recheck(), true);
  assert.match(tab.operationNotice, /本次已保存.*勿重复提交/);
  tab.dismissOperationNotice();
  await outage(false);
  assert.doesNotMatch(tab.message, /本次已保存/);
  assert.equal(await tab.requests.recheck(), true);
  assert.equal(tab.operationNotice, "");
});

test("UX14 并发读取先停访，在途写只提示待核对，范围预览不误报，恢复不重放", async t => {
  const s = setup(t);
  const tab = s.tab();
  for (const preview of [false, true]) {
    await login(tab);
    const sent = gate(), release = gate();
    let count = 0;
    s.hooks.business = async () => {
      count++;
      sent.release();
      await release.promise;
      return s.ok({ id: "23", version: 1 });
    };
    const writing = tab.requests.write("post", preview ? "/admin/users/1/warehouse-scope/impact" : "/admin/products",
      { name: "PRIVATE" });
    await sent.promise;
    s.hooks.status = () => s.denied(503);
    await status(tab);
    assert.equal(tab.canRecheck, true);
    assert.equal(tab.message.includes("结果待核对"), !preview);
    assert.doesNotMatch(tab.message, /PRIVATE|已保存/);
    release.release();
    await assert.rejects(writing);
    assert.equal(await tab.requests.recheck(), true);
    assert.equal(tab.operationNotice.includes("结果待核对"), !preview);
    assert.doesNotMatch(tab.operationNotice, /PRIVATE|已保存/);
    assert.equal(count, 1);
    await login(tab, "second");
    assert.equal(tab.operationNotice, "");
  }
});

test("UX14 同时回读两份保存记录，另一路先停访，旧回读结束不影响新身份", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const started = gate(), release = gate();
  let reads = 0;
  s.hooks.business = async () => {
    if (++reads === 1) {
      started.release();
      await release.promise;
    }
    return s.ok({ name: "PRIVATE" });
  };
  const verify = () => tab.requests.read("/admin/products", new AbortController().signal, true);
  const slow = verify();
  await started.promise;
  await verify();
  s.hooks.status = () => s.denied(503);
  await status(tab);
  assert.match(tab.message, /已保存.*工作台.*联系管理员/);
  assert.doesNotMatch(tab.message, /结果待核对|PRIVATE/);
  await login(tab, "second");
  release.release();
  await assert.rejects(slow);
  await status(tab);
  assert.doesNotMatch(tab.message, /已保存|结果待核对|PRIVATE/);
  assert.equal(reads, 2);
});

test("UX14 写入遇非契约 403 且核权 503 仍需核对，明确拒绝和预览均不误报", async t => {
  const s = setup(t);
  const tab = s.tab();
  for (const mode of ["unknown", "rejected", "preview"]) {
    s.hooks.context = undefined;
    await login(tab);
    let writes = 0;
    s.hooks.business = () => {
      writes++;
      return { ...s.denied(403), data: { code: "CORE_FORBIDDEN",
        message: mode === "rejected" ? "Access denied" : "PRIVATE", data: null } };
    };
    s.hooks.context = () => s.denied(503);
    const url = mode === "preview" ? "/admin/users/1/warehouse-scope/impact" : "/admin/warehouses";
    await assert.rejects(tab.requests.write("post", url, {}));
    assert.equal(tab.canRecheck, true);
    assert.equal(tab.message.includes("结果待核对"), mode === "unknown");
    assert.doesNotMatch(tab.message, /已保存|PRIVATE/);
    s.hooks.context = undefined;
    assert.ok(await tab.requests.recheck());
    assert.equal(tab.operationNotice.includes("结果待核对"), mode === "unknown");
    assert.equal(writes, 1);
  }
});

test("UX14 断网后前置未发可人工再核，已轮换但结果不明时不得继续", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.hooks.status = () => { throw new AxiosError("PRIVATE", "ERR_NETWORK"); };
  await assert.rejects(status(tab));
  assert.match(tab.message, /检查网络/);
  assert.ok(tab.canRecheck);
  s.hooks.csrf = () => { throw new AxiosError("PRIVATE", "ERR_NETWORK"); };
  assert.equal(await tab.requests.recheck(), false);
  assert.match(tab.message, /尚未发出/);
  assert.equal(tab.canRecheck, true);
  assert.equal(s.counts.refresh, 0);
  s.hooks.csrf = undefined;
  s.hooks.refresh = () => { throw new Error("PRIVATE"); };
  assert.equal(await tab.requests.recheck(), false);
  assert.equal(s.marker().state, "uncertain");
  assert.equal(tab.canRecheck, false);
  assert.match(tab.message, /无法确认.*重新登录/);
  assert.doesNotMatch(tab.message, /PRIVATE|已保存/);
  assert.equal(await tab.requests.recheck(), false);
  assert.equal(s.counts.refresh, 1);
  assert.equal(s.counts.status, 1);
});

test("UX14 只核验本人原有登录世代，锁前换号、遗留标记与 Cookie 归属变化均不可恢复", async t => {
  const s = setup(t);
  const tab = s.tab();
  s.hooks.status = () => s.denied(503);
  for (const mode of ["epoch", "id", "uncertain", "logout-uncertain", "refreshing", "signed-out", "cookie"]) {
    await login(tab);
    await status(tab);
    assert.ok(tab.canRecheck);
    const mark = s.marker();
    if (mode === "cookie") s.changeCookieOwner("second");
    else {
      if (mode === "epoch") mark.epoch = crypto.randomUUID();
      else if (mode === "id") mark.userId = "2";
      else mark.state = mode;
      s.contents.set(markerKey, JSON.stringify(mark));
    }
    const before = s.counts.refresh;
    assert.equal(await tab.requests.recheck(), false, mode);
    assert.equal(tab.account, null);
    assert.equal(tab.canRecheck, false);
    assert.equal(tab.canAccess, false);
    assert.equal(s.counts.refresh - before, mode === "cookie" ? 1 : 0);
  }
});

test("UX14 协议异常不是断网，轮换前校验期间标记变更也不得继续", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.hooks.status = () => { throw new Error("PRIVATE"); };
  await assert.rejects(status(tab));
  assert.equal(tab.canRecheck, false);
  assert.equal(tab.canAccess, false);
  assert.doesNotMatch(tab.message, /PRIVATE|检查网络/);
  await login(tab);
  s.hooks.status = () => s.denied(503);
  await status(tab);
  assert.equal(tab.canRecheck, true);
  s.hooks.csrf = () => { throw new Error("PRIVATE"); };
  assert.equal(await tab.requests.recheck(), false);
  assert.equal(tab.canRecheck, false);
  assert.doesNotMatch(tab.message, /检查网络|PRIVATE/);
  s.hooks.csrf = undefined;
  await login(tab);
  s.hooks.status = () => { throw new AxiosError("PRIVATE", "ECONNABORTED"); };
  await assert.rejects(status(tab));
  assert.equal(tab.canRecheck, true);
  s.hooks.csrf = () => {
    s.contents.set(markerKey, JSON.stringify({ ...s.marker(), state: "uncertain" }));
    return s.ok({ token: "test" });
  };
  assert.equal(await tab.requests.recheck(), false);
  assert.equal(tab.canRecheck, false);
  assert.equal(s.counts.refresh, 0);
  assert.equal(s.marker().state, "uncertain");
});

test("UX14 重新核验期间迟到的身份或菜单响应不能覆盖其他标签的新登录", async t => {
  const s = setup(t);
  const tab = s.tab();
  for (const step of ["me", "context"]) {
    await login(tab);
    s.hooks.business = () => s.denied(503);
    await assert.rejects(tab.requests.read("/admin/products", new AbortController().signal, true));
    const started = gate(), release = gate();
    s.hooks[step] = async owner => {
      started.release();
      await release.promise;
      return s.ok(owner ?? { permissions: ["product:read"], menus: [] });
    };
    const pending = tab.requests.recheck();
    await started.promise;
    const other = { epoch: crypto.randomUUID(), userId: "2", state: "active" };
    s.contents.set(markerKey, JSON.stringify(other));
    release.release();
    assert.equal(await pending, false);
    assert.deepEqual(s.marker(), other);
    assert.equal(tab.account, null);
    assert.equal(tab.context, null);
    assert.equal(tab.canRecheck, false);
    assert.match(tab.message, /登录状态已更改/);
    assert.doesNotMatch(tab.message, /已保存/);
    s.hooks[step] = undefined;
  }
});

test("UX14 普通核对缺少最新权限时不放行，不把身份失效或授权查证故障变成恢复入口", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  s.hooks.business = () => s.denied(503);
  await assert.rejects(tab.requests.read("/admin/grants/v1/operations/recent", new AbortController().signal));
  assert.equal(tab.canRecheck, false);
  assert.equal(tab.canAccess, true);
  s.hooks.status = () => s.denied(503);
  await status(tab);
  s.hooks.context = () => s.denied(503);
  assert.equal(await tab.requests.recheck(), false);
  assert.equal(tab.account, null);
  assert.equal(tab.context, null);
  assert.equal(tab.canAccess, false);
  assert.equal(tab.canRecheck, false);
  s.hooks.context = undefined;
  await login(tab);
  s.hooks.status = () => s.denied(401);
  await status(tab);
  assert.equal(tab.canRecheck, false);
  assert.equal(await tab.requests.recheck(), false);
  assert.equal(s.counts.refresh, 2);
});

test("A02 轮换响应丢失时保留认证不确定，未发出任何业务写入", async t => {
  const s = setup(t);
  const tab = s.tab();
  s.hooks.lifetime = () => -100;
  await login(tab);
  let calls = 0;
  s.hooks.refresh = () => { throw new Error("PRIVATE"); };
  s.hooks.write = () => { calls++; return s.ok({}); };
  await assert.rejects(tab.requests.write("post", "/admin/users", {}), error => error.stage === "preflight");
  assert.equal(calls, 0);
  assert.equal(tab.canAccess, false);
  assert.equal(s.marker().state, "uncertain");
  assert.match(tab.message, /尚未发出/);
  assert.doesNotMatch(tab.message, /PRIVATE/);
});

test("A18 仅采纳 JSON 组织输入拒绝，代理改写媒体类型后保留未知且不重发", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const message = "名称不能超过 120 个字符";
  let calls = 0;
  for (const type of ["application/json", "text/html"]) {
    s.hooks.business = () => {
      calls++;
      return { status: 400, headers: { "content-type": type },
        data: { code: "ORGANIZATION_INVALID_INPUT", message, data: null } };
    };
    await assert.rejects(tab.requests.write("post", "/admin/organizations", {}), error =>
      type === "application/json" ? error.stage === "rejected" && error.message === message
        : error.stage === "unknown" && !error.message.includes(message));
  }
  assert.equal(calls, 2);
});

test("A22 收到代理伪造的已知码或非 JSON 响应，不能显示正文或重提", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  let calls = 0;
  for (const headers of [{ "content-type": "text/html" }, {}]) {
    s.hooks.business = () => {
      calls++;
      return { status: 409, headers,
        data: { code: "REFERENCE_POLICY_CONFLICT", message: "商品编码已使用，请检查已有商品或更换编码。", data: null } };
    };
    await assert.rejects(tab.requests.write("post", "/admin/products", {}), e => e.stage === "unknown" && !e.message.includes("商品编码已使用"));
  }
  s.hooks.business = () => ({ ...s.ok({ id: "3", version: 1 }), headers: {} });
  await assert.rejects(tab.requests.write("post", "/admin/products", {}), e => e.stage === "unknown");
  assert.equal(calls, 2);
});

test("A22 迟到回执不得进入已切换身份的会话", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const started = gate(), delayed = gate();
  s.hooks.business = async () => {
    started.release();
    await delayed.promise;
    return s.ok({ id: "12", version: 1 });
  };
  const pending = tab.requests.write("post", "/admin/products", {});
  await started.promise;
  s.contents.set(markerKey, JSON.stringify({ state: "active", epoch: crypto.randomUUID(), userId: "2" }));
  s.announce();
  delayed.release();
  await assert.rejects(pending, e => e.stage === "unknown");
  assert.equal(tab.canAccess, false);
  assert.match(tab.message, /状态已更改/);
  assert.doesNotMatch(tab.message, /已保存|12/);
});

function operation(tab, denied = () => {}) {
  let active = true;
  return {
    current() { return active && tab.has("user:update"); },
    denied() { active = false; denied(); },
    close() { active = false; }
  };
}

test("WP05 A22 等待续期、Cookie 锁或 CSRF 时操作失效，即使同一身份重获资格也不能发旧请求", async t => {
  const s = setup(t);
  const tab = s.tab();
  const allowed = () => s.ok({ permissions: ["user:update"], menus: [] });
  s.hooks.context = allowed;
  let sends = 0;
  s.hooks.business = () => { sends++; return { status: 204, headers: {} }; };
  const path = "/admin/users/2/status";
  for (const step of ["refresh", "lock", "csrf"]) {
    s.hooks.lifetime = path => step === "refresh" && path === "/auth/login" ? -10 : 60000;
    await login(tab);
    const held = gate(), release = gate();
    const wait = async () => { held.release(); await release.promise; };
    if (step === "lock") navigator.locks.request("test", wait);
    if (step === "refresh") s.hooks.refresh = wait;
    if (step === "csrf") s.hooks.csrf = async () => { await wait(); return s.ok({ token: "test" }); };
    const guard = operation(tab);
    const result = tab.requests.write("put", path, {}, guard);
    await held.promise;
    guard.close();
    release.release();
    await assert.rejects(result, error => error.stage === "preflight" && /未发出/.test(error.message));
    assert.equal(sends, 0);
    assert.match(tab.operationNotice, /未发出/);
    tab.dismissOperationNotice();
    assert.equal(tab.operationNotice, "");
    s.hooks.csrf = s.hooks.refresh = undefined;
  }
  await tab.requests.write("put", path, {}, operation(tab));
  assert.equal(sends, 1, "重新核实后发起的独立提交不受旧请求影响");
});

test("WP05 A22 真实状态 403 先关闭受影响读写，再刷新；失败也不能恢复旧操作", async t => {
  const s = setup(t);
  const tab = s.tab();
  for (const write of [false, true]) {
    s.hooks.context = () => s.ok({ permissions: ["user:update"], menus: [] });
    await login(tab);
    const started = gate(), finish = gate();
    const order = [];
    const guard = operation(tab, () => order.push("clear"));
    s.hooks.business = () => ({ status: 403, data: { code: "PERMISSION_ACCESS_DENIED",
      message: "权限操作未获授权", data: null }, headers: { "content-type": "application/json" } });
    s.hooks.context = async () => {
      order.push("context");
      started.release();
      await finish.promise;
      return s.ok({ permissions: null });
    };
    const pending = write ? tab.requests.write("put", "/admin/users/2/profile", {}, guard)
      : tab.requests.read("/admin/users/2", new AbortController().signal, false, guard);
    await started.promise;
    assert.deepEqual(order, ["clear", "context"]);
    assert.equal(guard.current(), false);
    finish.release();
    await assert.rejects(pending, error => error.status === 403 && error.stage === "rejected");
    assert.equal(tab.context, null);
    if (write) assert.match(tab.operationNotice, /拒绝/);
  }
});

test("WP05 A22 已发一次的回执只保留同身份可用事实，过期仓库预览没有写入完成提示", async t => {
  const s = setup(t);
  const tab = s.tab();
  s.hooks.context = () => s.ok({ permissions: ["user:update"], menus: [] });
  await login(tab);
  const path = "/admin/users/2/roles/3";
  for (const [reply, stage, hint] of [[true, "confirmed", /已保存/], [false, "confirmed", /未发生变更/],
    ["PRIVATE", "unknown", /尚未确认/], [null, "unknown", /尚未确认/]]) {
    const guard = operation(tab);
    let calls = 0;
    s.hooks.business = () => {
      calls++;
      guard.close();
      if (reply === null) throw new Error("PRIVATE");
      return s.ok(reply);
    };
    await assert.rejects(tab.requests.write("put", path, {}, guard), error => error.stage === stage);
    assert.equal(calls, 1);
    assert.match(tab.operationNotice, hint);
    assert.doesNotMatch(tab.operationNotice, /PRIVATE|users|roles/);
  }
  await login(tab, "second");
  assert.equal(tab.operationNotice, "");
  const guard = operation(tab);
  s.hooks.business = () => {
    guard.close();
    return s.ok({ changed: false, requiresCheck: false, sensitive: [], fingerprint: "a".repeat(64),
      creationBefore: null, creationAfter: null });
  };
  await assert.rejects(tab.requests.write("post", "/admin/users/2/warehouse-scope/impact", {}, guard),
    error => error.stage === "read");
  assert.equal(tab.operationNotice, "");
});

test("WP05 A22 写后读取迟到只能保留已保存事实，普通迟到读取及续期后失效的 GET 不回填", async t => {
  const s = setup(t);
  const tab = s.tab();
  s.hooks.context = () => s.ok({ permissions: ["user:update"], menus: [] });
  await login(tab);
  for (const saved of [false, true]) {
    const guard = operation(tab);
    s.hooks.business = () => { guard.close(); return s.ok({ private: "PRIVATE" }); };
    await assert.rejects(tab.requests.read("/admin/users/2", new AbortController().signal, saved, guard));
    assert.equal(tab.operationNotice.includes("已保存"), saved);
    assert.doesNotMatch(tab.operationNotice, /PRIVATE/);
  }
  const guard = operation(tab);
  let reads = 0;
  s.hooks.business = () => { reads++; return s.denied(401); };
  s.hooks.refresh = () => guard.close();
  await assert.rejects(tab.requests.read("/admin/users/2", new AbortController().signal, false, guard));
  assert.equal(reads, 1);
});

test("WP05 A22 持有 Cookie 锁时不能等待另一次续期，待核对的办理不发出", async t => {
  const s = setup(t);
  const tab = s.tab();
  s.hooks.context = () => s.ok({ permissions: ["user:update"], menus: [] });
  await login(tab);
  const guard = operation(tab);
  let verifying = false, sends = 0;
  guard.canSend = () => !verifying;
  s.hooks.csrf = () => { verifying = true; return s.ok({ token: "test" }); };
  s.hooks.business = () => { sends++; return { status: 204, headers: {} }; };
  await assert.rejects(tab.requests.write("put", "/admin/users/2/status", {}, guard),
    error => error.stage === "preflight" && /尚未发出.*核对/.test(error.message));
  assert.equal(sends, 0);
  assert.equal(tab.operationNotice, "");
  assert.ok(guard.current(), "核对尚未完成不等于已失权");
});

test("WP05R 八向登记和执行在续期、客户端锁、请求校验后分别核实失效窗口", async t => {
  const s = setup(t);
  const tab = s.tab();
  s.hooks.context = () => s.ok({ permissions: ["user:update"], menus: [] });
  let sends = 0;
  s.hooks.business = () => { sends++; return s.ok({}); };
  const ops = "/admin/grants/v1/operations";
  for (const resource of ["roles/2/permissions/3", "users/2/roles/3", "roles/2/status", "permissions/3/status"]) {
    for (const expected of [true, false]) {
      for (const register of [true, false]) {
        for (const step of ["refresh", "lock", "csrf"]) {
          s.hooks.lifetime = url => step === "refresh" && url === "/auth/login" ? -1 : 60000;
          await login(tab);
          const reached = gate(), release = gate();
          const wait = async () => { reached.release(); await release.promise; };
          if (step === "lock") navigator.locks.request("busy", wait);
          if (step === "refresh") s.hooks.refresh = wait;
          if (step === "csrf") s.hooks.csrf = async () => { await wait(); return s.ok({ token: "test" }); };
          const guard = operation(tab);
          const status = resource.endsWith("/status");
          const method = register ? "post" : expected || status ? "put" : "delete";
          const path = register ? ops : "/admin/grants/v1/" + resource;
          const body = register ? { expected } : status ? { enabled: expected } : undefined;
          const headers = register ? undefined : { "X-Grant-Operation": "test", "X-Grant-Proof": "test" };
          const result = tab.requests.grantWrite(method, path, body, guard, headers);
          await reached.promise;
          guard.close();
          release.release();
          await assert.rejects(result, error => error.stage === "preflight" && /尚未发出/.test(error.message));
          assert.equal(sends, 0, [resource, method, expected, step].join(" "));
          assert.match(tab.operationNotice, register ? /登记.*尚未发出/ : /已登记.*尚未发出.*核对/);
          assert.doesNotMatch(tab.operationNotice, /users|roles|permissions|test/);
          tab.dismissOperationNotice();
          s.hooks.csrf = s.hooks.refresh = undefined;
        }
      }
    }
  }
});

test("A22 授权窗口失效按发送点提示，切换身份后不显示旧办理", async t => {
  const s = setup(t);
  const tab = s.tab();
  const ops = "/admin/grants/v1/operations";
  for (const step of ["停止前", "登记后", "执行后", "停止后", "切人"]) {
    s.hooks.context = () => s.ok({ permissions: ["user:update"], menus: [] });
    await login(tab);
    const guard = operation(tab);
    const execution = step === "执行后";
    const path = step.startsWith("停止") ? ops + "/seal" : execution ? "/admin/grants/v1/roles/2/status" : ops;
    const before = step === "停止前" || step === "切人";
    let sends = 0;
    s.hooks.csrf = () => {
      if (before) guard.close();
      if (step === "切人") {
        s.contents.set(markerKey, JSON.stringify({ state: "active", epoch: crypto.randomUUID(), userId: "2" }));
        s.announce();
      }
      return s.ok({ token: "test" });
    };
    s.hooks.business = () => { sends++; guard.close(); return s.ok({}); };
    const headers = execution ? { "X-Grant-Operation": "test", "X-Grant-Proof": "test" } : undefined;
    await assert.rejects(tab.requests.grantWrite(execution ? "put" : "post", path, {}, guard, headers),
      error => error.stage === (before ? "preflight" : "unknown"));
    assert.equal(sends, before ? 0 : 1);
    if (step === "切人") assert.equal(tab.operationNotice, "");
    else if (before) assert.match(tab.operationNotice, /停止.*尚未发出/);
    else {
      assert.match(tab.operationNotice, /核对/);
      assert.doesNotMatch(tab.operationNotice, /已保存|已停止|已失败/);
      if (execution) assert.doesNotMatch(tab.operationNotice, /未发出/);
    }
    tab.dismissOperationNotice();
    s.hooks.csrf = s.hooks.business = undefined;
  }
});

test("WP05R 两种查证键只进入原结果请求头，服务暂不可用时保留身份和后续查证能力", async t => {
  const s = setup(t);
  const tab = s.tab();
  await login(tab);
  const path = "/admin/grants/v1/operations/result";
  for (const name of ["X-Grant-Operation", "X-Grant-Registration"]) {
    let sends = 0;
    s.hooks.business = (endpoint, config) => {
      assert.equal(endpoint, path);
      assert.equal(config.headers.get(name), "sample");
      assert.equal(config.headers.has(name === "X-Grant-Registration" ? "X-Grant-Operation" : "X-Grant-Registration"), false);
      sends++;
      return sends === 1 ? s.denied(503) : s.ok({ ok: true });
    };
    const read = () => tab.requests.read(path, new AbortController().signal, false, undefined, { [name]: "sample" });
    await assert.rejects(read(), error => error.status === 503);
    assert.ok(tab.canAccess);
    assert.deepEqual(await read(), { ok: true });
    await assert.rejects(tab.requests.read("/admin/roles", new AbortController().signal, false, undefined, { [name]: "sample" }));
    assert.equal(sends, 2);
  }
});

test("WP05R 登记冲突只解释精确业务拒绝，坏回执和已发出后的取消都不能报告已保存", async t => {
  const s = setup(t);
  const tab = s.tab();
  s.hooks.context = () => s.ok({ permissions: ["user:update"], menus: [] });
  await login(tab);
  const path = "/admin/grants/v1/operations";
  let calls = 0;
  const conflict = { code: "REFERENCE_GRANT_ACTIVE", data: null, message: "该目标有未决办理，请先核对或联系值守人员。" };
  for (const [status, data, stage] of [[409, conflict, "rejected"], [409, { ...conflict, message: "private" }, "unknown"],
    [204, "", "unknown"], [200, s.ok(true).data, "unknown"], [200, s.ok({}).data, "unknown"]]) {
    const guard = operation(tab);
    s.hooks.business = () => {
      calls++;
      if (status === 200 && typeof data.data === "object") guard.close();
      return { status, data, headers: { "content-type": "application/json" } };
    };
    await assert.rejects(tab.requests.grantWrite("post", path, {}, guard),
      e => e.stage === stage && !/已保存|private/.test(e.message));
  }
  assert.equal(calls, 5);
  assert.ok(tab.canAccess);
});
