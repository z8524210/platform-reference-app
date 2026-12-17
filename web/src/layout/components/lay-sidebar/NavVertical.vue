<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { useNav } from "@/layout/hooks/useNav";
import LaySidebarLogo from "./components/SidebarLogo.vue";
import { navigation, routes } from "@/api/access";
import { useAuthStore } from "@/store/modules/auth";
import { Box, OfficeBuilding, Setting, User, HomeFilled } from "@element-plus/icons-vue";

const route = useRoute();
const auth = useAuthStore();
const { pureApp, device, isCollapse, tooltipEffect, toggleSideBar } = useNav();
const showLogo = true;
const menuData = computed(() => navigation(auth.context));
const defaultActive = computed(() => route.path);
const menu = ref<{ open(index: string): void }>();
const collapsed = computed(() => device.value !== "mobile" && isCollapse.value);
// 从工作台、已打开的页面或窄屏切回时，让当前所在分组可见。
watch([defaultActive, collapsed, menu], ([path, folded, current]) => {
  if (!folded && current && menuData.value.some(group =>
    group.children.some(child => child.route !== "SystemManagement" && routes[child.route].path === path))) {
    current.open("management");
  }
}, { flush: "post" });
</script>

<template>
  <div
    role="navigation" aria-label="主导航"
    :aria-hidden="device === 'mobile' && !pureApp.sidebar.opened"
    :inert="device === 'mobile' && !pureApp.sidebar.opened"
    :class="['sidebar-container', showLogo ? 'has-logo' : 'no-logo']"
  >
    <LaySidebarLogo v-if="showLogo" :collapse="isCollapse" @click="device === 'mobile' && toggleSideBar()" />
    <el-scrollbar
      wrap-class="scrollbar-wrapper"
      :class="[device === 'mobile' ? 'mobile' : 'pc']"
    >
      <el-menu
        ref="menu"
        router
        unique-opened
        mode="vertical"
        popper-class="pure-scrollbar"
        class="outer-most select-none"
        :collapse="collapsed"
        :collapse-transition="false"
        :popper-effect="tooltipEffect"
        :default-active="defaultActive"
      >
        <template v-for="item in menuData" :key="item.route">
          <el-sub-menu v-if="item.route === 'SystemManagement'" index="management" :aria-label="item.title">
            <template #title><el-icon><Setting /></el-icon><span>{{ item.title }}</span></template>
            <template v-for="child in item.children" :key="child.route">
              <el-menu-item v-if="child.route !== 'SystemManagement'" :index="routes[child.route].path"
                @click="device === 'mobile' && toggleSideBar()">{{ child.title }}</el-menu-item>
            </template>
          </el-sub-menu>
          <el-menu-item v-else :index="routes[item.route].path" :aria-label="item.title" class="submenu-title-noDropdown outer-most"
            @click="device === 'mobile' && toggleSideBar()">
            <el-icon>
              <User v-if="item.route === 'PersonalCenter'" />
              <Box v-else-if="item.route === 'ProductManagement'" />
              <OfficeBuilding v-else-if="item.route === 'WarehouseManagement'" />
              <HomeFilled v-else />
            </el-icon>
            <template #title><span>{{ item.title }}</span></template>
          </el-menu-item>
        </template>
      </el-menu>
    </el-scrollbar>
  </div>
</template>
