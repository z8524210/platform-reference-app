<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import { useNav } from "@/layout/hooks/useNav";
import LaySidebarLogo from "./components/SidebarLogo.vue";
import LaySidebarLeftCollapse from "./components/SidebarLeftCollapse.vue";
import { routes } from "@/api/access";
import { useAuthStore } from "@/store/modules/auth";
import { Setting, User, HomeFilled } from "@element-plus/icons-vue";

const route = useRoute();
const auth = useAuthStore();
const { pureApp, device, isCollapse, tooltipEffect, toggleSideBar } = useNav();
const showLogo = true;
const menuData = computed(() => auth.context?.menus ?? [{ route: "Overview" as const, title: "工程概览", children: [] }]);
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
        <template v-for="item in menuData" :key="item.route">
          <el-sub-menu v-if="item.route === 'SystemManagement'" index="management">
            <template #title><el-icon><Setting /></el-icon><span>{{ item.title }}</span></template>
            <template v-for="child in item.children" :key="child.route">
              <el-menu-item v-if="child.route !== 'SystemManagement'" :index="routes[child.route].path"
                @click="device === 'mobile' && toggleSideBar()">{{ child.title }}</el-menu-item>
            </template>
          </el-sub-menu>
          <el-menu-item v-else :index="routes[item.route].path" class="submenu-title-noDropdown outer-most"
            @click="device === 'mobile' && toggleSideBar()">
            <el-icon><User v-if="item.route === 'PersonalCenter'" /><HomeFilled v-else /></el-icon>
            <template #title><span>{{ item.title }}</span></template>
          </el-menu-item>
        </template>
      </el-menu>
    </el-scrollbar>
    <LaySidebarLeftCollapse
      v-if="device !== 'mobile'"
      :is-active="pureApp.sidebar.opened"
      @toggleClick="toggleSideBar"
    />
  </div>
</template>
