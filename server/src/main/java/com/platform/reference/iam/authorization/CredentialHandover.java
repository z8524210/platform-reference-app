package com.platform.reference.iam.authorization;

import java.util.Objects;
import java.util.Set;
import java.util.function.BooleanSupplier;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.user.api.command.ResetPassword;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.exception.CoreException;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

/** 重置、资格版本递增、角色授予及 Permission 审计共用一次本地提交。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class CredentialHandover {
    private final ThreadLocal<Grant> pending = new ThreadLocal<>();
    private final ObjectProvider<UserManagementService> users;
    private final TransactionTemplate transaction;

    /** User 的授权 SPI 引用本策略，调用时再取得公开服务。 */
    CredentialHandover(ObjectProvider<UserManagementService> users, PlatformTransactionManager manager) {
        this.users = users;
        this.transaction = new TransactionTemplate(manager);
    }

    /** 仅在真实重置成功后建立精确授予凭证，保留至 Permission 提交前最后一次校验。 */
    boolean assign(Grant grant, String username, String password, BooleanSupplier assign) {
        if (pending.get() != null || TransactionSynchronizationManager.isActualTransactionActive()) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        try {
            return Boolean.TRUE.equals(transaction.execute(status -> {
                var service = users.getObject();
                var target = service.findById(grant.target()).orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
                if (!target.username().equals(username)) {
                    throw new PolicyConflict("账户名与目标不符，请重新核对账户归属。");
                }
                service.resetPassword(new ResetPassword(grant.target(), password));
                pending.set(grant);
                if (!assign.getAsBoolean()) {
                    throw new PolicyConflict("已存在该角色，未修改密码。请刷新分配记录。");
                }
                return true;
            }));
        } finally {
            pending.remove();
        }
    }

    /** 精确匹配本次管理身份、目标、角色和全部权限，不能复用到其他授权。 */
    boolean matches(PermissionAuthorizationRequest request) {
        var grant = pending.get();
        return grant != null && grant.actor() == request.operatorId() && Objects.equals(grant.target(), request.subjectId())
                && Objects.equals(grant.role(), request.roleId()) && grant.codes().equals(request.affectedPermissions());
    }

    /** 仅保存不可变授权目标，不携带密码。 */
    record Grant(long actor, long target, long role, Set<String> codes) {}
}
