<script setup lang="ts">
import { computed } from "vue";
import { useGrantDesk, type Item } from "../../store/grantDesk";

const props = defineProps<{ item: Item }>();
const { labels, currentUsers } = useGrantDesk();
// 列表和停止确认均引用当前有效的目录投影。确认框不另存员工资料。
const objects = computed(() => {
  const { target, row } = props.item;
  const { subjectId, roleId, permissionId } = target.target;
  const saved = row && labels.value.get(row.operationId);
  const lines = [];
  if (subjectId) {
    const user = currentUsers.value.get(subjectId);
    lines.push({ kind: "员工", id: "账户 ID " + subjectId, name: user?.nickname, code: user?.username });
  }
  if (roleId) lines.push({ kind: "角色", id: "角色 ID " + roleId, name: saved?.roleName, code: saved?.roleCode });
  if (permissionId) lines.push({ kind: "权限", id: "权限 ID " + permissionId,
    name: saved?.permissionName, code: saved?.permissionCode });
  return lines;
});
</script>

<template>
  <dl class="history-objects">
    <div v-for="entry in objects" :key="entry.kind">
      <dt>{{ entry.kind }}</dt>
      <dd>
        <span v-if="entry.code" class="history-name" translate="no">
          <template v-if="entry.name?.trim() && entry.name !== entry.code"><bdi>{{ entry.name }}</bdi>（<bdi>{{ entry.code }}</bdi>）</template>
          <bdi v-else>{{ entry.code }}</bdi>
        </span>
        <span v-else-if="entry.kind !== '员工'">{{ entry.code === null ? '历史名称未留存' : '暂未取得历史名称' }}</span>
        <span class="history-ids" translate="no">{{ entry.id }}</span>
      </dd>
    </div>
  </dl>
</template>

<style scoped>
.history-objects { display: grid; gap: 2px; margin-block: 4px; }
.history-objects > div { display: grid; grid-template-columns: 2em minmax(0, 1fr); gap: 10px; }
.history-objects dd { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 12px; min-width: 0; }
.history-name { min-width: 0; color: var(--el-text-color-primary); }
.history-ids { font-variant-numeric: tabular-nums; color: var(--el-text-color-regular); font-size: 13px; }
</style>
