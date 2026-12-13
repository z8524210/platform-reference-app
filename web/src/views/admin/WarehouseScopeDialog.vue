<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { ElCheckbox, ElMessage, ElRadioButton, ElRadioGroup } from "element-plus";
import { type User, malformed } from "../../api/administration";
import { warehouse, type Choice } from "../../api/catalog";
import {
  scopeChange, scopeImpact, scopeLabels, selectionLimit, warehouseScope,
  type ScopeChange, type ScopeImpact, type ScopeMode, type WarehouseScope
} from "../../api/warehouseScope";
import { useAuthStore } from "../../store/modules/auth";
import CatalogSearch from "./CatalogSearch.vue";
import { feedback, usePage } from "./useAdministration";

const props = defineProps<{ target: User }>();
const emit = defineEmits<{ close: [] }>();
const auth = useAuthStore();
const path = "/admin/users/" + props.target.id + "/warehouse-scope";
const lifetime = new AbortController();
const initial = shallowRef<WarehouseScope>();
const mode = ref<ScopeMode>("NONE");
const selection = ref(new Map<string, Choice>());
const selected = computed(() => Array.from(selection.value.values()));
const { rows, number, total, size, loading, error: listError, load } = usePage("/admin/warehouses", warehouse, false);
const busy = ref(false);
const error = ref("");
const review = shallowRef<{ change: ScopeChange; impact: ScopeImpact }>();
const confirmed = ref(false);

async function readScope() {
  busy.value = true;
  error.value = "";
  initial.value = undefined;
  review.value = undefined;
  confirmed.value = false;
  selection.value.clear();
  try {
    const data = warehouseScope(await auth.requests.read(path, lifetime.signal));
    if (lifetime.signal.aborted) return;
    initial.value = data;
    mode.value = data.mode;
    selection.value = new Map(data.warehouses.map(item => [item.id, item]));
    if (data.mode === "SPECIFIED") await load(1, {});
  } catch (cause) {
    error.value = feedback(cause);
  } finally {
    busy.value = false;
  }
}
function choose(item: Choice) {
  if (selection.value.has(item.id)) selection.value.delete(item.id);
  else if (selection.value.size < selectionLimit) selection.value.set(item.id, item);
}
function back() {
  review.value = undefined;
  confirmed.value = false;
  if (mode.value === "SPECIFIED") void load(1, {});
}
function changeMode() {
  if (mode.value === "SPECIFIED") void load(1, {});
}

async function preview() {
  if (busy.value || !initial.value || review.value) return;
  const change = scopeChange(mode.value, selected.value, initial.value.version);
  busy.value = true;
  error.value = "";
  try {
    const impact = scopeImpact(await auth.requests.write("post", path + "/impact", change));
    if (!impact.changed) ElMessage.info("仓库范围没有变化");
    else review.value = { change, impact };
  } catch (cause) {
    error.value = feedback(cause);
  } finally {
    busy.value = false;
  }
}

async function submit() {
  const draft = review.value;
  if (busy.value || !draft || (draft.impact.requiresCheck && !confirmed.value)) return;
  busy.value = true;
  try {
    // 确认页只提交预览时的快照。发生冲突或结果未知时必须重读，不能重放旧确认。
    const changed = await auth.requests.write("put", path, {
      ...draft.change, fingerprint: draft.impact.fingerprint, confirmed: confirmed.value
    });
    if (typeof changed !== "boolean") throw malformed();
    ElMessage.success(changed ? "仓库授权已保存" : "仓库范围没有变化");
    emit("close");
  } catch (cause) {
    review.value = undefined;
    confirmed.value = false;
    initial.value = undefined;
    error.value = feedback(cause);
  } finally {
    busy.value = false;
  }
}
onMounted(readScope);
onBeforeUnmount(() => lifetime.abort());
</script>

<template>
  <el-dialog :model-value="true" title="仓库授权" width="730px" class="admin-dialog"
    :close-on-click-modal="false" :before-close="() => !busy && emit('close')">
    <div class="scope">
      <p class="account">{{ target.profile.nickname }}（{{ target.username }}）</p>
      <div v-if="error">
        <el-alert :title="error" type="error" :closable="false" />
        <el-button :disabled="busy" @click="readScope">重新读取当前授权</el-button>
      </div>
      <p v-else-if="!initial">正在读取当前仓库范围…</p>
      <template v-else>
        <template v-if="!review">
          <p>当前范围为{{ scopeLabels[initial.mode] }}。账户还需通过角色获得相应操作权限。</p>
          <el-radio-group v-model="mode" aria-label="仓库范围" :disabled="busy" @change="changeMode">
            <el-radio-button v-for="(label, value) in scopeLabels" :key="value" :value="value">{{ label }}</el-radio-button>
          </el-radio-group>
          <p v-if="mode === 'NONE'">保存后，该账户将无法访问任何仓库。</p>
          <p v-else-if="mode === 'ALL'">包括现有仓库和将来新增的仓库。</p>
          <template v-else>
            <p>已选 {{ selected.length }} / {{ selectionLimit }} 个仓库，后续新增的仓库不会自动加入。</p>
            <div v-if="selected.length" class="tags">
              <el-tag v-for="item in selected" :key="item.id" :closable="!busy" @close="choose(item)">{{ item.name }} · {{ item.code }}</el-tag>
            </div>
            <CatalogSearch subject="仓库" :loading="loading" @search="load(1, $event)" />
            <el-alert v-if="listError" type="error" :title="listError" :closable="false" />
            <el-table :data="rows" row-key="id" max-height="250" :empty-text="loading ? '读取中…' : '暂无符合条件的仓库'">
              <el-table-column label="选择" width="60"><template #default="{ row }">
                <el-checkbox :aria-label="'选择 ' + row.code" :model-value="selection.has(row.id)"
                  :disabled="busy || (selected.length >= selectionLimit && !selection.has(row.id))" @change="choose(row)" />
              </template></el-table-column>
              <el-table-column prop="code" label="仓库编码" min-width="120" />
              <el-table-column prop="name" label="仓库名称" min-width="150" />
              <el-table-column prop="organizationName" label="所属组织" min-width="120" />
              <el-table-column label="状态" width="75"><template #default="{ row }">{{ row.enabled ? "启用" : "停用" }}</template></el-table-column>
            </el-table>
            <el-pagination :current-page="number" :page-size="size" :total="total" layout="total, prev, pager, next" @update:current-page="load" />
          </template>
        </template>
        <template v-else>
          <dl class="changes">
            <dt>原范围</dt><dd>{{ scopeLabels[initial.mode] }}</dd>
            <dd v-if="initial.mode === 'SPECIFIED'" class="tags">
              <el-tag v-for="item in initial.warehouses" :key="item.id" type="info">{{ item.name }} · {{ item.code }}</el-tag>
            </dd>
            <dt>新范围</dt><dd>{{ scopeLabels[review.change.mode] }}</dd>
            <dd v-if="review.change.mode === 'SPECIFIED'" class="tags">
              <el-tag v-for="item in selected" :key="item.id">{{ item.name }} · {{ item.code }}</el-tag>
            </dd>
          </dl>
          <template v-if="review.impact.requiresCheck">
            <el-alert title="请核实账户安全" type="error" show-icon :closable="false">
              <p v-if="review.change.mode === 'ALL'">全部仓库包括将来新增的仓库。</p>
              <p v-if="review.impact.sensitive.length">该账户已配置敏感权限。停用的角色或权限恢复后也可能生效。</p>
              <p>本次授权不会自动改密或撤销会话。掌握原密码或有效会话的人可能获得新增能力。</p>
            </el-alert>
            <el-checkbox v-model="confirmed" :disabled="busy">我已核实账户情况，并了解本次授权风险。</el-checkbox>
          </template>
        </template>
      </template>
    </div>
    <template #footer>
      <el-button :disabled="busy" @click="emit('close')">取消</el-button>
      <template v-if="review">
        <el-button :disabled="busy" @click="back">返回修改</el-button>
        <el-button :type="review.impact.requiresCheck ? 'danger' : 'primary'" :disabled="review.impact.requiresCheck && !confirmed"
          :loading="busy" @click="submit">确认保存</el-button>
      </template>
      <el-button v-else-if="initial && !error" type="primary" :disabled="mode === 'SPECIFIED' && !selected.length" :loading="busy" @click="preview">核对变更</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.scope { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; line-height: 1.65; overflow-wrap: anywhere; }
.account { font-weight: 600; color: var(--el-text-color-primary); }
.changes { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 10px 18px; }
dt { color: var(--el-text-color-secondary); }
.changes .tags { grid-column: 2; }
.tags { display: flex; gap: 6px; flex-wrap: wrap; max-height: 120px; overflow-y: auto; }
.tags .el-tag, .scope .el-checkbox { white-space: normal; height: auto; max-width: 100%; line-height: 1.6; }
.scope .catalog-search { margin: 0; }
.scope .el-pagination { flex-wrap: wrap; }
.el-alert p { color: var(--el-text-color-primary); }
.el-alert + .el-button { margin-top: 10px; }
</style>
