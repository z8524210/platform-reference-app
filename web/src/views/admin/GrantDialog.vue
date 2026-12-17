<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { ElCheckbox, ElMessage } from "element-plus";
import { grantImpact, type GrantImpact, type Role, malformed } from "../../api/administration";
import { accountNotice } from "../../api/accountImpact";
import { AuthError } from "../../api/auth";
import type { AccountSummary } from "../../api/userDirectory";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";
import { feedback } from "./useAdministration";

const props = defineProps<{
  path: string;
  blocked?: boolean;
  action: "授予角色" | "绑定权限" | "启用角色" | "启用权限";
  guard?: OperationGuard;
  assignment?: { employee: AccountSummary; role: Role };
}>();
const emit = defineEmits<{ close: []; reload: [saved: boolean]; result: [changed: boolean] }>();
const auth = useAuthStore();
const lifetime = new AbortController();
const impact = shallowRef<GrantImpact & { path: string; accountNotice: string }>();
const personal = computed(() => props.assignment);
// 按服务端各段之间的空白换行，不拆开同一段内的条件或人数。
const effects = computed(() => impact.value?.warehouseImpact?.split(/(?<=。)\s+/) ?? []);
const busy = ref(false);
const checked = ref(false);
const phrase = "我已了解该风险";
const answer = ref("");
const error = ref("");
const ready = computed(() => {
  if (busy.value || props.blocked || !impact.value || impact.value.path !== props.path) return false;
  if (impact.value.kind === "TEXT") return answer.value === phrase;
  return impact.value.kind !== "CHECK" || checked.value;
});

async function preview() {
  checked.value = false;
  answer.value = "";
  impact.value = undefined;
  try {
    const path = props.path;
    const data = await auth.requests.read(path + "/impact", lifetime.signal, false, props.guard);
    if (!lifetime.signal.aborted && path === props.path) {
      const next = { ...grantImpact(data), path, accountNotice: accountNotice(data, path) };
      if (props.assignment) {
        const { employee, role } = props.assignment;
        if (path !== "/admin/users/" + employee.id + "/roles/" + role.id ||
            next.label !== employee.username + "（" + employee.nickname + "） → " + role.name + "（" + role.code + "）") {
          throw malformed();
        }
      }
      impact.value = next;
    }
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
    const receipt = await auth.requests.write("put", props.path, body, props.guard);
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
      <dl v-if="personal" class="target">
        <dt>员工</dt>
        <dd>
          <span>账户 ID {{ personal.employee.id }}</span>
          <strong>{{ personal.employee.nickname || personal.employee.username }}</strong>
          <span v-if="personal.employee.nickname && personal.employee.nickname !== personal.employee.username">
            {{ personal.employee.username }}
          </span>
        </dd>
        <dt>授予角色</dt>
        <dd>
          <span>角色 ID {{ personal.role.id }}</span>
          <strong>{{ personal.role.name }}</strong>
          <span v-if="personal.role.code !== personal.role.name">{{ personal.role.code }}</span>
        </dd>
      </dl>
      <p v-else><strong>{{ impact.label }}</strong></p>
      <p v-if="action === '绑定权限'">本次只添加一项权限，影响该角色的所有成员。</p>
      <p v-if="action === '授予角色' && !personal">只为该员工授予此角色。</p>
      <p v-if="action === '启用角色'">启用后，符合条件的原有分配将恢复生效。</p>
      <slot :busy="busy || blocked" />
      <p v-if="impact.accountNotice" class="account-effects">{{ impact.accountNotice }}</p>
      <section v-if="effects.length" class="warehouse-effects" :class="{ 'personal-impact': action === '授予角色' }">
        <strong>仓库权限变化</strong>
        <ul><li v-for="(effect, index) in effects" :key="index">{{ effect }}</li></ul>
        <p v-if="action === '授予角色'" class="hint">仓库范围不变。如需分配，请到「仓库授权」设置。</p>
      </section>
      <template v-if="impact.kind !== 'NONE'">
        <section class="risk" aria-label="敏感授权风险">
          <strong>{{ impact.kind === 'TEXT' ? '请核对受影响的账户' : impact.kind === 'NOTICE' ? '敏感权限提示' : '请核实账户安全' }}</strong>
          <p>敏感权限　{{ impact.descriptions.join("、") }}</p>
          <p v-if="impact.kind === 'NOTICE'">该角色暂无成员。今后获得此角色的账户将受敏感账户保护。</p>
          <template v-else>
            <p v-if="action === '授予角色'">该员工的账户将受敏感账户保护，符合条件的权限将生效。</p>
            <p v-else>已关联 {{ impact.accounts }} 个账户，当前 {{ impact.effective }} 个账户将新增有效权限。停用的角色、权限或账户恢复后也可能生效。</p>
            <p>系统不会自动改密或撤销会话。掌握原密码或有效会话的人也可能获得新权限。</p>
            <p>如有泄漏风险，请先改密或联系有权人员重置密码。</p>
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
:global(.grant-dialog .el-dialog__body) { max-height: calc(100dvh - 156px); overflow: auto; overflow-wrap: anywhere; line-height: 1.55; }
strong { color: var(--el-text-color-primary); font-weight: 600; }
.target { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 16px; }
dd { display: flex; flex-wrap: wrap; gap: 0 10px; align-items: baseline; }
dd span, .hint { color: var(--el-text-color-regular); font-size: 13px; }
.account-effects, .warehouse-effects { margin-top: 12px; border-top: 1px solid var(--el-border-color-lighter); padding-top: 10px; }
ul { list-style: disc; padding-left: 1.25em; margin: 4px 0; }
li::marker { color: var(--el-text-color-secondary); }
p + p, .risk strong + p { margin-top: 4px; }
label { display: block; margin: 14px 0 6px; }
.el-checkbox { margin-top: 12px; white-space: normal; height: auto; }
.el-checkbox :deep(.el-checkbox__label) { white-space: normal; line-height: 1.5; }
.el-alert--error { margin-bottom: 10px; }
.risk { margin-top: 12px; border-radius: 4px; padding: 10px 12px; background: var(--el-color-warning-light-9); }
.risk p { font-size: 13px; }
</style>
