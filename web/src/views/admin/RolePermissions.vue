<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { ElDrawer, type ScrollbarInstance } from "element-plus";
import { role, malformed, type Permission, type Role } from "../../api/administration";
import {
  loadPermissionDirectory, permissionDescription, permissionMeta, permissionList, permissionModules, permissionPage,
  permissionPageSize, type PermissionDirectory
} from "../../api/permissionDirectory";
import {
  directoryConflict, filterBindings, permissionViews, relatedQuery, type PermissionView
} from "../../api/rolePermissions";
import { useAuthStore } from "../../store/modules/auth";
import PermissionBrowser from "./PermissionBrowser.vue";
import GrantDialog from "./GrantDialog.vue";
import { feedback } from "./useAdministration";

const props = defineProps<{ target: Role }>();
const emit = defineEmits<{ close: [] }>();
import { useGrantDesk } from "../../store/grantDesk";
const desk = useGrantDesk();
const feedbackPanel = Symbol();
const warning = computed(() => desk.panelWarning(feedbackPanel));
const auth = useAuthStore();
const owner = auth.account?.userId;
const id = props.target.id;
const path = "/admin/roles/" + id;
const allowed = computed(() => auth.canAccess && auth.account?.userId === owner && props.target.id === id &&
  auth.has("role:read") && auth.has("role:permission:manage"));
const current = shallowRef<Role>();
const bound = shallowRef<Permission[]>();
const directory = shallowRef<PermissionDirectory>();
const canBrowse = computed(() => allowed.value && !props.target.protectedRole && auth.has("permission:read"));
const grant = shallowRef<Permission>();
const loading = ref(false);
const operationError = ref("");
const busy = computed(() => !!grant.value);
const relationError = ref("");
const directoryError = ref("");
const result = ref("");
const keyword = ref("");
const moduleName = ref("");
const mode = ref<PermissionView>("已配置及可添加");
const overview = ref(false);
const located = ref("");
const scrollbar = ref<ScrollbarInstance>();
const list = computed(() => scrollbar.value?.wrapRef);
const normalSize = ref(permissionPageSize);
const overviewSize = ref(permissionPageSize);
const size = computed({
  get: () => overview.value ? overviewSize.value : normalSize.value,
  set(value: number) {
    if (overview.value) overviewSize.value = value;
    else normalSize.value = value;
    turn(1);
  }
});
const page = ref(1);
const overviewPage = ref(1);
let originalTop = 0;
let queryTop = 0;
let position = 0;
let activeId = "";
let pending: AbortController | undefined;
const conflicts = computed(() => !!bound.value && !!directory.value && directoryConflict(bound.value, directory.value));
const choices = computed(() => canBrowse.value && !conflicts.value ? directory.value : undefined);
const filtered = computed(() => {
  const rows = bound.value ?? [];
  if (located.value) return filterBindings(rows, choices.value, "全部获准目录", "", "", located.value);
  if (overview.value) return filterBindings(rows, undefined, "仅已配置", "", "");
  return filterBindings(rows, choices.value, mode.value, moduleName.value, keyword.value);
});
const hasFilter = computed(() => !!(keyword.value.trim() || moduleName.value || mode.value !== permissionViews[0]));
const moduleOptions = computed(() => permissionModules.filter(name => name !== "其他权限" ||
  [...(bound.value ?? []), ...(choices.value?.rows ?? [])].some(row => permissionMeta(row.code).module === name)));
// 先按完整绑定和所有获准候选核对条件，再切显示页。临时视图各自保存位置。
const matches = computed(() => moduleName.value && !overview.value && !located.value
  ? filterBindings(bound.value ?? [], choices.value, mode.value, "", keyword.value).groups : filtered.value.groups);
const remote = computed(() => !overview.value && choices.value?.complete === false);
const visible = computed(() => permissionPage(filtered.value.groups,
  located.value ? 1 : overview.value ? overviewPage.value : page.value, remote.value ? Infinity : size.value));
const shownHere = computed(() => visible.value.groups.reduce((sum, group) =>
  sum + group.items.filter(row => filtered.value.configured.has(row.id)).length, 0));
function turn(number: number) {
  if (overview.value) overviewPage.value = number;
  else page.value = number;
  if (list.value) list.value.scrollTop = 0;
}
const queryCodes = computed(() => new Set(bound.value?.map(row => row.code)));
const editable = computed(() => allowed.value && !!current.value && !current.value.protectedRole &&
  !!bound.value && !loading.value && !conflicts.value);
const canAdd = (row: Permission) => editable.value && !filtered.value.configured.has(row.id) &&
  choices.value?.rows.some(item => item.id === row.id && item.code === row.code && item.name === row.name &&
    item.enabled && item.delegable && item.sensitive === row.sensitive);
const missingQuery = computed(() => {
  const query = grant.value && relatedQuery(grant.value, queryCodes.value);
  return bound.value && query && !queryCodes.value.has(query.code) ? query : undefined;
});

function resetFilters() {
  located.value = "";
  overview.value = false;
  keyword.value = "";
  moduleName.value = "";
  mode.value = "已配置及可添加";
}
function showAll() {
  originalTop = list.value?.scrollTop ?? 0;
  overviewSize.value = normalSize.value;
  overviewPage.value = 1;
  overview.value = true;
  void restore(0);
}
function goBack() {
  if (located.value) {
    located.value = "";
    void restore(queryTop);
    return;
  }
  overview.value = false;
  if (!remote.value) page.value = visible.value.number;
  void restore(originalTop);
}
function locate(query: string) {
  // 定位只切换临时视图，保留原筛选和全清单各自的返回位置。关闭确认即废弃其预览。
  queryTop = list.value?.scrollTop ?? 0;
  grant.value = undefined;
  activeId = "";
  located.value = query;
  void restore(0, choices.value?.rows.find(row => row.code === query)?.id);
}
function remember(row: Permission) {
  activeId = row.id;
  position = list.value?.scrollTop ?? 0;
}
async function restore(top: number, focusId = "") {
  await nextTick();
  const panel = list.value;
  if (!panel || !allowed.value || grant.value) return;
  panel.scrollTop = top;
  const row = focusId && panel.querySelector<HTMLElement>('[data-id="' + focusId + '"]');
  (row || panel).focus({ preventScroll: true });
  if (row) row.scrollIntoView({ block: "nearest" });
}
function clear() {
  pending?.abort();
  bound.value = current.value = directory.value = grant.value = undefined;
  result.value = operationError.value = relationError.value = directoryError.value = "";
}
onBeforeUnmount(clear);

// 分别读取角色、完整绑定和候选。目录失败时不丢失独立核实的关系，不用上轮数据补齐新一轮。
async function load(saved = false, serverPage = directory.value?.number ?? 1) {
  pending?.abort();
  if (!allowed.value) { clear(); emit("close"); return; }
  const request = new AbortController();
  pending = request;
  const { signal } = request;
  const valid = () => !signal.aborted && allowed.value;
  loading.value = true;
  bound.value = current.value = directory.value = undefined;
  relationError.value = directoryError.value = operationError.value = "";
  const prefix = saved ? "本次已保存，最新清单尚未加载。" : "";
  try {
    const actual = role(await auth.requests.read(path, signal, saved));
    if (!valid()) return;
    if (actual.id !== id || actual.code !== props.target.code || actual.protectedRole !== props.target.protectedRole) throw malformed();
    current.value = actual;
    const rows = permissionList(await auth.requests.read(path + "/permissions", signal, saved));
    if (!valid()) return;
    bound.value = rows;
    if (canBrowse.value) {
      try {
        const data = await loadPermissionDirectory(auth.requests.read, signal, serverPage, saved);
        if (valid() && canBrowse.value) directory.value = data;
      } catch (cause) {
        if (valid() && canBrowse.value) directoryError.value = prefix + "权限目录尚未加载。" + feedback(cause);
      }
    }
  } catch (cause) {
    if (valid()) relationError.value = prefix + feedback(cause);
  } finally {
    if (valid()) {
      loading.value = false;
      if (!choices.value?.complete) located.value = "";
      if (!located.value && bound.value) {
        if (overview.value) overviewPage.value = visible.value.number;
        else if (!remote.value) page.value = visible.value.number;
      }
      if (grant.value && !canAdd(grant.value)) {
        grant.value = undefined;
        if (!relationError.value && !directoryError.value) operationError.value = "目标或授权条件已变化，请重新核对。";
      }
      if (activeId) { void restore(position, activeId); activeId = ""; }
    }
  }
}
watch([allowed, canBrowse], ([valid, browse], previous) => {
  if (!valid) { clear(); emit("close"); return; }
  if (!browse && previous?.[1]) {
    grant.value = undefined;
    result.value = "";
    resetFilters();
  }
  void load(false, 1);
}, { immediate: true, flush: "sync" });
watch([moduleName, keyword, mode], () => turn(1));

const removing = ref(false);
const validRemoval = computed(() => editable.value && !!grant.value && grant.value.delegable &&
  bound.value?.some(row => row.id === grant.value?.id && row.code === grant.value.code && row.delegable) && filtered.value.configured.has(grant.value.id));
const grantPath = (row: Permission) => path + "/permissions/" + row.id;
function select(row: Permission, withdraw: boolean) {
  if (busy.value || desk.blocked(grantPath(row))) return;
  if (withdraw ? !editable.value || !row.delegable || !filtered.value.configured.has(row.id) : !canAdd(row)) return;
  remember(row);
  removing.value = withdraw;
  result.value = operationError.value = "";
  grant.value = row;
}
function granted(changed: boolean) {
  if (!allowed.value || !grant.value) return;
  const name = (current.value ?? props.target).name;
  result.value = changed ? (removing.value ? "已从「" + name + "」解除「" : "已为「" + name + "」添加「") +
    grant.value.name + "」。" : "本次未发生变更，请核对最新配置。";
}
desk.onRevision(target => target.target.roleId === id, saved => {
  if (!allowed.value) return;
  result.value = "";
  void load(saved);
});
</script>

<template>
  <el-drawer :model-value="true" :title="(current ?? target).name + (target.protectedRole ? ' · 查看权限' : ' · 配置权限')"
    size="min(1060px, 100vw)" class="role-drawer"
    :close-on-click-modal="!busy && !grant" :before-close="() => !busy && !grant && emit('close')">
    <div v-if="allowed" class="assignment-page" data-grant-parent tabindex="-1">
      <div class="role-info">
        <div class="identity">
          <span>{{ target.code }}</span>
          <span>{{ (current ?? target).enabled ? "已启用" : "已停用，恢复后原配置可能生效" }}</span>
          <span v-if="target.protectedRole">系统管理角色受保护，仅供查看</span>
          <span v-else>修改会影响所有成员。只调整一人，请到「用户管理」。</span>
        </div>
        <p><strong>角色职责</strong>{{ (current ?? target).description || "未填写" }}</p>
      </div>
      <PermissionBrowser v-model:selected="moduleName" v-model:keyword="keyword" v-model:size="size"
        :modules="moduleOptions" :matches="matches" :filtered="hasFilter" :expand="!!keyword.trim()"
        :page="visible.number" :total="visible.total" :remote="remote" :simple="overview || !!located || !bound"
        :disabled="busy || loading || !!grant" @page="turn" @reset="resetFilters">
        <template #filters>
          <div v-if="choices" class="views" role="group" aria-label="配置视图">
            <button v-for="view in permissionViews" :key="view" type="button" :aria-pressed="mode === view" @click="mode = view">{{ view }}</button>
          </div>
        </template>
        <template #default="{ showCode }">
          <div v-if="remote && choices" class="paged">
            目录超过 100 项，仅搜索已配置权限和当前页。全目录搜索和统计暂不可用。
            <el-pagination :current-page="choices.number" :page-size="permissionPageSize" :total="choices.total"
              layout="prev, pager, next" :pager-count="5" :disabled="busy || loading" @update:current-page="load(false, $event)" />
          </div>
          <div class="binding-summary" aria-live="polite">
            <span v-if="!bound">已配置数量尚未核实</span>
            <span v-else-if="located">已定位查询权限 <strong>{{ located }}</strong></span>
            <strong v-else-if="overview">全部已配置 {{ bound.length }} 项</strong>
            <span v-else>
              <strong>已配置 {{ bound.length }} 项</strong>
              <template v-if="shownHere < filtered.shown">，本页 {{ shownHere }} 项，其他页 {{ filtered.shown - shownHere }} 项</template>
              <template v-else-if="keyword.trim() || moduleName">，当前显示其中 {{ filtered.shown }} 项</template>
              <strong v-if="filtered.hidden" class="outside">另 {{ filtered.hidden }} 项在{{ filtered.outside }}</strong>
            </span>
            <el-button v-if="located || overview" plain @click="goBack">{{ located && overview ? "返回全部已配置" : "返回原筛选" }}</el-button>
            <el-button v-else-if="bound?.length" type="primary" plain @click="showAll">查看全部已配置</el-button>
          </div>
          <p v-if="!target.protectedRole && !canBrowse">无权查看权限目录，仅显示该角色已配置的权限。</p>
          <el-button v-if="desk.pending.value.size || desk.listWarning.value" data-grant-entry
            :aria-describedby="warning ? 'permission-history-warning' : undefined"
            @click="desk.openHistory()">我的授权办理</el-button>
          <p v-if="warning" id="permission-history-warning" class="outcome" role="status">{{ warning }}</p>
          <p v-if="result" class="outcome" role="status">{{ result }}</p>
          <div v-if="operationError || relationError || directoryError || conflicts" role="alert" class="problem">
            {{ operationError || relationError || directoryError || "目录与绑定信息不一致，请重新核对后办理。" }}
            <el-button link type="primary" :disabled="busy || loading" @click="load(false, 1)">重新读取</el-button>
          </div>
          <el-scrollbar ref="scrollbar" class="permission-list" always :tabindex="0" role="region"
            :aria-busy="loading" aria-label="权限清单">
            <p v-if="loading">正在核对角色配置…</p>
            <template v-else-if="bound">
              <div v-if="!filtered.groups.length" class="empty">
                <p v-if="!bound.length && (overview || mode === '仅已配置' || !choices)">该角色尚未配置权限。</p>
                <p v-else-if="filtered.restrictedMatches">匹配的权限已停用或不允许分配。</p>
                <p v-else>没有匹配的权限，请调整筛选条件。</p>
                <el-button v-if="filtered.restrictedMatches" link type="primary" @click="mode = '全部获准目录'">在全部获准目录中查看</el-button>
                <el-button v-else-if="!overview && !located && choices && mode === '仅已配置'" link type="primary"
                  @click="mode = '已配置及可添加'">查看可添加权限</el-button>
              </div>
              <section v-for="group in visible.groups" :key="group.module">
                <h3 v-if="!moduleOptions.includes(moduleName) || overview || located">{{ group.module }}</h3>
                <div v-if="group.query" class="condition">
                  {{ group.query.hint }}
                  <el-button v-if="choices?.complete" link type="primary" @click="locate(group.query.code)">定位查询权限</el-button>
                </div>
                <div v-for="row in group.items" :key="row.id" class="permission-row" :data-code="row.code" :data-id="row.id" tabindex="-1">
                  <div class="entry">
                    <strong>{{ row.name }}</strong> <small>{{ permissionMeta(row.code).kind }}</small>
                    <code v-if="showCode(row.code)">{{ row.code }}</code>
                    <p v-if="permissionDescription(row)">{{ permissionDescription(row) }}</p>
                  </div>
                  <div class="state">
                    <strong v-if="filtered.configured.has(row.id)">已配置</strong><span v-else>未配置</span>
                    <span v-if="!row.enabled" class="inactive">{{ filtered.configured.has(row.id) ? "功能停用，恢复后可能生效" : "功能已停用" }}</span>
                    <span v-if="!row.delegable">{{ permissionMeta(row.code).kind === "系统管理" ? "仅限系统管理角色" : "当前策略禁止分配" }}</span>
                    <span v-if="row.sensitive">敏感 · 账户保护</span>
                  </div>
                  <div class="action">
                    <el-button v-if="filtered.configured.has(row.id) && row.delegable && !target.protectedRole"
                      type="danger" link :disabled="!editable || busy || desk.blocked(grantPath(row))" @click="select(row, true)">解除</el-button>
                    <el-button v-else-if="canAdd(row)" type="primary" link :disabled="busy || desk.blocked(grantPath(row))" @click="select(row, false)">添加</el-button>
                    <span v-else>只读</span>
                  </div>
                </div>
              </section>
            </template>
          </el-scrollbar>
        </template>
      </PermissionBrowser>
      <div class="bottom">
        <span>{{ target.protectedRole ? "此角色的权限不可修改。" : "每项权限单独提交，确认成功后生效。关闭不会撤销已完成的操作。" }}</span>
        <el-button type="primary" :disabled="busy || !!grant" @click="emit('close')">完成</el-button>
      </div>
    </div>
  </el-drawer>
  <GrantDialog v-if="grant && allowed && current && bound && (removing || canBrowse)" :key="grant.id" :feedback-panel="feedbackPanel" :path="grantPath(grant)"
    :binding="{ role: current, permission: grant, bound }"
    :withdraw="removing" :blocked="removing ? !validRemoval : !canAdd(grant)"
    :label="current.name + '（' + current.code + '）' + (removing || current.enabled ? '' : ' · 已停用') + ' → ' + grant.name + '（' + grant.code + '）'"
    @result="granted"
    @close="grant = undefined" @reload="load($event)">
    <template #default="{ busy: submitting }">
      <p v-if="removing">此次解除影响该角色的所有成员。</p>
      <div v-else-if="missingQuery" class="condition">
        {{ missingQuery.hint }}
        <el-button v-if="choices?.complete" link type="primary" :disabled="submitting"
          @click="locate(missingQuery.code)">定位查询权限</el-button>
      </div>
    </template>
  </GrantDialog>
</template>

<style scoped>
:global(.role-drawer .el-drawer__header) { margin-bottom: 6px; color: var(--el-text-color-primary); overflow-wrap: anywhere; }
:global(.role-drawer .el-drawer__title) { font-size: 18px; font-weight: 600; }
:global(.role-drawer .el-drawer__body) { padding-top: 0; }
.assignment-page { height: 100%; display: flex; flex-direction: column; gap: 12px; line-height: 1.55; font-size: 14px; overflow-wrap: anywhere; }
.role-info, .entry p, .bottom, .state, .action span, .paged { color: var(--el-text-color-regular); font-size: 13px; }
.identity, .binding-summary, .bottom, .views, .paged { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; }
.identity span + span { border-left: 1px solid var(--el-border-color); padding-left: 12px; }
.role-info p { max-height: 4.6em; overflow-y: auto; white-space: pre-wrap; margin-top: 4px; }
.role-info strong { margin-right: 10px; }
.binding-summary, .bottom { justify-content: space-between; }
.binding-summary { flex: none; border-radius: 5px; padding: 6px 12px; background: var(--el-color-primary-light-9); min-height: 44px; }
.binding-summary .el-button { color: var(--el-color-primary-dark-2); background: var(--el-bg-color); border-color: var(--el-color-primary-light-5); }
.binding-summary .el-button:hover { border-color: var(--el-color-primary); }
.outside { display: inline-block; margin-left: 16px; color: #8a4b08; }
.permission-browser { flex: 1; min-height: 320px; }
.views button { cursor: pointer; background: transparent; color: var(--el-text-color-regular); border: 0; }
.views { gap: 0; border-radius: 5px; background: var(--el-fill-color-light); padding: 2px; }
.views button { border-radius: 4px; padding: 4px 12px; }
.views button[aria-pressed="true"] { box-shadow: var(--el-box-shadow-lighter); background: var(--el-bg-color); }
.views button[aria-pressed="true"], .views button[aria-pressed]:hover, .condition .el-button { color: var(--el-color-primary-dark-2); }
.permission-list { flex: 1 1 auto; height: auto; min-height: 132px; }
.permission-list :deep(.el-scrollbar__wrap) { overscroll-behavior: contain; }
.permission-list :deep(.el-scrollbar__wrap:focus-visible), .permission-row:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: -2px; }
.empty { text-align: center; margin: 24px auto; color: var(--el-text-color-regular); }
.empty .el-button { margin-top: 8px; }
h3 { font-size: 14px; font-weight: 600; padding: 8px 12px; background: var(--el-fill-color-light); }
small, code { color: var(--el-text-color-regular); margin-left: 6px; font-size: 12px; font-weight: 400; }
.permission-row { display: grid; grid-template-columns: minmax(0, 1fr) 182px 70px; align-items: center; gap: 10px; padding: 10px 12px; border-bottom: 1px solid var(--el-border-color-lighter); }
.permission-row:hover { background: var(--el-fill-color-lighter); }
.state { display: grid; gap: 2px; }
.state strong { color: var(--el-color-success-dark-2); }
.action { text-align: right; }
.outcome { color: var(--el-text-color-regular); font-size: 13px; }
.condition, .problem { background: var(--el-color-warning-light-9); color: #824608; padding: 8px 12px; }
.grant-dialog .condition { margin-top: 12px; border-radius: 5px; }
.inactive { color: #824608; }
.bottom { padding-top: 12px; border-top: 1px solid var(--el-border-color-light); }
.bottom span { flex: 1; }
@media (max-width: 760px) {
  .assignment-page { gap: 8px; }
  .identity { gap: 2px 10px; }
  .identity span:last-child { flex-basis: 100%; border: 0; padding: 0; }
  .views { order: 1; width: 100%; }
  .views button { flex: 1 0 auto; font-size: 12px; padding: 6px 2px; }
  .binding-summary { font-size: 13px; padding: 6px 8px; }
  .outside { display: block; margin: 0; }
  .binding-summary .el-button { padding: 6px 8px; }
  .permission-row { grid-template-columns: minmax(0, 1fr) auto; padding: 10px 12px 10px 4px; gap: 6px; }
  .entry { grid-column: 1 / -1; }
  .state { display: flex; flex-wrap: wrap; gap: 2px 8px; }
  .bottom { padding-top: 8px; }
}
@media (max-height: 600px), (max-width: 760px) and (max-height: 730px) {
  .assignment-page { height: auto; }
  .permission-browser { flex: none; min-height: 0; }
  .permission-list { flex: none; }
}
</style>
