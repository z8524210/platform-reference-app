<script setup lang="ts">
import { ref, watch } from "vue";
import { Hide, View } from "@element-plus/icons-vue";

const props = defineProps<{ id: string; label: string }>();
const value = defineModel<string>({ required: true });
const visible = ref(false);
// 删空或提交均结束本次查看。下一次录入默认隐藏，不改变焦点和自动填充属性。
watch(value, text => { if (!text) visible.value = false; }, { flush: "sync" });
</script>

<template>
  <el-input :id="props.id" v-model="value" :type="visible ? 'text' : 'password'">
    <template #suffix>
      <button v-if="value" class="reveal" type="button" :aria-controls="props.id"
        :aria-label="'显示' + props.label" :aria-pressed="visible"
        :title="(visible ? '隐藏' : '显示') + props.label"
        @mousedown.prevent @click="visible = !visible">
        <el-icon aria-hidden="true"><Hide v-if="visible" /><View v-else /></el-icon>
      </button>
    </template>
  </el-input>
</template>

<style scoped>
.reveal { background: transparent; border: 0; display: grid; place-items: center; color: var(--el-text-color-regular);
  width: 32px; min-height: 30px; height: 100%; padding: 0; font-size: 17px; cursor: pointer; }
.reveal:hover, .reveal[aria-pressed=true] { color: var(--el-color-primary); }
.reveal :deep(.el-icon) { margin: 0; }
</style>
