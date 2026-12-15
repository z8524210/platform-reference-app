<script setup lang="ts">
import { computed } from "vue";
import { rangeDifference, rangeLabel, type ScopeRange, type WarehouseScope } from "../../api/warehouseScope";

const props = defineProps<{ before: WarehouseScope; after: WarehouseScope; field: "read" | "write" }>();
const from = computed(() => props.before[props.field]);
const to = computed(() => props.after[props.field]);
const diff = computed(() => rangeDifference(from.value, to.value));
const additions = computed(() => props.after.warehouses.filter(row => diff.value.added.includes(row.id)));
const removals = computed(() => props.before.warehouses.filter(row => diff.value.removed.includes(row.id)));
const retained = computed(() => props.after.warehouses.filter(row => to.value.warehouseIds.includes(row.id)));
const original = computed(() => props.before.warehouses.filter(row => from.value.warehouseIds.includes(row.id)));
// 查看与维护的前后名单都相同，才可只列一次变更明细。
const sameList = computed(() => props.field === "write" && (retained.value.length || original.value.length) &&
  !rangeDifference(props.before.read, from.value).changed && !rangeDifference(props.after.read, to.value).changed);
// 两个范围对未来新增仓库的影响在下方单独核对。
const label = (scope: ScopeRange) => scope.mode === "ALL" ? "全部仓库" : rangeLabel(scope);
</script>

<template>
  <section class="range-change">
    <h3>{{ field === "read" ? "仓库查看范围" : "已有仓库维护范围" }}</h3>
    <div class="comparison">
      <p>
        <template v-if="!diff.changed">{{ label(to) }}（不变）</template>
        <template v-else-if="label(from) === label(to)"><strong>{{ label(to) }}</strong>（名单变更）</template>
        <template v-else>{{ label(from) }} → <strong>{{ label(to) }}</strong></template>
        <span v-if="sameList">，名单与查看范围相同</span>
      </p>
      <template v-if="!sameList">
        <p v-if="diff.allRemoved">{{ retained.length ? "仅保留指定仓库，其余全部移除。" : "移除全部现有仓库。" }}</p>
        <div v-if="additions.length" class="tags">
          <b>新增 {{ additions.length }}</b>
          <el-tag v-for="item in additions" :key="item.id" type="success">{{ item.name }} · {{ item.code }}</el-tag>
        </div>
        <div v-if="removals.length" class="tags">
          <b>移除 {{ removals.length }}</b>
          <el-tag v-for="item in removals" :key="item.id" type="danger">{{ item.name }} · {{ item.code }}</el-tag>
        </div>
        <details v-if="diff.allAdded && original.length" :open="original.length <= 3">
          <summary>原指定仓库（{{ original.length }}）</summary>
          <div class="tags"><el-tag v-for="item in original" :key="item.id" type="info">{{ item.name }} · {{ item.code }}</el-tag></div>
        </details>
        <div v-if="!diff.changed && retained.length && retained.length <= 3" class="tags">
          <el-tag v-for="item in retained" :key="item.id">{{ item.name }} · {{ item.code }}</el-tag>
        </div>
        <details v-else-if="retained.length > additions.length" :open="diff.allRemoved">
          <summary>调整后指定仓库（{{ retained.length }}）</summary>
          <div class="tags"><el-tag v-for="item in retained" :key="item.id">{{ item.name }} · {{ item.code }}</el-tag></div>
        </details>
      </template>
      <p v-if="field === 'write' && (diff.allAdded || diff.added.length)" class="impact">
        同时拥有修改和启停权限时，两项权限都可能在新纳入的仓库生效。
      </p>
    </div>
  </section>
</template>

<style scoped>
.range-change { display: grid; grid-template-columns: var(--scope-columns); gap: 4px 16px; padding: 10px 0; border-bottom: 1px solid var(--el-border-color-lighter); }
h3, strong { font-size: 14px; font-weight: 600; color: var(--el-text-color-primary); }
.comparison { display: grid; grid-template-columns: minmax(0, 1fr); gap: 5px; }
.impact, details, .tags { font-size: 13px; }
summary { cursor: pointer; color: var(--el-color-primary); }
.tags { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; max-height: 120px; overflow-y: auto; }
details .tags { margin-top: 4px; }
.tags .el-tag { white-space: normal; height: auto; max-width: 100%; line-height: 1.6; }
</style>
