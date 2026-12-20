<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ArrowLeft, ArrowRight, Loading } from "@element-plus/icons-vue";
import { MAX_BROWSE_PAGE, browsePages, grantPageButtons, validGrantPage } from "../../api/grantQuery";
import { useGrantDesk } from "../../store/grantDesk";

const props = defineProps<{ disabled: boolean }>();
const emit = defineEmits<{ navigate: [number: number | bigint] }>();
const { exact, exactPage, statistics, loading, requestedPage, error, history, pageCount,
  total, hasNext, limitReached, ready, needsHome, visible, filter, filtered, pendingOnly, page } = useGrantDesk();
const status = ref<HTMLElement>();
defineExpose({ status });
const destination = ref<HTMLInputElement>();
const message = ref("");
const at = computed(() => exactPage.value ?? BigInt(page.value));
const missing = computed(() => !!statistics.value?.outOfRange);
const lastPage = computed(() => browsePages(statistics.value?.totalPages ?? 0n));
const buttons = computed(() => grantPageButtons(at.value, lastPage.value));
const first = computed(() => at.value === 1n || (exact.value && !statistics.value?.total));
const jumpLimit = computed(() => {
  if (needsHome.value) return;
  if (!exact.value) return page.value >= 4 ? BigInt(page.value - 1) : undefined;
  const last = lastPage.value;
  return last && (last > 1n || missing.value) ? last : undefined;
});

// 同页重算后跳转范围会重建。快速查阅读失败仍可重试原页，不随 loading 清空输入。
watch([visible, page, filter, exactPage, jumpLimit], () => {
  message.value = "";
  if (destination.value) destination.value.value = "";
});

function revisit() {
  const input = destination.value;
  if (!input || props.disabled || !jumpLimit.value) return;
  if (!validGrantPage(input.value) || BigInt(input.value) > jumpLimit.value) {
    message.value = "请输入 1 到 " + jumpLimit.value + " 之间的整数页码。";
  } else if (BigInt(input.value) === at.value) {
    message.value = "已在第 " + at.value + " 页，请选择其他页或刷新列表。";
  } else {
    emit("navigate", exact.value ? BigInt(input.value) : Number(input.value));
    return;
  }
  input.focus();
}
</script>

<template>
  <div id="grant-page-status" ref="status" class="page-status" role="status" aria-atomic="true" tabindex="-1"
    :class="{ limited: statistics && statistics.totalPages > lastPage }"
    :title="statistics && pageCount ? '第 ' + at + ' 页，共 ' + statistics.totalPages + ' 页，本页 ' + pageCount + ' 条' : undefined">
    <template v-if="loading">
      <el-icon v-if="history.length" class="is-loading" aria-hidden="true"><Loading /></el-icon>
      <span :class="{ 'sr-only': !history.length }">正在核对第 {{ requestedPage }} 页…</span>
    </template>
    <template v-else-if="pageCount !== undefined">
      <span v-if="filtered" class="scope">已筛选</span>
      <span v-if="pendingOnly" class="scope">全部待核</span>
      <template v-else-if="statistics">
        <span>共 {{ statistics.total }} 条</span>
        <span class="pages"><span class="sr-only">共 </span>{{ statistics.totalPages }} 页</span>
        <span v-if="statistics.totalPages > lastPage && !limitReached">可查前 {{ lastPage }} 页</span>
      </template>
      <template v-else>
        <span v-if="total !== undefined">本次可见共 {{ total }} 条</span>
        <span v-else>逐页查看</span>
      </template>
      <strong v-if="pageCount" :class="{ 'sr-only': exact }">第 {{ at }} 页</strong>
      <span :class="{ 'sr-only': exact && !pageCount }">本页 {{ pageCount }} 条</span>
      <span v-if="limitReached">已达 {{ MAX_BROWSE_PAGE }} 页上限</span>
      <span v-else-if="hasNext" class="sr-only">还有下一页</span>
      <span v-else-if="pageCount">已到末页</span>
      <span v-if="missing">第 {{ at }} 页已不存在，{{ statistics?.total ? '请重新选择。' : '当前范围没有可见记录。' }}</span>
    </template>
    <span v-else-if="needsHome"><strong v-if="history.length">上次第 {{ at }} 页</strong> {{ error ? '读取失败，请重试返回首页' : '请返回首页重新核对' }}</span>
    <span v-else-if="error && history.length">读取失败，仍显示<strong>第 {{ at }} 页</strong></span>
    <span v-else-if="error">读取失败，请刷新列表</span>
    <span v-else>记录已更新，请刷新列表核对</span>
    <span v-if="!loading && !ready">待办未核实</span>
  </div>
  <nav aria-label="办理记录分页" class="page-actions" :class="{ numbered: exact }">
    <el-button v-if="!exact" :disabled="first || disabled" aria-label="返回首页" @click="emit('navigate', 1)">
      <span class="label">返回</span>首页
    </el-button>
    <el-button :disabled="first || disabled || needsHome || missing" aria-label="上一页" :icon="exact ? ArrowLeft : undefined"
      @click="emit('navigate', exact ? at - 1n : page - 1)"><template v-if="!exact">上一页</template></el-button>
    <template v-for="item in buttons" :key="String(item.number)">
      <span v-if="item.gap" class="gap" aria-hidden="true">…</span>
      <el-button class="number" :class="{ distant: !item.nearby, endpoint: missing && (item.number === 1n || item.number === jumpLimit) }" :disabled="disabled"
        :type="item.number === at ? 'primary' : 'default'" :aria-label="'第 ' + item.number + ' 页'"
        :aria-current="item.number === at ? 'page' : undefined"
        @click="item.number !== at && emit('navigate', item.number)">{{ item.number }}</el-button>
    </template>
    <el-button :disabled="!hasNext || limitReached || disabled" aria-label="下一页" :icon="exact ? ArrowRight : undefined"
      @click="emit('navigate', exact ? at + 1n : page + 1)"><template v-if="!exact">下一页</template></el-button>
  </nav>
  <form v-if="jumpLimit" class="revisit" @submit.prevent="revisit">
    <label>
      <template v-if="exact">跳至</template>
      <template v-else>已访问页 1–{{ jumpLimit }}</template>
      <input ref="destination" :name="exact ? 'exact-page' : 'visited-page'" type="text" inputmode="numeric"
        autocomplete="off" spellcheck="false" :disabled="disabled" :aria-invalid="!!message"
        :aria-describedby="message ? 'grant-page-error' : 'grant-page-range'" @input="message = ''" />
      <template v-if="exact">页</template>
    </label>
    <span id="grant-page-range" class="sr-only">输入 1 至 {{ jumpLimit }} 的整数，按回车确认</span>
    <el-button v-if="exact" native-type="submit" :disabled="disabled">前往</el-button>
    <el-button v-else native-type="submit" :disabled="disabled" aria-label="返回该页">返回<span class="label">该页</span></el-button>
  </form>
  <span v-if="message" id="grant-page-error" role="alert">{{ message }}</span>
</template>

<style scoped>
.page-actions, .revisit, .revisit label, .page-status {
  display: flex; gap: 8px; flex-wrap: wrap; align-items: center; min-width: 0; justify-content: center;
}
.page-status, .revisit, .page-actions { font-size: 14px; color: var(--el-text-color-regular); font-variant-numeric: tabular-nums; }
/* 长页码或待核提示换行时仍固定关闭入口靠右，避免落在页首按钮原来的位置。 */
.page-status, .page-actions, .revisit { margin-inline-end: auto; }
.page-status { gap: 6px; min-width: 1px; min-height: 1.5em; position: relative; line-height: 1.5; text-align: center; }
.page-status strong { color: var(--el-text-color-primary); }
.pages { border-inline-start: 1px solid var(--el-border-color); padding-inline-start: 8px; }
.scope { color: var(--el-text-color-primary); }
.numbered { gap: 4px; }
@media (min-width: 641px) {
  .page-actions:not(.numbered) .el-button, .revisit .el-button { padding-inline: 9px; }
}
@media (min-width: 811px) {
  /* 超过可查范围时让统计在剩余宽度内换行，保留页码、跳转与关闭入口位置。 */
  .page-status.limited { flex: 1 1 14em; justify-content: flex-start; }
}
.numbered .el-button { min-width: 32px; padding-inline: 6px; font-size: inherit; font-variant-numeric: tabular-nums; }
.numbered .el-button:not(.is-disabled):not([aria-current]):not(:hover):not(:focus-visible) {
  background: var(--el-fill-color-light); border-color: transparent; color: var(--el-text-color-primary);
}
[aria-current] { font-weight: 600; }
.gap { padding-inline: 3px; }
.revisit label { gap: 6px; }
.revisit input { border: 1px solid var(--el-border-color); color: var(--el-text-color-primary);
  background: var(--el-bg-color); border-radius: var(--el-border-radius-base); padding-inline: 4px;
  width: 4em; height: var(--el-component-size); text-align: center; font-variant-numeric: tabular-nums; }
.revisit input:hover { border-color: var(--el-color-primary); }
#grant-page-error { color: var(--el-color-danger-dark-2); order: 1; flex-basis: 100%; text-align: center; }
.page-status:focus-visible, .revisit input:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: 2px; }
@media (max-width: 810px) {
  .page-status { flex-basis: 100%; }
}
@media (max-width: 640px) {
  .label { display: none; }
  .page-actions { flex: 1 1 auto; }
  .page-actions:has(+ .revisit) { flex-basis: 100%; }
  .numbered .el-button { min-width: 44px; }
  .revisit { flex: 1 1 0; }
  .revisit input { font-size: 16px; width: 3.5em; min-height: 44px; }
}
@media (max-width: 420px) {
  .page-actions { gap: 4px; }
  .numbered .distant:not(.endpoint), .numbered .gap { display: none; }

  .page-status { font-size: 13px; }
}
@media (prefers-reduced-motion: reduce) {
  .is-loading { animation: none; }
}
</style>
