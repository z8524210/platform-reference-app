package com.platform.reference.iam.authorization;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantService.Target;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 线上本人查证和办理共用的最低动作与目标校验。只查已批准动作所需的配置，不取人员资料。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class GrantOperationAccess {
    private final ManagementAuthorization authorization;
    private final ConfiguredPermissions configured;
    private final PermissionPolicies policies;

    /** 仍由 Permission 决定最终能否写入，查询或登记成功不授予任何业务权。 */
    GrantOperationAccess(ManagementAuthorization authorization, ConfiguredPermissions configured,
                         PermissionPolicies policies) {
        this.authorization = authorization;
        this.configured = configured;
        this.policies = policies;
    }

    /** 在每个入口重新校验当前全局管理身份及原动作。未授权的目标和不可披露的不存在统一拒绝。 */
    public long require(Target target) {
        String action = switch (target.action()) {
            case BIND_PERMISSION, UNBIND_PERMISSION -> ROLE_PERMISSIONS;
            case ASSIGN_ROLE, REVOKE_ROLE -> USER_ROLES;
            case ENABLE_ROLE -> ROLE_ENABLE;
            case DISABLE_ROLE -> ROLE_DISABLE;
            case ENABLE_PERMISSION, DISABLE_PERMISSION -> STATUS_MANAGE;
            default -> throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        };
        long actor = authorization.requireAdmin(action);
        try {
            if (target.subject() != null) {
                if (target.action() == PermissionAction.ASSIGN_ROLE) {
                    authorization.requireAction(USER_READ);
                }
                // 保留失效角色的撤销路径。仅核配置保护，不依赖 User 详情、批读或有效资格。
                if (target.subject() == actor || configured.rolesOf(target.subject()).stream()
                        .anyMatch(ManagementAuthorization::systemRole)) {
                    throw denied();
                }
            }
            if (target.role() != null && ManagementAuthorization.systemRole(configured.role(target.role()))) {
                throw denied();
            }
            if (target.permission() != null) {
                String code = configured.definition(target.permission()).code();
                if (target.role() == null && !STATUS_MUTABLE.contains(code)) {
                    throw denied();
                }
            }
            return actor;
        } catch (CoreException failure) {
            if (failure.errorCode() == PermissionErrorCode.NOT_FOUND) {
                throw denied();
            }
            throw failure;
        }
    }

    /** 仅对反向本人核对和登记校验委派。不扫描成员，不将可选的完整影响作为收权条件。 */
    public void requireWithdrawal(Target target) {
        require(target);
        if (target.role() == null) {
            return;
        }
        var snapshot = policies.load();
        if (target.permission() != null) {
            if (!snapshot.require(configured.definition(target.permission()).code()).delegable()) {
                throw denied();
            }
        } else if (configured.permissionsOf(target.role()).stream()
                .anyMatch(permission -> !snapshot.require(permission.code()).delegable())) {
            throw denied();
        }
    }

    /** 对外不说明未授权目标的身份、关系和保护来源。 */
    private static CoreException denied() {
        return new CoreException(PermissionErrorCode.ACCESS_DENIED);
    }
}
