import { onBeforeUnmount, ref } from "vue";
import type { RowPosition } from "../../store/directoryPosition";

// 仅按已校验的账户 ID 找回行。昵称、页内序号、原按钮节点都可能在重新读取时失效。
export function useDirectoryRows() {
  const pane = ref<HTMLElement>();
  const highlight = ref("");
  const unavailable = ref("");
  let timer: ReturnType<typeof setTimeout> | undefined;
  const find = (id: string) => pane.value?.querySelector<HTMLElement>(`.user-row[data-id="${id}"]`);
  const scroller = () => pane.value?.closest(".el-scrollbar__wrap") ?? document.scrollingElement;
  const inset = () => document.querySelector(".fixed-header")?.getBoundingClientRect().bottom ?? 0;

  function capture(id?: string, action?: string): RowPosition | undefined {
    const line = inset();
    const row = id ? find(id) : Array.from(pane.value?.querySelectorAll<HTMLElement>(".user-row") ?? [])
      .find(e => e.getBoundingClientRect().bottom > line);
    if (!row?.dataset.id) return;
    return { id: row.dataset.id, top: row.getBoundingClientRect().top, action };
  }

  function release() {
    pane.value?.style.removeProperty("min-height");
  }
  function reset() {
    release();
    unavailable.value = highlight.value = "";
    clearTimeout(timer);
  }
  function reserve() {
    // 重读时清除旧行和操作，只保留其高度，避免浏览器把滚动条截回页面顶部。
    // 同步预留。等待 Vue 更新容器样式时，子行可能已经卸载并触发焦点重排。
    const area = pane.value;
    if (area) area.style.minHeight = area.getBoundingClientRect().height + "px";
  }
  function mark(id: string) {
    clearTimeout(timer);
    highlight.value = id;
    timer = setTimeout(() => { highlight.value = ""; }, 3500);
  }
  function restore(position: RowPosition) {
    const row = find(position.id);
    if (!row) {
      unavailable.value = "该账户已不在当前页，已保留原查询条件。请重新查询。";
      document.getElementById("user-keyword")?.focus();
      return;
    }
    const container = scroller();
    if (container) container.scrollTop += row.getBoundingClientRect().top - position.top;
    if (!position.action) return;
    const action = row.querySelector<HTMLElement>(`[data-action="${position.action}"]`) ?? row.querySelector<HTMLElement>(".id");
    action?.focus({ preventScroll: true });
    const box = action?.getBoundingClientRect();
    if (box && (box.top < inset() || box.bottom > innerHeight)) action?.scrollIntoView({ block: "center" });
  }
  onBeforeUnmount(reset);
  return { pane, release, highlight, unavailable, capture, reserve, restore, reset, mark };
}
