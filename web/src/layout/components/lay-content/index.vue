<script setup lang="ts">
import { useAuthStore } from "../../../store/modules/auth";
import { provideGrantDesk } from "../../../store/grantDesk";
import GrantHistory from "../../../views/admin/GrantHistory.vue";
const auth = useAuthStore();
provideGrantDesk();
</script>

<template>
  <main class="app-main">
    <GrantHistory />
    <el-alert v-if="auth.operationNotice" class="operation-notice" role="status" type="warning" :title="auth.operationNotice"
      @close="auth.dismissOperationNotice()" />
    <router-view v-slot="{ Component, route }">
      <transition name="fade-transform" mode="out-in">
        <component :is="Component" :key="route.path" class="main-content" />
      </transition>
    </router-view>
  </main>
</template>

<style scoped>
.app-main { position: relative; width: 100%; min-height: 100vh; padding: 86px 0 1px; }
.operation-notice { position: sticky; top: 86px; z-index: 8; }
.main-content { margin: 24px; }
@media (max-width: 760px) { .main-content { margin: 16px; } }
</style>
