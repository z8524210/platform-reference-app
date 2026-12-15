<script setup lang="ts">
import { onBeforeUnmount, reactive, ref, shallowRef, watch } from "vue";
import { ElMessage } from "element-plus";
import { checkNewPassword, checkProfile, checkUsername } from "../../api/input";
import { user, type User, type Profile } from "../../api/administration";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import Assignments from "./Assignments.vue";
import WarehouseScopeDialog from "./WarehouseScopeDialog.vue";
import { useCreation, usePage, useOperation } from "./useAdministration";

const auth = useAuthStore();
const receipt = useCreation("user:create");
const { rows, total, number, size, loading, error, load } = usePage("/admin/users", user);
const { busy, run, error: operationError } = useOperation();
const mode = ref<"" | "detail" | "create" | "edit" | "reset">("");
const titles = { detail: "用户详情", create: "创建用户", edit: "编辑资料", reset: "重置密码" };
const selected = shallowRef<User | null>(null);
const assignment = shallowRef<User | null>(null);
const scopeTarget = shallowRef<User | null>(null);
watch(() => auth.has("warehouse:scope:manage"), allowed => { if (!allowed) scopeTarget.value = null; });
watch(() => auth.has("user:role:manage"), allowed => { if (!allowed) assignment.value = null; });
const username = ref("");
const password = ref("");
const emptyProfile = (): Profile => ({ nickname: "", avatar: null, phone: null, email: null });
const profile = reactive<Profile>(emptyProfile());
const fields = [
  { key: "nickname", label: "昵称" }, { key: "phone", label: "联系电话" },
  { key: "email", label: "邮箱" }
] as const;
const allowed = (row: User, action: string) => auth.has(action) && row.actions.includes(action);
const lifetime = new AbortController();
onBeforeUnmount(() => { lifetime.abort(); password.value = ""; });
function close() { mode.value = ""; selected.value = null; password.value = ""; }
function create() {
  receipt.value = "";
  operationError.value = "";
  selected.value = null;
  username.value = ""; password.value = "";
  Object.assign(profile, emptyProfile());
  mode.value = "create";
}
function open(row: User, next: "detail" | "edit" | "reset") {
  void run(async () => {
    const detail = user(await auth.requests.read(`/admin/users/${row.id}`, lifetime.signal));
    if (lifetime.signal.aborted) return;
    selected.value = detail;
    Object.assign(profile, detail.profile);
    password.value = "";
    mode.value = next;
  });
}
function save() {
  void run(async () => {
    const target = selected.value;
    const action = mode.value;
    const secret = password.value;
    password.value = "";
    if (action === "create") {
      checkUsername(username.value);
      checkProfile(profile);
      checkNewPassword(secret);
      const account = user(await auth.requests.write("post", "/admin/users",
        { username: username.value, password: secret, profile: { ...profile } }));
      if (auth.has("user:create")) {
        receipt.value = `账户已创建 · ${account.username}（ID ${account.id}）。未分配初始角色，请另行授权。`;
      }
    } else if (action === "edit" && target) {
      checkProfile(profile);
      await auth.requests.write("put", `/admin/users/${target.id}/profile`, { ...profile, original: target.profile });
      ElMessage.success("用户资料已保存");
    } else if (action === "reset" && target) {
      checkNewPassword(secret);
      await auth.requests.write("post", `/admin/users/${target.id}/reset-password`, { newPassword: secret });
      ElMessage.success("密码已重置，原有会话已失效");
    } else return;
    close();
    await load(action === "create" ? 1 : number.value, undefined, true);
  });
}
function status(row: User) {
  const disable = row.status === "NORMAL";
  void run(async () => {
    await auth.requests.write("put", `/admin/users/${row.id}/status`, { status: disable ? "DISABLED" : "NORMAL" });
    ElMessage.success(disable ? "账户已停用" : "账户已恢复");
    await load(number.value, undefined, true);
  }, `确认${disable ? "停用" : "恢复"}账户「${row.username}」？${disable ? "其现有会话将失效。" : "已保留的角色和仓库范围可能恢复生效。"}`,
    disable ? undefined : `/admin/users/${row.id}/restore-impact`);
}
</script>

<template>
  <AdminList title="用户管理" v-bind="{ loading, error, number, size, total }" @load="load">
    <template #action><el-button v-if="auth.has('user:create')" type="primary" :disabled="busy" @click="create">创建用户</el-button></template>
    <el-alert v-if="receipt && auth.has('user:create')" type="success" :title="receipt" @close="receipt = ''" />
    <el-table :data="rows" row-key="id" :empty-text="loading ? '读取中…' : error ? '尚未取得列表' : '暂无用户'">
      <el-table-column label="用户名" min-width="165"><template #default="{ row }">
        <el-avatar :size="28" class="initial">{{ row.profile.nickname.slice(0, 1) }}</el-avatar>{{ row.username }}
      </template></el-table-column>
      <el-table-column prop="profile.nickname" label="昵称" min-width="120" />
      <el-table-column label="状态" min-width="115"><template #default="{ row }">
        {{ row.status === "NORMAL" ? "正常" : "停用" }} <el-tag v-if="row.protectedAccount" size="small">受保护</el-tag>
      </template></el-table-column>
      <el-table-column label="操作" :min-width="auth.has('warehouse:scope:manage') ? 410 : 240"><template #default="{ row }">
        <el-button link type="primary" :disabled="busy" @click="open(row, 'detail')">详情</el-button>
        <el-button v-if="allowed(row, 'user:update')" link type="primary" :disabled="busy" @click="open(row, 'edit')">编辑资料</el-button>
        <el-button v-if="allowed(row, 'user:role:manage')" link type="primary" :disabled="busy" @click="assignment = row">角色</el-button>
        <el-button v-if="allowed(row, 'warehouse:scope:manage')" link type="primary" :disabled="busy" @click="scopeTarget = row">仓库授权</el-button>
        <el-button v-if="allowed(row, row.status === 'NORMAL' ? 'user:disable' : 'user:restore')" link :disabled="busy" @click="status(row)">{{ row.status === "NORMAL" ? "停用" : "恢复" }}</el-button>
        <el-button v-if="allowed(row, 'user:reset-password')" link type="danger" :disabled="busy" @click="open(row, 'reset')">重置密码</el-button>
      </template></el-table-column>
    </el-table>
  </AdminList>

  <el-dialog :model-value="!!mode" :title="mode ? titles[mode] : ''" width="500px" class="admin-dialog" destroy-on-close
    :close-on-click-modal="false" :before-close="() => !busy && close()">
    <dl v-if="mode === 'detail' && selected" class="admin-details">
      <dt>账户 ID</dt><dd>{{ selected.id }}</dd><dt>用户名</dt><dd>{{ selected.username }}</dd>
      <template v-for="field in fields" :key="field.key"><dt>{{ field.label }}</dt><dd>{{ selected.profile[field.key] || '—' }}</dd></template>
      <dt>状态</dt><dd>{{ selected.status === 'NORMAL' ? '正常' : '停用' }}</dd>
      <template v-if="selected.protectedAccount"><dt>管理保护</dt><dd>此账户受保护，仅可执行当前显示的操作。</dd></template>
    </dl>
    <el-form v-else-if="mode" label-position="top" @submit.prevent="save">
      <el-form-item v-if="mode === 'create'" label="用户名" for="admin-username" required><el-input id="admin-username" v-model="username" required autocomplete="off" placeholder="3–32 位，首位为英文字母或数字" /></el-form-item>
      <p v-else-if="selected" class="target">账户：{{ selected.username }}</p>
      <template v-if="mode !== 'reset'">
        <el-form-item v-for="field in fields" :key="field.key" :label="field.label" :for="'profile-' + field.key" :required="field.key === 'nickname'">
          <el-input :id="'profile-' + field.key" :model-value="profile[field.key] ?? ''" :required="field.key === 'nickname'" @update:model-value="profile[field.key] = $event" />
        </el-form-item>
      </template>
      <el-form-item v-if="mode === 'create' || mode === 'reset'" label="新密码" for="admin-password" required>
        <el-input id="admin-password" v-model="password" required type="password" show-password autocomplete="new-password" />
      </el-form-item>
      <el-alert v-if="mode === 'reset'" title="重置后，该账户需要使用新密码重新登录。" type="warning" :closable="false" />
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <el-button :disabled="busy" @click="close">取消</el-button><el-button native-type="submit" type="primary" :loading="busy">{{ mode === "reset" ? "确认重置密码" : "保存" }}</el-button>
    </el-form>
  </el-dialog>
  <Assignments v-if="assignment" :key="assignment.id" :target="assignment" @close="assignment = null; load()" />
  <WarehouseScopeDialog v-if="scopeTarget" :key="scopeTarget.id" :target="scopeTarget" @close="scopeTarget = null" />
</template>

<style scoped>
.initial { margin-right: 10px; vertical-align: middle; background: var(--el-color-primary-light-9); color: var(--el-color-primary); }
.target { margin-bottom: 14px; font-weight: 600; }
.el-alert { margin-bottom: 16px; }
</style>
