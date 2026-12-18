<script setup lang="ts">
import { computed, nextTick, reactive, ref, shallowRef, watch } from "vue";
import { ElOption, ElSelect, type TableInstance } from "element-plus";
import { useElementSize } from "@vueuse/core";
import { organizationDirectory, organizationMatches, organizationStatus,
  type OrganizationNode, type OrganizationStatus } from "../../api/catalog";
import { sameRecord } from "./catalogForm";

const props = defineProps<{ roots: OrganizationNode[]; managed: boolean; busy: boolean; loading: boolean; error: string }>();
const emit = defineEmits<{
  open: [action: "新增组织" | "编辑组织" | "移动组织", node: OrganizationNode];
  toggle: [node: OrganizationNode];
  located: [node: OrganizationNode];
}>();
const tree = ref<TableInstance>();
const panel = ref<HTMLElement>();
const { width } = useElementSize(panel);
const narrow = computed(() => width.value < (props.managed ? 946 : 696));
const directory = computed(() => organizationDirectory(props.roots));
const inherited = computed(() => Array.from(directory.value.values()).some(({ node }) => node.enabled && !node.effective));
const draft = reactive({ keyword: "", status: "" as OrganizationStatus | "" });
const applied = shallowRef({ ...draft });
const pending = computed(() => draft.keyword.trim() !== applied.value.keyword || draft.status !== applied.value.status);
const filtering = computed(() => !!(applied.value.keyword || applied.value.status));
const matches = computed(() => organizationMatches(directory.value, applied.value.keyword, applied.value.status));
const location = shallowRef<{ id: string; code: string; created: boolean }>();
const target = computed(() => {
  const key = location.value;
  if (!key) return;
  const entry = directory.value.get(key.id);
  return sameRecord(key, entry?.node) ? entry : undefined;
});
const outsideResults = computed(() => location.value?.created && target.value && filtering.value &&
  !matches.value.some(item => item.node.id === location.value?.id));
const showingResults = computed(() => filtering.value && !target.value && !props.loading && !props.error && !!props.roots.length);
const notice = ref("");
const composing = ref(false);

function search() {
  if (props.loading || props.busy || props.error || composing.value) return;
  applied.value = { keyword: draft.keyword.trim(), status: draft.status };
  location.value = undefined;
  notice.value = "";
}

function reset() {
  draft.keyword = draft.status = "";
  applied.value = { ...draft };
  location.value = undefined;
  notice.value = "";
}

function rowClass({ row }: { row: OrganizationNode }) {
  return row.id === target.value?.node.id ? "is-located" : "";
}

// 焦点只在本页内按已验证的十进制 ID 查找，行号和名称都可能随刷新改变。
function focus(selector: string) {
  const element = panel.value?.querySelector<HTMLElement>(selector);
  element?.focus({ preventScroll: true });
  element?.scrollIntoView({ block: "center", inline: "nearest" });
  return element && document.activeElement === element ? element : undefined;
}

async function locate({ id, code }: Pick<OrganizationNode, "id" | "code">, created = false) {
  if (!sameRecord({ id, code }, directory.value.get(id)?.node)) {
    location.value = undefined;
    notice.value = "未在当前组织树中找到对应记录，请刷新后核对。";
    return;
  }
  location.value = { id, code, created };
  notice.value = "";
  await nextTick();
  const entry = target.value;
  if (!tree.value || !entry || entry.node.id !== id) return;
  // 树与结果切换时保留其他分支的折叠状态，仅展开实际目标的祖先。
  for (let parent = entry.parent; parent; parent = parent.parent) {
    tree.value.toggleRowExpansion(parent.node, true);
  }
  await nextTick();
  if (target.value !== entry) return;
  const cell = focus(`[data-org-id="${id}"]`);
  if (!cell) {
    location.value = undefined;
    notice.value = "暂时无法定位该组织，请刷新后重试。";
    return;
  }
  if (created) {
    emit("located", entry.node);
    await nextTick();
    if (target.value === entry && document.activeElement === cell) {
      cell.scrollIntoView({ block: "center", inline: "nearest" });
    }
  }
}

// 新建组织可能不在当前搜索结果内。只切换到最新树，不改写原筛选或输入中的草稿。
function locateCreated(id: string, code: string) {
  if (props.managed && !props.busy && !props.loading && !props.error) void locate({ id, code }, true);
}
function reviewCode(code: string) {
  if (!props.managed || props.loading || props.error || props.busy) return;
  draft.keyword = code;
  draft.status = "";
  search();
}
defineExpose({ locateCreated, reviewCode });

async function back() {
  const id = location.value?.id;
  location.value = undefined;
  await nextTick();
  if (!showingResults.value || !focus(`[data-match-id="${id}"]`)) focus("#organization-keyword");
}

// 重读过程中不展示旧树。只有拿到完整新树才能决定原目标是否仍然匹配、路径是否变化。
watch(() => props.loading, loading => {
  if (loading || props.error) return;
  if (!inherited.value) {
    if (draft.status === "上级已停用") draft.status = "";
    if (applied.value.status === "上级已停用") {
      reset();
      notice.value = "当前没有因上级停用而失效的组织，已恢复完整组织树。";
      return;
    }
  }
  const key = location.value;
  if (!key) return;
  if (target.value && (key.created || matches.value.some(item => item.node.id === key.id))) {
    void locate(key, key.created);
  } else {
    notice.value = target.value ? "原定位组织已不符合查询条件。" : "当前组织树已无原定位组织。";
    location.value = undefined;
  }
}, { flush: "post" });
</script>

<template>
  <div ref="panel">
    <form class="filter-bar org-search" role="search" aria-label="查询组织" @submit.prevent="search">
      <div class="filter-field">
        <label for="organization-keyword">组织名称、编码或路径</label>
        <el-input id="organization-keyword" v-model="draft.keyword" aria-describedby="organization-state"
          :disabled="loading || busy" clearable @compositionstart="composing = true" @compositionend="composing = false" />
      </div>
      <div class="filter-field filter-status">
        <label for="organization-status">状态</label>
        <el-select id="organization-status" v-model="draft.status" aria-label="组织状态" placeholder="全部状态" :disabled="loading || busy">
          <el-option value="" label="全部状态" />
          <el-option value="启用" label="启用" />
          <el-option value="停用" label="停用" />
          <el-option v-if="inherited" value="上级已停用" label="上级已停用" />
        </el-select>
      </div>
      <div class="filter-actions">
        <el-button native-type="submit" type="primary" :disabled="loading || busy || !!error">查询</el-button>
        <el-button :disabled="loading || busy" @click="reset">重置</el-button>
      </div>
      <span id="organization-state" class="sr-only" role="status">{{ pending ? "按回车或查询应用新条件。" : "" }}</span>
    </form>
    <div v-if="notice" class="org-summary" role="status">{{ notice }}</div>
    <div v-if="showingResults || target" class="org-summary" role="status">
      <strong v-if="outsideResults">新组织不在原搜索结果中</strong>
      <strong v-else-if="filtering">找到 {{ matches.length }} 个组织</strong>
      <span v-if="applied.keyword">关键词「{{ applied.keyword }}」</span>
      <span v-if="applied.status">{{ applied.status }}</span>
      <div v-if="target" class="org-target">
        <span>当前定位　{{ target.path }} · {{ target.node.code }}</span>
        <el-button type="primary" link :disabled="busy" @click="back">{{ filtering ? "返回搜索结果" : "取消定位" }}</el-button>
      </div>
    </div>
    <template v-if="showingResults">
      <table v-if="matches.length" class="org-results" aria-label="组织搜索结果">
        <thead><tr>
          <th>组织名称</th><th v-if="!narrow">组织编码</th><th v-if="!narrow">完整路径</th>
          <th v-if="!narrow" class="status">状态</th><th class="locate">操作</th>
        </tr></thead>
        <tbody>
          <tr v-for="{ node, path } in matches" :key="node.id">
            <td>
              <strong>{{ node.name }}</strong>
              <template v-if="narrow">
                <span class="compact-line">{{ node.code }} · {{ organizationStatus(node) }}</span>
                <span class="compact-line org-path">{{ path }}</span>
              </template>
            </td>
            <td v-if="!narrow">{{ node.code }}</td>
            <td v-if="!narrow" class="org-path">{{ path }}</td>
            <td v-if="!narrow">{{ organizationStatus(node) }}</td>
            <td><button class="locate-action" :data-match-id="node.id" :disabled="busy" @click="locate(node)">在树中定位</button></td>
          </tr>
        </tbody>
      </table>
      <div v-else class="no-match">没有匹配的组织，请更换关键词或状态。</div>
    </template>
    <el-table v-show="!showingResults" ref="tree" class="org-tree" :data="roots" row-key="id" default-expand-all
      :row-class-name="rowClass" :indent="narrow ? 12 : 16" :empty-text="loading ? '读取中…' : error ? '尚未取得组织树' : '暂无组织'">
      <el-table-column prop="name" label="组织名称" :min-width="narrow ? 130 : 210">
        <template #default="{ row }">
          <span :data-org-id="row.id" tabindex="-1">{{ row.name }}</span>
          <template v-if="narrow">
            <span class="compact-line">{{ row.code }}</span>
            <span class="compact-line">{{ organizationStatus(row) }} · 排序 {{ row.sortOrder }}</span>
            <span v-if="row.description" class="compact-line">{{ row.description }}</span>
          </template>
        </template>
      </el-table-column>
      <el-table-column v-if="!narrow" prop="code" label="组织编码" min-width="145" />
      <el-table-column v-if="!narrow" prop="sortOrder" label="排序" width="90" />
      <el-table-column v-if="!narrow" prop="description" label="说明" min-width="135" show-overflow-tooltip />
      <el-table-column v-if="!narrow" label="状态" width="116"><template #default="{ row }">
        <el-tag :type="row.effective ? 'success' : 'info'">{{ organizationStatus(row) }}</el-tag>
      </template></el-table-column>
      <el-table-column v-if="managed" label="操作" :width="narrow ? 132 : 250" :class-name="narrow ? 'org-actions compact' : 'org-actions'"><template #default="{ row }">
        <el-button link type="primary" :disabled="busy || !row.effective" @click="emit('open', '新增组织', row)">新增下级</el-button>
        <el-button link type="primary" :disabled="busy" @click="emit('open', '编辑组织', row)">编辑</el-button>
        <el-button link type="primary" :disabled="busy" @click="emit('open', '移动组织', row)">移动</el-button>
        <el-button link :type="row.enabled ? 'danger' : 'primary'" :disabled="busy" @click="emit('toggle', row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
      </template></el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.org-summary { display: flex; align-items: center; flex-wrap: wrap; margin-bottom: 12px;
  gap: 6px 14px; color: var(--el-text-color-regular); font-size: 14px; overflow-wrap: anywhere; }
.org-summary strong, .org-results strong { color: var(--el-text-color-primary); font-weight: 600; }
.org-target { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; width: 100%; }
.org-target span { min-width: 0; }
.org-results { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 14px; color: var(--el-text-color-regular); }
.org-results th, .org-results td {
  padding: 9px 12px;
  text-align: left;
  overflow-wrap: anywhere;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.org-results th { color: var(--el-text-color-secondary); font-weight: 600; }
.org-results .status { width: 104px; }
.org-results .locate { width: 100px; }
.org-results tbody tr:hover { background: var(--el-fill-color-light); }
.locate-action {
  border: 0;
  background: transparent;
  padding: 0;
  min-height: 32px;
  font: inherit;
  font-weight: 500;
  color: var(--el-color-primary);
  cursor: pointer;
}
.locate-action:hover:not(:disabled) { text-decoration: underline; }
.locate-action:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: 1px; }
.locate-action:disabled { color: var(--el-text-color-disabled); cursor: not-allowed; }
.no-match { color: var(--el-text-color-secondary); text-align: center; padding-block: 22px; font-size: 14px; }
.org-tree :deep(tr.is-located > td.el-table__cell) { background-color: var(--el-color-primary-light-9); }
.org-tree :deep(tr.is-located > td:first-child) { box-shadow: inset 3px 0 var(--el-color-primary); }
.org-tree :deep(.el-table__indent) { max-width: max(0px, 100% - 88px); }
.org-tree :deep(.cell) { overflow-wrap: anywhere; }
.compact-line { display: block; font-size: 13px; color: var(--el-text-color-regular); }
:deep(.org-actions.compact .cell) { display: flex; flex-wrap: wrap; gap: 4px 10px; }
:deep(.org-actions.compact .el-button) { margin-left: 0; min-height: 32px; }
@media (max-width: 760px) {
  .org-search .filter-field:first-child { width: calc(100% - 119px); }
  .org-results th, .org-results td { padding-inline: 4px; }
  .org-results .locate { width: 82px; }
  .org-path { margin-top: 4px; }
}
</style>
