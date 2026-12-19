<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { useDirectoryPosition, type DirectoryPosition, type RowPosition } from "../../store/directoryPosition";
import { useDirectoryRows } from "./useDirectoryRows";
import { ElOption, ElSelect } from "element-plus";
import { strip } from "../../api/input";
import { criteria, CriteriaError, directory, directoryPath, pageSize, type AccountSummary, type Criteria } from "../../api/userDirectory";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";
import { useGrantDesk } from "../../store/grantDesk";
import AdminList from "./AdminList.vue";
import Assignments from "./Assignments.vue";
import Users from "./Users.vue";
import WarehouseScopeDialog from "./WarehouseScopeDialog.vue";
import { feedback } from "./useAdministration";

const auth = useAuthStore();
const desk = useGrantDesk();
const owner = auth.account?.userId;
const full = computed(() => auth.has("user:read"));
const entitled = () => auth.canAccess && auth.account?.userId === owner && (full.value || auth.has("user:directory:read"));
const empty = (): Criteria => ({ keyword: "", userId: "", status: "" });
const visit = useDirectoryPosition();
const previous = visit.value;
visit.value = undefined;
const original = shallowRef(previous?.original);
const draft = reactive(previous?.draft ?? empty());
const applied = shallowRef(previous?.applied ?? empty());
const rows = useDirectoryRows();
const { pane, highlight, unavailable } = rows;
const changed = computed(() => strip(draft.keyword) !== applied.value.keyword || draft.userId !== applied.value.userId ||
  draft.status !== applied.value.status);
const result = shallowRef<ReturnType<typeof directory>>();
const number = ref(previous?.page ?? 1);
const loading = ref(false);
const checking = ref(false);
const error = ref("");
const fieldIds = { keyword: "user-keyword", userId: "user-id", status: "user-status" };
const invalidInput = shallowRef<{ message: string; field?: keyof Criteria }>();
const help = ref(false);
const recoverId = ref("");
watch(draft, () => {
  const field = invalidInput.value?.field;
  if (!field) return;
  // 只复核上次提交标记的字段。编辑其他条件不能使未修正的错误消失。
  try {
    criteria({ ...empty(), [field]: draft[field] });
    invalidInput.value = undefined;
  } catch (cause) {
    if (!(cause instanceof CriteriaError)) throw cause;
    invalidInput.value = { field, message: feedback(cause) };
  }
});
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
const steps = reactive(new Map<string, string>());
const uncertainScopes = reactive(new Set<string>());
const stepId = ref("");
let savedHere = false;
let trigger: HTMLElement | undefined;
let source: RowPosition | undefined;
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
  if (disposed || active.value || !entitled() || loading.value) return;
  if (button?.isConnected) button.focus({ preventScroll: true });
  else document.getElementById("user-keyword")?.focus({ preventScroll: true });
});

function clearRows() {
  rows.reset();
  pending?.abort();
  result.value = undefined;
  loading.value = false;
}
function clearWork() {
  source = undefined;
  original.value = undefined;
  active.value = undefined;
  created.value = undefined;
  steps.clear();
  uncertainScopes.clear();
  stepId.value = "";
  outcome.value = error.value = recoverId.value = "";
  help.value = false;
  clearRows();
}
function open(mode: Mode, target?: AccountSummary) {
  if (verifying.value || active.value || !can(mode, target)) return;
  savedHere = false;
  source = target && rows.capture(target.id, mode === "status" ? target.status : mode);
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

async function load(current: number, saved = false, position?: RowPosition) {
  if (disposed || !entitled() || active.value) return;
  clearRows();
  if (position) rows.reserve();
  const initialFocus = document.activeElement;
  const request = new AbortController();
  pending = request;
  const filters = applied.value;
  const guard: OperationGuard = {
    current: () => !request.signal.aborted && entitled(),
    denied() { clearWork(); denied.value = "directory"; }
  };
  loading.value = true;
  error.value = recoverId.value = "";
  try {
    for (let attempt = 0; attempt < 2; attempt++) {
      number.value = current;
      const data = await auth.requests.read(directoryPath(filters, current), request.signal, saved, guard);
      if (!guard.current()) return;
      const page = directory(data, filters, current);
      const last = Math.max(1, Math.ceil(page.totalItems / pageSize));
      if (current <= last || attempt === 1) {
        result.value = page;
        const id = created.value?.id;
        if (id && page.items.some(row => row.id === id)) {
          rows.mark(id);
          if (filters.userId === id) created.value = undefined;
        }
        return;
      }
      current = last;
    }
  } catch (cause) {
    if (guard.current()) error.value = (saved ? "本次已保存，刷新失败。" : "") + feedback(cause);
  } finally {
    if (guard.current()) {
      loading.value = false;
      await nextTick();
      if (!guard.current() || disposed) return;
      rows.release();
      if (active.value || !position) return;
      // 慢请求期间用户可能已在输入、查询或切页，不能抢回焦点。
      const focused = document.activeElement;
      if (focused && focused !== document.body && focused !== initialFocus && !focused.closest(".el-overlay")) return;
      if (result.value) rows.restore(position);
      else document.getElementById("user-keyword")?.focus();
    }
  }
}
async function search() {
  if (composing.value || verifying.value || active.value) return;
  invalidInput.value = undefined;
  try {
    applied.value = criteria(draft);
    original.value = undefined;
    Object.assign(draft, applied.value);
    void load(1);
  } catch (cause) {
    const field = cause instanceof CriteriaError ? cause.field : undefined;
    invalidInput.value = { field, message: feedback(cause) };
    await nextTick();
    if (field && invalidInput.value?.field === field) document.getElementById(fieldIds[field])?.focus();
  }
}
function selectId(event: FocusEvent) {
  if (event.target instanceof HTMLElement) window.getSelection()?.selectAllChildren(event.target);
}
function snapshot(): DirectoryPosition {
  return { draft: { ...draft }, applied: { ...applied.value }, page: number.value, row: rows.capture() };
}
function reset(userId = "") {
  if (!userId) {
    Object.assign(draft, empty());
    search();
    return;
  }
  // 定位只使用回执里的 ID。将原列表与尚未提交的草稿分开保存。
  original.value ??= snapshot();
  applied.value = { ...empty(), userId };
  Object.assign(draft, applied.value);
  void load(1);
}
function returnToList() {
  const before = original.value;
  if (!before || verifying.value || active.value) return;
  original.value = undefined;
  applied.value = before.applied;
  Object.assign(draft, before.draft);
  void load(before.page, false, before.row);
}
onBeforeRouteLeave(() => {
  if (entitled() && !verifying.value) visit.value = { ...snapshot(), original: original.value };
});

function invalid(reason: string) {
  recoverId.value = active.value?.target?.id ?? "";
  outcome.value = "";
  active.value = undefined;
  clearRows();
  error.value = reason;
}
function saved(message: string, id?: string) {
  const target = active.value?.target;
  active.value = undefined;
  steps.clear();
  if (id) {
    created.value = { id, message };
    outcome.value = "";
  } else {
    outcome.value = (target ? target.username + " · ID " + target.id + "　" : "") + message;
  }
  void load(number.value, true, source);
}
function record(step: string, roleId?: string) {
  const id = active.value?.target?.id;
  if (!id) return;
  savedHere = true;
  outcome.value = "";
  if (stepId.value !== id) steps.clear();
  stepId.value = id;
  steps.set(roleId ?? "warehouse", step);
}
function submitScope() {
  // 新的一次保存可能与之前的范围相反，回执不明时不能再拿前次成功说明本次结果。
  if (stepId.value === active.value?.target?.id) steps.delete("warehouse");
  savedHere = false;
}
function uncertainScope() {
  const id = active.value?.target?.id;
  if (id) uncertainScopes.add(id);
}
// 一旦重办，原方向就不能再视为当前结果。丢回执时只能通过原办理号查证。
watch(desk.pending, entries => {
  if (!steps.size) return;
  for (const { target } of entries.values()) {
    if (target.target.subjectId === stepId.value) steps.delete(target.target.roleId);
  }
}, { flush: "sync" });
function closeGovernance() {
  active.value = undefined;
  void load(number.value, savedHere, source);
}

// 不用目录 200 推断完整读取权。相关权限发生变化时先清理，再按已提交条件重读。
const permissions = ["user:read", "user:directory:read", "user:create", ...Object.values(actions), "warehouse:read", "role:read", "user:disable", "user:restore"];
watch(() => auth.context, (next, previous) => {
  if (!entitled()) {
    clearWork();
    Object.assign(draft, empty());
    applied.value = empty();
    invalidInput.value = undefined;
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
  const position = !active.value ? rows.capture() : undefined;
  if (!active.value) {
    clearRows();
    if (position) rows.reserve();
    error.value = "";
  }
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
    if (!active.value && !error.value && !loading.value && !result.value) void load(number.value, false, position);
    else if (!loading.value) rows.release();
  }
}
function resume() {
  if (document.visibilityState === "visible" && (active.value || loading.value)) void refresh();
}
onMounted(() => {
  document.addEventListener("visibilitychange", resume);
  void load(number.value, false, previous?.row);
});
onBeforeUnmount(() => {
  disposed = true;
  document.removeEventListener("visibilitychange", resume);
  clearWork();
});
</script>

<template>
  <AdminList title="用户管理" :loading="loading || verifying" :error="error" @load="refresh">
    <template #context>
      <div class="user-context">
        <span>{{ verifying ? "正在核对最新资格" : full ? "可查看完整资料" : "可查询全局账户目录" }}</span>
        <el-button link type="primary" @click="help = true">办理与转办说明</el-button>
      </div>
    </template>
    <template #recovery>
      <el-button v-if="recoverId" type="primary" plain :disabled="verifying" @click="reset(recoverId)">按账户 ID 重新核对</el-button>
    </template>
    <template #action>
      <el-button v-if="!denied && can('create')" type="primary" :disabled="verifying" @click="open('create')">创建用户</el-button>
    </template>
    <el-alert v-if="created" type="success" @close="created = undefined">
      <template #title>
        {{ created.message }}
        <el-button type="primary" plain :disabled="verifying" @click="reset(created.id)">定位新账户</el-button>
      </template>
    </el-alert>
    <el-alert v-if="outcome" type="success" :title="outcome" @close="outcome = ''" />
    <el-alert v-if="steps.size" type="success" @close="steps.clear()"
      :title="'账户 ID ' + stepId + ' · ' + [...steps.values()].join('，') + '。角色和仓库授权分别保存，请从该账户继续核对。'" />
    <el-alert v-for="id in uncertainScopes" :key="id" type="warning" @close="uncertainScopes.delete(id)">
      <template #title>
        账户 ID {{ id }} 有一笔仓库授权结果待核实。请在「仓库授权」核对当前范围，联系值守核查审计，勿重复提交。
        <el-button plain :disabled="verifying" @click="reset(id)">定位账户</el-button>
      </template>
    </el-alert>
    <div v-if="original" class="return-line">
      <span>已按账户 ID 定位</span>
      <el-button link type="primary" :disabled="verifying" @click="returnToList">返回原列表</el-button>
    </div>
    <p v-if="unavailable" class="return-line" role="status">{{ unavailable }}</p>
    <form role="search" class="query filter-bar" autocomplete="off" @submit.prevent="search"
      @compositionstart="composing = true" @compositionend="composing = false">
      <div class="filter-field"><label for="user-keyword">用户名或昵称</label>
        <el-input id="user-keyword" name="keyword" autocomplete="off" spellcheck="false" v-model="draft.keyword" :aria-invalid="invalidInput?.field === 'keyword'"
          :aria-describedby="invalidInput?.field === 'keyword' ? 'query-error' : 'query-state'" placeholder="可输入部分名称…" clearable />
      </div>
      <div class="filter-field"><label for="user-id">账户 ID</label>
        <el-input id="user-id" name="userId" autocomplete="off" spellcheck="false" v-model="draft.userId" :aria-invalid="invalidInput?.field === 'userId'"
          :aria-describedby="invalidInput?.field === 'userId' ? 'query-error' : 'query-state'" inputmode="numeric" placeholder="精确匹配，如 123…" clearable />
      </div>
      <div class="filter-field"><label for="user-status">状态</label>
        <el-select id="user-status" name="status" aria-label="状态" v-model="draft.status" :empty-values="[null, undefined]" placeholder="全部"
          :aria-invalid="invalidInput?.field === 'status'" :aria-describedby="invalidInput?.field === 'status' ? 'query-error' : 'query-state'">
          <el-option label="全部" value="" /><el-option label="正常" value="NORMAL" /><el-option label="停用" value="DISABLED" />
        </el-select>
      </div>
      <div class="filter-actions">
        <el-button type="primary" native-type="submit" :disabled="verifying">查询</el-button>
        <el-button :disabled="verifying" @click="reset()">重置</el-button>
      </div>
      <span id="query-state" class="sr-only" role="status" aria-atomic="true">
        <template v-if="changed">按回车或查询应用新条件。翻页和刷新沿用上次条件。</template>
      </span>
    </form>
    <p v-if="invalidInput" id="query-error" class="query-error" role="alert">{{ invalidInput.message }}</p>
    <div ref="pane" class="directory-results">
      <table class="user-list" aria-label="用户目录">
        <thead><tr><th>昵称 / 用户名</th><th>账户 ID</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="row in result?.items" :key="row.id" class="user-row" :class="{ highlighted: row.id === highlight }" :data-id="row.id">
            <td><strong>{{ row.nickname }}</strong> <el-tag v-if="row.id === auth.account?.userId" size="small">本人</el-tag>
              <div class="username">{{ row.username }}</div></td>
            <td><span class="id" tabindex="0" @focus="selectId">{{ row.id }}</span></td>
            <td>
              <el-tag :type="row.status === 'NORMAL' ? 'success' : 'info'" size="small">{{ row.status === 'NORMAL' ? "正常" : "停用" }}</el-tag>
              <el-tag v-if="full && auth.has('user:role:manage') && row.protectedAccount" size="small">受保护</el-tag>
            </td>
            <td><div class="buttons">
              <el-button v-if="can('detail', row)" link type="primary" data-action="detail" @click="open('detail', row)">详情</el-button>
              <el-button v-if="can('edit', row)" link type="primary" data-action="edit" @click="open('edit', row)">编辑资料</el-button>
              <el-button v-if="can('roles', row)" link type="primary" data-action="roles" @click="open('roles', row)">角色</el-button>
              <el-button v-if="can('scope', row)" link type="primary" data-action="scope" @click="open('scope', row)">仓库授权</el-button>
              <span v-if="can('status', row) || can('reset', row)" class="account-actions">
                <el-button v-if="can('status', row)" class="status-action" link :type="row.status === 'NORMAL' ? 'danger' : 'primary'" :data-action="row.status" @click="open('status', row)">{{ row.status === 'NORMAL' ? "停用" : "恢复" }}</el-button>
                <el-button v-if="can('reset', row)" link type="danger" data-action="reset" @click="open('reset', row)">重置密码</el-button>
              </span>
            </div></td>
          </tr>
        </tbody>
      </table>
      <p v-if="!result?.items.length" class="empty" role="status">{{ emptyText }}</p>
      <div class="pager">
        <el-pagination v-if="result" :current-page="number" :page-size="pageSize" :total="result.totalItems"
          :pager-count="5" layout="total, prev, pager, next" @update:current-page="load($event)" />
      </div>
    </div>
  </AdminList>
  <el-dialog v-model="help" title="办理与转办说明" width="520px" class="admin-dialog" destroy-on-close>
    <dl class="admin-details handoff" tabindex="0">
      <dt>本人改密</dt><dd>点击顶栏用户名，进入「个人中心」修改自己的密码。系统账户只能由本人改密。</dd>
      <dt>重置密码</dt><dd>IT 运维可为符合条件的其他账户重置密码。办理前请核对工单、用户名和账户 ID。重置成功后原有会话失效，停用状态不变。</dd>
      <dt>受限转办</dt><dd>其他账户没有重置入口或操作明确被拒绝时，在工单中注明账户 ID 和未办理结果，转交有权的系统管理员独立核对、办理并反馈。结果不明时先查证，勿重复提交。</dd>
      <dt>开户</dt><dd>按已批准的工单创建账户。核对用户名和账户 ID，凭据通过安全渠道单独交给本人。</dd>
      <dt>到岗</dt><dd>系统管理员分配角色，按需单独设置仓库范围。请员工重新登录，核对能办和不能办的事项。</dd>
      <dt>调岗与离岗</dt><dd>资料维护请联系人事，授权请联系系统管理员。核对原角色和仓库授权，撤销不再需要的范围。停用保留原关系，复岗前请重新核实。</dd>
      <dt>值守中断</dt><dd>管理员无法办理或功能停用时，暂停并联系负责人，登记接手人和处理结果。恢复后复核目标、权限和既有结果，仅办理尚未完成的事项。不得共享账户或转发凭据。</dd>
    </dl>
    <template #footer><el-button type="primary" @click="help = false">知道了</el-button></template>
  </el-dialog>
  <template v-if="active">
    <Assignments v-if="active.mode === 'roles' && active.target" :target="active.target" :guard="active.guard"
      @saved="record" @invalid="invalid" @close="closeGovernance" />
    <WarehouseScopeDialog v-else-if="active.mode === 'scope' && active.target" :target="active.target" :guard="active.guard"
      @submitting="submitScope" @uncertain="uncertainScope" @saved="record" @invalid="invalid" @close="closeGovernance" />
    <Users v-else-if="active.mode !== 'roles' && active.mode !== 'scope'" :mode="active.mode" :target="active.target"
      :guard="active.guard" @close="active = undefined" @saved="saved" @invalid="invalid" />
  </template>
</template>

<style scoped>
.user-context { display: flex; align-items: center; gap: 12px; color: var(--el-text-color-secondary); font-size: 13px; }
.user-context .el-button { font-size: inherit; min-height: var(--el-component-size); }
.handoff { max-height: calc(100dvh - 180px); overflow-y: auto; overscroll-behavior: contain; line-height: 1.7; }
.username, .empty { color: var(--el-text-color-secondary); font-size: 13px; }
.query.filter-bar { display: grid; grid-template-columns: minmax(166px, 276px) minmax(182px, 212px) 108px max-content; }
.query .filter-field { width: auto; }
.query-error { margin: -6px 0 12px; color: var(--el-color-danger); font-size: 14px; }
.empty { text-align: center; padding: 32px 0; position: sticky; top: var(--bar-height); }
.directory-results { overflow-anchor: none; }
.user-row.highlighted { background: var(--el-color-primary-light-9); box-shadow: inset 3px 0 var(--el-color-primary); }
.return-line { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 12px; margin: 0 0 12px; font-size: 14px; }
.return-line .el-button { min-height: 32px; }
.user-list { width: 100%; table-layout: fixed; border-collapse: collapse; font-size: 14px; line-height: 1.5; overflow-wrap: anywhere; }
td, th { padding: 9px 12px; text-align: left; border-bottom: 1px solid var(--el-border-color-lighter); }
th { background: var(--el-fill-color-light); color: var(--el-text-color-regular); font-weight: 600; }
th:nth-child(2) { width: min(21%, 240px); }
th:nth-child(3) { width: 130px; }
th:last-child { width: max(40%, 388px); }
.user-row:hover, .user-row:focus-within { background: var(--el-fill-color-lighter); }
.id { user-select: all; cursor: text; font-variant-numeric: tabular-nums; }
.buttons { display: flex; flex-wrap: wrap; gap: 3px 10px; }
.buttons:empty::before { content: "—"; color: var(--el-text-color-secondary); }
.buttons .el-button { margin: 0; min-height: 32px; }
.account-actions { display: inline-flex; gap: 10px; }
.buttons .el-button + .account-actions { margin-left: 6px; }
@container (max-width: 860px) {
  th:last-child { width: 34%; }
  th:nth-child(3) { width: 90px; }
  .query.filter-bar { grid-template-columns: minmax(128px, 1fr) minmax(166px, 212px) 88px max-content; gap: 8px; }
}
@container (max-width: 632px) {
  .query.filter-bar { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1fr); }
  .user-list, tbody { display: block; }
  thead { position: absolute; clip-path: inset(50%); width: 1px; height: 1px; overflow: hidden; }
  .user-row { display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: start;
    border-top: 1px solid var(--el-border-color); padding: 10px 0; }
  td { display: block; padding: 2px 0; border: 0; }
  td:nth-child(3) { grid-row: 1; grid-column: 2; }
  td:nth-child(2), td:last-child { grid-column: 1 / -1; }
  td:nth-child(2)::before { content: "账户 ID  "; color: var(--el-text-color-secondary); }
  .buttons .el-button { min-height: 40px; }
  .buttons .el-button + .account-actions { margin-left: 0; }
}
@media (max-width: 560px) {
  .user-context { gap: 6px; }
  .handoff { grid-template-columns: minmax(0, 1fr); gap: 4px; }
  .handoff dt:not(:first-child) { margin-top: 8px; }
}
@container (max-width: 510px) {
  .query.filter-bar { grid-template-columns: 1fr auto 84px; }
  .query .filter-field:first-child { grid-column: 1 / 3; }
  .query .filter-field:nth-child(2) { grid-column: 1 / -1; }
  .query .filter-field:nth-child(3) { grid-row: 1; grid-column: 3; }
  .query .filter-actions { grid-column: 1 / 3; }
  .buttons { gap: 0 10px; }
}
</style>
