package com.platform.reference.iam.authorization;

import java.util.List;

import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantService.Target;

/** 方向共享同一资源占用。只有状态类动作第二键为零，域始终使用应用表内的 GLOBAL 值。 */
record GrantResource(String family, long first, long second) {
    /** 路由、登记和执行一律核对完整维度，不允许携带多余对象。 */
    static GrantResource of(Target target) {
        if (target == null || target.action() == null) {
            throw invalid();
        }
        GrantResource key = switch (target.action()) {
            case ASSIGN_ROLE, REVOKE_ROLE -> new GrantResource("SUBJECT_ROLE", id(target.subject()), id(target.role()));
            case BIND_PERMISSION, UNBIND_PERMISSION ->
                    new GrantResource("ROLE_PERMISSION", id(target.role()), id(target.permission()));
            case ENABLE_ROLE, DISABLE_ROLE -> new GrantResource("ROLE_STATUS", id(target.role()), 0);
            case ENABLE_PERMISSION, DISABLE_PERMISSION -> new GrantResource("PERMISSION_STATUS", id(target.permission()), 0);
            default -> throw invalid();
        };
        if (!key.target(target.action()).equals(target)) {
            throw invalid();
        }
        return key;
    }

    /** 从数据库的受限资源键恢复原审核对象。 */
    Target target(PermissionAction action) {
        return switch (family) {
            case "SUBJECT_ROLE" -> new Target(action, first, second, null);
            case "ROLE_PERMISSION" -> new Target(action, null, first, second);
            case "ROLE_STATUS" -> new Target(action, null, first, null);
            case "PERMISSION_STATUS" -> new Target(action, null, null, first);
            default -> throw new IllegalStateException("未知的授权办理资源");
        };
    }

    /** 协议中固定的域、资源和键顺序。 */
    List<?> tuple() {
        return List.of(0, family, first, second);
    }

    /** 授予或启用为正向，解除或停用为反向。 */
    static boolean expected(PermissionAction action) {
        return switch (action) {
            case ASSIGN_ROLE, BIND_PERMISSION, ENABLE_ROLE, ENABLE_PERMISSION -> true;
            case REVOKE_ROLE, UNBIND_PERMISSION, DISABLE_ROLE, DISABLE_PERMISSION -> false;
            default -> throw invalid();
        };
    }

    /** 规范正标识，拒绝缺项。 */
    private static long id(Long value) {
        if (value == null || value <= 0) {
            throw invalid();
        }
        return value;
    }

    /** 使用现有 400 参数错误。 */
    static CoreException invalid() {
        return new CoreException(CoreErrorCode.INVALID_ARGUMENT);
    }
}
