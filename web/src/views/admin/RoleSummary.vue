<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { ElCheckbox } from "element-plus";
import type { Permission, Role } from "../../api/administration";
import { permissionList, permissionDescription, permissionMeta } from "../../api/permissionDirectory";
import { permissionGroups, missingQuery } from "../../api/rolePermissions";
import { useAuthStore } from "../../store/modules/auth";
import { feedback } from "./useAdministration";

const props = defineProps<{ target: Role }>();
const emit = defineEmits<{ close: []; denied: [] }>();
const auth = useAuthStore();
const panel = ref<HTMLElement>();
const error = ref("");
const showCodes = ref(false);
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
    const data = await auth.requests.read("/admin/roles/" + id + "/permissions", lifetime.signal, false, {
      current: valid,
      denied() { rows.value = undefined; emit("denied"); }
    });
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
      <span v-if="target.code !== target.name" class="detail">{{ target.code }}</span>
      <span class="detail" :class="{ warning: !target.enabled }">{{ target.enabled ? "启用" : "已停用，恢复后权限可能生效" }}</span>
      <el-button link type="primary" @click="$emit('close')">收起配置</el-button>
    </header>
    <p class="detail"><span v-if="target.description">角色职责　</span>{{ target.description || "未填写职责说明" }}</p>
    <p v-if="error" role="alert">当前无法查看角色配置。{{ error }}</p>
    <template v-else-if="rows">
      <div class="bindings">
        <h4>{{ rows.length ? "实际绑定 " + rows.length + " 项" : "该角色尚未配置权限。" }}</h4>
        <el-checkbox v-if="rows.length" v-model="showCodes">显示编码</el-checkbox>
      </div>
      <div v-for="group in groups" :key="group.module" class="group">
        <strong>{{ group.module }}</strong>
        <ul>
          <li v-if="group.query" class="warning">{{ group.query.hint }}</li>
          <li v-for="row in group.items" :key="row.id">
            <span class="name">{{ row.name }}</span>
            <span v-if="showCodes || permissionMeta(row.code).kind === '未分类'">{{ row.code }}</span>
            <span v-if="!row.enabled" class="warning">功能停用，恢复后可能生效</span>
            <span v-if="!row.delegable">禁止分配</span>
            <span v-if="row.sensitive" class="warning">敏感 · 账户保护</span>
            <p v-if="row.code.startsWith('warehouse:') || ['user:directory:read', 'user:read', 'user:update'].includes(row.code)">{{ permissionDescription(row) }}</p>
          </li>
        </ul>
      </div>
      <p class="detail note">实际权限还取决于其他角色、启停状态和仓库范围。</p>
    </template>
    <p v-else>正在读取实际绑定…</p>
  </section>
</template>

<style scoped>
.role-summary { flex: none; padding: 0 14px 10px; background: var(--el-fill-color-light); border-radius: 4px; max-height: 36dvh; overflow: auto; }
.role-summary:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
header, .bindings { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; }
header { padding: 10px 0 4px; }
header .el-button, .el-checkbox { margin-left: auto; }
.el-checkbox { height: auto; }
strong, h4, .name { color: var(--el-text-color-primary); }
strong, h4 { font-weight: 600; }
.bindings { margin-top: 8px; border-top: 1px solid var(--el-border-color); padding-top: 6px; }
.group { display: grid; grid-template-columns: 80px minmax(0, 1fr); margin-top: 6px; }
ul { margin: 0; padding: 0; }
li { list-style: none; }
li + li { margin-top: 6px; }
li span:not(:last-child) { margin-right: 10px; }
li span:not(.name), li p, .detail { font-size: 13px; }
.note { margin-top: 8px; }
.warning { color: var(--el-color-warning-dark-2); }
@media (max-width: 720px) {
  .group { display: block; }
  .role-summary { padding-inline: 10px; }
}
</style>
