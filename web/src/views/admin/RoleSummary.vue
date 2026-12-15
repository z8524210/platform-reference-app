<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import type { Permission, Role } from "../../api/administration";
import { permissionList, permissionDescription } from "../../api/permissionDirectory";
import { permissionGroups, missingQuery } from "../../api/rolePermissions";
import { useAuthStore } from "../../store/modules/auth";
import { feedback } from "./useAdministration";

const props = defineProps<{ target: Role }>();
defineEmits<{ close: [] }>();
const auth = useAuthStore();
const panel = ref<HTMLElement>();
const error = ref("");
const rows = shallowRef<Permission[]>();
const groups = computed(() => {
  const permissions = rows.value ?? [];
  const codes = new Set(permissions.map(row => row.code));
  return permissionGroups(permissions).map(group => ({ ...group, query: missingQuery(group.items, codes) }));
});
const lifetime = new AbortController();
const owner = auth.account?.userId;
onBeforeUnmount(() => lifetime.abort());
onMounted(async () => {
  panel.value?.focus({ preventScroll: true });
  const id = props.target.id;
  const valid = () => !lifetime.signal.aborted && owner === auth.account?.userId && auth.canAccess &&
    props.target.id === id && auth.has("role:permission:manage");
  if (!valid()) return;
  try {
    const data = await auth.requests.read("/admin/roles/" + id + "/permissions", lifetime.signal);
    if (valid()) rows.value = permissionList(data);
  } catch (cause) {
    if (valid()) error.value = feedback(cause);
  }
});
</script>

<template>
  <section ref="panel" class="role-summary" aria-label="角色配置摘要" tabindex="-1">
    <header>
      <strong>{{ target.name }}</strong>
      <span v-if="target.code !== target.name">{{ target.code }}</span>
      <span :class="{ warning: !target.enabled }">{{ target.enabled ? "启用" : "已停用，恢复后权限可能生效" }}</span>
      <el-button link type="primary" @click="$emit('close')">收起配置</el-button>
    </header>
    <p>角色职责　{{ target.description || "未填写" }}</p>
    <p v-if="error" role="alert">当前无法查看角色配置。{{ error }}</p>
    <template v-else-if="rows">
      <h4>实际绑定 {{ rows.length }} 项</h4>
      <div v-for="group in groups" :key="group.module">
        <strong>{{ group.module }}</strong>
        <ul>
          <li v-if="group.query" class="warning">{{ group.query.hint }}</li>
          <li v-for="row in group.items" :key="row.id">
            <span class="name">{{ row.name }}</span>
            <span>{{ row.code }}</span>
            <span v-if="!row.enabled" class="warning">功能停用，恢复后可能生效</span>
            <span v-if="!row.delegable">禁止分配</span>
            <span v-if="row.sensitive" class="warning">敏感 · 账户保护</span>
            <p v-if="row.code.startsWith('warehouse:')">{{ permissionDescription(row) }}</p>
          </li>
        </ul>
      </div>
      <p class="note">员工实际权限还取决于其他角色、启停状态和仓库范围。</p>
    </template>
    <p v-else>正在读取实际绑定…</p>
  </section>
</template>

<style scoped>
.role-summary { flex: none; padding: 0 14px 10px; background: var(--el-fill-color-light); border-radius: 6px; max-height: 36vh; overflow: auto; }
.role-summary:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
header { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; padding: 10px 0 4px; }
header .el-button { margin-left: auto; }
strong, h4, .name { color: var(--el-text-color-primary); }
h4 { margin: 8px 0 4px; border-top: 1px solid var(--el-border-color); padding-top: 6px; }
.role-summary > div { display: grid; grid-template-columns: 80px minmax(0, 1fr); }
ul { margin: 0; padding: 0; }
li { margin-bottom: 4px; list-style: none; }
li span { margin-right: 10px; }
li p, .note { font-size: 13px; }
.warning { color: #824608; }
@media (max-width: 720px) {
  .role-summary > div { display: block; }
  .role-summary { padding-inline: 10px; }
}
</style>
