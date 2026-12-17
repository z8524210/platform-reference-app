<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import GrantDialog from "./GrantDialog.vue";
import { ElMessage } from "element-plus";
import { useMediaQuery } from "@vueuse/core";
import { catalogText, checkRole, strip } from "../../api/input";
import { role, type Role } from "../../api/administration";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import RolePermissions from "./RolePermissions.vue";
import { feedback, useCreation, usePage, useOperation } from "./useAdministration";

import { useGrantDesk } from "../../store/grantDesk";
const desk = useGrantDesk();
const auth = useAuthStore();
const receipt = useCreation("role:create");
const createdRole = shallowRef<Role>();
const grantRole = shallowRef<Role>();
const narrow = useMediaQuery("(max-width: 760px)");
const canRead = computed(() => auth.has("role:read"));
const canConfigure = computed(() => canRead.value && auth.has("role:permission:manage"));
const { rows, total, number, size, loading, error, load: loadPage, reset } = usePage("/admin/roles", role, false);
const keyword = ref("");
const applied = ref("");
const draft = computed(() => strip(keyword.value) !== applied.value);
const inputError = ref("");
const lastPage = computed(() => Math.max(1, Math.ceil(total.value / size)));
// 请求期间不展示上次查询的总数，也不让分页器因临时的空列表自动跳页。
const visibleTotal = computed(() =>
  loading.value || error.value || number.value > lastPage.value ? undefined : total.value);
const emptyText = computed(() => {
  if (loading.value) return "读取中…";
  if (error.value) return "尚未取得列表";
  if (total.value) return "角色列表已变化，请刷新后核对。";
  return applied.value ? "未找到匹配的角色，请调整关键词或重置。" : "暂无角色";
});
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
watch(canOperate, valid => { if (!valid) grantRole.value = undefined; }, { flush: "sync" });
const code = ref("");
const name = ref("");
const description = ref("");

// 旧请求由 usePage 取消。这里另核对本次查询是否仍有效，避免旧页的纠正读取抢占新查询。
let request = 0;
let disposed = false;
async function load(current: number, afterSave = false) {
  if (disposed || !canRead.value) return;
  const sequence = ++request;
  const criteria: Record<string, string> = {};
  if (applied.value) criteria.keyword = applied.value;
  await loadPage(current, criteria, afterSave);
  // 改名后原末页可能消失。只补读一次，全部移出时无需重新查询。
  if (sequence === request && !error.value && current > lastPage.value) {
    if (total.value) await loadPage(lastPage.value, criteria, afterSave);
    else number.value = 1;
  }
  if (sequence === request && afterSave && error.value) {
    error.value = "本次已保存，角色列表刷新失败，请勿重复提交。" + error.value;
  }
}
function search() {
  if (busy.value || !canRead.value) return;
  try {
    applied.value = catalogText(keyword.value, "角色检索关键词", 120, true);
  } catch (cause) {
    inputError.value = feedback(cause);
    return;
  }
  keyword.value = applied.value;
  inputError.value = "";
  void load(1);
}
function resetSearch() {
  keyword.value = "";
  search();
}
onMounted(() => { void load(1); });
onBeforeUnmount(() => { disposed = true; request++; });
watch([() => auth.account?.userId, canRead], () => {
  request++;
  reset();
  number.value = 1;
  keyword.value = applied.value = inputError.value = "";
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
    await load(target ? number.value : 1, true);
  });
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
watch(desk.revision, next => {
  if (next?.target.resource.startsWith("/admin/roles/") && canRead.value) void load(number.value, next.saved);
});
</script>

<template>
  <GrantDialog v-if="grantRole" :path="statusPath(grantRole)" :withdraw="grantRole.enabled"
    :label="grantRole.name + '（' + grantRole.code + '）' + (grantRole.enabled ? '' : ' · 已停用')"
    :blocked="loading || !canOperate() || !validStatus"
    @close="grantRole = undefined" @reload="load(number, $event)">
    <p v-if="grantRole.enabled">所有成员将失去此角色提供的权限，原有分配保留。</p>
  </GrantDialog>
  <AdminList title="角色管理" v-bind="{ loading, error, number, size }" :total="visibleTotal" @load="load">
    <template #action><el-button v-if="auth.has('role:create')" type="primary" :disabled="busy" @click="edit(null)">创建角色</el-button></template>
    <el-form class="role-search" @submit.prevent="search">
      <el-input id="role-keyword" v-model="keyword" aria-label="角色名称或编码" placeholder="角色名称或编码"
        clearable :disabled="busy" @input="inputError = ''" />
      <div>
        <el-button native-type="submit" type="primary" :disabled="busy">查询</el-button>
        <el-button :disabled="busy" @click="resetSearch">重置</el-button>
      </div>
    </el-form>
    <p v-if="inputError" class="role-input-error" role="alert">{{ inputError }}</p>
    <p v-if="applied || draft" class="role-search-summary" role="status">
      {{ applied ? '当前筛选「' + applied + '」' : '当前未筛选' }}{{ draft ? '，新输入尚未查询。' : '' }}
    </p>
    <el-alert v-if="receipt && auth.has('role:create')" type="success" class="created" @close="receipt = ''">
      <template #title>
        <span>{{ receipt }}</span>
        <el-button v-if="createdRole && canConfigure" :disabled="busy" type="primary" plain
          @click="assignment = createdRole">继续配置权限</el-button>
        <span v-else>请由有权人员继续配置权限。</span>
      </template>
    </el-alert>
    <el-table :data="rows" row-key="id" :empty-text="emptyText">
      <el-table-column label="角色名称" min-width="130"><template #default="{ row }">
        {{ row.name }} <el-tag v-if="row.protectedRole" size="small">受保护</el-tag>
        <template v-if="narrow">
          <span class="role-detail">{{ row.code }} · {{ row.enabled ? "启用" : "停用" }}</span>
          <span class="role-detail">{{ row.description || "职责未填写" }}</span>
        </template>
      </template></el-table-column>
      <el-table-column v-if="!narrow" prop="code" label="编码" min-width="140" />
      <el-table-column v-if="!narrow" label="角色职责" min-width="160"><template #default="{ row }">
        {{ row.description || "未填写" }}
      </template></el-table-column>
      <el-table-column v-if="!narrow" label="状态" width="80"><template #default="{ row }">{{ row.enabled ? "启用" : "停用" }}</template></el-table-column>
      <el-table-column v-if="auth.has('role:update') || auth.has('role:enable') || auth.has('role:disable') || auth.has('role:permission:manage')" label="操作" :min-width="narrow ? 120 : 200"><template #default="{ row }">
        <el-button v-if="auth.has('role:permission:manage')" link type="primary" :disabled="busy" @click="assignment = row">{{ row.protectedRole ? "查看权限" : "配置权限" }}</el-button>
        <el-button v-if="!row.protectedRole && auth.has('role:update')" link type="primary" :disabled="busy" @click="edit(row)">编辑</el-button>
        <el-button v-if="!row.protectedRole && auth.has(row.enabled ? 'role:disable' : 'role:enable')" link :disabled="busy || !!grantRole || desk.blocked(statusPath(row))" @click="status(row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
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
.role-search { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 16px; }
.role-search .el-input { width: min(100%, 280px); }
.role-search-summary, .role-input-error { margin: 0 0 12px; font-size: 14px; overflow-wrap: anywhere; }
.role-input-error { color: var(--el-color-danger); }
.role-detail { display: block; color: var(--el-text-color-regular); font-size: 13px; overflow-wrap: anywhere; }
.created :deep(.el-alert__title) { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; padding-right: 20px; color: var(--el-text-color-primary); overflow-wrap: anywhere; }
.form-actions { display: flex; justify-content: flex-end; }
</style>
