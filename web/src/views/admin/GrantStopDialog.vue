<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from "vue";
import { formatGrantTime, outcome, useGrantDesk, verbs, type Item } from "../../store/grantDesk";
import GrantObjects from "./GrantObjects.vue";

const emit = defineEmits<{ busy: [value: boolean]; restore: [] }>();
const desk = useGrantDesk();
const { visible, generation } = desk;
const selected = shallowRef<Item>();
const shown = ref(false);
const cancelButton = ref<{ $el: HTMLButtonElement }>();
const claimed = computed(() => selected.value?.row?.state === "CLAIMED");
let origin: HTMLButtonElement | undefined;
let submitting = false;
let windowId = 0;
let closing = false;

function open(item: Item, event: MouseEvent) {
  if (selected.value || !visible.value || !desk.canStop(item) || desk.sending(item.target.resource)) return;
  origin = event.currentTarget instanceof HTMLButtonElement ? event.currentTarget : undefined;
  selected.value = item;
  shown.value = true;
  emit("busy", true);
}
defineExpose({ open });

function focusCancel() {
  const button = cancelButton.value?.$el;
  if (button && document.activeElement === button.closest(".el-dialog")) button.focus({ preventScroll: true });
}

function afterOpen() {
  requestAnimationFrame(focusCancel);
}
function afterClose() {
  closing = false;
  void finish();
}

function close() {
  if (!shown.value) return;
  shown.value = false;
  closing = true;
}

// 办理窗口关闭、换页或失权时，旧确认立即作废。不能用新窗口沿用旧确认发出停止。
watch([visible, generation], () => {
  windowId++;
  origin = undefined;
  close();
}, { flush: "sync" });
watch(() => selected.value && desk.canStop(selected.value), valid => {
  if (shown.value && !valid) {
    close();
    if (visible.value) desk.notice.value = "原办理或资格已变化，停止请求未发出。请核对最新记录。";
  }
});

async function finish() {
  if (submitting || closing || shown.value) return;
  selected.value = undefined;
  emit("busy", false);
  const button = origin;
  origin = undefined;
  await nextTick();
  if (!visible.value || !button || (document.activeElement !== document.body &&
      document.activeElement !== button.closest(".el-dialog"))) return;
  if (button.isConnected && !button.disabled) button.focus();
  else emit("restore");
}

async function confirm() {
  const item = selected.value;
  if (!shown.value || !item || submitting || !desk.canStop(item)) return;
  const current = windowId;
  submitting = true;
  close();
  try {
    await desk.stop(item, {
      current: () => visible.value && windowId === current && desk.allowed(item.target),
      denied: desk.denied
    });
  } finally {
    submitting = false;
    await finish();
  }
}
</script>

<template>
  <el-dialog :model-value="shown" append-to-body destroy-on-close class="admin-dialog grant-stop" width="510px" align-center
    :title="claimed ? '尝试停止本次办理' : '停止本次申请'" :close-on-click-modal="false" :show-close="false"
    :before-close="close" @closed="afterClose" @opened="focusCancel" @open-auto-focus="afterOpen">
    <div v-if="selected?.row && visible" class="stop-content">
      <div class="stop-heading">
        <strong>{{ verbs[selected.target.action] }}</strong>
        <time :datetime="selected.row.createdAt">登记于 {{ formatGrantTime(selected.row.createdAt) }}</time>
      </div>
      <GrantObjects :item="selected" />
      <p class="stop-state">{{ outcome(selected.row) }}</p>
      <p v-if="selected.stopReview">上次停止可能仍在处理中。不确定时，请选「继续保留」并联系值守。</p>
      <p v-if="claimed">尚不确定本次是否已提交。已提交的结果会保留，不会撤销已生效的授权。仅在确认尚未提交、能阻止原办理继续执行时，才可封存本次办理。</p>
      <p v-else>成功停止后，本次申请不会执行。已生效的授权不受影响。</p>
      <p>核实本次结果后，如仍需办理，请从最新预览重新确认。</p>
    </div>
    <template #footer>
      <el-button ref="cancelButton" @click="close">继续保留</el-button>
      <el-button type="danger" :disabled="!shown" @click="confirm">{{ claimed ? '确认尝试停止' : '确认停止' }}</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.stop-content { line-height: 1.65; }
.stop-heading { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 4px; }
.stop-heading strong { font-size: 15px; color: var(--el-text-color-primary); }
.stop-heading time { font-size: 13px; font-variant-numeric: tabular-nums; }
.stop-state { margin: 12px 0 6px; font-weight: 600; }
p + p { margin-top: 6px; }
:global(.el-dialog.grant-stop) { max-height: calc(100dvh - 24px); display: flex; flex-direction: column;
  overflow: auto; overscroll-behavior: contain; }
:global(.grant-stop .el-dialog__body) { overflow: auto; min-height: 100px; overscroll-behavior: contain; }
:global(.grant-stop button:focus-visible) { outline: 2px solid var(--el-color-primary); outline-offset: 2px; }
.el-button { touch-action: manipulation; -webkit-tap-highlight-color: rgb(31 98 181 / 16%); }
.el-button--danger {
  --el-button-hover-bg-color: var(--el-color-danger-dark-2);
  --el-button-hover-border-color: var(--el-color-danger-dark-2);
}
@media (max-width: 640px) {
  .el-button { min-height: 44px; }
}
</style>
