<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from "vue";
import { ElMessage } from "element-plus";
import { useMediaQuery } from "@vueuse/core";
import { organizationOptions, organizationTree, parentChoices, type OrganizationNode } from "../../api/catalog";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import OrganizationSelect from "./OrganizationSelect.vue";
import { AuthError } from "../../api/auth";
import { catalogCode, catalogText } from "../../api/input";
import { feedback, useOperation, useCreation } from "./useAdministration";

const auth = useAuthStore();
const receipt = useCreation("organization:manage");
const managed = computed(() => auth.has("organization:manage"));
const path = "/admin/organizations";
const narrow = useMediaQuery("(max-width: 760px)");
const roots = shallowRef<OrganizationNode[]>([]);
const loading = ref(false);
const error = ref("");
const { busy, run, error: operationError } = useOperation();
const mode = ref<"" | "新增组织" | "编辑组织" | "移动组织">("");
const current = shallowRef<OrganizationNode>();
const form = reactive({ parentId: "", code: "", name: "", description: "", sortOrder: "0" });
const parents = computed(() => organizationOptions(
  parentChoices(roots.value, current.value?.id).filter(node => node.effective)
));
const unchanged = computed(() => mode.value === "移动组织" && (form.parentId || null) === current.value?.parentId);

let pending: AbortController | undefined;
watch(managed, allowed => { if (!allowed) mode.value = ""; });
watch([() => auth.account?.userId, () => auth.has("organization:read")], () => {
  pending?.abort();
  roots.value = [];
  current.value = undefined;
  mode.value = "";
}, { flush: "sync" });
async function load(afterSave = false) {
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
    if (!controller.signal.aborted) error.value = feedback(cause);
  } finally {
    if (pending === controller) loading.value = false;
  }
}
onMounted(() => { void load(); });
onBeforeUnmount(() => pending?.abort());

function open(action: "新增组织" | "编辑组织" | "移动组织", row?: OrganizationNode) {
  const target = action === "新增组织" ? undefined : row;
  current.value = target;
  form.parentId = (action === "新增组织" ? row?.id : row?.parentId) ?? "";
  form.name = target?.name ?? "";
  form.code = target?.code ?? "";
  form.description = target?.description ?? "";
  form.sortOrder = String(target?.sortOrder ?? 0);
  operationError.value = "";
  receipt.value = "";
  mode.value = action;
}

function save() {
  if (unchanged.value || !managed.value || !mode.value) return;
  void run(async () => {
    const target = current.value;
    const parentId = form.parentId || null;
    if (target && mode.value === "移动组织") {
      await auth.requests.write("put", path + "/" + target.id + "/move", { version: target.version, parentId });
      ElMessage.success("组织已移动");
    } else {
      const data = {
        name: catalogText(form.name, "组织名称", 120),
        description: catalogText(form.description, "说明", 500, true) || null,
        sortOrder: Number(form.sortOrder)
      };
      if (!Number.isInteger(data.sortOrder) || data.sortOrder < -2147483648 || data.sortOrder > 2147483647) {
        throw new AuthError("组织排序须为 -2147483648 至 2147483647 之间的整数。");
      }
      if (target) {
        await auth.requests.write("put", path + "/" + target.id, { ...data, version: target.version });
        ElMessage.success("组织已保存");
      } else {
        const code = catalogCode(form.code);
        const saved = await auth.requests.write("post", path, { ...data, code, parentId });
        if (saved && typeof saved === "object" && "id" in saved && managed.value) {
          receipt.value = `组织已创建 · ${code}（ID ${saved.id}）。`;
        }
      }
    }
    mode.value = "";
    await load(true);
  });
}
function toggle(node: OrganizationNode) {
  const action = node.enabled ? "停用" : "启用";
  void run(async () => {
    await auth.requests.write("put", path + "/" + node.id + "/status", { version: node.version, enabled: !node.enabled });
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
    <el-alert v-if="receipt && managed" type="success" :title="receipt" @close="receipt = ''" />
    <el-table :data="roots" row-key="id" default-expand-all :indent="narrow ? 12 : 16" :empty-text="loading ? '读取中…' : error ? '尚未取得组织树' : '暂无组织'">
      <el-table-column prop="name" label="组织名称" :min-width="narrow ? 130 : 210">
        <template #default="{ row }">
          <span>{{ row.name }}</span>
          <template v-if="narrow">
            <span class="compact-line">{{ row.code }}</span>
            <span class="compact-line">{{ !row.enabled ? "停用" : row.effective ? "启用" : "上级已停用" }} · 排序 {{ row.sortOrder }}</span>
            <span v-if="row.description" class="compact-line">{{ row.description }}</span>
          </template>
        </template>
      </el-table-column>
      <el-table-column v-if="!narrow" prop="code" label="组织编码" min-width="145" />
      <el-table-column v-if="!narrow" prop="sortOrder" label="排序" width="90" />
      <el-table-column v-if="!narrow" prop="description" label="说明" min-width="135" show-overflow-tooltip />
      <el-table-column v-if="!narrow" label="状态" width="116"><template #default="{ row }">
        <el-tag :type="row.effective ? 'success' : 'info'">{{ !row.enabled ? "停用" : row.effective ? "启用" : "上级已停用" }}</el-tag>
      </template></el-table-column>
      <el-table-column v-if="managed" label="操作" :width="narrow ? 132 : 250" class-name="org-actions"><template #default="{ row }">
        <el-button link type="primary" :disabled="busy || !row.effective" @click="open('新增组织', row)">新增下级</el-button>
        <el-button link type="primary" :disabled="busy" @click="open('编辑组织', row)">编辑</el-button>
        <el-button link type="primary" :disabled="busy" @click="open('移动组织', row)">移动</el-button>
        <el-button link :disabled="busy" @click="toggle(row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
      </template></el-table-column>
    </el-table>
  </AdminList>

  <el-dialog :model-value="!!mode" :title="mode" width="500px" class="admin-dialog" destroy-on-close
    :close-on-click-modal="false" :before-close="() => { if (!busy) mode = ''; }">
    <el-form v-if="mode" label-position="top" :disabled="busy" @submit.prevent="save">
      <div v-if="mode === '移动组织'" class="form-hint">
        <strong>{{ form.name }}</strong><span class="field-note">{{ form.code }}</span>
        <p>下级组织将一并移动，仓库授权不变。</p>
      </div>
      <el-form-item v-if="mode !== '编辑组织'" :label="mode === '移动组织' ? '新上级组织' : '上级组织'" for="organization-parent">
        <OrganizationSelect id="organization-parent" v-model="form.parentId" :options="parents" allow-top />
      </el-form-item>
      <template v-if="mode !== '移动组织'">
        <el-form-item label="组织编码" for="organization-code" required>
          <template #label>组织编码<small class="field-note">创建后不可修改</small></template>
          <el-input id="organization-code" v-model="form.code" :disabled="!!current" required
            placeholder="以英文字母或数字开头，可含 . - _" />
        </el-form-item>
        <el-form-item label="组织名称" for="organization-name" required>
          <el-input id="organization-name" v-model="form.name" placeholder="请输入组织名称" required />
        </el-form-item>
        <el-form-item label="排序" for="organization-order" required>
          <template #label>排序<small class="field-note">同级组织按数字从小到大排列</small></template>
          <el-input id="organization-order" v-model="form.sortOrder" type="number" min="-2147483648" max="2147483647" step="1" required />
        </el-form-item>
        <el-form-item label="说明" for="organization-description">
          <el-input id="organization-description" v-model="form.description" type="textarea" :rows="3" />
        </el-form-item>
      </template>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button @click="mode = ''">取消</el-button>
        <el-button native-type="submit" type="primary" :disabled="unchanged" :loading="busy">{{ mode === "移动组织" ? "确认移动" : "保存" }}</el-button>
      </div>
    </el-form>
  </el-dialog>
</template>

<style scoped>
.form-hint { overflow-wrap: anywhere; }
.form-hint strong { font-size: 15px; color: var(--el-text-color-primary); }
.form-hint p { margin-top: 4px; }
.field-note, .compact-line { font-size: 13px; font-weight: 400; color: var(--el-text-color-regular); }
.field-note { margin-left: 8px; }
.compact-line { display: block; }
@media (max-width: 760px) {
  :deep(.org-actions .cell) { display: flex; flex-wrap: wrap; gap: 4px 10px; }
  :deep(.org-actions .el-button) { margin-left: 0; min-height: 28px; }
}
</style>
