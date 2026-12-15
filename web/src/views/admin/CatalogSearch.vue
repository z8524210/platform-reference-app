<script setup lang="ts">
import { ref } from "vue";
import { AuthError } from "../../api/auth";
import { catalogText } from "../../api/input";
import { ElOption, ElSelect, ElMessage } from "element-plus";

defineProps<{ subject: "商品" | "仓库"; loading: boolean }>();
const emit = defineEmits<{ search: [criteria: Record<string, string>] }>();
const keyword = ref("");
const enabled = ref("");
function search() {
  const criteria: Record<string, string> = {};
  try {
    const value = catalogText(keyword.value, "查询关键词", 120, true);
    if (value) criteria.keyword = value;
  } catch (error) {
    ElMessage.error(error instanceof AuthError ? error.message : "请核对查询关键词。");
    return;
  }
  if (enabled.value) criteria.enabled = enabled.value;
  emit("search", criteria);
}
function reset() {
  keyword.value = "";
  enabled.value = "";
  search();
}
</script>

<template>
  <el-form class="catalog-search" @submit.prevent="search">
    <el-input v-model="keyword" :aria-label="subject + '编码或名称'" :placeholder="subject + '编码或名称'" clearable />
    <el-select v-model="enabled" aria-label="状态" placeholder="全部状态">
      <el-option value="" label="全部状态" />
      <el-option value="true" label="启用" />
      <el-option value="false" label="停用" />
    </el-select>
    <div>
      <el-button native-type="submit" type="primary" :loading="loading">查询</el-button>
      <el-button :disabled="loading" @click="reset">重置</el-button>
    </div>
  </el-form>
</template>

<style scoped>
.catalog-search { display: flex; gap: 12px; flex-wrap: wrap; margin: 0 0 16px; }
.el-input { width: min(100%, 280px); }
.el-select { width: 120px; }
</style>
