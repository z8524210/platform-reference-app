<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref, shallowRef } from "vue";
import FormField from "../FormField.vue";
import PasswordInput from "../PasswordInput.vue";
import { useFieldErrors } from "../useFieldErrors";
import { checkNewPassword, checkProfileField, checkUsername, newPasswordHint } from "../../api/input";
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
const { busy, run, error: operationError } = useOperation(guard.current, guard, true);
const { errors, validate, setError, clearField } = useFieldErrors();
const titles = { detail: "用户详情", create: "创建用户", edit: "编辑资料", reset: "重置密码", status: "" };
const selected = shallowRef<User>();
const username = ref("");
const password = ref("");
const emptyProfile = (): Profile => ({ nickname: "", avatar: null, phone: null, email: null });
const profile = reactive<Profile>(emptyProfile());
const fields = [
  { key: "nickname", label: "昵称", placeholder: "最多 64 个字符" },
  { key: "phone", label: "联系电话", placeholder: "选填，最多 32 个字符" },
  { key: "email", label: "邮箱", placeholder: "选填，最多 254 个字符" }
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
      title: action + "账户", confirmButtonText: "确认",
      question: "确认" + action + "账户「" + target.username + "」？",
      code: target.nickname + " · ID " + target.id + (disable ? " · 正常" : " · 停用"),
      explanation: disable ? "其现有会话将失效，原角色和仓库范围仍保留。离岗时请另行撤销不再需要的授权。"
        : "已保留的角色和仓库范围可能恢复生效。请先核对复岗职责、授权及凭据交接。存疑时取消并转交管理员。"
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
  if (!ready.value || busy.value || !guard.current()) return;
  operationError.value = "";
  const rules: Record<string, () => void> = {};
  if (mode === "create") rules["admin-username"] = () => checkUsername(username.value);
  if (mode !== "reset") {
    for (const field of fields) rules["profile-" + field.key] = () => checkProfileField(profile, field.key);
  }
  if (mode !== "edit") rules["admin-password"] = () => checkNewPassword(password.value);
  const valid = validate(rules);
  const secret = password.value;
  password.value = "";
  if (!valid) return;
  void run(async () => {
    try {
      if (mode !== "reset") checkProfileField(profile, "avatar");
      if (mode === "create") {
        const account = user(await auth.requests.write("post", "/admin/users",
          { username: username.value, password: secret, profile: { ...profile } }, guard));
        if (guard.current()) emit("saved", "账户已创建 · " + account.username + "（ID " + account.id +
          "）。创建时未分配初始角色，请按批准的职责办理授权。", account.id);
      } else if (mode === "edit" && target && selected.value) {
        await auth.requests.write("put", "/admin/users/" + target.id + "/profile",
          { ...profile, original: selected.value.profile }, guard);
        if (guard.current()) emit("saved", "用户资料已保存。改名后可能不再匹配当前筛选。");
      } else if (mode === "reset" && target) {
        await auth.requests.write("post", "/admin/users/" + target.id + "/reset-password", { newPassword: secret }, guard);
        if (guard.current()) emit("saved", "密码已重置，原有会话已失效。重置不改变账户状态，请核对最新状态。");
      }
    } catch (cause) {
      if (!guard.current()) return;
      if (cause instanceof AuthError && cause.stage === "rejected") {
        if (mode === "create" && cause.code === "USER_USERNAME_TAKEN") {
          return setError("admin-username", "用户名已被使用，请换一个或先在目录核对已有账户。");
        }
        if (mode !== "edit" && cause.code.startsWith("USER_PASSWORD_")) return setError("admin-password", cause.message);
      }
      if (cause instanceof AuthError && (cause.stage === "unknown" || (mode === "edit" && cause.status === 409))) {
        emit("invalid", cause.stage === "rejected" && cause.message === "资料已由其他人更新，请关闭窗口并重新打开后编辑。"
          ? "资料已由其他人更新，本次修改未保存。请按账户 ID 重新核对后再编辑。" : feedback(cause));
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
    <el-form v-else novalidate :disabled="busy" label-position="top" @input="clearField" @submit.prevent="save">
      <FormField v-if="mode === 'create'" id="admin-username" v-slot="control" label="用户名" required
        hint="3–32 位，以英文字母或数字开头，可含点、下划线和短横线。保存为小写，创建后不可修改。"
        :error="errors['admin-username']">
        <el-input v-bind="control" v-model="username" autocomplete="off" autocapitalize="none" spellcheck="false" />
      </FormField>
      <p v-else-if="target" class="target">
        {{ target.nickname }} · {{ target.username }} · ID {{ target.id }} · {{ target.status === "NORMAL" ? "正常" : "停用" }}
      </p>
      <template v-if="mode !== 'reset'">
        <FormField v-for="field in fields" :id="'profile-' + field.key" :key="field.key" v-slot="control"
          :label="field.label" :required="field.key === 'nickname'" :error="errors['profile-' + field.key]">
          <el-input v-bind="control" :model-value="profile[field.key] ?? ''" :placeholder="field.placeholder"
            :inputmode="field.key === 'phone' ? 'tel' : field.key === 'email' ? 'email' : 'text'"
            @update:model-value="profile[field.key] = $event" />
        </FormField>
      </template>
      <FormField v-if="mode === 'create' || mode === 'reset'" id="admin-password" v-slot="control" label="新密码" required
        :hint="newPasswordHint + '提交后清空，修改后请重新填写。'" :error="errors['admin-password']">
        <PasswordInput v-bind="control" v-model="password" label="新密码" autocomplete="new-password" />
      </FormField>
      <el-alert v-if="mode === 'reset'" type="warning" :closable="false" :title="target?.status === 'DISABLED'
        ? '重置不会恢复账户。请单独核对复岗授权。' : '重置后原会话将失效，请通过安全渠道向本人交接新密码。'" />
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button :disabled="busy" @click="close">取消</el-button>
        <el-button native-type="submit" type="primary" :loading="busy">{{ mode === "reset" ? "确认重置密码" : "保存" }}</el-button>
      </div>
    </el-form>
  </el-dialog>
</template>

<style scoped>
.target { margin-bottom: 14px; font-weight: 600; line-height: 1.6; overflow-wrap: anywhere; }
.el-alert { margin-bottom: 16px; }
</style>
