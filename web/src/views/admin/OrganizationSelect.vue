<script setup lang="ts">
import { computed, onMounted, onUpdated, ref } from "vue";
import { ElTreeSelect } from "element-plus";
import { findOrganization, searchOrganizations, type OrganizationOption } from "../../api/catalog";

// 每个入口只传本次获准的候选。空字符串只在选择组织上级时表示顶级，仓库没有这个选项。
defineOptions({ inheritAttrs: false });
const props = defineProps<{
  id: string; options: OrganizationOption[]; allowTop?: boolean; placeholder?: string;
  ariaRequired?: boolean; ariaInvalid?: string; ariaDescribedby?: string;
}>();
const model = defineModel<string>({ required: true });
const top = { id: "top", label: "顶级组织", path: "" };
const keyword = ref("");
const expanded = ref(false);
const tree = computed(() => {
  const matches = searchOrganizations(props.options, keyword.value);
  return props.allowTop && top.label.includes(keyword.value) ? [top, ...matches] : matches;
});
const selected = computed(() => model.value ? findOrganization(props.options, model.value) : undefined);
const selection = computed({
  get: () => props.allowTop && !model.value ? top.id : selected.value?.id,
  set(id: string | undefined) {
    if (props.allowTop && id === top.id) model.value = "";
    else if (id && findOrganization(props.options, id)) model.value = id;
  }
});

function search(value: string) {
  keyword.value = value.trim();
}
function onVisibleChange(visible: boolean) {
  expanded.value = visible;
  if (!visible) keyword.value = "";
}

// 当前 TreeSelect 只把 id 和 aria-label 传给内部组合框。其他校验属性必须关联到实际接收焦点的输入框。
function syncAria() {
  const input = document.getElementById(props.id);
  if (!input) return;
  for (const [name, value] of Object.entries({
    "aria-required": props.ariaRequired,
    "aria-invalid": props.ariaInvalid,
    "aria-describedby": props.ariaDescribedby
  })) {
    if (value) input.setAttribute(name, String(value));
    else input.removeAttribute(name);
  }
}
onMounted(syncAria);
onUpdated(syncAria);
</script>

<template>
  <el-tree-select v-bind="$attrs" :id="id" v-model="selection" :data="tree" node-key="id" check-strictly filterable fit-input-width
    default-expand-all :persistent="false" :indent="0" :filter-method="search" :filter-node-method="() => true"
    popper-class="organization-tree-options" :disabled="!allowTop && !options.length"
    @visible-change="onVisibleChange" @keydown.esc.capture="search('')"
    :placeholder="placeholder || (allowTop || options.length ? '按名称、编码或路径搜索' : '暂无可选组织')">
    <template #empty><span role="status">未找到组织，请更换关键词</span></template>
    <template v-if="keyword && tree.length" #header>
      <span class="org-count" role="status">找到 {{ tree.length }} {{ tree[0] === top ? '项' : '个组织' }}</span>
    </template>
    <template #label>{{ allowTop && !model ? top.label : selected?.name }}</template>
    <template #default="{ data }">
      <span class="org-option" :class="{ 'org-hit': keyword }">
        <span v-if="data.code" class="org-label">{{ data.name }}<span class="org-code"> · {{ data.code }}</span></span>
        <span v-else class="org-label">{{ data.label }}</span>
        <span v-if="keyword && data.parentId" class="org-path">{{ data.path }}</span>
      </span>
    </template>
  </el-tree-select>
  <div v-if="selected" class="org-selection" :class="{ covered: expanded }" aria-live="polite">{{ selected.path }} · {{ selected.code }}</div>
</template>

<style scoped>
.org-option, .org-path { display: block; }
.org-option { overflow-wrap: anywhere; padding-block: 6px; }
.org-hit .org-label { font-weight: 600; }
.org-code, .org-count, .org-selection, .org-path {
  color: var(--el-text-color-regular);
  font-size: 13px;
  font-weight: 400;
  line-height: 1.5;
}
.org-path { margin-top: 2px; }
.org-selection { width: 100%; margin-top: 6px; overflow-wrap: anywhere; }
/* 保留路径占位，避免弹层盖住半行文字或打开时表单跳动。 */
.org-selection.covered { visibility: hidden; }
</style>

<style>
/* 弹层挂在表单之外。以当前分支剩余宽度限制缩进，避免深层节点挤出窄屏。 */
.organization-tree-options .el-tree-node__children { padding-left: clamp(0px, 100% - 180px, 16px); }
.organization-tree-options .el-tree-node__content,
.organization-tree-options .el-select-dropdown__item {
  height: auto;
  min-height: 32px;
  white-space: normal;
}
.organization-tree-options .el-select-dropdown__item { min-width: 0; }
.organization-tree-options .el-tree-node__content:has(.org-hit) .el-tree-node__expand-icon { display: none; }
.organization-tree-options .el-select-dropdown__item:has(.org-hit) { padding-left: 20px; }
</style>
