<script setup lang="ts">
import { ref } from "vue";
import { creationRule } from "../../api/warehouseScope";
import GrantDialog from "./GrantDialog.vue";
import { ElMessage } from "element-plus";
import { permission, type Permission } from "../../api/administration";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import { useOperation, usePage } from "./useAdministration";

const auth = useAuthStore();
const grantPath = ref("");
const { rows, total, number, size, loading, error, load } = usePage("/admin/permissions", permission);
const { busy, error: conflict, run } = useOperation();
// 存量目录可能沿用单范围说明。此处展示当前应用的实际业务条件，不修改平台目录。
const warehouseRules: Record<string, string> = {
  "warehouse:read": "查看本人仓库查看范围内的资料。",
  "warehouse:create": creationRule,
  "warehouse:update": "修改维护范围内的仓库资料和组织归属。",
  "warehouse:status": "启停维护范围内的仓库，停用后保留范围配置。",
  "warehouse:scope:manage": "需系统管理资格和全部仓库查看范围。为其他非系统账户授权，无需仓库维护范围。"
};
const columns = [
  { field: "enabled", title: "功能状态", mutable: "statusMutable", yes: "启用", no: "停用", reason: "保障查询和管理入口" },
  { field: "delegable", title: "允许分配", mutable: "delegationMutable", yes: "允许", no: "禁止", reason: "仅限系统管理角色" },
  { field: "sensitive", title: "账户保护", mutable: "protectionMutable", yes: "保护", no: "普通", reason: "此项权限强制保护" }
] as const;
type Column = typeof columns[number];

function impact(row: Permission, field: Column["field"]) {
  if (field === "enabled") return row.enabled
    ? "所有角色（包括系统管理员）都将失去这项功能，原有绑定保留。"
    : "所有符合授权条件的原有绑定都将恢复生效。";
  if (field === "delegable") return row.delegable
    ? "已有绑定须先解除，停用的角色也需要处理。"
    : "系统管理员可将它分配给普通角色。不会自动授予任何人。";
  return "这会影响普通管理人员对相关账户的资料修改、启停和密码重置，不改变已有业务权限。" +
    (row.sensitive ? "取消后，未配置其他受保护权限的账户将失去这项保护。" : "新增保护无法消除此前的密码泄漏。");
}
function change(row: Permission, column: Column) {
  const field = column.field;
  const current = row[field];
  const status = field === "enabled";
  if (status && !current) {
    grantPath.value = `/admin/permissions/${row.id}/status`;
    return;
  }
  const body = status ? { enabled: !current } :
    { [field === "delegable" ? "delegable" : "additionalSensitive"]: !current, expected: current };
  void run(async () => {
    try {
      await auth.requests.write("put", `/admin/permissions/${row.id}/${status ? "status" : "policy"}`, body);
      ElMessage.success("权限设置已保存");
    } finally {
      await auth.refreshContext();
      await load();
    }
  }, `将「${row.name}」的${column.title}调整为「${current ? column.no : column.yes}」？${impact(row, field)}`,
    status && row.code.startsWith("warehouse:") ? `/admin/permissions/${row.id}/disable-impact` : undefined);
}
</script>

<template>
  <GrantDialog v-if="grantPath" :path="grantPath" action="启用权限" @close="grantPath = ''" @reload="load()" />
  <AdminList title="权限目录" v-bind="{ loading, error, number, size, total }" @load="load">
    <p class="guide">功能状态对所有角色生效。允许分配表示系统管理员可将这项权限授予普通角色。账户保护限制普通管理人员修改资料、启停账户和重置密码。</p>
    <el-alert v-if="conflict" :title="conflict" type="warning" show-icon class="conflict" @close="conflict = ''" />
    <el-table :data="rows" row-key="id" :empty-text="loading ? '读取中…' : error ? '尚未取得权限目录' : '暂无权限'">
      <el-table-column prop="name" label="权限名称" min-width="135" />
      <el-table-column prop="code" label="权限编码" min-width="212" />
      <el-table-column v-for="column in columns" :key="column.field" :label="column.title" min-width="150">
        <template #default="{ row }">
          <el-switch v-if="row[column.mutable] && auth.has(column.field === 'enabled' ? 'permission:status:manage' : 'permission:policy:manage')"
            :model-value="row[column.field]" :aria-label="row.name + column.title" :disabled="busy"
            :before-change="() => { change(row, column); return false; }" />
          <span class="value">{{ row[column.field] ? column.yes : column.no }}</span>
          <small v-if="!row[column.mutable]">{{ column.reason }}</small>
        </template>
      </el-table-column>
      <el-table-column label="业务说明" min-width="190">
        <template #default="{ row }">{{ warehouseRules[row.code] ?? row.description }}</template>
      </el-table-column>
    </el-table>
  </AdminList>
</template>

<style scoped>
.conflict { color: var(--el-text-color-primary); overflow-wrap: anywhere; }
.guide { line-height: 1.7; color: var(--el-text-color-regular); margin-bottom: 16px; }
.el-switch + .value { margin-left: 8px; }
small { display: block; font-size: 12px; color: var(--el-text-color-secondary); }
</style>
