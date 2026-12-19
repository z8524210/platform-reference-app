import { h, onBeforeUnmount, onMounted, ref, shallowRef, watch, type VNode } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { page } from "../../api/administration";
import { AuthError } from "../../api/auth";
import { accountNotice, removalNotice, unknownAccountImpact, unknownRemovalImpact } from "../../api/accountImpact";
import type { RolePermissionBinding } from "../../api/rolePermissions";
import { object } from "../../api/access";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";

export const feedback = (error: unknown) => error instanceof AuthError ? error.message : "无法读取数据，请检查连接后刷新。";

/** 创建详情只属于当前有权查看的经办人，不能在权限恢复后重新出现。 */
export function useCreation(permission: string) {
  const auth = useAuthStore();
  const receipt = ref("");
  watch([() => auth.account?.userId, () => auth.has(permission)], () => { receipt.value = ""; }, { flush: "sync" });
  return receipt;
}

export function usePage<T>(path: string, decode: (value: unknown) => T, immediate = true, guard?: OperationGuard) {
  const auth = useAuthStore();
  const rows = shallowRef<T[]>([]);
  const total = ref(0);
  const number = ref(1);
  const size = 20;
  const loading = ref(false);
  const error = ref("");
  let pending: AbortController | undefined;
  // 翻页和刷新沿用上次已提交的筛选条件，未提交的输入不影响当前结果。
  let filters: Record<string, string> = {};
  async function load(current = number.value, criteria = filters, afterSave = false) {
    filters = { ...criteria };
    const params = new URLSearchParams({ ...filters, pageNumber: String(current), pageSize: String(size) });
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    number.value = current;
    rows.value = [];
    error.value = "";
    loading.value = true;
    try {
      const data = page(await auth.requests.read(`${path}?${params}`, controller.signal, afterSave, guard), decode);
      if (!controller.signal.aborted) {
        rows.value = data.items;
        total.value = data.totalItems;
      }
    } catch (cause) {
      if (!controller.signal.aborted) {
        error.value = feedback(cause);
        total.value = 0;
      }
    } finally {
      if (pending === controller) loading.value = false;
    }
  }
  onMounted(() => { if (immediate) void load(); });
  function reset() {
    pending?.abort();
    rows.value = [];
    error.value = "";
    total.value = 0;
    loading.value = false;
  }
  onBeforeUnmount(reset);
  return { rows, total, number, size, loading, error, load, reset };
}

/** MessageBox.close 会影响其他页面。把确认框挂到当前组件独占的宿主，换号或卸载仅取消本组件确认。 */
export function useConfirmation(allowed?: () => boolean) {
  const auth = useAuthStore();
  const host = document.createElement("div");
  function dismiss() {
    host.querySelectorAll<HTMLButtonElement>("button.cancel-owned-action").forEach(button => button.click());
    host.remove();
  }
  onBeforeUnmount(dismiss);
  if (allowed) watch(allowed, valid => { if (!valid) dismiss(); }, { flush: "sync" });
  watch(() => auth.account?.userId, dismiss, { flush: "sync" });
  return (message: string | VNode, title: string, confirmButtonText: string, cancelButtonText = "取消") => {
    if (!host.isConnected) document.body.append(host);
    return ElMessageBox.confirm(message, title, {
      appendTo: host, cancelButtonClass: "cancel-owned-action", type: "warning", confirmButtonText, cancelButtonText
    });
  };
}

/** 弹窗确认及接口调用共享同一忙碌状态，避免双击重复提交。 */
export function useOperation(allowed?: () => boolean, guard?: OperationGuard, inline = false) {
  const auth = useAuthStore();
  const condition = shallowRef<() => boolean>();
  const available = () => auth.canAccess && (allowed?.() ?? true) && (condition.value?.() ?? true);
  const showConfirmation = useConfirmation(available);
  const lifetime = new AbortController();
  let notification: ReturnType<typeof ElMessage.error> | undefined;
  watch(() => auth.account?.userId, () => notification?.close(), { flush: "sync" });
  onBeforeUnmount(() => {
    lifetime.abort();
    notification?.close();
  });
  const busy = ref(false);
  const error = ref("");
  // 附加影响仅作办理提示，不能自行推导员工的全部资格。撤销仍由原命令重新鉴权。
  async function impact(path: string, binding?: RolePermissionBinding) {
    const unknown = "尚未核实对仓库查看、维护及新增仓库资格的影响，请由有权人员核对。";
    const restoring = path.endsWith("/restore-impact");
    const combine = (account: string, warehouse: string) =>
      (restoring ? [warehouse, account] : [account, warehouse]).filter(Boolean).join("\n");
    const accountUnknown = path.endsWith("/disable-impact")
      ? "尚未核实受影响账户的实际权限，请由有权人员核对。" : unknownAccountImpact;
    const unverified = combine(binding ? unknownRemovalImpact : accountUnknown, unknown);
    const canCheck = () => !lifetime.signal.aborted && available() &&
      ["user:read", "role:read", "permission:read", "user:role:manage", "role:permission:manage"]
        .every(permission => auth.has(permission));
    if (!canCheck()) return unverified;
    let data: unknown;
    try {
      data = await auth.requests.read(path, lifetime.signal, false, guard);
    } catch {
      return unverified;
    }
    try {
      if (!canCheck()) return unverified;
      const notice = binding
        ? await removalNotice(data, path, binding, resource => auth.requests.read(resource, lifetime.signal, "removalReview"))
        : accountNotice(data, path);
      if (!canCheck() || notice === unknownAccountImpact || !object(data)) return unverified;
      if (!auth.has("warehouse:scope:manage") || !auth.has("warehouse:read")) return combine(notice, unknown);
      if (data.warehouseImpact === null) return notice;
      return combine(notice, typeof data.warehouseImpact === "string" && data.warehouseImpact.trim()
        ? data.warehouseImpact : unknown);
    } catch (cause) {
      // 已取得但不属于本次恢复的预览不能成为确认依据。独立撤销仍按原资格办理。
      if (guard && restoring) throw cause;
      return unverified;
    }
  }
  type Confirmation = string | { title: string; question: string; confirmButtonText: string; code?: string; explanation?: string };
  type Operation = (scope: OperationGuard) => Promise<void>;
  async function run(action: Operation, confirm?: Confirmation, impactPath?: string, requirement?: () => boolean) {
    if (busy.value || !available() || (requirement && !requirement())) return;
    condition.value = requirement;
    busy.value = true;
    error.value = "";
    const owner = auth.account?.userId;
    const current = () => available() && auth.account?.userId === owner && !lifetime.signal.aborted;
    // 从确认开始持续观察。等待续期、锁或请求校验期间一旦失权，本次动作不可因恢复权限复活。
    let invalid = false;
    const unsubscribe = watch(current, valid => { if (!valid) invalid = true; }, { flush: "sync" });
    const scope: OperationGuard = guard ?? {
      current: () => !invalid && current(),
      canSend: () => !auth.checkingAccess,
      denied: () => { invalid = true; }
    };
    try {
      if (confirm) {
        const detail = impactPath ? await impact(impactPath) : "";
        if (!scope.current()) return;
        if (typeof confirm === "string") {
          await showConfirmation(detail ? confirm + " " + detail : confirm, "确认操作", "确认");
        } else {
          const message = h("div", { style: { overflowWrap: "anywhere" } }, [
            h("strong", confirm.question),
            confirm.code && h("p", { style: { fontSize: "13px", color: "var(--el-text-color-regular)" } }, confirm.code),
            detail && h("p", { style: { marginTop: "8px", whiteSpace: "pre-line" } }, detail),
            confirm.explanation && h("p", { style: { marginTop: "8px" } }, confirm.explanation)
          ]);
          await showConfirmation(message, confirm.title, confirm.confirmButtonText);
        }
        if (!scope.current()) return;
      }
      await action(scope);
    } catch (cause) {
      if (cause === "cancel" || cause === "close") return;
      if (!scope.current()) return;
      error.value = feedback(cause);
      notification?.close();
      if (!inline) notification = ElMessage.error(error.value);
    } finally {
      unsubscribe();
      condition.value = undefined;
      busy.value = false;
    }
  }
  function runFor(requirement: () => boolean, action: Operation, confirm?: Confirmation) {
    return run(action, confirm, undefined, requirement);
  }
  return { busy, error, run, runFor, impact };
}
