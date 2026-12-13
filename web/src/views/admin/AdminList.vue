<script setup lang="ts">
defineProps<{ title: string; loading: boolean; error: string; number?: number; size?: number; total?: number }>();
defineEmits<{ load: [page: number] }>();
</script>

<template>
  <section class="admin-page" :aria-label="title">
    <header class="admin-heading">
      <h1>{{ title }}</h1>
      <div class="admin-actions"><el-button :loading="loading" @click="$emit('load', number ?? 1)">刷新</el-button><slot name="action" /></div>
    </header>
    <el-card shadow="never">
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <div :aria-busy="loading"><slot /></div>
      <el-pagination v-if="total !== undefined" :current-page="number" :page-size="size" :total="total" layout="total, prev, pager, next"
        @update:current-page="$emit('load', $event)" />
    </el-card>
  </section>
</template>

<style>
.admin-page { margin: 24px; }
@media (max-width: 760px) { .admin-page { margin: 16px; } }
.admin-page .el-card, .account-page .el-card { border-radius: 8px; }
.admin-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
.admin-heading h1, .account-page h1 { font-size: 24px; font-weight: 600; }
.admin-actions { display: flex; align-items: center; flex-wrap: wrap; }
.admin-page .el-pagination, .assignment-page .el-pagination { margin-top: 16px; flex-wrap: wrap; }
.admin-page .el-alert, .assignment-page .el-alert { margin-bottom: 12px; }
.admin-details { display: grid; grid-template-columns: max-content 1fr; gap: 12px 20px; overflow-wrap: anywhere; }
.admin-details dt { color: var(--el-text-color-secondary); }
.admin-dialog { max-width: calc(100vw - 28px); }
.admin-dialog .form-hint { margin: 0 0 16px; color: var(--el-text-color-regular); line-height: 1.6; }
.admin-dialog .form-actions { text-align: right; margin-top: 20px; }
</style>
