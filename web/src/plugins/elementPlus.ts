import type { App } from "vue";
import {
  ElAlert, ElBreadcrumb, ElBreadcrumbItem, ElButton, ElCard, ElConfigProvider,
  ElBacktop, ElDropdown, ElDropdownItem, ElDropdownMenu, ElForm, ElFormItem, ElIcon, ElInput, ElMenu, ElMenuItem, ElScrollbar, ElSkeleton
} from "element-plus";

/** 只注册概览和纵向布局实际使用的模板组件。 */
export function useElementPlus(app: App) {
  for (const component of [
    ElAlert, ElBreadcrumb, ElBreadcrumbItem, ElButton, ElCard, ElConfigProvider,
    ElBacktop, ElDropdown, ElDropdownItem, ElDropdownMenu, ElForm, ElFormItem, ElIcon, ElInput, ElMenu, ElMenuItem, ElScrollbar, ElSkeleton
  ]) app.use(component);
}
