package com.platform.reference.iam.authorization;

import java.util.List;
import java.util.Objects;
import java.util.function.Supplier;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;

/** 策略内部的配置关系读取。只在本包固定查询的同步调用期间授权，不向 HTTP 暴露此通道。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class ConfiguredPermissions {
    private final OperatorContext operator;
    private final ObjectProvider<PermissionManagementService> management;
    private final ThreadLocal<Read> pending = new ThreadLocal<>();

    /** 延迟取得已装配本策略的 Permission 服务。 */
    ConfiguredPermissions(OperatorContext operator, ObjectProvider<PermissionManagementService> management) {
        this.operator = operator;
        this.management = management;
    }

    /** 保留停用角色及历史关系。 */
    List<PermissionRole> rolesOf(long subject) {
        return read(READ_SUBJECT_ROLES, subject, null, null, () -> management.getObject().subjectRoles(GLOBAL, subject));
    }

    /** 保留停用编码，不能据此推断当前有效动作。 */
    List<PermissionDefinition> permissionsOf(long role) {
        return read(READ_ROLE_PERMISSIONS, null, role, null, () -> management.getObject().rolePermissions(GLOBAL, role));
    }

    /** 仅供已授权的策略变更扫描普通角色冲突。 */
    PageResult<PermissionRole> roles(PageRequest page) {
        return read(LIST_ROLES, null, null, null, () -> management.getObject().roles(GLOBAL, page));
    }

    /** 定位已获授权的策略修改目标。 */
    PermissionDefinition definition(long id) {
        return read(READ_PERMISSION, null, null, id, () -> management.getObject().permission(id))
                .orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
    }

    /** 仅匹配同一可信身份、动作及完整目标；外层已核实 GLOBAL。 */
    boolean matches(PermissionAuthorizationRequest request) {
        var read = pending.get();
        return read != null && read.actor == request.operatorId() && read.action == request.action()
                && Objects.equals(read.subject, request.subjectId()) && Objects.equals(read.role, request.roleId())
                && Objects.equals(read.permission, request.permissionId()) && request.affectedPermissions().isEmpty()
                && request.affectedSubjects().isEmpty() && request.roleCode() == null;
    }

    /** 二次进入内部读说明授权发生递归，必须中止；正常返回和异常均清空线程状态。 */
    private <T> T read(PermissionAction action, Long subject, Long role, Long permission, Supplier<T> query) {
        if (pending.get() != null) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        pending.set(new Read(operator.requireUserId(), action, subject, role, permission));
        try {
            return query.get();
        } finally {
            pending.remove();
        }
    }

    /** 空目标表示该动作无此维度，不是通配。 */
    private record Read(long actor, PermissionAction action, Long subject, Long role, Long permission) {}
}
