<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from "vue";
import GrantDialog from "./GrantDialog.vue";
import { roleSuspensionNotice } from "../../api/accountImpact";
import { ElMessage } from "element-plus";
import { useElementSize } from "@vueuse/core";
import { checkRoleName, checkRoleCode, checkRoleDescription } from "../../api/input";
import { AuthError } from "../../api/feedback";
import FormField from "../FormField.vue";
import { useFieldErrors } from "../useFieldErrors";
import { role, type Role } from "../../api/administration";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import RolePermissions from "./RolePermissions.vue";
import RoleSearch from "./RoleSearch.vue";
import { useRoleSearch } from "./useRoleSearch";
import { useCreation, usePage, useOperation } from "./useAdministration";

import { useGrantDesk } from "../../store/grantDesk";
const desk = useGrantDesk();
const auth = useAuthStore();
const receipt = useCreation("role:create");
const createdRole = shallowRef<Role>();
const grantRole = shallowRef<Role>();
const panel = ref<HTMLElement>();
const { width } = useElementSize(panel);
const narrow = computed(() => width.value < 710);
const canRead = computed(() => auth.has("role:read"));
const canConfigure = computed(() => canRead.value && auth.has("role:permission:manage"));
const { rows, number, size, loading, error, load, reset, applied, search, visibleTotal, emptyText } =
  useRoleSearch(usePage("/admin/roles", role, false), canRead);
const action = ref("");
const canOperate = () => auth.has("role:read") && auth.has(action.value);
const { busy, run, error: operationError } = useOperation(canOperate, undefined, true);
const { errors, clearErrors, clearField, setError, validate } = useFieldErrors();
const uncertain = ref(false);
const lookup = ref(0);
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
watch(canOperate, valid => { if (!valid) grantRole.value = undefined; }, { flush: "sync" });
const code = ref("");
const name = ref("");
const description = ref("");

onMounted(() => { void load(1); });
watch([() => auth.account?.userId, canRead], () => {
  reset();
  receipt.value = "";
  grantRole.value = undefined;
  editing.value = false;
  selected.value = null;
  code.value = name.value = description.value = "";
  operationError.value = "";
}, { flush: "sync" });

function edit(row: Role | null) {
  action.value = row ? "role:update" : "role:create";
  if (!canOperate()) return;
  receipt.value = "";
  clearErrors();
  uncertain.value = false;
  operationError.value = "";
  selected.value = row;
  code.value = row?.code ?? "";
  name.value = row?.name ?? "";
  description.value = row?.description ?? "";
  editing.value = true;
}
function save() {
  if (!editing.value || uncertain.value || busy.value || !canOperate()) return;
  operationError.value = "";
  const target = selected.value;
  if (!validate({
    "role-name": () => checkRoleName(name.value),
    "role-code": () => { if (!target) checkRoleCode(code.value); },
    "role-description": () => checkRoleDescription(description.value)
  })) return;
  void run(async scope => {
    const data = { name: name.value, description: description.value || null };
    try {
      if (target) {
        await auth.requests.write("put", "/admin/roles/" + target.id, data, scope);
        if (canOperate()) ElMessage.success("角色已保存");
      } else {
        const created = role(await auth.requests.write("post", "/admin/roles", { ...data, code: code.value }, scope));
        if (canOperate()) {
          receipt.value = "角色已创建　" + created.name + "（" + created.code + "，ID " + created.id + "）";
          if (canConfigure.value && !created.protectedRole) createdRole.value = created;
        }
      }
    } catch (cause) {
      if (!scope.current() || !editing.value) return;
      if (cause instanceof AuthError) {
        if (!target && cause.stage === "rejected" && cause.code === "PERMISSION_CONFLICT") {
          return setError("role-code", "角色编码可能已存在。请核对已有角色或换用其他编码。");
        }
        if (cause.stage === "unknown") uncertain.value = true;
      }
      throw cause;
    }
    editing.value = false;
    await load(target ? number.value : 1, true);
  });
}
function reviewRole() {
  if (!canOperate() || busy.value || !uncertain.value) return;
  editing.value = false;
  lookup.value++;
  void search(code.value);
}
const validStatus = computed(() => {
  const target = grantRole.value;
  return target && !target.protectedRole && rows.value.some(row => row.id === target.id && !row.protectedRole &&
    row.code === target.code && row.name === target.name && row.enabled === target.enabled);
});
const statusPath = (row: Role) => "/admin/roles/" + row.id + "/status";
function status(row: Role) {
  action.value = row.enabled ? "role:disable" : "role:enable";
  if (!canOperate() || busy.value || grantRole.value || desk.blocked(statusPath(row))) return;
  grantRole.value = row;
}
desk.onRevision(target => target.resource.startsWith("/admin/roles/"), saved => {
  if (canRead.value) void load(number.value, saved);
});
</script>

<template>
  <GrantDialog v-if="grantRole" :path="statusPath(grantRole)" :withdraw="grantRole.enabled"
    :label="grantRole.name + '（' + grantRole.code + '）' + (grantRole.enabled ? '' : ' · 已停用')"
    :blocked="loading || !canOperate() || !validStatus"
    @close="grantRole = undefined" @reload="load(number, $event)">
    <p v-if="grantRole.enabled">{{ roleSuspensionNotice }}</p>
  </GrantDialog>
  <AdminList title="角色管理" v-bind="{ loading, error, number, size }" :total="visibleTotal" @load="load">
    <template #action><el-button v-if="auth.has('role:create')" type="primary" :disabled="busy" @click="edit(null)">创建角色</el-button></template>
    <RoleSearch v-if="canRead" :key="auth.account?.userId + '-' + lookup" field-id="role-keyword" :applied="applied" :busy="busy" @search="search" />
    <el-alert v-if="receipt && auth.has('role:create')" type="success" class="created" @close="receipt = ''">
      <template #title>
        <span>{{ receipt }}</span>
        <el-button v-if="createdRole && canConfigure" :disabled="busy" type="primary" plain
          @click="assignment = createdRole">继续配置权限</el-button>
        <span v-else>请由有权人员继续配置权限。</span>
      </template>
    </el-alert>
    <div ref="panel">
      <el-table :data="rows" row-key="id" :empty-text="emptyText">
        <el-table-column label="角色名称" min-width="130"><template #default="{ row }">
          <strong class="role-name">{{ row.name }}</strong> <el-tag v-if="row.protectedRole" size="small">受保护</el-tag>
          <template v-if="narrow">
            <span class="role-detail">{{ row.code }} · {{ row.enabled ? "启用" : "停用" }}</span>
            <span v-if="row.description" class="role-detail">{{ row.description }}</span>
          </template>
        </template></el-table-column>
        <el-table-column v-if="!narrow" prop="code" label="编码" min-width="140" />
        <el-table-column v-if="!narrow" label="角色职责" min-width="160"><template #default="{ row }">
          {{ row.description || "—" }}
        </template></el-table-column>
        <el-table-column v-if="!narrow" label="状态" width="80"><template #default="{ row }">
          <el-tag :type="row.enabled ? 'success' : 'info'" size="small">{{ row.enabled ? "启用" : "停用" }}</el-tag>
        </template></el-table-column>
        <el-table-column v-if="auth.has('role:update') || auth.has('role:enable') || auth.has('role:disable') || auth.has('role:permission:manage')" label="操作" :width="narrow ? 116 : 194"><template #default="{ row }">
          <div class="role-actions">
            <el-button v-if="auth.has('role:permission:manage')" link type="primary" :disabled="busy" @click="assignment = row">{{ row.protectedRole ? "查看权限" : "配置权限" }}</el-button>
            <el-button v-if="!row.protectedRole && auth.has('role:update')" link type="primary" :disabled="busy" @click="edit(row)">编辑</el-button>
            <el-button v-if="!row.protectedRole && auth.has(row.enabled ? 'role:disable' : 'role:enable')" link :type="row.enabled ? 'danger' : 'primary'" :disabled="busy || !!grantRole || desk.blocked(statusPath(row))" @click="status(row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
          </div>
        </template></el-table-column>
      </el-table>
    </div>
  </AdminList>
  <el-dialog :model-value="editing" :title="selected ? '编辑角色' : '创建普通角色'" width="480px" class="admin-dialog"
    destroy-on-close :close-on-click-modal="false" :before-close="() => { if (!busy) editing = false; }">
    <el-form novalidate label-position="top" :disabled="busy" @input="clearField" @submit.prevent="save">
      <FormField id="role-name" v-slot="control" label="角色名称" required :error="errors['role-name']">
        <el-input v-bind="control" v-model="name" :disabled="uncertain" placeholder="最多 120 个字符" />
      </FormField>
      <FormField id="role-code" v-slot="control" label="角色编码" required :error="errors['role-code']"
        :hint="selected ? '角色编码创建后不可修改。' : '小写字母开头，可含数字、下划线和短横线。最多 80 位，创建后不可修改。'">
        <el-input v-bind="control" v-model="code" :readonly="!!selected || uncertain" autocapitalize="none" spellcheck="false" />
      </FormField>
      <FormField id="role-description" v-slot="control" label="角色职责" :error="errors['role-description']">
        <el-input v-bind="control" v-model="description" type="textarea" :rows="3" :disabled="uncertain"
          placeholder="选填，说明适用人员、负责事项和职责边界，最多 500 个字符" />
      </FormField>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button :disabled="busy" @click="editing = false">{{ uncertain ? "关闭" : "取消" }}</el-button>
        <el-button v-if="uncertain" type="primary" @click="reviewRole">按编码核对</el-button>
        <el-button v-else native-type="submit" type="primary" :loading="busy">保存</el-button>
      </div>
    </el-form>
  </el-dialog>
  <RolePermissions v-if="assignment && canConfigure" :key="assignment.id" :target="assignment" @close="assignment = null" />
</template>

<style scoped>
.role-name { color: var(--el-text-color-primary); font-weight: 600; overflow-wrap: anywhere; }
.role-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; }
.role-actions .el-button { margin: 0; }
@media (max-width: 760px) {
  .role-actions .el-button { min-height: 36px; }
}
.role-detail { display: block; color: var(--el-text-color-regular); font-size: 13px; overflow-wrap: anywhere; }
.created :deep(.el-alert__title) { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; padding-right: 20px; color: var(--el-text-color-primary); overflow-wrap: anywhere; }
.form-actions { display: flex; justify-content: flex-end; }
</style>
