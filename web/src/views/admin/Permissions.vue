<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { ElOption, ElSelect } from "element-plus";
import GrantDialog from "./GrantDialog.vue";
import type { Permission } from "../../api/administration";
import {
  loadPermissionDirectory, matchesPermission, permissionDescription, permissionMeta,
  permissionPageSize, type PermissionDirectory
} from "../../api/permissionDirectory";
import { permissionGroups } from "../../api/rolePermissions";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import { feedback, useOperation } from "./useAdministration";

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
const { busy, error: conflict, run } = useOperation(canOperate);
const grant = shallowRef<Permission>();
const receipt = ref("");
const directory = shallowRef<PermissionDirectory>();
const loading = ref(false);
const error = ref("");
const keyword = ref("");
const selectedModule = ref("");
const status = ref("");
const collapsed = ref(new Set<string>());
const pageNumber = computed(() => directory.value?.number ?? 1);
const paginated = computed(() => directory.value?.complete === false);
const modules = computed(() => permissionGroups(directory.value?.rows ?? []).map(group => group.module));
const results = computed(() => (directory.value?.rows ?? []).filter(row =>
  paginated.value || (matchesPermission(row, keyword.value, selectedModule.value) &&
    (!status.value || String(row.enabled) === status.value))));
const groups = computed(() => permissionGroups(results.value));

function resetFilters() {
  keyword.value = "";
  selectedModule.value = "";
  status.value = "";
}

// 任一筛选都展示全部命中项。清空条件后恢复原本折叠的组。
const filtering = computed(() => !!(keyword.value.trim() || selectedModule.value || status.value));
function toggle(module: string) {
  if (collapsed.value.has(module)) collapsed.value.delete(module);
  else collapsed.value.add(module);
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
    // 启用冲突后的刷新只允许仍匹配当前目标的确认继续，不能把旧预览套给其他权限。
    const target = grant.value;
    if (target && !data.rows.some(row => row.id === target.id && row.code === target.code &&
      row.name === target.name && !row.enabled && row.statusMutable)) {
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
  collapsed.value.clear();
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
    ? "所有角色（包括系统管理员）都将失去这项功能，原有绑定保留。"
    : "符合条件的原有绑定将恢复生效。";
  if (field === "delegable") return row.delegable
    ? "已有绑定须先解除，停用的角色也需要处理。"
    : "系统管理员可将它分配给普通角色。不会自动授予任何人。";
  return "账户保护会限制普通管理员修改资料、启停账户和重置密码，不改变业务权限。" +
    (row.sensitive ? "取消后，没有其他受保护权限的账户将失去这项保护。" : "开启保护无法消除此前密码泄漏的风险。");
}
function subject(row: Permission) {
  return `${row.name}（${row.code}）`;
}

// 刷新后行可能因筛选消失，焦点回到同组或结果提示，避免误按相邻项。
const table = ref<HTMLElement>();
async function restoreFocus(row: Permission, column: Column) {
  await nextTick();
  if (!reader.value || !table.value || grant.value) return;
  const target = table.value.querySelector<HTMLElement>(`[data-row="${row.id}"] [data-field="${column.field}"] input`) ??
    table.value.querySelector<HTMLElement>(`[data-group="${permissionMeta(row.code).module}"]:enabled`) ?? table.value;
  target.focus({ preventScroll: true });
  if (target !== table.value) target.scrollIntoView({ block: "nearest" });
}
async function change(row: Permission, column: Column) {
  if (busy.value || loading.value || grant.value || !row[column.mutable]) return;
  action.value = column.action;
  if (!canOperate()) return;
  receipt.value = conflict.value = "";
  const field = column.field;
  const current = row[field];
  const globalStatus = field === "enabled";
  if (globalStatus && !current) {
    grant.value = row;
    return;
  }
  const body = globalStatus ? { enabled: !current } :
    { [field === "delegable" ? "delegable" : "additionalSensitive"]: !current, expected: current };
  const owner = reader.value;
  const transition = `${column.title}从「${current ? column.yes : column.no}」改为「${current ? column.no : column.yes}」`;
  await run(async () => {
    if (!canOperate() || reader.value !== owner || !directory.value?.rows.includes(row)) return;
    let saved = false;
    try {
      await auth.requests.write("put", `/admin/permissions/${row.id}/${globalStatus ? "status" : "policy"}`, body);
      saved = true;
      if (reader.value === owner && canOperate()) receipt.value = `「${subject(row)}」${transition}，已保存。`;
    } finally {
      if (!disposed && reader.value === owner) await auth.refreshContext();
      if (reader.value === owner) await load(pageNumber.value, saved);
    }
  }, {
    title: globalStatus ? "全局停用" : "调整全局权限策略",
    question: `确认将「${subject(row)}」的${transition}？${impact(row, field)}`,
    confirmButtonText: "确认"
  }, globalStatus && row.code.startsWith("warehouse:") ? `/admin/permissions/${row.id}/disable-impact` : undefined);
  if (reader.value === owner) await restoreFocus(row, column);
}
</script>

<template>
  <GrantDialog v-if="grant" :path="`/admin/permissions/${grant.id}/status`" action="启用权限"
    :blocked="loading || !canOperate()"
    @close="grant = undefined" @reload="saved => load(pageNumber, saved)">
    <p>全局状态从停用改为启用。{{ impact(grant, 'enabled') }}</p>
  </GrantDialog>
  <AdminList title="权限目录" :loading="loading" :error="error" :number="pageNumber" :size="permissionPageSize"
    :total="paginated ? directory?.total : undefined" @load="number => !busy && !grant && load(number)">
    <p class="guide"><strong>设置影响所有角色。</strong>只调整一个角色，请到「角色管理」选择「配置权限」。</p>
    <el-alert v-if="conflict" :title="conflict" type="warning" show-icon class="conflict" @close="conflict = ''" />
    <el-alert v-if="receipt && !error" :title="receipt" type="success" @close="receipt = ''" />
    <el-alert v-if="paginated" type="info" :closable="false"
      title="目录超过 100 项，请按页浏览和办理。全目录搜索、筛选和统计暂不可用。" />
    <div v-else class="filters">
      <el-input id="permission-keyword" v-model="keyword" aria-label="搜索权限" clearable placeholder="搜索权限名称、编码或模块" />
      <el-select id="permission-module" v-model="selectedModule" aria-label="业务模块" placeholder="全部模块">
        <el-option value="" label="全部模块" />
        <el-option v-for="module in modules" :key="module" :label="module" :value="module" />
      </el-select>
      <el-select id="permission-status" v-model="status" aria-label="功能状态" placeholder="全部状态">
        <el-option value="" label="全部状态" />
        <el-option value="true" label="启用" />
        <el-option value="false" label="停用" />
      </el-select>
      <el-button :disabled="!filtering" @click="resetFilters">清空筛选</el-button>
      <span v-if="directory" class="count" aria-live="polite">{{ filtering ? '匹配 ' + results.length + ' / ' : '共 ' }}{{ directory.total }} 项</span>
    </div>
    <div ref="table" class="directory" tabindex="-1">
      <table v-if="groups.length" aria-label="全局权限设置">
        <thead><tr>
          <th scope="col">权限名称与编码</th>
          <th v-for="column in columns" :key="column.field" scope="col">{{ column.title }}</th>
          <th scope="col">业务说明</th>
        </tr></thead>
        <tbody v-for="group in groups" :key="group.module">
          <tr><th colspan="5" scope="rowgroup" class="group">
            <span v-if="filtering" class="group-label">{{ group.module }} <small>{{ group.items.length }} 项</small></span>
            <button v-else type="button" :data-group="group.module" :aria-expanded="!collapsed.has(group.module)"
              @click="toggle(group.module)">
              <span aria-hidden="true">{{ collapsed.has(group.module) ? '▸' : '▾' }}</span>
              {{ group.module }} <small>{{ group.items.length }} 项</small>
            </button>
          </th></tr>
          <template v-if="filtering || !collapsed.has(group.module)">
            <tr v-for="row in group.items" :key="row.id" :data-module="group.module" :data-row="row.id">
              <th scope="row">
                {{ row.name }} <span class="kind">{{ permissionMeta(row.code).kind }}</span>
                <code>{{ row.code }}</code>
              </th>
              <td v-for="column in columns" :key="column.field" :data-field="column.field">
                <span class="caption">{{ column.title }}</span>
                <el-switch v-if="row[column.mutable] && auth.has(column.action)"
                  :model-value="row[column.field]" :aria-label="row.name + column.title" :disabled="busy || loading || !!grant"
                  :before-change="() => { change(row, column); return false; }" />
                <span v-if="row[column.mutable]">{{ row[column.field] ? column.yes : column.no }}</span>
                <span v-else-if="permissionMeta(row.code).kind !== '未分类' && row[column.field] === (column.field !== 'delegable')">{{ column.reason }}</span>
                <span v-else>{{ row[column.field] ? column.yes : column.no }}（固定）</span>
              </td>
              <td class="description">{{ permissionDescription(row) || '—' }}</td>
            </tr>
          </template>
        </tbody>
      </table>
      <p v-else-if="!error" class="empty" role="status">
        {{ loading ? "正在读取权限目录…" : !directory ? "尚未取得权限目录" : directory.total ? "没有匹配的权限，请调整筛选条件。" : "暂无权限" }}
      </p>
    </div>
    <p v-if="directory" class="footnote">账户保护会限制普通管理员修改相关账户的资料、启停账户和重置密码。</p>
  </AdminList>
</template>

<style scoped>
.conflict { color: var(--el-text-color-primary); overflow-wrap: anywhere; }
.guide, .filters, .footnote { color: var(--el-text-color-regular); font-size: 14px; line-height: 1.6; }
.guide strong { color: var(--el-text-color-primary); }
.footnote { font-size: 13px; margin-top: 12px; }
.filters { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin: 14px 0; }
.filters .el-input { width: min(100%, 320px); }
.filters .el-select { width: 132px; }
.count { margin-left: auto; font-size: 13px; }
.directory { container-type: inline-size; }
table { width: 100%; table-layout: fixed; color: var(--el-text-color-regular); font-size: 14px; line-height: 1.55; }
td, th { text-align: left; overflow-wrap: anywhere; padding: 10px; border-bottom: 1px solid var(--el-border-color-lighter); }
th { font-weight: 500; color: var(--el-text-color-primary); }
thead th { width: 14%; color: var(--el-text-color-regular); }
thead th:first-child { width: 26%; }
thead th:last-child { width: 32%; }
.group { padding: 0; background: var(--el-fill-color-light); }
.group-label, .group button { display: block; text-align: left; font-weight: 600; width: 100%; padding: 8px 10px; }
.group button { background: transparent; border: 0; color: inherit; cursor: pointer; }
.group button:hover { color: var(--el-color-primary-dark-2); background: var(--el-fill-color); }
tbody tr:hover { background: var(--el-fill-color-lighter); }
code, small { display: block; font-weight: 400; color: var(--el-text-color-regular); font-size: 12px; }
.group small, .kind { display: inline; margin-left: 6px; }
.kind { font-size: 12px; color: var(--el-text-color-regular); white-space: nowrap; }
.el-switch { margin-right: 8px; }
.caption { display: none; }
.empty { padding: 24px 0; text-align: center; }
@container (max-width: 800px) {
  thead { display: none; }
  table, tbody, th { display: block; }
  tr { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
  td, th { padding: 6px; border: 0; }
  th, .description { grid-column: 1 / -1; }
  .description { border-bottom: 1px solid var(--el-border-color-light); padding-bottom: 12px; }
  .caption { display: block; font-size: 12px; }
}
@container (max-width: 400px) {
  td { grid-column: 1 / -1; display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .el-switch { margin-right: 0; }
}
@media (max-width: 760px) {
  .filters .el-input { width: 100%; }
  .filters .el-select { flex: 1 1 40%; }
}
</style>
