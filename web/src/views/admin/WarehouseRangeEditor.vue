<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ElCheckbox, ElMessageBox, ElRadioButton, ElRadioGroup } from "element-plus";
import { warehouse, type Choice } from "../../api/catalog";
import { creationRule, selectionLimit, type ScopeMode, type WarehouseScope } from "../../api/warehouseScope";
import { useAuthStore } from "../../store/modules/auth";
import CatalogSearch from "./CatalogSearch.vue";
import { usePage } from "./useAdministration";

const props = defineProps<{ busy: boolean }>();
const draft = defineModel<WarehouseScope>({ required: true });
const auth = useAuthStore();
const read = computed(() => draft.value.read);
const write = computed(() => draft.value.write);
const selectedOnly = ref(false);
const restored = ref(0);
const { rows, number, total, size, loading, error, load } = usePage("/admin/warehouses", warehouse, false);
const choose = computed(() => read.value.mode === "SPECIFIED" || write.value.mode === "SPECIFIED");
const selected = computed(() => read.value.mode === "SPECIFIED" ? read.value.warehouseIds : write.value.warehouseIds);
const canBrowse = computed(() => auth.has("warehouse:read"));

watch([choose, canBrowse], ([show, allowed]) => {
  selectedOnly.value = false;
  if (show && allowed) void load(1, {});
}, { immediate: true });

function include(item: Choice) {
  if (!draft.value.warehouses.some(w => w.id === item.id)) {
    draft.value.warehouses.push({ id: item.id, code: item.code, name: item.name });
  }
}
function trimChoices() {
  draft.value.warehouses = draft.value.warehouses.filter(item => selected.value.includes(item.id));
  if (!selected.value.length) selectedOnly.value = false;
}
async function shrink(message: string) {
  return ElMessageBox.confirm(message, "同步缩小维护范围", {
    confirmButtonText: "确认同步缩小", cancelButtonText: "保留原选择", type: "warning"
  }).then(() => true, () => {
    // 原生控件在触发 change 前已切换。取消时恢复其勾选与键盘状态，草稿保持不变。
    restored.value++;
    return false;
  });
}

const isMode = (mode: unknown): mode is ScopeMode => mode === "NONE" || mode === "SPECIFIED" || mode === "ALL";
async function setRead(mode: unknown) {
  if (props.busy || !isMode(mode) || mode === read.value.mode) return;
  if (mode === "NONE" && write.value.mode !== "NONE") {
    if (!await shrink("取消所有仓库查看范围时，维护范围也将全部取消。")) return;
    setWrite("NONE");
  }
  if (mode === "SPECIFIED" && write.value.mode === "ALL") {
    if (!await shrink("从查看全部改为指定仓库，无法保留全部维护范围。将清空维护范围，请在选定查看仓库后重新勾选维护。")) return;
    setWrite("NONE");
  }
  // 从全仓改成指定时，保留原已指定维护仓库。新增查看仓库不会同步获得维护资格。
  draft.value.read = { mode, warehouseIds: mode === "SPECIFIED" ? [...write.value.warehouseIds] : [] };
  trimChoices();
}
function setWrite(mode: unknown) {
  if (props.busy || !isMode(mode) || mode === write.value.mode) return;
  draft.value.write = { mode, warehouseIds: [] };
  trimChoices();
}
function copy() {
  if (props.busy || read.value.mode === "NONE") return;
  draft.value.write = { mode: read.value.mode, warehouseIds: [...read.value.warehouseIds] };
  trimChoices();
}
function checked(item: Choice) {
  return read.value.mode === "ALL" || read.value.warehouseIds.includes(item.id);
}
async function toggleRead(item: Choice) {
  if (props.busy || read.value.mode !== "SPECIFIED") return;
  if (checked(item)) {
    if (write.value.warehouseIds.includes(item.id)) {
      if (!await shrink("取消查看「" + item.name + " · " + item.code + "」后，也将取消该仓库的维护范围。")) return;
      toggleWrite(item);
    }
    read.value.warehouseIds = read.value.warehouseIds.filter(id => id !== item.id);
    trimChoices();
  } else if (selected.value.length < selectionLimit) {
    read.value.warehouseIds.push(item.id);
    include(item);
  }
}
function toggleWrite(item: Choice) {
  if (props.busy || !checked(item) || write.value.mode === "ALL") return;
  if (write.value.warehouseIds.includes(item.id)) {
    write.value.warehouseIds = write.value.warehouseIds.filter(id => id !== item.id);
    if (!write.value.warehouseIds.length) setWrite("NONE");
    trimChoices();
  } else if (write.value.warehouseIds.length < selectionLimit) {
    write.value.mode = "SPECIFIED";
    write.value.warehouseIds.push(item.id);
    include(item);
  }
}
</script>

<template>
  <section class="editor">
    <div class="modes">
      <div>
        <h3>仓库查看范围</h3>
        <el-radio-group :key="restored" :model-value="read.mode" aria-label="仓库查看范围" :disabled="busy" @update:model-value="setRead">
          <el-radio-button value="NONE">不分配</el-radio-button>
          <el-radio-button value="SPECIFIED">指定仓库</el-radio-button>
          <el-radio-button value="ALL">全部仓库</el-radio-button>
        </el-radio-group>
        <p v-if="read.mode === 'ALL'">有查询权限的员工可查看全部仓库，含未来新增。</p>
        <p v-else-if="read.mode === 'SPECIFIED'">有查询权限的员工只能查看勾选的仓库，不含未来新增。</p>
        <p v-else>即使有查询权限，员工也无法查看任何仓库。</p>
      </div>
      <div>
        <h3>已有仓库维护范围</h3>
        <el-radio-group :model-value="write.mode" aria-label="已有仓库维护范围" :disabled="busy || read.mode === 'NONE'" @update:model-value="setWrite">
          <el-radio-button value="NONE">不分配</el-radio-button>
          <el-radio-button value="SPECIFIED">指定仓库</el-radio-button>
          <el-radio-button value="ALL" :disabled="read.mode !== 'ALL'">全部仓库</el-radio-button>
        </el-radio-group>
        <p v-if="write.mode === 'ALL'" class="emphasis">已有的修改或启停权限将适用于全部仓库，含未来新增。</p>
        <p v-else-if="write.mode === 'SPECIFIED'">员工只能在勾选的仓库使用角色授予的修改或启停权限。</p>
        <p v-else>未分配维护范围，员工不能修改或启停已有仓库。</p>
      </div>
    </div>
    <p>{{ creationRule }}</p>
    <div class="counts" v-if="read.mode !== 'NONE'">
      <span>查看 {{ read.mode === "ALL" ? "全部" : read.warehouseIds.length + " 个" }} ·
        维护 {{ write.mode === "ALL" ? "全部" : write.warehouseIds.length + " 个" }}</span>
      <el-button v-if="read.mode === 'SPECIFIED'" link type="primary" :disabled="busy || !selected.length" @click="copy">将已选查看仓库全部设为可维护</el-button>
      <el-button v-else-if="write.mode !== 'ALL'" link type="primary" :disabled="busy" @click="copy">将维护范围设为全部仓库（含未来新增）</el-button>
    </div>
    <template v-if="choose">
      <div class="toolbar">
        <CatalogSearch v-if="canBrowse" v-show="!selectedOnly" subject="仓库" :loading="loading || busy" @search="load(1, $event)" />
        <el-button v-if="canBrowse" :disabled="busy || !selected.length" @click="selectedOnly = !selectedOnly">
          {{ selectedOnly ? "返回仓库目录" : "查看已选（" + selected.length + "）" }}
        </el-button>
      </div>
      <p v-if="!canBrowse">没有仓库目录读取资格，请联系有权人员核对仓库。</p>
      <el-alert v-else-if="error && !selectedOnly" :title="'仓库目录尚未加载，已选范围保留。' + error" type="warning" :closable="false" />
      <el-table :data="selectedOnly || !canBrowse ? draft.warehouses : rows" row-key="id" max-height="235"
        :empty-text="loading ? '读取中…' : error || !canBrowse ? '尚未取得仓库目录' : '暂无符合条件的仓库'">
        <el-table-column label="查看" width="62" align="center"><template #default="{ row }">
          <el-checkbox :key="restored" :aria-label="'查看 ' + row.code" :model-value="checked(row)" @change="toggleRead(row)"
            :disabled="busy || read.mode === 'ALL' || (selected.length >= selectionLimit && !checked(row))" />
        </template></el-table-column>
        <el-table-column label="维护" width="62" align="center"><template #default="{ row }">
          <el-checkbox :aria-label="'维护 ' + row.code" :model-value="write.warehouseIds.includes(row.id)" @change="toggleWrite(row)"
            :disabled="busy || !checked(row) || (write.warehouseIds.length >= selectionLimit && !write.warehouseIds.includes(row.id))" />
        </template></el-table-column>
        <el-table-column prop="name" label="仓库名称" min-width="150" />
        <el-table-column prop="code" label="仓库编码" min-width="120" />
        <el-table-column v-if="!selectedOnly && canBrowse" prop="organizationName" label="所属组织" min-width="120" />
        <el-table-column v-if="!selectedOnly && canBrowse" label="状态" width="75"><template #default="{ row }">{{ row.enabled ? "启用" : "停用" }}</template></el-table-column>
      </el-table>
      <div class="paging">
        <el-pagination v-if="!selectedOnly && canBrowse" :current-page="number" :page-size="size" :total="total" layout="total, prev, pager, next" @update:current-page="load" />
        <span>最多指定 {{ selectionLimit }} 个仓库</span>
      </div>
    </template>
  </section>
</template>

<style scoped>
.editor { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr); }
.modes { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(310px, 100%), 1fr)); gap: 16px; }
h3 { font-weight: 600; color: var(--el-text-color-primary); margin-bottom: 6px; }
.modes p { font-size: 13px; margin: 6px 0 0; }
.emphasis { color: var(--el-color-danger); }
.counts, .toolbar, .paging { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.counts { background: var(--el-fill-color-light); padding: 8px 12px; border-radius: 6px; }
.counts span { font-weight: 600; }
.paging { font-size: 13px; }
.el-pagination { flex-wrap: wrap; }
.catalog-search { margin: 0; flex: 1 1 540px; }
.toolbar :deep(.catalog-search .el-input) { max-width: 230px; }
.editor :deep(.el-checkbox.is-disabled:not(.is-checked) .el-checkbox__inner) {
  background-color: var(--el-fill-color);
}
</style>
