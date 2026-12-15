<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { useMediaQuery } from "@vueuse/core";
import GrantDialog from "./GrantDialog.vue";
import RoleSummary from "./RoleSummary.vue";
import { role, items, malformed, type Role, type User } from "../../api/administration";
import { useAuthStore } from "../../store/modules/auth";
import { feedback, usePage, useOperation } from "./useAdministration";

const props = defineProps<{ target: User }>();
const emit = defineEmits<{ close: [] }>();
const auth = useAuthStore();
const owner = auth.account?.userId;
const id = props.target.id;
const path = "/admin/users/" + id + "/roles";
const employee = computed(() => {
  const { username, profile } = props.target;
  return profile.nickname && profile.nickname !== username ? profile.nickname + "（" + username + "）" : username;
});
const allowed = computed(() => auth.canAccess && auth.account?.userId === owner && props.target.id === id &&
  auth.has("user:role:manage") && props.target.actions.includes("user:role:manage"));
const canBrowse = computed(() => allowed.value && auth.has("role:read"));
const canInspect = computed(() => allowed.value && auth.has("role:permission:manage"));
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
  usePage("/admin/roles", role, false);
const assignedIds = computed(() => new Set(assigned.value.map(row => row.id)));
const { busy, run, error: operationError } = useOperation(() => allowed.value);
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
    const data = items(await auth.requests.read(path, request.signal, saved), role);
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
  if (!valid) { clear(); emit("close"); }
  else void load();
}, { immediate: true, flush: "sync" });
watch(canBrowse, valid => {
  summary.value = grant.value = undefined;
  if (valid) void loadChoices();
  else { reset(); result.value = ""; }
}, { immediate: true, flush: "sync" });
watch(canInspect, valid => { if (!valid) summary.value = undefined; }, { flush: "sync" });
onBeforeUnmount(clear);
function granted(changed: boolean) {
  if (!allowed.value || !grant.value) return;
  result.value = changed ? `已为「${employee.value}」授予「${grant.value.name}」角色。` : "本次未新增关系，原有分配不变。";
}
function remove(row: Role) {
  if (!ready.value || row.protectedRole) return;
  result.value = "";
  void run(async () => {
    if (!ready.value || !assigned.value.some(item => item.id === row.id && item.code === row.code && !item.protectedRole)) return;
    const removed = await auth.requests.write("delete", path + "/" + row.id);
    if (!allowed.value || pending?.signal.aborted) return;
    result.value = removed === true ? "已解除「" + employee.value + "」的「" + row.name + "」角色分配。"
      : "本次未解除角色，请核对最新分配记录。";
    await refresh(removed === true);
    await auth.refreshContext();
  }, {
    title: "解除个人角色",
    question: "确认解除「" + employee.value + "」的角色「" + row.name + "」" +
      (row.name === row.code ? "" : "（" + row.code + "）") + "？",
    confirmButtonText: "确认解除"
  }, path + "/" + row.id + "/removal-impact");
}
</script>

<template>
  <el-dialog :model-value="true" :title="'为「' + employee + '」分配角色'" width="900px" top="6vh" class="admin-dialog personal-roles"
    :close-on-click-modal="false" :before-close="() => !busy && !grant && emit('close')">
    <div v-if="allowed" class="assignment-page">
      <el-alert v-if="operationError" :title="operationError" type="error" :closable="false" />
      <p>只调整此员工的角色。仓库查看和维护范围请在「仓库授权」中设置。</p>
      <p v-if="result" role="status" class="result">{{ result }}</p>
      <p v-if="!canInspect">当前无法查看角色配置，请联系有权限的管理员核对。</p>
      <RoleSummary v-if="summary && canInspect" :key="summary.id" :target="summary" @close="closeSummary" />
      <div class="role-lists">
        <el-alert v-if="readError" :title="readError" type="error" :closable="false" />
        <el-button v-if="readError" @click="load()">重新读取分配记录</el-button>
        <template v-for="catalog in (canBrowse ? [false, true] : [false])" :key="String(catalog)">
          <p v-if="!catalog && ready && !assigned.length" class="empty">该员工尚未分配角色。</p>
          <h3 v-else>{{ catalog ? "角色目录" : "已分配角色" }}</h3>
          <el-alert v-if="catalog && choicesError" :title="choicesError" type="error" :closable="false" />
          <el-button v-if="catalog && choicesError" @click="loadChoices()">重新读取角色目录</el-button>
          <el-table v-if="catalog || !ready || assigned.length" :data="catalog ? rows : assigned" row-key="id"
            :empty-text="catalog ? loading ? '读取中…' : choicesError ? '目录尚未加载' : '暂无角色' : readError ? '分配记录尚未加载' : '读取中…'">
            <el-table-column label="角色" :min-width="narrow ? 100 : 165"><template #default="{ row }">
              <strong :class="{ selected: summary?.id === row.id }">{{ row.name }}</strong>
              <span v-if="narrow" class="mobile-status" :class="{ inactive: !row.enabled }">{{ row.enabled ? "启用" : "停用" }}</span>
              <div v-if="row.name !== row.code" class="code">{{ row.code }}</div>
              <div v-if="narrow">{{ row.description || "未填写职责说明" }}</div>
            </template></el-table-column>
            <el-table-column v-if="!narrow" label="角色职责" min-width="220"><template #default="{ row }">
              {{ row.description || "未填写" }}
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
                  <el-button v-else-if="!catalog" link type="danger" :disabled="busy || !ready" @click="remove(row)">解除</el-button>
                  <span v-else-if="!ready">尚未核实</span>
                  <span v-else-if="assignedIds.has(row.id)">已分配</span>
                  <span v-else-if="!row.enabled">不可授予</span>
                  <el-button v-else link type="primary" :disabled="busy" @click="result = ''; grant = row">授予</el-button>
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
  <GrantDialog v-if="grant && canBrowse" :key="grant.id" :path="path + '/' + grant.id" action="授予角色"
    :blocked="!validGrant"
    @result="granted" @close="grant = undefined" @reload="refresh" />
</template>

<style scoped>
:global(.personal-roles .el-dialog__title) { overflow-wrap: anywhere; }
.assignment-page { display: flex; flex-direction: column; max-height: 78vh; overflow: auto; overflow-wrap: anywhere; line-height: 1.55; }
.assignment-page > p { margin-bottom: 8px; }
.role-lists { overflow: auto; min-height: 110px; }
h3 { margin: 10px 0 4px; font-size: 15px; font-weight: 600; color: var(--el-text-color-primary); }
.empty { margin-top: 10px; }
.code, .mobile-status { font-size: 13px; font-weight: 400; color: var(--el-text-color-regular); }
.mobile-status { margin-left: 10px; }
.result { padding: 8px 12px; background: var(--el-fill-color-light); }
.inactive { color: var(--el-color-warning-dark-2); }
.selected { color: var(--el-color-primary-dark-2); }
.actions { display: flex; align-items: center; gap: 14px; }
.actions .el-button { margin: 0; }
@media (max-width: 720px) {
  .actions { flex-direction: column; gap: 4px; }
  .actions .el-button { min-height: 32px; }
}
</style>
