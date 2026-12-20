<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { Tickets } from "@element-plus/icons-vue";
import { useGrantDesk, formatGrantTime, outcome, verbs, type Item } from "../../store/grantDesk";
import { targetFrom } from "../../api/grantProtocol";
import { MAX_BROWSE_PAGE, browsePages, type GrantFilter } from "../../api/grantQuery";
import GrantHistoryFilter from "./GrantHistoryFilter.vue";
import GrantObjects from "./GrantObjects.vue";
import GrantPages from "./GrantPages.vue";
import GrantStopDialog from "./GrantStopDialog.vue";

const desk = useGrantDesk();
const { capable, history, checking, pending, clueHint: hint, expandClues, otherPending, page, pageCount, needsHome,
  ready, filter, filtered, pendingOnly, exact, exactPage, statistics, limitReached,
  visible, sequentialAvailable, loading, accessChanged, notice, confirmed, rowNote, error, generation } = desk;
const guide = ref<HTMLElement>();
const results = ref<HTMLElement>();
const clues = ref<HTMLDetailsElement>();
// 新页或出现异常时才展开。核对返回时不覆盖用户在本页主动选择的开合状态。
watch([clues, expandClues], ([details, expand]) => {
  if (details && expand) details.open = true;
}, { flush: "post" });
const entry = ref<{ $el: HTMLButtonElement }>();
let openedAt = 0;
const pages = ref<InstanceType<typeof GrantPages>>();
const rows = computed<Item[]>(() => history.value.map(row =>
  pending.value.get(row.operationId) ?? { row, target: targetFrom(row) }));
const checkingThis = (item: Item) =>
  checking.value.get(item.target.resource) === (item.row?.operationId ?? item.target.resource);
const busy = (item: Item) => desk.sending(item.target.resource) || checking.value.has(item.target.resource);
const stopping = ref(false);
const stopDialog = ref<InstanceType<typeof GrantStopDialog>>();
const editing = ref(false);
const explaining = ref(false);
const navigating = computed(() => loading.value || stopping.value || editing.value);
const applied = computed(() => {
  const { action, from, to } = filter.value;
  const date = from && to ? "登记 " + from + (from === to ? "" : " 至 " + to)
    : from ? "登记自 " + from : to ? "登记至 " + to : "";
  return [date, action && verbs[action]].filter(Boolean).join(" · ");
});
watch(visible, open => {
  editing.value = explaining.value = false;
  if (open) {
    openedAt = generation.value;
    // 办理中断后由确认窗自动进入，只找回原申请。主动查阅由 openHistory 单独调度。
    if (!loading.value && !exact.value) void desk.load();
  }
});

// 办理结果未知时会从已销毁的确认窗自动跳转。仅在原焦点丢失时回到仍在场的父窗。
async function restoreEntry() {
  await nextTick();
  if (visible.value || !capable.value || openedAt !== generation.value || document.activeElement !== document.body) return;
  const parent = Array.from(document.querySelectorAll<HTMLElement>("[data-grant-parent]"))
    .find(el => el.getClientRects().length);
  const target = parent?.querySelector<HTMLButtonElement>("[data-grant-entry]:enabled");
  (target ?? parent ?? entry.value?.$el)?.focus();
}

function showStart(summary: HTMLElement | undefined) {
  const body = guide.value?.closest(".el-dialog__body");
  const dialog = body?.closest(".el-dialog");
  // 极矮屏由整窗滚动。直接定位本页提示与首条，避免把焦点送到长列表末尾。
  if (results.value && dialog && dialog.scrollHeight > dialog.clientHeight + 1) {
    results.value.scrollIntoView({ block: "start" });
    results.value.focus({ preventScroll: true });
  } else {
    if (body && results.value) {
      // 竖屏条件占满正文时优先让本页首条可见，仍可向上滚动修改条件。
      const start = results.value.getBoundingClientRect().top - body.getBoundingClientRect().top + body.scrollTop;
      body.scrollTop = body.clientHeight - start < 140 ? start : 0;
    }
    summary?.focus();
  }
}
async function navigate(number: number | bigint | "quick" | "recover" | "view", value?: GrantFilter) {
  if (!visible.value || stopping.value || loading.value || (editing.value && !value)) return;
  const current = generation.value;
  const trigger = document.activeElement;
  const summary = pages.value?.status;
  if (value) await desk.applyFilter(value, true);
  else if (number === "view") await desk.switchView();
  else if (number === "recover") await desk.recover();
  else if (number === "quick") await desk.quick();
  else if (typeof number === "bigint") await desk.readExact(number);
  else await desk.load(number);
  await nextTick();
  if (current !== generation.value || !visible.value || loading.value || summary !== pages.value?.status) return;
  if (document.activeElement === trigger || document.activeElement === document.body) {
    showStart(summary);
  }
}

async function verify(item: Item, event: MouseEvent) {
  const trigger = event.currentTarget;
  if (event.detail !== 0 || !(trigger instanceof HTMLButtonElement) || trigger !== document.activeElement) {
    return desk.verify(item);
  }
  // Element Plus 加载时会禁用原生按钮。只在焦点因此丢失且用户没有另选位置时恢复。
  const view = generation.value;
  const panel = guide.value;
  const intent = new AbortController();
  const moved = () => intent.abort();
  for (const type of ["focusin", "pointerdown", "keydown"]) {
    document.addEventListener(type, moved, { capture: true, signal: intent.signal });
  }
  try {
    await desk.verify(item);
    await nextTick();
    if (intent.signal.aborted || !visible.value || loading.value || guide.value !== panel ||
        generation.value !== view || document.activeElement !== document.body) return;
    if (trigger.isConnected && !trigger.disabled) {
      trigger.focus({ preventScroll: true });
    } else {
      // 待核转为终态时原行和按钮会消失。只在焦点确实丢失时回到同窗的分页状态。
      pages.value?.status?.focus();
    }
  } finally {
    intent.abort();
  }
}

</script>

<template>
  <section v-if="capable" class="grant-summary" aria-label="授权办理状态">
    <el-button ref="entry" :icon="Tickets" text aria-label="我的授权办理"
      aria-describedby="grant-entry-status" title="我的授权办理" @click="desk.openHistory()">
      <span class="label">我的授权办理</span>
      <span id="grant-entry-status" :aria-live="visible ? 'off' : 'polite'" aria-atomic="true">
        <strong v-if="pending.size" class="count"><span>本窗口已知 {{ pending.size }} 项办理待核对</span><span aria-hidden="true">待核</span></strong>
        <span v-else-if="loading" class="sr-only">正在核对本人办理记录…</span>
        <strong v-else-if="error"><span aria-hidden="true">!</span><span class="sr-only">办理记录暂未核实</span></strong>
      </span>
    </el-button>
    <div v-if="accessChanged && !error" class="grant-feedback" role="status">
      当前权限已变化，已关闭办理记录。请按原申请核对，勿重复提交。无法核对时请暂停办理并联系值守。
      <el-button link type="primary" @click="accessChanged = false">知道了</el-button>
    </div>
    <template v-if="!visible">
      <div v-for="[id, text] in confirmed" :key="id" class="grant-feedback" role="status">
        {{ text }}
        <el-button link type="primary" @click="confirmed.delete(id)">知道了</el-button>
      </div>
    </template>
    <div v-if="!visible && (error || hint || notice)" class="grant-feedback" role="status">
      <span v-if="notice">{{ notice }} </span>
      <span v-if="error">{{ error }} </span>
      <span v-if="hint && hint !== notice">{{ hint }}</span>
      <el-button v-if="!error && !hint" link type="primary" @click="notice = ''">知道了</el-button>
      <el-button v-else link type="primary" @click="desk.openHistory()">查看办理</el-button>
    </div>
  </section>
  <el-dialog v-if="capable" v-model="visible" append-to-body destroy-on-close @closed="restoreEntry" title="我的授权办理"
    class="admin-dialog grant-history" width="880px" align-center :close-on-click-modal="false">
    <template #header="{ titleId, titleClass }">
      <div class="history-heading">
        <h2 :id="titleId" :class="titleClass">我的授权办理</h2>
        <el-button :disabled="navigating || needsHome" aria-label="刷新列表" @click="navigate(exactPage ?? page)">刷新<span class="label">列表</span></el-button>
      </div>
    </template>
    <button type="button" class="skip-records" @click="pages?.status?.focus()">前往分页</button>
    <div ref="guide" class="guide">
      <strong>{{ pendingOnly ? '全部待核，不限登记时间。' : '本人在保留期内可查看的办理记录。' }}</strong>
      待核请勿重提。员工为当前目录资料，角色和权限为登记时资料。
      <el-button link type="primary" :aria-expanded="explaining" @click="explaining = !explaining">说明</el-button>
      <el-button link type="primary" :disabled="navigating" @click="navigate('view')">
        {{ pendingOnly ? '返回办理记录' : '全部待核' }}
      </el-button>
      <div v-if="explaining">
        <p>按当前权限统计保留期内符合条件的记录，每次可查前 {{ MAX_BROWSE_PAGE }} 页。「全部待核」不受筛选限制。查空不能认定办理已结束。</p>
        <p>待核申请优先，时间按部署地显示。登记日期含起止两天，可只填一端。员工未取得资料时仅列账户 ID。回执仅说明当次结果，请另核当前配置和员工实际权限。</p>
        <p>无法查证或失去资格时请暂停办理，联系值守。说明业务、时间、已知结果和待核事项，不要转发凭据。资格恢复后由本人重新核对。</p>
      </div>
    </div>
    <GrantHistoryFilter v-if="!pendingOnly" :initial="filter" :disabled="loading || stopping" @editing="editing = $event"
      @apply="navigate(1n, $event)" />
    <p v-if="editing" class="sr-only" id="grant-filter-status" role="status">
      条件已修改，尚未查询。当前范围为{{ applied || '保留期内全部可见记录' }}。
    </p>
    <section v-if="visible" ref="results" class="history-rows" tabindex="-1" aria-label="查询结果" aria-describedby="grant-page-status">
      <p v-if="loading && !history.length" aria-hidden="true" class="history-empty"
        :data-loading="'正在核对第 ' + desk.requestedPage.value + ' 页…'"></p>
      <p v-for="[id, text] in confirmed" :key="id" role="status" class="history-result">
        {{ text }}
        <el-button link type="primary" @click="confirmed.delete(id)">知道了</el-button>
      </p>
      <p v-if="notice" role="status" class="history-result">{{ notice }}</p>
      <p v-if="limitReached && pageCount !== undefined" role="status" class="history-result">
        {{ pendingOnly ? '请返回办理记录，按登记日期或动作查找。仍找不到请联系值守，请勿重提。' : '可尝试按日期或动作缩小查询范围。' }}
      </p>
      <p v-if="error" role="status" class="history-result">
        {{ error }}
        <template v-if="sequentialAvailable">
          可从当前范围首页开始。
          <el-button link type="primary" :disabled="navigating" @click="navigate('quick')">逐页查看</el-button>
        </template>
      </p>
      <p v-if="!ready" class="history-result" role="status">
        尚未核实本人待办，新办理已暂停。{{ pendingOnly || filtered ? '重试时返回未筛选首页。' : '' }}
        <el-button link type="primary" :disabled="navigating" @click="navigate('recover')">重试核对待办</el-button>
      </p>
      <details v-if="!loading && otherPending.length" ref="clues" class="grant-clue">
        <summary>{{ otherPending.length < pending.size ? '本页外待核线索' : '本窗口待核线索' }}（{{ otherPending.length }} 项）</summary>
        <p>线索序号仅用于区分本窗口的待核项，请勿重提。核对对象或停止办理，可查「全部待核」，或在办理记录中按登记日期、动作查找。</p>
        <div v-for="(item, index) in otherPending" :key="item.row?.operationId ?? item.target.resource">
          <span :id="'g-clue-' + index">线索 {{ index + 1 }} · {{ verbs[item.target.action] }}
            <time v-if="item.row" :datetime="item.row.createdAt">{{ formatGrantTime(item.row.createdAt) }}</time>
            {{ item.sending ? '正在办理' : item.hint || (item.row ? outcome(item.row) : '待核对') }}
            <span v-if="item.row && rowNote?.id === item.row.operationId && !error && desk.allowed(item.target)"
              role="status">{{ rowNote.text }}</span></span>
          <el-button type="primary" plain :aria-describedby="'g-clue-' + index"
            :loading="checkingThis(item)" :disabled="navigating || busy(item)"
            @click="verify(item, $event)">核对本次提交</el-button>
        </div>
      </details>
      <p v-if="statistics?.outOfRange && statistics.total" class="history-empty">
        可见页数已变化，请选择第 1 至 {{ browsePages(statistics.totalPages) }} 页。
      </p>
      <p v-else-if="statistics?.outOfRange" class="history-empty">当前范围没有可见记录，请调整条件或重置。</p>
      <p v-else-if="pageCount === 0" class="history-empty">
        {{ pendingOnly ? '当前没有可查看的待核申请。结果仍不明确时请勿重提，请联系值守。'
          : filtered ? '没有符合条件的可见记录，请调整条件或重置。' : '本页没有可查看的办理记录。' }}
      </p>
      <article v-for="(item, index) in rows" :key="item.row?.operationId ?? item.target.resource" class="grant-record" :class="{ unresolved: item.row?.state !== 'CLOSED' }">
        <header :id="'g-row-' + index">
          <div><strong>{{ verbs[item.target.action] }}</strong>
            <time v-if="item.row" :datetime="item.row.createdAt">登记于 {{ formatGrantTime(item.row.createdAt) }}</time>
          </div>
          <GrantObjects :item="item" />
        </header>
        <div class="actions">
          <p :role="item.row?.state !== 'CLOSED' ? 'status' : undefined">{{ item.sending ? '正在办理，请勿重复提交' : item.hint || (item.row && outcome(item.row)) }}</p>
          <small v-if="item.row?.state === 'CLOSED'">仅本次结果</small>
          <el-button v-if="item.row?.state === 'CLOSED'" link type="primary"
            :aria-describedby="'g-row-' + index" :loading="checkingThis(item)"
            :disabled="navigating || !!error || busy(item)" @click="verify(item, $event)">复查回执</el-button>
          <el-button v-else type="primary" plain :aria-describedby="'g-row-' + index" :loading="checkingThis(item)"
            :disabled="navigating || !!error || busy(item)" @click="verify(item, $event)">核对本次提交</el-button>
          <el-button v-if="item.row && item.row.state !== 'CLOSED'" type="danger" plain :aria-describedby="'g-row-' + index"
            :disabled="navigating || !!error || busy(item) || !desk.canStop(item)"
            @click="stopDialog?.open(item, $event)">{{ item.row.state === 'CLAIMED' ? '尝试停止本次办理' : '停止本次申请' }}</el-button>
        </div>
        <p role="status" aria-atomic="true">{{ rowNote && item.row?.operationId === rowNote.id ? rowNote.text : '' }}</p>
      </article>
    </section>
    <template #footer>
      <GrantPages ref="pages" :disabled="navigating" @navigate="navigate" />
      <el-button type="primary" @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
  <GrantStopDialog ref="stopDialog" @busy="stopping = $event" @restore="pages?.status?.focus()" />
</template>

<style scoped>
.grant-summary { display: contents; }
.grant-summary > .el-button { gap: 0; margin: 0; padding-inline: 8px; }
.grant-summary strong { display: inline-block; margin-left: 7px; padding: 4px 7px; background: #fff0d7;
  color: #874002; font-size: 13px; font-weight: 600; border-radius: 5px; }
.grant-feedback { flex: 0 0 100%; order: 1; background: var(--el-fill-color-light); color: var(--el-text-color-regular);
  font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; padding: 5px 10px; }
.grant-feedback .el-button { margin-left: 6px; }
/* 浅色主题运行时会连同 primary-dark-2 一起调亮。局部从当前主色取深阶，不改变 plain 和禁用态。 */
:global(:is(.grant-history, .grant-feedback) .el-button--primary:not(.is-plain)) {
  --grant-hover: color-mix(in srgb, var(--el-color-primary) 80%, black);
  --el-button-hover-bg-color: var(--grant-hover);
  --el-button-hover-border-color: var(--grant-hover);
  --el-button-hover-link-text-color: var(--grant-hover);
  --el-button-outline-color: var(--el-color-primary);
}
.grant-clue { padding: 10px 12px; background: #fff9ec; line-height: 1.65; }
.grant-clue summary { display: list-item; cursor: pointer; font-weight: 600; touch-action: manipulation; }
.grant-clue summary:hover { color: var(--el-color-primary); }
.grant-clue > div { margin-top: 6px; }
.grant-clue > div, .grant-record > header > div, .grant-record > div { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
.grant-record { border-top: 1px solid var(--el-border-color); padding: 12px 0; line-height: 1.65; }
.grant-record strong { color: var(--el-text-color-primary); font-size: 15px; }
.grant-record.unresolved { padding-inline: 12px; background: #fff9ec; border-color: #efd099; }
.history-result { padding: 10px; margin-bottom: 12px; background: var(--el-fill-color-light); }
.history-empty { padding-block: 24px; margin-bottom: 12px; text-align: center; color: var(--el-text-color-primary);
  background: var(--el-fill-color-lighter); border-radius: var(--el-border-radius-base); }
.grant-record > .actions { justify-content: flex-start; margin-top: 4px; }
.actions p { flex-grow: 1; }
.actions .el-button { margin: 0; min-height: 32px; }
.grant-record time { font-variant-numeric: tabular-nums; }
.actions small { font-size: 13px; color: var(--el-text-color-regular); }
.history-result .el-button, .guide .el-button { min-height: 28px; padding-inline: 5px; }
.history-heading { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; min-width: 0; }
.history-heading h2 { margin: 0 auto 0 0; text-wrap: balance; }
.history-heading .el-button { margin: 0; }
.skip-records:not(:focus) { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.skip-records:focus-visible { padding: 6px; margin: 4px; color: var(--el-color-primary); }
.history-rows:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
.skip-records:focus-visible, .grant-clue summary:focus-visible,
:global(.grant-history .el-button:focus-visible) { outline: 2px solid var(--el-color-primary); outline-offset: 2px; }
.grant-record time, .guide { color: var(--el-text-color-regular); font-size: 13px; }
.guide { margin: 0 0 8px; line-height: 1.7; }
.guide > div { margin-block: 4px; }
/* 重查会先清空旧记录和统计。让结果区承接高度变化，避免居中弹窗跟着内容收缩。 */
.history-empty[data-loading]::before { content: attr(data-loading); }
:global(.el-dialog.grant-history) {
  display: flex; flex-direction: column; height: min(66dvh + 148px, 100dvh - 24px);
}
@media (max-width: 810px) {
  :global(.el-dialog.grant-history) { height: calc(100dvh - 24px); }
}
:global(.grant-history .el-dialog__body) { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; overflow-wrap: anywhere; }
:global(.grant-history .el-dialog__footer) { border-top: 1px solid var(--el-border-color); justify-content: flex-end; }
:global(.grant-history .el-dialog__footer .el-button) { margin: 0; }
:global(.grant-history .el-dialog__footer > .el-button:last-child) { align-self: flex-end; }
:global(.grant-history button) { touch-action: manipulation; -webkit-tap-highlight-color: rgb(31 98 181 / 16%); }
.count span:last-child { display: none; }
@media (max-width: 940px) {
  .count span:last-child { display: inline; }
  .count span:first-child { position: absolute; clip-path: inset(50%); width: 1px; overflow: hidden; }
}
@media (max-width: 640px) {
  .label { display: none; }
  .grant-summary > .el-button { min-height: 44px; padding-inline: 6px; min-width: 44px; }
  .grant-summary strong { margin-left: 0; }
  .history-heading .el-button, .grant-record .el-button, .grant-clue .el-button,
  .guide .el-button, .grant-clue summary, .grant-feedback .el-button,
  .history-result .el-button { min-height: 44px; min-width: 44px; }
  .history-heading .el-button { padding-inline: 8px; }
  .grant-clue summary { line-height: 44px; }
  :global(.grant-history .el-dialog__footer .el-button) { min-height: 44px; padding-inline: 8px; }
}
@media (max-width: 410px) {
  .history-heading { gap: 5px; }
  .history-heading h2 { font-size: 16px; }
  :global(.grant-history .el-dialog__footer .el-button) { min-width: 44px; padding-inline: 6px; }
}
@media (max-height: 400px) {
  :global(.el-dialog.grant-history) { overflow: auto; overscroll-behavior: contain; }
  :global(.grant-history .el-dialog__body) { flex: none; min-height: 120px; max-height: none; overflow: visible; }
}
</style>
