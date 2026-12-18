<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { AuthError } from "../../api/feedback";
import { strip } from "../../api/input";
import { useAuthStore } from "../../store/modules/auth";
import FormField from "../FormField.vue";
import PasswordInput from "../PasswordInput.vue";
import { useFieldErrors } from "../useFieldErrors";

const auth = useAuthStore();
const router = useRouter();
const username = ref("");
const password = ref("");
const submitting = ref(false);
const rechecking = ref(false);
const recovering = computed(() => auth.canRecheck || rechecking.value);
const busy = computed(() => submitting.value || rechecking.value || auth.phase === "logging-in" || auth.phase === "logging-out");
const { errors, validate, clearField, clearErrors } = useFieldErrors();

function forget() {
  password.value = "";
  clearErrors();
}
watch([() => auth.phase, () => auth.message], forget);
onBeforeUnmount(forget);

async function submit() {
  if (busy.value || !auth.supported) return;
  if (!validate({
    "login-username": () => {
      if (!strip(username.value)) throw new AuthError("请输入用户名。");
      if (username.value.length > 256) throw new AuthError("用户名过长，请核对。");
    },
    "login-password": () => {
      if (!password.value) throw new AuthError("请输入密码。");
      if (password.value.length > 1024) throw new AuthError("密码过长，请核对。");
    }
  })) {
    password.value = "";
    return;
  }
  submitting.value = true;
  try {
    if (await auth.requests.login(username.value, password.value)) await router.replace({ name: "Overview" });
  } finally {
    password.value = "";
    submitting.value = false;
    await nextTick();
    document.getElementById("login-password")?.focus();
  }
}
async function recheck() {
  if (busy.value || !auth.canRecheck) return;
  forget();
  rechecking.value = true;
  try {
    if (await auth.requests.recheck()) await router.replace({ name: "Overview" });
  } finally {
    rechecking.value = false;
  }
}
</script>

<template>
  <main class="login-page">
    <section class="login-panel" aria-labelledby="login-title">
      <div class="app-name"><img v-if="!recovering" src="/logo.svg" alt="" width="28" height="28" />商品与库存台账</div>
      <h1 id="login-title">{{ recovering ? "访问已暂停" : "账户登录" }}</h1>
      <div v-if="auth.message || rechecking" class="feedback" role="status">
        {{ auth.message }}
        <el-button v-if="recovering" type="primary" autofocus :loading="rechecking" @click="recheck">重新核验当前会话</el-button>
      </div>
      <el-form label-position="top" novalidate :disabled="busy || !auth.supported" @input="clearField" @submit.prevent="submit">
        <FormField id="login-username" v-slot="control" label="用户名" required :error="errors['login-username']">
          <el-input v-bind="control" v-model="username" name="username" autocomplete="username" autocapitalize="none" spellcheck="false" />
        </FormField>
        <FormField id="login-password" v-slot="control" label="密码" required :error="errors['login-password']">
          <PasswordInput v-bind="control" v-model="password" label="密码" name="password" autocomplete="current-password" />
        </FormField>
        <el-button :type="recovering ? 'default' : 'primary'" native-type="submit" :loading="submitting">
          {{ auth.phase === "logging-out" ? "正在退出" : "登录" }}
        </el-button>
      </el-form>
    </section>
  </main>
</template>

<style scoped>
.login-page { min-height: 100dvh; display: grid; place-items: center; grid-template-columns: minmax(0, 1fr); padding: 20px; }
.login-panel { width: min(100%, 404px); padding: clamp(22px, 5vw, 36px); border: 1px solid var(--el-border-color);
  border-radius: 12px; background: var(--el-bg-color); box-shadow: 0 10px 30px rgb(23 46 69 / 6%); }
.app-name { display: flex; align-items: center; gap: 10px; color: var(--el-text-color-regular); font-size: 16px; font-weight: 500; }
h1 { margin: 22px 0 18px; font-size: 24px; font-weight: 600; }
.feedback { margin: 0 0 16px; padding: 12px; color: var(--el-text-color-primary); background: var(--el-fill-color-light);
  border-left: 3px solid var(--el-color-primary); font-size: 14px; line-height: 1.65; overflow-wrap: anywhere; }
.login-panel .el-button { margin-top: 8px; width: 100%; min-height: 42px; }
.login-panel :deep(.el-input__wrapper) { min-height: 42px; }
</style>
