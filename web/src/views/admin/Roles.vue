<script setup lang="ts">
import { computed, ref, shallowRef, watch } from "vue";
import GrantDialog from "./GrantDialog.vue";
import { ElMessage } from "element-plus";
import { checkRole } from "../../api/input";
import { role, type Role } from "../../api/administration";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import RolePermissions from "./RolePermissions.vue";
import { useCreation, usePage, useOperation } from "./useAdministration";

const auth = useAuthStore();
const receipt = useCreation("role:create");
const createdRole = shallowRef<Role>();
const grantRole = shallowRef<Role>();
const canConfigure = computed(() => auth.has("role:read") && auth.has("role:permission:manage"));
const { rows, total, number, size, loading, error, load } = usePage("/admin/roles", role);
const action = ref("");
const canOperate = () => auth.has("role:read") && auth.has(action.value);
const { busy, run, error: operationError } = useOperation(canOperate);
const editing = ref(false);
const selected = shallowRef<Role | null>(null);
const assignment = shallowRef<Role | null>(null);
watch([() => auth.account?.userId, canConfigure], () => {
  assignment.value = null;
  createdRole.value = undefined;
}, { flush: "sync" });
watch(canOperate, valid => {
  if (!valid) {
    editing.value = false;
    selected.value = null;
    operationError.value = "";
  }
}, { flush: "sync" });
watch(receipt, text => { if (!text) createdRole.value = undefined; }, { flush: "sync" });
watch(() => auth.has("role:enable"), valid => { if (!valid) grantRole.value = undefined; }, { flush: "sync" });
const code = ref("");
const name = ref("");
const description = ref("");
function edit(row: Role | null) {
  action.value = row ? "role:update" : "role:create";
  if (!canOperate()) return;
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
      if (auth.has("role:create")) {
        receipt.value = `角色已创建　${created.name}（${created.code}，ID ${created.id}）`;
        if (canConfigure.value && !created.protectedRole) createdRole.value = created;
      }
    }
    editing.value = false;
    await load(target ? number.value : 1, undefined, true);
  });
}
function status(row: Role) {
  action.value = row.enabled ? "role:disable" : "role:enable";
  const path = `/admin/roles/${row.id}/status`;
  if (!row.enabled) {
    grantRole.value = row;
    return;
  }
  void run(async () => {
    await auth.requests.write("put", path, { enabled: false });
    ElMessage.success("角色已停用");
    await auth.refreshContext();
    await load(number.value, undefined, true);
  }, `确认停用角色「${row.name}」（${row.code}）？所有成员将失去此角色提供的权限，原有分配保留。`, `/admin/roles/${row.id}/disable-impact`);
}
</script>

<template>
  <GrantDialog v-if="grantRole" :path="'/admin/roles/' + grantRole.id + '/status'" action="启用角色"
    @close="grantRole = undefined" @reload="load(number, undefined, $event)" />
  <AdminList title="角色管理" v-bind="{ loading, error, number, size, total }" @load="load">
    <template #action><el-button v-if="auth.has('role:create')" type="primary" :disabled="busy" @click="edit(null)">创建角色</el-button></template>
    <el-alert v-if="receipt && auth.has('role:create')" type="success" class="created" @close="receipt = ''">
      <template #title>
        <span>{{ receipt }}</span>
        <el-button v-if="createdRole && canConfigure" :disabled="busy" type="primary" plain
          @click="assignment = createdRole">继续配置权限</el-button>
        <span v-else>请由有权人员继续配置权限。</span>
      </template>
    </el-alert>
    <el-table :data="rows" row-key="id" :empty-text="loading ? '读取中…' : error ? '尚未取得列表' : '暂无角色'">
      <el-table-column label="角色名称" min-width="130"><template #default="{ row }">
        {{ row.name }} <el-tag v-if="row.protectedRole" size="small">受保护</el-tag>
      </template></el-table-column>
      <el-table-column prop="code" label="编码" min-width="140" />
      <el-table-column label="角色职责" min-width="160"><template #default="{ row }">
        {{ row.description || "未填写" }}
      </template></el-table-column>
      <el-table-column label="状态" width="80"><template #default="{ row }">{{ row.enabled ? "启用" : "停用" }}</template></el-table-column>
      <el-table-column v-if="auth.has('role:update') || auth.has('role:enable') || auth.has('role:disable') || auth.has('role:permission:manage')" label="操作" min-width="200"><template #default="{ row }">
        <el-button v-if="auth.has('role:permission:manage')" link type="primary" :disabled="busy" @click="assignment = row">{{ row.protectedRole ? "查看权限" : "配置权限" }}</el-button>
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
      <el-form-item label="角色职责" for="role-description"><el-input id="role-description" v-model="description" type="textarea" placeholder="选填，说明适用人员、负责事项和职责边界" /></el-form-item>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button :disabled="busy" @click="editing = false">取消</el-button>
        <el-button native-type="submit" type="primary" :loading="busy">保存</el-button>
      </div>
    </el-form>
  </el-dialog>
  <RolePermissions v-if="assignment && canConfigure" :key="assignment.id" :target="assignment" @close="assignment = null" />
</template>

<style scoped>
.created :deep(.el-alert__title) { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; padding-right: 20px; color: var(--el-text-color-primary); overflow-wrap: anywhere; }
.form-actions { display: flex; justify-content: flex-end; }
</style>
