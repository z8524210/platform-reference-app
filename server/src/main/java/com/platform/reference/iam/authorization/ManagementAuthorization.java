package com.platform.reference.iam.authorization;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionDecision;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 单企业管理策略。动作查询只取当前已提交的授权，自查有效角色不会再调用管理策略。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class ManagementAuthorization {
    private final OperatorContext operator;
    private final ObjectProvider<PermissionEligibilityService> eligibility;
    private final ObjectProvider<PermissionManagementService> management;
    private final ThreadLocal<ProtectionRead> protectionRead = new ThreadLocal<>();

    /** 延迟解析 Permission 服务，避免其构造依赖 User 或 Permission 策略时形成循环。 */
    public ManagementAuthorization(OperatorContext operator, ObjectProvider<PermissionEligibilityService> eligibility,
                                   ObjectProvider<PermissionManagementService> management) {
        this.operator = operator;
        this.eligibility = eligibility;
        this.management = management;
    }

    /** 管理端即使操作本人也先核对动作，独立的本人改密和身份查询仍走 User 原契约。 */
    public void requireUserAction(UserAction action, Long target) {
        if (target != null && target <= 0) {
            throw new CoreException(UserErrorCode.INVALID_SUBJECT);
        }
        if (!userAllowed(operator.requireUserId(), action, target)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
    }

    /** User SPI 在每次回调重新判定；Web 永远不具备首次开户资格。 */
    public boolean userAllowed(long actor, UserAction action, Long target) {
        if (!Objects.equals(operator.getUserId(), actor) || operator.getTenantId() != null || action == null) {
            return false;
        }
        return switch (action) {
            case BOOTSTRAP -> false;
            case LIST -> target == null && has(USER_READ);
            case READ -> validTarget(target) && has(USER_READ);
            case CREATE -> target == null && canManage(USER_CREATE);
            case UPDATE_PROFILE -> validTarget(target) && canManage(USER_UPDATE)
                    && (target == actor || !protectedAccount(actor, target));
            case RESTORE -> validTarget(target) && canManage(USER_RESTORE) && !protectedAccount(actor, target);
            case DISABLE -> validTarget(target) && canManage(USER_DISABLE) && !protectedAccount(actor, target);
            case RESET_PASSWORD -> validTarget(target) && target != actor && canManage(USER_RESET)
                    && !protectedAccount(actor, target);
        };
    }

    /** 只有已授权查询角色关系的管理者在用户视图中看到保护状态。 */
    public Map<Long, Boolean> visibleProtection(List<Long> targets) {
        if (targets.isEmpty() || !canManage(USER_ROLES)) {
            return Map.of();
        }
        long actor = operator.requireUserId();
        var flags = new HashMap<Long, Boolean>();
        for (long target : targets) {
            flags.put(target, protectedAccount(actor, target));
        }
        return Map.copyOf(flags);
    }

    /** 对应 Permission 的读取及写入回调；保留具体动作、精确委派范围及受影响目标。 */
    public PermissionDecision authorize(PermissionAuthorizationRequest request) {
        if (request == null || request.action() == null || !GLOBAL.equals(request.scope())
                || request.operatorTenantId() != null || operator.getTenantId() != null
                || !Objects.equals(operator.getUserId(), request.operatorId())) {
            return PermissionDecision.deny();
        }
        boolean allowed = switch (request.action()) {
            case LIST_PERMISSIONS, READ_PERMISSION -> has(PERMISSION_READ);
            case LIST_ROLES, READ_ROLE -> has(ROLE_READ);
            case READ_ROLE_PERMISSIONS -> canManage(ROLE_PERMISSIONS);
            case READ_SUBJECT_ROLES -> validTarget(request.subjectId()) && (matchesProtectionRead(request) || canManage(USER_ROLES));
            case CREATE_ROLE -> ordinaryRole(request) && canManage(ROLE_CREATE);
            case UPDATE_ROLE -> ordinaryRole(request) && canManage(ROLE_UPDATE);
            case ENABLE_ROLE -> roleChangeAllowed(request, ROLE_ENABLE);
            case DISABLE_ROLE -> roleChangeAllowed(request, ROLE_DISABLE);
            case BIND_PERMISSION, UNBIND_PERMISSION -> roleChangeAllowed(request, ROLE_PERMISSIONS);
            case ASSIGN_ROLE, REVOKE_ROLE -> validTarget(request.subjectId())
                    && request.affectedSubjects().contains(request.subjectId()) && roleChangeAllowed(request, USER_ROLES);
            default -> false;
        };
        return allowed ? new PermissionDecision(true, false, false, DELEGABLE) : PermissionDecision.deny();
    }

    /** 核对写锁下收集的配置（含停用项）、直接目标以及当前或历史持有者。 */
    private boolean roleChangeAllowed(PermissionAuthorizationRequest request, String action) {
        if (!ordinaryRole(request) || !canManage(action) || !DELEGABLE.containsAll(request.affectedPermissions())
                || request.affectedSubjects().contains(request.operatorId())) {
            return false;
        }
        return request.affectedSubjects().stream().noneMatch(id -> protectedAccount(request.operatorId(), id));
    }

    /** 业务编码不可变。SQL 初始化预留系统角色，缺失或未知角色也不能通过写入判断。 */
    private static boolean ordinaryRole(PermissionAuthorizationRequest request) {
        return request.roleCode() != null && !SYSTEM_ADMIN.equals(request.roleCode());
    }

    /** 有效系统角色只表示具备管理资格，动作权限仍逐次从权威库核对。 */
    private boolean canManage(String action) {
        return has(action) && eligibility.getObject().effectiveRoles(GLOBAL, operator.requireUserId())
                .stream().anyMatch(role -> role.enabled() && systemRole(role));
    }

    /** 要求当前全局主体拥有精确权限；权威故障按公开异常向外传播。 */
    private boolean has(String action) {
        return eligibility.getObject().hasPermission(GLOBAL, action);
    }

    /** 保护由实际保存的角色关系决定，角色停用或主体资格失效均不能移除保护。 */
    private boolean protectedAccount(long actor, long target) {
        // 只为此次同步、精确目标的 subjectRoles 管理读提供访问，避免借保护检查扩大关系查询权限。
        protectionRead.set(new ProtectionRead(actor, target));
        try {
            return management.getObject().subjectRoles(GLOBAL, target).stream().anyMatch(ManagementAuthorization::systemRole);
        } finally {
            protectionRead.remove();
        }
    }

    /** 命中专用保护查询时直接返回该读授权，不进入任何新的角色关系查询。 */
    private boolean matchesProtectionRead(PermissionAuthorizationRequest request) {
        var read = protectionRead.get();
        return read != null && read.actor() == request.operatorId() && Objects.equals(request.subjectId(), read.target());
    }

    /** 限定唯一的 GLOBAL 系统角色编码；启用状态只由有效角色查询解释。 */
    private static boolean systemRole(PermissionRole role) {
        return GLOBAL.equals(role.scope()) && SYSTEM_ADMIN.equals(role.code());
    }

    /** 目标标识遵守 L2 正数契约。 */
    private static boolean validTarget(Long target) {
        return target != null && target > 0;
    }

    /** 绑定本次纯读取的操作者和目标，不跨请求保存身份或授权结果。 */
    private record ProtectionRead(long actor, long target) {}
}
