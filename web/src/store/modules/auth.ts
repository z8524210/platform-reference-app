import { computed, onScopeDispose, ref, shallowRef } from "vue";
import { defineStore } from "pinia";
import { isAxiosError } from "axios";
import { AuthError, csrfToken, decodeAccount, obtainAccess, readAccount, revoke, type Access, type Account } from "../../api/auth.ts";
import { parseAccess, readData, type AccessContext } from "../../api/access.ts";
import { grantData, readReceipt } from "../../api/receipts.ts";
import { validGrantSearch } from "../../api/grantQuery.ts";
import { grantResource, object, requestReference, responseError, support, unknownWrite } from "../../api/feedback.ts";
import { strip } from "../../api/input.ts";
import { http } from "../../utils/http/index.ts";
import {
  canCoordinate, logoutUncertain, markerKey, readMarker, uncertain, unsupported,
  withCookieLock, writeMarker, type Marker, type MarkerState
} from "../../utils/http/session.ts";

type Phase = "initializing" | "anonymous" | "logging-in" | "authenticated" | "refreshing" | "logging-out" | "unavailable";
const changed = "浏览器登录状态已更改，请确认账户后重新登录。";
const savedBeforePause = "本次已保存，刷新失败。";
interface PauseFacts { saved: boolean; pending: boolean }
function pauseSummary(facts?: PauseFacts) {
  if (!facts) return "";
  return (facts.saved ? savedBeforePause : "") + (facts.pending ? "有操作结果待核对，请勿重复提交。" : "");
}

/** 由办理窗口核对目标、当前资格和不可复用的操作序号。明确拒绝时先同步清理该次操作。 */
export interface OperationGuard {
  current(): boolean;
  denied(): void;
  canSend?(): boolean;
}

type ResultKey = { "X-Grant-Registration": string } | { "X-Grant-Operation": string } | { "X-Grant-After": string };
type ReadHeaders = ResultKey | {
  "X-Grant-View": "retained" | "pending";
  "X-Reference-Grant-Directory"?: "current";
  "X-Grant-After"?: string;
};
type GrantHeaders = { "X-Grant-Operation": string; "X-Grant-Proof": string };
const operations = "/admin/grants/v1/operations";

// 只有发送层知道请求是否已交给网络。原窗口失效后只提示办理阶段，不携带对象、回执或凭据。
function grantNotice(path: string, attempted: boolean) {
  if (path === operations) return attempted
    ? "登记结果请在「我的授权办理」核对，未继续发出业务请求。"
    : "本次授权登记请求尚未发出，请按当前资格重新打开并核对。";
  if (path === operations + "/seal") return attempted
    ? "停止结果待核对，请查看「我的授权办理」，勿重复提交。"
    : "停止请求尚未发出，请重新核对原办理。";
  return attempted
    ? "授权办理结果请在「我的授权办理」核对，勿重复提交。"
    : "本次已登记，业务请求尚未发出。请在「我的授权办理」核对原申请，勿重复提交。";
}

function checkOperation(guard?: Pick<OperationGuard, "current">) {
  if (guard && !guard.current()) throw new AuthError("本次操作已失效，请重新打开并核对。");
}

function explanation(error: unknown): string {
  return error instanceof AuthError ? error.message : "无法连接认证服务，请检查网络后重试。";
}

/** 重定向到意外路径等协议异常不能推断成普通断网。 */
function disconnected(error: unknown) {
  return isAxiosError(error) && !error.response && ["ERR_NETWORK", "ECONNABORTED", "ETIMEDOUT"].includes(error.code ?? "");
}

/** 仅前置读取的明确网络或服务故障可以再次主动核验，其他异常也可能没有状态码。 */
class ExchangePreflightError extends AuthError {
  readonly retryable: boolean;

  constructor(login: boolean, cause: unknown) {
    const status = cause instanceof AuthError ? cause.status : 0;
    const offline = disconnected(cause);
    const reason = cause instanceof AuthError || offline ? explanation(cause) : "未取得预期服务响应，请从正式入口重新登录。";
    super((login ? "登录" : "续期") + "请求尚未发出，未完成请求校验。" + reason, status, "preflight");
    this.retryable = offline || (status >= 500 && status < 600);
  }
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
  // 窗口可能已卸载。仅在同一身份保留非敏感的办理结果，不把回执、目标或原输入交给新窗口。
  const operationNotice = ref("");
  const resumed = shallowRef<PauseFacts>();
  const shownNotice = computed(() => pauseSummary(resumed.value) +
    (resumed.value?.saved && !resumed.value.pending ? "请返回原页面核对，勿重复提交。" : "") + operationNotice.value);
  function dismissOperationNotice() {
    operationNotice.value = "";
    resumed.value = undefined;
  }
  let contextSequence = 0;
  const checkingAccess = ref(false);
  const supported = canCoordinate();
  const canAccess = computed(() => account.value !== null && (phase.value === "authenticated" || phase.value === "refreshing"));
  // 凭据留在闭包内，不进入 Pinia 的快照、持久化或标签页通信。
  let access: Access | null = null;
  let epoch = "";
  let version = 0;
  let initialization: Promise<void> | undefined;
  let refreshFlight: Promise<void> | undefined;
  let profileRead: AbortController | undefined;
  // 仅在内存记住普通读取中断前的核对条件，不保留凭据、原页面、表单或提交内容。
  const paused = shallowRef<{ epoch: string; userId: string; facts: PauseFacts }>();
  // 所有提交均持有同一把 Cookie 锁。只记在途写入的本页版本，不记录目标和输入。
  let writing: number | undefined;
  // 任一路读取都可能先失败。计数按本次登录隔离，旧请求结束时只能修改旧的计数。
  let verifying = { saved: 0, pending: 0 };
  const canRecheck = computed(() => phase.value === "unavailable" && !!paused.value);

  function clear(next: Phase, detail = "") {
    profileRead?.abort();
    verifying = { saved: 0, pending: 0 };
    paused.value = undefined;
    contextSequence++;
    checkingAccess.value = false;
    context.value = null;
    contextError.value = "";
    dismissOperationNotice();
    access = null;
    account.value = null;
    phase.value = next;
    message.value = detail;
  }

  // 失效响应只说明身份。是否有提交、回执或待核对的操作由本页发送和回读阶段决定。
  function interruptedFacts(): PauseFacts {
    return {
      saved: verifying.saved > 0 || !!resumed.value?.saved,
      pending: writing === version || verifying.pending > 0 || !!resumed.value?.pending
    };
  }

  function pauseReading(reason: string, recoverable: boolean) {
    const mark = synchronize();
    if (!mark) return;
    const eligible = recoverable && phase.value === "authenticated" && mark.state === "active" &&
      mark.userId === account.value?.userId;
    const facts = interruptedFacts();
    version++;
    clear("unavailable", pauseSummary(facts) + reason);
    if (eligible && mark.userId) paused.value = { epoch, userId: mark.userId, facts };
  }

  function checkIntent(expected: number) {
    if (version !== expected) throw new AuthError(changed);
  }

  // storage 事件可能积压；直接读取当前标记，并在 bfcache 恢复后再核对。
  function synchronize() {
    if (!supported) return;
    try {
      const current = readMarker();
      if (current.epoch === epoch) return current;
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
  function onPageShow(event: PageTransitionEvent) {
    synchronize();
    if (event.persisted) void reloadProfile();
  }

  // 通知中只有已有的随机登录世代。其他标签须用自己的在线身份读取 /me。
  let profiles: BroadcastChannel | undefined;
  if (supported) {
    try {
      profiles = new window.BroadcastChannel("reference.auth.profile.v1");
      profiles.onmessage = event => { if (event.data === epoch) void reloadProfile(); };
    } catch {
      // 站点策略禁用跨页通知时，在用户切回窗口时核对。
      window.addEventListener("focus", reloadProfile);
    }
  }
  window.addEventListener("storage", onStorage);
  window.addEventListener("pageshow", onPageShow);
  onScopeDispose(() => {
    profiles?.close();
    profileRead?.abort();
    window.removeEventListener("focus", reloadProfile);
    window.removeEventListener("storage", onStorage);
    window.removeEventListener("pageshow", onPageShow);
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
  async function exchangeLocked(mark: Marker, expected: number, credentials?: { username: string; password: string }) {
    let csrf: string;
    try {
      csrf = await csrfToken();
    } catch (cause) {
      throw new ExchangePreflightError(!!credentials, cause);
    }
    checkIntent(expected);
    const current = assertEpoch(mark.epoch);
    if (current.state !== mark.state || current.userId !== mark.userId) throw new AuthError(changed);
    const next = credentials ? { epoch: crypto.randomUUID(), userId: null } : mark;
    publish({ epoch: next.epoch, userId: next.userId, state: credentials ? "logging-in" : "refreshing" });
    let issued: Access;
    try {
      issued = await obtainAccess(csrf, credentials);
    } catch (error) {
      assertEpoch(next.epoch);
      const denied = error instanceof AuthError && error.status === 401 && error.stage === "rejected";
      terminal(denied ? "signed-out" : "uncertain");
      if (error instanceof AuthError && error.stage === "rejected") throw error;
      if (credentials) {
        const detail = error instanceof AuthError ? support(error.reference, error.code) : "";
        const reason = error instanceof AuthError && error.status >= 500 ? "登录服务暂不可用。"
          : disconnected(error) ? "连接中断，请检查网络。" : "未收到有效的登录响应。";
        throw new AuthError(reason + "登录结果无法确认，请稍后重新登录。" + detail);
      }
      throw new AuthError(`${explanation(error)} ${uncertain}`);
    }
    let who: Account;
    try {
      who = await readAccount(issued);
    } catch (error) {
      assertEpoch(next.epoch);
      // POST 的响应已收到。原账户的绑定仍然可验证，读取故障不等于 Cookie 轮换结果未知。
      if (next.userId && !(error instanceof AuthError && error.status === 401)) {
        publish({ epoch: next.epoch, userId: next.userId, state: "active" });
      } else {
        terminal(error instanceof AuthError && error.status === 401 ? "signed-out" : "uncertain");
      }
      throw new AuthError("未能核实当前账户。" + explanation(error),
        error instanceof AuthError ? error.status : 0);
    }
    assertEpoch(next.epoch);
    if (next.userId !== null && next.userId !== who.userId) {
      terminal("uncertain");
      throw new AuthError(changed);
    }
    // 退出可以在当前标签页立即取消原意图。先收尾 Cookie 已知的轮换，再决定是否接受内存令牌。
    publish({ epoch: next.epoch, userId: who.userId, state: "active" });
    checkIntent(expected);
    return { who, issued, identity: next.epoch };
  }

  function accept(who: Account, issued: Access) {
    profileRead?.abort();
    account.value = who;
    access = issued;
    phase.value = "authenticated";
    message.value = "";
  }

  async function issueLocked(mark: Marker, expected: number, credentials?: { username: string; password: string }) {
    const { who, issued, identity } = await exchangeLocked(mark, expected, credentials);
    checkIntent(expected);
    accept(who, issued);
    await refreshContextAfterRenewal(expected, identity);
  }

  function fail(expected: number, error: unknown, facts = interruptedFacts()) {
    if (version === expected) {
      const denied = error instanceof AuthError && error.status === 401;
      clear(denied ? "anonymous" : "unavailable", pauseSummary(facts) + explanation(error));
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

  /** 只从已知的普通读取中断恢复。重新核实原账户和当前权限后才能离开登录页。 */
  async function recheck(): Promise<boolean> {
    const original = paused.value;
    if (!original || !canRecheck.value) return false;
    const expected = ++version;
    clear("logging-in", pauseSummary(original.facts));
    try {
      await withCookieLock(async () => {
        checkIntent(expected);
        const mark = assertEpoch(original.epoch);
        requireActive(mark);
        if (mark.userId !== original.userId) throw new AuthError(changed);
        const { who, issued } = await exchangeLocked(mark, expected);
        const result = await loadContext(issued);
        checkIntent(expected);
        const current = assertEpoch(original.epoch);
        if (current.state !== "active" || current.userId !== original.userId) throw new AuthError(changed);
        context.value = decodeContext(result);
        resumed.value = original.facts;
        accept(who, issued);
      });
      return expected === version && canAccess.value;
    } catch (error) {
      const current = expected === version ? synchronize() : undefined;
      if (!current) return false;
      // 本次核验本身可能得到了明确失效响应。换号已由 synchronize 拦截。
      fail(expected, error, original.facts);
      if (current.epoch === original.epoch && current.state === "active" && current.userId === original.userId &&
          error instanceof ExchangePreflightError && error.retryable) paused.value = original;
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
  async function get(path: string, signal: AbortSignal, keepReceipt = false, guard?: Pick<OperationGuard, "current">, lookup?: ReadHeaders) {
    // 仅本次同一身份下的后续读取可说明已保存。停访时不携带任何账户、业务标识或明细。
    signal.throwIfAborted();
    checkOperation(guard);
    const expected = version;
    const identity = epoch;
    let token = checkRead(expected, identity);
    const expired = token.expires <= Date.now();
    const send = async (credential: Access) => {
      signal.throwIfAborted();
      checkOperation(guard);
      try {
        return await http.get<unknown>(path, {
          headers: { ...lookup, Authorization: `Bearer ${credential.token}` }, signal
        });
      } catch (cause) {
        if (!keepReceipt && !signal.aborted && version === expected && (!guard || guard.current())) {
          checkRead(expected, identity);
          const offline = disconnected(cause);
          pauseReading(offline ? "无法连接服务，已暂停访问。请检查网络后重试。"
            : "未取得预期服务响应，已暂停访问。请从正式入口重新登录。", offline);
        }
        signal.throwIfAborted();
        throw new AuthError("无法连接服务，请检查网络后重新读取。");
      }
    };
    if (expired) {
      await refresh(expected, identity, token);
      token = checkRead(expected, identity);
    }
    let response = await send(token);
    checkRead(expected, identity);
    checkOperation(guard);
    if (!expired && response.status === 401 && !signal.aborted) {
      await refresh(expected, identity, token);
      response = await send(checkRead(expected, identity));
      checkRead(expected, identity);
      checkOperation(guard);
    }
    if (response.status === 401 || (!keepReceipt && response.status >= 500)) {
      const failure = responseError(path, response.status, response.data, response.headers["x-request-id"]);
      if (response.status === 401) {
        pauseReading("本次身份未能核实，请重新登录。" + support(failure.reference, failure.code), false);
      } else {
        const reason = path.split("?", 1)[0] === "/admin/user-directory" && response.status === 500
          ? failure.message : (path === "/system/status"
            ? "工作台未能读取服务状态，已暂停访问。请稍后重试，持续失败请联系管理员。"
            : "读取服务异常，已暂停访问。请稍后重试。") + support(failure.reference, failure.code);
        pauseReading(reason, response.status < 600);
      }
    }
    return { status: response.status, body: response.data, requestId: response.headers["x-request-id"] };
  }

  // 跨页通知只触发读取。本人再次编辑、续期或换号后，旧响应不能恢复旧昵称或使新身份停访。
  async function reloadProfile() {
    const owner = account.value;
    if (!owner || !canAccess.value) return;
    profileRead?.abort();
    const request = new AbortController();
    profileRead = request;
    const expected = version;
    const identity = epoch;
    const current = () => !request.signal.aborted && version === expected && account.value === owner;
    try {
      const result = await get("/auth/me", request.signal, false, { current });
      if (!current()) return;
      checkRead(expected, identity);
      const latest = decodeAccount(result.status, result.body, result.requestId);
      if (latest.userId !== owner.userId || latest.username !== owner.username) throw new AuthError(changed);
      account.value = latest;
    } catch (cause) {
      if (!current()) return;
      version++;
      const detail = cause instanceof AuthError && cause.reference ? support(cause.reference) : "";
      clear("unavailable", "当前账户信息未能核实，已暂停访问。请重新登录。" + detail);
    } finally {
      if (profileRead === request) profileRead = undefined;
    }
  }

  function updateProfile(path: string, input: unknown, saved: ReturnType<typeof readReceipt>, body: unknown, requestId: unknown) {
    const owner = account.value;
    if (!owner || path !== "/admin/users/" + owner.userId + "/profile") return;
    if (!saved || typeof saved !== "object" || !("profile" in saved) || saved.id !== owner.userId ||
        saved.username !== owner.username || saved.status !== "NORMAL" || !saved.profile.nickname ||
        !object(input) || typeof input.nickname !== "string" || saved.profile.nickname !== strip(input.nickname)) {
      throw unknownWrite(path, 200, requestReference(body, requestId));
    }
    profileRead?.abort();
    account.value = { ...owner, nickname: saved.profile.nickname };
    try {
      profiles?.postMessage(epoch);
    } catch {
      // 通知故障不能把已核实的写入降为未知。
      operationNotice.value = "本人资料已保存，请刷新其他标签页核对。";
    }
  }

  type ContextResult = { status: number; body: unknown; requestId: unknown };
  function decodeContext(result: ContextResult) {
    return parseAccess(readData(result.status, result.body, "/auth/access-context", result.requestId));
  }
  async function loadContext(token: Access): Promise<ContextResult> {
    const result = await http.get<unknown>("/auth/access-context", { headers: { Authorization: `Bearer ${token.token}` } });
    return { status: result.status, body: result.data, requestId: result.headers["x-request-id"] };
  }
  async function replaceContext(load: () => Promise<ContextResult>) {
    const sequence = ++contextSequence;
    checkingAccess.value = true;
    try {
      const next = decodeContext(await load());
      if (sequence === contextSequence) {
        context.value = next;
        contextError.value = "";
      }
    } catch (error) {
      if (sequence === contextSequence) {
        context.value = null;
        contextError.value = explanation(error);
      }
    } finally {
      if (sequence === contextSequence) checkingAccess.value = false;
    }
  }

  // 登录或轮换已经持有 Cookie 锁。只使用刚核验的 Bearer，避免再次进入刷新流程。
  function refreshContextAfterRenewal(expected: number, identity: string) {
    return replaceContext(async () => {
      const token = checkRead(expected, identity);
      const result = await loadContext(token);
      checkRead(expected, identity);
      return result;
    });
  }
  async function refreshContext(afterGrant = false) {
    const expected = version;
    await replaceContext(() => get("/auth/access-context", new AbortController().signal, afterGrant));
    if (afterGrant && version === expected && canAccess.value && !context.value) {
      operationNotice.value = "已取得本次办理终态，当前资格待刷新。请按本人权限到「我的授权办理」核对。";
    }
  }

  function has(permission: string) {
    return context.value?.permissions.includes(permission) === true;
  }

  async function read(path: string, signal: AbortSignal, purpose: boolean | "removalReview" | "grantHistory" | "grantPending" = false,
    guard?: OperationGuard, lookup?: ResultKey) {
    const pending = purpose === "grantPending";
    const query = purpose === "grantHistory" && validGrantSearch(path, !!lookup && "X-Grant-After" in lookup);
    const history = path === operations + "/history" || query;
    if (((pending || purpose === "grantHistory") && !history) ||
        (path.split("?", 1)[0] === operations + "/search" && !query)) throw new AuthError("查证入口不匹配。");
    if (lookup) {
      lookup = { ...lookup };
      const names = Object.keys(lookup);
      const valid = "X-Grant-After" in lookup
        ? history && /^[AC](?!0{32}$)[a-f0-9]{32}$/.test(lookup["X-Grant-After"]) &&
          (!pending || lookup["X-Grant-After"].startsWith("A"))
        : path === operations + "/result" && ["X-Grant-Registration", "X-Grant-Operation"].includes(names[0]);
      if (names.length !== 1 || !valid) throw new AuthError("查证入口不匹配。");
    }
    const afterSave = purpose === true;
    // 仅解除前附加核对的角色和完整绑定允许独立读取失败，不计入已保存的回读。
    const removalReview = purpose === "removalReview";
    if (removalReview && !/^\/admin\/roles\/[1-9]\d*(?:\/permissions)?$/.test(path)) throw new AuthError("解除核对入口不匹配。");
    // 仓库业务读失败只使该份资料不可用。已确认回执和待核对草稿留在当前页，身份、换号和 401/403 仍按原流程处理。
    const endpoint = path.split("?", 1)[0];
    const keepReceipt = removalReview || endpoint.startsWith("/admin/grants/v1/") ||
      (afterSave && /^\/admin\/(?:roles|permissions|users\/\d+\/roles)(?:\/|$)/.test(endpoint)) ||
      /^\/admin\/warehouses(?:\/(?:\d+|organizations))?$/.test(endpoint) ||
      /^\/admin\/users\/\d+\/(?:warehouse-scope|restore-impact|roles\/\d+\/removal-impact)$/.test(endpoint) ||
      /^\/admin\/(?:roles|permissions)\/\d+\/disable-impact$/.test(endpoint) ||
      /^\/admin\/roles\/\d+\/permissions\/\d+\/removal-impact$/.test(endpoint);
    const expected = version;
    const checks = verifying;
    if (afterSave) checks.saved++;
    try {
      // 后台首读也要核实全保留期视图。只有本人打开窗口时才请求目录资料。
      const headers: ReadHeaders | undefined = history ? {
        ...lookup, "X-Grant-View": pending ? "pending" : "retained",
        ...((pending || purpose === "grantHistory") && { "X-Reference-Grant-Directory": "current" as const })
      } : lookup;
      const result = await get(path, signal, keepReceipt, guard, headers);
      if (result.status === 403 && version === expected) {
        if (guard?.current()) guard.denied();
        await refreshContext();
      } else {
        checkOperation(guard);
      }
      return readData(result.status, result.body, path, result.requestId);
    } finally {
      if (afterSave) checks.saved--;
      if (afterSave && version === expected && canAccess.value && guard && !guard.current()) {
        operationNotice.value = "本次已保存，原窗口已失效，请按当前资格重新核对。";
      }
    }
  }

  // 独立办理通道只接受协议头，登记、执行和明确停止分别占用一次 Cookie 锁。
  function grantWrite(method: "post" | "put" | "delete", path: string, body: unknown, guard: OperationGuard,
    headers?: GrantHeaders) {
    if (method === "post" ? ![operations, operations + "/seal"].includes(path) || !!headers
      : !grantResource.test(path) || !headers || (method === "delete" && path.endsWith("/status"))) {
      throw new AuthError("办理入口不匹配。", 0, "preflight");
    }
    return sendOnce(method, path, body, guard, { headers });
  }

  function write(method: "post" | "put" | "delete", path: string, body?: unknown, guard?: OperationGuard) {
    if (path.startsWith("/admin/grants/")) throw new AuthError("请通过授权办理入口确认。", 0, "preflight");
    return sendOnce(method, path, body, guard) as Promise<ReturnType<typeof readReceipt>>;
  }

  // 单次提交。锁内再次核对世代，避免等待期间换号后携带新 Cookie 发出旧表单。
  async function sendOnce(method: "post" | "put" | "delete", path: string, body?: unknown, guard?: OperationGuard,
    grant?: { headers?: GrantHeaders }): Promise<unknown> {
    const expected = version;
    const identity = epoch;
    let attempted = false;
    const preview = method === "post" && /^\/admin\/users\/\d+\/warehouse-scope\/impact$/.test(path);
    let data: unknown;
    try {
      const bearer = checkRead(expected, identity);
      checkOperation(guard);
      if (bearer.expires <= Date.now()) await refresh(expected, identity, bearer);
      checkOperation(guard);
      await withCookieLock(async () => {
        checkRead(expected, identity);
        checkOperation(guard);
        const csrf = await csrfToken();
        const token = checkRead(expected, identity);
        checkOperation(guard);
        // 重新核对资格也可能等待 Cookie 锁。锁内禁止等待第二次续期，由用户核实后独立提交。
        if (guard?.canSend?.() === false || (grant && (checkingAccess.value || token.expires <= Date.now()))) throw new AuthError("正在核对最新资格，请核实后重新提交。");
        attempted = true;
        if (!preview) writing = expected;
        let response;
        try {
          response = await http.request<unknown>({
            method, url: path, data: body, headers: { ...grant?.headers, Authorization: `Bearer ${token.token}`, "X-XSRF-TOKEN": csrf }
          });
        } finally {
          writing = undefined;
        }
        checkRead(expected, identity);
        // 本人改密的 403 也可能是原密码不匹配，保留同一人的纠错窗口。
        if (response.status === 403 && path !== "/account/password" && guard?.current()) guard.denied();
        const requestId = response.headers["x-request-id"];
        if (grant) {
          data = grantData(method, path, response.status, response.data, requestId);
        } else {
          const saved = readReceipt(method, path, body, response.status, response.data, requestId);
          updateProfile(path, body, saved, response.data, requestId);
          data = saved;
        }
        if (path === "/account/password") {
          let detail = "密码已修改，请使用新密码重新登录。";
          try {
            terminal("signed-out");
          } catch {
            detail += "浏览器登录状态未能同步，请关闭其他标签页。";
          }
          version++;
          clear("anonymous", detail);
        }
      });
      if (path !== "/account/password" && guard && !guard.current()) {
        if (grant) throw unknownWrite(path);
        if (preview) throw new AuthError("本次预览已失效，请重新核对。");
        throw new AuthError((data as ReturnType<typeof readReceipt>) === false
          ? "已收到回执，本次未发生变更。" : "本次已保存，请按当前资格重新核对。",
          0, "confirmed");
      }
    } catch (cause) {
      const failed = cause instanceof AuthError ? cause : undefined;
      if (!attempted && failed?.status === 403 && version === expected && guard?.current()) guard.denied();
      const error = !attempted
        ? new AuthError("本次业务请求尚未发出。" + explanation(cause), failed?.status, "preflight", failed?.code, failed?.reference)
        : preview ? failed ?? new AuthError("范围预览读取失败，请重新核对。")
        : failed && failed.stage !== "read" ? failed : unknownWrite(path, failed?.status, failed?.reference);
      if (version === expected && identity === epoch && canAccess.value && guard && !guard.current() && !preview) {
        operationNotice.value = grant ? grantNotice(path, attempted)
          : error.stage === "preflight" ? "本次业务请求尚未发出，请重新打开并核对。"
          : error.stage === "rejected" ? "本次操作已被拒绝，请按当前资格重新核对。"
          : error.message;
      }
      if (!attempted && version === expected && !canAccess.value) {
        // 续期失败已执行停访，当前页面可能被卸载，登录页仍需说明目标未发出。
        message.value = error.message;
      } else if (version === expected && error.status === 401) {
        clear("unavailable", error.stage === "rejected" ? error.message : "当前身份未能核实，请重新登录。" + error.message);
        version++;
      } else if (version === expected && error.status === 403) {
        const checks = verifying;
        const unresolved = attempted && !preview && error.stage === "unknown";
        if (unresolved) checks.pending++;
        try {
          await refreshContext();
        } finally {
          if (unresolved) checks.pending--;
        }
      }
      throw error;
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
              if (!(error instanceof AuthError && error.stage === "rejected" && error.status === 401)) throw error;
              needsRefresh = true;
            }
          }
          if (needsRefresh) {
            const csrf = await csrfToken();
            try {
              bearer = await obtainAccess(csrf);
            } catch (error) {
              if (!(error instanceof AuthError && error.stage === "rejected" && error.status === 401)) throw error;
              terminal("signed-out");
              clear("anonymous", "此浏览器的登录凭据已失效，本地登录状态已清除。");
              return;
            }
            if ((await readAccount(bearer)).userId !== userId) throw new AuthError(changed);
            await revoke(bearer, await csrfToken());
          }
          terminal("signed-out");
          clear("anonymous", "已退出登录。");
        } catch (cause) {
          terminal("logout-uncertain");
          const detail = cause instanceof AuthError && cause.reference ? support(cause.reference, cause.code) : "";
          throw new AuthError(logoutUncertain + detail);
        }
      });
    } catch (cause) {
      if (version === expected) clear("unavailable",
        cause instanceof AuthError && cause.message.startsWith(logoutUncertain) ? cause.message : logoutUncertain);
    }
  }
  // Pinia 的开发工具会记录 action 的参数和异常。敏感 HTTP 方法作为普通方法提供，
  // 防止密码及 Axios 异常内的请求头进入动作时间线。
  const getStatus = (signal: AbortSignal) => get("/system/status", signal);
  const requests = Object.freeze({ login, recheck, getStatus, read, write, grantWrite });
  return { phase, message, account, canAccess, canRecheck, supported, checkingAccess, context, contextError, operationNotice: shownNotice, dismissOperationNotice,
    has, refreshContext, initialize, logout, requests };
});
