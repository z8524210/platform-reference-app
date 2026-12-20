<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { ElCheckbox, ElMessage } from "element-plus";
import { type Role, malformed } from "../../api/administration";
import type { RolePermissionBinding } from "../../api/rolePermissions";
import { AuthError } from "../../api/auth";
import { stoppedAssignment } from "../../api/feedback";
import { review, targetFor, type Review } from "../../api/grantProtocol";
import type { AccountSummary } from "../../api/userDirectory";
import { useAuthStore, type OperationGuard } from "../../store/modules/auth";
import { useGrantDesk, verbs, saved, describe, outcome } from "../../store/grantDesk";
import { feedback, useOperation } from "./useAdministration";

const props = defineProps<{
  path: string;
  feedbackPanel?: symbol;
  blocked?: boolean;
  withdraw?: boolean;
  label: string;
  guard?: OperationGuard;
  assignment?: { employee: AccountSummary; role: Role };
  binding?: RolePermissionBinding;
}>();
const emit = defineEmits<{ close: []; reload: [saved: boolean]; result: [changed: boolean]; invalid: [reason: string] }>();
const auth = useAuthStore();
const desk = useGrantDesk();
const target = targetFor(props.path, !props.withdraw);
const title = "确认" + verbs[target.action];
const label = props.label;
const removalLabel = computed(() => {
  if (!props.binding) return label;
  const display = (item: { name: string; code: string }) =>
    item.name === item.code || !item.name.trim() ? item.code : item.name + "（" + item.code + "）";
  return display(props.binding.role) + " → " + display(props.binding.permission);
});
const start = desk.generation.value;
const lifetime = new AbortController();
const current = shallowRef<Review>();
const impact = computed(() => current.value?.preview);
const optional = ref("");
const personal = computed(() => props.assignment);
const effects = computed(() => impact.value?.warehouseImpact?.split(/(?<=。)\s+/) ?? []);
const busy = ref(false);
const checked = ref(false);
const phrase = "我已了解该风险";
const answer = ref("");
const error = ref("");
const valid = () => !lifetime.signal.aborted && start === desk.generation.value && desk.allowed(target) &&
  props.path === target.resource && !props.withdraw === target.expected && props.label === label &&
  (!props.binding || (props.binding.role.id === target.target.roleId &&
    props.binding.permission.id === target.target.permissionId)) &&
  !props.blocked && (!props.guard || props.guard.current());
const guard: OperationGuard = {
  current: valid,
  canSend: () => props.guard?.canSend?.() !== false,
  denied: () => { props.guard?.denied(); close(); }
};
const { impact: withdrawalImpact } = useOperation(valid);
const ready = computed(() => {
  if (busy.value || !valid() || !current.value || desk.blocked(target.resource) || auth.checkingAccess) return false;
  if (current.value.kind === "TEXT") return answer.value === phrase;
  return current.value.kind !== "CHECK" || checked.value;
});

function discard() {
  current.value = undefined;
  checked.value = false;
  optional.value = answer.value = "";
}
function close() {
  if (lifetime.signal.aborted) return;
  lifetime.abort();
  discard();
  emit("close");
}
watch(valid, ok => { if (!ok) close(); }, { flush: "sync" });

async function preview() {
  if (!valid() || desk.blocked(target.resource)) return close();
  try {
    const data = await auth.requests.read(target.path + (target.expected ? "/impact" : "/withdrawal"),
      lifetime.signal, false, guard);
    const next = review(data, target);
    if (next.preview && next.preview.label !== label) throw malformed();
    if (props.assignment && target.resource !== "/admin/users/" + props.assignment.employee.id +
      "/roles/" + props.assignment.role.id) throw malformed();
    if (!target.expected) {
      const path = props.path.endsWith("/status") ? props.path.slice(0, -7) + "/disable-impact" : props.path + "/removal-impact";
      const text = await withdrawalImpact(path, props.binding);
      if (valid()) optional.value = text;
    }
    if (valid()) current.value = next;
  } catch (cause) {
    if (!valid()) return;
    if (props.assignment && stoppedAssignment(cause)) {
      emit("invalid", cause.message + "请先重新核对账户状态。");
      return;
    }
    error.value = feedback(cause);
    if (cause instanceof AuthError && cause.code === "REFERENCE_GRANT_ACTIVE") void desk.load();
  }
}

async function submit() {
  const snapshot = current.value;
  if (!snapshot || !ready.value) return;
  const response = snapshot.kind === "TEXT" ? answer.value : snapshot.kind === "NONE" ? "" : snapshot.kind;
  busy.value = true;
  // 送出即销毁页面上的输入。只有尚存活的同一窗口能继续使用局部快照。
  discard();
  try {
    const final = await desk.submit(target, snapshot, response, guard, props.feedbackPanel);
    if (!valid()) return;
    if (!final || final.state !== "CLOSED") {
      close();
      desk.visible.value = true;
      return;
    }
    // 当前窗口直接交付该笔结果，避免下次办理还显示上一次的成功条。迟到结果仍由办理记录提示。
    if (desk.history.value[0]?.operationId === final.operationId) desk.notice.value = "";
    if (final.result === "CHANGED" || final.result === "UNCHANGED") emit("result", saved(final));
    else if (final.result === "SAVED") ElMessage.success(outcome(final));
    else ElMessage.warning(outcome(final));
    close();
    emit("reload", saved(final));
    await auth.refreshContext(true);
  } catch (cause) {
    if (!valid()) return;
    if (props.assignment && stoppedAssignment(cause)) {
      desk.visible.value = true;
      emit("invalid", cause.message + "请核对原办理记录和最新账户状态。");
    } else error.value = feedback(cause);
  } finally {
    busy.value = false;
  }
}
onMounted(preview);
onBeforeUnmount(() => { lifetime.abort(); discard(); });
</script>

<template>
  <el-dialog :model-value="true" :title="title" width="530px" class="admin-dialog grant-dialog" align-center
    append-to-body destroy-on-close :close-on-click-modal="false" :before-close="close">
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <p v-if="busy" role="status">正在办理，请勿重复提交。可关闭窗口，稍后到「我的授权办理」查证。</p>
    <template v-else-if="current && !target.expected">
      <strong translate="no">{{ removalLabel }}</strong>
      <p translate="no">{{ describe(target) }}</p>
      <slot :busy="busy" />
      <ul v-if="binding && optional" class="withdrawal" aria-label="解除影响" tabindex="0">
        <li v-for="(line, index) in optional.split('\n')" :key="index">{{ line }}</li>
      </ul>
      <p v-else-if="optional" class="withdrawal" tabindex="0">{{ optional }}</p>
      <p v-if="target.action === 'REVOKE_ROLE'">只解除该员工的角色分配，其他授权来源仍可能生效。</p>
    </template>
    <template v-else-if="impact">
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
      <dl v-else-if="binding" class="target">
        <dt>角色</dt>
        <dd>
          <strong>{{ binding.role.name }}</strong>
          <span v-if="!binding.role.enabled">已停用</span>
          <span translate="no" v-if="binding.role.code !== binding.role.name">{{ binding.role.code }}</span>
          <span>角色 ID {{ binding.role.id }}</span>
        </dd>
        <dt>权限</dt>
        <dd>
          <strong>{{ binding.permission.name }}</strong>
          <span translate="no" v-if="binding.permission.code !== binding.permission.name">{{ binding.permission.code }}</span>
          <span>权限 ID {{ binding.permission.id }}</span>
        </dd>
      </dl>
      <p v-else><strong>{{ impact.label }}</strong><br />{{ describe(target) }}</p>
      <p v-if="target.action === 'ASSIGN_ROLE' && !personal">只为该员工授予此角色。</p>
      <p v-if="target.action === 'ENABLE_ROLE'">启用后，符合条件的原有分配将恢复生效。</p>
      <slot :busy="busy || blocked" />
      <section v-if="binding || effects.length || current?.accountNotice" class="warehouse-effects"
        :class="{ 'personal-impact': personal && effects.length }">
        <strong>{{ binding ? '本次授权影响' : effects.length ? '仓库权限变化' : '账户权限变化' }}</strong>
        <p v-if="binding">只添加这一项权限，影响该角色的所有成员。</p>
        <ul v-if="effects.length"><li v-for="(effect, index) in effects" :key="index">{{ effect }}</li></ul>
        <p v-if="current?.accountNotice" class="account-effects">{{ current.accountNotice }}</p>
        <p v-if="target.action === 'ASSIGN_ROLE' && effects.length" class="hint">仓库范围不变。如需分配，请到「仓库授权」设置。</p>
      </section>
      <template v-if="impact.kind !== 'NONE'">
        <section class="risk" aria-label="敏感授权风险">
          <strong>{{ impact.kind === 'TEXT' ? '安全提醒 · 请核对受影响的账户' : impact.kind === 'NOTICE' ? '敏感权限提示' : '请核实账户安全' }}</strong>
          <p v-if="!binding || impact.descriptions.length !== 1 ||
            impact.descriptions[0] !== binding.permission.name + '（' + binding.permission.code + '）'">敏感权限　{{ impact.descriptions.join("、") }}</p>
          <p v-else>「{{ binding.permission.name }}」是敏感权限。</p>
          <p v-if="impact.kind === 'NOTICE'">该角色暂无成员。今后获得此角色的账户将受敏感账户保护。</p>
          <template v-else>
            <p v-if="target.action === 'ASSIGN_ROLE'">该员工的账户将受敏感账户保护，符合条件的权限将生效。</p>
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
          <el-input id="risk-text" name="risk-confirmation" spellcheck="false" v-model="answer" :disabled="busy" autocomplete="off" />
        </template>
      </template>
    </template>
    <p v-else-if="!error" role="status">正在核对授权范围…</p>
    <template #footer>
      <el-button @click="close">{{ busy || error ? '关闭' : '取消' }}</el-button>
      <el-button v-if="current" :type="!target.expected || current.kind === 'TEXT' || current.kind === 'CHECK' ? 'danger' : 'primary'"
        :disabled="!ready" :loading="busy" @click="submit">{{ title }}</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
:global(.grant-dialog .el-dialog__body) { max-height: calc(100dvh - 156px); overflow: auto; overscroll-behavior: contain; overflow-wrap: anywhere; line-height: 1.55; }
.el-button--danger {
  --el-button-hover-bg-color: var(--el-color-danger-dark-2);
  --el-button-hover-border-color: var(--el-color-danger-dark-2);
}
.el-button--danger:focus-visible { outline: 2px solid var(--el-color-primary); outline-offset: 2px; }
strong { color: var(--el-text-color-primary); font-weight: 600; }
.target { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 16px; }
dd { display: flex; flex-wrap: wrap; gap: 0 10px; align-items: baseline; }
dd span, .hint { color: var(--el-text-color-regular); font-size: 13px; }
.warehouse-effects { margin-top: 12px; border-top: 1px solid var(--el-border-color-lighter); padding-top: 10px; }
ul { list-style: disc; padding-left: 1.25em; margin: 4px 0; }
li::marker { color: var(--el-text-color-secondary); }
p + p, .risk strong + p { margin-top: 4px; }
label { display: block; margin: 14px 0 6px; }
.el-checkbox { margin-top: 12px; white-space: normal; height: auto; }
.el-checkbox :deep(.el-checkbox__label) { white-space: normal; line-height: 1.5; }
.el-alert--error { margin-bottom: 10px; }
.risk { margin-top: 12px; border-radius: 4px; padding: 10px 12px; background: var(--el-color-warning-light-9); }
.risk p { font-size: 13px; }
.withdrawal { white-space: pre-line; }
ul.withdrawal { margin-top: 8px; padding-left: 1.2em; }
.withdrawal li + li { margin-top: 4px; }
@media (max-width: 520px) {
  .target { gap: 6px 10px; }
  dd { flex-direction: column; }
  dd > * { max-width: 100%; }
}
</style>
