<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, shallowRef, watch } from "vue";
import { useElementSize } from "@vueuse/core";
import { ElMessage } from "element-plus";
import { AuthError } from "../../api/feedback";
import { catalogCode, catalogText, strip } from "../../api/input";
import { product, type Product } from "../../api/catalog";
import { useAuthStore } from "../../store/modules/auth";
import FormField from "../FormField.vue";
import { useFieldErrors } from "../useFieldErrors";
import AdminList from "./AdminList.vue";
import CreationNotice from "./CatalogReceipt.vue";
import CatalogSearch from "./CatalogSearch.vue";
import { codeHint, creationReceipt, sameRecord, type CatalogReceipt } from "./catalogForm";
import { usePage, useOperation } from "./useAdministration";

const auth = useAuthStore();
const receipt = shallowRef<CatalogReceipt>();
const path = "/admin/products";
const panel = ref<HTMLElement>();
const filters = ref<InstanceType<typeof CatalogSearch>>();
const filtered = ref(false);
const { width } = useElementSize(panel);
const narrow = computed(() => width.value < 835);
const readable = computed(() => auth.canAccess && auth.has("product:read"));
const { rows, total, number, size, loading, error, load, reset } = usePage(path, product);
const { busy, run, runFor, error: operationError } = useOperation(() => readable.value, undefined, true);
const { errors, validate, clearErrors, setError, clearField } = useFieldErrors();
const lifetime = new AbortController();
onBeforeUnmount(() => lifetime.abort());

const mode = ref<"" | "新增商品" | "商品详情" | "编辑商品">("");
const current = shallowRef<Product>();
const stale = ref(false);
const form = reactive({ code: "", name: "", unit: "", description: "" });

const emptyText = computed(() => {
  if (loading.value) return "读取中…";
  if (error.value) return "尚未取得商品列表，请刷新后重试。";
  if (total.value > 0) return "本页暂无商品，请返回上一页。";
  return filtered.value ? "未找到符合条件的商品，请调整筛选条件或点击「重置」。" : "暂无商品";
});
function search(criteria: Record<string, string>) {
  filtered.value = Object.keys(criteria).length > 0;
  void load(1, criteria);
}

function clearForm() {
  mode.value = "";
  current.value = undefined;
  stale.value = false;
  operationError.value = "";
  clearErrors();
}
watch([() => auth.account?.userId, readable], () => {
  reset();
  receipt.value = undefined;
  clearForm();
}, { flush: "sync" });
watch(() => auth.has("product:create"), allowed => {
  if (!allowed) {
    receipt.value = undefined;
    if (mode.value === "新增商品") clearForm();
  }
}, { flush: "sync" });
watch(() => auth.has("product:update"), allowed => {
  if (!allowed && mode.value === "编辑商品") clearForm();
}, { flush: "sync" });

function open(row?: Pick<Product, "id" | "code">, detail = false) {
  void run(async () => {
    if (!detail && !auth.has(row ? "product:update" : "product:create")) return;
    const item = row ? product(await auth.requests.read(path + "/" + row.id, lifetime.signal)) : undefined;
    if (lifetime.signal.aborted || !readable.value) return;
    if (row && !sameRecord(row, item)) throw new AuthError("未读取到对应商品，请刷新后核对。");
    if (row && !detail && !auth.has("product:update")) throw new AuthError("商品编辑权限已变化，请刷新后核对。");
    clearForm();
    if (detail && item && receipt.value?.id === item.id && receipt.value.code === item.code) receipt.value = undefined;
    current.value = item;
    form.code = item?.code ?? "";
    form.name = item?.name ?? "";
    form.unit = item?.unit ?? "";
    form.description = item?.description ?? "";
    mode.value = !item ? "新增商品" : detail ? "商品详情" : "编辑商品";
  });
}
function save() {
  const item = current.value;
  if (busy.value || stale.value || !mode.value || mode.value === "商品详情" ||
      !auth.has(item ? "product:update" : "product:create")) return;
  operationError.value = "";
  if (!validate({
    "product-name": () => catalogText(form.name, "商品名称", 120),
    "product-code": () => !item && catalogCode(form.code),
    "product-unit": () => !item && catalogText(form.unit, "基本计量单位", 32),
    "product-description": () => catalogText(form.description, "说明", 500, true)
  })) return;
  void runFor(() => auth.has(item ? "product:update" : "product:create"), async scope => {
    const data = { name: strip(form.name), description: strip(form.description) || null };
    try {
      if (item) {
        await auth.requests.write("put", path + "/" + item.id, { ...data, version: item.version }, scope);
        ElMessage.success("商品已保存");
      } else {
        const code = strip(form.code);
        const saved = await creationReceipt({ name: data.name, code },
          auth.requests.write("post", path, { ...data, code, unit: strip(form.unit) }, scope));
        if (!scope.current() || !mode.value) return;
        receipt.value = saved;
        if (!saved.id) return clearForm();
      }
    } catch (cause) {
      if (!scope.current()) return;
      if (cause instanceof AuthError && cause.stage === "rejected" && cause.code === "REFERENCE_POLICY_CONFLICT") {
        if (!item) return setError("product-code", cause.message);
        stale.value = true;
      }
      if (cause instanceof AuthError && cause.stage === "unknown") clearForm();
      throw cause;
    }
    clearForm();
    if (!lifetime.signal.aborted && readable.value) await load(number.value, undefined, true);
  });
}
function toggle(item: Product) {
  const action = item.enabled ? "停用" : "启用";
  void runFor(() => auth.has("product:status"), async scope => {
    if (!auth.has("product:status")) throw new AuthError("商品启停权限已变化，请刷新后核对。");
    await auth.requests.write("put", path + "/" + item.id + "/status", { version: item.version, enabled: !item.enabled }, scope);
    ElMessage.success("商品已" + action);
    if (!lifetime.signal.aborted && readable.value) await load(number.value, undefined, true);
  }, `确认${action}商品「${item.name}（${item.code}）」？`);
}
</script>

<template>
  <AdminList title="商品管理" v-bind="{ loading, error, number, size, total }" @load="load">
    <template #action>
      <el-button v-if="auth.has('product:create')" type="primary" :disabled="busy" @click="open()">新增商品</el-button>
    </template>
    <CreationNotice v-if="receipt && auth.has('product:create')" :receipt="receipt" subject="商品" :busy="busy || loading"
      @locate="open($event, true)" @again="open()" @review="filters?.reviewCode($event)" @close="receipt = undefined" />
    <el-alert v-if="operationError && !mode" type="error" :title="operationError" @close="operationError = ''" />
    <CatalogSearch ref="filters" subject="商品" :loading="loading" @search="search" />
    <div ref="panel">
      <el-table :data="rows" row-key="id" :empty-text="emptyText">
        <el-table-column v-if="narrow" label="商品" min-width="120">
          <template #default="{ row }">
            <strong>{{ row.name }}</strong>
            <span class="compact-line">{{ row.code }}</span>
            <span class="compact-line">{{ row.unit }} · {{ row.enabled ? "启用" : "停用" }}</span>
          </template>
        </el-table-column>
        <template v-else>
          <el-table-column prop="code" label="商品编码" min-width="150" />
          <el-table-column prop="name" label="商品名称" min-width="180" />
          <el-table-column prop="unit" label="基本计量单位" min-width="115" />
          <el-table-column prop="description" label="说明" min-width="150" show-overflow-tooltip />
          <el-table-column label="状态" width="80"><template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? "启用" : "停用" }}</el-tag>
          </template></el-table-column>
        </template>
        <el-table-column label="操作" :width="narrow ? 140 : 160" class-name="product-actions"><template #default="{ row }">
          <el-button link type="primary" :disabled="busy" @click="open(row, true)">详情</el-button>
          <el-button v-if="auth.has('product:update')" link type="primary" :disabled="busy" @click="open(row)">编辑</el-button>
          <el-button v-if="auth.has('product:status')" link :type="row.enabled ? 'danger' : 'primary'" :disabled="busy" @click="toggle(row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
        </template></el-table-column>
      </el-table>
    </div>
  </AdminList>

  <el-dialog :model-value="!!mode" :title="mode" width="510px" class="admin-dialog" destroy-on-close
    :close-on-click-modal="false" :before-close="() => { if (!busy) clearForm(); }">
    <template v-if="current && mode === '商品详情'">
      <dl class="admin-details">
        <dt>商品名称</dt><dd>{{ current.name }}</dd><dt>商品编码</dt><dd>{{ current.code }}</dd>
        <dt>基本计量单位</dt><dd>{{ current.unit }}</dd><dt>状态</dt><dd>{{ current.enabled ? "启用" : "停用" }}</dd>
        <dt>说明</dt><dd>{{ current.description || "—" }}</dd>
      </dl>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button :disabled="busy" @click="clearForm">关闭</el-button>
        <el-button v-if="auth.has('product:update')" type="primary" :loading="busy" @click="open(current)">编辑商品</el-button>
      </div>
    </template>
    <el-form v-else-if="mode" label-position="top" novalidate :disabled="busy" @input="clearField" @submit.prevent="save">
      <FormField id="product-name" label="商品名称" required :error="errors['product-name']" v-slot="control">
        <el-input v-bind="control" v-model="form.name" placeholder="最多 120 个字符" />
      </FormField>
      <FormField id="product-code" label="商品编码" required :error="errors['product-code']"
        :hint="current ? '创建后不可修改。' : codeHint" v-slot="control">
        <el-input v-bind="control" v-model="form.code" :disabled="!!current" autocapitalize="none" spellcheck="false" />
      </FormField>
      <FormField id="product-unit" label="基本计量单位" required :error="errors['product-unit']"
        :hint="current ? '如有误，请停用后用新编码重新创建。' : '创建后不可修改。'" v-slot="control">
        <el-input v-bind="control" v-model="form.unit" :disabled="!!current" placeholder="例如 件、箱、台，最多 32 个字符" />
      </FormField>
      <FormField id="product-description" label="说明" :error="errors['product-description']" v-slot="control">
        <el-input v-bind="control" v-model="form.description" type="textarea" :rows="3" placeholder="最多 500 个字符" />
      </FormField>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button @click="clearForm">取消</el-button>
        <el-button v-if="stale" type="primary" :loading="busy" @click="open(current)">放弃修改并重新读取</el-button>
        <el-button v-else native-type="submit" type="primary" :loading="busy">保存</el-button>
      </div>
    </el-form>
  </el-dialog>
</template>

<style scoped>
.compact-line { display: block; color: var(--el-text-color-regular); font-size: 13px; }
.el-table :deep(.product-actions .cell) { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; }
.el-table :deep(.product-actions .el-button) { margin: 0; }
.admin-details dd { white-space: pre-wrap; }
</style>
