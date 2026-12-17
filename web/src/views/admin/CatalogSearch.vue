<script setup lang="ts">
import { computed, ref, shallowRef, useId } from "vue";
import { ElOption, ElSelect } from "element-plus";
import { catalogText, strip } from "../../api/input";
import { useFieldErrors } from "../useFieldErrors";

const props = defineProps<{ subject: "商品" | "仓库"; loading: boolean }>();
const emit = defineEmits<{ search: [criteria: Record<string, string>] }>();
const id = useId();
const { errors, validate, clearField } = useFieldErrors();
const keyword = ref("");
const enabled = ref("");
const applied = shallowRef({ keyword: "", enabled: "" });
const pending = computed(() => strip(keyword.value) !== applied.value.keyword || enabled.value !== applied.value.enabled);
const summary = computed(() => {
  const status = applied.value.enabled;
  return (applied.value.keyword || "全部" + props.subject) + " · " + (status ? status === "true" ? "启用" : "停用" : "全部状态");
});
const composing = ref(false);

function search() {
  if (props.loading || composing.value || !validate({ [id]: () => catalogText(keyword.value, "查询关键词", 120, true) })) return;
  keyword.value = strip(keyword.value);
  applied.value = { keyword: keyword.value, enabled: enabled.value };
  const criteria: Record<string, string> = {};
  if (keyword.value) criteria.keyword = keyword.value;
  if (enabled.value) criteria.enabled = enabled.value;
  emit("search", criteria);
}
function reset() {
  if (props.loading) return;
  keyword.value = "";
  enabled.value = "";
  search();
}
function reviewCode(code: string) {
  if (props.loading || composing.value) return;
  keyword.value = code;
  enabled.value = "";
  search();
}
defineExpose({ reviewCode });
</script>

<template>
  <form class="filter-bar catalog-search" role="search" :aria-label="'查询' + subject" @input="clearField" @submit.prevent="search">
    <div class="filter-field">
      <label :for="id">{{ subject }}编码或名称</label>
      <el-input :id="id" v-model="keyword" :disabled="loading" clearable :aria-invalid="!!errors[id]"
        :aria-describedby="id + (errors[id] ? '-error' : '-state')"
        @compositionstart="composing = true" @compositionend="composing = false" />
    </div>
    <div class="filter-field filter-status">
      <label :for="id + '-status'">状态</label>
      <el-select :id="id + '-status'" v-model="enabled" aria-label="状态" placeholder="全部状态" :disabled="loading">
        <el-option value="" label="全部状态" />
        <el-option value="true" label="启用" />
        <el-option value="false" label="停用" />
      </el-select>
    </div>
    <div class="filter-actions">
      <el-button native-type="submit" type="primary" :loading="loading">查询</el-button>
      <el-button :disabled="loading" @click="reset">重置</el-button>
    </div>
    <span :id="id + '-state'" class="filter-state" role="status" aria-atomic="true" :title="pending ? summary : undefined">
      <template v-if="pending">显示上次结果<span class="applied">，新条件尚未查询。当前筛选为{{ summary }}</span></template>
    </span>
    <p v-if="errors[id]" :id="id + '-error'" class="input-error" role="alert">{{ errors[id] }}</p>
  </form>
</template>

<style scoped>
.applied { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.input-error { flex-basis: 100%; font-size: 14px; color: var(--el-color-danger); }
</style>
