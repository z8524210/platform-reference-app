<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Tickets } from "@element-plus/icons-vue";
import { useGrantDesk, describe, formatGrantTime, outcome, verbs, type Item } from "../../store/grantDesk";
import { useConfirmation } from "./useAdministration";
import { targetFrom } from "../../api/grantProtocol";

const desk = useGrantDesk();
const { capable, history, labels, checking, pending, unlisted, page, hasNext, visible, loading, notice, confirmed, rowNote, error, generation } = desk;
const guide = ref<HTMLElement>();
const relevant = computed(() => Array.from(pending.value.values()));
const hint = computed(() => relevant.value.find(item => item.hint)?.hint);
const rows = computed<Item[]>(() => history.value.map(row =>
  pending.value.get(row.operationId) ?? { row, target: targetFrom(row) }));
const checkingThis = (item: Item) =>
  checking.value.get(item.target.resource) === (item.row?.operationId ?? item.target.resource);
const busy = (item: Item) => desk.sending(item.target.resource) || checking.value.has(item.target.resource);
const stopping = ref(false);
const confirm = useConfirmation(() => visible.value && capable.value);
watch(visible, open => {
  if (open) void desk.load();
});
watch(page, () => {
  const body = guide.value?.closest(".el-dialog__body");
  if (body) body.scrollTop = 0;
}, { flush: "post" });

function names(item: Item) {
  const saved = item.row && labels.value.get(item.row.operationId);
  if (!saved) return "";
  const pair = (kind: string, name: string | null, code: string | null) =>
    name && code ? kind + " " + (!name.trim() || name === code ? code : name + "（" + code + "）") : "";
  return [pair("角色", saved.roleName, saved.roleCode), pair("权限", saved.permissionName, saved.permissionCode)]
    .filter(Boolean).join(" · ") || "历史名称未留存";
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
      <span aria-live="polite" aria-atomic="true">
        <strong v-if="pending.size" class="count">{{ pending.size }}<span> 项办理待核对</span></strong>
        <span v-else-if="loading" class="sr-only">正在核对本人办理记录</span>
        <strong v-else-if="error">!</strong>
      </span>
    </el-button>
    <div v-if="!visible && confirmed" class="grant-feedback" role="status">
      {{ confirmed.text }}
      <el-button link type="primary" @click="confirmed = undefined">知道了</el-button>
    </div>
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
    <p ref="guide" class="guide">待核对的申请优先显示，请勿重复提交。名称和编码以登记时为准。时间按部署地显示。办理结果仅说明当次操作，请分别核实当前配置和员工实际权限。</p>
    <p v-if="confirmed" role="status" class="history-result">
      {{ confirmed.text }}
      <el-button link type="primary" @click="confirmed = undefined">知道了</el-button>
    </p>
    <p v-if="notice" role="status" class="history-result">{{ notice }}</p>
    <p v-if="error" role="status" class="history-result">{{ error }}</p>
    <p v-if="loading" role="status">正在核对本人办理记录…</p>
    <aside v-if="!loading && unlisted.length" class="grant-clue" aria-label="本窗口待核线索">
      <p>以下线索未在本页显示。请按原申请核对，勿重复提交。</p>
      <div v-for="(item, index) in unlisted" :key="item.row?.operationId ?? item.target.resource">
        <span :id="'g-clue-' + index">{{ verbs[item.target.action] }}
          <time v-if="item.row" :datetime="item.row.createdAt">{{ formatGrantTime(item.row.createdAt) }}</time>
          {{ item.sending ? '正在办理' : item.hint || '待核对' }}</span>
        <el-button type="primary" plain :aria-describedby="'g-clue-' + index"
          :loading="checkingThis(item)" :disabled="stopping || busy(item)"
          @click="desk.verify(item)">核对本次提交</el-button>
      </div>
    </aside>
    <p v-if="!loading && !error && !rows.length && !unlisted.length" role="status">本页没有可查看的办理记录。</p>
    <article v-for="(item, index) in rows" :key="item.row?.operationId ?? item.target.resource" class="grant-record" :class="{ unresolved: item.row?.state !== 'CLOSED' }">
      <header :id="'g-row-' + index">
        <div><strong>{{ verbs[item.target.action] }}</strong>
          <time v-if="item.row" :datetime="item.row.createdAt">登记于 {{ formatGrantTime(item.row.createdAt) }}</time>
        </div>
        <p v-if="names(item)" class="history-names" translate="no"><bdi>{{ names(item) }}</bdi></p>
        <p class="history-ids" translate="no">{{ describe(item.target) }}</p>
      </header>
      <p :role="item.row?.state !== 'CLOSED' ? 'status' : undefined">{{ item.sending ? '正在办理，请勿重复提交' : item.hint || (item.row && outcome(item.row)) }}</p>
      <div class="actions">
        <el-button v-if="item.row?.state === 'CLOSED'" link type="primary"
          :aria-describedby="'g-row-' + index" :loading="checkingThis(item)"
          :disabled="stopping || loading || busy(item)" @click="desk.verify(item)">复查回执</el-button>
        <el-button v-else type="primary" plain :aria-describedby="'g-row-' + index" :loading="checkingThis(item)"
          :disabled="stopping || loading || busy(item)" @click="desk.verify(item)">核对本次提交</el-button>
        <el-button v-if="item.row && item.row.state !== 'CLOSED'" type="danger" plain :aria-describedby="'g-row-' + index"
          :disabled="stopping || loading || busy(item)"
          @click="stop(item)">停止尚未执行的申请</el-button>
        <span role="status" aria-atomic="true">{{ rowNote && item.row?.operationId === rowNote.id ? rowNote.text : '' }}</span>
      </div>
    </article>
    <p class="guide"><strong>联系值守</strong>　无法查证或失去资格时请暂停办理。向值守人员说明业务、时间、已知结果和待核事项，不要转发凭据。资格恢复后由本人重新核对。</p>
    <template #footer>
      <el-button :disabled="page === 1 || loading || stopping" @click="desk.load(page - 1)">上一页</el-button>
      <span role="status" aria-atomic="true">第 {{ page }} 页</span>
      <el-button :disabled="loading || !hasNext || stopping" @click="desk.load(page + 1)">下一页</el-button>
      <el-button :loading="loading" :disabled="stopping" @click="desk.load(page)">刷新列表</el-button>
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
.grant-record { border-top: 1px solid var(--el-border-color); padding: 14px 0; line-height: 1.65; }
.grant-record.unresolved { padding-inline: 12px; background: #fff9ec; border-color: #efd099; }
.history-result { padding: 10px; margin-bottom: 12px; background: var(--el-fill-color-light); }
.grant-record > .actions { justify-content: flex-start; margin-top: 8px; }
.actions .el-button { margin: 0; }
.grant-record time, .history-ids { font-variant-numeric: tabular-nums; }
.grant-record .el-button:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: 2px; }
.history-names { margin-top: 4px; color: var(--el-text-color-primary); }
.grant-record span, .grant-record time, .history-ids, .guide { color: var(--el-text-color-regular); font-size: 13px; }
.guide { margin: 0 0 12px; line-height: 1.7; }
:global(.grant-history .el-dialog__body) { max-height: min(60dvh, calc(100dvh - 204px)); overflow: auto; overscroll-behavior: contain; overflow-wrap: anywhere; }
:global(.grant-history .el-dialog__footer) { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
:global(.grant-history .el-dialog__footer .el-button) { margin: 0; }
@media (max-width: 940px) {
  .count span { position: absolute; clip-path: inset(50%); width: 1px; overflow: hidden; }
}
@media (max-width: 640px) {
  .label { display: none; }
  .grant-summary > .el-button { min-height: 44px; padding-inline: 6px; min-width: 44px; }
  .grant-summary strong { margin-left: 0; }
  .grant-record .el-button, .grant-clue .el-button { min-height: 44px; }
  :global(.grant-history .el-dialog__footer .el-button) { min-height: 44px; }
}
</style>
