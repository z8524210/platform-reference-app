<script setup lang="ts">
import { permission } from "../../api/administration";
import AdminList from "./AdminList.vue";
import { usePage } from "./useAdministration";

const { rows, total, number, size, loading, error, load } = usePage("/admin/permissions", permission);
const categories: Record<string, string> = { user: "用户管理", role: "角色管理", permission: "权限目录" };
</script>

<template>
  <AdminList title="权限目录" v-bind="{ loading, error, number, size, total }" @load="load">
    <el-table :data="rows" row-key="id" :empty-text="loading ? '读取中…' : '暂无权限'">
      <el-table-column prop="name" label="权限名称" min-width="125" />
      <el-table-column prop="code" label="编码" min-width="185" />
      <el-table-column label="业务分类" width="105"><template #default="{ row }">{{ categories[row.code.split(':')[0]] ?? '其他' }}</template></el-table-column>
      <el-table-column prop="description" label="业务说明" min-width="175" />
      <el-table-column label="状态" width="80"><template #default="{ row }">{{ row.enabled ? "启用" : "停用" }}</template></el-table-column>
      <el-table-column label="委派范围" min-width="150"><template #default="{ row }">{{ row.delegable ? "可授予普通角色" : "不可委派" }}</template></el-table-column>
    </el-table>
  </AdminList>
</template>
