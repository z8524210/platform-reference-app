<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { ElMessage } from "element-plus";
import { role, permission, items, type Role, type Permission, type User } from "../../api/administration";
import { useAuthStore } from "../../store/modules/auth";
import { feedback, usePage, useOperation } from "./useAdministration";

const props = defineProps<{ target: User | Role }>();
const emit = defineEmits<{ close: [] }>();
const auth = useAuthStore();
const users = "username" in props.target;
const label = users ? "角色" : "权限";
const targetName = "username" in props.target ? props.target.username : props.target.name;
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
const handover = shallowRef<Role | null>(null);
const username = ref("");
const password = ref("");
const lifetime = new AbortController();
function closeHandover() {
  handover.value = null;
  username.value = "";
  password.value = "";
}
function submitHandover() {
  void run(async () => {
    if (!handover.value) return;
    const newPassword = password.value;
    password.value = "";
    await auth.requests.write("put", `${path}/${handover.value.id}`, { username: username.value, newPassword });
    closeHandover();
    ElMessage.success("已重置密码并授予角色。请通过可信渠道将新密码交给本人。");
    await auth.refreshContext();
    await load();
  });
}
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
  void run(async () => {
    if (users && grant && "protectedRole" in row) {
      const required = await auth.requests.read(`/admin/roles/${row.id}/handover-required`, lifetime.signal);
      if (typeof required !== "boolean") throw new Error();
      if (required) {
        handover.value = row;
        return;
      }
    }
    await auth.requests.write(grant ? "put" : "delete", `${path}/${row.id}`);
    ElMessage.success(grant ? "已确认授予" : "已确认解除");
    await auth.refreshContext();
    await load();
  }, `确认${grant ? "授予" : "解除"}「${targetName}」的${label}「${row.name}」？` +
    (grant && "sensitive" in row && row.sensitive ? "仅可为无成员角色新增受保护权限。请先配置角色，再逐人授予。" : ""));
}
onMounted(load);
onBeforeUnmount(() => { lifetime.abort(); pending?.abort(); closeHandover(); });
</script>

<template>
  <el-dialog :model-value="true" :title="targetName + ' · ' + label + '分配'" width="780px" class="admin-dialog"
    :close-on-click-modal="false" :before-close="() => !busy && emit('close')">
    <div class="assignment-page">
      <el-alert v-if="locked" :title="users ? '此账户的角色关系受保护。' : '系统管理角色的授权受保护。'" type="info" :closable="false" />
      <el-alert v-if="operationError && !handover" :title="operationError" type="error" :closable="false" />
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
        <el-table :data="rows" row-key="id" :empty-text="loading ? '读取中…' : '暂无记录'">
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
  <el-dialog :model-value="!!handover" title="核对账户并交接密码" width="460px" class="admin-dialog"
    append-to-body destroy-on-close :close-on-click-modal="false" :before-close="() => !busy && closeHandover()">
    <el-alert v-if="!auth.has('user:reset-password')" title="交接需要重置密码权限，请联系有此权限的系统管理员。" type="warning" :closable="false" />
    <el-form v-else label-position="top" @submit.prevent="submitHandover">
      <p>请核实「{{ targetName }}」的归属。授予「{{ handover?.name }}」将同时重置密码，旧密码和已有会话立即失效。请通过可信渠道将全新密码交给本人。</p>
      <el-form-item label="输入核对后的用户名" for="owner-name" required>
        <el-input id="owner-name" v-model="username" autocomplete="off" required />
      </el-form-item>
      <el-form-item label="新密码" for="owner-password" required>
        <el-input id="owner-password" v-model="password" type="password" autocomplete="new-password" required />
      </el-form-item>
      <el-button :disabled="busy" @click="closeHandover">取消</el-button>
      <el-button type="primary" native-type="submit" :loading="busy">重置密码并授予</el-button>
    </el-form>
  </el-dialog>
</template>

<style scoped>
p { margin-bottom: 16px; line-height: 1.7; }
h3 { margin: 20px 0 8px; font-weight: 600; }
h3:first-child { margin-top: 0; }
</style>
