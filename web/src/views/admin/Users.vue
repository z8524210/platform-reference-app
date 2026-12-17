<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref, shallowRef } from "vue";
import { checkNewPassword, checkProfile, checkUsername } from "../../api/input";
import { user, type User, type Profile } from "../../api/administration";
import { verifiedDetail, type AccountSummary } from "../../api/userDirectory";
import { AuthError } from "../../api/feedback";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";
import { feedback, useOperation } from "./useAdministration";

const props = defineProps<{
  mode: "detail" | "create" | "edit" | "reset" | "status";
  target?: AccountSummary;
  guard: OperationGuard;
}>();
const emit = defineEmits<{
  close: [];
  saved: [message: string, createdId?: string];
  invalid: [reason: string];
}>();
const auth = useAuthStore();
const { guard, mode, target } = props;
const { busy, run, error: operationError } = useOperation(guard.current, guard);
const titles = { detail: "用户详情", create: "创建用户", edit: "编辑资料", reset: "重置密码", status: "" };
const selected = shallowRef<User>();
const username = ref("");
const password = ref("");
const emptyProfile = (): Profile => ({ nickname: "", avatar: null, phone: null, email: null });
const profile = reactive<Profile>(emptyProfile());
const fields = [
  { key: "nickname", label: "昵称" }, { key: "phone", label: "联系电话" },
  { key: "email", label: "邮箱" }
] as const;
const lifetime = new AbortController();
const ready = ref(mode === "create" || mode === "reset");
function close() { if (guard.current()) emit("close"); }
onBeforeUnmount(() => {
  lifetime.abort();
  selected.value = undefined;
  username.value = password.value = "";
  Object.assign(profile, emptyProfile());
});

onMounted(async () => {
  if (!target || !guard.current()) return;
  const path = "/admin/users/" + target.id;
  if (mode === "status") {
    const disable = target.status === "NORMAL";
    const action = disable ? "停用" : "恢复";
    await run(async () => {
      await auth.requests.write("put", path + "/status", { status: disable ? "DISABLED" : "NORMAL" }, guard);
      if (guard.current()) emit("saved", "账户已" + action + "。状态变化后可能不再匹配当前筛选。");
    }, {
      title: "确认操作", confirmButtonText: "确认",
      question: "确认" + action + "账户「" + target.username + "」？",
      code: target.nickname + " · ID " + target.id + (disable ? " · 正常" : " · 停用"),
      explanation: disable ? "其现有会话将失效，原角色和仓库范围仍保留。" : "已保留的角色和仓库范围可能恢复生效。"
    }, disable ? undefined : path + "/restore-impact");
    if (guard.current() && operationError.value) emit("invalid", operationError.value);
    else close();
    return;
  }
  // 重置只核对目录摘要，既不获取也不提交资料。
  if (mode !== "edit" && mode !== "detail") return;
  try {
    const data = await auth.requests.read(path, lifetime.signal, false, guard);
    if (!guard.current()) return;
    selected.value = verifiedDetail(data, target, mode === "edit");
    if (mode === "edit") Object.assign(profile, selected.value.profile);
    ready.value = true;
  } catch (cause) {
    if (guard.current()) emit("invalid", feedback(cause));
  }
});

function save() {
  if (!ready.value) return;
  void run(async () => {
    const secret = password.value;
    password.value = "";
    try {
      if (mode === "create") {
        checkUsername(username.value);
        checkProfile(profile);
        checkNewPassword(secret);
        const account = user(await auth.requests.write("post", "/admin/users",
          { username: username.value, password: secret, profile: { ...profile } }, guard));
        if (guard.current()) emit("saved", "账户已创建 · " + account.username + "（ID " + account.id +
          "）。未分配初始角色，请另行授权。", account.id);
      } else if (mode === "edit" && target && selected.value) {
        checkProfile(profile);
        await auth.requests.write("put", "/admin/users/" + target.id + "/profile",
          { ...profile, original: selected.value.profile }, guard);
        if (guard.current()) emit("saved", "用户资料已保存。改名后可能不再匹配当前筛选。");
      } else if (mode === "reset" && target) {
        checkNewPassword(secret);
        await auth.requests.write("post", "/admin/users/" + target.id + "/reset-password", { newPassword: secret }, guard);
        if (guard.current()) emit("saved", "密码已重置，原有会话已失效。");
      }
    } catch (cause) {
      if (!guard.current()) return;
      if (cause instanceof AuthError && (cause.stage === "unknown" || (mode === "edit" && cause.status === 409))) {
        emit("invalid", feedback(cause));
      } else throw cause;
    }
  });
}
</script>

<template>
  <el-dialog v-if="ready" :model-value="true" :title="titles[mode]" width="500px" class="admin-dialog" destroy-on-close
    :close-on-click-modal="false" :before-close="() => !busy && close()">
    <dl v-if="mode === 'detail' && selected" class="admin-details">
      <dt>账户 ID</dt><dd>{{ selected.id }}</dd><dt>用户名</dt><dd>{{ selected.username }}</dd>
      <template v-for="field in fields" :key="field.key"><dt>{{ field.label }}</dt><dd>{{ selected.profile[field.key] || '—' }}</dd></template>
      <dt>状态</dt><dd>{{ selected.status === 'NORMAL' ? '正常' : '停用' }}</dd>
      <template v-if="selected.protectedAccount"><dt>管理保护</dt><dd>此账户受保护，仅可执行当前显示的操作。</dd></template>
    </dl>
    <el-form v-else :disabled="busy" label-position="top" @submit.prevent="save">
      <el-form-item v-if="mode === 'create'" label="用户名" for="admin-username" required><el-input id="admin-username" v-model="username" required autocomplete="off" placeholder="3–32 位，首位为英文字母或数字" /></el-form-item>
      <p v-else-if="target" class="target">
        {{ target.nickname }} · {{ target.username }} · ID {{ target.id }} · {{ target.status === "NORMAL" ? "正常" : "停用" }}
      </p>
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
</template>

<style scoped>
.target { margin-bottom: 14px; font-weight: 600; line-height: 1.6; overflow-wrap: anywhere; }
.el-alert { margin-bottom: 16px; }
</style>
