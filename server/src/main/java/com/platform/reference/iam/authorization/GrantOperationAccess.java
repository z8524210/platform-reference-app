package com.platform.reference.iam.authorization;

import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionScope;
import com.platform.capability.permission.api.dto.PermissionRole;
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
final class GrantOperationAccess {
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
    long require(Target target) {
        return inspect(target).actor();
    }

    /** 登记仅投影当次已获准核对的目录字段。旧登记键复用时不重写。 */
    record Snapshot(long actor, String roleName, String roleCode, String permissionName, String permissionCode) {
        @Override public String toString() {
            return "Snapshot[redacted]";
        }
    }

    /** 列表重用与单号查证相同的动作映射，不能以页面可见性替代。 */
    static String requiredAction(PermissionAction action) {
        return switch (action) {
            case BIND_PERMISSION, UNBIND_PERMISSION -> ROLE_PERMISSIONS;
            case ASSIGN_ROLE, REVOKE_ROLE -> USER_ROLES;
            case ENABLE_ROLE -> ROLE_ENABLE;
            case DISABLE_ROLE -> ROLE_DISABLE;
            case ENABLE_PERMISSION, DISABLE_PERMISSION -> STATUS_MANAGE;
            default -> throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        };
    }

    /** 仅本次列表有效，不参与按号查证、签发、受理或停止。 */
    GrantHistoryAccess history(long actor) {
        return authorization.history(actor);
    }

    /** 校验当次访问并同时取得不可由前端指定的登记信息。 */
    private Snapshot inspect(Target target) {
        if (target.action() == PermissionAction.ASSIGN_ROLE) {
            authorization.prepareActions(java.util.Set.of(USER_ROLES, USER_READ));
        }
        long actor = authorization.requireAdmin(requiredAction(target.action()));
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
            PermissionRole role = target.role() == null ? null : configured.role(target.role());
            if (role != null && (role.id() != target.role() || !PermissionScope.GLOBAL.equals(role.scope()))) {
                throw GrantOperationStore.storage();
            }
            if (role != null && ManagementAuthorization.systemRole(role)) {
                throw denied();
            }
            PermissionDefinition permission = target.permission() == null ? null : configured.definition(target.permission());
            if (permission != null && role == null && !STATUS_MUTABLE.contains(permission.code())) {
                throw denied();
            }
            return new Snapshot(actor, role == null ? null : role.name(), role == null ? null : role.code(),
                    permission == null ? null : permission.name(), permission == null ? null : permission.code());
        } catch (CoreException failure) {
            if (failure.errorCode() == PermissionErrorCode.NOT_FOUND) {
                throw denied();
            }
            throw failure;
        }
    }

    /** 预览收权与登记都要核对可委派性。复用本次取得的目录项，不以可选的完整影响作为收权条件。 */
    Snapshot application(Target target) {
        var result = inspect(target);
        if (GrantResource.expected(target.action()) || target.role() == null) {
            return result;
        }
        var snapshot = policies.load();
        if (target.permission() != null) {
            if (!snapshot.require(result.permissionCode()).delegable()) {
                throw denied();
            }
        } else if (configured.permissionsOf(target.role()).stream()
                .anyMatch(permission -> !snapshot.require(permission.code()).delegable())) {
            throw denied();
        }
        return result;
    }

    /** 对外不说明未授权目标的身份、关系和保护来源。 */
    private static CoreException denied() {
        return new CoreException(PermissionErrorCode.ACCESS_DENIED);
    }
}
