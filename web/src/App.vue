<script setup lang="ts">
import { ElMessage } from "element-plus";
import { routeAllowed } from "./api/access";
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
// 仅在当前页从可见变为不可见时发起一次跳转。跳转守卫再次读取同一份拒绝结果时不会重新调度。
watch(() => auth.canAccess && !routeAllowed(auth.context, route.name), lost => {
  if (lost) {
    ElMessage.warning(auth.contextError || "权限已更新，请重新选择可访问的页面。");
    void router.replace({ name: "Overview" });
  }
});
</script>

<template>
  <el-config-provider :locale="zhCn">
    <router-view v-if="route.name === 'Login' || (auth.canAccess && routeAllowed(auth.context, route.name))" />
  </el-config-provider>
</template>
