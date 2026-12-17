<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, shallowRef, watch } from "vue";
import { ElMessage } from "element-plus";
import { useElementSize } from "@vueuse/core";
import { AuthError } from "../../api/feedback";
import { catalogCode, catalogText, strip } from "../../api/input";
import { findOrganization, warehouse, warehouseOrganizations, type OrganizationOption, type Warehouse } from "../../api/catalog";
import { useAuthStore } from "../../store/modules/auth";
import FormField from "../FormField.vue";
import { useFieldErrors } from "../useFieldErrors";
import AdminList from "./AdminList.vue";
import CatalogSearch from "./CatalogSearch.vue";
import OrganizationSelect from "./OrganizationSelect.vue";
import { codeHint, creationReceipt, sameRecord, type CatalogReceipt } from "./catalogForm";
import { usePage, useOperation } from "./useAdministration";

const auth = useAuthStore();
const path = "/admin/warehouses";
const panel = ref<HTMLElement>();
const filters = ref<InstanceType<typeof CatalogSearch>>();
const { width } = useElementSize(panel);
const narrow = computed(() => width.value < 875);
const readable = computed(() => auth.canAccess && auth.has("warehouse:read"));
const { rows, total, number, size, loading, error, load, reset } = usePage(path, warehouse);
const { busy, run, runFor, error: operationError } = useOperation(() => readable.value, undefined, true);
const { errors, validate, clearErrors, setError, clearField } = useFieldErrors();
const lifetime = new AbortController();
onBeforeUnmount(() => lifetime.abort());

const mode = ref<"" | "新增仓库" | "仓库详情" | "编辑仓库">("");
const current = shallowRef<Warehouse>();
// 未完成整批校验时不可判断归属失效。空数组则明确表示当前没有合法候选。
const organizations = shallowRef<OrganizationOption[]>();
const form = reactive({ code: "", name: "", organizationId: "", address: "", description: "" });
const receipt = shallowRef<CatalogReceipt & { organization: string }>();
const showReceipt = ref(false);
const refreshAfterCreate = ref(false);
const stale = ref(false);
const filtered = ref(false);
let pending: AbortController | undefined;
function clearOrganizations() {
  pending?.abort();
  organizations.value = undefined;
}
onBeforeUnmount(clearOrganizations);
function clearForm() {
  clearOrganizations();
  clearErrors();
  stale.value = false;
  showReceipt.value = false;
  operationError.value = "";
  current.value = undefined;
  mode.value = "";
}
watch([() => auth.account?.userId, readable], () => {
  reset();
  clearForm();
  receipt.value = undefined;
  refreshAfterCreate.value = false;
}, { flush: "sync" });
watch(() => auth.has("warehouse:update"), allowed => {
  if (!allowed && mode.value === "编辑仓库") clearForm();
}, { flush: "sync" });
// 刷新上下文撤销全仓资格时，仅保留当前授权允许重新读取的资料。
watch(() => auth.context?.canCreateWarehouse, allowed => {
  if (allowed) return;
  receipt.value = undefined;
  showReceipt.value = false;
  refreshAfterCreate.value = false;
  if (mode.value === "新增仓库") clearForm();
}, { flush: "sync" });
const emptyText = computed(() => {
  if (loading.value) return "读取中…";
  if (error.value) return "暂时无法读取仓库资料，请点击「刷新」重试。";
  if (total.value > 0) return "本页暂无仓库，请返回上一页。";
  return filtered.value
    ? "未找到符合条件的仓库，请调整筛选条件或点击「重置」。"
    : "当前授权范围内暂无可显示的仓库。如有疑问，请联系管理员。";
});
const readonlyHint = computed(() => {
  if (!rows.value.some(row => !row.canEdit && !row.canToggle)) return "";
  if (rows.value.some(row => row.canEdit || row.canToggle)) return "标为「只读」的仓库不在你的维护范围内，只能查看详情。";
  // 筛选或翻页后可能只剩只读行，不能据此判断员工没有可维护的仓库。
  return "本页仓库只读。修改或启停需要相应权限和维护范围。"
    + (auth.context?.canCreateWarehouse ? "新增仓库不会自动扩大维护范围。" : "");
});
const creationHint = computed(() => {
  if (!auth.context?.warehouseCreationKnown) return "新增仓库资格尚未核实，请刷新后再核对。";
  if (auth.context.canCreateWarehouse || !auth.has("warehouse:create")) return "";
  return "你的查看范围未覆盖全部仓库（含未来新增）。请联系总部人员代为新增。" +
    "如果你负责新增仓库，请联系管理员核对角色和查看范围，无需扩大维护范围。";
});
const selected = computed(() => organizations.value && findOrganization(organizations.value, form.organizationId));
const unavailable = computed(() => organizations.value && !!form.organizationId && !selected.value);
const inactiveOwner = computed(() => unavailable.value && current.value?.organizationId === form.organizationId);
const canSave = computed(() => !!selected.value || (inactiveOwner.value && current.value?.enabled === false));
// 候选未取得或原选择已失效时不可提交。首次未选择时，允许通过「保存」定位必填项。
const canCheck = computed(() => canSave.value || (!form.organizationId && !!organizations.value?.length));
const organizationWarning = computed(() => {
  if (!organizations.value) return "";
  if (inactiveOwner.value && current.value) {
    const next = current.value.enabled ? "请改选有效组织。" : "仓库停用时可保留，启用前请恢复组织或改选。";
    return "原组织「" + current.value.organizationName + "」已失效。" + next;
  }
  if (unavailable.value) return organizations.value.length
    ? "所选组织已不可用，请重新选择。" : "所选组织已不可用，暂无其他组织，请联系组织管理员。";
  return organizations.value.length ? "" : "暂无有效组织，请联系组织管理员创建或启用组织。";
});

function search(criteria: Record<string, string>) {
  // 与翻页及刷新沿用同一组已提交条件，输入中的改动不改变当前结果说明。
  filtered.value = Object.keys(criteria).length > 0;
  void load(1, criteria);
}

function reload(page: number) {
  // 其他管理员可能刚调整了此人的全仓范围。刷新数据时同步更新新增入口。
  void auth.refreshContext();
  void load(page);
}
async function readOrganizations(item?: Warehouse) {
  clearOrganizations();
  const controller = new AbortController();
  pending = controller;
  const query = item ? "?warehouseId=" + item.id : "";
  const data = await auth.requests.read(path + "/organizations" + query, controller.signal);
  if (controller.signal.aborted || !auth.canAccess || !auth.has("warehouse:read")) return false;
  if (item ? !auth.has("warehouse:update") : !auth.context?.canCreateWarehouse) {
    throw new AuthError("仓库办理资格已变化，请刷新列表后核对。");
  }
  organizations.value = warehouseOrganizations(data);
  return true;
}
function refreshOrganizations() {
  void run(async () => {
    delete errors["warehouse-organization"];
    await readOrganizations(current.value);
  });
}
function open(row?: Pick<Warehouse, "id" | "code">, detail = false) {
  void run(async () => {
    if (!detail && !(row ? auth.has("warehouse:update") : auth.context?.canCreateWarehouse)) return;
    clearOrganizations();
    const item = row ? warehouse(await auth.requests.read(path + "/" + row.id, lifetime.signal)) : undefined;
    if (lifetime.signal.aborted || !readable.value) return;
    if (row && !sameRecord(row, item)) throw new AuthError("未读取到对应仓库，请刷新后核对。");
    if (item && !detail && (!item.canEdit || !auth.has("warehouse:update"))) throw new AuthError("当前仓库已变为只读，请刷新列表。");
    // 详情只用仓库响应中的归属名称，不能顺便读取写入候选。
    if (!detail && !await readOrganizations(item)) return;
    clearErrors();
    stale.value = false;
    showReceipt.value = false;
    current.value = item;
    form.code = item?.code ?? "";
    form.name = item?.name ?? "";
    form.organizationId = item?.organizationId ?? "";
    form.address = item?.address ?? "";
    form.description = item?.description ?? "";
    mode.value = !item ? "新增仓库" : detail ? "仓库详情" : "编辑仓库";
  });
}
function showCreated() {
  const saved = receipt.value;
  if (saved?.id && auth.context?.canCreateWarehouse) open({ id: saved.id, code: saved.code }, true);
}
function close() {
  if (busy.value) return;
  clearForm();
  if (refreshAfterCreate.value) {
    refreshAfterCreate.value = false;
    void load(number.value, undefined, true);
  }
}

function save() {
  const item = current.value;
  if (busy.value || stale.value || !canCheck.value || !mode.value || mode.value === "仓库详情" || showReceipt.value) return;
  if (item ? !item.canEdit || !auth.has("warehouse:update") : !auth.context?.canCreateWarehouse) return;
  operationError.value = "";
  if (!validate({
    "warehouse-name": () => catalogText(form.name, "仓库名称", 120),
    "warehouse-code": () => !item && catalogCode(form.code),
    "warehouse-organization": () => {
      if (!canSave.value) throw new AuthError("请选择有效的所属组织。");
    },
    "warehouse-address": () => catalogText(form.address, "地址", 255, true),
    "warehouse-description": () => catalogText(form.description, "说明", 500, true)
  })) return;
  void runFor(() => item ? auth.has("warehouse:update") : !!auth.context?.canCreateWarehouse, async scope => {
    const data = {
      name: strip(form.name), organizationId: form.organizationId,
      address: strip(form.address) || null, description: strip(form.description) || null
    };
    try {
      if (item) {
        await auth.requests.write("put", path + "/" + item.id, { ...data, version: item.version }, scope);
        ElMessage.success("仓库已保存");
        clearForm();
        if (!lifetime.signal.aborted && readable.value) await load(number.value, undefined, true);
        return;
      }
      const code = strip(form.code);
      const owner = selected.value;
      if (!owner) throw new AuthError("请重新选择有效的所属组织。");
      const saved = await creationReceipt({ name: data.name, code }, auth.requests.write("post", path, { ...data, code }, scope));
      if (!scope.current() || !mode.value) return;
      receipt.value = { ...saved, organization: owner.path + " · " + owner.code };
      if (saved.id) refreshAfterCreate.value = true;
      clearOrganizations();
      showReceipt.value = true;
    } catch (cause) {
      if (!scope.current()) return;
      if (cause instanceof AuthError && cause.stage === "rejected") {
        if (cause.status === 403) clearOrganizations();
        // 同一冲突码还可表示版本变化和归属失效。仅定位已按当前动作核验的具体原因。
        if (cause.code === "REFERENCE_POLICY_CONFLICT") {
          if (!item && cause.message.startsWith("仓库编码已使用")) return setError("warehouse-code", cause.message);
          if (cause.message.startsWith("所属组织或上级组织已停用")) {
            clearOrganizations();
            throw new AuthError("所属组织或上级组织已停用，请刷新组织后改选。");
          }
          if (item) stale.value = true;
        }
      }
      if (cause instanceof AuthError && cause.stage === "unknown") clearForm();
      throw cause;
    }
  });
}
function toggle(item: Warehouse) {
  const action = item.enabled ? "停用" : "启用";
  void runFor(() => auth.has("warehouse:status"), async scope => {
    if (!item.canToggle || !auth.has("warehouse:status")) throw new AuthError("仓库启停权限已变化，请刷新后核对。");
    await auth.requests.write("put", path + "/" + item.id + "/status", { version: item.version, enabled: !item.enabled }, scope);
    ElMessage.success("仓库已" + action);
    if (!lifetime.signal.aborted && readable.value) await load(number.value, undefined, true);
  }, `确认${action}仓库「${item.name}（${item.code}）」？` + (item.enabled ? "停用后保留现有仓库授权。" : ""));
}
</script>

<template>
  <AdminList title="仓库管理" v-bind="{ loading, error, number, size, total }" @load="reload">
    <template #action>
      <el-button v-if="auth.has('warehouse:create')" type="primary" :disabled="busy || !auth.context?.canCreateWarehouse" @click="open()">新增仓库</el-button>
    </template>
    <el-alert v-if="creationHint" title="暂时无法新增仓库" type="info" :closable="false" :description="creationHint" />
    <el-alert v-if="receipt && !mode" :type="receipt.id ? 'success' : 'warning'" @close="receipt = undefined"
      :title="receipt.id ? (error ? '仓库已创建，最新列表暂未加载' : '仓库已创建') : '本次创建结果尚未确认'">
      <p>{{ receipt.name }} · {{ receipt.code }}　{{ receipt.organization }}</p>
      <el-button v-if="receipt.id" link type="primary" :disabled="busy" @click="showCreated">查看仓库详情</el-button>
      <p v-else>请按完整编码核对名称和所属组织，避免重复创建。同编码档案存在不能单独证明本次提交成功。</p>
      <p v-if="receipt.guidance">{{ receipt.guidance }}</p>
      <el-button v-if="!receipt.id" link type="primary" :disabled="busy || loading" @click="filters?.reviewCode(receipt.code)">按编码核对</el-button>
    </el-alert>
    <el-alert v-if="operationError && !mode" type="error" :title="operationError" @close="operationError = ''" />
    <div ref="panel"><CatalogSearch ref="filters" subject="仓库" :loading="loading" @search="search" /></div>
    <p v-if="readonlyHint" class="readonly-hint">{{ readonlyHint }}</p>
    <el-table :data="rows" row-key="id" :empty-text="emptyText">
      <el-table-column v-if="narrow" label="仓库" min-width="120">
        <template #default="{ row }">
          <strong>{{ row.name }}</strong>
          <span class="compact-line">{{ row.code }}</span>
          <span class="compact-line">{{ row.organizationName }} · {{ row.enabled ? "启用" : "停用" }}</span>
        </template>
      </el-table-column>
      <template v-else>
        <el-table-column prop="code" label="仓库编码" min-width="140" />
        <el-table-column prop="name" label="仓库名称" min-width="160" />
        <el-table-column prop="organizationName" label="所属组织" min-width="145" />
        <el-table-column prop="address" label="地址" min-width="160" show-overflow-tooltip />
        <el-table-column label="状态" width="80"><template #default="{ row }">
          <el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? "启用" : "停用" }}</el-tag>
        </template></el-table-column>
      </template>
      <el-table-column label="操作" :width="narrow ? 140 : 190" class-name="warehouse-actions"><template #default="{ row }">
        <el-button link type="primary" :disabled="busy" @click="open(row, true)">详情</el-button>
        <el-tag v-if="!row.canEdit && !row.canToggle" class="readonly" size="small" type="info">只读</el-tag>
        <el-button v-if="row.canEdit && auth.has('warehouse:update')" link type="primary" :disabled="busy" @click="open(row)">编辑</el-button>
        <el-button v-if="row.canToggle && auth.has('warehouse:status')" link :type="row.enabled ? 'danger' : 'primary'" :disabled="busy" @click="toggle(row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
      </template></el-table-column>
    </el-table>
  </AdminList>

  <el-dialog :model-value="!!mode" :title="showReceipt ? (receipt?.id ? '仓库创建成功' : '创建结果待核对') : mode"
    width="520px" class="admin-dialog" destroy-on-close :close-on-click-modal="false" :before-close="close">
    <template v-if="showReceipt && receipt">
      <dl class="admin-details">
        <dt>仓库名称</dt><dd>{{ receipt.name }}</dd>
        <dt>仓库编码</dt><dd>{{ receipt.code }}</dd>
        <dt>所属组织</dt><dd>{{ receipt.organization }}</dd>
      </dl>
      <p class="receipt-hint" v-if="receipt.id">创建仓库不会改变你的维护范围。编辑或启停仍需有对应权限及维护范围。</p>
      <p class="receipt-hint" v-else>暂时无法确认本次创建结果。请返回列表按完整编码核对，不要重复提交。</p>
      <p v-if="receipt.guidance">{{ receipt.guidance }}</p>
      <el-alert v-if="operationError" :title="operationError" type="error" :closable="false" />
      <div class="form-actions">
        <el-button :disabled="busy" @click="close">返回列表</el-button>
        <el-button v-if="receipt.id && auth.context?.canCreateWarehouse" :disabled="busy" @click="open()">继续新增</el-button>
        <el-button v-if="receipt.id" :loading="busy" type="primary" @click="showCreated">查看仓库详情</el-button>
      </div>
    </template>
    <template v-else-if="current && mode === '仓库详情'">
      <div class="warehouse-identity">
        <strong>{{ current.name }}</strong>
        <el-tag :type="current.enabled ? 'success' : 'info'">{{ current.enabled ? "启用" : "停用" }}</el-tag>
        <el-tag v-if="!current.canEdit && !current.canToggle" type="info">只读</el-tag>
      </div>
      <dl class="admin-details">
        <dt>仓库编码</dt><dd>{{ current.code }}</dd>
        <dt>所属组织</dt><dd>{{ current.organizationName }}</dd>
        <dt>地址</dt><dd>{{ current.address || "—" }}</dd>
        <dt>说明</dt><dd>{{ current.description || "—" }}</dd>
      </dl>
      <div class="form-actions"><el-button @click="close">关闭</el-button></div>
    </template>
    <el-form v-else-if="mode" label-position="top" novalidate :disabled="busy" @input="clearField" @submit.prevent="save">
      <FormField id="warehouse-name" label="仓库名称" required :error="errors['warehouse-name']" v-slot="control">
        <el-input v-bind="control" v-model="form.name" placeholder="最多 120 个字符" />
      </FormField>
      <FormField id="warehouse-code" label="仓库编码" required :error="errors['warehouse-code']"
        :hint="current ? '创建后不可修改。' : codeHint" v-slot="control">
        <el-input v-bind="control" v-model="form.code" :disabled="!!current" autocapitalize="none" spellcheck="false" />
      </FormField>
      <div class="organization-field">
        <FormField id="warehouse-organization" label="所属组织" required :error="errors['warehouse-organization']"
          :hint="current ? '更换组织不影响仓库授权。' : undefined" v-slot="control">
          <el-alert v-if="organizationWarning" :title="organizationWarning" type="warning" :closable="false" />
          <OrganizationSelect v-if="organizations" v-bind="control" v-model="form.organizationId"
            @update:model-value="delete errors['warehouse-organization']"
            :options="organizations" :placeholder="inactiveOwner && canSave ? '保留原归属' : undefined" />
          <span v-else role="status">{{ busy ? "正在读取组织…" : "未能读取组织，请点击「刷新组织」。" }}</span>
        </FormField>
        <el-button class="refresh-organization" link type="primary" :disabled="stale" @click="refreshOrganizations">刷新组织</el-button>
      </div>
      <FormField id="warehouse-address" label="地址" :error="errors['warehouse-address']" v-slot="control">
        <el-input v-bind="control" v-model="form.address" placeholder="最多 255 个字符" />
      </FormField>
      <FormField id="warehouse-description" label="说明" :error="errors['warehouse-description']" v-slot="control">
        <el-input v-bind="control" v-model="form.description" type="textarea" :rows="2" placeholder="最多 500 个字符" />
      </FormField>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button @click="close">取消</el-button>
        <el-button v-if="stale" type="primary" :loading="busy" @click="open(current)">放弃修改并重新读取</el-button>
        <el-button v-else native-type="submit" type="primary" :disabled="!canCheck" :loading="busy">保存</el-button>
      </div>
    </el-form>
  </el-dialog>
</template>

<style scoped>
.el-alert--info { --el-color-info: var(--el-text-color-primary); white-space: pre-line; }
.compact-line, .readonly-hint, .receipt-hint { color: var(--el-text-color-regular); font-size: 13px; font-weight: 400; }
.compact-line { display: block; }
.warehouse-identity { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding-bottom: 12px; margin-bottom: 14px; border-bottom: 1px solid var(--el-border-color-lighter); }
.warehouse-identity strong { font-size: 16px; color: var(--el-text-color-primary); overflow-wrap: anywhere; }
.admin-details dd { white-space: pre-wrap; }
.el-table :deep(.warehouse-actions .cell) { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; }
.el-table :deep(.warehouse-actions .el-button) { margin: 0; }
.readonly-hint { margin: 0 0 12px; }
.receipt-hint { line-height: 1.6; margin: 16px 0 0; }
.organization-field { position: relative; }
.refresh-organization { position: absolute; right: 0; top: 0; min-height: 22px; }
.organization-field :deep(.el-form-item__label) { padding-right: 76px; height: auto; }
@media (max-width: 420px) {
  .form-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
  .form-actions .el-button { margin-left: 0; }
}
.organization-field .el-alert { margin-bottom: 8px; line-height: 1.5; overflow-wrap: anywhere; }
</style>
