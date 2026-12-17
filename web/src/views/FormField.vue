<script setup lang="ts">
defineProps<{ id: string; label: string; required?: boolean; hint?: string; error?: string }>();
</script>

<template>
  <el-form-item :label="label" :for="id" :required="required" class="form-field" :class="{ 'is-error': error }">
    <slot v-bind="{
      id,
      'aria-required': required || undefined,
      'aria-invalid': error ? 'true' : undefined,
      'aria-describedby': error || hint ? id + '-help' : undefined
    }" />
    <p v-if="error || hint" :id="id + '-help'" :role="error ? 'alert' : undefined" class="field-help">
      {{ error || hint }}
    </p>
  </el-form-item>
</template>

<style scoped>
.field-help { width: 100%; margin: 5px 0 0; font-size: 13px; line-height: 1.5; color: var(--el-text-color-secondary); }
.is-error .field-help { color: var(--el-color-danger); }
</style>
