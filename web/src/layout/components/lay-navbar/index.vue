<script setup lang="ts">
import { Expand, Fold, Brush } from "@element-plus/icons-vue";
import { useRoute } from "vue-router";
import { useNav } from "../../hooks/useNav";
import { useDataThemeChange } from "../../hooks/useDataThemeChange";

import { useAuthStore } from "../../../store/modules/auth";

const auth = useAuthStore();
const { pureApp, toggleSideBar } = useNav();
const { setLayoutThemeColor, layoutTheme } = useDataThemeChange();
const route = useRoute();
</script>

<template>
  <div class="navbar">
    <el-button text :icon="pureApp.sidebar.opened ? Fold : Expand" :aria-expanded="pureApp.sidebar.opened"
      :aria-label="pureApp.sidebar.opened ? '收起导航' : '展开导航'" @click="toggleSideBar" />
    <el-breadcrumb separator="/">
      <el-breadcrumb-item :to="{ name: 'Overview' }">商品与库存台账</el-breadcrumb-item>
      <el-breadcrumb-item>{{ route.meta.title }}</el-breadcrumb-item>
    </el-breadcrumb>
    <el-button text :icon="Brush" class="theme" :aria-pressed="layoutTheme.theme === 'light'"
      @click="setLayoutThemeColor(layoutTheme.theme === 'light' ? 'default' : 'light')">切换菜单主题</el-button>
    <el-button text @click="auth.logout()">退出登录</el-button>
  </div>
</template>

<style scoped>
.navbar { display: flex; align-items: center; gap: 6px; height: 48px; padding: 0 12px; background: white; }
.theme { margin-left: auto; }
@media (max-width: 480px) { .navbar { padding: 0 4px; } .el-breadcrumb__item:first-child { display: none; } }
</style>
