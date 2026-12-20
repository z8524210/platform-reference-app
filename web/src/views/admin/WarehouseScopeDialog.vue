<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { ElCheckbox } from "element-plus";
import { AuthError } from "../../api/auth";
import { malformed } from "../../api/administration";
import {
  creationMessage, creationRule, rangeLabel, sameRanges, scopeChange, verifiedImpact, verifiedScope,
  type ScopeImpact, type WarehouseScope
} from "../../api/warehouseScope";
import type { AccountSummary } from "../../api/userDirectory";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";
import { feedback } from "./useAdministration";
import WarehouseRangeEditor from "./WarehouseRangeEditor.vue";
import WarehouseRangeChange from "./WarehouseRangeChange.vue";
import { refreshNames, withinRange } from "./warehouseRangeRules";

const props = defineProps<{ target: AccountSummary; guard: OperationGuard }>();
const emit = defineEmits<{ close: []; submitting: []; uncertain: []; saved: [step: string]; invalid: [reason: string] }>();
const auth = useAuthStore();
const path = "/admin/users/" + props.target.id + "/warehouse-scope";
const lifetime = new AbortController();
const initial = shallowRef<WarehouseScope>();
const draft = ref<WarehouseScope>();
const review = shallowRef<{ change: WarehouseScope; impact: ScopeImpact }>();
const pending = ref<"conflict" | "uncertain">();
const latest = shallowRef<WarehouseScope>();
const busy = ref(false);
const error = ref("");
const confirmed = ref(false);
const result = ref("");
const unchanged = "当前配置未发生变化";
const editing = computed(() => !result.value && !pending.value && !review.value);
const restricted = computed(() => props.target.status === "DISABLED");
const noScope = computed(() => restricted.value && editing.value && initial.value?.read.mode === "NONE" &&
  draft.value?.read.mode === "NONE");
const body = ref<HTMLElement>();
const employee = computed(() => props.target.nickname || props.target.username);
const creation = computed(() => review.value && creationMessage(review.value.impact, employee.value));
// 小屏上从长名单进入核对时，须让经办人先看到资格变化。保留原编辑器和筛选条件。
watch([review, pending, result], () => {
  if (body.value) body.value.scrollTop = 0;
}, { flush: "post" });
const selectionHint = computed(() => {
  const data = draft.value;
  if (!data) return "";
  if (data.read.mode === "SPECIFIED" && !data.read.warehouseIds.length) return "请选择至少一个仓库作为查看范围。";
  if (data.write.mode === "SPECIFIED" && !data.write.warehouseIds.length) return "请在「维护」列选择至少一个仓库。";
  return "";
});
const validation = computed(() => {
  const data = draft.value;
  if (!data || !initial.value) return "";
  if (restricted.value) {
    for (const key of ["read", "write"] as const) {
      if (!withinRange(initial.value[key], data[key])) return "账户已停用，只能缩小或撤销范围。请移除超出当前授权的仓库。";
    }
  }
  return "";
});
// 与本次读取的两套范围比较。指定名单的顺序无关，指定所有现有仓也不等于全部仓库。
const unmodified = computed(() => !!initial.value && !!draft.value && !selectionHint.value &&
  sameRanges(initial.value, draft.value));
const canPreview = computed(() => editing.value && !busy.value && !!initial.value && !!draft.value &&
  !validation.value && !selectionHint.value && !unmodified.value);
const matches = computed(() => latest.value && draft.value && sameRanges(latest.value, draft.value));
const compare = computed(() => review.value?.change ?? (pending.value ? draft.value : undefined));

function edit(current: WarehouseScope, keepDraft = false) {
  initial.value = current;
  if (keepDraft && draft.value) {
    draft.value.version = current.version;
    draft.value.warehouses = refreshNames(draft.value.warehouses, current.warehouses);
  } else draft.value = { ...scopeChange(current), warehouses: [...current.warehouses] };
  pending.value = undefined;
  latest.value = undefined;
  review.value = undefined;
  confirmed.value = false;
  error.value = "";
  result.value = "";
}

async function restore() {
  if (!editing.value || busy.value || !initial.value || unmodified.value) return;
  edit(initial.value);
  await nextTick();
  body.value?.querySelector<HTMLInputElement>(".modes input:checked:enabled")?.focus();
}

async function readScope() {
  if (busy.value || (editing.value && initial.value)) return;
  busy.value = true;
  error.value = "";
  try {
    const data = verifiedScope(await auth.requests.read(path, lifetime.signal, false, props.guard), props.target.id);
    if (lifetime.signal.aborted) return;
    // 重读只能证明当前事实。保留旧草稿，由经办人决定是否按新版本重新核对。
    if (pending.value || result.value) latest.value = data;
    else edit(data);
  } catch (cause) {
    error.value = (result.value ? "最新资料暂未加载。" : "暂时无法核实授权情况。") + feedback(cause);
  } finally {
    busy.value = false;
  }
}

function back() {
  review.value = undefined;
  confirmed.value = false;
  error.value = "";
}

function conflict(cause: unknown) {
  if (!(cause instanceof AuthError) || cause.stage !== "rejected" || cause.status !== 409) return false;
  // 范围重读不含账户状态，不能用它恢复已停用目标的扩权表单。
  if (cause.code === "REFERENCE_POLICY_CONFLICT" && cause.message === "账户已停用，只能缩小或撤销仓库范围。") {
    if (props.guard.current()) emit("invalid", cause.message + "请先重新核对账户状态。");
  } else pending.value = "conflict";
  return true;
}

async function preview() {
  if (!canPreview.value || !draft.value) return;
  busy.value = true;
  error.value = "";
  confirmed.value = false;
  try {
    const change = scopeChange(draft.value);
    const response = await auth.requests.write("post", path + "/impact", change, props.guard);
    const impact = verifiedImpact(response, props.target.id, change);
    if (!props.guard.current() || change.version !== draft.value.version || !sameRanges(change, draft.value)) throw malformed();
    if (!impact.changed) result.value = unchanged;
    else review.value = { change: { ...change, warehouses: [...draft.value.warehouses] }, impact };
  } catch (cause) {
    if (!conflict(cause)) error.value = "预览未完成，尚未保存。" + (cause instanceof AuthError && cause.stage !== "unknown"
      ? feedback(cause) : "请稍后重新核对。");
  } finally {
    busy.value = false;
  }
}

async function submit() {
  const snapshot = review.value;
  if (busy.value || !snapshot || (snapshot.impact.requiresCheck && !confirmed.value)) return;
  busy.value = true;
  try {
    if (!draft.value || validation.value || draft.value.version !== snapshot.change.version || !sameRanges(snapshot.change, draft.value)) {
      back();
      error.value = "范围已变化，请重新预览。";
      return;
    }
    emit("submitting");
    const changed = await auth.requests.write("put", path, {
      ...scopeChange(snapshot.change), fingerprint: snapshot.impact.fingerprint, confirmed: confirmed.value
    }, props.guard);
    if (typeof changed !== "boolean") throw malformed();
    if (changed && props.guard.current()) emit("saved", "仓库授权已保存");
    result.value = changed ? "本次仓库授权已保存" : unchanged;
    back();
  } catch (cause) {
    back();
    if (conflict(cause)) return;
    if (cause instanceof AuthError && (cause.stage === "preflight" || cause.stage === "rejected")) {
      error.value = feedback(cause);
    } else {
      pending.value = "uncertain";
      if (props.guard.current()) emit("uncertain");
      if (cause instanceof AuthError && cause.reference) error.value = "请求编号 " + cause.reference;
    }
  } finally {
    busy.value = false;
  }
}
onMounted(readScope);
onBeforeUnmount(() => lifetime.abort());
</script>

<template>
  <el-dialog :model-value="true" title="仓库授权" :width="result ? '480px' : '855px'" :align-center="!!result" top="4vh" class="admin-dialog scope-dialog"
    :close-on-click-modal="false" :before-close="() => !busy && emit('close')">
    <div ref="body" class="scope">
      <header class="context">
        <p class="account">
          <strong>{{ employee }}</strong>
          <span v-if="employee !== target.username">{{ target.username }}</span>
          <span>账户 ID {{ target.id }}</span>
          <el-tag v-if="restricted" type="warning" size="small">已停用 · 仅可收缩</el-tag>
          <el-button v-if="editing && initial && !unmodified" link type="primary" :disabled="busy"
            @click="restore">恢复原授权</el-button>
        </p>
        <details v-if="editing && initial && !restricted" class="rules">
          <summary>新增仓库需要什么条件？</summary>
          <p>{{ creationRule }}</p>
        </details>
        <p v-if="restricted && editing && initial" class="guide">
          {{ noScope ? "当前未分配仓库范围，停用期间无法新增。" : "查看和维护范围只能分别缩小或撤销，恢复账户前请核对保留范围。" }}
        </p>
      </header>
      <el-alert v-if="result" :title="result" :type="result === unchanged ? 'info' : 'success'" show-icon :closable="false" />
      <el-alert v-if="pending" :title="pending === 'uncertain' ? '暂时无法确认本次保存结果，请先核对当前授权。'
        : '当前授权或相关资格已发生变化，请重新读取并核对。'" type="warning" :closable="false" />
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <p v-if="busy && !initial" role="status">正在读取当前仓库范围…</p>
      <template v-if="initial && draft">
        <WarehouseRangeEditor v-if="!noScope" v-show="editing" :guard="guard" v-model="draft" :initial="initial" :busy="busy" :restricted="restricted" />
        <p v-if="validation && editing" class="warning" role="alert">{{ validation }}</p>
        <p v-else-if="selectionHint && editing" class="guide selection-hint" role="status">{{ selectionHint }}</p>
        <p v-else-if="editing && unmodified && !noScope" class="guide" role="status" id="scope-unchanged">
          范围未变。修改查看或维护范围后可核对变更。
        </p>
        <el-alert v-if="creation?.detail" class="creation-impact" type="warning" show-icon :closable="false" :title="creation.title">
          <p>{{ creation.detail }}</p>
        </el-alert>
        <p v-else-if="creation" class="creation-status">{{ creation.title }}</p>
        <template v-if="compare">
          <p v-if="pending">{{ latest ? "最新授权与原草稿对比" : "原授权与待保存草稿对比" }}</p>
          <div class="changes">
            <WarehouseRangeChange v-for="field in (['read', 'write'] as const)" :key="field" :field="field"
              :before="latest ?? initial" :after="compare" />
            <p class="future"><strong>未来新增仓库</strong>
              <span>查看{{ compare.read.mode === "ALL" ? "自动包含" : "不自动包含" }}，维护{{ compare.write.mode === "ALL" ? "自动包含" : "不自动包含" }}。</span>
            </p>
          </div>
        </template>
        <p v-if="pending && latest" class="summary">
          {{ matches ? "当前配置符合预期。" : "当前配置与草稿不同，请按最新授权重新核对。" }}
          {{ pending === "uncertain" ? "本次提交结果尚未独立确认。" : "" }}
        </p>
        <template v-if="review?.impact.requiresCheck">
          <section class="risk" aria-label="请核实账户安全">
            <strong>请核实账户安全</strong>
            <p v-if="review.impact.sensitive.length">该账户已配置敏感权限。停用的角色或权限恢复后也可能生效。</p>
            <p>系统不会自动改密或撤销会话。掌握原密码或有效会话的人也可能获得新权限。</p>
          </section>
          <el-checkbox v-model="confirmed" :disabled="busy">我已核实账户情况，并了解本次授权风险。</el-checkbox>
        </template>
        <template v-if="result">
          <dl class="admin-details receipt">
            <dt>查看范围</dt><dd>{{ rangeLabel(draft.read) }}</dd>
            <dt>维护范围</dt><dd>{{ rangeLabel(draft.write) }}</dd>
          </dl>
          <details v-if="draft.warehouses.length" :open="draft.warehouses.length <= 3">
            <summary>指定仓库（{{ draft.warehouses.length }}）</summary>
            <div class="tags">
              <el-tag v-for="item in draft.warehouses" :key="item.id">{{ item.name }} · {{ item.code }} · {{ draft.write.warehouseIds.includes(item.id) ? "维护范围内" : "仅查看范围" }}</el-tag>
            </div>
          </details>
          <p v-if="latest">{{ matches ? "当前配置符合预期。" : "当前授权已不同于本次确认的范围，请重新核对。" }}</p>
        </template>
      </template>
    </div>
    <template #footer>
      <el-button v-if="noScope" :disabled="busy" @click="emit('close')">完成</el-button>
      <el-button v-else-if="!result" :disabled="busy" @click="emit('close')">取消</el-button>
      <template v-if="review">
        <el-button :disabled="busy" @click="back">返回修改</el-button>
        <el-button :type="review.impact.requiresCheck ? 'danger' : 'primary'" :disabled="review.impact.requiresCheck && !confirmed"
          :loading="busy" @click="submit">确认保存</el-button>
      </template>
      <template v-else-if="pending || result || !initial">
        <el-button v-if="latest" :disabled="busy" @click="edit(latest)">按当前授权重新办理</el-button>
        <el-button v-if="latest && pending && !matches" type="primary" :disabled="busy" @click="edit(latest, true)">保留草稿重新核对</el-button>
        <el-button v-if="!latest" :loading="busy" @click="readScope">{{ result ? "查看当前授权" : "重新读取当前授权" }}</el-button>
        <el-button v-if="result" type="primary" :disabled="busy" @click="emit('close')">完成</el-button>
      </template>
      <el-button v-else-if="!noScope" type="primary" :disabled="!canPreview" :loading="busy && !unmodified"
        :aria-describedby="unmodified ? 'scope-unchanged' : undefined" @click="preview">核对变更</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.scope { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; font-size: 14px; line-height: 1.6; overflow-wrap: anywhere; max-height: min(76dvh, calc(100dvh - 160px)); overflow-y: auto; overscroll-behavior: contain; }
.context, .account { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; }
.context { background: var(--el-bg-color); justify-content: space-between; border-bottom: 1px solid var(--el-border-color-light); padding-bottom: 10px; }
.account strong { font-size: 16px; }
.account .el-button { min-height: var(--el-component-size); }
.account span, .rules, .guide, .creation-status, .risk p { font-size: 13px; }
.guide { flex-basis: 100%; }
strong, .summary { font-weight: 600; color: var(--el-text-color-primary); }
.rules[open] { flex-basis: 100%; }
.rules p { margin-top: 4px; }
.warning { color: var(--el-color-danger); }
.changes { --scope-columns: 120px minmax(0, 1fr); border-block: 1px solid var(--el-border-color-light); }
.future { display: grid; grid-template-columns: var(--scope-columns); gap: 4px 16px; padding: 10px 0; }
.tags { display: flex; gap: 6px; flex-wrap: wrap; max-height: 120px; overflow-y: auto; margin-top: 6px; }
.tags .el-tag, .scope .el-checkbox { white-space: normal; height: auto; max-width: 100%; line-height: 1.6; }
.scope :deep(.el-checkbox__label) { white-space: normal; line-height: 1.5; }
.risk { background: var(--el-color-warning-light-9); padding: 10px 12px; border-radius: 4px; }
.risk p { margin-top: 3px; }
.creation-impact :deep(.el-alert__title) { font-weight: 600; color: var(--el-text-color-primary); }
.el-alert p { color: var(--el-text-color-primary); }
.receipt { gap: 6px 16px; }
.receipt dd { margin: 0; color: var(--el-text-color-primary); }
summary { cursor: pointer; color: var(--el-color-primary); }
@media (max-width: 570px) {
  .changes { --scope-columns: minmax(0, 1fr); }
  .scope { gap: 10px; }
  .account .el-button { min-height: 44px; }
}
</style>
