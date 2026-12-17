<script setup lang="ts">
defineProps<{ title: string; loading: boolean; error: string; number?: number; size?: number; total?: number }>();
defineEmits<{ load: [page: number] }>();
</script>

<template>
  <section class="admin-page" :aria-label="title">
    <header class="admin-heading">
      <div class="admin-title"><h1>{{ title }}</h1><slot name="context" /></div>
      <div class="admin-actions"><el-button :loading="loading" @click="$emit('load', number ?? 1)">刷新</el-button><slot name="action" /></div>
    </header>
    <el-card shadow="never">
      <el-alert v-if="error" :title="error" type="error" :closable="false"><slot name="recovery" /></el-alert>
      <div :aria-busy="loading"><slot /></div>
      <el-pagination v-if="total !== undefined" :current-page="number" :page-size="size" :total="total" :pager-count="5" layout="total, prev, pager, next"
        @update:current-page="$emit('load', $event)" />
    </el-card>
  </section>
</template>

<style>
.admin-page { margin: var(--page-gap); }
.admin-page .el-card__body > [aria-busy] { container-type: inline-size; }
.admin-heading, .admin-title, .admin-actions { display: flex; align-items: center; gap: 8px 12px; flex-wrap: wrap; }
.admin-heading { justify-content: space-between; margin-bottom: 14px; }
.admin-title h1, .account-page h1 { font-size: 22px; font-weight: 600; }
.admin-actions { gap: 8px; }
.admin-actions .el-button { margin: 0; }
@media (max-width: 760px) {
  .admin-title h1, .account-page h1 { font-size: 20px; }
  .admin-heading { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 6px; margin-bottom: 10px; }
  .admin-title { display: contents; }
  .admin-actions { grid-area: 1 / 2; justify-content: flex-end; }
  .admin-title > :not(h1) { grid-column: 1 / -1; }
}
.admin-page .el-pagination, .assignment-page .el-pagination { margin-top: 16px; flex-wrap: wrap; }
.admin-page .el-alert, .assignment-page .el-alert { margin-bottom: 12px; }
.admin-details { display: grid; grid-template-columns: max-content 1fr; gap: 12px 20px; overflow-wrap: anywhere; }
.admin-details dt { color: var(--el-text-color-secondary); }
.admin-dialog { max-width: calc(100vw - 28px); }
.admin-dialog .form-hint { margin: 0 0 16px; color: var(--el-text-color-regular); line-height: 1.6; }
.admin-dialog .form-actions { text-align: right; margin-top: 20px; }
</style>
