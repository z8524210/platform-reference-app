<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { ElCheckbox, ElMessage } from "element-plus";
import { grantImpact, type GrantImpact } from "../../api/administration";
import { AuthError } from "../../api/auth";
import { useAuthStore } from "../../store/modules/auth";
import { feedback } from "./useAdministration";

const props = defineProps<{ path: string; blocked?: boolean; action: "授予角色" | "绑定权限" | "启用角色" | "启用权限" }>();
const emit = defineEmits<{ close: []; reload: [saved: boolean]; result: [changed: boolean] }>();
const auth = useAuthStore();
const lifetime = new AbortController();
const impact = shallowRef<GrantImpact>();
const busy = ref(false);
const checked = ref(false);
const phrase = "我已了解该风险";
const answer = ref("");
const error = ref("");
const ready = computed(() => {
  if (busy.value || props.blocked || !impact.value) return false;
  if (impact.value.kind === "TEXT") return answer.value === phrase;
  return impact.value.kind !== "CHECK" || checked.value;
});

async function preview() {
  checked.value = false;
  answer.value = "";
  impact.value = undefined;
  try {
    const data = await auth.requests.read(props.path + "/impact", lifetime.signal);
    if (!lifetime.signal.aborted) impact.value = grantImpact(data);
  } catch (cause) {
    error.value = feedback(cause);
  }
}
async function submit() {
  const current = impact.value;
  if (!current || !ready.value) return;
  busy.value = true;
  const confirmation = current.kind === "NONE" ? undefined : {
    fingerprint: current.fingerprint, answer: current.kind === "TEXT" ? answer.value : current.kind
  };
  const body = props.path.endsWith("/status") ? { enabled: true, confirmation } : confirmation;
  let saved = false;
  try {
    const receipt = await auth.requests.write("put", props.path, body);
    if (lifetime.signal.aborted || !auth.canAccess) return;
    saved = receipt !== false;
    if (props.action === "授予角色" || props.action === "绑定权限") {
      if (typeof receipt !== "boolean") throw new AuthError("授权结果尚未确认，请先核对分配记录。");
      emit("result", receipt);
    } else {
      ElMessage.success("已" + props.action);
    }
  } catch (cause) {
    if (lifetime.signal.aborted || !auth.canAccess) return;
    error.value = feedback(cause);
    impact.value = undefined;
    checked.value = false;
    answer.value = "";
    if (cause instanceof AuthError && cause.stage === "rejected" && cause.status === 409 && cause.code === "REFERENCE_POLICY_CONFLICT") {
      emit("reload", false);
      await preview(); // 仅更新预览，不重放写请求。
    }
    return;
  } finally {
    busy.value = false;
  }
  emit("close");
  emit("reload", saved);
  await auth.refreshContext();
}
onMounted(preview);
onBeforeUnmount(() => lifetime.abort());
</script>

<template>
  <el-dialog :model-value="true" :title="'确认' + action" width="530px" class="admin-dialog grant-dialog" align-center
    append-to-body destroy-on-close :close-on-click-modal="false" :before-close="() => !busy && emit('close')">
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <template v-if="impact">
      <p class="target">{{ impact.label }}</p>
      <p v-if="action === '绑定权限'">本次只添加一项权限，影响该角色的所有成员。</p>
      <p v-if="action === '授予角色'">只为该员工授予此角色。</p>
      <p v-if="action === '启用角色'">启用后，符合条件的原有分配将恢复生效。</p>
      <slot :busy="busy || blocked" />
      <el-alert v-if="impact.warehouseImpact" type="info" :closable="false" :title="impact.warehouseImpact"
        :class="{ 'personal-impact': action === '授予角色' }" />
      <template v-if="impact.kind !== 'NONE'">
        <section class="risk" :class="{ notice: impact.kind === 'NOTICE' }" aria-label="敏感授权风险">
          <strong>{{ impact.kind === 'TEXT' ? '请核对受影响的账户' : '敏感授权风险' }}</strong>
          <p>敏感权限　{{ impact.descriptions.join("、") }}</p>
          <p v-if="impact.kind === 'NOTICE'">该角色暂无成员。今后获得此角色的账户将受到敏感账户保护。</p>
          <template v-else>
            <p v-if="action === '授予角色'">该账户将受到敏感账户保护，符合条件的权限将生效。</p>
            <p v-else>已关联 {{ impact.accounts }} 个账户，当前 {{ impact.effective }} 个账户将新增有效权限。停用的角色、权限或账户恢复后也可能生效。</p>
            <p>系统不会自动改密或撤销会话。持有原密码或有效会话的人也可能获得新权限。如有泄漏风险，请先改密或联系有权人员重置密码。</p>
          </template>
        </section>
        <el-checkbox v-if="impact.kind === 'CHECK'" v-model="checked" :disabled="busy">
          我已核实账户情况，并了解本次授权风险。
        </el-checkbox>
        <template v-if="impact.kind === 'TEXT'">
          <label for="risk-text">请输入「{{ phrase }}」以确认</label>
          <el-input id="risk-text" v-model="answer" :disabled="busy" autocomplete="off" />
        </template>
      </template>
    </template>
    <p v-else-if="!error">正在核对授权范围…</p>
    <template #footer>
      <el-button :disabled="busy" @click="emit('close')">{{ error && !impact ? '关闭' : '取消' }}</el-button>
      <el-button v-if="impact" :type="impact.kind === 'TEXT' || impact.kind === 'CHECK' ? 'danger' : 'primary'"
        :disabled="!ready" :loading="busy" @click="submit">确认{{ action }}</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
:global(.grant-dialog .el-dialog__body) { max-height: calc(100dvh - 156px); overflow: auto; overflow-wrap: anywhere; }
.target { color: var(--el-text-color-primary); font-weight: 600; }
p { line-height: 1.65; overflow-wrap: anywhere; }
p + p, .risk strong + p { margin-top: 4px; }
label { display: block; margin: 14px 0 6px; }
.el-checkbox { margin-top: 12px; white-space: normal; height: auto; }
.el-checkbox :deep(.el-checkbox__label) { white-space: normal; line-height: 1.5; }
.el-alert--info, .risk { margin-top: 12px; border-radius: 5px; padding: 10px 12px; }
.el-alert--info { --el-color-info: var(--el-text-color-primary); }
.el-alert--info :deep(.el-alert__title) { line-height: 1.6; white-space: pre-line; }
.el-alert--error { margin-bottom: 10px; }
.risk { background: var(--el-color-danger-light-9); color: var(--el-text-color-primary); }
.risk strong { color: #a72b25; }
.notice { background: var(--el-color-warning-light-9); }
.notice strong { color: #824608; }
</style>
