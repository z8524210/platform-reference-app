<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { useMediaQuery } from "@vueuse/core";
import GrantDialog from "./GrantDialog.vue";
import RoleSummary from "./RoleSummary.vue";
import RoleSearch from "./RoleSearch.vue";
import { role, items, malformed, type Role } from "../../api/administration";
import type { AccountSummary } from "../../api/userDirectory";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";
import { useGrantDesk } from "../../store/grantDesk";
import { feedback, usePage } from "./useAdministration";
import { useRoleSearch } from "./useRoleSearch";

const props = defineProps<{ target: AccountSummary; guard: OperationGuard }>();
const emit = defineEmits<{ close: []; saved: [step: string, roleId: string]; invalid: [reason: string] }>();
const desk = useGrantDesk();
const feedbackPanel = Symbol();
const warning = computed(() => desk.panelWarning(feedbackPanel));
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
const disabled = computed(() => props.target.status === "DISABLED");
// 停用只限制新增，保留对原分配的独立读取、按需核对和解除。
const canBrowse = computed(() => allowed.value && !disabled.value && auth.has("role:read"));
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
const { rows, visibleTotal, number, size, loading, emptyText, applied, search, error: choicesError, load: loadChoices, reset } =
  useRoleSearch(usePage("/admin/roles", role, false, props.guard), canBrowse);
const assignedIds = computed(() => new Set(assigned.value.map(row => row.id)));
const operationError = ref("");
const busy = computed(() => !!grant.value);
function searchChoices(keyword: string) {
  if (busy.value || !canBrowse.value) return;
  summary.value = undefined;
  void search(keyword);
}
function focusDirectory() {
  document.getElementById("assignment-keyword")?.focus();
}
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
const validGrant = computed(() => canBrowse.value && ready.value && !loading.value && grant.value &&
  !assignedIds.value.has(grant.value.id) && rows.value.some(row => row.id === grant.value?.id &&
    row.name === grant.value.name && row.code === grant.value.code && row.enabled && !row.protectedRole));
async function refresh(saved: boolean) {
  summary.value = undefined;
  const previous = grant.value;
  await Promise.all([load(saved), canBrowse.value && loadChoices(number.value, saved)]);
  if (previous && grant.value === previous && !(removing.value ? validRemoval.value : validGrant.value) && allowed.value) {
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
  if (!allowed.value || !ready.value || busy.value || row.protectedRole || desk.blocked(path + "/" + row.id)) return;
  if (!withdraw && (!canBrowse.value || loading.value || !row.enabled || assignedIds.value.has(row.id))) return;
  const selected = (withdraw ? assigned.value : rows.value).find(item => item.id === row.id);
  if (!selected || selected.name !== row.name || selected.code !== row.code || selected.enabled !== row.enabled || selected.protectedRole) return;
  result.value = "";
  operationError.value = "";
  removing.value = withdraw;
  grant.value = selected;
}
function granted(changed: boolean) {
  if (!allowed.value || !grant.value) return;
  if (changed) emit("saved", (removing.value ? "已解除角色 " : "已授予角色 ") + grant.value.code, grant.value.id);
  result.value = changed ? (removing.value ? "已解除「" + grant.value.name + "」的分配。" : "已授予「" + grant.value.name + "」。")
    : "本次未发生变更，请核对最新分配记录。";
}
desk.onRevision(target => target.target.subjectId === id, saved => {
  if (!allowed.value) return;
  result.value = "";
  void refresh(saved);
});
</script>

<template>
  <el-dialog :model-value="true" title="分配角色" :width="disabled ? '640px' : '900px'" top="4vh" class="admin-dialog personal-roles"
    :close-on-click-modal="false" :before-close="() => !busy && emit('close')">
    <div v-if="allowed" class="assignment-page" data-grant-parent tabindex="-1">
      <header class="employee">
        <div class="identity">
          <strong>{{ target.nickname || target.username }}</strong>
          <span v-if="target.nickname && target.nickname !== target.username" class="code">{{ target.username }}</span>
          <span class="code">账户 ID {{ id }}</span>
          <el-tag v-if="disabled" type="warning" size="small">{{ assigned.length ? "已停用 · 仅可解除" : "已停用 · 不可授予" }}</el-tag>
          <span v-if="ready && !assigned.length" class="count">暂未分配角色</span>
          <el-button v-if="desk.pending.value.size || desk.listWarning.value" data-grant-entry class="pending" link type="primary"
            :aria-describedby="warning ? 'assignment-history-warning' : undefined"
            :disabled="busy" @click="desk.openHistory()">我的授权办理</el-button>
        </div>
        <p v-if="warning" id="assignment-history-warning" class="guide" role="status">{{ warning }}</p>
        <p class="guide">
          <template v-if="assigned.length > 1">同一权限可能来自多个角色，请逐项核对。</template>
          <template v-if="disabled">恢复账户前，请核对仓库授权{{ assigned.length ? "和保留的角色" : "" }}。</template>
          <template v-else>仓库查看和维护范围请在「仓库授权」中核对。</template>
        </p>
        <p v-if="!disabled && !canBrowse" class="guide">当前无法查看角色目录，请由有权限的管理员继续分配。</p>
        <p v-if="!canInspect && (assigned.length || canBrowse)" class="guide">当前无法查看角色配置，请联系有权限的管理员核对。</p>
      </header>
      <el-alert v-if="operationError" :title="operationError" type="error" :closable="false" />
      <p v-if="result" role="status" class="result">{{ result }}</p>
      <RoleSummary v-if="summary && canInspect" :key="summary.id" :target="summary" @close="closeSummary"
        @denied="summary = undefined; summaryDenied = true" />
      <div v-if="!ready || assigned.length || canBrowse" class="role-lists">
        <el-alert v-if="readError" :title="readError" type="error" :closable="false" />
        <el-button v-if="readError" @click="load()">重新读取分配记录</el-button>
        <template v-for="catalog in (canBrowse ? [false, true] : [false])" :key="String(catalog)">
          <div v-if="catalog || !ready || assigned.length" class="role-heading">
            <h3>{{ catalog ? "角色目录" : "已分配角色" }}</h3>
            <span v-if="!catalog && ready" class="count">{{ assigned.length }} 个</span>
            <el-button v-if="!catalog && canBrowse && assigned.length >= 4" link type="primary"
              :disabled="busy" @click="focusDirectory">跳到角色目录</el-button>
          </div>
          <RoleSearch v-if="catalog" field-id="assignment-keyword" :applied="applied" :busy="busy" @search="searchChoices" />
          <el-alert v-if="catalog && choicesError" :title="choicesError" type="error" :closable="false" />
          <el-button v-if="catalog && choicesError" @click="loadChoices()">重新读取角色目录</el-button>
          <el-table v-if="catalog || !ready || assigned.length" :data="catalog ? rows : assigned" row-key="id" :show-header="catalog"
            :empty-text="catalog ? emptyText : readError ? '分配记录尚未加载' : '读取中…'">
            <el-table-column label="角色与职责" min-width="100"><template #default="{ row }">
              <div class="role">
                <strong :class="{ selected: summary?.id === row.id }">{{ row.name }}</strong>
                <span v-if="narrow" class="mobile-status" :class="{ inactive: !row.enabled }">{{ row.enabled ? "启用" : "停用" }}</span>
                <span v-if="row.name !== row.code" class="code">{{ row.code }}</span>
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
        <el-pagination v-if="canBrowse && visibleTotal !== undefined" :current-page="number" :page-size="size" :total="visibleTotal"
          :layout="narrow ? 'prev, pager, next' : 'total, prev, pager, next'" :disabled="busy"
          :pager-count="5" hide-on-single-page @update:current-page="summary = undefined; loadChoices($event)" />
      </div>
    </div>
    <template #footer>
      <el-button :disabled="busy" @click="emit('close')">完成</el-button>
    </template>
  </el-dialog>
  <GrantDialog v-if="grant && (removing || canBrowse)" :key="grant.id" :feedback-panel="feedbackPanel" :path="path + '/' + grant.id"
    :guard="guard" :withdraw="removing" :blocked="removing ? !validRemoval : !validGrant"
    :label="removing ? employee + ' → ' + grant.name + '（' + grant.code + '）'
      : target.username + '（' + target.nickname + '） → ' + grant.name + '（' + grant.code + '）'"
    :assignment="{ employee: target, role: grant }" @invalid="emit('invalid', $event)"
    @result="granted" @close="grant = undefined" @reload="refresh" />
</template>

<style scoped>
.assignment-page { display: flex; flex-direction: column; gap: 12px; max-height: min(76dvh, calc(100dvh - 160px)); overflow: auto; overflow-wrap: anywhere; line-height: 1.55; }
.identity, .role, .role-heading { display: flex; align-items: baseline; flex-wrap: wrap; gap: 2px 10px; }
.identity, .role-heading { align-items: center; }
.identity strong { font-size: 16px; }
.employee { padding-bottom: 10px; border-bottom: 1px solid var(--el-border-color-light); }
.guide { margin-top: 4px; }
.pending, .role-heading .el-button { margin-left: auto; }
.role-lists { overflow: auto; min-height: 110px; }
h3, strong { font-weight: 600; color: var(--el-text-color-primary); }
h3 { font-size: 15px; }
.role-heading { margin-bottom: 8px; }
.role-heading:not(:first-child) { margin-top: 16px; }
.role-lists .role-search { margin-bottom: 12px; }
.count, .code, .description, .guide, .mobile-status { font-size: 13px; font-weight: 400; color: var(--el-text-color-regular); }
.result { color: var(--el-text-color-primary); }
.assigned { color: var(--el-color-success-dark-2); }
.inactive { color: var(--el-color-warning-dark-2); }
.selected { color: var(--el-color-primary-dark-2); }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; }
.actions .el-button { margin: 0; }
@media (max-width: 720px) {
  .assignment-page { gap: 8px; }
  .employee { padding-bottom: 8px; }
  .role .code { flex-basis: 100%; }
  .actions { flex-direction: column; gap: 4px; }
  .el-button.is-link { min-height: 36px; }
  .pending { margin-left: 0; }
}
</style>
