package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Predicate;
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
import static com.platform.reference.iam.authorization.ManagementPermissions.USER_READ;
import static com.platform.reference.iam.authorization.ManagementPermissions.canReadDirectory;

/** 策略内部的配置关系读取。只在本包固定查询的同步调用期间授权，不向 HTTP 暴露此通道。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class ConfiguredPermissions {
    private final OperatorContext operator;
    private final ObjectProvider<PermissionManagementService> management;
    private final ThreadLocal<Read> pending = new ThreadLocal<>();
    private final ThreadLocal<Batch> currentBatch = new ThreadLocal<>();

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
        return holdings(grant(target), subjects);
    }

    /** 角色编码和启停状态以实际配置为准，不以本次新增的编码替换原配置。 */
    Map<Long, List<PermissionDefinition>> definitions(GrantService.Target target, List<Long> roles) {
        return definitions(grant(target), roles);
    }

    /** 每个游标位置单独批准，只允许读取该角色本次请求的一页。 */
    RoleMemberPage members(GrantService.Target target, long role, RoleMemberCursor after, int limit) {
        return batch(grant(target), PermissionBatchAction.ROLE_MEMBERS, List.of(role), after, limit,
                () -> management.getObject().configuredRoleMembers(GLOBAL, role, after, limit));
    }

    /** User 已返回的目录或完整列表页。只承接本页保护计算，不开放成员反查。 */
    record UserPage(ManagementAuthorization.PageAccess access, boolean full) {
        /** 取页后重核实际读取权。仅有摘要权时不能消费完整账户列表。 */
        boolean readable() {
            return full ? access.actions().contains(USER_READ) : canReadDirectory(access.actions());
        }

        /** 单独检查页面用途、原操作者及本批动作，精确参数由通用授权边界核对。 */
        private boolean allows(PermissionBatchRequest request) {
            return access.actor() == request.operatorId() && access.policies() != null && readable()
                    && (request.action() == PermissionBatchAction.SUBJECT_ROLES
                    || request.action() == PermissionBatchAction.ROLE_PERMISSIONS);
        }
    }

    /** 读取本页主体的全部配置，保留停用角色。 */
    Map<Long, List<PermissionRole>> pageHoldings(UserPage page, List<Long> subjects) {
        return holdings(page::allows, subjects);
    }

    /** 仅查询源于本页主体、需要判定敏感性的不同角色。 */
    Map<Long, List<PermissionDefinition>> pageDefinitions(UserPage page, List<Long> roles) {
        return definitions(page::allows, roles);
    }

    /** 按完整主体批同步读取，不能回退到按人查询。 */
    private Map<Long, List<PermissionRole>> holdings(Predicate<PermissionBatchRequest> purpose, List<Long> subjects) {
        var ids = List.copyOf(subjects);
        return batch(purpose, PermissionBatchAction.SUBJECT_ROLES, ids, null, 0,
                () -> management.getObject().configuredRolesBySubject(GLOBAL, ids));
    }

    /** 角色权限按授权的键序完整返回，漏键、空值和错误顺序不能解释成无敏感配置。 */
    private Map<Long, List<PermissionDefinition>> definitions(Predicate<PermissionBatchRequest> purpose, List<Long> roles) {
        var ids = List.copyOf(roles);
        var result = batch(purpose, PermissionBatchAction.ROLE_PERMISSIONS, ids, null, 0,
                () -> management.getObject().configuredPermissionsByRole(GLOBAL, ids));
        if (!ids.equals(new ArrayList<>(result.keySet()))) {
            throw GrantMembers.invalid();
        }
        for (var items : result.values()) {
            if (items == null) {
                throw GrantMembers.invalid();
            }
            long last = 0;
            for (var item : items) {
                if (item == null || item.id() <= last || item.code() == null || item.code().isBlank()) {
                    throw GrantMembers.invalid();
                }
                last = item.id();
            }
        }
        return result;
    }

    /** 授权影响仍按原资源限定批读用途，禁止用页面资格替代。 */
    private static Predicate<PermissionBatchRequest> grant(GrantService.Target target) {
        GrantResource.of(target);
        return request -> switch (target.action()) {
            case ASSIGN_ROLE, REVOKE_ROLE -> request.action() == PermissionBatchAction.ROLE_PERMISSIONS;
            case ENABLE_ROLE, DISABLE_ROLE, BIND_PERMISSION, UNBIND_PERMISSION ->
                    request.action() != PermissionBatchAction.ROLE_MEMBERS
                            || request.ids().equals(List.of(target.role()));
            case ENABLE_PERMISSION, DISABLE_PERMISSION -> true;
            default -> false;
        };
    }

    /** 一次同步授权凭据由服务端原动作和唯一的批读参数共同限定。 */
    private static final class Batch {
        final Predicate<PermissionBatchRequest> purpose;
        final PermissionBatchRequest request;
        boolean attempted;
        boolean approved;

        /** 持有不可变请求，调用完成即失效。 */
        Batch(Predicate<PermissionBatchRequest> purpose, PermissionBatchRequest request) {
            this.purpose = purpose;
            this.request = request;
        }
    }

    /** 批读期间禁止回到旧策略或递归进入写入。 */
    boolean readingBatch() {
        return currentBatch.get() != null;
    }

    /** 一批只接受一次受信同域策略回调。重复回调使整批失效。 */
    boolean approve(PermissionBatchRequest request) {
        var batch = currentBatch.get();
        if (batch == null) {
            return false;
        }
        boolean first = !batch.attempted;
        batch.attempted = true;
        batch.approved = first && batch.request.equals(request) && operator.getTenantId() == null
                && Objects.equals(operator.getUserId(), request.operatorId())
                && batch.purpose.test(request);
        return batch.approved;
    }

    /** 不允许替换实现跳过批授权直接返回空结果。正常和异常退出均在本线程销毁用途。 */
    private <T> T batch(Predicate<PermissionBatchRequest> purpose, PermissionBatchAction action, List<Long> ids,
                        RoleMemberCursor after, int limit, Supplier<T> query) {
        long actor = operator.requireUserId();
        if (actor <= 0 || operator.getTenantId() != null || pending.get() != null || readingBatch()) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        var batch = new Batch(purpose, new PermissionBatchRequest(actor, null, GLOBAL, action, ids, after, limit));
        currentBatch.set(batch);
        try {
            T result = query.get();
            if (!batch.approved || result == null) {
                throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
            }
            return result;
        } finally {
            currentBatch.remove();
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
