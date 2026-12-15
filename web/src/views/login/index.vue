<script setup lang="ts">
import { strip } from "../../api/input";
import { ref } from "vue";
import { useRouter } from "vue-router";
import { useAuthStore } from "../../store/modules/auth";

const auth = useAuthStore();
const router = useRouter();
const username = ref("");
const password = ref("");
const validation = ref("");
const submitting = ref(false);

async function submit() {
  if (submitting.value) return;
  validation.value = "";
  if (!strip(username.value) || !password.value) {
    validation.value = "请输入用户名和密码。";
    return;
  }
  if (username.value.length > 256 || password.value.length > 1024) {
    validation.value = "登录信息过长，请核对用户名和密码。";
    return;
  }
  submitting.value = true;
  try {
    if (await auth.requests.login(username.value, password.value)) await router.replace({ name: "Overview" });
  } finally {
    password.value = "";
    submitting.value = false;
  }
}
</script>

<template>
  <main class="login-page">
    <section class="login-panel" aria-labelledby="login-title">
      <div class="app-name"><img src="/logo.svg" alt="" width="28" height="28" />商品与库存台账</div>
      <h1 id="login-title">账户登录</h1>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名" for="login-username">
          <el-input id="login-username" v-model="username" name="username" autocomplete="username" />
        </el-form-item>
        <el-form-item label="密码" for="login-password">
          <el-input id="login-password" v-model="password" name="password" type="password" autocomplete="current-password" show-password />
        </el-form-item>
        <p v-if="validation || auth.message" class="feedback" role="status">{{ validation || auth.message }}</p>
        <el-button type="primary" native-type="submit" :loading="submitting"
          :disabled="!auth.supported || auth.phase === 'logging-out'">
          {{ auth.phase === "logging-out" ? "正在退出" : "登录" }}
        </el-button>
      </el-form>
    </section>
  </main>
</template>

<style scoped>
.login-page { min-height: 100vh; display: grid; place-items: center; padding: 20px; background: var(--el-fill-color-light); }
.login-panel { width: min(100%, 380px); padding: 32px; border: 1px solid var(--el-border-color); border-radius: 10px; background: var(--el-bg-color); }
.app-name { display: flex; align-items: center; gap: 10px; color: var(--el-text-color-regular); }
h1 { margin: 22px 0; font-size: 24px; }
.feedback { margin: 0 0 16px; color: var(--el-text-color-regular); line-height: 1.5; }
.login-panel .el-button { width: 100%; }
</style>
