<script setup lang="ts">
import { watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import zhCn from "element-plus/es/locale/lang/zh-cn";
import { useAuthStore } from "./store/modules/auth";

const auth = useAuthStore();
const router = useRouter();
const route = useRoute();
watch([() => route.name, () => auth.canAccess], ([name, valid]) => {
  if (!valid && name && name !== "Login") void router.replace({ name: "Login" });
});
</script>

<template>
  <el-config-provider :locale="zhCn">
    <router-view v-if="route.name === 'Login' || auth.canAccess" />
  </el-config-provider>
</template>
