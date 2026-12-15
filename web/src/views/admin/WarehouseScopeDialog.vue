<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { ElCheckbox } from "element-plus";
import { AuthError } from "../../api/auth";
import { malformed, type User } from "../../api/administration";
import {
  creationMessage, rangeDifference, rangeLabel, sameRanges, scopeChange, scopeImpact, warehouseScope,
  type ScopeImpact, type WarehouseScope
} from "../../api/warehouseScope";
import { useAuthStore } from "../../store/modules/auth";
import { feedback } from "./useAdministration";
import WarehouseRangeEditor from "./WarehouseRangeEditor.vue";
import WarehouseRangeChange from "./WarehouseRangeChange.vue";

const props = defineProps<{ target: User }>();
const emit = defineEmits<{ close: [] }>();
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
const body = ref<HTMLElement>();
const employee = computed(() => props.target.profile.nickname || props.target.username);
const creation = computed(() => review.value && creationMessage(review.value.impact, employee.value));
// 小屏上从长名单进入核对时，须让经办人先看到资格变化。保留原编辑器和筛选条件。
watch([review, pending, result], () => {
  if (body.value) body.value.scrollTop = 0;
}, { flush: "post" });
const validation = computed(() => {
  const data = draft.value;
  if (!data || !initial.value) return "";
  if (data.read.mode === "SPECIFIED" && !data.read.warehouseIds.length) return "请勾选可查看的仓库，或选择不分配。";
  if (data.write.mode === "SPECIFIED" && !data.write.warehouseIds.length) return "请在“维护”列勾选可维护的仓库，或选择不分配。";
  if (props.target.status === "DISABLED") {
    for (const key of ["read", "write"] as const) {
      const diff = rangeDifference(initial.value[key], data[key]);
      if (diff.allAdded || diff.added.length) return "账户已停用，只能缩小或撤销范围。替换为其他仓库也会新增资格。";
    }
  }
  return "";
});
const matches = computed(() => latest.value && draft.value && sameRanges(latest.value, draft.value));
const compare = computed(() => review.value?.change ?? (pending.value ? draft.value : undefined));

function edit(current: WarehouseScope, keepDraft = false) {
  initial.value = current;
  if (keepDraft && draft.value) draft.value.version = current.version;
  else draft.value = { ...scopeChange(current), warehouses: [...current.warehouses] };
  pending.value = undefined;
  latest.value = undefined;
  review.value = undefined;
  confirmed.value = false;
  error.value = "";
  result.value = "";
}

async function readScope() {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const data = warehouseScope(await auth.requests.read(path, lifetime.signal));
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

async function preview() {
  if (busy.value || !initial.value || !draft.value || review.value || pending.value || validation.value) return;
  busy.value = true;
  error.value = "";
  confirmed.value = false;
  try {
    const change = scopeChange(draft.value);
    const impact = scopeImpact(await auth.requests.write("post", path + "/impact", change));
    if (!impact.changed) result.value = "当前配置未发生变化";
    else review.value = { change: { ...change, warehouses: [...draft.value.warehouses] }, impact };
  } catch (cause) {
    if (cause instanceof AuthError && cause.stage === "rejected" && cause.status === 409) pending.value = "conflict";
    else error.value = "预览未完成，尚未保存。" + (cause instanceof AuthError && cause.stage !== "unknown"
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
    const changed = await auth.requests.write("put", path, {
      ...scopeChange(snapshot.change), fingerprint: snapshot.impact.fingerprint, confirmed: confirmed.value
    });
    if (typeof changed !== "boolean") throw malformed();
    result.value = changed ? "本次仓库授权已保存" : "当前配置未发生变化";
    back();
  } catch (cause) {
    back();
    if (cause instanceof AuthError && cause.stage === "rejected" && cause.status === 409) pending.value = "conflict";
    else if (cause instanceof AuthError && (cause.stage === "preflight" || cause.stage === "rejected")) {
      error.value = feedback(cause);
    } else {
      pending.value = "uncertain";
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
      <p class="account">{{ employee }}<template v-if="employee !== target.username">（{{ target.username }}）</template>
        <el-tag v-if="target.status === 'DISABLED'" type="warning">已停用 · 仅可收缩</el-tag>
      </p>
      <el-alert v-if="result" :title="result" type="success" show-icon :closable="false" />
      <el-alert v-if="pending" :title="pending === 'uncertain' ? '暂时无法确认本次保存结果，请先核对当前授权。'
        : '当前授权或相关资格已发生变化，请重新读取并核对。'" type="warning" :closable="false" />
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <p v-if="busy && !initial">正在读取当前仓库范围…</p>
      <template v-if="initial && draft">
        <p v-if="!result && !pending && !review" class="summary">
          当前查看 · {{ rangeLabel(initial.read) }}　当前维护 · {{ rangeLabel(initial.write) }}
        </p>
        <WarehouseRangeEditor v-show="!result && !pending && !review" v-model="draft" :busy="busy" />
        <p v-if="validation && !result && !pending" class="warning" role="status">{{ validation }}</p>
        <el-alert v-if="creation?.detail" class="creation-impact" type="warning" show-icon :closable="false" :title="creation.title">
          <p>{{ creation.detail }}</p>
        </el-alert>
        <p v-else-if="creation">{{ creation.title }}</p>
        <template v-if="compare">
          <p v-if="pending">{{ latest ? "最新授权与原草稿对比" : "原授权与待保存草稿对比" }}（查看与维护分别核对）</p>
          <div class="changes">
            <WarehouseRangeChange v-for="field in (['read', 'write'] as const)" :key="field" :field="field"
              :before="latest ?? initial" :after="compare" />
          </div>
          <p>未来新增仓库 · 查看{{ compare.read.mode === "ALL" ? "自动包含" : "不自动包含" }}，维护{{ compare.write.mode === "ALL" ? "自动包含" : "不自动包含" }}。</p>
        </template>
        <p v-if="pending && latest" class="summary">
          {{ matches ? "当前配置符合预期。" : "当前配置与草稿不同，请按最新授权重新核对。" }}
          {{ pending === "uncertain" ? "本次提交结果尚未独立确认。" : "" }}
        </p>
        <template v-if="review?.impact.requiresCheck">
          <el-alert title="请核实账户安全" type="error" show-icon :closable="false">
            <p v-if="review.impact.sensitive.length">该账户已配置敏感权限。停用的角色或权限恢复后也可能生效。</p>
            <p>本次授权不会自动改密或撤销会话。掌握原密码或有效会话的人可能获得新增能力。</p>
          </el-alert>
          <el-checkbox v-model="confirmed" :disabled="busy">我已核实账户情况，并了解本次授权风险。</el-checkbox>
        </template>
        <template v-if="result">
          <dl class="receipt">
            <dt>查看范围</dt><dd>{{ rangeLabel(draft.read) }}</dd>
            <dt>维护范围</dt><dd>{{ rangeLabel(draft.write) }}</dd>
          </dl>
          <details v-if="draft.warehouses.length" :open="draft.warehouses.length <= 3">
            <summary>本次指定的仓库（{{ draft.warehouses.length }}）</summary>
            <div class="tags">
              <el-tag v-for="item in draft.warehouses" :key="item.id">{{ item.name }} · {{ item.code }} · {{ draft.write.warehouseIds.includes(item.id) ? "维护范围内" : "仅查看范围" }}</el-tag>
            </div>
          </details>
          <p v-if="latest">{{ matches ? "当前配置符合预期。" : "当前授权已不同于本次确认的范围，请重新核对。" }}</p>
        </template>
      </template>
    </div>
    <template #footer>
      <el-button v-if="!result" :disabled="busy" @click="emit('close')">取消</el-button>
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
      <el-button v-else type="primary" :disabled="!!validation" :loading="busy" @click="preview">核对变更</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.scope { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; line-height: 1.65; overflow-wrap: anywhere; max-height: 70vh; overflow-y: auto; }
.account, .summary { font-weight: 600; color: var(--el-text-color-primary); }
.warning { color: var(--el-color-danger); }
.changes { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(315px, 100%), 1fr)); gap: 12px; }
.tags { display: flex; gap: 6px; flex-wrap: wrap; max-height: 120px; overflow-y: auto; }
.tags .el-tag, .scope .el-checkbox { white-space: normal; height: auto; max-width: 100%; line-height: 1.6; }
.creation-impact :deep(.el-alert__title) { font-weight: 600; color: var(--el-text-color-primary); }
.el-alert p { color: var(--el-text-color-primary); }
.receipt { display: grid; grid-template-columns: max-content 1fr; gap: 6px 16px; }
.receipt dd { margin: 0; color: var(--el-text-color-primary); }
summary { cursor: pointer; color: var(--el-color-primary); }
</style>
