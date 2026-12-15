<script setup lang="ts">
import { computed } from "vue";
import { ElTreeSelect } from "element-plus";
import { findOrganization, matchesOrganization, type OrganizationOption } from "../../api/catalog";

// 每个入口只传本次获准的候选。空字符串只在选择组织上级时表示顶级，仓库没有这个选项。
const props = defineProps<{ id: string; options: OrganizationOption[]; allowTop?: boolean; placeholder?: string }>();
const model = defineModel<string>({ required: true });
const top = { id: "top", label: "顶级组织", path: "" };
const tree = computed(() => props.allowTop ? [top, ...props.options] : props.options);
const selected = computed(() => model.value ? findOrganization(props.options, model.value) : undefined);
const selection = computed({
  get: () => props.allowTop && !model.value ? top.id : selected.value?.id,
  set(id: string | undefined) {
    if (props.allowTop && id === top.id) model.value = "";
    else if (id && findOrganization(props.options, id)) model.value = id;
  }
});

function matches(keyword: string, data: Record<string, string>) {
  return matchesOrganization(keyword, data.label, data.path);
}
</script>

<template>
  <el-tree-select :id="id" v-model="selection" :data="tree" node-key="id" check-strictly filterable fit-input-width
    :indent="12" :filter-node-method="matches" popper-class="organization-tree-options" :disabled="!tree.length"
    :placeholder="placeholder || (tree.length ? '按名称、编码或路径搜索' : '暂无可选组织')" no-match-text="未找到组织，请更换关键词">
    <template #label>{{ allowTop && !model ? top.label : selected?.name }}</template>
    <template #default="{ data }">
      <span class="org-option">
        <span v-if="data.code" class="org-label"><strong>{{ data.name }}</strong> · {{ data.code }}</span>
        <span v-else class="org-label">{{ data.label }}</span>
        <span v-if="data.parentId" class="org-path">{{ data.path }}</span>
      </span>
    </template>
  </el-tree-select>
  <div v-if="selected" class="org-selection" aria-live="polite">{{ selected.path }} · {{ selected.code }}</div>
</template>

<style scoped>
.org-option, .org-path { display: block; }
.org-option { overflow-wrap: anywhere; padding-block: 7px; }
.org-label strong { font-weight: 600; }
.org-selection, .org-path { color: var(--el-text-color-regular); font-size: 13px; line-height: 1.5; }
.org-path { margin-top: 2px; font-weight: 400; }
.org-selection { width: 100%; margin-top: 6px; overflow-wrap: anywhere; }
</style>

<style>
/* 树弹层挂在表单之外。长路径可折行，深层节点仍保留可点击的文字宽度。 */
.organization-tree-options .el-tree-node__content,
.organization-tree-options .el-select-dropdown__item {
  height: auto;
  min-height: 32px;
  white-space: normal;
}
.organization-tree-options .el-select-dropdown__item { min-width: 150px; }
</style>
