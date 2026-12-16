<script setup lang="ts">
import { computed, nextTick, reactive, ref, shallowRef, watch } from "vue";
import { ElOption, ElSelect, type TableInstance } from "element-plus";
import { useMediaQuery } from "@vueuse/core";
import { organizationDirectory, organizationMatches, organizationStatus,
  type OrganizationNode, type OrganizationStatus } from "../../api/catalog";

const props = defineProps<{ roots: OrganizationNode[]; managed: boolean; busy: boolean; loading: boolean; error: string }>();
const emit = defineEmits<{
  open: [action: "新增组织" | "编辑组织" | "移动组织", node: OrganizationNode];
  toggle: [node: OrganizationNode];
}>();
const narrow = useMediaQuery("(max-width: 760px)");
const tree = ref<TableInstance>();
const panel = ref<HTMLElement>();
const directory = computed(() => organizationDirectory(props.roots));
const inherited = computed(() => Array.from(directory.value.values()).some(({ node }) => node.enabled && !node.effective));
const draft = reactive({ keyword: "", status: "" as OrganizationStatus | "" });
const applied = shallowRef({ ...draft });
const filtering = computed(() => !!(applied.value.keyword || applied.value.status));
const matches = computed(() => organizationMatches(directory.value, applied.value.keyword, applied.value.status));
const targetId = ref("");
const target = computed(() => directory.value.get(targetId.value));
const showingResults = computed(() => filtering.value && !target.value && !props.loading && !props.error && !!props.roots.length);
const notice = ref("");

function search() {
  if (props.loading || props.busy || props.error) return;
  applied.value = { keyword: draft.keyword.trim(), status: draft.status };
  targetId.value = notice.value = "";
}

function reset() {
  draft.keyword = draft.status = "";
  applied.value = { ...draft };
  targetId.value = notice.value = "";
}

function rowClass({ row }: { row: OrganizationNode }) {
  return row.id === targetId.value ? "is-located" : "";
}

// 焦点只在本页内按已验证的十进制 ID 查找，行号和名称都可能随刷新改变。
function focus(selector: string) {
  const element = panel.value?.querySelector<HTMLElement>(selector);
  element?.focus({ preventScroll: true });
  element?.scrollIntoView({ block: "center", inline: "nearest" });
}

async function locate(id: string) {
  targetId.value = id;
  notice.value = "";
  await nextTick();
  const entry = target.value;
  if (!tree.value || !entry || entry.node.id !== id) return;
  // 树与结果切换时保留其他分支的折叠状态，仅展开实际目标的祖先。
  for (let parent = entry.parent; parent; parent = parent.parent) {
    tree.value.toggleRowExpansion(parent.node, true);
  }
  await nextTick();
  if (target.value === entry) focus(`[data-org-id="${id}"]`);
}

async function back() {
  const id = targetId.value;
  targetId.value = "";
  await nextTick();
  if (showingResults.value) focus(`[data-match-id="${id}"]`);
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
  if (!targetId.value) return;
  if (matches.value.some(item => item.node.id === targetId.value)) {
    void locate(targetId.value);
  } else {
    notice.value = target.value ? "原定位组织已不符合查询条件。" : "当前组织树已无原定位组织。";
    targetId.value = "";
  }
}, { flush: "post" });
</script>

<template>
  <div ref="panel">
    <el-form class="org-search" :disabled="loading || busy" @submit.prevent="search">
      <el-input id="organization-keyword" v-model="draft.keyword" aria-label="组织名称、编码或路径"
        placeholder="组织名称、编码或路径" clearable />
      <el-select v-model="draft.status" aria-label="组织状态" placeholder="全部状态">
        <el-option value="" label="全部状态" />
        <el-option value="启用" label="启用" />
        <el-option value="停用" label="停用" />
        <el-option v-if="inherited" value="上级已停用" label="上级已停用" />
      </el-select>
      <div>
        <el-button native-type="submit" type="primary" :disabled="!!error">查询</el-button>
        <el-button @click="reset">重置</el-button>
      </div>
    </el-form>
    <div v-if="notice" class="org-summary" role="status">{{ notice }}</div>
    <div v-if="showingResults || target" class="org-summary" role="status">
      <strong>找到 {{ matches.length }} 个组织</strong>
      <span v-if="applied.keyword">关键词「{{ applied.keyword }}」</span>
      <span>{{ applied.status || "全部状态" }}</span>
      <el-button v-if="target" type="primary" link :disabled="busy" @click="back">返回搜索结果</el-button>
      <div v-if="target" class="org-target">当前定位　{{ target.path }} · {{ target.node.code }}</div>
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
            <td><button class="locate-action" :data-match-id="node.id" :disabled="busy" @click="locate(node.id)">在树中定位</button></td>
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
      <el-table-column v-if="managed" label="操作" :width="narrow ? 132 : 250" class-name="org-actions"><template #default="{ row }">
        <el-button link type="primary" :disabled="busy || !row.effective" @click="emit('open', '新增组织', row)">新增下级</el-button>
        <el-button link type="primary" :disabled="busy" @click="emit('open', '编辑组织', row)">编辑</el-button>
        <el-button link type="primary" :disabled="busy" @click="emit('open', '移动组织', row)">移动</el-button>
        <el-button link :disabled="busy" @click="emit('toggle', row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
      </template></el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.org-search, .org-summary { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
.org-search .el-input { width: min(100%, 280px); }
.org-search .el-select { width: 138px; }
.org-summary { gap: 6px 14px; color: var(--el-text-color-regular); font-size: 14px; overflow-wrap: anywhere; }
.org-summary strong, .org-results strong { color: var(--el-text-color-primary); font-weight: 600; }
.org-target { width: 100%; }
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
@media (max-width: 760px) {
  .org-search .el-input { width: 100%; }
  .org-search .el-select { flex: 1; min-width: 110px; }
  .org-results th, .org-results td { padding-inline: 4px; }
  .org-results .locate { width: 82px; }
  .org-path { margin-top: 4px; }
  :deep(.org-actions .cell) { display: flex; flex-wrap: wrap; gap: 4px 10px; }
  :deep(.org-actions .el-button) { margin-left: 0; min-height: 28px; }
}
</style>
