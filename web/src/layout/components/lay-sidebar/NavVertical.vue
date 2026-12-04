<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useNav } from "@/layout/hooks/useNav";
import LaySidebarLogo from "./components/SidebarLogo.vue";
import LaySidebarLeftCollapse from "./components/SidebarLeftCollapse.vue";
import { HomeFilled } from "@element-plus/icons-vue";

const route = useRoute();
const router = useRouter();
const { pureApp, device, isCollapse, tooltipEffect, toggleSideBar } = useNav();
const showLogo = true;
const menuData = router.getRoutes().filter(item => item.meta.showLink === true);
const defaultActive = computed(() => route.path);
</script>

<template>
  <div
    role="navigation" aria-label="主导航"
    :inert="device === 'mobile' && !pureApp.sidebar.opened"
    :class="['sidebar-container', showLogo ? 'has-logo' : 'no-logo']"
  >
    <LaySidebarLogo v-if="showLogo" :collapse="isCollapse" />
    <el-scrollbar
      wrap-class="scrollbar-wrapper"
      :class="[device === 'mobile' ? 'mobile' : 'pc']"
    >
      <el-menu
        router
        unique-opened
        mode="vertical"
        popper-class="pure-scrollbar"
        class="outer-most select-none"
        :collapse="isCollapse"
        :collapse-transition="false"
        :popper-effect="tooltipEffect"
        :default-active="defaultActive"
      >
        <el-menu-item v-for="item in menuData" :key="item.path" :index="item.path"
          class="submenu-title-noDropdown outer-most" @click="device === 'mobile' && toggleSideBar()">
          <el-icon><HomeFilled /></el-icon>
          <template #title><span>{{ item.meta.title }}</span></template>
        </el-menu-item>
      </el-menu>
    </el-scrollbar>
    <LaySidebarLeftCollapse
      v-if="device !== 'mobile'"
      :is-active="pureApp.sidebar.opened"
      @toggleClick="toggleSideBar"
    />
  </div>
</template>
