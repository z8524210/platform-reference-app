<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import { Lock, User } from "@element-plus/icons-vue";
import { AuthError } from "../../api/feedback";
import { checkNewPassword, newPasswordHint } from "../../api/input";
import { useAuthStore } from "../../store/modules/auth";
import { useOperation } from "../admin/useAdministration";
import FormField from "../FormField.vue";
import PasswordInput from "../PasswordInput.vue";
import { useFieldErrors } from "../useFieldErrors";

const auth = useAuthStore();
const displayName = computed(() => auth.account?.nickname?.trim() || auth.account?.username || "");
const initial = computed(() => displayName.value.match(/^[\p{L}\p{N}]/u)?.[0]);
const current = ref("");
const next = ref("");
const confirm = ref("");
const { busy, error, run } = useOperation(undefined, undefined, true);
const { errors, validate, clearField, setError } = useFieldErrors();
function forget() {
  current.value = next.value = confirm.value = "";
}
onBeforeUnmount(forget);
function change() {
  if (busy.value) return;
  error.value = "";
  if (!validate({
    "current-password": () => { if (!current.value) throw new AuthError("请输入原密码。"); },
    "next-password": () => checkNewPassword(next.value),
    "confirm-password": () => {
      if (!confirm.value) throw new AuthError("请再次输入新密码。");
      if (next.value !== confirm.value) throw new AuthError("两次输入的新密码不一致。");
    }
  })) {
    forget();
    return;
  }
  void run(async scope => {
    const data = { currentPassword: current.value, newPassword: next.value };
    forget();
    try {
      await auth.requests.write("put", "/account/password", data, scope);
    } catch (cause) {
      if (cause instanceof AuthError && cause.stage === "rejected") {
        if (cause.code === "USER_CREDENTIAL_REJECTED") return setError("current-password", cause.message);
        if (cause.code.startsWith("USER_PASSWORD_")) return setError("next-password", cause.message);
      }
      throw cause;
    }
  });
}
</script>

<template>
  <section class="account-page" aria-labelledby="account-title">
    <h1 id="account-title">个人中心</h1>
    <div class="account-columns">
      <el-card shadow="never" class="account-identity">
        <template #header>
          <div class="profile-heading">
            <span class="avatar" aria-hidden="true">
              <template v-if="initial">{{ initial }}</template>
              <el-icon v-else><User /></el-icon>
            </span>
            <h2>{{ displayName }}</h2>
          </div>
        </template>
        <dl>
          <template v-if="displayName !== auth.account?.username">
            <dt>用户名</dt>
            <dd>{{ auth.account?.username }}</dd>
          </template>
          <dt>账户 ID</dt>
          <dd>{{ auth.account?.userId }}</dd>
        </dl>
      </el-card>
      <el-card shadow="never" class="account-security">
        <h2><el-icon aria-hidden="true"><Lock /></el-icon>修改本人密码</h2>
        <p>提交后清空密码，修改成功后请重新登录。</p>
        <el-form novalidate label-position="top" :disabled="busy" @input="clearField" @submit.prevent="change">
          <FormField id="current-password" v-slot="control" label="原密码" required :error="errors['current-password']">
            <PasswordInput v-bind="control" v-model="current" label="原密码" autocomplete="current-password" />
          </FormField>
          <FormField id="next-password" v-slot="control" label="新密码" required :error="errors['next-password']" :hint="newPasswordHint">
            <PasswordInput v-bind="control" v-model="next" label="新密码" autocomplete="new-password"
              @input="delete errors['confirm-password']" />
          </FormField>
          <FormField id="confirm-password" v-slot="control" label="确认新密码" required :error="errors['confirm-password']">
            <PasswordInput v-bind="control" v-model="confirm" label="确认新密码" autocomplete="new-password" />
          </FormField>
          <el-alert v-if="error" :title="error" type="error" :closable="false" />
          <el-button type="primary" native-type="submit" :loading="busy">修改密码并重新登录</el-button>
        </el-form>
      </el-card>
    </div>
  </section>
</template>

<style scoped>
.account-page { max-width: 960px; container-type: inline-size; }
h1, .el-alert { margin-bottom: 14px; }
.account-columns { display: grid; gap: var(--page-gap); align-items: start; }
.el-card { min-width: 0; overflow-wrap: anywhere; }
h2 { display: flex; align-items: center; gap: 8px; font-size: 17px; font-weight: 600; line-height: 1.5; }
.account-identity :deep(.el-card__header) {
  background: color-mix(in srgb, var(--el-color-primary) 6%, var(--el-bg-color));
}
.profile-heading { display: flex; align-items: center; gap: 14px; }
.profile-heading h2 { display: block; min-width: 0; font-size: 19px; }
.avatar {
  flex: none;
  display: grid;
  place-items: center;
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background: var(--el-color-primary);
  color: white;
  font-size: 22px;
  font-weight: 500;
}
dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 10px 16px; }
dl, p { font-size: 14px; line-height: 1.6; }
dt, p { color: var(--el-text-color-secondary); }
dd { font-weight: 500; }
.account-security .el-icon { color: var(--el-color-primary); font-size: 20px; }
p { margin-top: 6px; }
.el-form { margin-top: 20px; }
@container (min-width: 700px) {
  .account-columns { grid-template-columns: minmax(256px, 1fr) 1.85fr; }
  .el-card { --el-card-padding: clamp(18px, 2.5cqw, 24px); }
  .avatar { width: 56px; height: 56px; font-size: 24px; }
}
@container (max-width: 420px) {
  .el-button { width: 100%; }
}
</style>
