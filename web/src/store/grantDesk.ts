import { computed, inject, onScopeDispose, provide, ref, shallowRef, watch, type InjectionKey } from "vue";
import { useRoute } from "vue-router";
import { useAuthStore, type OperationGuard } from "./modules/auth.ts";
import { AuthError, stoppedAssignment } from "../api/feedback.ts";
import {
  OPS, active, execution, historyPage, receipt, registered, registration, sealBody, targetFrom,
  type Action, type HistoricalLabels, type Receipt, type Review, type Target
} from "../api/grantProtocol.ts";

export const verbs: Record<Action, string> = {
  BIND_PERMISSION: "添加权限", UNBIND_PERMISSION: "解除权限", ASSIGN_ROLE: "授予角色", REVOKE_ROLE: "解除角色",
  ENABLE_ROLE: "启用角色", DISABLE_ROLE: "停用角色", ENABLE_PERMISSION: "启用权限", DISABLE_PERMISSION: "停用权限"
};
const permissions: Record<Action, string> = {
  BIND_PERMISSION: "role:permission:manage", UNBIND_PERMISSION: "role:permission:manage",
  ASSIGN_ROLE: "user:role:manage", REVOKE_ROLE: "user:role:manage",
  ENABLE_ROLE: "role:enable", DISABLE_ROLE: "role:disable",
  ENABLE_PERMISSION: "permission:status:manage", DISABLE_PERMISSION: "permission:status:manage"
};
export function describe(t: Target) {
  const { subjectId, roleId, permissionId } = t.target;
  return [subjectId && "账户 ID " + subjectId, roleId && "角色 ID " + roleId,
    permissionId && "权限 ID " + permissionId].filter(Boolean).join(" · ");
}
// 回执记录的是部署地业务时间。固定同一时区解析与展示，避免浏览器按当地夏令时跳过整点。
const timestamp = new Intl.DateTimeFormat("zh-CN", {
  dateStyle: "medium", timeStyle: "medium", hour12: false, timeZone: "UTC"
});
export function formatGrantTime(value: string) {
  return timestamp.format(new Date(value.slice(0, 19) + "Z"));
}
export function outcome(row: Receipt) {
  if (!row.result) return row.state === "CLAIMED" ? "已受理，结果待核对" : "已登记，尚未执行";
  return {
    CHANGED: "本次已" + verbs[row.action], UNCHANGED: "本次未发生变更", SAVED: "本次状态已保存",
    NOT_EXECUTED: "本次未执行", ROLLED_BACK: "本次已回滚，未生效", SEALED: "本次已停止，未生效"
  }[row.result];
}
export function saved(row: Receipt) {
  return row.result === "CHANGED" || row.result === "SAVED";
}
export interface Item {
  target: Target;
  row?: Receipt;
  sending?: boolean;
  hint?: string;
}

const deskKey: InjectionKey<ReturnType<typeof createDesk>> = Symbol("本人授权办理");
export function provideGrantDesk() {
  const route = useRoute();
  const desk = createDesk(useAuthStore(), () => route.fullPath);
  provide(deskKey, desk);
  return desk;
}
export function useGrantDesk() {
  const desk = inject(deskKey);
  if (!desk) throw new Error("缺少授权办理上下文");
  return desk;
}

/** 只在当前页面会话内保留查证线索。处置凭据、风险答案与首发凭据只出现在各次调用的局部变量。 */
export function createDesk(auth: ReturnType<typeof useAuthStore>, location: () => string) {
  const capable = computed(() => auth.canAccess && Object.values(permissions).some(auth.has));
  const owner = computed(() => capable.value ? JSON.stringify([auth.account?.userId,
    [...(auth.context?.permissions ?? [])].sort()]) : "");
  // 登记未知时只能按原登记键核实。已知办理按号跟踪，不能用同一资源的新申请替换旧线索。
  const identity = (item: Item) => item.row?.operationId ?? item.target.resource;
  const pending = shallowRef(new Map<string, Item>());
  const keys = new Map<string, string>();
  const history = shallowRef<Receipt[]>([]);
  const labels = shallowRef(new Map<string, HistoricalLabels>());
  const page = ref(1);
  const hasNext = ref(false);
  const unlisted = computed(() => {
    if (page.value !== 1) return [];
    const listed = new Set(history.value.map(row => row.operationId));
    return [...pending.value.values()].filter(item => !item.row || !listed.has(item.row.operationId));
  });
  // 下标 0 是第二页的起点。只保留当前会话已到达的上一页末项，不进路由或本地存储。
  const anchors: string[] = [];
  const ready = ref(false);
  const loading = ref(false);
  const visible = ref(false);
  const returnHint = "有办理已结束，请返回首页核对。";
  const notice = ref("");
  const confirmed = shallowRef<{ id: string; text: string }>();
  const rowNote = shallowRef<{ id: string; text: string }>();
  const error = ref("");
  watch(visible, () => { rowNote.value = undefined; notice.value = ""; }, { flush: "sync" });
  const revision = shallowRef<{ target: Target; saved: boolean }>();
  const generation = ref(0);
  let session = 0;
  let sequence = 0;
  let view = new AbortController();
  let list: AbortController | undefined;
  const flights = new Map<string, Promise<void>>();
  const watching = new Map<string, { controller: AbortController; id: string }>();
  const checking = shallowRef(new Map<string, string>());
  const allowed = (t: Target) => capable.value && auth.has(permissions[t.action]) &&
    (t.action !== "ASSIGN_ROLE" || auth.has("user:read"));
  const occupied = (path: string, sendingOnly = false) => Array.from(pending.value.values())
    .some(item => item.target.resource === path && (!sendingOnly || item.sending));
  const sending = (path: string) => occupied(path, true);
  const blocked = (path: string) => !ready.value || occupied(path);

  /** 一页可能同时查到多笔终态。逐笔匹配目标，同一轮只让相关页面重读一次。 */
  function onRevision(matches: (target: Target) => boolean, refresh: (saved: boolean) => void) {
    const queued = shallowRef<{ generation: number; saved: boolean }>();
    watch(revision, change => {
      if (!change || !matches(change.target)) return;
      const previous = queued.value;
      queued.value = {
        generation: generation.value,
        saved: change.saved || (previous?.generation === generation.value && previous.saved)
      };
    }, { flush: "sync" });
    watch(queued, current => {
      if (!current) return;
      queued.value = undefined;
      if (generation.value === current.generation && capable.value) refresh(current.saved);
    });
  }

  function put(item: Item) {
    pending.value = new Map(pending.value).set(identity(item), item);
  }
  /** 仅接受本次登记响应或原登记键的查证。列表中的同资源申请不能消耗登记键。 */
  function resolveDraft(target: Target, row: Receipt, sending = false) {
    const path = target.resource;
    keys.delete(path);
    const current = watching.get(path);
    if (current?.id === path) current.id = row.operationId;
    const next = new Map(pending.value);
    next.delete(path);
    const tracked = next.get(row.operationId);
    if (!tracked?.sending) next.set(row.operationId, { target, row: latest(row), sending });
    pending.value = next;
  }
  function remove(path: string, id = path) {
    if (id === path) keys.delete(path);
    if (watching.get(path)?.id === id) {
      watching.get(path)?.controller.abort();
      watching.delete(path);
    }
    const rest = new Map(pending.value);
    rest.delete(id);
    pending.value = rest;
  }
  function resetPage() {
    history.value = [];
    labels.value = new Map();
    position(1, false);
  }
  function clear() {
    session++;
    keys.clear();
    pending.value = new Map();
    resetPage();
    rowNote.value = undefined;
    visible.value = ready.value = false;
    error.value = notice.value = "";
    confirmed.value = undefined;
    revision.value = undefined;
    leave();
  }
  function leave() {
    generation.value++;
    view.abort();
    view = new AbortController();
    list?.abort();
    sequence++;
    for (const timer of watching.values()) timer.controller.abort();
    watching.clear();
    flights.clear();
    checking.value = new Map();
    visible.value = loading.value = false;
  }
  function denied() {
    clear();
    error.value = "当前资格已变化，已停止办理。恢复资格后请重新核对本人的办理记录。";
  }
  // 列表、按号核对及业务回执可能交错到达，单笔办理只沿登记、受理、关闭前进。
  function latest(row: Receipt) {
    const tracked = pending.value.get(row.operationId)?.row;
    const known = history.value.find(old => old.operationId === row.operationId);
    for (const old of [known, tracked]) {
      if (old?.operationId === row.operationId &&
          (old.state === "CLOSED" || (old.state === "CLAIMED" && row.state === "PENDING"))) return old;
    }
    return row;
  }
  function accept(row: Receipt, refresh: boolean) {
    row = latest(row);
    // 已读到更新的事实，不能让更早发出的列表把同号终态改回未决。
    if (loading.value && ready.value) {
      sequence++;
      list?.abort();
      loading.value = false;
    }
    const target = targetFrom(row);
    const path = target.resource;
    const same = pending.value.has(row.operationId);
    // 回执可能晚于翻页。只更新原行，未列出的新申请只出现在首页。
    const listed = history.value.find(old => old.operationId === row.operationId);
    if (listed) history.value = history.value.map(old => old.operationId === row.operationId ? row : old);
    else if (page.value === 1 && visible.value) {
      // 单号回执没有历史名称和排序依据。弹窗内仅从服务端补取一次，不改动其他页。
      void load();
    } else if (page.value === 1) {
      const expanded = [row, ...history.value];
      history.value = expanded.slice(0, 20);
      if (expanded.length > 20) position(1, true);
    }
    if (row.state !== "CLOSED") {
      put({ target, row });
      return;
    }
    if (same) remove(path, row.operationId);
    if (rowNote.value?.id === row.operationId) rowNote.value = undefined;
    if (!visible.value || !listed) {
      const text = outcome(row) + " · " + describe(target) + " · " + formatGrantTime(row.createdAt);
      // 按号查明的结果独立于列表状态，补读期间关闭、重开或断线都不能抹掉它。
      if (!listed && same && (visible.value || error.value || loading.value)) {
        confirmed.value = { id: row.operationId, text };
      } else if (!visible.value || page.value === 1) notice.value = text;
      if (visible.value && page.value !== 1) notice.value = returnHint;
    } else if (listed && listed.state !== "CLOSED" && (hasNext.value || page.value > 1)) {
      // 较早的未决办结后可能落到后页，原尾项仍有效也不能继续使用旧顺序。
      notice.value = outcome(row) + "，已按最新顺序返回第一页。";
      resetPage();
      void load();
    }
    if (refresh && same) {
      revision.value = { target, saved: saved(row) };
      void auth.refreshContext(true);
    }
  }

  function anchorOf(row: Receipt) {
    return (row.state === "CLOSED" ? "C" : "A") + row.operationId;
  }

  /** 更换本页或刷新时，后续位置必须从这次实际返回的尾项重新计算。 */
  function position(number: number, more: boolean) {
    page.value = number;
    anchors.length = number - 1;
    const tail = history.value.at(-1);
    hasNext.value = more && !!tail;
    if (more && tail) anchors.push(anchorOf(tail));
  }

  async function load(number = 1): Promise<void> {
    if (!capable.value || !Number.isSafeInteger(number) || number < 1 || number > anchors.length + 1) return;
    const after = number > 1 ? { "X-Grant-After": anchors[number - 2] } : undefined;
    const current = ++sequence;
    rowNote.value = undefined;
    list?.abort();
    const controller = new AbortController();
    list = controller;
    loading.value = true;
    error.value = "";
    try {
      const result = historyPage(await auth.requests.read(OPS + "/history", controller.signal, false, undefined, after));
      if (current !== sequence) return;
      if (after && !result.rows.length) return restart();
      const earlier = new Set(anchors.slice(0, number - 1));
      if (after && result.rows.some(row => earlier.has(anchorOf(row)))) {
        // 代理丢失续页头时，成功返回的首页不能作为新一页。
        error.value = "未能定位下一页，请刷新列表。若仍重复，请联系值守。";
        return;
      }
      history.value = result.rows.map(latest);
      labels.value = result.labels;
      position(number, result.hasNext);
      loading.value = false;
      // 服务把活动项排在前面。先按同号终态结束原项，再安装新占用，避免原项释放新项。
      const snapshot = history.value;
      for (const row of snapshot) {
        const item = pending.value.get(row.operationId);
        if (row.state === "CLOSED" && confirmed.value?.id === row.operationId) confirmed.value = undefined;
        // 执行响应可能比列表更晚。在途继续互斥，已看见的受理或终态不因翻页而丢失。
        if (item?.sending) put({ ...item, row });
        else if (item && row.state === "CLOSED") accept(row, true);
      }
      for (const row of snapshot) {
        if (row.state === "CLOSED") continue;
        const target = targetFrom(row);
        const item = pending.value.get(row.operationId);
        // 不按相同目标认领丢失的登记，不用目录缺项推定原办理已结束。
        if (!item?.sending) put({ target, row });
      }
      if (number === 1) {
        ready.value = true;
        if (notice.value === returnHint) notice.value = "";
      }
    } catch (cause) {
      if (current !== sequence) return;
      if (cause instanceof AuthError && cause.status === 403) return denied();
      if (after && cause instanceof AuthError && cause.status === 409 && cause.code === "REFERENCE_GRANT_CHANGED") {
        return restart();
      }
      error.value = cause instanceof AuthError && cause.status === 404
        ? "暂未取得本人办理记录。旧版本服务需先完成配套升级。"
        : "暂未取得本人办理记录，请刷新列表。待核线索仍可按原申请核对。";
    } finally {
      if (current === sequence) loading.value = false;
    }
  }
  /** 上页尾项失权或切换分组时，放弃失效位置及旧的展示资料，不重放任何业务请求。 */
  async function restart() {
    resetPage();
    notice.value = "办理记录已变化，已返回第一页。";
    await load();
  }
  function enter() {
    ready.value = false;
    resetPage();
    if (capable.value) void load();
  }
  watch(owner, () => { clear(); enter(); }, { immediate: true, flush: "sync" });
  watch(location, () => { leave(); enter(); }, { flush: "sync" });
  onScopeDispose(clear);

  /** 同一资源的查证串行。观察结束和导航只终止 GET，不改变办理事实。 */
  function verify(item: Item, timer?: AbortSignal): Promise<void> {
    const { target, row } = item;
    const path = target.resource;
    const key = keys.get(path);
    const running = flights.get(path);
    if (running) return running;
    if (item.sending || occupied(path, true) || (!row && !key)) return Promise.resolve();
    const generationAtStart = generation.value;
    const showNote = (result: Receipt, text: string) => {
      if (visible.value && history.value.some(r => r.operationId === result.operationId)) {
        rowNote.value = { id: result.operationId, text };
      }
    };
    if (row && rowNote.value?.id === row.operationId) rowNote.value = undefined;
    const signal = timer ? AbortSignal.any([view.signal, timer]) : view.signal;
    const header = row ? { "X-Grant-Operation": row.operationId } : { "X-Grant-Registration": key! };
    checking.value = new Map(checking.value).set(path, identity(item));
    const flight = auth.requests.read(OPS + "/result", signal, false, undefined, header).then(data => {
      if (signal.aborted || generationAtStart !== generation.value) return;
      const actual = receipt(data, target, row?.operationId);
      // 已结束记录的复查不解锁新办理、不刷新授权，也不重排或重插历史。
      if (row?.state === "CLOSED") {
        const same = actual.state === row.state && actual.result === row.result && actual.createdAt === row.createdAt &&
          actual.closedAt === row.closedAt && actual.claimedAt === row.claimedAt && actual.expiresAt === row.expiresAt;
        showNote(row, same ? "已复查，回执与原办理记录一致。" : "回执与原记录不一致，请暂停办理并联系值守。");
        return;
      }
      const answer = latest(actual);
      if (!row) {
        if (keys.get(path) !== key) return;
        resolveDraft(target, answer);
      }
      accept(answer, true);
      if (!timer && answer.state !== "CLOSED") {
        if (!visible.value) notice.value = outcome(answer) + "，请核实或明确停止。";
        else if (history.value.some(entry => entry.operationId === answer.operationId)) {
          showNote(answer, "已核对，请继续等待或明确停止。");
        } else {
          put({ target, row: answer, hint: "已核对，" + outcome(answer) + "。请刷新列表后继续。" });
        }
      }
    }).catch(cause => {
      if (generationAtStart !== generation.value) return;
      if (cause instanceof AuthError && cause.status === 403) return denied();
      const hint = "本次未取得结果，请稍后核对或联系值守。请勿重复提交。";
      if (row?.state === "CLOSED") showNote(row, hint);
      else if (pending.value.get(identity(item)) === item) put({ ...item, hint });
      else notice.value = hint;
    }).finally(() => {
      if (flights.get(path) === flight) {
        flights.delete(path);
        const remaining = new Map(checking.value);
        remaining.delete(path);
        checking.value = remaining;
      }
    });
    flights.set(path, flight);
    return flight;
  }

  async function observe(path: string, id: string) {
    watching.get(path)?.controller.abort();
    const controller = new AbortController();
    const observation = { controller, id };
    watching.set(path, observation);
    const { signal } = controller;
    const deadline = setTimeout(() => controller.abort(), 30000);
    try {
      for (const delay of [1000, 2000, 4000, 8000]) {
        if (signal.aborted) break;
        await new Promise<void>(resolve => {
          const timer = setTimeout(resolve, delay);
          signal.addEventListener("abort", () => { clearTimeout(timer); resolve(); }, { once: true });
        });
        const item = pending.value.get(observation.id);
        if (!item || signal.aborted || item.sending) break;
        await verify(item, signal);
        const updated = pending.value.get(observation.id);
        if (updated?.row?.state === "PENDING" && !updated.hint) break;
      }
    } finally {
      clearTimeout(deadline);
      if (watching.get(path) === observation) watching.delete(path);
    }
  }

  /** 同一窗口先登记再执行一次。无论哪一步结果不明，后续都只能查证。 */
  async function submit(target: Target, review: Review, answer: string, guard: OperationGuard) {
    const path = target.resource;
    if (blocked(path) || !allowed(target) || !guard.current()) return;
    const original = session;
    const start = generation.value;
    const request = registration(target, review);
    const body = execution(target, review, answer);
    keys.set(path, request.registrationKey);
    put({ target, sending: true });
    notice.value = "";
    let registeredRow: Receipt | undefined;
    try {
      const data = await auth.requests.grantWrite("post", OPS, request, guard);
      if (session !== original) return;
      const entry = registered(data, target, request.registrationKey);
      registeredRow = entry.receipt;
      if (!entry.created || !guard.current() || start !== generation.value || latest(registeredRow).state !== "PENDING") {
        resolveDraft(target, registeredRow);
        accept(registeredRow, true);
        return;
      }
      // 登记一经确认，列表与在途执行必须跟踪同一办理号。响应未到前不开放同资源查证或停止。
      resolveDraft(target, registeredRow, true);
      const result = await auth.requests.grantWrite(target.method, target.path, body, guard, {
        "X-Grant-Operation": registeredRow.operationId, "X-Grant-Proof": entry.proof
      });
      if (session !== original) return;
      const final = latest(receipt(result, target, registeredRow.operationId));
      accept(final, !guard.current());
      return final;
    } catch (cause) {
      if (original !== session) return;
      const failure = cause instanceof AuthError ? cause : undefined;
      if (failure?.status === 403) { denied(); return; }
      if (!registeredRow && (failure?.stage === "preflight" || failure?.stage === "rejected")) {
        remove(path);
        if (failure.code === "REFERENCE_GRANT_ACTIVE" || failure.code === "REFERENCE_GRANT_LIMIT") enter();
        notice.value = failure.message;
        throw failure;
      }
      if (registeredRow) {
        const known = latest(registeredRow);
        if (known.state === "CLOSED") {
          accept(known, true);
          return;
        }
        put({ target, row: known, hint: "已登记，执行结果待核对。请勿重复提交。" });
      } else put({ target, hint: "登记结果待核对，未发送业务请求。请勿重复提交。" });
      if (failure?.code === "REFERENCE_POLICY_CONFLICT") {
        notice.value = "授权范围已变化，请核对原办理结果后重新确认。";
      }
      if (start === generation.value) void observe(path, registeredRow?.operationId ?? path);
      // 仍按原号查证。让个人分配窗口同时作废旧的账户摘要，避免在停用目标上反复尝试授予。
      if (target.action === "ASSIGN_ROLE" && stoppedAssignment(failure)) throw failure;
    }
  }

  async function stop(item: Item, guard: OperationGuard) {
    const { target, row } = item;
    const path = target.resource;
    if (!row || row.state === "CLOSED" || !guard.current()) return;
    const original = session;
    const start = generation.value;
    // 确认框打开期间查证可能换掉列表对象。等同资源的在途读取结束，只能继续处置所确认的原号和状态。
    const flight = flights.get(path);
    if (flight) await flight;
    if (original !== session || start !== generation.value || !guard.current()) return;
    const current = pending.value.get(row.operationId);
    if (occupied(path, true)) return;
    if (!current?.row || current.target.action !== target.action || current.row.operationId !== row.operationId ||
        current.row.state !== row.state || !allowed(target)) {
      notice.value = "原办理已变化，停止请求未发出。请核对最新记录。";
      return;
    }
    if (watching.get(path)?.id === row.operationId) watching.get(path)?.controller.abort();
    put({ ...current, sending: true });
    let requested = false;
    try {
      const query = new URLSearchParams({ action: target.action, ...target.target });
      const check = active(await auth.requests.read(OPS + "/active?" + query, view.signal, false, guard), target);
      if (!guard.current() || check.receipt.operationId !== row.operationId || check.receipt.action !== row.action ||
          check.receipt.state !== row.state) throw new AuthError("办理状态已变化，请重新核对。");
      const body = sealBody(check);
      requested = true;
      const result = await auth.requests.grantWrite("post", OPS + "/seal", body, guard);
      if (original !== session) return;
      const final = receipt(result, target, row.operationId);
      if (final.state !== "CLOSED" || final.result !== (row.state === "PENDING" ? "NOT_EXECUTED" : "SEALED")) throw new AuthError("尚未确认停止结果。");
      accept(final, true);
    } catch (cause) {
      if (original !== session) return;
      if (cause instanceof AuthError && cause.status === 403) return denied();
      const unissued = !requested || (cause instanceof AuthError && cause.stage === "preflight");
      const hint = unissued ? "停止请求未发出，请核对原办理。" : "停止结果待核对，请勿重新发送。";
      notice.value = hint;
      put({ ...current, hint });
      if (guard.current()) await verify(pending.value.get(row.operationId)!);
    }
  }

  return { ready, loading, pending, unlisted, history, labels, page, hasNext, capable, visible, notice, confirmed, rowNote, error, revision, generation, checking,
    blocked, sending, allowed, load, verify, submit, stop, denied, onRevision };
}
