<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { AuthError } from "../../api/feedback";
import { catalogText, strip } from "../../api/input";

const props = defineProps<{ fieldId: string; applied: string; busy: boolean }>();
const emit = defineEmits<{ search: [keyword: string] }>();
const input = ref<{ focus(): void }>();
const keyword = ref(props.applied);
const inputError = ref("");
const draft = computed(() => strip(keyword.value) !== props.applied);
const activeFilter = computed(() => props.applied ? "当前筛选「" + props.applied + "」" : "当前未筛选");
const composing = ref(false);
watch(() => props.applied, value => { keyword.value = value; inputError.value = ""; });

function search(value: string) {
  if (props.busy || composing.value) return;
  try {
    keyword.value = catalogText(value, "角色检索关键词", 120, true);
  } catch (cause) {
    inputError.value = cause instanceof AuthError ? cause.message : "请核对角色检索关键词。";
    input.value?.focus();
    return;
  }
  inputError.value = "";
  emit("search", keyword.value);
}
</script>

<template>
  <form class="filter-bar role-search" role="search" aria-label="查询角色" @submit.prevent="search(keyword)">
    <div class="filter-field">
      <label :for="fieldId">角色名称或编码</label>
      <el-input :id="fieldId" ref="input" v-model="keyword" clearable :disabled="busy" :aria-invalid="!!inputError"
        :aria-describedby="inputError ? fieldId + '-error' : fieldId + '-state'" @input="inputError = ''"
        @compositionstart="composing = true" @compositionend="composing = false" />
    </div>
    <div class="filter-actions">
      <el-button native-type="submit" type="primary" :disabled="busy">查询</el-button>
      <el-button :disabled="busy" @click="search('')">重置</el-button>
    </div>
    <span :id="fieldId + '-state'" class="filter-state role-search-summary" role="status" aria-atomic="true"
      :title="draft ? activeFilter : undefined">
      <template v-if="draft">显示上次结果<span class="applied">，新条件尚未查询。{{ activeFilter }}</span></template>
    </span>
    <p v-if="inputError" :id="fieldId + '-error'" class="role-input-error" role="alert">{{ inputError }}</p>
  </form>
</template>

<style scoped>
.applied { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.role-input-error { flex-basis: 100%; font-size: 14px; color: var(--el-color-danger); overflow-wrap: anywhere; }
</style>
