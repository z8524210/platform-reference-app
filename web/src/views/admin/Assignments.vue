<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { useMediaQuery } from "@vueuse/core";
import GrantDialog from "./GrantDialog.vue";
import RoleSummary from "./RoleSummary.vue";
import { role, items, malformed, type Role } from "../../api/administration";
import type { AccountSummary } from "../../api/userDirectory";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";
import { feedback, usePage } from "./useAdministration";

const props = defineProps<{ target: AccountSummary; guard: OperationGuard }>();
const emit = defineEmits<{ close: []; saved: [step: string]; invalid: [reason: string] }>();
import { useGrantDesk } from "../../store/grantDesk";
const desk = useGrantDesk();
const auth = useAuthStore();
const owner = auth.account?.userId;
const id = props.target.id;
const path = "/admin/users/" + id + "/roles";
const employee = computed(() => {
  const { username, nickname } = props.target;
  return nickname && nickname !== username ? nickname + "（" + username + "）" : username;
});
const allowed = computed(() => auth.canAccess && auth.account?.userId === owner && props.target.id === id &&
  props.guard.current() && auth.has("user:read") && auth.has("user:role:manage") && props.target.actions.includes("user:role:manage"));
const canBrowse = computed(() => allowed.value && auth.has("role:read"));
const summaryDenied = ref(false);
const canInspect = computed(() => allowed.value && !summaryDenied.value && auth.has("role:permission:manage"));
// 403 先撤下摘要和触发按钮，独立的个人分配入口继续按其自身资格办理。
watch(() => auth.context, () => { summaryDenied.value = false; }, { flush: "sync" });
const grant = shallowRef<Role>();
const summary = shallowRef<Role>();
const narrow = useMediaQuery("(max-width: 720px)");
let summaryTrigger: HTMLElement | undefined;
watch(summary, role => { if (!role) summaryTrigger = undefined; }, { flush: "sync" });
function toggleSummary(row: Role, event: MouseEvent) {
  if (event.currentTarget instanceof HTMLElement) summaryTrigger = event.currentTarget;
  summary.value = summary.value?.id === row.id ? undefined : row;
}
async function closeSummary() {
  const trigger = summaryTrigger;
  summary.value = undefined;
  await nextTick();
  trigger?.focus();
}
const assigned = shallowRef<Role[]>([]);
const ready = ref(false);
const readError = ref("");
const result = ref("");
const { rows, total, number, size, loading, error: choicesError, load: loadChoices, reset } =
  usePage("/admin/roles", role, false, props.guard);
const assignedIds = computed(() => new Set(assigned.value.map(row => row.id)));
const operationError = ref("");
const busy = computed(() => !!grant.value);
let pending: AbortController | undefined;
function clear() {
  pending?.abort();
  reset();
  ready.value = false;
  assigned.value = [];
  result.value = readError.value = operationError.value = "";
  summary.value = grant.value = undefined;
}
async function load(saved = false) {
  pending?.abort();
  if (!allowed.value) return;
  const request = new AbortController();
  pending = request;
  ready.value = false;
  readError.value = "";
  assigned.value = [];
  try {
    const data = items(await auth.requests.read(path, request.signal, saved, props.guard), role);
    if (new Set(data.map(item => item.id)).size !== data.length) throw malformed();
    if (!request.signal.aborted && allowed.value) { assigned.value = data; ready.value = true; }
  } catch (error) {
    if (!request.signal.aborted && allowed.value) readError.value = (saved ? "本次已保存，分配记录尚未刷新。" : "") + feedback(error);
  }
}
const validGrant = computed(() => ready.value && !loading.value && grant.value &&
  !assignedIds.value.has(grant.value.id) && rows.value.some(row => row.id === grant.value?.id &&
    row.name === grant.value.name && row.code === grant.value.code && row.enabled && !row.protectedRole));
async function refresh(saved: boolean) {
  summary.value = undefined;
  const previous = grant.value;
  await Promise.all([load(saved), canBrowse.value && loadChoices(number.value, undefined, saved)]);
  if (previous && grant.value === previous && !validGrant.value && allowed.value) {
    grant.value = undefined;
    operationError.value = "角色或分配条件已变，请核对最新记录。";
  }
}
watch(allowed, valid => {
  // 父页作废窗口也会使 allowed 失效。此时只清理，避免再次通知关闭并重复刷新目录。
  if (!valid) clear();
  else void load();
}, { immediate: true, flush: "sync" });
watch(canBrowse, valid => {
  summary.value = grant.value = undefined;
  if (valid) void loadChoices();
  else { reset(); result.value = ""; }
}, { immediate: true, flush: "sync" });
watch(canInspect, valid => { if (!valid) summary.value = undefined; }, { flush: "sync" });
// 仅失去配置摘要资格时仍可独立管理分配。进行中的确认涉及已披露的影响，需重新办理。
watch([() => auth.has("role:permission:manage"), () => auth.has("permission:read")], () => {
  if (allowed.value && (grant.value || busy.value)) emit("invalid", "核对资格已变化，请刷新后重新办理。");
}, { flush: "sync" });
onBeforeUnmount(clear);
const removing = ref(false);
const validRemoval = computed(() => ready.value && !!grant.value &&
  assigned.value.some(row => row.id === grant.value?.id && row.name === grant.value.name && row.code === grant.value.code &&
    row.enabled === grant.value.enabled && !row.protectedRole));
function select(row: Role, withdraw: boolean) {
  if (busy.value || grant.value || desk.blocked(path + "/" + row.id)) return;
  result.value = "";
  removing.value = withdraw;
  grant.value = row;
}
function granted(changed: boolean) {
  if (!allowed.value || !grant.value) return;
  if (changed) emit("saved", (removing.value ? "已解除角色 " : "已授予角色 ") + grant.value.code);
  result.value = changed ? (removing.value ? "已解除「" + grant.value.name + "」的分配。" : "已授予「" + grant.value.name + "」。")
    : "本次未发生变更，请核对最新分配记录。";
}
watch(desk.revision, next => {
  if (next?.target.target.subjectId === id && allowed.value) void refresh(next.saved);
});
</script>

<template>
  <el-dialog :model-value="true" title="分配角色" width="900px" top="6vh" class="admin-dialog personal-roles"
    :close-on-click-modal="false" :before-close="() => !busy && !grant && emit('close')">
    <div v-if="allowed" class="assignment-page">
      <div class="employee">
        <span>员工</span><span class="code">ID {{ id }}</span>
        <strong>{{ target.nickname || target.username }}</strong>
        <span v-if="target.nickname && target.nickname !== target.username" class="code">{{ target.username }}</span>
        <span v-if="ready && !assigned.length" class="count">暂未分配角色</span>
        <span class="guide">查看和维护范围请在「仓库授权」中设置。</span>
      </div>
      <el-alert v-if="operationError" :title="operationError" type="error" :closable="false" />
      <p v-if="result" role="status" class="result">{{ result }}</p>
      <el-button v-if="desk.pending.value.size || desk.error.value" @click="desk.visible.value = true">我的授权办理</el-button>
      <p v-if="!canInspect">当前无法查看角色配置，请联系有权限的管理员核对。</p>
      <RoleSummary v-if="summary && canInspect" :key="summary.id" :target="summary" @close="closeSummary"
        @denied="summary = undefined; summaryDenied = true" />
      <div class="role-lists">
        <el-alert v-if="readError" :title="readError" type="error" :closable="false" />
        <el-button v-if="readError" @click="load()">重新读取分配记录</el-button>
        <template v-for="catalog in (canBrowse ? [false, true] : [false])" :key="String(catalog)">
          <h3 v-if="catalog || !ready || assigned.length">
            {{ catalog ? "角色目录" : "已分配角色" }}
            <span v-if="!catalog && ready" class="count">{{ assigned.length }} 个</span>
          </h3>
          <el-alert v-if="catalog && choicesError" :title="choicesError" type="error" :closable="false" />
          <el-button v-if="catalog && choicesError" @click="loadChoices()">重新读取角色目录</el-button>
          <el-table v-if="catalog || !ready || assigned.length" :data="catalog ? rows : assigned" row-key="id" :show-header="catalog"
            :empty-text="catalog ? loading ? '读取中…' : choicesError ? '目录尚未加载' : '暂无角色' : readError ? '分配记录尚未加载' : '读取中…'">
            <el-table-column label="角色与职责" min-width="100"><template #default="{ row }">
              <div class="role">
                <strong :class="{ selected: summary?.id === row.id }">{{ row.name }}</strong>
                <span v-if="narrow" class="mobile-status" :class="{ inactive: !row.enabled }">{{ row.enabled ? "启用" : "停用" }}</span>
                <span v-if="row.name !== row.code" class="code">{{ row.code }}</span>
                <span v-if="!row.description" class="code">未填写职责说明</span>
              </div>
              <p v-if="row.description" class="description">{{ row.description }}</p>
            </template></el-table-column>
            <el-table-column v-if="!narrow" label="状态" width="68"><template #default="{ row }">
              <span :class="{ inactive: !row.enabled }">{{ row.enabled ? "启用" : "停用" }}</span>
            </template></el-table-column>
            <el-table-column label="操作" :width="narrow || !canInspect ? 100 : 176" :align="narrow ? 'center' : 'left'">
              <template #default="{ row }">
                <div class="actions">
                  <el-button v-if="canInspect" link type="primary" :disabled="busy" :aria-expanded="summary?.id === row.id"
                    @click="toggleSummary(row, $event)">
                    {{ summary?.id === row.id ? "收起配置" : "查看配置" }}
                  </el-button>
                  <span v-if="row.protectedRole">受保护</span>
                  <el-button v-else-if="!catalog" link type="danger" :disabled="busy || !ready || desk.blocked(path + '/' + row.id)" @click="select(row, true)">解除</el-button>
                  <span v-else-if="!ready">尚未核实</span>
                  <span v-else-if="assignedIds.has(row.id)" class="assigned">已分配</span>
                  <span v-else-if="!row.enabled">不可授予</span>
                  <el-button v-else link type="primary" :disabled="busy || desk.blocked(path + '/' + row.id)" @click="select(row, false)">授予</el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </template>
        <el-pagination v-if="canBrowse" :current-page="number" :page-size="size" :total="total" layout="total, prev, pager, next"
          :pager-count="5" hide-on-single-page @update:current-page="summary = undefined; loadChoices($event)" />
      </div>
    </div>
  </el-dialog>
  <GrantDialog v-if="grant && (removing || canBrowse)" :key="grant.id" :path="path + '/' + grant.id"
    :guard="guard" :withdraw="removing" :blocked="removing ? !validRemoval : !validGrant"
    :label="removing ? employee + ' → ' + grant.name + '（' + grant.code + '）'
      : target.username + '（' + target.nickname + '） → ' + grant.name + '（' + grant.code + '）'"
    :assignment="{ employee: target, role: grant }"
    @result="granted" @close="grant = undefined" @reload="refresh" />
</template>

<style scoped>
.assignment-page { display: flex; flex-direction: column; gap: 12px; max-height: 78dvh; overflow: auto; overflow-wrap: anywhere; line-height: 1.55; }
.employee, .role { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0 10px; }
.employee { position: sticky; top: 0; background: var(--el-bg-color); z-index: 2; padding-bottom: 12px; border-bottom: 1px solid var(--el-border-color-lighter); }
.guide { margin-left: auto; }
.role-lists { overflow: auto; min-height: 110px; }
h3, strong { font-weight: 600; color: var(--el-text-color-primary); }
h3 { font-size: 15px; margin-bottom: 4px; }
h3:not(:first-child) { margin-top: 14px; }
.count, .code, .description, .guide, .mobile-status { font-size: 13px; font-weight: 400; color: var(--el-text-color-regular); }
h3 .count { margin-left: 6px; }
.result { color: var(--el-text-color-primary); }
.assigned { color: var(--el-color-success-dark-2); }
.inactive { color: var(--el-color-warning-dark-2); }
.selected { color: var(--el-color-primary-dark-2); }
.actions { display: flex; align-items: center; gap: 14px; }
.actions .el-button { margin: 0; }
@media (max-width: 720px) {
  .assignment-page { gap: 8px; }
  .employee { padding-bottom: 8px; }
  .guide { width: 100%; }
  .role .code { flex-basis: 100%; }
  .actions { flex-direction: column; gap: 4px; }
  .actions .el-button { min-height: 32px; }
}
</style>
