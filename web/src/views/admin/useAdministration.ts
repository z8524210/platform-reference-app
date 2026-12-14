import { h, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { page } from "../../api/administration";
import { AuthError } from "../../api/auth";
import { object } from "../../api/access";
import { useAuthStore } from "../../store/modules/auth";

export const feedback = (error: unknown) => error instanceof AuthError ? error.message : "无法读取数据，请检查连接后刷新。";

export function usePage<T>(path: string, decode: (value: unknown) => T, immediate = true) {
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
  async function load(current = number.value, criteria = filters) {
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
      const data = page(await auth.requests.read(`${path}?${params}`, controller.signal), decode);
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
  onBeforeUnmount(() => pending?.abort());
  return { rows, total, number, size, loading, error, load };
}

/** 弹窗确认及接口调用共享同一忙碌状态，避免双击重复提交。 */
export function useOperation() {
  const auth = useAuthStore();
  const lifetime = new AbortController();
  onBeforeUnmount(() => lifetime.abort());
  const busy = ref(false);
  const error = ref("");
  // 附加影响仅作办理提示，不能自行推导员工的全部资格。撤销仍由原命令重新鉴权。
  async function impact(path: string) {
    const unknown = "尚未核实对仓库查看、维护及新增仓库资格的影响，请由有权人员核对。";
    if (!["user:read", "role:read", "user:role:manage", "role:permission:manage", "warehouse:scope:manage"].every(permission => auth.has(permission))) return unknown;
    try {
      const data = await auth.requests.read(path, lifetime.signal);
      if (object(data) && data.warehouseImpact === null) return "";
      if (object(data) && typeof data.warehouseImpact === "string" && data.warehouseImpact) return data.warehouseImpact;
    } catch {
      // 读取不完整时不能据此认定无影响。
    }
    return unknown;
  }
  async function run(action: () => Promise<void>,
    confirm?: string | { title: string; question: string; confirmButtonText: string }, impactPath?: string) {
    if (busy.value) return;
    busy.value = true;
    error.value = "";
    try {
      if (confirm) {
        const detail = impactPath ? await impact(impactPath) : "";
        if (lifetime.signal.aborted || !auth.canAccess) return;
        const options = { cancelButtonText: "取消", type: "warning" } as const;
        if (typeof confirm === "string") {
          await ElMessageBox.confirm(detail ? confirm + " " + detail : confirm, "确认操作", { ...options, confirmButtonText: "确认" });
        } else {
          const message = h("div", { style: { overflowWrap: "anywhere" } }, [
            h("strong", confirm.question),
            detail && h("p", { style: { marginTop: "8px", whiteSpace: "pre-line" } }, detail)
          ]);
          await ElMessageBox.confirm(message, confirm.title, { ...options, confirmButtonText: confirm.confirmButtonText });
        }
        if (lifetime.signal.aborted || !auth.canAccess) return;
      }
      await action();
    } catch (cause) {
      if (cause === "cancel" || cause === "close") return;
      error.value = feedback(cause);
      ElMessage.error(error.value);
    } finally {
      busy.value = false;
    }
  }
  return { busy, error, run };
}
