<script setup lang="ts">
import type { setType } from "./types";
import { useLayout } from "./hooks/useLayout";
import { useAppStoreHook } from "@/store/modules/app";
import { useSettingStoreHook } from "@/store/modules/settings";
import { useDataThemeChange } from "@/layout/hooks/useDataThemeChange";
import {
  h,
  ref,
  reactive,
  computed,
  onBeforeMount,
  defineComponent
} from "vue";
import { useGlobal, useDark } from "@pureadmin/utils";
import { useResizeObserver } from "@vueuse/core";

import { provideDirectoryPosition } from "../store/directoryPosition";
import { provideGrantDesk } from "../store/grantDesk";
import LayNavbar from "./components/lay-navbar/index.vue";
import LayContent from "./components/lay-content/index.vue";
import NavVertical from "./components/lay-sidebar/NavVertical.vue";

provideGrantDesk();
provideDirectoryPosition();
const appWrapperRef = ref();
const { isDark } = useDark();
const { layout } = useLayout();
const pureSetting = useSettingStoreHook();
const { $storage } = useGlobal<GlobalPropertiesApi>();

const set: setType = reactive({
  sidebar: computed(() => {
    return useAppStoreHook().sidebar;
  }),

  device: computed(() => {
    return useAppStoreHook().device;
  }),

  fixedHeader: computed(() => {
    return pureSetting.fixedHeader;
  }),

  classes: computed(() => {
    return {
      hideSidebar: !set.sidebar.opened,
      openSidebar: set.sidebar.opened,
      withoutAnimation: set.sidebar.withoutAnimation,
      mobile: set.device === "mobile"
    };
  }),

  hideTabs: computed(() => {
    return $storage?.configure.hideTabs;
  })
});

function setTheme(layoutModel: string) {
  window.document.body.setAttribute("layout", layoutModel);
  $storage.layout = {
    layout: `${layoutModel}`,
    theme: $storage.layout?.theme,
    darkMode: $storage.layout?.darkMode,
    sidebarStatus: $storage.layout?.sidebarStatus,
    epThemeColor: $storage.layout?.epThemeColor,
    themeColor: $storage.layout?.themeColor,
    overallStyle: $storage.layout?.overallStyle
  };
}

function toggle(device: string, bool: boolean) {
  useAppStoreHook().toggleDevice(device);
  useAppStoreHook().toggleSideBar(bool, "resize");
}

// 只在跨过断点时变更侧栏。窗口高度、软键盘及页面内容变化均保留用户的开合选择。
let lastSize: "mobile" | "compact" | "wide" | undefined;
function adapt(width: number, height: number) {
  if (width <= 0) return;
  const app = useAppStoreHook();
  app.setViewportSize({ width, height });
  const size = width <= 760 ? "mobile" : width <= 990 ? "compact" : "wide";
  if (lastSize === size) return;
  lastSize = size;
  setTheme(size === "mobile" ? "vertical" : app.layout);
  toggle(size === "mobile" ? "mobile" : "desktop", size === "wide" && !set.sidebar.isClickCollapse);
}

useResizeObserver(appWrapperRef, ([entry]) => {
  adapt(entry.contentRect.width, entry.contentRect.height);
});

onBeforeMount(() => {
  adapt(document.documentElement.clientWidth, document.documentElement.clientHeight);
  useDataThemeChange().dataThemeChange($storage.layout?.overallStyle);
});

const LayHeader = defineComponent({
  name: "LayHeader",
  render() {
    return h(
      "div",
      {
        class: { "fixed-header": set.fixedHeader },
        style: [
          set.hideTabs && layout.value.includes("horizontal")
            ? isDark.value
              ? "box-shadow: 0 1px 4px #0d0d0d"
              : "box-shadow: 0 1px 4px rgba(0, 21, 41, 0.08)"
            : ""
        ]
      },
      {
        default: () => [
          h(LayNavbar, { hideTabs: set.hideTabs, expanded: pureSetting.hiddenSideBar })
        ]
      }
    );
  }
});
</script>

<template>
  <div ref="appWrapperRef" :class="['app-wrapper', set.classes]"
    @keydown.esc="set.device === 'mobile' && set.sidebar.opened && toggle('mobile', false)">
    <button type="button" aria-label="收起导航"
      v-show="
        set.device === 'mobile' &&
        set.sidebar.opened &&
        layout.includes('vertical')
      "
      class="app-mask"
      @click="useAppStoreHook().toggleSideBar()"
    />
    <NavVertical
      v-show="
        !pureSetting.hiddenSideBar &&
        (layout.includes('vertical') || layout.includes('mix'))
      "
    />
    <div
      :inert="set.device === 'mobile' && set.sidebar.opened"
      :class="[
        'main-container',
        pureSetting.hiddenSideBar ? 'main-hidden' : ''
      ]"
    >
      <div v-if="set.fixedHeader">
        <LayHeader />
        <!-- 主体内容 -->
        <LayContent :fixed-header="set.fixedHeader" />
      </div>
      <el-scrollbar v-else>
        <el-backtop
          title="回到顶部"
          target=".main-container .el-scrollbar__wrap"
        >
          ↑
        </el-backtop>
        <LayHeader />
        <!-- 主体内容 -->
        <LayContent :fixed-header="set.fixedHeader" />
      </el-scrollbar>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.app-wrapper {
  position: relative;
  width: 100%;
  height: 100%;

  &::after {
    clear: both;
    display: table;
    content: "";
  }
}

.app-mask {
  position: fixed;
  top: 0;
  z-index: 2001;
  width: 100%;
  height: 100%;
  border: 0;
  background: #000;
  opacity: 0.3;
}

.re-screen {
  margin-top: 12px;
}
</style>
