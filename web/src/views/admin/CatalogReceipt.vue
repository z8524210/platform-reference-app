<script setup lang="ts">
import type { Choice } from "../../api/catalog";
import type { CatalogReceipt } from "./catalogForm";

const props = defineProps<{ receipt: CatalogReceipt; subject: "商品" | "组织"; busy: boolean }>();
const emit = defineEmits<{ locate: [target: Pick<Choice, "id" | "code">]; review: [code: string]; again: []; close: [] }>();

function locate() {
  const { id, code } = props.receipt;
  if (id && !props.busy) emit("locate", { id, code });
}
</script>

<template>
  <el-alert :type="receipt.id ? 'success' : 'warning'" @close="emit('close')"
    :title="receipt.id ? subject + '已创建 · ' + receipt.name + ' · ' + receipt.code + '（ID ' + receipt.id + '）' : '本次创建结果尚未确认'">
    <div v-if="receipt.id" class="receipt-actions">
      <el-button type="primary" link :disabled="busy" @click="locate">
        {{ subject === "商品" ? "查看商品详情" : "定位新组织" }}
      </el-button>
      <el-button type="primary" link :disabled="busy" @click="emit('again')">继续新增</el-button>
    </div>
    <template v-else>
      <p>{{ receipt.name }} · {{ receipt.code }}</p>
      <p>请核对{{ subject }}资料，勿重复提交。同编码记录不能单独证明本次创建成功。</p>
      <p>{{ receipt.guidance }}</p>
      <el-button type="primary" link :disabled="busy" @click="emit('review', receipt.code)">按编码核对</el-button>
    </template>
  </el-alert>
</template>

<style scoped>
.el-alert { overflow-wrap: anywhere; }
.receipt-actions { display: flex; flex-wrap: wrap; gap: 4px 14px; }
.receipt-actions .el-button { margin: 0; min-height: 32px; }
</style>
