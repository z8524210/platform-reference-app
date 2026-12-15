<script setup lang="ts">
import { onBeforeUnmount, reactive, ref, shallowRef } from "vue";
import { ElMessage } from "element-plus";
import { catalogCode, catalogText } from "../../api/input";
import { product, type Product } from "../../api/catalog";
import { useAuthStore } from "../../store/modules/auth";
import AdminList from "./AdminList.vue";
import CatalogSearch from "./CatalogSearch.vue";
import { useCreation, usePage, useOperation } from "./useAdministration";

const auth = useAuthStore();
const receipt = useCreation("product:create");
const path = "/admin/products";
const { rows, total, number, size, loading, error, load } = usePage(path, product);
const { busy, run, error: operationError } = useOperation();
const lifetime = new AbortController();
onBeforeUnmount(() => lifetime.abort());

const mode = ref<"" | "新增商品" | "商品详情" | "编辑商品">("");
const current = shallowRef<Product>();
const form = reactive({ code: "", name: "", unit: "", description: "" });

function open(row?: Product, detail = false) {
  void run(async () => {
    const item = row ? product(await auth.requests.read(path + "/" + row.id, lifetime.signal)) : undefined;
    if (lifetime.signal.aborted) return;
    receipt.value = "";
    current.value = item;
    form.code = item?.code ?? "";
    form.name = item?.name ?? "";
    form.unit = item?.unit ?? "";
    form.description = item?.description ?? "";
    mode.value = !item ? "新增商品" : detail ? "商品详情" : "编辑商品";
  });
}
function save() {
  void run(async () => {
    const item = current.value;
    const data = {
      name: catalogText(form.name, "商品名称", 120),
      description: catalogText(form.description, "说明", 500, true) || null
    };
    if (item) {
      await auth.requests.write("put", path + "/" + item.id, { ...data, version: item.version });
      ElMessage.success("商品已保存");
    } else {
      const code = catalogCode(form.code);
      const saved = await auth.requests.write("post", path, { ...data, code, unit: catalogText(form.unit, "计量单位", 32) });
      if (saved && typeof saved === "object" && "id" in saved && auth.has("product:create")) {
        receipt.value = `商品已创建 · ${code}（ID ${saved.id}）。可按编码核对商品，当前筛选条件可能隐藏新商品。`;
      }
    }
    mode.value = "";
    await load(item ? number.value : 1, undefined, true);
  });
}
function toggle(item: Product) {
  const action = item.enabled ? "停用" : "启用";
  void run(async () => {
    await auth.requests.write("put", path + "/" + item.id + "/status", { version: item.version, enabled: !item.enabled });
    ElMessage.success("商品已" + action);
    await load(number.value, undefined, true);
  }, `确认${action}商品「${item.name}（${item.code}）」？`);
}
</script>

<template>
  <AdminList title="商品管理" v-bind="{ loading, error, number, size, total }" @load="load">
    <template #action>
      <el-button v-if="auth.has('product:create')" type="primary" :disabled="busy" @click="open()">新增商品</el-button>
    </template>
    <CatalogSearch subject="商品" :loading="loading" @search="load(1, $event)" />
    <el-alert v-if="receipt && auth.has('product:create')" type="success" :title="receipt" @close="receipt = ''" />
    <el-table :data="rows" row-key="id" :empty-text="loading ? '读取中…' : error ? '尚未取得列表' : '暂无符合条件的商品'">
      <el-table-column prop="code" label="商品编码" min-width="150" />
      <el-table-column prop="name" label="商品名称" min-width="180" />
      <el-table-column prop="unit" label="基本计量单位" min-width="115" />
      <el-table-column prop="description" label="说明" min-width="150" show-overflow-tooltip />
      <el-table-column label="状态" width="80"><template #default="{ row }">
        <el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? "启用" : "停用" }}</el-tag>
      </template></el-table-column>
      <el-table-column label="操作" width="160"><template #default="{ row }">
        <el-button link type="primary" :disabled="busy" @click="open(row, true)">详情</el-button>
        <el-button v-if="auth.has('product:update')" link type="primary" :disabled="busy" @click="open(row)">编辑</el-button>
        <el-button v-if="auth.has('product:status')" link :disabled="busy" @click="toggle(row)">{{ row.enabled ? "停用" : "启用" }}</el-button>
      </template></el-table-column>
    </el-table>
  </AdminList>

  <el-dialog :model-value="!!mode" :title="mode" width="510px" class="admin-dialog" destroy-on-close
    :close-on-click-modal="false" :before-close="() => { if (!busy) mode = ''; }">
    <dl v-if="current && mode === '商品详情'" class="admin-details">
      <dt>商品编码</dt><dd>{{ current.code }}</dd><dt>商品名称</dt><dd>{{ current.name }}</dd>
      <dt>基本计量单位</dt><dd>{{ current.unit }}</dd><dt>状态</dt><dd>{{ current.enabled ? "启用" : "停用" }}</dd>
      <dt>说明</dt><dd>{{ current.description || "—" }}</dd>
    </dl>
    <el-form v-else-if="mode" label-position="top" :disabled="busy" @submit.prevent="save">
      <p class="form-hint">商品编码和基本计量单位创建后不可修改。录入有误时，可停用原商品后重新创建。</p>
      <el-form-item label="商品编码" for="product-code" required>
        <el-input id="product-code" v-model="form.code" :disabled="!!current" required
          placeholder="以字母或数字开头，可含点、短横线、下划线" />
      </el-form-item>
      <el-form-item label="商品名称" for="product-name" required>
        <el-input id="product-name" v-model="form.name" required />
      </el-form-item>
      <el-form-item label="基本计量单位" for="product-unit" required>
        <el-input id="product-unit" v-model="form.unit" :disabled="!!current" required placeholder="例如 件、箱、台" />
      </el-form-item>
      <el-form-item label="说明" for="product-description">
        <el-input id="product-description" v-model="form.description" type="textarea" :rows="3" />
      </el-form-item>
      <el-alert v-if="operationError" type="error" :title="operationError" :closable="false" />
      <div class="form-actions">
        <el-button @click="mode = ''">取消</el-button><el-button native-type="submit" type="primary" :loading="busy">保存</el-button>
      </div>
    </el-form>
  </el-dialog>
</template>
