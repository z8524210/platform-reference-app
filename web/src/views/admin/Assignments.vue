<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import GrantDialog from "./GrantDialog.vue";
import { ElMessage } from "element-plus";
import { role, permission, items, type Role, type Permission, type User } from "../../api/administration";
import { useAuthStore } from "../../store/modules/auth";
import { feedback, usePage, useOperation } from "./useAdministration";

const props = defineProps<{ target: User | Role }>();
const emit = defineEmits<{ close: [] }>();
const auth = useAuthStore();
const grantPath = ref("");
const users = "username" in props.target;
const label = users ? "角色" : "权限";
const targetName = "username" in props.target ? props.target.username : props.target.name;
const employee = "username" in props.target && props.target.profile.nickname && props.target.profile.nickname !== targetName
  ? `${props.target.profile.nickname}（${targetName}）` : targetName;
const locked = "username" in props.target ? !props.target.actions.includes("user:role:manage") : props.target.protectedRole;
const path = users ? `/admin/users/${props.target.id}/roles` : `/admin/roles/${props.target.id}/permissions`;
const decode = (item: unknown) => users ? role(item) : permission(item);
const canBrowse = auth.has(users ? "role:read" : "permission:read");
const assigned = shallowRef<(Role | Permission)[]>([]);
const ready = ref(false);
const readError = ref("");
const { rows, total, number, size, loading, error: choicesError, load: loadChoices } =
  usePage(users ? "/admin/roles" : "/admin/permissions", decode, canBrowse && !locked);
const assignedIds = computed(() => new Set(assigned.value.map(row => row.id)));
const { busy, run, error: operationError } = useOperation();
let pending: AbortController | undefined;
const mutable = (row: Role | Permission) => "protectedRole" in row ? !row.protectedRole : row.delegable;
async function load() {
  pending?.abort();
  const request = new AbortController();
  pending = request;
  ready.value = false;
  readError.value = "";
  assigned.value = [];
  try {
    const result = items(await auth.requests.read(path, request.signal), decode);
    if (!request.signal.aborted) { assigned.value = result; ready.value = true; }
  } catch (error) {
    if (!request.signal.aborted) readError.value = feedback(error);
  }
}
function change(row: Role | Permission, grant: boolean) {
  if (grant) {
    grantPath.value = `${path}/${row.id}`;
    return;
  }
  void run(async () => {
    const removed = await auth.requests.write("delete", `${path}/${row.id}`);
    if (typeof removed !== "boolean") ElMessage.warning("本次解除结果尚需核对，请重新读取分配记录。");
    else if (!removed) ElMessage.info("本次未解除任何关系，当前已无本项关系。");
    else if (users) ElMessage.success("已解除该账户的本项角色分配。");
    else ElMessage.success("已解除本项关系，其他角色可能仍提供相同权限。");
    await auth.refreshContext();
    await load();
  }, users ? {
    title: "解除个人角色",
    question: `确认解除「${employee}」的「${row.name}」角色？`,
    confirmButtonText: "确认解除"
  } : `确认解除「${targetName}」的权限「${row.name}」？其他角色可能仍提供相同权限。`,
    users || row.code.startsWith("warehouse:") ? `${path}/${row.id}/removal-impact` : undefined);
}
function refreshAssignments() {
  void load();
  void loadChoices();
}
onMounted(load);
onBeforeUnmount(() => pending?.abort());

</script>

<template>
  <el-dialog :model-value="true" :title="targetName + ' · ' + label + '分配'" width="780px" class="admin-dialog"
    :close-on-click-modal="false" :before-close="() => !busy && emit('close')">
    <div class="assignment-page">
      <el-alert v-if="locked" :title="users ? '此账户的角色关系受保护。' : '系统管理角色的授权受保护。'" type="info" :closable="false" />
      <el-alert v-if="operationError" :title="operationError" type="error" :closable="false" />
      <p v-if="users" class="form-hint">角色决定员工可以办理哪些业务。在「仓库授权」中单独设置员工可以查看和维护的仓库。</p>
      <p v-else class="form-hint">修改角色权限会影响所有使用该角色的员工。只调整一人的职责，请到「用户管理」调整其角色。</p>
      <h3>已分配{{ label }}</h3>
      <el-alert v-if="readError" :title="readError" type="error" :closable="false" />
      <el-button v-if="readError" @click="load">重新读取分配记录</el-button>
      <el-table :data="assigned" row-key="id" :empty-text="!ready ? '尚未取得分配记录' : '暂无分配记录'">
        <el-table-column prop="name" label="名称" min-width="110" /><el-table-column prop="code" label="编码" min-width="175" />
        <el-table-column label="状态" width="70"><template #default="{ row }">{{ row.enabled ? "启用" : "停用" }}</template></el-table-column>
        <el-table-column v-if="!locked" label="操作" width="105"><template #default="{ row }">
          <el-button v-if="mutable(row)" link type="danger" :disabled="busy || !ready" @click="change(row, false)">解除</el-button>
          <span v-else>受保护</span>
        </template></el-table-column>
      </el-table>
      <template v-if="!locked && canBrowse">
        <h3>{{ label }}目录</h3>
        <el-alert v-if="choicesError" :title="choicesError" type="error" :closable="false" />
        <el-table :data="rows" row-key="id" :empty-text="loading ? '读取中…' : choicesError ? '目录尚未加载' : '暂无记录'">
          <el-table-column prop="name" label="名称" min-width="110" /><el-table-column prop="code" label="编码" min-width="175" />
          <el-table-column label="操作" width="110"><template #default="{ row }">
            <span v-if="!mutable(row)">{{ users ? "受保护" : "不可委派" }}</span><span v-else-if="assignedIds.has(row.id)">已分配</span>
            <span v-else-if="!row.enabled">已停用</span>
            <el-button v-else link type="primary" :disabled="busy || !ready" @click="change(row, true)">授予</el-button>
          </template></el-table-column>
        </el-table>
        <el-pagination :current-page="number" :page-size="size" :total="total" layout="total, prev, pager, next" @update:current-page="loadChoices" />
      </template>
    </div>
  </el-dialog>
  <GrantDialog v-if="grantPath" :path="grantPath" :action="users ? '授予角色' : '绑定权限'"
    @close="grantPath = ''" @reload="refreshAssignments" />
</template>

<style scoped>
h3 { margin: 20px 0 8px; font-weight: 600; }
h3:first-child { margin-top: 0; }
</style>
