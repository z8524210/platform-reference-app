import { computed, onScopeDispose, ref, type ComputedRef } from "vue";
import type { Role } from "../../api/administration";
import type { usePage } from "./useAdministration";

/** 角色管理和个人分配各自持有分页请求与已提交条件，不影响已分配角色的独立读取。 */
export function useRoleSearch(page: ReturnType<typeof usePage<Role>>, canRead: ComputedRef<boolean>) {
  const { number, size, total, loading, error } = page;
  const applied = ref("");
  const lastPage = computed(() => Math.max(1, Math.ceil(total.value / size)));
  // 等到当前请求及末页纠正结束再更新分页器，避免临时的空列表自动触发跳页。
  const visibleTotal = computed(() =>
    loading.value || error.value || number.value > lastPage.value ? undefined : total.value);
  const emptyText = computed(() => {
    if (loading.value) return "读取中…";
    if (error.value) return "尚未取得列表";
    if (total.value) return "角色列表已变化，请刷新后核对。";
    return applied.value ? "未找到匹配的角色，请调整关键词或重置。" : "暂无角色";
  });
  let request = 0;
  let disposed = false;
  async function load(current = number.value, afterSave = false) {
    if (disposed || !canRead.value) return;
    const sequence = ++request;
    const criteria: Record<string, string> = {};
    if (applied.value) criteria.keyword = applied.value;
    await page.load(current, criteria, afterSave);
    // 旧请求由 usePage 取消。这里只允许最新查询补读一次，防止旧末页覆盖新查询。
    if (sequence === request && canRead.value && !error.value && current > lastPage.value) {
      if (total.value) await page.load(lastPage.value, criteria, afterSave);
      else number.value = 1;
    }
    if (sequence === request && canRead.value && afterSave && error.value) {
      error.value = "本次已保存，角色列表刷新失败，请勿重复提交。" + error.value;
    }
  }
  function search(keyword: string) {
    if (disposed || !canRead.value) return;
    applied.value = keyword;
    return load(1);
  }
  function reset() {
    request++;
    page.reset();
    number.value = 1;
    applied.value = "";
  }
  onScopeDispose(() => { disposed = true; request++; });
  return { ...page, load, reset, search, applied, visibleTotal, emptyText };
}
