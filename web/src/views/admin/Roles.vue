<script setup lang="ts">
import { ref, shallowRef } from "vue";
import GrantDialog from "./GrantDialog.vue";
import { ElMessage } from "element-plus";
import { checkRole } from "../../api/input";
import { role, type Role } from "../../api/administration";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import Assignments from "./Assignments.vue";
import { useCreation, usePage, useOperation } from "./useAdministration";

const auth = useAuthStore();
const receipt = useCreation("role:create");
const grantPath = ref("");
const { rows, total, number, size, loading, error, load } = usePage("/admin/roles", role);
const { busy, run, error: operationError } = useOperation();
const editing = ref(false);
const selected = shallowRef<Role | null>(null);
const assignment = shallowRef<Role | null>(null);
const code = ref("");
const name = ref("");
const description = ref("");
function edit(row: Role | null) {
  receipt.value = "";
  operationError.value = "";
  selected.value = row;
  code.value = row?.code ?? "";
  name.value = row?.name ?? "";
  description.value = row?.description ?? "";
  editing.value = true;
}
function save() {
  void run(async () => {
    const target = selected.value;
    const data = { name: name.value, description: description.value || null };
    checkRole(data.name, description.value, target ? undefined : code.value);
    if (target) {
      await auth.requests.write("put", `/admin/roles/${target.id}`, data);
      ElMessage.success("角色已保存");
    } else {
      const created = role(await auth.requests.write("post", "/admin/roles", { ...data, code: code.value }));
      if (auth.has("role:create")) receipt.value = `角色已创建 · ${created.code}（ID ${created.id}）。`;
    }
    editing.value = false;
    await load(target ? number.value : 1, undefined, true);
  });
}
function status(row: Role) {
  const path = `/admin/roles/${row.id}/status`;
  if (!row.enabled) {
    grantPath.value = path;
    return;
  }
  void run(async () => {
    await auth.requests.write("put", path, { enabled: false });
    ElMessage.success("角色已停用");
    await auth.refreshContext();
    await load();
  }, `确认停用角色「${row.name}」？已获授该角色的用户会受到影响。`, `/admin/roles/${row.id}/disable-impact`);
}
</script>

<template>
  <GrantDialog v-if="grantPath" :path="grantPath" action="启用角色" @close="grantPath = ''" @reload="load()" />
  <AdminList title="角色管理" v-bind="{ loading, error, number, size, total }" @load="load">
    <template #action><el-button v-if="auth.has('role:create')" type="primary" :disabled="busy" @click="edit(null)">创建角色</el-button></template>
    <el-alert v-if="receipt && auth.has('role:create')" type="success" :title="receipt" @close="receipt = ''" />
    <el-table :data="rows" row-key="id" :empty-text="loading ? '读取中…' : error ? '尚未取得列表' : '暂无角色'">
      <el-table-column label="角色名称" min-width="130"><template #default="{ row }">
        {{ row.name }} <el-tag v-if="row.protectedRole" size="small">受保护</el-tag>
      </template></el-table-column>
      <el-table-column prop="code" label="编码" min-width="140" />
      <el-table-column prop="description" label="说明" min-width="160" />
      <el-table-column label="状态" width="80"><template #default="{ row }">{{ row.enabled ? "启用" : "停用" }}</template></el-table-column>
      <el-table-column v-if="auth.has('role:update') || auth.has('role:enable') || auth.has('role:disable') || auth.has('role:permission:manage')" label="操作" min-width="200"><template #default="{ row }">
        <el-button v-if="auth.has('role:permission:manage')" link type="primary" :disabled="busy" @click="assignment = row">权限分配</el-button>
        <el-button v-if="!row.protectedRole && auth.has('role:update')" link type="primary" :disabled="busy" @click="edit(row)">编辑</el-button>
        <el-button v-if="!row.protectedRole && auth.has(row.enabled ? 'role:disable' : 'role:enable')" link :disabled="busy" @click="status(row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
      </template></el-table-column>
    </el-table>
  </AdminList>
  <el-dialog :model-value="editing" :title="selected ? '编辑角色' : '创建普通角色'" width="480px" class="admin-dialog"
    destroy-on-close :close-on-click-modal="false" :before-close="() => { if (!busy) editing = false; }">
    <el-form label-position="top" @submit.prevent="save">
      <el-form-item label="角色编码" for="role-code" required><el-input id="role-code" v-model="code" placeholder="小写字母开头，最多80位，可含数字、下划线和短横线" required :disabled="!!selected" /></el-form-item>
      <el-form-item label="角色名称" for="role-name" required><el-input id="role-name" v-model="name" required /></el-form-item>
      <el-form-item label="说明" for="role-description"><el-input id="role-description" v-model="description" type="textarea" /></el-form-item>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <el-button :disabled="busy" @click="editing = false">取消</el-button><el-button native-type="submit" type="primary" :loading="busy">保存</el-button>
    </el-form>
  </el-dialog>
  <Assignments v-if="assignment" :key="assignment.id" :target="assignment" @close="assignment = null" />
</template>
