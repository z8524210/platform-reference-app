<script setup lang="ts">
import { onBeforeUnmount, ref } from "vue";
import { AuthError } from "../../api/feedback";
import { checkNewPassword, newPasswordHint } from "../../api/input";
import { useAuthStore } from "../../store/modules/auth";
import { useOperation } from "../admin/useAdministration";
import FormField from "../FormField.vue";
import PasswordInput from "../PasswordInput.vue";
import { useFieldErrors } from "../useFieldErrors";

const auth = useAuthStore();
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
    <el-card shadow="never">
      <template #header><h2><template v-if="auth.account?.nickname && auth.account.nickname !== auth.account.username">{{ auth.account.nickname }} · </template>{{ auth.account?.username }}</h2>
        <p>账户 ID {{ auth.account?.userId }}</p>
      </template>
      <h2>修改本人密码</h2>
      <p>保存后需要重新登录。提交后将清空已填写的密码。</p>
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
  </section>
</template>

<style scoped>
h1, .el-alert { margin-bottom: 14px; }
h2 { font-size: 16px; font-weight: 600; overflow-wrap: anywhere; }
p { margin-top: 5px; color: var(--el-text-color-secondary); font-size: 14px; line-height: 1.6; }
.el-form { margin-top: 18px; }
.el-card { max-width: 560px; }
</style>
