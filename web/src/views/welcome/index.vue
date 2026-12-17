<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { ArrowRight, Box, OfficeBuilding, User, Key, List, Share, Refresh } from "@element-plus/icons-vue";
import { navigation, type Menu } from "../../api/access";
import { useGrantDesk } from "../../store/grantDesk";
import { getSystemStatus, type StatusResult } from "../../api/system";

import { useAuthStore } from "../../store/modules/auth";

const auth = useAuthStore();
const desk = useGrantDesk();
const diagnostics = ref(false);
const entries = computed(() => navigation(auth.context));
const groups = computed(() => [
  { title: "业务资料", list: entries.value.filter(menu => menu.route === "ProductManagement" || menu.route === "WarehouseManagement") },
  { title: "系统管理", list: entries.value.find(menu => menu.route === "SystemManagement")?.children ?? [] }
].filter(group => group.list.length));
function task(menu: Menu) {
  switch (menu.route) {
    case "ProductManagement": return { icon: Box, detail: "查询商品编码、名称和计量单位" };
    case "WarehouseManagement": return { icon: OfficeBuilding, detail: "核对可查看的仓库和所属组织" };
    case "UserManagement": return { icon: User, detail: auth.has("user:read") ? "查找账户，核对资料与可办事项" : "按用户名、昵称或账户 ID 核对身份" };
    case "RoleManagement": return { icon: Key, detail: "按名称或编码查找角色，核对职责" };
    case "PermissionDirectory": return { icon: List, detail: "按模块查看操作权限与分配规则" };
    case "OrganizationManagement": return { icon: Share, detail: "定位组织，查看层级和启停状态" };
    default: return { icon: ArrowRight, detail: "" };
  }
}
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
  <section aria-labelledby="overview-title" class="workbench">
    <header>
      <h1 id="overview-title">工作台</h1>
      <el-button text @click="diagnostics = true">
        服务状态
        <template v-if="result.kind === 'success'">
          <span v-if="result.data.status === 'UP'" class="normal">正常</span>
          <span class="health">{{ result.data.status }}</span>
        </template>
        <span v-else class="health">{{ result.kind === "loading" ? "读取中" : "待核对" }}</span>
      </el-button>
    </header>
    <el-alert v-if="auth.contextError" :title="auth.contextError" type="warning" :closable="false">
      <el-button plain :loading="auth.checkingAccess" @click="auth.refreshContext()">重新读取权限</el-button>
    </el-alert>
    <el-card class="desk" shadow="never">
      <div v-if="desk.capable.value && desk.pending.value.size" class="pending">
        <p>有 {{ desk.pending.value.size }} 项授权办理待核对</p>
        <el-button type="primary" plain @click="desk.visible.value = true">去核对</el-button>
      </div>
      <section v-for="group in groups" :key="group.title" class="section">
        <h2>{{ group.title }}</h2>
        <div class="entries">
          <router-link v-for="item in group.list" :key="item.route" class="entry" :to="{ name: item.route }">
            <el-icon class="task-icon"><component :is="task(item).icon" /></el-icon>
            <span><strong>{{ item.title }}</strong><span class="detail">{{ task(item).detail }}</span></span>
            <el-icon><ArrowRight /></el-icon>
          </router-link>
        </div>
      </section>
      <section v-if="!groups.length && !auth.contextError" class="section">
        <h2>当前账户暂无业务入口</h2>
        <p>请先核对下方用户名。需要开通业务时，请向主管说明岗位和所需范围，获批后由管理员办理。</p>
      </section>
      <section v-if="auth.account" class="section">
        <h2>当前账户</h2>
        <div class="account">
          <dl>
            <div><dt>用户名</dt><dd>{{ auth.account.username }}</dd></div>
            <div v-if="auth.account.nickname"><dt>昵称</dt><dd>{{ auth.account.nickname }}</dd></div>
            <div><dt>账户 ID</dt><dd>{{ auth.account.userId }}</dd></div>
          </dl>
          <router-link :to="{ name: 'PersonalCenter' }">个人中心</router-link>
        </div>
      </section>
    </el-card>
    <el-dialog v-model="diagnostics" title="服务状态" class="admin-dialog" width="520px" destroy-on-close>
      <div aria-live="polite" :aria-busy="result.kind === 'loading'">
        <el-skeleton v-if="result.kind === 'loading'" animated :rows="2" aria-label="正在读取服务状态" />
        <template v-else-if="result.kind === 'success'">
          <el-form label-position="top" @submit.prevent>
            <el-form-item label="筛选字段" for="status-filter">
              <el-input id="status-filter" v-model="filter" clearable placeholder="输入字段名称" />
            </el-form-item>
          </el-form>
          <pure-table :columns="columns" :data="rows" border empty-text="没有匹配的字段" />
        </template>
        <el-alert v-else type="error" show-icon :title="result.message" :closable="false" />
        <p v-if="result.kind !== 'loading' && result.traceId" class="trace">请求编号 <code>{{ result.traceId }}</code></p>
      </div>
      <template #footer>
        <el-button :icon="Refresh" :loading="result.kind === 'loading'" @click="load">
          {{ result.kind === "success" ? "刷新" : result.kind === "loading" ? "加载中" : "重试" }}
        </el-button>
        <el-button type="primary" @click="diagnostics = false">关闭</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
header, .pending, .account, dl { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
header { margin-bottom: 14px; }
h1 { font-size: 22px; font-weight: 600; }
h2 { font-size: 16px; font-weight: 600; margin-bottom: 12px; }
.health { color: var(--el-text-color-regular); font-variant-numeric: tabular-nums; margin-left: 6px; }
.normal { color: var(--el-color-success); margin-left: 6px; }
.normal + .health { font-size: 12px; color: var(--el-text-color-secondary); }
.desk { font-size: 14px; }
.el-alert, .pending { margin-bottom: 20px; }
.pending { padding: 12px 16px; border-left: 3px solid #c27613; background: #fff9ec; color: #704008; }
.section + .section { padding-top: 22px; margin-top: 22px; border-top: 1px solid var(--el-border-color-light); }
.entries { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 20px; }
.entry { display: grid; grid-template-columns: 28px minmax(0, 1fr) 20px; gap: 12px; align-items: center;
  padding: 16px; background: var(--el-fill-color-lighter); border: 1px solid var(--el-border-color-light); border-radius: 6px; }
.entry:hover, .entry:focus-visible { color: var(--el-color-primary); background: var(--el-color-primary-light-9); border-color: var(--el-color-primary-light-5); }
.task-icon { font-size: 22px; color: var(--el-color-primary); }
.entry strong { font-size: 15px; font-weight: 600; }
.detail, dt, .trace { display: block; color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.6; }
.detail { margin-top: 3px; }
.account a { color: var(--el-color-primary); padding: 8px 0; }
dl { justify-content: flex-start; gap: 12px 36px; }
dd { margin: 3px 0 0; overflow-wrap: anywhere; }
.trace { margin-top: 16px; overflow-wrap: anywhere; }
@media (max-width: 760px) {
  .entries { grid-template-columns: 1fr; gap: 6px; }
  .entry { padding: 11px 10px; gap: 6px; }
  .pending { padding: 10px; gap: 6px; }
  .section + .section { padding-top: 14px; margin-top: 14px; }
}
</style>
