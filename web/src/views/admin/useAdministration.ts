import { onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { page } from "../../api/administration";
import { AuthError } from "../../api/auth";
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
  const busy = ref(false);
  const error = ref("");
  async function run(action: () => Promise<void>, confirm?: string) {
    if (busy.value) return;
    busy.value = true;
    error.value = "";
    try {
      if (confirm) await ElMessageBox.confirm(confirm, "确认操作", { confirmButtonText: "确认", cancelButtonText: "取消", type: "warning" });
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
