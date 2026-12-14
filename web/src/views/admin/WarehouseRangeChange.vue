<script setup lang="ts">
import { computed } from "vue";
import { rangeDifference, rangeLabel, type WarehouseScope } from "../../api/warehouseScope";

const props = defineProps<{ before: WarehouseScope; after: WarehouseScope; field: "read" | "write" }>();
const from = computed(() => props.before[props.field]);
const to = computed(() => props.after[props.field]);
const diff = computed(() => rangeDifference(from.value, to.value));
const additions = computed(() => props.after.warehouses.filter(row => diff.value.added.includes(row.id)));
const removals = computed(() => props.before.warehouses.filter(row => diff.value.removed.includes(row.id)));
const retained = computed(() => props.after.warehouses.filter(row => to.value.warehouseIds.includes(row.id)));
const original = computed(() => props.before.warehouses.filter(row => from.value.warehouseIds.includes(row.id)));
</script>

<template>
  <section class="range-change">
    <h3>{{ field === "read" ? "仓库查看范围" : "已有仓库维护范围" }}</h3>
    <p>{{ rangeLabel(from) }}<template v-if="diff.changed"> → {{ rangeLabel(to) }}</template><span v-else>（不变）</span></p>
    <p v-if="diff.allAdded">扩大至所有现有仓库，也将自动包含未来新增仓库。</p>
    <p v-if="diff.allRemoved">不再包含未来新增仓库。{{ retained.length ? "仅保留下列仓库，其余全部移除。" : "移除全部现有仓库。" }}</p>
    <div v-if="additions.length" class="tags">
      <b>新增 {{ additions.length }}</b>
      <el-tag v-for="item in additions" :key="item.id" type="success">{{ item.name }} · {{ item.code }}</el-tag>
    </div>
    <p v-if="field === 'write' && (diff.allAdded || diff.added.length)" class="impact">
      如果员工同时拥有修改和启停权限，两项权限都可能在新纳入的仓库生效。
    </p>
    <div v-if="removals.length" class="tags">
      <b>移除 {{ removals.length }}</b>
      <el-tag v-for="item in removals" :key="item.id" type="danger">{{ item.name }} · {{ item.code }}</el-tag>
    </div>
    <details v-if="diff.allAdded && original.length" :open="original.length <= 3">
      <summary>原指定仓库（{{ original.length }}）</summary>
      <div class="tags"><el-tag v-for="item in original" :key="item.id" type="info">{{ item.name }} · {{ item.code }}</el-tag></div>
    </details>
    <details v-if="retained.length" :open="diff.allRemoved || !diff.changed && retained.length <= 3">
      <summary>调整后指定仓库（{{ retained.length }}）</summary>
      <div class="tags"><el-tag v-for="item in retained" :key="item.id">{{ item.name }} · {{ item.code }}</el-tag></div>
    </details>
  </section>
</template>

<style scoped>
.range-change { border: 1px solid var(--el-border-color); border-radius: 6px; padding: 12px 16px; }
h3 { font-weight: 600; color: var(--el-text-color-primary); }
.impact { margin-top: 6px; color: var(--el-text-color-primary); }
summary { cursor: pointer; color: var(--el-color-primary); }
.tags { display: flex; gap: 6px; flex-wrap: wrap; max-height: 120px; overflow-y: auto; margin-top: 6px; }
.tags .el-tag { white-space: normal; height: auto; max-width: 100%; line-height: 1.6; }
</style>
