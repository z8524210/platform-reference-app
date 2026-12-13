<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef } from "vue";
import { ElMessage, ElOption, ElSelect } from "element-plus";
import { organizationTree, parentChoices, type OrganizationNode } from "../../api/catalog";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import { feedback, useOperation } from "./useAdministration";

const auth = useAuthStore();
const managed = computed(() => auth.has("organization:manage"));
const path = "/admin/organizations";
const roots = shallowRef<OrganizationNode[]>([]);
const loading = ref(false);
const error = ref("");
const { busy, run, error: operationError } = useOperation();
const mode = ref<"" | "新增组织" | "编辑组织" | "移动组织">("");
const current = shallowRef<OrganizationNode>();
const form = reactive({ parentId: "", code: "", name: "", description: "", sortOrder: "0" });
const parents = computed(() => parentChoices(roots.value, current.value?.id).filter(node => node.effective));
const unchanged = computed(() => mode.value === "移动组织" && (form.parentId || null) === current.value?.parentId);

let pending: AbortController | undefined;
async function load() {
  pending?.abort();
  const controller = new AbortController();
  pending = controller;
  loading.value = true;
  roots.value = [];
  error.value = "";
  try {
    const value = await auth.requests.read(path, controller.signal);
    if (!controller.signal.aborted) roots.value = organizationTree(value);
  } catch (cause) {
    if (!controller.signal.aborted) error.value = feedback(cause);
  } finally {
    if (pending === controller) loading.value = false;
  }
}
onMounted(load);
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
  mode.value = action;
}

function save() {
  if (unchanged.value) return;
  void run(async () => {
    const target = current.value;
    const parentId = form.parentId || null;
    const data = { name: form.name.trim(), description: form.description.trim() || null, sortOrder: Number(form.sortOrder) };
    if (!target) await auth.requests.write("post", path, { ...data, code: form.code.trim(), parentId });
    else if (mode.value === "移动组织") await auth.requests.write("put", path + "/" + target.id + "/move", { version: target.version, parentId });
    else await auth.requests.write("put", path + "/" + target.id, { ...data, version: target.version });
    ElMessage.success(mode.value === "移动组织" ? "组织已移动" : "组织已保存");
    mode.value = "";
    await load();
  });
}
function toggle(node: OrganizationNode) {
  const action = node.enabled ? "停用" : "启用";
  void run(async () => {
    await auth.requests.write("put", path + "/" + node.id + "/status", { version: node.version, enabled: !node.enabled });
    ElMessage.success("组织已" + action);
    await load();
  }, `确认${action}组织「${node.name}（${node.code}）」？` + (node.enabled ? "请先处理启用中的下级组织和关联仓库。" : ""));
}
</script>

<template>
  <AdminList title="组织管理" :loading="loading" :error="error" @load="load">
    <template #action>
      <el-button v-if="managed" type="primary" :disabled="busy || loading || !!error" @click="open('新增组织')">新增组织</el-button>
    </template>
    <el-table :data="roots" row-key="id" default-expand-all :empty-text="loading ? '读取中…' : '暂无组织'">
      <el-table-column prop="name" label="组织名称" min-width="210" />
      <el-table-column prop="code" label="组织编码" min-width="145" />
      <el-table-column prop="sortOrder" label="排序" width="90" />
      <el-table-column prop="description" label="说明" min-width="135" show-overflow-tooltip />
      <el-table-column label="状态" width="116"><template #default="{ row }">
        <el-tag :type="row.effective ? 'success' : 'info'">{{ !row.enabled ? "停用" : row.effective ? "启用" : "上级已停用" }}</el-tag>
      </template></el-table-column>
      <el-table-column v-if="managed" label="操作" width="250"><template #default="{ row }">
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
      <p v-if="mode === '移动组织'" class="form-hint">将「{{ form.name }}（{{ form.code }}）」及其下级移至新的上级组织。仓库授权保持不变。</p>
      <el-form-item v-if="mode !== '编辑组织'" label="上级组织" for="organization-parent">
        <el-select id="organization-parent" v-model="form.parentId" filterable placeholder="顶级组织">
          <el-option value="" label="顶级组织" />
          <el-option v-for="node in parents" :key="node.id" :value="node.id" :label="node.name + ' · ' + node.code" />
        </el-select>
      </el-form-item>
      <template v-if="mode !== '移动组织'">
        <el-form-item label="组织编码（创建后不可修改）" for="organization-code" required>
          <el-input id="organization-code" v-model="form.code" :disabled="!!current" maxlength="80" required
            placeholder="以字母或数字开头，可含点、短横线、下划线" />
        </el-form-item>
        <el-form-item label="组织名称" for="organization-name" required>
          <el-input id="organization-name" v-model="form.name" maxlength="120" required />
        </el-form-item>
        <el-form-item label="排序（同级数字小的在前）" for="organization-order" required>
          <el-input id="organization-order" v-model="form.sortOrder" type="number" min="-2147483648" max="2147483647" step="1" required />
        </el-form-item>
        <el-form-item label="说明" for="organization-description">
          <el-input id="organization-description" v-model="form.description" type="textarea" maxlength="500" :rows="3" />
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
