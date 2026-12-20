<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { Tickets } from "@element-plus/icons-vue";
import { useGrantDesk, describe, formatGrantTime, outcome, verbs, type Item } from "../../store/grantDesk";
import { useConfirmation } from "./useAdministration";
import { targetFrom } from "../../api/grantProtocol";

const desk = useGrantDesk();
const { capable, history, labels, currentUsers, checking, pending, unlisted, page, pageCount, total, needsHome, hasNext,
  visible, requestedPage, loading, accessChanged, notice, confirmed, rowNote, error, generation } = desk;
const guide = ref<HTMLElement>();
const status = ref<HTMLElement>();
const destination = ref<HTMLInputElement>();
const invalidPage = ref(false);
const relevant = computed(() => Array.from(pending.value.values()));
const hint = computed(() => relevant.value.find(item => item.hint)?.hint);
const rows = computed<Item[]>(() => history.value.map(row =>
  pending.value.get(row.operationId) ?? { row, target: targetFrom(row) }));
const checkingThis = (item: Item) =>
  checking.value.get(item.target.resource) === (item.row?.operationId ?? item.target.resource);
const busy = (item: Item) => desk.sending(item.target.resource) || checking.value.has(item.target.resource);
const stopping = ref(false);
const navigating = computed(() => loading.value || stopping.value);
const confirm = useConfirmation(() => visible.value && capable.value);
watch(visible, open => {
  if (open && requestedPage.value !== 1) void desk.load();
});
watch([visible, page], () => {
  invalidPage.value = false;
  if (destination.value) destination.value.value = "";
});

function showStart() {
  const body = guide.value?.closest(".el-dialog__body");
  if (body) body.scrollTop = 0;
}
watch(page, showStart, { flush: "post" });

async function navigate(number: number) {
  if (navigating.value || !visible.value) return;
  const current = generation.value;
  const trigger = document.activeElement;
  const summary = status.value;
  await desk.load(number);
  await nextTick();
  if (current !== generation.value || !visible.value || loading.value || summary !== status.value) return;
  if (document.activeElement === trigger || document.activeElement === document.body) {
    showStart();
    summary?.focus();
  }
}

function revisit() {
  const input = destination.value;
  if (!input || navigating.value || needsHome.value) return;
  const number = Number(input.value);
  if (!/^[1-9]\d*$/.test(input.value) || !Number.isSafeInteger(number) || number >= page.value) {
    invalidPage.value = true;
    input.focus();
    return;
  }
  void navigate(number);
}

function objects(item: Item) {
  const { subjectId, roleId, permissionId } = item.target.target;
  const saved = item.row && labels.value.get(item.row.operationId);
  const lines = [];
  if (subjectId) {
    const user = currentUsers.value.get(subjectId);
    lines.push({ kind: "员工", id: "账户 ID " + subjectId, name: user?.nickname, code: user?.username });
  }
  if (roleId) lines.push({ kind: "角色", id: "角色 ID " + roleId, name: saved?.roleName, code: saved?.roleCode });
  if (permissionId) lines.push({ kind: "权限", id: "权限 ID " + permissionId,
    name: saved?.permissionName, code: saved?.permissionCode });
  return lines;
}

async function verify(item: Item, event: MouseEvent) {
  const trigger = event.currentTarget;
  if (event.detail !== 0 || !(trigger instanceof HTMLButtonElement) || trigger !== document.activeElement) {
    return desk.verify(item);
  }
  // Element Plus 加载时会禁用原生按钮。只在焦点因此丢失且用户没有另选位置时恢复。
  const records = history.value;
  const panel = guide.value;
  const intent = new AbortController();
  const moved = () => intent.abort();
  for (const type of ["focusin", "pointerdown", "keydown"]) {
    document.addEventListener(type, moved, { capture: true, signal: intent.signal });
  }
  try {
    await desk.verify(item);
    await nextTick();
    if (!intent.signal.aborted && visible.value && !loading.value && guide.value === panel &&
        history.value === records && trigger.isConnected && !trigger.disabled && document.activeElement === document.body) {
      trigger.focus({ preventScroll: true });
    }
  } finally {
    intent.abort();
  }
}

async function stop(item: Item) {
  if (!item.row || stopping.value) return;
  const current = generation.value;
  const valid = () => visible.value && generation.value === current && desk.allowed(item.target);
  stopping.value = true;
  try {
    await confirm(verbs[item.target.action] + " · " + describe(item.target) + "。已提交的变更不会撤销。停止后如需办理，请重新核对并确认。",
      "停止尚未执行的申请", "确认停止", "继续保留");
    if (valid()) await desk.stop(item, { current: valid, denied: desk.denied });
  } catch {
    // 用户取消明确停止时保留原办理。
  } finally {
    stopping.value = false;
  }
}
</script>

<template>
  <section v-if="capable" class="grant-summary" aria-label="授权办理状态">
    <el-button :icon="Tickets" text aria-label="我的授权办理" title="我的授权办理" @click="visible = true">
      <span class="label">我的授权办理</span>
      <span :aria-live="visible ? 'off' : 'polite'" aria-atomic="true">
        <strong v-if="pending.size" class="count">{{ pending.size }}<span> 项办理待核对</span></strong>
        <span v-else-if="loading" class="sr-only">正在核对本人办理记录…</span>
        <strong v-else-if="error">!</strong>
      </span>
    </el-button>
    <div v-if="accessChanged" class="grant-feedback" role="status">
      当前权限已变化，已关闭办理记录。未确认的结果请按原申请核对，勿重复提交。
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
      <el-button v-else link type="primary" @click="visible = true">查看办理</el-button>
    </div>
  </section>
  <el-dialog v-if="capable" v-model="visible" append-to-body destroy-on-close title="我的授权办理"
    class="admin-dialog grant-history" width="670px" align-center :close-on-click-modal="false">
    <template #header="{ titleId, titleClass }">
      <div class="history-heading">
        <h2 :id="titleId" :class="titleClass">我的授权办理</h2>
        <el-button :disabled="navigating || needsHome" @click="navigate(page)">刷新列表</el-button>
      </div>
    </template>
    <button type="button" class="skip-records" @click="status?.focus()">前往分页</button>
    <p ref="guide" class="guide">待核申请优先，请勿重复提交。员工显示本次可读的目录资料，未取得时仅列账户 ID。角色和权限名称及编码以登记时为准。时间按部署地显示。回执仅说明当次结果，请另核当前配置和员工实际权限。</p>
    <p v-for="[id, text] in confirmed" :key="id" role="status" class="history-result">
      {{ text }}
      <el-button link type="primary" @click="confirmed.delete(id)">知道了</el-button>
    </p>
    <p v-if="notice" role="status" class="history-result">{{ notice }}</p>
    <p v-if="error" role="status" class="history-result">{{ error }}</p>
    <aside v-if="!loading && unlisted.length" class="grant-clue" aria-label="本窗口待核线索">
      <p>以下线索未在本页显示。请按原申请核对，勿重复提交。</p>
      <div v-for="(item, index) in unlisted" :key="item.row?.operationId ?? item.target.resource">
        <span :id="'g-clue-' + index">{{ verbs[item.target.action] }}
          <time v-if="item.row" :datetime="item.row.createdAt">{{ formatGrantTime(item.row.createdAt) }}</time>
          {{ item.sending ? '正在办理' : item.hint || '待核对' }}</span>
        <el-button type="primary" plain :aria-describedby="'g-clue-' + index"
          :loading="checkingThis(item)" :disabled="stopping || busy(item)"
          @click="verify(item, $event)">核对本次提交</el-button>
      </div>
    </aside>
    <p v-if="pageCount === 0" class="history-empty">本页没有可查看的办理记录。</p>
    <article v-for="(item, index) in rows" :key="item.row?.operationId ?? item.target.resource" class="grant-record" :class="{ unresolved: item.row?.state !== 'CLOSED' }">
      <header :id="'g-row-' + index">
        <div><strong>{{ verbs[item.target.action] }}</strong>
          <time v-if="item.row" :datetime="item.row.createdAt">登记于 {{ formatGrantTime(item.row.createdAt) }}</time>
        </div>
        <dl class="history-objects">
          <div v-for="entry in objects(item)" :key="entry.kind">
            <dt>{{ entry.kind }}</dt>
            <dd>
              <span v-if="entry.code" class="history-name" translate="no">
                <template v-if="entry.name?.trim() && entry.name !== entry.code"><bdi>{{ entry.name }}</bdi>（<bdi>{{ entry.code }}</bdi>）</template>
                <bdi v-else>{{ entry.code }}</bdi>
              </span>
              <span v-else-if="entry.kind !== '员工'">{{ entry.code === null ? '历史名称未留存' : '暂未取得历史名称' }}</span>
              <span class="history-ids" translate="no">{{ entry.id }}</span>
            </dd>
          </div>
        </dl>
      </header>
      <div class="actions">
        <p :role="item.row?.state !== 'CLOSED' ? 'status' : undefined">{{ item.sending ? '正在办理，请勿重复提交' : item.hint || (item.row && outcome(item.row)) }}</p>
        <el-button v-if="item.row?.state === 'CLOSED'" link type="primary"
          :aria-describedby="'g-row-' + index" :loading="checkingThis(item)"
          :disabled="stopping || loading || busy(item)" @click="verify(item, $event)">复查回执</el-button>
        <el-button v-else type="primary" plain :aria-describedby="'g-row-' + index" :loading="checkingThis(item)"
          :disabled="stopping || loading || busy(item)" @click="verify(item, $event)">核对本次提交</el-button>
        <el-button v-if="item.row && item.row.state !== 'CLOSED'" type="danger" plain :aria-describedby="'g-row-' + index"
          :disabled="stopping || loading || busy(item)"
          @click="stop(item)">停止尚未执行的申请</el-button>
      </div>
      <p role="status" aria-atomic="true">{{ rowNote && item.row?.operationId === rowNote.id ? rowNote.text : '' }}</p>
    </article>
    <p class="guide"><strong>联系值守</strong>　无法查证或失去资格时请暂停办理。向值守人员说明业务、时间、已知结果和待核事项，不要转发凭据。资格恢复后由本人重新核对。</p>
    <template #footer>
      <div ref="status" class="page-status" role="status" aria-atomic="true" tabindex="-1">
        <span v-if="loading">正在核对本人办理记录… 第 {{ requestedPage }} 页</span>
        <template v-else>
          <strong v-if="pageCount !== undefined || rows.length">第 {{ page }} 页</strong>
          <template v-if="pageCount !== undefined">
            <span>本页 {{ pageCount }} 条</span>
            <span>{{ hasNext ? '还有下一页' : '已到末页' }}</span>
            <span v-if="total !== undefined">本次可见共 {{ total }} 条</span>
          </template>
          <span v-else-if="needsHome">{{ error ? '读取失败，请重试返回首页' : '请返回首页重新核对' }}</span>
          <span v-else-if="error">{{ rows.length ? '读取失败，保留上次记录' : '读取失败，请刷新列表' }}</span>
          <span v-else>记录已更新，请刷新列表核对</span>
        </template>
      </div>
      <nav aria-label="办理记录分页" class="page-actions">
        <el-button :disabled="page === 1 || navigating" @click="navigate(1)">返回首页</el-button>
        <el-button :disabled="page === 1 || navigating || needsHome" @click="navigate(page - 1)">上一页</el-button>
        <el-button :disabled="!hasNext || navigating" @click="navigate(page + 1)">下一页</el-button>
      </nav>
      <form v-if="page >= 4 && !needsHome" class="revisit" @submit.prevent="revisit">
        <label>已访问页 1–{{ page - 1 }}
          <input ref="destination" name="visited-page" type="text" inputmode="numeric" autocomplete="off"
            :disabled="navigating" :aria-invalid="invalidPage" :aria-describedby="invalidPage ? 'visited-error' : undefined"
            @input="invalidPage = false" />
        </label>
        <el-button native-type="submit" :disabled="navigating" aria-label="返回该页">返回<span class="label">该页</span></el-button>
        <span v-if="invalidPage" id="visited-error" role="alert">请输入 1 到 {{ page - 1 }} 之间的整数页码。</span>
      </form>
      <el-button type="primary" @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.grant-summary { display: contents; }
.grant-summary > .el-button { gap: 0; margin: 0; padding-inline: 8px; }
.grant-summary strong { display: inline-block; margin-left: 7px; padding: 4px 7px; background: #fff0d7;
  color: #874002; font-size: 13px; font-weight: 600; border-radius: 5px; }
.grant-feedback { flex: 0 0 100%; order: 1; background: var(--el-fill-color-light); color: var(--el-text-color-regular);
  font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; padding: 5px 10px; }
.grant-feedback .el-button { margin-left: 6px; }
.grant-clue { padding: 10px 12px; background: #fff9ec; line-height: 1.65; }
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
.history-objects { display: grid; gap: 2px; margin-block: 4px; }
.history-objects > div { display: grid; grid-template-columns: 2em minmax(0, 1fr); gap: 10px; }
.history-objects dd { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 12px; }
.history-name { min-width: 0; color: var(--el-text-color-primary); }
.grant-record time, .history-ids { font-variant-numeric: tabular-nums; }
.history-heading, .page-actions, .revisit, .revisit label, .page-status {
  display: flex; gap: 8px; flex-wrap: wrap; align-items: center; min-width: 0;
}
.history-heading { justify-content: space-between; }
.history-heading h2 { margin: 0; text-wrap: balance; }
.skip-records:not(:focus) { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.skip-records:focus-visible { padding: 6px; margin: 4px; color: var(--el-color-primary); }
.page-status { width: 100%; justify-content: center; color: var(--el-text-color-regular); font-size: 14px;
  font-variant-numeric: tabular-nums; line-height: 1.5; }
.page-status strong { color: var(--el-text-color-primary); }
.page-status span + span { border-inline-start: 1px solid var(--el-border-color); padding-inline-start: 8px; }
.page-actions, .revisit { justify-content: center; }
.revisit { font-size: 14px; color: var(--el-text-color-regular); }
.revisit label { gap: 6px; justify-content: center; }
.revisit input { border: 1px solid var(--el-border-color); color: var(--el-text-color-primary);
  background: var(--el-bg-color); border-radius: var(--el-border-radius-base); padding-inline: 4px;
  width: 4.5em; height: var(--el-component-size); text-align: center; font-variant-numeric: tabular-nums; }
.revisit input:hover { border-color: var(--el-color-primary); }
.revisit input[aria-invalid=true] { border-color: var(--el-color-danger); }
.revisit [role=alert] { color: var(--el-color-danger-dark-2); flex-basis: 100%; text-align: center; }
.page-status:focus-visible, .revisit input:focus-visible, .skip-records:focus-visible,
:global(.grant-history .el-button:focus-visible) { outline: 2px solid var(--el-color-primary); outline-offset: 2px; }
.grant-record time, .history-ids, .guide { color: var(--el-text-color-regular); font-size: 13px; }
.guide { margin: 0 0 12px; line-height: 1.7; }
:global(.el-dialog.grant-history) { display: flex; flex-direction: column; max-height: calc(100dvh - 24px); }
:global(.grant-history .el-dialog__body) { min-height: 0; max-height: 60dvh; overflow: auto; overscroll-behavior: contain; overflow-wrap: anywhere; }
:global(.grant-history .el-dialog__footer) { border-top: 1px solid var(--el-border-color); justify-content: space-between; }
:global(.grant-history .el-dialog__footer .el-button) { margin: 0; }
:global(.grant-history button) { touch-action: manipulation; }
@media (max-width: 940px) {
  .count span { position: absolute; clip-path: inset(50%); width: 1px; overflow: hidden; }
}
@media (max-width: 640px) {
  .label { display: none; }
  .grant-summary > .el-button { min-height: 44px; padding-inline: 6px; min-width: 44px; }
  .grant-summary strong { margin-left: 0; }
  .history-heading .el-button, .grant-record .el-button, .grant-clue .el-button, .revisit input { min-height: 44px; }
  .page-actions { flex: 1 1 auto; }
  .page-actions:has(+ .revisit) { flex-basis: 100%; }
  .revisit { flex: 1 1 0; }
  .revisit input { font-size: 16px; width: 3.5em; }
  :global(.grant-history .el-dialog__footer .el-button) { min-height: 44px; padding-inline: 8px; }
}
@media (max-width: 410px) {
  .page-status { font-size: 13px; gap: 6px; }
  .page-status span + span { padding-inline-start: 5px; }
}
@media (max-height: 400px) {
  :global(.el-dialog.grant-history) { overflow: auto; overscroll-behavior: contain; }
  :global(.grant-history .el-dialog__body) { min-height: 120px; }
}
</style>
