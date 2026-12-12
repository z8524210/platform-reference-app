import type { App } from "vue";
import {
  ElAlert, ElAvatar, ElSwitch, ElBreadcrumb, ElBreadcrumbItem, ElButton, ElCard, ElConfigProvider,
  ElBacktop, ElDropdown, ElDropdownItem, ElDropdownMenu, ElForm, ElFormItem, ElIcon, ElInput, ElTable, ElTableColumn, ElPagination, ElDialog, ElTag, ElSubMenu, ElMenu, ElMenuItem, ElScrollbar, ElSkeleton
} from "element-plus";

/** 按需注册管理页面和纵向布局使用的组件。 */
export function useElementPlus(app: App) {
  for (const component of [
    ElAlert, ElAvatar, ElSwitch, ElBreadcrumb, ElBreadcrumbItem, ElButton, ElCard, ElConfigProvider,
    ElBacktop, ElDropdown, ElDropdownItem, ElDropdownMenu, ElForm, ElFormItem, ElIcon, ElInput, ElTable, ElTableColumn, ElPagination, ElDialog, ElTag, ElSubMenu, ElMenu, ElMenuItem, ElScrollbar, ElSkeleton
  ]) app.use(component);
}
