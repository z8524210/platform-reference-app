package com.platform.reference.iam.authorization;

import java.util.HashSet;
import java.util.Objects;
import java.util.Set;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionDecision;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.dto.UserProfile;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.capability.user.api.service.UserManagementService;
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
    private final ThreadLocal<ProfileRead> profileRead = new ThreadLocal<>();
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

    /** User 回调重新判定；仅本人普通资料允许走本人分支，禁止管理重置或停用本人。 */
    public boolean userAllowed(long actor, UserAction action, Long target) {
        if (actor <= 0 || !Objects.equals(operator.getUserId(), actor) || operator.getTenantId() != null || action == null) {
            return false;
        }
        return switch (action) {
            case BOOTSTRAP -> false;
            case LIST -> target == null && has(USER_READ);
            case READ -> valid(target) && (new ProfileRead(actor, target).equals(profileRead.get()) || has(USER_READ));
            case CREATE -> target == null && has(USER_CREATE);
            case UPDATE_PROFILE -> valid(target) && has(USER_UPDATE) && (actor == target || manageable(actor, target));
            case RESTORE -> valid(target) && has(USER_RESTORE) && manageable(actor, target);
            case DISABLE -> valid(target) && has(USER_DISABLE) && manageable(actor, target);
            case RESET_PASSWORD -> valid(target) && has(USER_RESET) && manageable(actor, target);
        };
    }

    /** 完整替换前只为已获准的资料更新读取当前快照，不增加对外详情权限。 */
    public UserProfile profileForUpdate(UserManagementService users, long target) {
        requireUserAction(UserAction.UPDATE_PROFILE, target);
        profileRead.set(new ProfileRead(operator.requireUserId(), target));
        try {
            return users.findById(target).map(UserAccount::profile)
                    .orElseThrow(() -> new CoreException(UserErrorCode.ACCOUNT_UNAVAILABLE));
        } finally {
            profileRead.remove();
        }
    }

    /** 仅绑定本次更新的操作者和目标。 */
    private record ProfileRead(long actor, long target) {}

    /** 单页共用本人的有效权限及策略快照，不向普通用户返回角色或具体敏感原因。 */
    public PageAccess pageAccess() {
        long actor = operator.requireUserId();
        var actions = eligibility.getObject().effectivePermissions(GLOBAL, actor);
        if (actions.contains(WAREHOUSE_SCOPE_MANAGE)
                && (!actions.contains(WAREHOUSE_READ) || !actions.contains(USER_READ) || !warehouseScopes.hasAll(actor, false))) {
            actions = new HashSet<>(actions);
            actions.remove(WAREHOUSE_SCOPE_MANAGE);
        }
        boolean inspect = actions.contains(USER_ROLES) || actions.contains(WAREHOUSE_SCOPE_MANAGE)
                || actions.stream().anyMatch(code -> USER_WRITES.contains(code) && !USER_CREATE.equals(code));
        return new PageAccess(actor, Set.copyOf(actions), inspect && admin(), inspect ? policies.load() : null);
    }

    /** 页面资格只用于展示。写入时不复用。 */
    public record PageAccess(long actor, Set<String> actions, boolean admin, PermissionPolicies.Snapshot policies) {}

    /** 保护标志只向有角色管理资格的人员开放，其他人仅收到可执行动作。 */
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

    /** 查询仅授予所需操作；写入按回调中的真实角色、权限及持有者分别判定。 */
    public PermissionDecision authorize(PermissionAuthorizationRequest request) {
        if (request == null || request.operatorId() <= 0 || request.action() == null || !GLOBAL.equals(request.scope())
                || request.operatorTenantId() != null || operator.getTenantId() != null
                || !Objects.equals(operator.getUserId(), request.operatorId())) {
            return PermissionDecision.deny();
        }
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
            case ASSIGN_ROLE, REVOKE_ROLE -> valid(request.subjectId()) && request.affectedSubjects().size() == 1
                    && request.affectedSubjects().contains(request.subjectId()) && roleChangeAllowed(request, USER_ROLES);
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
        var rule = policies.load().require(request.affectedPermissions().iterator().next());
        if (request.action() == ENABLE_PERMISSION || request.action() == DISABLE_PERMISSION) {
            return request.roleId() == null && request.roleCode() == null && request.affectedSubjects().isEmpty();
        }
        if (!valid(request.roleId())) {
            return false;
        }
        if (SYSTEM_ADMIN.equals(request.roleCode())) {
            return request.affectedSubjects().contains(request.operatorId());
        }
        return ordinaryRole(request) && rule.delegable() && safeSubjects(request);
    }

    /** 写锁下的实际权限必须可委派。确认不能解除动作、配置、系统账户或自授权限制。 */
    private boolean roleChangeAllowed(PermissionAuthorizationRequest request, String action) {
        if (!ordinaryRole(request) || !valid(request.roleId()) || !canManage(action) || !safeSubjects(request)) {
            return false;
        }
        var snapshot = policies.load();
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

    /** 普通角色变更不能影响本人或任何系统管理账户。 */
    private boolean safeSubjects(PermissionAuthorizationRequest request) {
        return !request.affectedSubjects().contains(request.operatorId())
                && request.affectedSubjects().stream().allMatch(id -> valid(id)
                && configured.rolesOf(id).stream().noneMatch(ManagementAuthorization::systemRole));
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

    /** 跨角色查看建档影响须同时获准核对成员、权限及仓库范围。 */
    boolean canInspectWarehouseImpact(long actor) {
        return canManage(WAREHOUSE_SCOPE_MANAGE) && has(WAREHOUSE_READ) && has(USER_READ) && has(ROLE_READ)
                && has(PERMISSION_READ) && has(USER_ROLES) && has(ROLE_PERMISSIONS)
                && warehouseScopes.hasAll(actor, false);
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
        return request.roleCode() != null && !SYSTEM_ADMIN.equals(request.roleCode());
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
