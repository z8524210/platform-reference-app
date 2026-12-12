<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Refresh } from "@element-plus/icons-vue";
import { getSystemStatus, type StatusResult } from "../../api/system";

import { useAuthStore } from "../../store/modules/auth";

const auth = useAuthStore();
type ViewState = StatusResult | { kind: "loading" };
const result = ref<ViewState>({ kind: "loading" });
const filter = ref("");
let pending: AbortController | undefined;
const columns = [
  { label: "字段", prop: "field", minWidth: 132 },
  { label: "当前值", prop: "value", minWidth: 168 }
];
const rows = computed(() => {
  if (result.value.kind !== "success") return [];
  const { application, status } = result.value.data;
  return [
    { field: "应用标识", value: application },
    { field: "运行状态", value: status }
  ].filter(item => item.field.includes(filter.value.trim()));
});

async function load() {
  pending?.abort();
  const request = new AbortController();
  pending = request;
  result.value = { kind: "loading" };
  try {
    const next = await getSystemStatus(request.signal);
    if (!request.signal.aborted) result.value = next;
  } catch {
    if (!request.signal.aborted) {
      result.value = { kind: "protocol", message: "无法读取状态响应，请重试。", traceId: null };
    }
  } finally {
    if (pending === request) pending = undefined;
  }
}
onMounted(load);
onBeforeUnmount(() => pending?.abort());
</script>

<template>
  <section aria-labelledby="overview-title">
    <h1 id="overview-title">工程概览</h1>
    <el-alert v-if="auth.contextError" :title="auth.contextError" type="warning" :closable="false" />
    <el-card v-if="auth.account" class="account" shadow="never">
      <template #header><div class="card-heading"><h2>当前账户</h2><router-link :to="{ name: 'PersonalCenter' }">个人中心</router-link></div></template>
      <dl>
        <div><dt>用户名</dt><dd>{{ auth.account.username }}</dd></div>
        <div><dt>账户 ID</dt><dd>{{ auth.account.userId }}</dd></div>
        <div v-if="auth.account.nickname"><dt>昵称</dt><dd>{{ auth.account.nickname }}</dd></div>
      </dl>
    </el-card>
    <el-card shadow="never">
      <template #header>
        <div class="card-heading">
          <h2>HTTP 接口状态</h2>
          <el-button :icon="Refresh" :loading="result.kind === 'loading'" @click="load">
            {{ result.kind === "success" ? "刷新" : result.kind === "loading" ? "加载中" : "重试" }}
          </el-button>
        </div>
      </template>
      <div aria-live="polite" :aria-busy="result.kind === 'loading'">
        <el-skeleton v-if="result.kind === 'loading'" animated :rows="2" aria-label="正在读取 HTTP 接口状态" />
        <template v-else-if="result.kind === 'success'">
          <el-form inline @submit.prevent>
            <el-form-item label="筛选字段" for="status-filter">
              <el-input id="status-filter" v-model="filter" clearable placeholder="输入字段名称" />
            </el-form-item>
          </el-form>
          <pure-table :columns="columns" :data="rows" border empty-text="没有匹配的字段" />
        </template>
        <el-alert v-else type="error" show-icon :title="result.message" :closable="false" />
        <p v-if="result.kind !== 'loading' && result.traceId" class="trace">
          请求标识（traceId） <code>{{ result.traceId }}</code>
        </p>
      </div>
    </el-card>
  </section>
</template>

<style scoped>
.account { margin-bottom: 16px; }
dl { display: flex; flex-wrap: wrap; gap: 12px 40px; }
dt { color: var(--el-text-color-secondary); font-size: 13px; }
dd { margin: 4px 0 0; overflow-wrap: anywhere; }
h1 { margin-bottom: 16px; font-size: 24px; }
h2 { font-size: 16px; }
.card-heading { display: flex; align-items: center; justify-content: space-between; }
.trace { margin-top: 18px; color: var(--el-text-color-regular); font-size: 13px; overflow-wrap: anywhere; }
</style>
