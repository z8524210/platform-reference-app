<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, shallowRef, watch } from "vue";
import { ElMessage, ElOption, ElSelect } from "element-plus";
import { items, malformed, validId } from "../../api/administration";
import { object } from "../../api/access";
import { AuthError, support } from "../../api/feedback";
import { catalogCode, catalogText } from "../../api/input";
import { choice, warehouse, type Choice, type Warehouse } from "../../api/catalog";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import CatalogSearch from "./CatalogSearch.vue";
import { usePage, useOperation } from "./useAdministration";

const auth = useAuthStore();
const path = "/admin/warehouses";
const { rows, total, number, size, loading, error, load } = usePage(path, warehouse);
const { busy, run, error: operationError } = useOperation();
const lifetime = new AbortController();
onBeforeUnmount(() => lifetime.abort());

const mode = ref<"" | "新增仓库" | "仓库详情" | "编辑仓库">("");
const current = shallowRef<Warehouse>();
const organizations = shallowRef<Choice[]>([]);
const form = reactive({ code: "", name: "", organizationId: "", address: "", description: "" });
interface Receipt { id?: string; guidance?: string; name: string; code: string; organization: string }
const receipt = shallowRef<Receipt>();
const showReceipt = ref(false);
const refreshAfterCreate = ref(false);
const filtered = ref(false);
// 刷新上下文撤销全仓资格时，仅保留当前授权允许重新读取的资料。
watch(() => auth.context?.canCreateWarehouse, allowed => {
  if (allowed) return;
  receipt.value = undefined;
  showReceipt.value = false;
  refreshAfterCreate.value = false;
  if (mode.value === "新增仓库") mode.value = "";
});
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
  const hint = "标为「只读」的仓库只能查看详情。";
  if (rows.value.some(row => row.canEdit || row.canToggle)) return hint + "这些仓库不在你的维护范围内。";
  // 筛选或翻页后可能只剩只读行，不能据此判断员工没有可维护的仓库。
  return hint + "修改或启停需要相应权限，且仓库须在你的维护范围内。"
    + (auth.context?.canCreateWarehouse ? "新增仓库不会自动获得修改或启停权限。" : "");
});
const creationHint = computed(() => {
  if (!auth.context?.warehouseCreationKnown) return "新增仓库资格尚未核实，请刷新后再核对。";
  if (auth.context.canCreateWarehouse || !auth.has("warehouse:create")) return "";
  return "你的查看范围未覆盖全部仓库（含未来新增）。请联系总部人员代为新增。" +
    "如果你负责新增仓库，请联系管理员核对角色和查看范围，无需扩大维护范围。";
});
const inactiveOwner = computed(() => current.value && !organizations.value.some(org => org.id === current.value?.organizationId));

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
function open(row?: Pick<Warehouse, "id">, detail = false) {
  void run(async () => {
    const item = row ? warehouse(await auth.requests.read(path + "/" + row.id, lifetime.signal)) : undefined;
    if (!detail) {
      // 仅取仓库业务允许选择的组织。普通查看不加载组织目录。
      const query = item ? "?warehouseId=" + item.id : "";
      organizations.value = items(await auth.requests.read(path + "/organizations" + query, lifetime.signal), choice);
    }
    if (lifetime.signal.aborted) return;
    if (item && !detail && !item.canEdit) throw new AuthError("当前仓库已变为只读，请刷新列表。");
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
function close() {
  if (busy.value) return;
  showReceipt.value = false;
  mode.value = "";
  if (refreshAfterCreate.value) {
    refreshAfterCreate.value = false;
    void load(1);
  }
}

function save() {
  if (!form.organizationId) return;
  void run(async () => {
    const item = current.value;
    const data = {
      name: catalogText(form.name, "仓库名称", 120), organizationId: form.organizationId,
      address: catalogText(form.address, "地址", 255, true) || null,
      description: catalogText(form.description, "说明", 500, true) || null
    };
    if (item) {
      await auth.requests.write("put", path + "/" + item.id, { ...data, version: item.version });
      ElMessage.success("仓库已保存");
      mode.value = "";
      await load();
      return;
    }
    const code = catalogCode(form.code);
    const owner = organizations.value.find(org => org.id === data.organizationId);
    if (!owner) throw new AuthError("请重新选择有效的所属组织。");
    const label = { name: data.name, code, organization: owner.name + " · " + owner.code };
    try {
      const saved = await auth.requests.write("post", path, { ...data, code });
      if (!object(saved) || !validId(saved.id)) throw malformed();
      if (lifetime.signal.aborted || !auth.context?.canCreateWarehouse) return;
      receipt.value = { ...label, id: saved.id };
      refreshAfterCreate.value = true;
    } catch (cause) {
      if (cause instanceof AuthError && cause.stage !== "unknown") throw cause;
      if (lifetime.signal.aborted || !auth.canAccess || !auth.context?.canCreateWarehouse) return;
      // 回执丢失不能证明写入失败，也不自动重复创建。将本次提交的资料留给经办人核对。
      receipt.value = { ...label, guidance: cause instanceof AuthError ? support(cause.reference, cause.code) : undefined };
    }
    showReceipt.value = true;
  });
}
function toggle(item: Warehouse) {
  const action = item.enabled ? "停用" : "启用";
  void run(async () => {
    await auth.requests.write("put", path + "/" + item.id + "/status", { version: item.version, enabled: !item.enabled });
    ElMessage.success("仓库已" + action);
    await load();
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
      <el-button v-if="receipt.id" link type="primary" :disabled="busy" @click="open({ id: receipt.id }, true)">查看仓库详情</el-button>
      <p v-else>请按完整编码核对名称和所属组织，避免重复创建。同编码档案存在不能单独证明本次提交成功。</p>
      <p v-if="receipt.guidance">{{ receipt.guidance }}</p>
    </el-alert>
    <CatalogSearch subject="仓库" :loading="loading" @search="search" />
    <p v-if="readonlyHint" class="readonly-hint">{{ readonlyHint }}</p>
    <el-table :data="rows" row-key="id" :empty-text="emptyText">
      <el-table-column prop="code" label="仓库编码" min-width="140" />
      <el-table-column prop="name" label="仓库名称" min-width="160" />
      <el-table-column prop="organizationName" label="所属组织" min-width="145" />
      <el-table-column prop="address" label="地址" min-width="160" show-overflow-tooltip />
      <el-table-column label="状态" width="80"><template #default="{ row }">
        <el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? "启用" : "停用" }}</el-tag>
      </template></el-table-column>
      <el-table-column label="操作" width="190"><template #default="{ row }">
        <el-button link type="primary" :disabled="busy" @click="open(row, true)">详情</el-button>
        <span v-if="!row.canEdit && !row.canToggle" class="readonly">只读</span>
        <el-button v-if="row.canEdit && auth.has('warehouse:update')" link type="primary" :disabled="busy" @click="open(row)">编辑</el-button>
        <el-button v-if="row.canToggle && auth.has('warehouse:status')" link :disabled="busy" @click="toggle(row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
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
        <el-button v-if="receipt.id" :loading="busy" type="primary" @click="open({ id: receipt.id }, true)">查看仓库详情</el-button>
      </div>
    </template>
    <dl v-else-if="current && mode === '仓库详情'" class="admin-details">
      <dt>仓库编码</dt><dd>{{ current.code }}</dd><dt>仓库名称</dt><dd>{{ current.name }}</dd>
      <dt>所属组织</dt><dd>{{ current.organizationName }}</dd><dt>状态</dt><dd>{{ current.enabled ? "启用" : "停用" }}</dd>
      <dt>地址</dt><dd>{{ current.address || "—" }}</dd><dt>说明</dt><dd>{{ current.description || "—" }}</dd>
    </dl>
    <el-form v-else-if="mode" label-position="top" :disabled="busy" @submit.prevent="save">
      <p class="form-hint">仓库编码创建后不可修改。变更所属组织不会改变仓库授权。</p>
      <el-form-item label="仓库编码" for="warehouse-code" required>
        <el-input id="warehouse-code" v-model="form.code" :disabled="!!current" required
          placeholder="以字母或数字开头，可含点、短横线、下划线" />
      </el-form-item>
      <el-form-item label="仓库名称" for="warehouse-name" required>
        <el-input id="warehouse-name" v-model="form.name" required />
      </el-form-item>
      <el-alert v-if="inactiveOwner" title="原组织已失效。启用仓库前请改选有效组织。" type="warning" :closable="false" />
      <el-alert v-else-if="!organizations.length" title="暂无有效组织，请联系组织管理员先创建或启用组织。" type="warning" :closable="false" />
      <el-form-item label="所属组织" for="warehouse-organization" required>
        <el-select id="warehouse-organization" v-model="form.organizationId" filterable placeholder="按组织名称或编码搜索">
          <el-option v-if="current && inactiveOwner" :value="current.organizationId" :label="current.organizationName + '（已失效）'" disabled />
          <el-option v-for="org in organizations" :key="org.id" :value="org.id" :label="org.name + ' · ' + org.code" />
        </el-select>
      </el-form-item>
      <el-form-item label="地址" for="warehouse-address"><el-input id="warehouse-address" v-model="form.address" /></el-form-item>
      <el-form-item label="说明" for="warehouse-description">
        <el-input id="warehouse-description" v-model="form.description" type="textarea" :rows="3" />
      </el-form-item>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button @click="close">取消</el-button>
        <el-button native-type="submit" type="primary" :disabled="!form.organizationId" :loading="busy">保存</el-button>
      </div>
    </el-form>
  </el-dialog>
</template>

<style scoped>
.el-alert--info { --el-color-info: var(--el-text-color-primary); white-space: pre-line; }
.readonly, .readonly-hint, .receipt-hint { color: var(--el-text-color-regular); font-size: 13px; }
.readonly { margin-left: 12px; }
.readonly-hint { margin: 0 0 12px; }
.receipt-hint { line-height: 1.6; margin: 16px 0 0; }
</style>
