<script setup lang="ts">
import { checkNewPassword } from "../../api/input";
import { ref } from "vue";
import { useAuthStore } from "../../store/modules/auth";
import { useOperation } from "../admin/useAdministration";

const auth = useAuthStore();
const current = ref("");
const next = ref("");
const confirm = ref("");
const { busy, error, run } = useOperation();
function change() {
  if (next.value !== confirm.value) { error.value = "两次输入的新密码不一致。"; return; }
  void run(async () => {
    const data = { currentPassword: current.value, newPassword: next.value };
    current.value = next.value = confirm.value = "";
    checkNewPassword(data.newPassword);
    await auth.requests.write("put", "/account/password", data);
  });
}
</script>

<template>
  <section class="account-page" aria-labelledby="account-title">
    <h1 id="account-title">个人中心</h1>
    <el-card shadow="never">
      <template #header><h2>修改本人密码</h2></template>
      <p>当前账户 · {{ auth.account?.username }}</p>
      <el-form label-position="top" @submit.prevent="change">
        <el-form-item label="原密码" for="current-password" required>
          <el-input id="current-password" v-model="current" autocomplete="current-password" required type="password" show-password />
        </el-form-item>
        <el-form-item label="新密码" for="next-password" required>
          <el-input id="next-password" v-model="next" autocomplete="new-password" required type="password" show-password />
        </el-form-item>
        <el-form-item label="确认新密码" for="confirm-password" required>
          <el-input id="confirm-password" v-model="confirm" autocomplete="new-password" required type="password" show-password />
        </el-form-item>
        <el-alert v-if="error" :title="error" type="error" :closable="false" />
        <el-button type="primary" native-type="submit" :loading="busy">修改密码并重新登录</el-button>
      </el-form>
    </el-card>
  </section>
</template>

<style scoped>
h1 { margin-bottom: 16px; }
h2 { font-size: 17px; font-weight: 600; }
p { margin-bottom: 16px; color: var(--el-text-color-secondary); }
.el-card { max-width: 560px; }
.el-alert { margin-bottom: 12px; }
</style>
