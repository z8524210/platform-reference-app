package com.platform.reference.iam.authorization;

import java.util.HashSet;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionBatchDecision;
import com.platform.capability.permission.api.dto.PermissionBatchRequest;
import com.platform.capability.permission.api.dto.PermissionDecision;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** GLOBAL 单企业管理授权。操作者按有效授权，目标按全部配置关系，二者不能混用。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class ManagementAuthorization {
    private final OperatorContext operator;
    private final ObjectProvider<PermissionEligibilityService> eligibility;
    private final ConfiguredPermissions configured;
    private final PermissionPolicies policies;
    private final GrantConfirmation confirmation;
    private final WarehouseScopeStore warehouseScopes;

    /** 资格服务延迟解析，内部关系读取有单独的精确授权边界。 */
    public ManagementAuthorization(OperatorContext operator, ObjectProvider<PermissionEligibilityService> eligibility,
                            ConfiguredPermissions configured, PermissionPolicies policies, GrantConfirmation confirmation,
                            WarehouseScopeStore warehouseScopes) {
        this.operator = operator;
        this.eligibility = eligibility;
        this.configured = configured;
        this.policies = policies;
        this.confirmation = confirmation;
        this.warehouseScopes = warehouseScopes;
    }

    /** 管理端即使操作本人也先核对动作，独立本人改密走 User 原契约。 */
    public void requireUserAction(UserAction action, Long target) {
        if (target != null && target <= 0) {
            throw new CoreException(UserErrorCode.INVALID_SUBJECT);
        }
        if (!userAllowed(operator.requireUserId(), action, target)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
    }

    /** L3 在调用查询服务前独立核对，保留权限依赖故障与 User 回调拒绝的不同语义。 */
    public void requireDirectoryRead() {
        if (!directoryReadAllowed(operator.requireUserId())) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
    }

    /** 目录只接纳与当前可信主体一致的全局身份。完整读取可查摘要，反向不成立。 */
    public boolean directoryReadAllowed(long actor) {
        return actor > 0 && Objects.equals(operator.getUserId(), actor) && operator.getTenantId() == null
                && canReadDirectory(eligibility.getObject().effectivePermissions(GLOBAL, actor));
    }

    /** 管理编辑即使指向本人仍须双权。重置与启停各自独立授权且禁止办理本人。 */
    public boolean userAllowed(long actor, UserAction action, Long target) {
        if (actor <= 0 || !Objects.equals(operator.getUserId(), actor) || operator.getTenantId() != null || action == null) {
            return false;
        }
        return switch (action) {
            case BOOTSTRAP -> false;
            case LIST -> target == null && has(USER_READ);
            case READ -> valid(target) && has(USER_READ);
            case CREATE -> target == null && has(USER_CREATE);
            case UPDATE_PROFILE -> valid(target) && has(USER_READ) && has(USER_UPDATE)
                    && (actor == target || manageable(actor, target));
            case RESTORE -> valid(target) && has(USER_RESTORE) && manageable(actor, target);
            case DISABLE -> valid(target) && has(USER_DISABLE) && manageable(actor, target);
            case RESET_PASSWORD -> valid(target) && has(USER_RESET) && manageable(actor, target);
        };
    }

    /** 只收窄用户页动作。无完整读取时不为编辑或治理读取目标关系，独立收权仍按原资格判断。 */
    public PageAccess pageAccess() {
        long actor = operator.requireUserId();
        var actions = new HashSet<>(eligibility.getObject().effectivePermissions(GLOBAL, actor));
        if (!actions.contains(USER_READ)) {
            actions.remove(USER_UPDATE);
            actions.remove(USER_ROLES);
            actions.remove(WAREHOUSE_SCOPE_MANAGE);
        } else if (actions.contains(WAREHOUSE_SCOPE_MANAGE)
                && (!actions.contains(WAREHOUSE_READ) || !warehouseScopes.hasAll(actor, false))) {
            actions.remove(WAREHOUSE_SCOPE_MANAGE);
        }
        boolean inspect = actions.contains(USER_ROLES) || actions.contains(WAREHOUSE_SCOPE_MANAGE)
                || actions.stream().anyMatch(code -> USER_WRITES.contains(code) && !USER_CREATE.equals(code));
        return new PageAccess(actor, Set.copyOf(actions), inspect && admin(), inspect ? policies.load() : null);
    }

    /** 页面资格只用于展示。写入时不复用。 */
    public record PageAccess(long actor, Set<String> actions, boolean admin, PermissionPolicies.Snapshot policies) {}

    /** 保护标志仅向同时具备完整读取和角色管理资格的系统管理人员开放。 */
    public record Options(Boolean protectedAccount, Set<String> actions) {}

    /** 按当前状态、本人限制及目标保护筛选操作；纯查询者无需读取目标关系。 */
    public Options options(PageAccess page, long target, AccountStatus status) {
        if (page.policies() == null) {
            return new Options(null, Set.of());
        }
        Protection protection = protection(target, page.policies());
        boolean self = target == page.actor();
        boolean manage = !self && protection.permits(page.admin());
        boolean roles = page.admin() && page.actions().contains(USER_ROLES);
        var actions = new HashSet<String>();
        if (manage || self) {
            actions.add(USER_UPDATE);
        }
        if (manage) {
            actions.add(USER_RESET);
            actions.add(status == AccountStatus.NORMAL ? USER_DISABLE : USER_RESTORE);
            if (roles) {
                actions.add(USER_ROLES);
            }
            if (page.admin()) {
                actions.add(WAREHOUSE_SCOPE_MANAGE);
            }
        }
        actions.retainAll(page.actions());
        return new Options(roles ? protection != Protection.ORDINARY : null, Set.copyOf(actions));
    }

    /** 只有当前全局主体的普通角色变更需要核对系统角色绑定，角色编码由应用固定。 */
    public Optional<String> affectedSubjectRoleCode(PermissionAuthorizationRequest request) {
        return trusted(request) && requiresRoleFact(request) ? Optional.of(SYSTEM_ADMIN) : Optional.empty();
    }

    /** 只接收当前受控动作的精确事实。未命中仍须逐次复核动作、本人、委派与确认范围。 */
    public PermissionDecision authorizeWithRoleFact(PermissionAuthorizationRequest request, String roleCode,
                                                    boolean matched) {
        if (!trusted(request) || !requiresRoleFact(request) || !validRoleTarget(request)
                || !SYSTEM_ADMIN.equals(roleCode) || matched) {
            return PermissionDecision.deny();
        }
        return decide(request);
    }

    /** 保留原查询、目录顶层以及系统角色逐角色例外。普通写缺少锁内事实时不得回退。 */
    public PermissionDecision authorize(PermissionAuthorizationRequest request) {
        if (!trusted(request) || requiresRoleFact(request)) {
            return PermissionDecision.deny();
        }
        return decide(request);
    }

    /** 批读不是原单项授权的扩展，仅放行当前已绑定的同域影响计算。 */
    public PermissionBatchDecision authorizeBatch(PermissionBatchRequest request) {
        return new PermissionBatchDecision(request != null && configured.approve(request), false);
    }

    /** 选码与决策各自核对同一个全局身份，选码不产生任何授权。 */
    private boolean trusted(PermissionAuthorizationRequest request) {
        return !configured.readingBatch() && request != null && request.operatorId() > 0 && request.action() != null && GLOBAL.equals(request.scope())
                && request.operatorTenantId() == null && operator.getTenantId() == null
                && Objects.equals(operator.getUserId(), request.operatorId());
    }

    /** 目录启停只有系统角色分支不检查普通角色的保护条件，其他角色一律要求限定事实。 */
    private static boolean requiresRoleFact(PermissionAuthorizationRequest request) {
        return switch (request.action()) {
            case ENABLE_ROLE, DISABLE_ROLE, BIND_PERMISSION, UNBIND_PERMISSION, ASSIGN_ROLE, REVOKE_ROLE,
                    ENABLE_PERMISSION_IN_ROLE, DISABLE_PERMISSION_IN_ROLE -> ordinaryRole(request);
            default -> false;
        };
    }

    /** 校验原请求的目标维度。目录项已失联时绑定回调没有编码，仍由 L2 按原契约报告目标缺失。 */
    private static boolean validRoleTarget(PermissionAuthorizationRequest request) {
        if (!valid(request.roleId())) {
            return false;
        }
        return switch (request.action()) {
            case ASSIGN_ROLE, REVOKE_ROLE -> valid(request.subjectId()) && request.permissionId() == null
                    && request.affectedSubjects().size() == 1 && request.affectedSubjects().contains(request.subjectId());
            case BIND_PERMISSION, UNBIND_PERMISSION, ENABLE_PERMISSION_IN_ROLE, DISABLE_PERMISSION_IN_ROLE ->
                    request.subjectId() == null && valid(request.permissionId()) && request.affectedPermissions().size() <= 1;
            case ENABLE_ROLE, DISABLE_ROLE -> request.subjectId() == null && request.permissionId() == null;
            default -> false;
        };
    }

    /** 仅在已核对可信身份及适用的锁内事实后调用。每个时点单独取操作者当前的有效权限。 */
    private PermissionDecision decide(PermissionAuthorizationRequest request) {
        if (configured.matches(request)) {
            return new PermissionDecision(true, false, false, Set.of());
        }
        boolean allowed = switch (request.action()) {
            case LIST_PERMISSIONS, READ_PERMISSION -> has(PERMISSION_READ);
            case LIST_ROLES, READ_ROLE -> has(ROLE_READ);
            case READ_ROLE_PERMISSIONS -> valid(request.roleId()) && canManage(ROLE_PERMISSIONS);
            case READ_SUBJECT_ROLES -> valid(request.subjectId()) && canManage(USER_ROLES);
            case CREATE_ROLE -> ordinaryRole(request) && canManage(ROLE_CREATE);
            case UPDATE_ROLE -> ordinaryRole(request) && canManage(ROLE_UPDATE);
            case ENABLE_ROLE -> roleChangeAllowed(request, ROLE_ENABLE);
            case DISABLE_ROLE -> roleChangeAllowed(request, ROLE_DISABLE);
            case BIND_PERMISSION, UNBIND_PERMISSION -> roleChangeAllowed(request, ROLE_PERMISSIONS);
            case ASSIGN_ROLE, REVOKE_ROLE -> (request.action() != ASSIGN_ROLE || has(USER_READ))
                    && roleChangeAllowed(request, USER_ROLES);
            case ENABLE_PERMISSION, DISABLE_PERMISSION, ENABLE_PERMISSION_IN_ROLE, DISABLE_PERMISSION_IN_ROLE ->
                    statusAllowed(request);
            default -> false;
        };
        if (!allowed) {
            return PermissionDecision.deny();
        }
        // 对扩大敏感权限的操作，还要精确匹配当前事务已校验的授权范围。
        if ((request.action() == ENABLE_PERMISSION || request.action() == ENABLE_PERMISSION_IN_ROLE)
                && !confirmation.matches(request)) {
            return PermissionDecision.deny();
        }
        boolean restoreSelf = request.action() == ENABLE_PERMISSION_IN_ROLE && SYSTEM_ADMIN.equals(request.roleCode())
                && request.affectedSubjects().contains(request.operatorId());
        var delegated = switch (request.action()) {
            case ASSIGN_ROLE, ENABLE_ROLE, BIND_PERMISSION, ENABLE_PERMISSION, ENABLE_PERMISSION_IN_ROLE ->
                    request.affectedPermissions();
            default -> Set.<String>of();
        };
        return new PermissionDecision(true, false, restoreSelf, delegated);
    }

    /** 逐角色恢复仅允许可启停动作的既有合法绑定，系统角色例外不能用于普通角色自授。 */
    private boolean statusAllowed(PermissionAuthorizationRequest request) {
        if (request.subjectId() != null || !valid(request.permissionId()) || request.affectedPermissions().size() != 1
                || !STATUS_MUTABLE.containsAll(request.affectedPermissions()) || !canManage(STATUS_MANAGE)) {
            return false;
        }
        var rule = policies.loadForWrite().require(request.affectedPermissions().iterator().next());
        if (request.action() == ENABLE_PERMISSION || request.action() == DISABLE_PERMISSION) {
            return request.roleId() == null && request.roleCode() == null && request.affectedSubjects().isEmpty();
        }
        if (!valid(request.roleId()) || !request.affectedSubjects().stream().allMatch(ManagementAuthorization::valid)) {
            return false;
        }
        if (SYSTEM_ADMIN.equals(request.roleCode())) {
            return request.affectedSubjects().contains(request.operatorId());
        }
        return ordinaryRole(request) && rule.delegable() && !request.affectedSubjects().contains(request.operatorId());
    }

    /** 写锁下的实际权限必须可委派。确认不能解除动作、配置、系统账户或自授权限制。 */
    private boolean roleChangeAllowed(PermissionAuthorizationRequest request, String action) {
        if (!ordinaryRole(request) || !valid(request.roleId()) || !canManage(action) || !safeSubjects(request)) {
            return false;
        }
        var snapshot = policies.loadForWrite();
        boolean sensitive = false;
        for (String code : request.affectedPermissions()) {
            var rule = snapshot.require(code);
            if (!rule.delegable()) {
                return false;
            }
            sensitive |= rule.sensitive();
        }
        return switch (request.action()) {
            case ASSIGN_ROLE, BIND_PERMISSION, ENABLE_ROLE -> !sensitive || confirmation.matches(request);
            default -> true;
        };
    }

    /** 锁内已排除系统管理绑定。保留对完整主体集合的合法性及本人冲突检查，不重入管理服务。 */
    private static boolean safeSubjects(PermissionAuthorizationRequest request) {
        return request.affectedSubjects().stream().allMatch(id -> valid(id) && id != request.operatorId());
    }

    /** 核心操作不能只凭动作编码或只凭角色执行。 */
    public long requireAdmin(String action) {
        if (operator.getTenantId() != null || !canManage(action)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return operator.requireUserId();
    }

    /** 检查当前 GLOBAL 动作并返回可信主体。核心操作即使经此入口也必须核验管理资格。 */
    public long requireAction(String action) {
        if (CORE.contains(action)) {
            return requireAdmin(action);
        }
        if ((!QUERIES.contains(action) && !BUSINESS_WRITES.contains(action)) || !has(action)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        return operator.requireUserId();
    }

    /** 系统资格和当前有效动作必须同时满足。 */
    public boolean canManage(String action) {
        return has(action) && admin();
    }

    /** 核对账户组合需要系统资格和完整的人员、角色及权限读取依据，无须仓库范围。 */
    boolean canInspectAccountImpact() {
        return operator.getTenantId() == null && admin()
                && eligibility.getObject().effectivePermissions(GLOBAL, operator.requireUserId())
                .containsAll(Set.of(USER_READ, ROLE_READ, PERMISSION_READ, USER_ROLES, ROLE_PERMISSIONS));
    }

    /** 仅在获准核对账户关系后追加仓库管理、查询与实际全仓范围检查。 */
    boolean canInspectWarehouseImpact(long actor) {
        return has(WAREHOUSE_SCOPE_MANAGE) && has(WAREHOUSE_READ) && warehouseScopes.hasAll(actor, false);
    }

    /** 仅当前启用的 GLOBAL 系统角色提供管理资格。 */
    private boolean admin() {
        return eligibility.getObject().effectiveRoles(GLOBAL, operator.requireUserId())
                .stream().anyMatch(role -> role.enabled() && systemRole(role));
    }

    /** 故障向调用方传播，不折算为无权限。 */
    public boolean has(String action) {
        return operator.getTenantId() == null && eligibility.getObject().hasPermission(GLOBAL, action);
    }

    /** 管理写入不复用列表读取时的权限。 */
    private boolean manageable(long actor, long target) {
        return actor != target && protection(target, policies.load()).permits(admin());
    }

    /** 配置集合取并集，任一敏感权限即保护；系统角色独立判定，完全忽略启停状态。 */
    private Protection protection(long target, PermissionPolicies.Snapshot snapshot) {
        var roles = configured.rolesOf(target);
        if (roles.stream().anyMatch(ManagementAuthorization::systemRole)) {
            return Protection.SYSTEM;
        }
        return roles.stream().flatMap(role -> configured.permissionsOf(role.id()).stream())
                .anyMatch(permission -> snapshot.require(permission.code()).sensitive())
                ? Protection.SENSITIVE : Protection.ORDINARY;
    }

    /** 仅限本次判断，不持久化目标等级。 */
    private enum Protection {
        SYSTEM, SENSITIVE, ORDINARY;

        /** 管理员可以操作其他敏感账户，系统账户始终拒绝。 */
        boolean permits(boolean admin) {
            return this == ORDINARY || (admin && this == SENSITIVE);
        }
    }

    /** 未找到角色时编码为空，不能据此放行。 */
    private static boolean ordinaryRole(PermissionAuthorizationRequest request) {
        return request.roleCode() != null && !request.roleCode().isBlank() && !SYSTEM_ADMIN.equals(request.roleCode());
    }

    /** 目标保护按已保存关系识别系统角色。 */
    static boolean systemRole(PermissionRole role) {
        return GLOBAL.equals(role.scope()) && SYSTEM_ADMIN.equals(role.code());
    }

    /** 目标标识遵守 L2 正数契约。 */
    private static boolean valid(Long id) {
        return id != null && id > 0;
    }
}
