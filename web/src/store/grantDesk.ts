import { computed, inject, onScopeDispose, provide, ref, shallowRef, watch, type InjectionKey } from "vue";
import { useRoute } from "vue-router";
import { useAuthStore, type OperationGuard } from "./modules/auth.ts";
import { AuthError, object, stoppedAssignment } from "../api/feedback.ts";
import { MAX_BROWSE_PAGE, grantSearchPath, sameFilter, validGrantFilter, validGrantPage, verbs, type GrantFilter, type GrantQuery } from "../api/grantQuery.ts";
import {
  OPS, active, execution, grantViewPage, receipt, registered, registration, sealBody, targetFrom,
  type Action, type CurrentUser, type GrantStatistics, type HistoricalLabels, type Receipt, type Review, type Target
} from "../api/grantProtocol.ts";

export { verbs };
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
  checked?: boolean;
  // 仅指停止回执未能确认。主动查到当前状态也不能据此推断上次停止未送达。
  stopReview?: "required" | "reviewed";
}

function sameRegistration(a: Receipt, b: Receipt) {
  return a.operationId === b.operationId && a.action === b.action && a.createdAt === b.createdAt &&
    a.expiresAt === b.expiresAt && targetFrom(a).resource === targetFrom(b).resource;
}

function sameStage(a: Receipt, b: Receipt) {
  return sameRegistration(a, b) && a.state === b.state && a.claimedAt === b.claimedAt &&
    a.closedAt === b.closedAt && a.result === b.result;
}

function consistent(a: Receipt, b: Receipt) {
  if (a.state === b.state) return sameStage(a, b);
  return sameRegistration(a, b) && (!a.claimedAt || !b.claimedAt || a.claimedAt === b.claimedAt);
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
  const clueHint = computed(() => {
    const items = Array.from(pending.value.values());
    return (items.find(item => item.hint && !item.checked) ?? items.find(item => item.hint))?.hint;
  });
  const keys = new Map<string, string>();
  // 只在独立待核页见过的原号不能直接插入普通查询结果。
  const recoveryIds = new Set<string>();
  const history = shallowRef<Receipt[]>([]);
  const labels = shallowRef(new Map<string, HistoricalLabels>());
  const currentUsers = shallowRef(new Map<string, CurrentUser>());
  const filter = shallowRef<GrantFilter>({});
  const pendingOnly = ref(false);
  const filtered = computed(() => !pendingOnly.value && !sameFilter(filter.value, {}));
  // 精确统计可能超出 JS 安全整数。快速页始终由已访问的位置决定，两个模式不共享位置。
  const exactPage = ref<bigint>();
  const exact = computed(() => exactPage.value !== undefined);
  const statistics = shallowRef<GrantStatistics>();
  const sequentialAvailable = ref(false);
  const querying = computed(() => pendingOnly.value || filtered.value || exact.value);
  const page = ref(1);
  const hasNext = ref(false);
  // 第 50 页后仍有记录时，保留服务端的事实，但不开放下一页。
  const limitReached = computed(() => hasNext.value && (exactPage.value ?? BigInt(page.value)) === MAX_BROWSE_PAGE);
  const needsHome = ref(false);
  const error = ref("");
  const otherPending = computed(() => {
    // 旧页不能用于处置。原号或原登记键仍可从独立线索入口核对。
    if (error.value) return [...pending.value.values()];
    const listed = new Set(history.value.map(row => row.operationId));
    return [...pending.value.values()].filter(item => !item.row || !listed.has(item.row.operationId));
  });
  // 深页正常查阅时收起线索，返回首页失败时直接展示。
  const unlisted = computed(() => (exactPage.value ?? page.value) <= 1 || error.value || needsHome.value ? otherPending.value : []);
  // 筛选或翻页会自然留下页外线索。未筛选完整首页仍缺原号、请求中断或未确认时才主动展开。
  const expandClues = computed(() => otherPending.value.some(item => error.value || !item.row || item.sending ||
    (item.hint && !item.checked) || (!pendingOnly.value && !filtered.value && !hasNext.value &&
      (exactPage.value ?? BigInt(page.value)) === 1n && !recoveryIds.has(item.row.operationId))));
  // 下标 0 是第二页的起点。只保留当前会话已到达的上一页末项，不进路由或本地存储。
  const anchors: string[] = [];
  // ready 只保护办理入口。统计只认一次完整列表，不能把旧页、单号回执或本窗口线索算进去。
  const pageCount = ref<number>();
  const ready = ref(false);
  const requestedPage = ref<number | bigint>();
  const loading = computed(() => requestedPage.value !== undefined);
  const visible = ref(false);
  const accessChanged = ref(false);
  // 返回分配或配置窗口时，顶部反馈会被遮挡。这里只提示核对，不把待核线索当成当前对象的办理结果。
  const listWarning = computed(() => {
    if (!capable.value || visible.value) return "";
    if (accessChanged.value) return "当前权限已变化，请在「我的授权办理」核对原申请，勿重复提交。";
    return error.value ? "办理列表未更新，请在「我的授权办理」核对。" : "";
  });
  // 只向发起操作的父窗给出临时指引。重开同一对象也不沿用旧提示。
  let submitSequence = 0;
  const interruptedSubmit = shallowRef<{ panel: symbol; key?: string; unissued: boolean }>();
  const unsent = "本次已登记，业务请求尚未发出。请核对原申请，勿重复提交。";
  function panelWarning(panel: symbol) {
    if (listWarning.value || !capable.value || visible.value) return listWarning.value;
    const last = interruptedSubmit.value;
    if (!last || last.panel !== panel) return "";
    if (!last.key) return last.unissued
      ? "本次授权登记请求尚未发出，请重新打开并核对。"
      : "本次登记请求未获准，请核对最新记录及办理资格。";
    const item = pending.value.get(last.key);
    if (!item) return "";
    if (last.unissued && item.row?.state === "PENDING") return unsent;
    return "办理结果待核对，请在「我的授权办理」核对原申请，勿重复提交。";
  }
  const returnHint = "有办理已结束，请返回首页核对。";
  const restored = "办理记录已变化，已返回第一页。";
  const reordered = "已按最新顺序返回第一页。";
  const notice = ref("");
  // 发送前中断或明确拒绝只提示这次尝试。下次处置、查到终态时不能覆盖其他办理的反馈。
  let lastStop: { id: string; text: string } | undefined;
  function stopNotice(id: string, text?: string) {
    if (text) {
      lastStop = { id, text };
      notice.value = text;
    } else if (lastStop?.id === id) {
      if (notice.value === lastStop.text) notice.value = "";
      lastStop = undefined;
    }
  }
  // 不同资源可同时查明终态。每笔提示保留到同号出现在列表、本人收起或身份范围变化。
  const confirmed = ref(new Map<string, string>());
  const total = computed(() => !pendingOnly.value && !exact.value && page.value === 1 && !hasNext.value &&
    (filtered.value || (!unlisted.value.length && !confirmed.value.size)) &&
    ![...pending.value.values()].some(item => item.sending) ? pageCount.value : undefined);
  const rowNote = shallowRef<{ id: string; text: string }>();
  let readingDirectory = false;
  let interrupted = false;
  // 手动开窗与办理中断后自动找回是两个入口。首读仍在途时只记查阅意图，不取消或重复首读。
  let awaitingHistory = false;
  watch(visible, open => {
    if (!open) {
      awaitingHistory = false;
      interrupted = readingDirectory && loading.value && ready.value && !querying.value;
      readingDirectory = false;
      currentUsers.value = new Map();
      if (querying.value || interrupted) {
        sequence++;
        list?.abort();
        requestedPage.value = undefined;
        // 已查清的单号与未读完的补充列表是两件事。关窗取消后不等旧请求生成提示。
        if (interrupted && confirmed.value.size) error.value = "办理结果已核实，列表补读已中断。请重新打开并刷新列表。";
      }
      if (querying.value) {
        const failed = !!error.value;
        pendingOnly.value = false;
        filter.value = {};
        resetPage();
        error.value = !ready.value ? "尚未核实本人待办，请重新打开办理记录并核对。"
          : failed ? "办理列表未更新，请重新打开核对。" : "";
      }
    } else if (awaitingHistory) {
      interrupted = false;
    } else if (interrupted || (requestedPage.value === 1 && !readingDirectory)) {
      // 不能复用后台待核或上次关窗前的请求。只替换列表读取，保留独立进行的按号查证。
      interrupted = false;
      void load();
    }
    rowNote.value = undefined;
    interruptedSubmit.value = undefined;
    notice.value = "";
    accessChanged.value = false;
  }, { flush: "sync" });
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
  // 列表结算先锁定提交，再逐号移除占用。权限请求开始时由认证层接管，发送前还会在锁内核对。
  const settling = ref(false);
  const blocked = (path: string) => !ready.value || settling.value || auth.checkingAccess || occupied(path);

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

  // 列表刷新、自动回读和登记键找回都可能重建同号记录。只让本人主动复核恢复独立确认入口。
  function retainStopReview(item: Item): Item {
    const { row } = item;
    if (!row || row.state === "CLOSED") return item;
    const prior = pending.value.get(row.operationId);
    if (!item.stopReview && !prior?.stopReview) return item;
    const stopReview = item.stopReview ??
      (prior?.row && sameStage(prior.row, row) ? prior.stopReview : "required");
    const state = row.state === "CLAIMED" ? "已受理" : "待执行";
    const hint = stopReview === "reviewed"
      ? "已核对，当前状态为「" + state + "」。上次停止结果仍未确认，有疑问请联系值守。"
      : state + "。停止结果待核对。请只查原申请，勿重复发送。";
    return { ...item, stopReview, hint };
  }
  function put(item: Item) {
    const tracked = retainStopReview(item);
    pending.value = new Map(pending.value).set(identity(item), tracked);
    return tracked;
  }
  // 登记或按登记键查证尚未返回时，原号未知。只在本次请求内跟踪已核清的同资源终态，
  // 必须等原请求带回相同办理号、方向和登记事实才能关联。换页不丢证据，异号互不认领。
  function watchDraft(target: Target) {
    const original = session;
    const closed = new Map<string, Receipt | null>();
    const unwatch = watch(history, rows => {
      if (session !== original) return closed.clear();
      for (const row of rows) {
        if (row.state !== "CLOSED" || targetFrom(row).resource !== target.resource) continue;
        const known = closed.get(row.operationId);
        // 同号出现互相矛盾的终态时，保留原键等待再次核实。
        closed.set(row.operationId, known === undefined || (known && sameStage(known, row)) ? row : null);
      }
    }, { immediate: true, flush: "sync" });
    function resolve(row: Receipt) {
      const tracked = pending.value.get(row.operationId)?.row;
      const listed = history.value.find(item => item.operationId === row.operationId);
      const known = closed.get(row.operationId);
      if (known === null || (known && row.claimedAt && known.claimedAt !== row.claimedAt) ||
          [listed, tracked, known].some(item => item && !consistent(item, row))) {
        throw new AuthError("办理记录不一致。");
      }
      return known ?? row;
    }
    function stop() {
      unwatch();
      closed.clear();
    }
    return { resolve, stop };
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
    if (!tracked?.sending) next.set(row.operationId, retainStopReview({ target, row: latest(row), sending }));
    pending.value = next;
  }
  function remove(path: string, id = path) {
    if (id === path) keys.delete(path);
    recoveryIds.delete(id);
    if (watching.get(path)?.id === id) {
      watching.get(path)?.controller.abort();
      watching.delete(path);
    }
    const rest = new Map(pending.value);
    rest.delete(id);
    pending.value = rest;
  }
  function invalidateCount() {
    pageCount.value = undefined;
    statistics.value = undefined;
    if (exact.value) hasNext.value = false;
  }
  function resetPage() {
    sequentialAvailable.value = false;
    invalidateCount();
    exactPage.value = undefined;
    history.value = [];
    labels.value = new Map();
    currentUsers.value = new Map();
    position(1, false);
  }
  function clear() {
    session++;
    keys.clear();
    recoveryIds.clear();
    pending.value = new Map();
    pendingOnly.value = false;
    filter.value = {};
    resetPage();
    rowNote.value = undefined;
    visible.value = ready.value = false;
    error.value = notice.value = "";
    lastStop = undefined;
    confirmed.value.clear();
    revision.value = undefined;
    leave();
  }
  function leave() {
    generation.value++;
    interruptedSubmit.value = undefined;
    accessChanged.value = false;
    view.abort();
    view = new AbortController();
    list?.abort();
    sequence++;
    for (const timer of watching.values()) timer.controller.abort();
    watching.clear();
    flights.clear();
    checking.value = new Map();
    visible.value = false;
    interrupted = false;
    requestedPage.value = undefined;
  }
  function denied() {
    clear();
    error.value = "当前资格已变化，已停止办理。恢复资格后请按原申请核对，勿重复提交。无法核对时请联系值守。";
  }
  // 读取也可能直接收到拒绝。先撤下旧信息，再等权限刷新。被替代的列表请求或已换代的查证不能清理当前窗口。
  function readGuard(current: () => boolean): OperationGuard {
    return {
      current,
      denied: () => {
        const wasOpen = visible.value;
        denied();
        accessChanged.value = wasOpen;
      }
    };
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
  function accept(row: Receipt, { refresh = true, fromHistory = false, fromPage = false } = {}) {
    row = latest(row);
    const target = targetFrom(row);
    const path = target.resource;
    const tracked = pending.value.get(row.operationId);
    const same = !!tracked;
    const listed = history.value.find(old => old.operationId === row.operationId);
    const separate = !listed && recoveryIds.has(row.operationId);
    // 按号核对未产生新的办理事实，无须中断用户的翻页或废弃刚读到的统计。
    if (row.state !== "CLOSED" && !tracked?.sending && tracked?.row?.state === row.state &&
        (listed?.state === row.state || separate || loading.value)) {
      put({ target, row });
      return;
    }
    // 已读到更新的事实，不能让更早发出的列表把同号终态改回未决。
    if (loading.value && (ready.value || querying.value)) {
      sequence++;
      list?.abort();
      requestedPage.value = undefined;
    }
    // 回执可能晚于翻页。只更新原行，未列出的新申请只出现在首页。
    if (pendingOnly.value && row.state === "CLOSED") {
      // 单号已核清。不能把终态塞进待核页，也不能保留旧页尾继续定位。
      history.value = history.value.filter(item => item.operationId !== row.operationId);
      invalidateCount();
      anchors.length = 0;
      hasNext.value = false;
      needsHome.value = page.value > 1;
    } else if (listed && !fromPage) {
      invalidateCount();
      history.value = history.value.map(old => old.operationId === row.operationId ? row : old);
    } else if (!listed && (querying.value || separate)) {
      // 筛选外原号的查证不注入列表或改变条件。终态可能改变分组，撤下旧路径。
      if (row.state === "CLOSED" || !same) {
        invalidateCount();
        anchors.length = 0;
        hasNext.value = false;
        needsHome.value = page.value > 1;
      }
    } else if (!listed && page.value === 1 && visible.value) {
      // 单号回执没有历史名称和排序依据。弹窗内仅从服务端补取一次，不改动其他页。
      void load();
    } else if (!listed && page.value === 1) {
      invalidateCount();
      const expanded = [row, ...history.value];
      history.value = expanded.slice(0, 20);
      if (expanded.length > 20) position(1, true);
    } else if (!listed && (row.state === "CLOSED" || !same)) {
      // 其他页的办理发生变化，保留眼前的回执及独立查证结果，放弃不再可靠的路径。
      invalidateCount();
      anchors.length = 0;
      hasNext.value = false;
      needsHome.value = true;
      error.value = "";
    }
    if (row.state !== "CLOSED") {
      put({ target, row });
      return;
    }
    if (same) remove(path, row.operationId);
    stopNotice(row.operationId);
    if (rowNote.value?.id === row.operationId) rowNote.value = undefined;
    const result = row.result === "CHANGED" ? outcome(row) : verbs[row.action] + " · " + outcome(row);
    const text = result + " · " + describe(target) + " · " + formatGrantTime(row.createdAt);
    if (pendingOnly.value || separate) {
      confirmed.value.set(row.operationId, text);
    } else if (!visible.value || !listed) {
      // 按号查明的结果独立于列表状态，补读期间关闭、重开或断线都不能抹掉它。
      const awaitingList = !listed && (needsHome.value || visible.value || error.value || loading.value);
      if (same && (fromHistory || (refresh && awaitingList))) {
        confirmed.value.set(row.operationId, text);
      } else if (!visible.value || page.value === 1) notice.value = text;
      if (visible.value && page.value !== 1) notice.value = returnHint;
    } else if (exact.value && listed.state !== "CLOSED" && !fromPage) {
      // 同号已查明，但旧页次序与数量都不再可信。显示原号结果，保留用户决定何时重新查页。
      confirmed.value.set(row.operationId, text);
    } else if (listed && listed.state !== "CLOSED" && (hasNext.value || page.value > 1)) {
      // 较早的未决办结后可能落到后页，原尾项仍有效也不能继续使用旧顺序。
      confirmed.value.set(row.operationId, text);
      void restart(reordered);
    }
    if (refresh && same) {
      revision.value = { target, saved: saved(row) };
      if (!fromPage) void auth.refreshContext(true);
    }
  }

  function anchorOf(row: Receipt) {
    return (row.state === "CLOSED" ? "C" : "A") + row.operationId;
  }

  /** 更换本页或刷新时，后续位置必须从这次实际返回的尾项重新计算。 */
  function position(number: number, more: boolean) {
    page.value = number;
    needsHome.value = false;
    anchors.length = number - 1;
    const tail = history.value.at(-1);
    hasNext.value = more && !!tail;
    if (more && tail && number < MAX_BROWSE_PAGE) anchors.push(anchorOf(tail));
  }

  async function load(number = 1): Promise<void> {
    if (exact.value) return;
    return readPage(number);
  }

  /** 打开本人列表只请求一次带目录偏好的统计页。后台的旧数量、待核入口或完整小页都不能替代它。 */
  function openHistory() {
    if (!capable.value || visible.value) return;
    awaitingHistory = true;
    visible.value = true;
    return startHistory();
  }

  function startHistory() {
    if (!awaitingHistory || !visible.value || loading.value) return;
    awaitingHistory = false;
    return applyFilter({}, true);
  }

  /** 每次仅取目标页，不预取前页，不将已失效的原位置改成另一页。 */
  async function readExact(number = 1n) {
    if (!visible.value || loading.value || pendingOnly.value || typeof number !== "bigint" ||
        number > MAX_BROWSE_PAGE || !validGrantPage(String(number))) return;
    if (!exact.value) {
      if (number !== 1n || total.value !== undefined) return;
      resetPage();
      exactPage.value = 1n;
    } else if (number !== exactPage.value && (!statistics.value || number > statistics.value.totalPages)) return;
    return readPage(number);
  }

  async function quick() {
    if (!visible.value || loading.value || !exact.value) return;
    resetPage();
    return readPage(1);
  }

  /** 明确查询、重置均重算首页。仅在恢复或逐页查看时使用原首读，不能凭统计成功解除占用。 */
  async function applyFilter(value: GrantFilter, count = false) {
    if (!visible.value || loading.value || pendingOnly.value || !validGrantFilter(value) || (!count && sameFilter(value, filter.value))) return;
    filter.value = { ...value };
    resetPage();
    return count ? readExact() : readPage(1);
  }

  function recover() {
    if (!visible.value || loading.value || ready.value) return;
    if (pendingOnly.value) {
      pendingOnly.value = false;
      filter.value = {};
      resetPage();
    }
    if (filtered.value) return applyFilter({});
    return exact.value ? quick() : load();
  }

  /** 无号找回只读活动项，不用筛选或统计。回到办理记录时重新核实已提交的条件。 */
  function switchView() {
    if (!visible.value || loading.value) return;
    pendingOnly.value = !pendingOnly.value;
    resetPage();
    notice.value = "";
    return pendingOnly.value ? load() : readExact();
  }

  function requireUpgrade(number: number | bigint) {
    ready.value = false;
    resetPage();
    if (typeof number === "bigint") exactPage.value = number;
    error.value = "未能确认办理记录范围，请先完成配套升级。";
  }

  async function readPage(number: number | bigint, recovery?: string): Promise<void> {
    if (!capable.value) return;
    const counting = typeof number === "bigint";
    if (!counting && (!Number.isSafeInteger(number) || number < 1 || number > anchors.length + 1)) return;
    if (number > MAX_BROWSE_PAGE) return;
    const after = !counting && number > 1 ? { "X-Grant-After": anchors[number - 2] } : undefined;
    const current = ++sequence;
    rowNote.value = undefined;
    list?.abort();
    const controller = new AbortController();
    list = controller;
    sequentialAvailable.value = false;
    requestedPage.value = number;
    readingDirectory = visible.value;
    // 失败时可保留上次办理事实，不能继续展示此前读取的目录资料。
    currentUsers.value = new Map();
    invalidateCount();
    if (notice.value === restored || notice.value === reordered) notice.value = "";
    error.value = "";
    try {
      const purpose = pendingOnly.value ? "grantPending" : readingDirectory ? "grantHistory" : false;
      const query: GrantQuery | undefined = counting ? { mode: "exact", page: String(number), ...filter.value }
        : filtered.value ? { mode: "fast", position: after ? "after" : "first", ...filter.value } : undefined;
      const path = query ? grantSearchPath(query) : OPS + "/history";
      const guard = readGuard(() => current === sequence && !controller.signal.aborted);
      const data = await auth.requests.read(path, controller.signal, purpose, guard, after);
      if (current !== sequence) return;
      // 原定位头被代理剥离时，普通和待核列表都不接收首页内容。
      const lostPosition = "未能定位下一页，请刷新列表。若仍重复，请联系值守。";
      const view = pendingOnly.value ? "pending" : "retained";
      if (after && !query && object(data) && data.view === view && data.position === "first") {
        error.value = lostPosition;
        return;
      }
      const result = grantViewPage(data, view, query, !!after);
      if (!result) return requireUpgrade(number);
      if (after && !result.rows.length) return restart();
      const earlier = new Set(counting ? [] : anchors.slice(0, number - 1));
      if (after && result.rows.some(row => earlier.has(anchorOf(row)))) {
        // 代理丢失续页头时，成功返回的首页不能作为新一页。
        error.value = lostPosition;
        return;
      }
      // 先核完整页，再揭示目录或结算任一原号。相同编号下的对象、方向及登记时间不可漂移。
      for (const row of result.rows) {
        const known = pending.value.get(row.operationId)?.row ?? history.value.find(old => old.operationId === row.operationId);
        if (known && !consistent(known, row)) throw new AuthError("办理记录不一致。");
      }
      const rows = result.rows.map(latest);
      if (pendingOnly.value && rows.some(row => row.state === "CLOSED" || confirmed.value.has(row.operationId))) {
        throw new AuthError("待核申请已变化，请重新核对。");
      }
      for (const row of rows) {
        if (!pendingOnly.value) recoveryIds.delete(row.operationId);
        else recoveryIds.add(row.operationId);
      }
      history.value = rows;
      labels.value = result.labels;
      if (readingDirectory && (auth.has("user:directory:read") || auth.has("user:read"))) {
        currentUsers.value = result.currentUsers;
      }
      if (counting) {
        exactPage.value = number;
        hasNext.value = result.hasNext;
      } else position(number, result.hasNext);
      requestedPage.value = undefined;
      const snapshot = history.value;
      settlePage(snapshot, current);
      if (current !== sequence) return;
      if (number === 1 && !query && !pendingOnly.value) {
        ready.value = true;
        if (notice.value === returnHint) notice.value = "";
      }
      // 列表内逐笔结算也会经过 accept。结算完成且未混入较新的本地状态才发布本次条数。
      if (snapshot.every((row, index) => row.state === result.rows[index].state)) {
        pageCount.value = result.rows.length;
        statistics.value = result.statistics;
        if (recovery) notice.value = recovery;
      } else {
        // 并发查号已见更新状态。没有可靠顺序时不公布统计、后页或旧定位。
        invalidateCount();
        hasNext.value = false;
        anchors.length = 0;
        needsHome.value = page.value > 1;
      }
    } catch (cause) {
      if (current !== sequence) return;
      if (cause instanceof AuthError && cause.status === 403) return denied();
      if (cause instanceof AuthError && cause.status === 401) {
        clear();
        error.value = "登录已失效，请重新登录后核对办理记录。";
        return;
      }
      if (after && cause instanceof AuthError && cause.status === 409 && cause.code === "REFERENCE_GRANT_CHANGED") {
        return restart();
      }
      if (cause instanceof AuthError && (cause.status === 400 || cause.status === 404)) return requireUpgrade(number);
      if (counting) {
        // 精确查阅失败不能沿用旧总量、旧页或目录。只保留重试所需的条件和请求页号。
        resetPage();
        exactPage.value = number;
      }
      if (counting) {
        sequentialAvailable.value = cause instanceof AuthError && cause.status === 503;
        error.value = "本次未能核清第 " + number + " 页及总量，请刷新列表重试或缩小查询范围。";
      } else if (number === 1 && page.value > 1) {
        error.value = "暂未取得本人办理记录，请重试返回首页。待核线索仍可按原申请核对。";
      } else if (number !== page.value) {
        error.value = "未能读取第 " + number + " 页，仍显示第 " + page.value + " 页。请重试刚才的翻页操作。";
      } else {
        error.value = "暂未取得本人办理记录，请刷新列表。待核线索仍可按原申请核对。";
      }
    } finally {
      if (current === sequence) {
        requestedPage.value = undefined;
        void startHistory();
      }
    }
  }

  /** 先按同号终态结束原项，再安装新占用。只合并本次完整解码内的刷新，不延迟或吞并单号查证。 */
  function settlePage(snapshot: Receipt[], current: number) {
    settling.value = true;
    let refresh = false;
    try {
      for (const row of snapshot) {
        if (current !== sequence) return;
        const item = pending.value.get(row.operationId);
        if (row.state === "CLOSED") confirmed.value.delete(row.operationId);
        // 执行响应可能比列表更晚。在途继续互斥，已看见的受理或终态不因翻页而丢失。
        if (item?.sending) put({ target: item.target, row, sending: true });
        else if (item && row.state === "CLOSED") {
          refresh = true;
          accept(row, { fromPage: true });
        }
      }
      for (const row of snapshot) {
        if (current !== sequence) return;
        if (row.state === "CLOSED") continue;
        const item = pending.value.get(row.operationId);
        // 不按相同目标认领丢失的登记，不用目录缺项推定原办理已结束。
        if (!item?.sending) put({ target: targetFrom(row), row });
      }
    } finally {
      if (refresh && current === sequence) void auth.refreshContext(true);
      settling.value = false;
    }
  }
  /** 上页尾项失权或切换分组时，放弃失效位置及旧的展示资料，不重放任何业务请求。 */
  function restart(message = restored) {
    resetPage();
    notice.value = "";
    return readPage(1, message);
  }
  function enter() {
    ready.value = false;
    pendingOnly.value = false;
    filter.value = {};
    resetPage();
    if (capable.value) void load();
  }
  watch([owner, () => auth.account?.userId], ([, user], [, previous]) => {
    // 403 可能先触发权限刷新。旧请求仍必须丢弃，仅在同一人仍有入口时解释关窗原因。
    const changed = (visible.value || accessChanged.value) && capable.value && !!user && user === previous;
    clear();
    accessChanged.value = changed;
    enter();
  }, { immediate: true, flush: "sync" });
  watch(location, () => { leave(); enter(); }, { flush: "sync" });
  onScopeDispose(clear);

  /** 同一资源的查证串行。观察结束和导航只终止 GET，不改变办理事实。 */
  function verify(item: Item, source: "manual" | "stop" | AbortSignal = "manual"): Promise<void> {
    const timer = typeof source === "string" ? undefined : source;
    const { target, row } = item;
    const path = target.resource;
    const key = keys.get(path);
    const running = flights.get(path);
    if (running) return running;
    // 已知未决只有原号终态才能解除占用。列表查明后即使又换页，旧查证也不能复活原号。
    // 换页本身不结束查证，按登记键找回和已结回执复查也不依赖此占用。
    const settled = () => !!row && row.state !== "CLOSED" && !pending.value.has(row.operationId);
    if (item.sending || occupied(path, true) || (!row && !key) || settled()) return Promise.resolve();
    const generationAtStart = generation.value;
    // 核对是在记录窗口发起的。响应回来时用户可能已经翻页、关窗。
    const fromHistory = !timer && visible.value;
    const pageAtStart = sequence;
    const showNote = (result: Receipt, text: string) => {
      if (visible.value && !loading.value && history.value.some(r => r.operationId === result.operationId)) {
        rowNote.value = { id: result.operationId, text };
      }
    };
    if (row && rowNote.value?.id === row.operationId) rowNote.value = undefined;
    const signal = timer ? AbortSignal.any([view.signal, timer]) : view.signal;
    const header = row ? { "X-Grant-Operation": row.operationId } : { "X-Grant-Registration": key! };
    checking.value = new Map(checking.value).set(path, identity(item));
    const guard = readGuard(() => !signal.aborted && generationAtStart === generation.value);
    const draft = row ? undefined : watchDraft(target);
    const flight = auth.requests.read(OPS + "/result", signal, false, guard, header).then(data => {
      if (signal.aborted || generationAtStart !== generation.value || settled()) return;
      const actual = receipt(data, target, row?.operationId);
      // 已结束记录的复查不解锁新办理、不刷新授权，也不重排或重插历史。
      if (row?.state === "CLOSED") {
        const same = sameStage(row, actual);
        if (!same && history.value.includes(row)) invalidateCount();
        showNote(row, same ? "已复查，回执与原办理记录一致。" : "回执与原记录不一致，请暂停办理并联系值守。");
        return;
      }
      if (row && !consistent(row, actual)) throw new AuthError("办理记录不一致。");
      const answer = latest(draft ? draft.resolve(actual) : actual);
      if (!row) {
        if (keys.get(path) !== key) return;
        resolveDraft(target, answer);
      }
      accept(answer, { fromHistory });
      if (timer || answer.state === "CLOSED") return;
      const listed = history.value.some(entry => entry.operationId === answer.operationId);
      if (pending.value.get(answer.operationId)?.stopReview) {
        if (source !== "manual" || !row || !sameStage(answer, actual)) return;
        put({ target, row: answer, stopReview: "reviewed", checked: true });
      } else if (visible.value && !listed) {
        put({ target, row: answer, checked: true, hint: "已核对，" + outcome(answer) + "。" });
      } else {
        const instruction = answer.state === "CLAIMED"
          ? "可稍后再查或尝试停止，请勿重提。"
          : "可保留或停止本次申请，请勿重提。";
        if (visible.value) showNote(answer, "已核对。" + instruction);
        else notice.value = outcome(answer) + "。" + instruction;
      }
      // 窗口外线索不复用旧对象资料。仅对本次主动按号读到的回执说明目标，换页即撤下。
      if (!listed && source === "manual" && visible.value && fromHistory && pageAtStart === sequence &&
          !loading.value && !error.value && allowed(target)) {
        rowNote.value = { id: answer.operationId, text: describe(target) };
      }
    }).catch(cause => {
      if (generationAtStart !== generation.value) return;
      if (cause instanceof AuthError && cause.status === 403) return denied();
      if (settled()) return;
      const hint = "本次未取得结果，请稍后核对或联系值守。请勿重复提交。";
      const uncertain = row && pending.value.get(row.operationId);
      if (uncertain?.stopReview && uncertain.row) {
        put({ ...uncertain, stopReview: "required", checked: false });
        showNote(uncertain.row, hint);
        return;
      }
      if (row?.state === "CLOSED") showNote(row, hint);
      else if (pending.value.get(identity(item)) === item) put({ ...item, checked: false, hint });
      else notice.value = hint;
    }).finally(() => {
      draft?.stop();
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
  async function submit(target: Target, review: Review, answer: string, guard: OperationGuard, panel?: symbol) {
    const path = target.resource;
    if (blocked(path) || !allowed(target) || !guard.current()) return;
    const original = session;
    const start = generation.value;
    const request = registration(target, review);
    const body = execution(target, review, answer);
    const attempt = ++submitSequence;
    interruptedSubmit.value = undefined;
    keys.set(path, request.registrationKey);
    put({ target, sending: true });
    notice.value = "";
    let registeredRow: Receipt | undefined;
    try {
      const draft = watchDraft(target);
      let entry: ReturnType<typeof registered>;
      try {
        const data = await auth.requests.grantWrite("post", OPS, request, guard);
        if (session !== original) return;
        entry = registered(data, target, request.registrationKey);
        registeredRow = draft.resolve(entry.receipt);
      } finally {
        draft.stop();
      }
      if (!entry.created || !guard.current() || start !== generation.value || latest(registeredRow).state !== "PENDING") {
        resolveDraft(target, registeredRow);
        accept(registeredRow);
        return;
      }
      // 登记一经确认，列表与在途执行必须跟踪同一办理号。响应未到前不开放同资源查证或停止。
      resolveDraft(target, registeredRow, true);
      const result = await auth.requests.grantWrite(target.method, target.path, body, guard, {
        "X-Grant-Operation": registeredRow.operationId, "X-Grant-Proof": entry.proof
      });
      if (session !== original) return;
      const final = latest(receipt(result, target, registeredRow.operationId));
      accept(final, { refresh: !guard.current() });
      return final;
    } catch (cause) {
      if (original !== session) return;
      const failure = cause instanceof AuthError ? cause : undefined;
      if (failure?.status === 403) { denied(); return; }
      // 只有发送层明确确认 preflight 时才知道这一步未送出。离开页面或换人后不再回填。
      const unissued = failure?.stage === "preflight";
      const notRegistered = !registeredRow && (unissued || failure?.stage === "rejected");
      if (panel && attempt === submitSequence && start === generation.value && !visible.value && !guard.current()) {
        const key = notRegistered ? undefined : registeredRow?.operationId ?? path;
        interruptedSubmit.value = { panel, key, unissued };
      }
      if (notRegistered) {
        remove(path);
        if (failure.code === "REFERENCE_GRANT_ACTIVE" || failure.code === "REFERENCE_GRANT_LIMIT") enter();
        notice.value = failure.message;
        throw failure;
      }
      if (registeredRow) {
        const known = latest(registeredRow);
        if (known.state === "CLOSED") {
          accept(known);
          return;
        }
        const hint = unissued && known.state === "PENDING" ? unsent : "已登记，执行结果待核对。请勿重复提交。";
        put({ target, row: known, hint });
      } else put({ target, hint: "登记结果待核对，未发送业务请求。请勿重复提交。" });
      if (failure?.code === "REFERENCE_POLICY_CONFLICT") {
        notice.value = "授权范围已变化，请核对原办理结果后重新确认。";
      }
      if (start === generation.value) void observe(path, registeredRow?.operationId ?? path);
      // 仍按原号查证。让个人分配窗口同时作废旧的账户摘要，避免在停用目标上反复尝试授予。
      if (target.action === "ASSIGN_ROLE" && stoppedAssignment(failure)) throw failure;
    }
  }

  function canStop({ target, row, stopReview }: Item) {
    const current = row && pending.value.get(row.operationId);
    return !!row && row.state !== "CLOSED" && !!current?.row && sameStage(row, current.row) &&
      stopReview !== "required" && current.stopReview === stopReview &&
      current.target.resource === target.resource && current.target.action === target.action &&
      allowed(target) && !auth.checkingAccess && !settling.value;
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
    if (!current || !canStop(item)) {
      stopNotice(row.operationId, "原办理已变化，停止请求未发出。请核对最新记录。");
      return;
    }
    stopNotice(row.operationId);
    if (watching.get(path)?.id === row.operationId) watching.get(path)?.controller.abort();
    put({ ...current, sending: true });
    let requested = false;
    try {
      const query = new URLSearchParams({ action: target.action, ...target.target });
      const check = active(await auth.requests.read(OPS + "/active?" + query, view.signal, false, guard), target);
      if (!guard.current() || !canStop(item) || !sameStage(row, check.receipt)) {
        throw new AuthError("办理状态已变化，请重新核对。");
      }
      const body = sealBody(check);
      requested = true;
      const result = await auth.requests.grantWrite("post", OPS + "/seal", body,
        { ...guard, canSend: () => canStop(item) && guard.canSend?.() !== false });
      if (original !== session) return;
      const final = receipt(result, target, row.operationId);
      if (!sameRegistration(row, final) || final.claimedAt !== row.claimedAt || final.state !== "CLOSED" ||
          final.result !== (row.state === "PENDING" ? "NOT_EXECUTED" : "SEALED")) {
        throw new AuthError("尚未确认停止结果。");
      }
      accept(final, { fromHistory: true });
    } catch (cause) {
      if (original !== session) return;
      if (cause instanceof AuthError && cause.status === 403) return denied();
      const unissued = !requested || (cause instanceof AuthError && cause.stage === "preflight");
      const known = latest(row);
      if (known.state === "CLOSED") return accept(known, { fromHistory: true });
      const rejected = cause instanceof AuthError && cause.stage === "rejected";
      // 结果未知按原号保留。独立提示随该号终态清除，不与别的申请共用全窗警告。
      const hint = unissued ? "停止请求未发出，请核对原办理。" : rejected ? "停止请求未获准，请核对原办理。" : "";
      if (hint) stopNotice(row.operationId, hint);
      const remaining = put({ target, row: known, stopReview: unissued || rejected ? undefined : "required" });
      if (guard.current()) await verify(remaining, "stop");
    }
  }

  return { ready, loading, requestedPage, pending, clueHint, unlisted, otherPending, expandClues, history, labels, currentUsers, page, pageCount, total, needsHome, hasNext, limitReached,
    capable, visible, accessChanged, notice, confirmed, rowNote, error, listWarning, panelWarning, revision, generation, checking,
    filter, filtered, pendingOnly, switchView, openHistory, applyFilter, exact, exactPage, statistics, readExact, sequentialAvailable, quick, recover,
    blocked, sending, allowed, load, verify, submit, canStop, stop, denied, onRevision };
}
