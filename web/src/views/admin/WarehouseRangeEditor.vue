<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useMediaQuery } from "@vueuse/core";
import { ElCheckbox, ElRadioButton, ElRadioGroup } from "element-plus";
import { warehouse, type Choice } from "../../api/catalog";
import { rangeDifference, rangeLabel, selectionLimit, type ScopeMode, type WarehouseScope } from "../../api/warehouseScope";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";
import CatalogSearch from "./CatalogSearch.vue";
import { useConfirmation, usePage } from "./useAdministration";
import { allowsMode, allowsWarehouse, savedWarehouses, withinRange } from "./warehouseRangeRules";

const props = defineProps<{ guard: OperationGuard; busy: boolean; initial: WarehouseScope; restricted: boolean }>();
const draft = defineModel<WarehouseScope>({ required: true });
const auth = useAuthStore();
const narrow = useMediaQuery("(max-width: 720px)");
const showConfirmation = useConfirmation();
const read = computed(() => draft.value.read);
const write = computed(() => draft.value.write);
const selectedOnly = ref(false);
const restored = ref(0);
const { rows, number, total, size, loading, error, load, reset } = usePage("/admin/warehouses", warehouse, false, props.guard);
const choose = computed(() => read.value.mode === "SPECIFIED" || write.value.mode === "SPECIFIED");
const selected = computed(() => read.value.mode === "SPECIFIED" ? read.value.warehouseIds : write.value.warehouseIds);
// 停用且原范围已列明全部可选仓库时，直接使用授权记录。冲突后保留的越界草稿仍须可以移除。
const savedOnly = computed(() => props.restricted && (props.initial.read.mode !== "ALL" ||
  (read.value.mode === "ALL" && props.initial.write.mode !== "ALL")));
const savedChoices = computed(() => savedWarehouses(props.initial.warehouses, draft.value.warehouses));
const canBrowse = computed(() => !savedOnly.value && auth.has("warehouse:read"));
const showDetails = computed(() => !selectedOnly.value && canBrowse.value);
const displayed = computed(() => savedOnly.value ? savedChoices.value : showDetails.value ? rows.value : draft.value.warehouses);
const copyAllowed = computed(() => read.value.mode !== "NONE" && (!props.restricted || withinRange(props.initial.write, read.value)));

function modeAllowed(field: "read" | "write", mode: ScopeMode) {
  if (props.restricted && !allowsMode(props.initial[field], mode)) return false;
  if (field === "read" || mode === "NONE") return true;
  if (read.value.mode === "NONE" || (mode === "ALL" && read.value.mode !== "ALL")) return false;
  return !props.restricted || read.value.mode === "ALL" ||
    read.value.warehouseIds.some(id => allowsWarehouse(props.initial.write, id));
}
function canAdd(field: "read" | "write", id: string) {
  return draft.value[field].warehouseIds.length < selectionLimit &&
    (!props.restricted || allowsWarehouse(props.initial[field], id));
}

// 未改动时按钮已表明当前模式。仅补充单仓名称，或在调整后就近保留原值。
function savedLabel(field: "read" | "write") {
  const saved = props.initial[field];
  const next = draft.value[field];
  if (saved.warehouseIds.length === 1) {
    const item = props.initial.warehouses.find(row => row.id === saved.warehouseIds[0]);
    if (item) return item.name + " · " + item.code;
  }
  return saved.mode !== next.mode || rangeDifference(saved, next).changed ? rangeLabel(saved) : "";
}
const savedRead = computed(() => savedLabel("read"));
const savedWrite = computed(() => savedLabel("write"));

watch([choose, canBrowse], ([show, allowed]) => {
  selectedOnly.value = false;
  if (show && allowed) void load(1, {});
  else reset();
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
  return showConfirmation(message, "同步缩小维护范围", "确认同步缩小", "保留原选择").then(() => true, () => {
    // 原生控件在触发 change 前已切换。取消时恢复其勾选与键盘状态，草稿保持不变。
    restored.value++;
    return false;
  });
}

const isMode = (mode: unknown): mode is ScopeMode => mode === "NONE" || mode === "SPECIFIED" || mode === "ALL";
async function setRead(mode: unknown) {
  if (props.busy || !isMode(mode) || mode === read.value.mode || !modeAllowed("read", mode)) return;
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
  if (props.busy || !isMode(mode) || mode === write.value.mode || !modeAllowed("write", mode)) return;
  draft.value.write = { mode, warehouseIds: [] };
  trimChoices();
}
function copy() {
  if (props.busy || !copyAllowed.value || (read.value.mode === "SPECIFIED" && !selected.value.length)) return;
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
  } else if (canAdd("read", item.id)) {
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
  } else if (canAdd("write", item.id)) {
    write.value.mode = "SPECIFIED";
    write.value.warehouseIds.push(item.id);
    include(item);
  }
}
</script>

<template>
  <section class="editor">
    <div class="modes">
      <div class="scope-mode">
        <header>
          <h3>仓库查看范围</h3>
          <span v-if="savedRead" class="saved">已保存 {{ savedRead }}</span>
        </header>
        <el-radio-group :key="restored" :model-value="read.mode" aria-label="仓库查看范围" :disabled="busy" @update:model-value="setRead">
          <el-radio-button value="NONE">不分配</el-radio-button>
          <el-radio-button value="SPECIFIED" :disabled="!modeAllowed('read', 'SPECIFIED')">指定仓库</el-radio-button>
          <el-radio-button value="ALL" :disabled="!modeAllowed('read', 'ALL')">全部仓库</el-radio-button>
        </el-radio-group>
        <p v-if="read.mode === 'ALL'">{{ restricted ? "恢复后，" : "" }}有查询权限即可查看所有仓库，含未来新增。</p>
        <p v-else-if="read.mode === 'SPECIFIED'">{{ restricted ? "恢复后，" : "" }}有查询权限也只能查看勾选的仓库，不含未来新增。</p>
        <p v-else>即使有查询权限，也无法查看仓库。</p>
      </div>
      <div class="scope-mode">
        <header>
          <h3>已有仓库维护范围</h3>
          <span v-if="savedWrite" class="saved">已保存 {{ savedWrite }}</span>
        </header>
        <el-radio-group :model-value="write.mode" aria-label="已有仓库维护范围" :disabled="busy || read.mode === 'NONE'" @update:model-value="setWrite">
          <el-radio-button value="NONE">不分配</el-radio-button>
          <el-radio-button value="SPECIFIED" :disabled="!modeAllowed('write', 'SPECIFIED')">指定仓库</el-radio-button>
          <el-radio-button value="ALL" :disabled="!modeAllowed('write', 'ALL')">全部仓库</el-radio-button>
        </el-radio-group>
        <p v-if="restricted && initial.write.mode === 'NONE'">原来未分配维护范围，停用期间无法新增。</p>
        <p v-else-if="read.mode === 'NONE'">请先分配查看范围，再设置维护范围。</p>
        <p v-else-if="write.mode === 'ALL'" class="emphasis">{{ restricted ? "恢复后，" : "" }}已有的修改或启停权限适用于所有仓库，含未来新增。</p>
        <p v-else-if="write.mode === 'SPECIFIED'">{{ restricted ? "恢复后，" : "" }}已有的修改或启停权限仅适用于勾选的仓库。</p>
        <p v-else>不能修改或启停已有仓库。</p>
      </div>
    </div>
    <div class="counts" v-if="read.mode !== 'NONE'">
      <span>本次选择　查看 {{ read.mode === "ALL" ? "全部" : read.warehouseIds.length + " 个" }} ·
        维护 {{ write.mode === "ALL" ? "全部" : write.warehouseIds.length + " 个" }}</span>
      <el-button v-if="copyAllowed && read.mode === 'SPECIFIED'" link type="primary"
        :disabled="busy || !selected.length || !rangeDifference(write, read).changed" @click="copy">将已选查看仓库全部设为可维护</el-button>
      <el-button v-else-if="copyAllowed && write.mode !== 'ALL'" link type="primary" :disabled="busy" @click="copy">将维护范围设为全部仓库（含未来新增）</el-button>
    </div>
    <template v-if="choose">
      <div v-if="canBrowse" class="toolbar">
        <CatalogSearch v-show="!selectedOnly" subject="仓库" :loading="loading || busy" @search="load(1, $event)" />
        <el-button :disabled="busy || !selected.length" @click="selectedOnly = !selectedOnly">
          {{ selectedOnly ? "返回仓库目录" : "查看已选（" + selected.length + "）" }}
        </el-button>
      </div>
      <p v-if="!canBrowse && !savedOnly">没有仓库目录读取资格，请联系有权人员核对仓库。</p>
      <el-alert v-else-if="error && showDetails" :title="'仓库目录尚未加载，已选范围保留。' + error" type="warning" :closable="false" />
      <el-table :data="displayed" row-key="id" max-height="235"
        :empty-text="loading ? '读取中…' : error || !canBrowse ? '尚未取得仓库目录' : '暂无符合条件的仓库'">
        <el-table-column label="查看" width="62" align="center"><template #default="{ row }">
          <el-checkbox :key="restored" :aria-label="'查看 ' + row.code" :model-value="checked(row)" @change="toggleRead(row)"
            :disabled="busy || read.mode === 'ALL' || (!checked(row) && !canAdd('read', row.id))" />
        </template></el-table-column>
        <el-table-column label="维护" width="62" align="center"><template #default="{ row }">
          <el-checkbox :aria-label="'维护 ' + row.code" :model-value="write.warehouseIds.includes(row.id)" @change="toggleWrite(row)"
            :disabled="busy || !checked(row) || (!write.warehouseIds.includes(row.id) && !canAdd('write', row.id))" />
        </template></el-table-column>
        <el-table-column v-if="narrow" label="仓库信息">
          <template #default="{ row }">
            {{ row.name }}
            <div class="secondary">{{ row.code }}</div>
            <div v-if="showDetails" class="secondary">{{ row.organizationName }} · {{ row.enabled ? "启用" : "停用" }}</div>
          </template>
        </el-table-column>
        <template v-else>
          <el-table-column prop="name" label="仓库名称" min-width="150" />
          <el-table-column prop="code" label="仓库编码" min-width="120" />
          <el-table-column v-if="showDetails" prop="organizationName" label="所属组织" min-width="120" />
          <el-table-column v-if="showDetails" label="状态" width="75"><template #default="{ row }">{{ row.enabled ? "启用" : "停用" }}</template></el-table-column>
        </template>
      </el-table>
      <div v-if="!savedOnly" class="paging">
        <el-pagination v-if="showDetails && !loading && !error" :current-page="number" :page-size="size" :total="total"
          :pager-count="5" :layout="narrow ? 'prev, pager, next' : 'total, prev, pager, next'" :disabled="busy" @update:current-page="load" />
        <span>最多指定 {{ selectionLimit }} 个仓库</span>
      </div>
    </template>
  </section>
</template>

<style scoped>
.editor { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr); }
.modes { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(310px, 100%), 1fr)); gap: 14px 24px; }
.scope-mode header { display: flex; align-items: baseline; flex-wrap: wrap; gap: 2px 12px; margin-bottom: 6px; }
h3 { font-size: 14px; font-weight: 600; color: var(--el-text-color-primary); }
.saved, .secondary, .modes p { font-size: 13px; color: var(--el-text-color-regular); }
.modes p { margin-top: 6px; }
.secondary { line-height: 1.5; }
.modes .emphasis { color: var(--el-text-color-primary); font-weight: 600; }
.counts, .toolbar, .paging { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.counts { border-top: 1px solid var(--el-border-color-lighter); padding-top: 10px; color: var(--el-text-color-primary); }
.paging { font-size: 13px; }
.el-pagination { flex-wrap: wrap; }
.toolbar .catalog-search { margin: 0; flex: 1 1 540px; min-width: 0; }
.toolbar :deep(.catalog-search .el-input) { max-width: 230px; }
.editor :deep(.el-checkbox.is-disabled:not(.is-checked) .el-checkbox__inner) {
  background-color: var(--el-fill-color);
}
@media (max-width: 720px) {
  .editor { gap: 10px; }
  .scope-mode .el-radio-group { display: flex; flex-wrap: nowrap; width: 100%; }
  .scope-mode .el-radio-button { flex: 1; }
  .scope-mode :deep(.el-radio-button__inner) { width: 100%; padding: 10px 4px; }
  .toolbar :deep(.catalog-search) { gap: 8px; }
  .toolbar :deep(.catalog-search .el-input) { max-width: none; width: 100%; }
  .counts .el-button { white-space: normal; height: auto; text-align: left; line-height: 1.5; }
  .paging { justify-content: flex-start; }
}
</style>
