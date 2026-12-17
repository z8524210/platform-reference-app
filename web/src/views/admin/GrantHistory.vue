<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useGrantDesk, describe, outcome, verbs, type Item } from "../../store/grantDesk";
import { useConfirmation } from "./useAdministration";
import { targetFrom } from "../../api/grantProtocol";

const desk = useGrantDesk();
const { capable, history, checking, pending, page, visible, loading, notice, error, generation } = desk;
const relevant = computed(() => Array.from(pending.value.values()));
const rows = computed<Item[]>(() => [
  ...relevant.value.filter(item => page.value === 1 || history.value.some(row => item.row?.operationId === row.operationId)),
  ...history.value.filter(row => row.state === "CLOSED").map(row => ({ row, target: targetFrom(row) }))
]);
const stopping = ref(false);
const confirm = useConfirmation(() => visible.value && capable.value);
watch(visible, open => { if (open) void desk.load(); });
function time(iso: string) {
  return new Date(iso).toLocaleString("zh-CN", { hour12: false });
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
    <div role="status">
      <strong v-if="pending.size">{{ pending.size }} 项办理待核对</strong>
      <span v-if="error">{{ error }}</span>
      <span v-else-if="notice">{{ notice }}</span>
      <span v-else-if="pending.size">{{ relevant[0]?.hint || '请查看本人办理记录，勿重复提交。' }}</span>
      <span v-else-if="loading">正在核对本人办理记录…</span>
    </div>
    <el-button type="primary" plain @click="visible = true">我的授权办理</el-button>
  </section>
  <el-dialog v-if="capable" v-model="visible" append-to-body destroy-on-close title="我的授权办理"
    class="admin-dialog grant-history" width="670px" align-center :close-on-click-modal="false">
    <p class="guide">优先显示待核对的申请。办理结果仅说明当次提交，当前配置和实际权限请分别核实。</p>
    <p v-if="error || notice" role="status">{{ error || notice }}</p>
    <p v-if="!loading && !error && !rows.length">本页没有可查看的办理记录。</p>
    <article v-for="item in rows" :key="item.row?.operationId ?? item.target.resource" class="grant-record">
      <div><strong>{{ verbs[item.target.action] }}</strong>
        <span>{{ item.row ? time(item.row.createdAt) : '正在核对登记' }}</span></div>
      <p>{{ describe(item.target) }}</p>
      <p role="status">{{ item.sending ? '正在办理，请勿重复提交' : item.hint || (item.row && outcome(item.row)) }}</p>
      <div class="actions">
        <el-button type="primary" plain :loading="checking.has(item.target.resource)"
          :disabled="item.sending || stopping" @click="desk.verify(item)">核对本次提交</el-button>
        <el-button v-if="item.row && item.row.state !== 'CLOSED'" type="danger" plain
          :disabled="item.sending || stopping || checking.has(item.target.resource)"
          @click="stop(item)">停止尚未执行的申请</el-button>
      </div>
    </article>
    <p class="guide"><strong>联系值守</strong>　无法查证或失去资格时请暂停办理。向值守人员说明业务、时间、已知结果和待核事项，不要转发凭据。资格恢复后由本人重新核对。</p>
    <template #footer>
      <el-button :disabled="page === 1 || loading" @click="desk.load(page - 1)">上一页</el-button>
      <span>第 {{ page }} 页</span>
      <el-button :disabled="loading || page >= 99999999" @click="desk.load(page + 1)">下一页</el-button>
      <el-button :loading="loading" @click="desk.load()">重新核对</el-button>
      <el-button type="primary" @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.grant-summary, .grant-record > div { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
.grant-summary { margin: 12px 24px -10px; font-size: 14px; line-height: 1.6; }
.grant-summary strong { color: var(--el-color-warning-dark-2); margin-right: 12px; }
.grant-record { border-top: 1px solid var(--el-border-color); padding: 14px 0; line-height: 1.65; }
.grant-record > .actions { justify-content: flex-start; margin-top: 8px; }
.actions .el-button { margin: 0; }
.grant-record span, .guide { color: var(--el-text-color-regular); font-size: 13px; }
.guide { margin: 0 0 12px; line-height: 1.7; }
:global(.grant-history .el-dialog__body) { max-height: 60dvh; overflow: auto; overflow-wrap: anywhere; }
:global(.grant-history .el-dialog__footer) { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
:global(.grant-history .el-dialog__footer .el-button) { margin: 0; }
@media (max-width: 760px) { .grant-summary { margin-inline: 16px; } }
</style>
