<script setup lang="ts">
import { computed, ref } from "vue";
import { ElCheckbox, ElOption, ElSelect } from "element-plus";
import { ArrowRight, Expand, Fold } from "@element-plus/icons-vue";
import { permissionCategories, permissionMeta } from "../../api/permissionDirectory";

const props = defineProps<{
  modules: string[];
  matches: { module: string; items: unknown[] }[];
  filtered: boolean;
  expand: boolean;
  page: number;
  total: number;
  disabled: boolean;
  remote?: boolean;
  simple?: boolean;
}>();
const emit = defineEmits<{ reset: []; page: [number: number] }>();
const selected = defineModel<string>("selected", { required: true });
const keyword = defineModel<string>("keyword", { required: true });
const size = defineModel<number>("size", { required: true });
const codes = ref(false);
const compact = ref(false);
const folded = ref(new Set<string>());
const counts = computed(() => new Map(props.matches.map(group => [group.module, group.items.length])));
const categories = computed(() => permissionCategories.map(group => {
  const children = group.modules.filter(name => props.modules.includes(name));
  return { name: group.name, children, count: children.reduce((sum, name) => sum + (counts.value.get(name) ?? 0), 0) };
}).filter(group => group.children.length));
const totalMatches = computed(() => props.matches.reduce((sum, group) => sum + group.items.length, 0));
const allOpen = computed(() => categories.value.every(group => !folded.value.has(group.name)));
const expanded = (name: string) => props.expand || !folded.value.has(name);
function toggle(name: string) {
  if (folded.value.has(name)) folded.value.delete(name);
  else folded.value.add(name);
}
function showCode(code: string) {
  const term = keyword.value.trim().toLowerCase();
  return codes.value || permissionMeta(code).kind === "未分类" || (!props.simple && !!term && code.toLowerCase().includes(term));
}
</script>

<template>
  <div class="permission-browser">
    <div class="workspace">
      <nav v-show="!simple" class="modules" :class="{ compact }" aria-label="权限分类">
        <div class="tree">
          <header>
            <strong>权限分类</strong>
            <small v-if="expand && !remote">匹配数</small>
            <el-button v-if="!expand && categories.length" link type="primary"
              @click="folded = new Set(allOpen ? categories.map(group => group.name) : [])">
              {{ allOpen ? '全部收起' : '全部展开' }}
            </el-button>
          </header>
          <button type="button" class="node" aria-label="全部模块" :aria-pressed="!selected" @click="selected = ''">
            全部模块<small v-if="!remote">{{ totalMatches }}</small>
          </button>
          <section v-for="group in categories" :key="group.name">
            <div class="branch">
              <button type="button" class="arrow" :aria-expanded="expanded(group.name)" :disabled="expand"
                :aria-label="(expanded(group.name) ? '收起' : '展开') + group.name" @click="toggle(group.name)">
                <el-icon><ArrowRight /></el-icon>
              </button>
              <button type="button" class="node" :aria-label="group.name" :aria-pressed="selected === group.name"
                @click="selected = group.name">{{ group.name }}<small v-if="!remote">{{ group.count }}</small></button>
            </div>
            <div v-show="expanded(group.name)">
              <button v-for="name in group.children" :key="name" type="button" class="node child" :data-group="name"
                :aria-label="name" :aria-pressed="selected === name" @click="selected = name">
                {{ name }}<small v-if="!remote">{{ counts.get(name) ?? 0 }}</small>
              </button>
            </div>
          </section>
          <button v-if="modules.includes('其他权限')" type="button" class="node" aria-label="其他权限"
            :aria-pressed="selected === '其他权限'" @click="selected = '其他权限'">
            其他权限<small v-if="!remote">{{ counts.get('其他权限') ?? 0 }}</small>
          </button>
        </div>
        <el-select id="permission-module" v-model="selected" class="module-picker" placeholder="全部模块" aria-label="业务模块">
          <el-option label="全部模块" value="" />
          <template v-for="group in categories" :key="group.name">
            <el-option :label="group.name" :value="group.name" />
            <el-option v-for="name in group.children" :key="name" :label="name" :value="name" style="padding-left: 36px" />
          </template>
          <el-option v-if="modules.includes('其他权限')" label="其他权限" value="其他权限" />
        </el-select>
      </nav>
      <div class="results">
        <div v-show="!simple" class="toolbar">
          <div class="heading">
            <el-button link :icon="compact ? Expand : Fold" :aria-label="compact ? '显示权限分类' : '隐藏权限分类'"
              :title="compact ? '显示权限分类' : '隐藏权限分类'" @click="compact = !compact" />
            <strong>{{ selected || '全部权限' }}</strong>
          </div>
          <el-input id="permission-keyword" v-model="keyword" clearable placeholder="搜索权限名称、编码或模块"
            aria-label="搜索权限名称、编码或模块" />
          <slot name="filters" />
          <el-button :disabled="!filtered" @click="emit('reset')">清空筛选</el-button>
        </div>
        <div v-if="!simple && !remote && selected && keyword.trim() && totalMatches > total" class="more">
          <el-button link type="primary" @click="selected = ''">查看全部模块的 {{ totalMatches }} 项匹配结果</el-button>
        </div>
        <slot :show-code="showCode" />
        <footer v-if="total">
          <el-pagination v-if="!remote" :current-page="page" :total="total" :page-size="size" :disabled="disabled"
            :page-sizes="[10, 20, 50, 100]" :pager-count="5" :layout="total > size ? 'total, prev, pager, next, sizes' : total > 10 ? 'total, sizes' : 'total'"
            @update:current-page="emit('page', $event)" @update:page-size="size = $event" />
          <el-checkbox v-model="codes">显示编码</el-checkbox>
        </footer>
      </div>
    </div>
  </div>
</template>

<style scoped>
.permission-browser { container: permissions / inline-size; min-width: 0; min-height: 0; }
.workspace { display: flex; height: 100%; gap: 20px; font-size: 14px; color: var(--el-text-color-regular); }
.modules { flex: 0 0 168px; padding-right: 16px; border-right: 1px solid var(--el-border-color-lighter); overflow: auto; }
.tree header, .node, .branch, .arrow, .heading, .toolbar, footer { display: flex; align-items: center; }
.tree header, .node, footer { justify-content: space-between; }
.tree header { min-height: 32px; padding-left: 8px; margin-bottom: 12px; }
strong { color: var(--el-text-color-primary); font-weight: 600; }
.node, .arrow { height: 36px; border: 0; background: transparent; border-radius: 4px; color: inherit; cursor: pointer; }
.node { padding: 0 10px; width: 100%; gap: 4px; }
.node:hover, .arrow:enabled:hover { background: var(--el-fill-color-light); }
.node[aria-pressed="true"] { background: var(--el-color-primary-light-9); color: var(--el-color-primary); font-weight: 600; }
.node small { color: var(--el-text-color-regular); font-size: 12px; font-weight: 400; }
.branch { margin-top: 4px; }
.branch .node { padding-left: 0; font-weight: 600; }
.arrow { justify-content: center; flex: 0 0 26px; font-size: 12px; }
.arrow[aria-expanded="true"] .el-icon { transform: rotate(90deg); }
.arrow:disabled { cursor: default; }
.child { padding-left: 36px; }
.module-picker, .compact { display: none; }
.results { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 12px; }
.toolbar { flex-wrap: wrap; gap: 8px 12px; }
.heading { gap: 6px; }
.heading .el-button { font-size: 17px; }
.toolbar .el-input { flex: 1 1 190px; max-width: 280px; }
footer { gap: 4px 12px; flex-wrap: wrap; }
footer .el-pagination { margin: 0; flex-wrap: wrap; min-width: 0; row-gap: 4px; }
@container permissions (max-width: 970px) {
  .workspace { gap: 12px; }
  .modules { flex-basis: 148px; padding-right: 8px; }
}
@container permissions (max-width: 849px) {
  .workspace { flex-direction: column; gap: 8px; }
  .modules { flex: none; padding: 0; border: none; }
  .compact { display: block; }
  .tree, .heading { display: none; }
  .module-picker { display: block; width: 100%; }
  .results { min-height: 0; gap: 8px; }
  .toolbar { gap: 8px; }
  .toolbar .el-input { max-width: none; }
}
</style>
