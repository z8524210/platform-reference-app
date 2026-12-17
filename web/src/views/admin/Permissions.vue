<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { ElOption, ElSelect, type ScrollbarInstance } from "element-plus";
import GrantDialog from "./GrantDialog.vue";
import type { Permission } from "../../api/administration";
import {
  loadPermissionDirectory, matchesPermission, permissionDescription, permissionMeta,
  permissionPage, permissionPageSize, inModule, type PermissionDirectory
} from "../../api/permissionDirectory";
import { permissionGroups } from "../../api/rolePermissions";
import { useAuthStore } from "../../store/modules/auth";
import PermissionBrowser from "./PermissionBrowser.vue";
import AdminList from "./AdminList.vue";
import { feedback, useOperation } from "./useAdministration";

import { useGrantDesk } from "../../store/grantDesk";
const desk = useGrantDesk();
const auth = useAuthStore();
const columns = [
  { field: "enabled", title: "功能状态", action: "permission:status:manage", mutable: "statusMutable",
    yes: "启用", no: "停用", reason: "固定启用" },
  { field: "delegable", title: "允许分配", action: "permission:policy:manage", mutable: "delegationMutable",
    yes: "允许", no: "禁止", reason: "仅限系统管理角色" },
  { field: "sensitive", title: "账户保护", action: "permission:policy:manage", mutable: "protectionMutable",
    yes: "保护", no: "普通", reason: "强制保护" }
] as const;
type Column = typeof columns[number];
const reader = computed(() => auth.canAccess && auth.has("permission:read") ? auth.account?.userId : undefined);
const action = ref("");
const canOperate = () => !!reader.value && auth.has(action.value);
const { busy, error: conflict, run } = useOperation(canOperate, undefined, true);
const grant = shallowRef<Permission>();
const receipt = ref("");
const directory = shallowRef<PermissionDirectory>();
const loading = ref(false);
const error = ref("");
const keyword = ref("");
const selectedModule = ref("");
const status = ref("");
const localPage = ref(1);
const size = ref(permissionPageSize);
const scroll = ref<ScrollbarInstance>();
const pageNumber = computed(() => directory.value?.number ?? 1);
const paginated = computed(() => directory.value?.complete === false);
const modules = computed(() => permissionGroups(directory.value?.rows ?? []).map(group => group.module));
const matches = computed(() => permissionGroups((directory.value?.rows ?? []).filter(row =>
  paginated.value || (matchesPermission(row, keyword.value, "") && (!status.value || String(row.enabled) === status.value)))));
const result = computed(() => permissionPage(matches.value.filter(group => inModule(group.module, selectedModule.value)),
  paginated.value ? 1 : localPage.value, paginated.value ? permissionPageSize : size.value));
const showModule = computed(() => !selectedModule.value || !modules.value.includes(selectedModule.value));
const searching = computed(() => !!(keyword.value.trim() || status.value));
watch([selectedModule, keyword, status, size], () => { localPage.value = 1; });
watch([selectedModule, keyword, status, size, localPage, pageNumber], () => {
  scroll.value?.setScrollTop(0);
});

function resetFilters() {
  localPage.value = 1;
  keyword.value = "";
  selectedModule.value = "";
  status.value = "";
}

let pending: AbortController | undefined;
let disposed = false;
async function load(number = pageNumber.value, afterSave = false) {
  const owner = reader.value;
  if (!owner || disposed) return;
  pending?.abort();
  const request = new AbortController();
  pending = request;
  loading.value = true;
  error.value = "";
  try {
    const data = await loadPermissionDirectory(auth.requests.read, request.signal, number, afterSave);
    if (request.signal.aborted || reader.value !== owner) return;
    if (!data.complete) resetFilters();
    directory.value = data;
    localPage.value = result.value.number;
    // 启用冲突后的刷新只允许仍匹配当前目标的确认继续，不能把旧预览套给其他权限。
    const target = grant.value;
    if (target && !data.rows.some(row => row.id === target.id && row.code === target.code &&
      row.name === target.name && row.enabled === target.enabled && row.statusMutable)) {
      grant.value = undefined;
      conflict.value = "权限已变化，请重新核对当前目录。";
    }
  } catch (cause) {
    if (request.signal.aborted || reader.value !== owner) return;
    directory.value = undefined;
    grant.value = undefined;
    error.value = (afterSave ? "权限设置已保存，最新目录未加载。" : "") + feedback(cause);
  } finally {
    if (pending === request) loading.value = false;
  }
}
watch(reader, owner => {
  pending?.abort();
  directory.value = undefined;
  grant.value = undefined;
  error.value = receipt.value = conflict.value = "";
  resetFilters();
  if (owner) void load(1);
}, { immediate: true, flush: "sync" });
watch(canOperate, allowed => {
  if (!allowed) {
    grant.value = undefined;
    receipt.value = conflict.value = "";
  }
}, { flush: "sync" });
onBeforeUnmount(() => {
  disposed = true;
  pending?.abort();
});

function impact(row: Permission, field: Column["field"]) {
  if (field === "enabled") return row.enabled
    ? "所有角色（包括系统管理员）都将暂停使用这项功能。原有绑定保留。"
    : "符合条件的原有绑定将恢复生效。";
  if (field === "delegable") return row.delegable
    ? "请先解除所有角色的已有绑定，包括已停用的角色。"
    : "系统管理员可将它分配给普通角色。不会自动授予任何人。";
  return "账户保护会限制普通管理员修改资料、启停账户和重置密码，不改变业务权限。" +
    (row.sensitive ? "取消后，没有其他受保护权限的账户将失去这项保护。" : "开启保护无法消除此前密码泄漏的风险。");
}
function policyAction(row: Permission, field: Column["field"]) {
  if (field === "enabled") return `全局停用「${row.name}」`;
  if (field === "delegable") return `${row.delegable ? "禁止" : "允许"}向普通角色分配「${row.name}」`;
  return `${row.sensitive ? "取消" : "开启"}「${row.name}」的账户保护`;
}

// 刷新后行可能因筛选消失，焦点回到同组或结果提示，避免误按相邻项。
const table = ref<HTMLElement>();
async function restoreFocus(row: Permission, column: Column) {
  await nextTick();
  if (!reader.value || !table.value || grant.value) return;
  const input = table.value.querySelector<HTMLElement>(`[data-row="${row.id}"] [data-field="${column.field}"] input:enabled`);
  const group = table.value.querySelector<HTMLElement>(`[data-group="${permissionMeta(row.code).module}"]:enabled`);
  const target = input ?? (group?.getClientRects().length ? group : table.value);
  target.focus({ preventScroll: true });
  if (target !== table.value) target.scrollIntoView({ block: "nearest" });
}
const validStatus = computed(() => {
  const target = grant.value;
  return target && target.statusMutable && directory.value?.rows.some(row =>
    row.id === target.id && row.code === target.code && row.name === target.name && row.enabled === target.enabled && row.statusMutable);
});
const statusPath = (row: Permission) => "/admin/permissions/" + row.id + "/status";
desk.onRevision(target => target.resource.startsWith("/admin/permissions/"), saved => {
  if (reader.value) void load(pageNumber.value, saved);
});
async function change(row: Permission, column: Column) {
  if (busy.value || loading.value || grant.value || !row[column.mutable]) return;
  action.value = column.action;
  if (!canOperate()) return;
  receipt.value = conflict.value = "";
  const field = column.field;
  const current = row[field];
  const globalStatus = field === "enabled";
  if (globalStatus) {
    if (!desk.blocked(statusPath(row))) grant.value = row;
    return;
  }
  const body = { [field === "delegable" ? "delegable" : "additionalSensitive"]: !current, expected: current };
  const owner = reader.value;
  const changeLabel = policyAction(row, field);
  await run(async scope => {
    if (!canOperate() || reader.value !== owner || !directory.value?.rows.includes(row)) return;
    let saved = false;
    try {
      await auth.requests.write("put", `/admin/permissions/${row.id}/policy`, body, scope);
      saved = true;
      if (reader.value === owner && canOperate()) receipt.value = `已${changeLabel}（${row.code}）。`;
    } finally {
      if (!disposed && reader.value === owner) await auth.refreshContext();
      if (reader.value === owner) await load(pageNumber.value, saved);
    }
  }, {
    title: "调整全局权限策略",
    question: `确认${changeLabel}？`,
    code: row.code,
    explanation: impact(row, field),
    confirmButtonText: "确认"
  });
  if (reader.value === owner) await restoreFocus(row, column);
}
</script>

<template>
  <GrantDialog v-if="grant" :path="statusPath(grant)" :withdraw="grant.enabled"
    :label="grant.name + '（' + grant.code + '）'"
    :blocked="loading || !canOperate() || !validStatus"
    @close="grant = undefined" @reload="saved => load(pageNumber, saved)">
    <p>本次{{ grant.enabled ? '停用' : '启用' }}对所有角色生效。{{ impact(grant, 'enabled') }}</p>
  </GrantDialog>
  <AdminList title="权限目录" :loading="loading" :error="error" :number="pageNumber" :size="permissionPageSize"
    :total="paginated ? directory?.total : undefined" @load="number => !busy && !grant && load(number)">
    <p class="guide"><strong>设置影响所有角色。</strong>只调整一个角色，请到「角色管理」选择「配置权限」。</p>
    <el-alert v-if="conflict" :title="conflict" type="warning" show-icon class="conflict" @close="conflict = ''" />
    <el-alert v-if="receipt && !error" :title="receipt" type="success" @close="receipt = ''" />
    <el-alert v-if="paginated" type="info" :closable="false"
      title="目录超过 100 项，请按页浏览和办理。全目录搜索、筛选和统计暂不可用。" />
    <div ref="table" class="directory" tabindex="-1">
      <PermissionBrowser v-model:selected="selectedModule" v-model:keyword="keyword" v-model:size="size"
        :modules="modules" :matches="matches" :filtered="searching || !!selectedModule" :expand="searching"
        :page="result.number" :total="result.total" :disabled="busy || loading || !!grant" :remote="paginated"
        :simple="paginated" @page="localPage = $event" @reset="resetFilters">
        <template #filters>
          <el-select id="permission-status" v-model="status" class="status" aria-label="功能状态" placeholder="全部状态">
            <el-option value="" label="全部状态" />
            <el-option value="true" label="启用" />
            <el-option value="false" label="停用" />
          </el-select>
        </template>
        <template #default="{ showCode }">
          <el-scrollbar ref="scroll" class="table-scroll" always max-height="max(330px, calc(100dvh - 380px))"
            :tabindex="0" role="region" aria-label="全局权限清单">
            <table v-if="result.groups.length" aria-label="全局权限设置">
              <thead><tr>
                <th v-if="showModule" scope="col" class="origin">所属模块</th>
                <th scope="col">权限及用途</th>
                <th v-for="column in columns" :key="column.field" scope="col" class="policy">{{ column.title }}</th>
              </tr></thead>
              <tbody v-for="group in result.groups" :key="group.module">
                <tr v-for="(row, index) in group.items" :key="row.id" :data-module="group.module" :data-row="row.id">
                  <th v-if="!index && showModule" class="origin" :rowspan="group.items.length" scope="rowgroup">
                    {{ group.module }}
                  </th>
                  <th scope="row">
                    <span v-if="showModule" class="inline-origin">{{ group.module }} · </span>
                    <strong>{{ row.name }}</strong> <span class="kind">{{ permissionMeta(row.code).kind }}</span>
                    <code v-if="showCode(row.code)">{{ row.code }}</code>
                    <p v-if="permissionDescription(row)" class="description">{{ permissionDescription(row) }}</p>
                  </th>
                  <td v-for="column in columns" :key="column.field" :data-field="column.field">
                    <span class="caption">{{ column.title }}</span>
                    <el-switch v-if="row[column.mutable] && auth.has(column.action)"
                      :model-value="row[column.field]" :aria-label="row.name + column.title" :disabled="busy || loading || !!grant || (column.field === 'enabled' && desk.blocked(statusPath(row)))"
                      :before-change="() => { change(row, column); return false; }" />
                    <span v-if="row[column.mutable]">{{ row[column.field] ? column.yes : column.no }}</span>
                    <span v-else-if="permissionMeta(row.code).kind !== '未分类' && row[column.field] === (column.field !== 'delegable')">{{ column.reason }}</span>
                    <span v-else>{{ row[column.field] ? column.yes : column.no }}（固定）</span>
                  </td>
                </tr>
              </tbody>
            </table>
            <p v-else-if="!error" class="empty" role="status">
              {{ loading ? "正在读取权限目录…" : !directory ? "尚未取得权限目录" : directory.total ? "没有匹配的权限，请调整筛选条件。" : "暂无权限" }}
            </p>
          </el-scrollbar>
        </template>
      </PermissionBrowser>
    </div>
    <p v-if="directory" class="footnote">账户保护会限制普通管理员修改相关账户的资料、启停账户和重置密码。</p>
  </AdminList>
</template>

<style scoped>
.conflict { color: var(--el-text-color-primary); overflow-wrap: anywhere; }
.guide, .footnote { color: var(--el-text-color-regular); font-size: 14px; line-height: 1.6; }
.guide { margin-bottom: 16px; }
.guide strong { color: var(--el-text-color-primary); }
.footnote { font-size: 13px; margin-top: 12px; }
.status { width: 120px; }
.table-scroll { container-type: inline-size; height: auto; }
table { width: 100%; border-spacing: 0; border-collapse: separate; table-layout: fixed; color: var(--el-text-color-regular); font-size: 14px; line-height: 1.55; }
td, th { text-align: left; overflow-wrap: anywhere; padding: 9px 12px; border-bottom: 1px solid var(--el-border-color-lighter); }
th { font-weight: 400; }
thead th { font-weight: 600; color: var(--el-text-color-secondary); position: sticky; top: 0; z-index: 1; background: var(--el-bg-color); }
.origin { width: 112px; vertical-align: top; }
tbody .origin { padding-top: 11px; }
.policy { width: 146px; }
td :deep(.el-switch__input) { scroll-margin-top: 50px; }
tbody tr:hover { background: var(--el-fill-color-light); }
strong { font-weight: 600; color: var(--el-text-color-primary); }
code, .kind { font-size: 12px; margin-left: 6px; }
.kind { white-space: nowrap; }
.description { margin-top: 2px; font-size: 13px; }
.el-switch { margin-right: 8px; }
.caption, .inline-origin { display: none; }
.empty { padding: 24px 0; text-align: center; }
@container (max-width: 950px) {
  .policy { width: 126px; }
  .origin { width: 84px; }
  td, th { padding-inline: 8px; }
  tr > :last-child { padding-right: 12px; }
}
@container (max-width: 760px) {
  thead { display: none; }
  table, tbody, th { display: block; }
  tr { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); border-bottom: 1px solid var(--el-border-color-light); padding: 6px 0; }
  td, th { padding: 4px; border: 0; }
  th { grid-column: 1 / -1; padding-right: 12px; }
  .origin { display: none; }
  .inline-origin { display: inline; }
  .caption { display: block; font-size: 12px; }
  .el-switch { margin-right: 4px; }
}
@container (max-width: 390px) {
  td { grid-column: 1 / -1; display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .caption { min-width: 70px; font-size: 13px; }
}
</style>
