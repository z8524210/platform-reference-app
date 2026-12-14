import { computed, onScopeDispose, ref, shallowRef } from "vue";
import { defineStore } from "pinia";
import { AuthError, csrfToken, obtainAccess, readAccount, revoke, type Access, type Account } from "../../api/auth.ts";
import { parseAccess, readData, type AccessContext } from "../../api/access.ts";
import { http } from "../../utils/http/index.ts";
import {
  canCoordinate, logoutUncertain, markerKey, readMarker, uncertain, unsupported,
  withCookieLock, writeMarker, type Marker, type MarkerState
} from "../../utils/http/session.ts";

type Phase = "initializing" | "anonymous" | "logging-in" | "authenticated" | "refreshing" | "logging-out" | "unavailable";
const changed = "浏览器登录状态已更改，请确认账户后重新登录。";

function explanation(error: unknown): string {
  return error instanceof AuthError ? error.message : "无法连接认证服务，请检查网络后重试。";
}

function markerMessage(state: MarkerState): string {
  if (state === "logging-out" || state === "logout-uncertain") return logoutUncertain;
  return state === "signed-out" ? "" : uncertain;
}

export const useAuthStore = defineStore("auth", () => {
  const phase = ref<Phase>("initializing");
  const message = ref("");
  const account = shallowRef<Account | null>(null);
  const context = shallowRef<AccessContext | null>(null);
  const contextError = ref("");
  let contextSequence = 0;
  const supported = canCoordinate();
  const canAccess = computed(() => account.value !== null && (phase.value === "authenticated" || phase.value === "refreshing"));
  // 凭据留在闭包内，不进入 Pinia 的快照、持久化或标签页通信。
  let access: Access | null = null;
  let epoch = "";
  let version = 0;
  let initialization: Promise<void> | undefined;
  let refreshFlight: Promise<void> | undefined;

  function clear(next: Phase, detail = "") {
    contextSequence++;
    context.value = null;
    contextError.value = "";
    access = null;
    account.value = null;
    phase.value = next;
    message.value = detail;
  }

  function checkIntent(expected: number) {
    if (version !== expected) throw new AuthError(changed);
  }

  // storage 事件可能积压；直接读取当前标记，并在 bfcache 恢复后再核对。
  function synchronize() {
    if (!supported) return;
    try {
      const current = readMarker();
      if (current.epoch === epoch) return;
      version++;
      epoch = current.epoch;
      const terminal = current.state === "uncertain" || current.state === "logout-uncertain";
      clear(terminal ? "unavailable" : "anonymous", terminal ? markerMessage(current.state) : changed);
    } catch {
      version++;
      clear("unavailable", unsupported);
    }
  }
  function onStorage(event: StorageEvent) {
    if (event.key === markerKey || event.key === null) synchronize();
  }
  window.addEventListener("storage", onStorage);
  window.addEventListener("pageshow", synchronize);
  onScopeDispose(() => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener("pageshow", synchronize);
  });

  function publish(mark: Marker) {
    writeMarker(mark);
    epoch = mark.epoch;
  }

  function terminal(state: "signed-out" | "uncertain" | "logout-uncertain") {
    publish({ epoch: crypto.randomUUID(), state, userId: null });
  }

  function assertEpoch(expected: string): Marker {
    const mark = readMarker();
    if (mark.epoch !== expected) {
      synchronize();
      throw new AuthError(changed);
    }
    return mark;
  }

  // 仅在持锁后判定中断。锁外看到 refreshing 通常意味着另一页仍在正常工作。
  function requireActive(mark: Marker) {
    if (mark.state === "active") return;
    if (mark.state === "refreshing" || mark.state === "logging-in" || mark.state === "logging-out") {
      terminal(mark.state === "logging-out" ? "logout-uncertain" : "uncertain");
    }
    throw new AuthError(markerMessage(mark.state) || "请先登录。");
  }

  /** 锁覆盖 CSRF、Cookie 轮换及真实 /me 核对。已发出的 POST 无法确定结果时禁止恢复。 */
  async function issueLocked(mark: Marker, expected: number, credentials?: { username: string; password: string }) {
    const csrf = await csrfToken();
    checkIntent(expected);
    const next = credentials ? { epoch: crypto.randomUUID(), userId: null } : mark;
    publish({ epoch: next.epoch, userId: next.userId, state: credentials ? "logging-in" : "refreshing" });
    let issued: Access;
    try {
      issued = await obtainAccess(csrf, credentials);
    } catch (error) {
      const denied = error instanceof AuthError && error.status === 401;
      terminal(denied ? "signed-out" : "uncertain");
      if (denied) throw error;
      throw new AuthError(`${explanation(error)} ${uncertain}`);
    }
    let who: Account;
    try {
      who = await readAccount(issued);
    } catch (error) {
      // POST 的响应已收到。原账户的绑定仍然可验证，读取故障不等于 Cookie 轮换结果未知。
      if (next.userId && !(error instanceof AuthError && error.status === 401)) {
        publish({ epoch: next.epoch, userId: next.userId, state: "active" });
      } else {
        terminal(error instanceof AuthError && error.status === 401 ? "signed-out" : "uncertain");
      }
      throw error;
    }
    if (next.userId !== null && next.userId !== who.userId) {
      terminal("uncertain");
      throw new AuthError(changed);
    }
    // 退出可以在当前标签页立即取消原意图。先收尾 Cookie 已知的轮换，再决定是否接受内存令牌。
    publish({ epoch: next.epoch, userId: who.userId, state: "active" });
    checkIntent(expected);
    account.value = who;
    access = issued;
    phase.value = "authenticated";
    message.value = "";
    await refreshContextAfterRenewal(expected, next.epoch);
  }

  function fail(expected: number, error: unknown) {
    if (version === expected) {
      const denied = error instanceof AuthError && error.status === 401;
      clear(denied ? "anonymous" : "unavailable", explanation(error));
    }
  }

  function initialize(): Promise<void> {
    if (initialization) return initialization;
    initialization = (async () => {
      if (!supported) {
        clear("unavailable", unsupported);
        return;
      }
      const expected = version;
      try {
        const initial = readMarker();
        epoch = initial.epoch;
        if (initial.state === "signed-out") {
          clear("anonymous");
          return;
        }
        await withCookieLock(async () => {
          checkIntent(expected);
          const mark = assertEpoch(initial.epoch);
          requireActive(mark);
          await issueLocked(mark, expected);
        });
      } catch (error) { fail(expected, error); }
    })();
    return initialization;
  }

  async function login(username: string, password: string): Promise<boolean> {
    if (!supported || phase.value === "logging-in" || phase.value === "logging-out") return false;
    const expected = ++version;
    clear("logging-in");
    try {
      const starting = readMarker().epoch;
      epoch = starting;
      await withCookieLock(async () => {
        checkIntent(expected);
        const mark = assertEpoch(starting);
        await issueLocked(mark, expected, { username, password });
      });
      return version === expected && canAccess.value;
    } catch (error) {
      fail(expected, error);
      return false;
    }
  }

  function refresh(expected: number, identity: string, rejected: Access): Promise<void> {
    if (refreshFlight) return refreshFlight;
    phase.value = "refreshing";
    refreshFlight = withCookieLock(async () => {
      checkIntent(expected);
      const mark = assertEpoch(identity);
      requireActive(mark);
      // 一个延迟的 401 可能来自上一次轮换前发出的读取。
      if (access !== rejected && access && access.expires > Date.now()) {
        phase.value = "authenticated";
        return;
      }
      await issueLocked(mark, expected);
    }).catch(error => {
      fail(expected, error);
      throw error;
    }).finally(() => { refreshFlight = undefined; });
    return refreshFlight;
  }

  function checkRead(expected: number, identity: string): Access {
    checkIntent(expected);
    const mark = assertEpoch(identity);
    if (!canAccess.value || !access || mark.userId !== account.value?.userId
      || (mark.state !== "active" && mark.state !== "refreshing")) throw new AuthError(changed);
    return access;
  }

  /** 仅已声明的幂等 GET 可自动刷新一次，原请求与恢复请求始终绑定相同身份世代。 */
  async function get(path: string, signal: AbortSignal, keepReceipt = false) {
    signal.throwIfAborted();
    const expected = version;
    const identity = epoch;
    let token = checkRead(expected, identity);
    const expired = token.expires <= Date.now();
    const send = async (credential: Access) => {
      signal.throwIfAborted();
      try {
        return await http.get<unknown>(path, {
          headers: { Authorization: `Bearer ${credential.token}` }, signal
        });
      } catch (error) {
        if (!keepReceipt && !signal.aborted && version === expected) {
          clear("unavailable", "无法连接服务，请检查网络后重新打开页面。");
          version++;
        }
        throw error;
      }
    };
    if (expired) {
      await refresh(expected, identity, token);
      token = checkRead(expected, identity);
    }
    let response = await send(token);
    checkRead(expected, identity);
    if (!expired && response.status === 401 && !signal.aborted) {
      await refresh(expected, identity, token);
      response = await send(checkRead(expected, identity));
      checkRead(expected, identity);
    }
    if (response.status === 401 || (!keepReceipt && response.status >= 500)) {
      // 权威依赖故障保留已知 Cookie 世代，用户可在服务恢复后重新打开页面。
      clear("unavailable", response.status === 401 ? "认证仍被拒绝，请重新登录。" : "服务暂不可用，请稍后重新打开页面。");
      version++;
    }
    return { status: response.status, body: response.data, requestId: response.headers["x-request-id"] };
  }

  type ContextResult = { status: number; body: unknown };
  async function replaceContext(load: () => Promise<ContextResult>) {
    const sequence = ++contextSequence;
    try {
      const result = await load();
      const next = parseAccess(readData(result.status, result.body));
      if (sequence === contextSequence) {
        context.value = next;
        contextError.value = "";
      }
    } catch (error) {
      if (sequence === contextSequence) {
        context.value = null;
        contextError.value = explanation(error);
      }
    }
  }

  // 登录或轮换已经持有 Cookie 锁。只使用刚核验的 Bearer，避免再次进入刷新流程。
  function refreshContextAfterRenewal(expected: number, identity: string) {
    return replaceContext(async () => {
      const token = checkRead(expected, identity);
      const result = await http.get<unknown>("/auth/access-context", { headers: { Authorization: `Bearer ${token.token}` } });
      checkRead(expected, identity);
      return { status: result.status, body: result.data };
    });
  }
  function refreshContext() {
    return replaceContext(() => get("/auth/access-context", new AbortController().signal));
  }

  function has(permission: string) {
    return context.value?.permissions.includes(permission) === true;
  }

  async function read(path: string, signal: AbortSignal) {
    // 仓库业务读失败只使该份资料不可用。已确认回执和待核对草稿留在当前页，身份、换号和 401/403 仍按原流程处理。
    const endpoint = path.split("?", 1)[0];
    const keepReceipt = /^\/admin\/warehouses(?:\/(?:\d+|organizations))?$/.test(endpoint) ||
      /^\/admin\/users\/\d+\/(?:warehouse-scope|restore-impact|roles\/\d+\/removal-impact)$/.test(endpoint) ||
      /^\/admin\/(?:roles|permissions)\/\d+\/disable-impact$/.test(endpoint) ||
      /^\/admin\/roles\/\d+\/permissions\/\d+\/removal-impact$/.test(endpoint);
    const result = await get(path, signal, keepReceipt);
    if (result.status === 403) await refreshContext();
    return readData(result.status, result.body);
  }

  // 单次提交。锁内再次核对世代，避免等待期间换号后携带新 Cookie 发出旧表单。
  async function write(method: "post" | "put" | "delete", path: string, body?: unknown) {
    const expected = version;
    const identity = epoch;
    const bearer = checkRead(expected, identity);
    if (bearer.expires <= Date.now()) {
      await refresh(expected, identity, bearer);
    }
    let data: unknown;
    try {
      await withCookieLock(async () => {
        checkRead(expected, identity);
        const csrf = await csrfToken();
        const token = checkRead(expected, identity);
        let response;
        try {
          response = await http.request<unknown>({
            method, url: path, data: body, headers: { Authorization: `Bearer ${token.token}`, "X-XSRF-TOKEN": csrf }
          });
        } catch {
          throw new AuthError("操作结果尚未确认，请重新读取相关记录；密码操作请核实登录情况。");
        }
        checkRead(expected, identity);
        data = readData(response.status, response.data);
        if (path === "/account/password") {
          terminal("signed-out");
          version++;
          clear("anonymous", "密码已修改，请使用新密码重新登录。");
        }
      });
    } catch (error) {
      if (error instanceof AuthError && error.status === 401 && version === expected) {
        clear("unavailable", "当前凭据已失效，请重新登录并核对操作结果。");
        version++;
      } else if (error instanceof AuthError && error.status === 403) {
        await refreshContext();
      }
      throw error instanceof AuthError ? error : new AuthError("无法完成请求校验，请检查连接。");
    }
    return data;
  }

  async function logout(): Promise<void> {
    if (!supported || !canAccess.value || !access || !account.value) return;
    const expected = ++version;
    const identity = epoch;
    const userId = account.value.userId;
    let bearer = access;
    clear("logging-out");
    try {
      await withCookieLock(async () => {
        checkIntent(expected);
        const mark = assertEpoch(identity);
        requireActive(mark);
        if (mark.userId !== userId) throw new AuthError(changed);
        publish({ epoch: crypto.randomUUID(), state: "logging-out", userId: null });
        try {
          // 在服务端与浏览器时钟有偏差时，只有明确的 Bearer 401 才允许走一次补充轮换。
          let needsRefresh = bearer.expires <= Date.now();
          if (!needsRefresh) {
            const csrf = await csrfToken();
            try {
              await revoke(bearer, csrf);
            } catch (error) {
              if (!(error instanceof AuthError && error.status === 401)) throw error;
              needsRefresh = true;
            }
          }
          if (needsRefresh) {
            const csrf = await csrfToken();
            try {
              bearer = await obtainAccess(csrf);
            } catch (error) {
              if (!(error instanceof AuthError && error.status === 401)) throw error;
              terminal("signed-out");
              clear("anonymous", "此浏览器的登录凭据已失效，本地登录状态已清除。");
              return;
            }
            if ((await readAccount(bearer)).userId !== userId) throw new AuthError(changed);
            await revoke(bearer, await csrfToken());
          }
          terminal("signed-out");
          clear("anonymous", "已退出登录。");
        } catch {
          terminal("logout-uncertain");
          throw new AuthError(logoutUncertain);
        }
      });
    } catch {
      if (version === expected) clear("unavailable", logoutUncertain);
    }
  }
  // Pinia 的开发工具会记录 action 的参数和异常。敏感 HTTP 方法作为普通方法提供，
  // 防止密码及 Axios 异常内的请求头进入动作时间线。
  const getStatus = (signal: AbortSignal) => get("/system/status", signal);
  const requests = Object.freeze({ login, getStatus, read, write });
  return { phase, message, account, canAccess, supported, context, contextError, has, refreshContext, initialize, logout, requests };
});
