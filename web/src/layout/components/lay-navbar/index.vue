<script setup lang="ts">
import { Expand, Fold, Brush, SwitchButton, Files } from "@element-plus/icons-vue";
import { ref, watch } from "vue";
import { onClickOutside, useResizeObserver } from "@vueuse/core";
import { useRoute } from "vue-router";
import { useNav } from "../../hooks/useNav";
import { useDataThemeChange } from "../../hooks/useDataThemeChange";
import { useAuthStore } from "../../../store/modules/auth";
import GrantHistory from "../../../views/admin/GrantHistory.vue";
import LayTag from "../lay-tag/index.vue";

defineProps<{ hideTabs: boolean; expanded: boolean }>();
const auth = useAuthStore();
const { pureApp, toggleSideBar } = useNav();
const { setLayoutThemeColor, layoutTheme } = useDataThemeChange();
const route = useRoute();
const navigation = ref<HTMLElement>();
const tabs = ref<HTMLElement>();
const open = ref(false);
function dismissTabs() {
  if (!open.value) return;
  open.value = false;
  tabs.value?.querySelector("button")?.focus({ preventScroll: true });
}
useResizeObserver(navigation, () => {
  const bar = navigation.value;
  bar?.closest<HTMLElement>(".app-wrapper")?.style.setProperty("--bar-height", bar.offsetHeight + "px");
});
onClickOutside(tabs, () => { open.value = false; }, { ignore: [".el-dropdown__popper"] });
watch(() => route.path, () => { open.value = false; });
// 等主内容的 inert 状态切换完成再移动焦点。缩放到窄屏不应夺走输入框焦点。
watch([() => pureApp.sidebar.opened, () => pureApp.device], ([shown, device], [, previousDevice]) => {
  if (device !== "mobile" || previousDevice !== "mobile") return;
  if (shown) document.querySelector<HTMLElement>(".sidebar-logo-link")?.focus();
  else navigation.value?.querySelector<HTMLButtonElement>(".toggle-nav")?.focus({ preventScroll: true });
}, { flush: "post" });
</script>

<template>
  <header ref="navigation" class="navbar">
    <el-button v-if="!expanded" class="toggle-nav" text :icon="pureApp.sidebar.opened ? Fold : Expand"
      :aria-expanded="pureApp.sidebar.opened" :aria-label="pureApp.sidebar.opened ? '收起导航' : '展开导航'"
      :title="pureApp.sidebar.opened ? '收起导航' : '展开导航'" @click="toggleSideBar" />
    <div v-if="!hideTabs" ref="tabs" class="tabs" @keydown.esc="dismissTabs">
      <el-button text :icon="Files" aria-label="已打开的页面" title="已打开的页面" :aria-expanded="open" @click="open = !open">
        <span class="wide">页面切换</span>
      </el-button>
      <div v-if="open" class="tab-panel"><LayTag /></div>
    </div>
    <div class="spacer" />
    <GrantHistory />
    <router-link v-if="auth.account" class="identity" :to="{ name: 'PersonalCenter' }" title="个人中心">
      <strong v-if="auth.account.nickname && auth.account.nickname !== auth.account.username" class="nickname">{{ auth.account.nickname }}</strong>
      <span class="operator" dir="ltr">{{ auth.account.username }}</span>
    </router-link>
    <el-button text :icon="Brush" aria-label="切换菜单主题" title="切换菜单主题" :aria-pressed="layoutTheme.theme === 'light'"
      @click="setLayoutThemeColor(layoutTheme.theme === 'light' ? 'default' : 'light')" />
    <el-button text :icon="SwitchButton" aria-label="退出登录" title="退出登录" @click="auth.logout()">
      <span class="wide">退出登录</span>
    </el-button>
  </header>
</template>

<style scoped>
.navbar { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; min-height: 56px; padding: 5px var(--page-gap);
  background: var(--el-bg-color); border-bottom: 1px solid var(--el-border-color-light); }
.spacer { margin-left: auto; }
.navbar .el-button { margin: 0; padding-inline: 9px; font-weight: 500; min-width: 36px; }
.navbar :deep(.el-icon) { font-size: 18px; }
.tab-panel { position: absolute; top: 100%; inset-inline: 0; z-index: 5; background: white; box-shadow: 0 6px 12px rgb(23 46 69 / 9%); }
.identity { flex: 1 1 0; min-width: 0; max-width: max-content; display: grid; gap: 1px; padding-inline: 14px; margin-inline: 5px;
  border-inline: 1px solid var(--el-border-color-light); line-height: 1.35; }
.identity:hover { color: var(--el-color-primary); }
.nickname { font-size: 14px; max-width: 13em; white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
.operator { font-size: 14px; font-weight: 600; overflow-wrap: anywhere; }
.nickname + .operator { color: var(--el-text-color-regular); font-weight: 400; font-size: 13px; }
@media (max-width: 940px) {
  .wide, .nickname, .navbar :deep(.el-icon + span:has(.wide)) { display: none; }
  .navbar { padding-inline: 6px; gap: 1px; }
  .identity { padding-inline: 8px; margin-inline: 3px; }
  .nickname + .operator { font-weight: 600; color: inherit; }
}
@media (max-width: 560px) {
  .navbar { padding-inline: 2px; }
  .navbar .el-button { min-width: 38px; min-height: 44px; padding-inline: 6px; }
  .identity { padding-inline: 5px; margin-inline: 1px; }
}
</style>
