package com.platform.reference.iam.authorization;

import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Supplier;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionBatchRequest;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.dto.RoleMemberCursor;
import com.platform.capability.permission.api.dto.RoleMemberPage;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.enums.PermissionBatchAction;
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
    private final ThreadLocal<Batch> impact = new ThreadLocal<>();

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

    /** 仅在已准予原管理动作后复核其精确角色，不能借此开放角色目录。 */
    PermissionRole role(long id) {
        return read(READ_ROLE, null, id, null, () -> management.getObject().role(GLOBAL, id))
                .orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
    }

    /** 定位已获授权的策略或授权操作的精确目录项。 */
    PermissionDefinition definition(long id) {
        return read(READ_PERMISSION, null, null, id, () -> management.getObject().permission(id))
                .orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
    }

    /** 仅为已通过管理动作核验的影响复算读取当前批次的完整归属。 */
    Map<Long, List<PermissionRole>> holdings(GrantService.Target target, List<Long> subjects) {
        var ids = List.copyOf(subjects);
        return batch(target, PermissionBatchAction.SUBJECT_ROLES, ids, null, 0,
                () -> management.getObject().configuredRolesBySubject(GLOBAL, ids));
    }

    /** 角色编码和启停状态以实际配置为准，不以本次新增的编码替换原配置。 */
    Map<Long, List<PermissionDefinition>> definitions(GrantService.Target target, List<Long> roles) {
        var ids = List.copyOf(roles);
        return batch(target, PermissionBatchAction.ROLE_PERMISSIONS, ids, null, 0,
                () -> management.getObject().configuredPermissionsByRole(GLOBAL, ids));
    }

    /** 每个游标位置单独批准，只允许读取该角色本次请求的一页。 */
    RoleMemberPage members(GrantService.Target target, long role, RoleMemberCursor after, int limit) {
        return batch(target, PermissionBatchAction.ROLE_MEMBERS, List.of(role), after, limit,
                () -> management.getObject().configuredRoleMembers(GLOBAL, role, after, limit));
    }

    /** 一次同步授权凭据由服务端原动作和唯一的批读参数共同限定。 */
    private static final class Batch {
        final GrantService.Target target;
        final PermissionBatchRequest request;
        boolean attempted;
        boolean approved;

        /** 持有不可变请求，调用完成即失效。 */
        Batch(GrantService.Target target, PermissionBatchRequest request) {
            this.target = target;
            this.request = request;
        }
    }

    /** 影响读取期间禁止回到旧策略或递归进入写入。 */
    boolean readingBatch() {
        return impact.get() != null;
    }

    /** 一批只接受一次受信同域策略回调。重复回调使整批失效。 */
    boolean approve(PermissionBatchRequest request) {
        var batch = impact.get();
        if (batch == null) {
            return false;
        }
        boolean first = !batch.attempted;
        batch.attempted = true;
        batch.approved = first && batch.request.equals(request) && operator.getTenantId() == null
                && Objects.equals(operator.getUserId(), request.operatorId())
                && switch (batch.target.action()) {
                    case ASSIGN_ROLE, REVOKE_ROLE -> request.action() == PermissionBatchAction.ROLE_PERMISSIONS;
                    case ENABLE_ROLE, DISABLE_ROLE, BIND_PERMISSION, UNBIND_PERMISSION ->
                            request.action() != PermissionBatchAction.ROLE_MEMBERS
                                    || request.ids().equals(List.of(batch.target.role()));
                    case ENABLE_PERMISSION, DISABLE_PERMISSION -> true;
                    default -> false;
                };
        return batch.approved;
    }

    /** 不允许替换实现跳过批授权直接返回空结果。正常和异常退出均在本线程销毁用途。 */
    private <T> T batch(GrantService.Target target, PermissionBatchAction action, List<Long> ids,
                        RoleMemberCursor after, int limit, Supplier<T> query) {
        long actor = operator.requireUserId();
        if (actor <= 0 || operator.getTenantId() != null || pending.get() != null || readingBatch()) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        GrantResource.of(target);
        var batch = new Batch(target, new PermissionBatchRequest(actor, null, GLOBAL, action, ids, after, limit));
        impact.set(batch);
        try {
            T result = query.get();
            if (!batch.approved || result == null) {
                throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
            }
            return result;
        } finally {
            impact.remove();
        }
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
        if (pending.get() != null || readingBatch()) {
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
