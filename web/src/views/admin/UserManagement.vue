<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from "vue";
import { ElOption, ElSelect } from "element-plus";
import { criteria, directory, directoryPath, pageSize, type AccountSummary, type Criteria } from "../../api/userDirectory";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import Assignments from "./Assignments.vue";
import Users from "./Users.vue";
import WarehouseScopeDialog from "./WarehouseScopeDialog.vue";
import { feedback } from "./useAdministration";

const auth = useAuthStore();
const owner = auth.account?.userId;
const full = computed(() => auth.has("user:read"));
const entitled = () => auth.canAccess && auth.account?.userId === owner && (full.value || auth.has("user:directory:read"));
const empty = (): Criteria => ({ keyword: "", userId: "", status: "" });
const draft = reactive(empty());
const applied = shallowRef(empty());
const changed = computed(() => draft.keyword !== applied.value.keyword || draft.userId !== applied.value.userId ||
  draft.status !== applied.value.status);
const result = shallowRef<ReturnType<typeof directory>>();
const number = ref(1);
const loading = ref(false);
const checking = ref(false);
const error = ref("");
const invalidInput = ref("");
const created = shallowRef<{ id: string; message: string }>();
const outcome = ref("");
const emptyText = computed(() => loading.value || checking.value ? "正在读取用户…"
  : !result.value ? "尚未取得列表" : number.value > 1 ? "此页已无用户，请刷新。"
  : Object.values(applied.value).some(Boolean) ? "没有符合当前条件的用户，可重置后重试。" : "当前目录暂无用户。");
let pending: AbortController | undefined;
let disposed = false;
const denied = ref<"directory" | "work">();
const verifying = computed(() => checking.value || !!denied.value);
const composing = ref(false);

const actions = {
  edit: "user:update", roles: "user:role:manage", scope: "warehouse:scope:manage", reset: "user:reset-password"
};
type Mode = keyof typeof actions | "status" | "detail" | "create";
const steps = ref<string[]>([]);
const stepId = ref("");
let savedHere = false;
let trigger: HTMLElement | undefined;
const active = shallowRef<{ mode: Mode; target?: AccountSummary; guard: OperationGuard }>();
function can(mode: Mode, row?: AccountSummary) {
  if (!entitled()) return false;
  if (mode === "create") return auth.has("user:create");
  if (!row) return false;
  if (mode === "detail") return full.value;
  if (!full.value && mode !== "reset" && mode !== "status") return false;
  if (mode === "scope" && !auth.has("warehouse:read")) return false;
  const action = mode === "status" ? row.status === "NORMAL" ? "user:disable" : "user:restore" : actions[mode];
  return auth.has(action) && row.actions.includes(action);
}

watch(active, async value => {
  if (value) return;
  const button = trigger;
  trigger = undefined;
  await nextTick();
  if (disposed || active.value || !entitled()) return;
  if (button?.isConnected) button.focus({ preventScroll: true });
  else document.getElementById("user-keyword")?.focus({ preventScroll: true });
});

function clearRows() {
  pending?.abort();
  result.value = undefined;
  loading.value = false;
}
function clearWork() {
  active.value = undefined;
  created.value = undefined;
  steps.value = [];
  stepId.value = "";
  outcome.value = error.value = "";
  clearRows();
}
function open(mode: Mode, target?: AccountSummary) {
  if (verifying.value || active.value || !can(mode, target)) return;
  savedHere = false;
  trigger = document.activeElement instanceof HTMLElement ? document.activeElement : undefined;
  // 每次打开使用独立的对象。即使同一人重新获权，旧窗口也无法再接收结果或发起写入。
  const guard: OperationGuard = {
    canSend: () => !checking.value,
    current: () => active.value?.guard === guard && can(mode, target),
    denied() {
      clearWork();
      denied.value = "work";
    }
  };
  active.value = { mode, target, guard };
}

async function load(current: number, saved = false) {
  if (disposed || !entitled() || active.value) return;
  clearRows();
  const request = new AbortController();
  pending = request;
  const filters = applied.value;
  const guard: OperationGuard = {
    current: () => !request.signal.aborted && entitled(),
    denied() { clearWork(); denied.value = "directory"; }
  };
  loading.value = true;
  error.value = "";
  try {
    for (let attempt = 0; attempt < 2; attempt++) {
      number.value = current;
      const data = await auth.requests.read(directoryPath(filters, current), request.signal, saved, guard);
      if (!guard.current()) return;
      const page = directory(data, filters, current);
      const last = Math.max(1, Math.ceil(page.totalItems / pageSize));
      if (current <= last || attempt === 1) {
        result.value = page;
        return;
      }
      current = last;
    }
  } catch (cause) {
    if (guard.current()) error.value = (saved ? "本次已保存，刷新失败。" : "") + feedback(cause);
  } finally {
    if (guard.current()) loading.value = false;
  }
}
function search() {
  if (composing.value || verifying.value || active.value) return;
  invalidInput.value = "";
  try {
    applied.value = criteria(draft);
    Object.assign(draft, applied.value);
    void load(1);
  } catch (cause) {
    invalidInput.value = feedback(cause);
  }
}
function selectId(event: FocusEvent) {
  if (event.target instanceof HTMLElement) window.getSelection()?.selectAllChildren(event.target);
}
function reset(userId = "") {
  Object.assign(draft, empty(), { userId });
  search();
}

function invalid(reason: string) {
  active.value = undefined;
  clearRows();
  error.value = reason;
}
function saved(message: string, id?: string) {
  active.value = undefined;
  if (id) {
    steps.value = [];
    created.value = { id, message };
    outcome.value = "";
  } else outcome.value = message;
  void load(number.value, true);
}
function record(step: string) {
  const id = active.value?.target?.id;
  if (!id) return;
  savedHere = true;
  if (stepId.value !== id) steps.value = [];
  stepId.value = id;
  if (!steps.value.includes(step)) steps.value.push(step);
}
function closeGovernance() {
  active.value = undefined;
  void load(number.value, savedHere);
}

// 不用目录 200 推断完整读取权。相关权限发生变化时先清理，再按已提交条件重读。
const permissions = ["user:read", "user:directory:read", "user:create", ...Object.values(actions), "warehouse:read", "role:read", "user:disable", "user:restore"];
watch(() => auth.context, (next, previous) => {
  if (!entitled()) {
    clearWork();
    Object.assign(draft, empty());
    applied.value = empty();
    invalidInput.value = "";
    return;
  }
  const affected = (key: string) => previous?.permissions.includes(key) !== next?.permissions.includes(key);
  const changed = permissions.some(affected) || (active.value && active.value.mode !== "roles" &&
    ["role:permission:manage", "permission:read"].some(affected));
  const rejection = denied.value;
  denied.value = undefined;
  if (changed || rejection) {
    clearWork();
    if (rejection === "directory" && !changed) {
      error.value = "目录查询未获授权，请刷新后重新核对。";
    } else if (!checking.value) {
      void load(number.value);
      if (rejection === "work" && !auth.operationNotice) error.value = "当前操作未获授权，请按最新资格重新核对。";
    }
  }
}, { flush: "sync" });

async function refresh() {
  if (disposed || verifying.value || !entitled()) return;
  checking.value = true;
  if (!active.value) { clearRows(); error.value = ""; }
  try {
    await auth.refreshContext();
    const work = active.value;
    // 权限码不包含目标保护和个人仓库范围。切回未完成的窗口时，用精确摘要另核对一次。
    if (work?.target && work.guard.current()) {
      const target = work.target;
      const filters = { ...empty(), userId: target.id };
      const request = new AbortController();
      pending = request;
      try {
        const data = await auth.requests.read(directoryPath(filters, 1), request.signal, false, work.guard);
        if (!work.guard.current()) return;
        const [latest] = directory(data, filters, 1).items;
        if (!latest || !can(work.mode, latest) || latest.username !== target.username ||
            latest.nickname !== target.nickname || latest.status !== target.status ||
            latest.protectedAccount !== target.protectedAccount) {
          clearWork();
          error.value = "账户或可用操作已变化，请刷新后重新核对。";
        }
      } catch (cause) {
        if (work.guard.current()) {
          clearWork();
          error.value = feedback(cause);
        }
      }
    }
  } finally {
    checking.value = false;
    if (!active.value && !error.value && !loading.value && !result.value) void load(number.value);
  }
}
function resume() {
  if (document.visibilityState === "visible" && (active.value || loading.value)) void refresh();
}
onMounted(() => {
  document.addEventListener("visibilitychange", resume);
  void load(1);
});
onBeforeUnmount(() => {
  disposed = true;
  document.removeEventListener("visibilitychange", resume);
  clearWork();
});
</script>

<template>
  <AdminList title="用户管理" :loading="loading || verifying" :error="error" @load="refresh">
    <template #action>
      <el-button v-if="!denied && can('create')" type="primary" :disabled="verifying" @click="open('create')">创建用户</el-button>
    </template>
    <p class="guide">
      <strong v-if="verifying">正在核对最新资格</strong>
      <strong v-else>{{ full ? "可查看完整资料" : "可查询全局账户目录" }}</strong>
      请按账户旁的可用操作办理。没有相应入口时，资料维护请联系人事，密码重置请联系 IT，授权或其他受限操作请转交系统管理员。
    </p>
    <el-alert v-if="created" type="success" :title="created.message" @close="created = undefined">
      <el-button type="primary" size="small" :disabled="verifying" @click="reset(created.id)">定位新账户</el-button>
    </el-alert>
    <el-alert v-if="outcome" type="success" :title="outcome" @close="outcome = ''" />
    <el-alert v-if="steps.length" type="success" @close="steps = []"
      :title="'账户 ID ' + stepId + ' · ' + steps.join('；') + '。角色和仓库授权分别保存，请从该账户继续核对。'" />
    <form role="search" class="query" autocomplete="off" @submit.prevent="search"
      @compositionstart="composing = true" @compositionend="composing = false">
      <div><label for="user-keyword">用户名或昵称</label>
        <el-input id="user-keyword" v-model="draft.keyword" placeholder="输入全部或部分名称" clearable />
      </div>
      <div><label for="user-id">账户 ID</label>
        <el-input id="user-id" v-model="draft.userId" inputmode="numeric" placeholder="精确匹配" clearable />
      </div>
      <div><label for="user-status">状态</label>
        <el-select id="user-status" aria-label="状态" v-model="draft.status" :empty-values="[null, undefined]" placeholder="全部">
          <el-option label="全部" value="" /><el-option label="正常" value="NORMAL" /><el-option label="停用" value="DISABLED" />
        </el-select>
      </div>
      <div>
        <el-button type="primary" native-type="submit" :disabled="verifying">查询</el-button>
        <el-button :disabled="verifying" @click="reset()">重置</el-button>
      </div>
    </form>
    <el-alert v-if="invalidInput" type="error" :title="invalidInput" :closable="false" />
    <p v-if="changed" class="guide" role="status">条件尚未提交。翻页和刷新沿用上次查询条件。</p>
    <table class="user-list" aria-label="用户目录">
      <thead><tr><th>昵称 / 用户名</th><th>账户 ID</th><th>状态</th><th>操作</th></tr></thead>
      <tbody>
        <tr v-for="row in result?.items" :key="row.id" class="user-row" :data-id="row.id">
          <td><strong>{{ row.nickname }}</strong><div class="username">{{ row.username }}</div></td>
          <td><span class="id" tabindex="0" @focus="selectId">{{ row.id }}</span></td>
          <td>
            <el-tag :type="row.status === 'NORMAL' ? 'success' : 'info'" size="small">{{ row.status === 'NORMAL' ? "正常" : "停用" }}</el-tag>
            <el-tag v-if="full && auth.has('user:role:manage') && row.protectedAccount" size="small">受保护</el-tag>
          </td>
          <td><div class="buttons">
            <el-button v-if="can('detail', row)" link type="primary" @click="open('detail', row)">详情</el-button>
            <el-button v-if="can('edit', row)" link type="primary" @click="open('edit', row)">编辑资料</el-button>
            <el-button v-if="can('roles', row)" link type="primary" @click="open('roles', row)">角色</el-button>
            <el-button v-if="can('scope', row)" link type="primary" @click="open('scope', row)">仓库授权</el-button>
            <el-button v-if="can('status', row)" link @click="open('status', row)">{{ row.status === 'NORMAL' ? "停用" : "恢复" }}</el-button>
            <el-button v-if="can('reset', row)" link type="danger" @click="open('reset', row)">重置密码</el-button>
          </div></td>
        </tr>
      </tbody>
    </table>
    <p v-if="!result?.items.length" class="empty" role="status">{{ emptyText }}</p>
    <div class="pager">
      <el-pagination v-if="result" :current-page="number" :page-size="pageSize" :total="result.totalItems"
        :pager-count="5" layout="total, prev, pager, next" @update:current-page="load($event)" />
    </div>
  </AdminList>
  <template v-if="active">
    <Assignments v-if="active.mode === 'roles' && active.target" :target="active.target" :guard="active.guard"
      @saved="record" @invalid="invalid" @close="closeGovernance" />
    <WarehouseScopeDialog v-else-if="active.mode === 'scope' && active.target" :target="active.target" :guard="active.guard"
      @saved="record" @close="closeGovernance" />
    <Users v-else-if="active.mode !== 'roles' && active.mode !== 'scope'" :mode="active.mode" :target="active.target"
      :guard="active.guard" @close="active = undefined" @saved="saved" @invalid="invalid" />
  </template>
</template>

<style scoped>
.guide, .username, .empty { color: var(--el-text-color-regular); font-size: 14px; line-height: 1.65; }
.guide { margin-bottom: 16px; }
.guide strong { color: var(--el-text-color-primary); margin-right: 12px; }
.query { display: grid; align-items: end; gap: 14px; grid-template-columns: 1fr minmax(190px, .8fr) 120px auto; margin-bottom: 18px; }
label { display: block; margin-bottom: 6px; font-size: 14px; }
.empty { text-align: center; padding: 32px 0; }
.user-list { width: 100%; table-layout: fixed; border-collapse: collapse; font-size: 14px; line-height: 1.55; overflow-wrap: anywhere; }
td, th { padding: 11px 10px; text-align: left; border-bottom: 1px solid var(--el-border-color-lighter); }
th { background: var(--el-fill-color-light); font-weight: 500; }
th:nth-child(2) { width: 198px; }
th:nth-child(3) { width: 128px; }
th:last-child { width: 40%; }
.user-row:hover, .user-row:focus-within { background: var(--el-fill-color-lighter); }
.id { user-select: all; cursor: text; font-variant-numeric: tabular-nums; }
.buttons { display: flex; flex-wrap: wrap; gap: 4px 10px; }
.buttons:empty::before { content: "—"; color: var(--el-text-color-secondary); }
.buttons .el-button { margin: 0; min-height: 30px; }
@media (max-width: 1100px) {
  .query { grid-template-columns: minmax(0,1fr) minmax(0,1fr); }
  .user-list, tbody { display: block; }
  thead { position: absolute; clip-path: inset(50%); width: 1px; overflow: hidden; }
  .user-row { display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: start; border-top: 1px solid var(--el-border-color); padding: 12px 0; }
  td { display: block; padding: 2px 0; border: 0; }
  td:nth-child(3) { grid-row: 1; grid-column: 2; }
  td:nth-child(2), td:last-child { grid-column: 1 / -1; }
  td:nth-child(2)::before { content: "账户 ID  "; color: var(--el-text-color-regular); }
}
@media (max-width: 560px) {
  .query > div:nth-child(-n+2) { grid-column: 1 / -1; }
  .query { grid-template-columns: minmax(0, 1fr) auto; }
  .buttons .el-button { min-height: 38px; }
}
</style>
