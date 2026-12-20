<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { sameFilter, validGrantDate, verbs, type GrantFilter } from "../../api/grantQuery";

const props = defineProps<{ initial: GrantFilter; disabled: boolean }>();
const emit = defineEmits<{ apply: [filter: GrantFilter]; editing: [changed: boolean] }>();
const form = ref<HTMLFormElement>();
const start = ref<HTMLInputElement>();
const end = ref<HTMLInputElement>();
const action = ref<HTMLSelectElement>();
const error = ref<{ field: string; text: string }>();
const dirty = ref(false);

function values(): GrantFilter {
  const from = start.value?.value, to = end.value?.value;
  const selected = action.value?.value as GrantFilter["action"];
  return { ...(from && { from }), ...(to && { to }), ...(selected && { action: selected }) };
}

function problem() {
  if (!start.value || !end.value) return;
  // 部分日期也会读成空字符串。提交前检查原生有效性，禁止误查整个范围。
  for (const input of [start.value, end.value]) {
    if (!input.validity.valid || (input.value && !validGrantDate(input.value))) {
      return { field: input.name, text: "请填写有效的完整日期（1000-01-01 至 9999-12-31），或清空该日期。" };
    }
  }
  const { from, to } = values();
  if (from && to && from > to) return { field: "to", text: "登记止日不能早于登记起日。" };
}

function recheck() {
  const issue = problem();
  if (error.value) error.value = issue;
  dirty.value = !!issue || !sameFilter(values(), props.initial);
  emit("editing", dirty.value);
}

function restore(value: GrantFilter) {
  if (!start.value || !end.value || !action.value) return;
  form.value?.reset();
  start.value.value = value.from ?? "";
  end.value.value = value.to ?? "";
  action.value.value = value.action ?? "";
  error.value = undefined;
  dirty.value = false;
  emit("editing", false);
}
onMounted(() => restore(props.initial));
watch(() => props.initial, restore);

function cancel(event: KeyboardEvent) {
  if (!dirty.value) return;
  event.preventDefault();
  event.stopPropagation();
  restore(props.initial);
}

function apply() {
  if (props.disabled || !start.value || !end.value) return;
  error.value = problem();
  if (error.value) {
    recheck();
    const input = error.value.field === "from" ? start.value : end.value;
    input.focus();
    return;
  }
  emit("apply", values());
}
</script>

<template>
  <form ref="form" id="grant-filters" class="history-filter" aria-label="筛选办理记录" novalidate
    @submit.prevent="apply" @keydown.esc="cancel" @input="recheck" @change="recheck">
    <p id="grant-dates" class="sr-only">按部署地登记日期，含起止两天。可单独填写或留空。</p>
    <div class="conditions">
      <div class="dates" role="group" aria-label="登记日期">
        <span aria-hidden="true">登记日期</span>
        <input ref="start" name="from" aria-label="登记起日" type="date" min="1000-01-01" max="9999-12-31" autocomplete="off"
          :disabled="disabled" :aria-invalid="error?.field === 'from'"
          :aria-describedby="error?.field === 'from' ? 'grant-dates grant-filter-error' : 'grant-dates'" />
        <span aria-hidden="true">至</span>
        <input ref="end" name="to" aria-label="登记止日" type="date" min="1000-01-01" max="9999-12-31" autocomplete="off"
          :disabled="disabled" :aria-invalid="error?.field === 'to'"
          :aria-describedby="error?.field === 'to' ? 'grant-dates grant-filter-error' : 'grant-dates'" />
      </div>
      <label><span><span class="verb">办理</span>动作</span>
        <select ref="action" name="action" :disabled="disabled" autocomplete="off">
          <option value="">全部</option>
          <option v-for="(label, key) in verbs" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <el-button native-type="submit" type="primary" :disabled="disabled">查询</el-button>
      <el-button native-type="button" :disabled="disabled" @click="emit('apply', {})">重置</el-button>
    </div>
    <p v-if="error" id="grant-filter-error" role="alert">{{ error.text }}</p>
  </form>
</template>

<style scoped>
.history-filter { margin-block: 10px 14px; color: var(--el-text-color-primary); line-height: 1.5; }
.conditions, .dates, label { display: flex; align-items: center; gap: 8px; }
.conditions { flex-wrap: wrap; gap: 10px; }
.dates { flex: 1 0 386px; }
label { flex: 1 0 168px; }
input, select { flex: 1 1 0; min-width: 0; height: var(--el-component-size); padding-inline: 6px;
  background: var(--el-bg-color); color: var(--el-text-color-primary); border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base); font: inherit; font-variant-numeric: tabular-nums; }
input:hover, select:hover { border-color: var(--el-color-primary); }
input:focus-visible, select:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: 2px; }
input[aria-invalid=true] { border-color: var(--el-color-danger); }
[role=alert] { color: var(--el-color-danger-dark-2); margin-top: 8px; }
.el-button { margin: 0; }
@media (max-width: 805px) {
  .dates { flex: 1 1 100%; }
}
@media (max-width: 640px) {
  input, select { font-size: 16px; min-height: 44px; }
  .el-button { min-height: 44px; padding-inline: 12px; }
}
@media (max-width: 476px) {
  .dates { display: grid; grid-template-columns: auto minmax(0, 1fr); }
  .dates span { text-align: right; }
  .conditions { gap: 8px; }
  .el-button { padding-inline: 8px; min-width: 48px; }
  label { flex-basis: 168px; }
}
@media (max-width: 345px) {
  .verb { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); }
  label { flex-basis: 148px; gap: 5px; }
  .el-button { padding-inline: 5px; }
}
</style>
