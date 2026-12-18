<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from "vue";
import { ElMessage } from "element-plus";
import { findOrganization, organizationDirectory, organizationOptions, organizationTree, parentChoices, type OrganizationNode } from "../../api/catalog";
import { useAuthStore } from "../../store/modules/auth";
import FormField from "../FormField.vue";
import { useFieldErrors } from "../useFieldErrors";
import AdminList from "./AdminList.vue";
import CreationNotice from "./CatalogReceipt.vue";
import OrganizationBrowser from "./OrganizationBrowser.vue";
import OrganizationSelect from "./OrganizationSelect.vue";
import { AuthError } from "../../api/feedback";
import { catalogCode, catalogText, strip } from "../../api/input";
import { codeHint, creationReceipt, organizationOrder, sameRecord, type CatalogReceipt } from "./catalogForm";
import { feedback, useOperation } from "./useAdministration";

const auth = useAuthStore();
const receipt = shallowRef<CatalogReceipt & { parentId: string | null }>();
const browser = ref<InstanceType<typeof OrganizationBrowser>>();
const readable = computed(() => auth.canAccess && auth.has("organization:read"));
const managed = computed(() => readable.value && auth.has("organization:manage"));
const path = "/admin/organizations";
const roots = shallowRef<OrganizationNode[]>([]);
const loading = ref(true);
const error = ref("");
const { busy, run, error: operationError } = useOperation(() => managed.value, undefined, true);
const { errors, validate, clearErrors, setError, clearField } = useFieldErrors();
const mode = ref<"" | "新增组织" | "编辑组织" | "移动组织">("");
const current = shallowRef<OrganizationNode>();
const stale = ref(false);
const form = reactive({ parentId: "", code: "", name: "", description: "", sortOrder: "0" });
const parents = computed(() => organizationOptions(
  parentChoices(roots.value, current.value?.id).filter(node => node.effective)
));
const unchanged = computed(() => mode.value === "移动组织" && (form.parentId || null) === current.value?.parentId);

let pending: AbortController | undefined;
let disposed = false;
function clearForm() {
  mode.value = "";
  current.value = undefined;
  stale.value = false;
  operationError.value = "";
  clearErrors();
}
watch(managed, allowed => {
  if (!allowed) {
    receipt.value = undefined;
    clearForm();
  }
}, { flush: "sync" });
watch([() => auth.account?.userId, readable], () => {
  pending?.abort();
  pending = undefined;
  roots.value = [];
  receipt.value = undefined;
  error.value = "";
  loading.value = false;
  clearForm();
}, { flush: "sync" });
async function load(afterSave = false) {
  if (disposed || !readable.value) return;
  pending?.abort();
  const controller = new AbortController();
  pending = controller;
  loading.value = true;
  roots.value = [];
  error.value = "";
  try {
    const value = await auth.requests.read(path, controller.signal, afterSave);
    if (!controller.signal.aborted) roots.value = organizationTree(value);
  } catch (cause) {
    if (!controller.signal.aborted) {
      error.value = (afterSave ? "操作已完成，组织树未能刷新，请勿重复提交。" : "") + feedback(cause);
    }
  } finally {
    if (pending === controller) loading.value = false;
  }
}
onMounted(() => { void load(); });
onBeforeUnmount(() => {
  disposed = true;
  pending?.abort();
});

async function reviewCode(code: string) {
  const submitted = receipt.value;
  if (!managed.value || !submitted || submitted.id || submitted.code !== code || loading.value || busy.value) return;
  await load();
  await nextTick();
  if (receipt.value === submitted) browser.value?.reviewCode(code);
}

function open(action: "新增组织" | "编辑组织" | "移动组织", row?: OrganizationNode) {
  if (!managed.value || loading.value || error.value) return;
  clearForm();
  const target = action === "新增组织" ? undefined : row;
  current.value = target;
  form.parentId = (action === "新增组织" ? row?.id : row?.parentId) ?? "";
  form.name = target?.name ?? "";
  form.code = target?.code ?? "";
  form.description = target?.description ?? "";
  form.sortOrder = String(target?.sortOrder ?? 0);
  mode.value = action;
}

function again() {
  const saved = receipt.value;
  if (!saved?.id || busy.value) return;
  const parent = saved.parentId ? organizationDirectory(roots.value).get(saved.parentId)?.node : undefined;
  if (saved.parentId && !parent?.effective) {
    operationError.value = "原上级组织已不可用，请通过「新增组织」重新选择上级。";
    return;
  }
  open("新增组织", parent);
}

function located(node: OrganizationNode) {
  const saved = receipt.value;
  if (saved?.id === node.id && saved.code === node.code) receipt.value = undefined;
}

function recheck() {
  const previous = current.value;
  const action = mode.value;
  if (!action || !stale.value) return;
  void run(async () => {
    await load();
    if (!managed.value || mode.value !== action) return;
    if (error.value) throw new AuthError(error.value);
    if (previous) {
      const next = organizationDirectory(roots.value).get(previous.id)?.node;
      if (!next || !sameRecord(previous, next)) throw new AuthError("未找到原组织，请关闭窗口并核对最新组织树。");
      open(action, next);
      return;
    }
    // 新增尚无服务端版本。刷新上级候选时保留名称和编码等输入，不自动改成顶级。
    stale.value = false;
    if (form.parentId && !findOrganization(parents.value, form.parentId)) {
      setError("organization-parent", "原上级组织已失效，请重新选择。");
    }
  });
}

function save() {
  if (busy.value || stale.value || unchanged.value || !managed.value || !mode.value) return;
  const target = current.value;
  const moving = mode.value === "移动组织";
  operationError.value = "";
  if (!validate({
    "organization-name": () => !moving && catalogText(form.name, "组织名称", 120),
    "organization-code": () => !target && catalogCode(form.code),
    "organization-parent": () => {
      if (mode.value !== "编辑组织" && form.parentId && !findOrganization(parents.value, form.parentId)) {
        throw new AuthError("请选择有效的上级组织或顶级组织。");
      }
    },
    "organization-order": () => !moving && organizationOrder(form.sortOrder),
    "organization-description": () => !moving && catalogText(form.description, "说明", 500, true)
  })) return;
  void run(async scope => {
    const parentId = form.parentId || null;
    try {
      if (target && moving) {
        await auth.requests.write("put", path + "/" + target.id + "/move", { version: target.version, parentId }, scope);
        ElMessage.success("组织已移动");
      } else {
        const data = { name: strip(form.name), description: strip(form.description) || null, sortOrder: Number(form.sortOrder) };
        if (target) {
          await auth.requests.write("put", path + "/" + target.id, { ...data, version: target.version }, scope);
          ElMessage.success("组织已保存");
        } else {
          const code = strip(form.code);
          const saved = await creationReceipt({ name: data.name, code }, auth.requests.write("post", path, { ...data, code, parentId }, scope));
          if (!scope.current() || !mode.value) return;
          receipt.value = { ...saved, parentId };
          if (!saved.id) return clearForm();
        }
      }
    } catch (cause) {
      if (!scope.current()) return;
      if (cause instanceof AuthError && cause.stage === "rejected") {
        if (!target && cause.code === "ORGANIZATION_CODE_CONFLICT") {
          return setError("organization-code", "组织编码已使用，请检查已有组织或更换编码。");
        }
        if (["ORGANIZATION_VERSION_CONFLICT", "ORGANIZATION_NOT_FOUND"].includes(cause.code)) stale.value = true;
        if (["ORGANIZATION_TREE_CONFLICT", "ORGANIZATION_STATE_CONFLICT"].includes(cause.code)) {
          stale.value = true;
          throw new AuthError(cause.message + "。请核对最新组织树，确认上级组织可用且层级关系有效。");
        }
      } else if (cause instanceof AuthError && cause.stage === "unknown") clearForm();
      throw cause;
    }
    clearForm();
    await load(true);
  });
}
function toggle(node: OrganizationNode) {
  const action = node.enabled ? "停用" : "启用";
  void run(async scope => {
    try {
      await auth.requests.write("put", path + "/" + node.id + "/status", { version: node.version, enabled: !node.enabled }, scope);
    } catch (cause) {
      if (!scope.current()) return;
      if (cause instanceof AuthError && cause.stage === "rejected" && cause.code === "ORGANIZATION_STATE_CONFLICT") {
        throw new AuthError(node.enabled ? "暂不能停用，请核对启用的下级组织、任职及关联仓库。" : "暂不能启用，请先核对上级组织是否已启用。");
      }
      throw cause;
    }
    ElMessage.success("组织已" + action);
    await load(true);
  }, `确认${action}组织「${node.name}（${node.code}）」？` + (node.enabled ? "请先处理启用中的下级组织和关联仓库。" : ""));
}
</script>

<template>
  <AdminList title="组织管理" :loading="loading" :error="error" @load="load()">
    <template #action>
      <el-button v-if="managed" type="primary" :disabled="busy || loading || !!error" @click="open('新增组织')">新增组织</el-button>
    </template>
    <CreationNotice v-if="receipt && managed" :receipt="receipt" subject="组织" :busy="busy || loading || (!!receipt.id && !!error)"
      @locate="browser?.locateCreated($event.id, $event.code)" @again="again" @review="reviewCode" @close="receipt = undefined" />
    <el-alert v-if="operationError && !mode" type="error" :title="operationError" @close="operationError = ''" />
    <OrganizationBrowser v-if="readable" ref="browser" :key="auth.account?.userId" v-bind="{ roots, managed, busy, loading, error }"
      @open="open" @toggle="toggle" @located="located" />
  </AdminList>

  <el-dialog :model-value="!!mode" :title="mode" width="500px" class="admin-dialog" destroy-on-close
    :close-on-click-modal="false" :before-close="() => { if (!busy) clearForm(); }">
    <el-form v-if="mode" label-position="top" novalidate :disabled="busy" @input="clearField" @submit.prevent="save">
      <div v-if="mode === '移动组织'" class="form-hint">
        <strong>{{ form.name }}</strong><span class="field-note">{{ form.code }}</span>
        <p>下级组织将一并移动，仓库授权不变。</p>
      </div>
      <template v-if="mode !== '移动组织'">
        <FormField id="organization-name" label="组织名称" required :error="errors['organization-name']" v-slot="control">
          <el-input v-bind="control" v-model="form.name" placeholder="最多 120 个字符" />
        </FormField>
        <FormField id="organization-code" label="组织编码" required :error="errors['organization-code']"
          :hint="current ? '创建后不可修改。' : codeHint" v-slot="control">
          <el-input v-bind="control" v-model="form.code" :disabled="!!current" autocapitalize="none" spellcheck="false" />
        </FormField>
      </template>
      <FormField v-if="mode !== '编辑组织'" id="organization-parent" :label="mode === '移动组织' ? '新上级组织' : '上级组织'"
        :error="errors['organization-parent']" v-slot="control">
        <OrganizationSelect v-bind="control" v-model="form.parentId" :options="parents" allow-top
          @update:model-value="delete errors['organization-parent']" />
      </FormField>
      <template v-if="mode !== '移动组织'">
        <FormField id="organization-order" label="排序" required :error="errors['organization-order']"
          hint="同级组织按数字从小到大排列。" v-slot="control">
          <el-input v-bind="control" v-model="form.sortOrder" type="number" min="-2147483648" max="2147483647" step="1" />
        </FormField>
        <FormField id="organization-description" label="说明" :error="errors['organization-description']" v-slot="control">
          <el-input v-bind="control" v-model="form.description" type="textarea" :rows="2" placeholder="最多 500 个字符" />
        </FormField>
      </template>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button @click="clearForm">取消</el-button>
        <el-button v-if="stale" type="primary" :loading="busy" @click="recheck">{{ current ? "放弃修改并重新读取" : "刷新上级组织" }}</el-button>
        <el-button v-else native-type="submit" type="primary" :disabled="unchanged" :loading="busy">{{ mode === "移动组织" ? "确认移动" : "保存" }}</el-button>
      </div>
    </el-form>
  </el-dialog>
</template>

<style scoped>
.form-hint { overflow-wrap: anywhere; }
.form-hint strong { font-size: 15px; color: var(--el-text-color-primary); }
.form-hint p { margin-top: 4px; }
.field-note { margin-left: 8px; font-size: 13px; font-weight: 400; color: var(--el-text-color-regular); }
</style>
