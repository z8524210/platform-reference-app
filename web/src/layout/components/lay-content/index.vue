<script setup lang="ts">
import { useAuthStore } from "../../../store/modules/auth";
const auth = useAuthStore();
</script>

<template>
  <main class="app-main">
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
.app-main { position: relative; width: 100%; min-height: calc(100dvh - var(--bar-height)); padding: 1px 0; }
.operation-notice { position: sticky; top: var(--bar-height); z-index: 8; }
.main-content { margin: var(--page-gap); }
</style>
