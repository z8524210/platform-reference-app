<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, shallowRef } from "vue";
import { ElMessage, ElOption, ElSelect } from "element-plus";
import { items } from "../../api/administration";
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
const inactiveOwner = computed(() => current.value && !organizations.value.some(org => org.id === current.value?.organizationId));

function reload(page: number) {
  // 其他管理员可能刚调整了此人的全仓范围。刷新数据时同步更新新增入口。
  void auth.refreshContext();
  void load(page);
}
function open(row?: Warehouse, detail = false) {
  void run(async () => {
    const item = row ? warehouse(await auth.requests.read(path + "/" + row.id, lifetime.signal)) : undefined;
    if (!detail) {
      // 仅取仓库业务允许选择的组织。普通查看不加载组织目录。
      const query = item ? "?warehouseId=" + item.id : "";
      organizations.value = items(await auth.requests.read(path + "/organizations" + query, lifetime.signal), choice);
    }
    if (lifetime.signal.aborted) return;
    current.value = item;
    form.code = item?.code ?? "";
    form.name = item?.name ?? "";
    form.organizationId = item?.organizationId ?? "";
    form.address = item?.address ?? "";
    form.description = item?.description ?? "";
    mode.value = !item ? "新增仓库" : detail ? "仓库详情" : "编辑仓库";
  });
}
function save() {
  if (!form.organizationId) return;
  void run(async () => {
    const item = current.value;
    const data = {
      name: form.name.trim(), organizationId: form.organizationId,
      address: form.address.trim() || null, description: form.description.trim() || null
    };
    if (item) await auth.requests.write("put", path + "/" + item.id, { ...data, version: item.version });
    else await auth.requests.write("post", path, { ...data, code: form.code.trim() });
    ElMessage.success("仓库已保存");
    mode.value = "";
    await load(item ? number.value : 1);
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
      <el-button v-if="auth.context?.canCreateWarehouse" type="primary" :disabled="busy" @click="open()">新增仓库</el-button>
    </template>
    <CatalogSearch subject="仓库" :loading="loading" @search="load(1, $event)" />
    <el-table :data="rows" row-key="id" :empty-text="loading ? '读取中…' : '当前授权范围内暂无符合条件的仓库'">
      <el-table-column prop="code" label="仓库编码" min-width="140" />
      <el-table-column prop="name" label="仓库名称" min-width="160" />
      <el-table-column prop="organizationName" label="所属组织" min-width="145" />
      <el-table-column prop="address" label="地址" min-width="160" show-overflow-tooltip />
      <el-table-column label="状态" width="80"><template #default="{ row }">
        <el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? "启用" : "停用" }}</el-tag>
      </template></el-table-column>
      <el-table-column label="操作" width="160"><template #default="{ row }">
        <el-button link type="primary" :disabled="busy" @click="open(row, true)">详情</el-button>
        <el-button v-if="auth.has('warehouse:update')" link type="primary" :disabled="busy" @click="open(row)">编辑</el-button>
        <el-button v-if="auth.has('warehouse:status')" link :disabled="busy" @click="toggle(row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
      </template></el-table-column>
    </el-table>
  </AdminList>

  <el-dialog :model-value="!!mode" :title="mode" width="520px" class="admin-dialog" destroy-on-close
    :close-on-click-modal="false" :before-close="() => { if (!busy) mode = ''; }">
    <dl v-if="current && mode === '仓库详情'" class="admin-details">
      <dt>仓库编码</dt><dd>{{ current.code }}</dd><dt>仓库名称</dt><dd>{{ current.name }}</dd>
      <dt>所属组织</dt><dd>{{ current.organizationName }}</dd><dt>状态</dt><dd>{{ current.enabled ? "启用" : "停用" }}</dd>
      <dt>地址</dt><dd>{{ current.address || "—" }}</dd><dt>说明</dt><dd>{{ current.description || "—" }}</dd>
    </dl>
    <el-form v-else-if="mode" label-position="top" :disabled="busy" @submit.prevent="save">
      <p class="form-hint">仓库编码创建后不可修改。变更所属组织不会改变仓库授权。</p>
      <el-form-item label="仓库编码" for="warehouse-code" required>
        <el-input id="warehouse-code" v-model="form.code" :disabled="!!current" maxlength="80" required
          placeholder="以字母或数字开头，可含点、短横线、下划线" />
      </el-form-item>
      <el-form-item label="仓库名称" for="warehouse-name" required>
        <el-input id="warehouse-name" v-model="form.name" maxlength="120" required />
      </el-form-item>
      <el-alert v-if="inactiveOwner" title="原组织已失效。启用仓库前请改选有效组织。" type="warning" :closable="false" />
      <el-alert v-else-if="!organizations.length" title="暂无有效组织，请联系组织管理员先创建或启用组织。" type="warning" :closable="false" />
      <el-form-item label="所属组织" for="warehouse-organization" required>
        <el-select id="warehouse-organization" v-model="form.organizationId" filterable placeholder="按组织名称或编码搜索">
          <el-option v-if="current && inactiveOwner" :value="current.organizationId" :label="current.organizationName + '（已失效）'" disabled />
          <el-option v-for="org in organizations" :key="org.id" :value="org.id" :label="org.name + ' · ' + org.code" />
        </el-select>
      </el-form-item>
      <el-form-item label="地址" for="warehouse-address"><el-input id="warehouse-address" v-model="form.address" maxlength="255" /></el-form-item>
      <el-form-item label="说明" for="warehouse-description">
        <el-input id="warehouse-description" v-model="form.description" type="textarea" maxlength="500" :rows="3" />
      </el-form-item>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button @click="mode = ''">取消</el-button>
        <el-button native-type="submit" type="primary" :disabled="!form.organizationId" :loading="busy">保存</el-button>
      </div>
    </el-form>
  </el-dialog>
</template>
