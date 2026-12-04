import { computed } from "vue";
import { getConfig } from "@/config";
import { useAppStoreHook } from "@/store/modules/app";
import { useGlobal } from "@pureadmin/utils";

export function useNav() {
  const pureApp = useAppStoreHook();
  const { $storage, $config } = useGlobal<GlobalPropertiesApi>();
  const isCollapse = computed(() => !pureApp.getSidebarStatus);
  const device = computed(() => pureApp.getDevice);
  const title = computed(() => $config.Title);
  const layout = computed(() => $storage.layout.layout);
  const tooltipEffect = getConfig().TooltipEffect as "light" | "dark";
  const getLogo = () => new URL("/logo.svg", import.meta.url).href;
  const toggleSideBar = () => pureApp.toggleSideBar();
  return { pureApp, isCollapse, device, title, layout, tooltipEffect, getLogo, toggleSideBar };
}
