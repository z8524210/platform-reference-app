package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.stream.Collectors;

import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 在单实例请求协调范围内执行策略修改与角色授予，目录和关系始终由 Permission 维护。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class PermissionPolicyService {
    private final ManagementAuthorization authorization;
    private final PermissionManagementService management;
    private final ConfiguredPermissions configured;
    private final PermissionPolicies policies;
    private final CredentialHandover handover;
    private final TransactionTemplate transaction;

    /** 策略变更和追加审计共用主库事务。 */
    PermissionPolicyService(ManagementAuthorization authorization, PermissionManagementService management,
                            ConfiguredPermissions configured, PermissionPolicies policies,
                            CredentialHandover handover, PlatformTransactionManager manager) {
        this.authorization = authorization;
        this.management = management;
        this.configured = configured;
        this.policies = policies;
        this.handover = handover;
        this.transaction = new TransactionTemplate(manager);
    }

    /** 一次只改一个属性。使用页面原值识别并发修改，不接受强制属性或审计身份。 */
    public void update(long id, Boolean delegable, Boolean additionalSensitive, Boolean expected) {
        long actor = authorization.requireAdmin(POLICY_MANAGE);
        if ((delegable == null) == (additionalSensitive == null) || expected == null) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        String code = configured.definition(id).code();
        boolean delegation = delegable != null;
        if (delegation ? CORE.contains(code) : !QUERIES.contains(code)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        transaction.executeWithoutResult(status -> {
            var before = policies.load().require(code);
            if (expected != (delegation ? before.configuredDelegable() : before.additionalSensitive())) {
                throw new PolicyConflict("该配置已变化，请刷新后再试。");
            }
            if (Boolean.FALSE.equals(delegable)) {
                rejectBindings(code);
            }
            policies.change(actor, before, delegation, delegation ? delegable : additionalSensitive);
        });
    }

    /** 扫描所有 GLOBAL 普通角色，包括停用角色。只向策略管理者展示冲突角色及状态。 */
    private void rejectBindings(String code) {
        var conflicts = new ArrayList<String>();
        long scanned = 0;
        for (int page = 1; ; page++) {
            var roles = configured.roles(new PageRequest(page, 20));
            for (var role : roles.items()) {
                if (!ManagementAuthorization.systemRole(role)
                        && configured.permissionsOf(role.id()).stream().anyMatch(p -> code.equals(p.code()))) {
                    conflicts.add(role.name() + "（" + role.code() + "，" + (role.enabled() ? "启用" : "停用") + "）");
                }
            }
            scanned += roles.items().size();
            if (scanned == roles.totalItems()) {
                break;
            }
            if (scanned > roles.totalItems() || roles.items().isEmpty()) {
                throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
            }
        }
        if (!conflicts.isEmpty()) {
            throw new PolicyConflict("请先在角色管理中解除以下角色的权限绑定：" + String.join("、", conflicts));
        }
    }

    /** 普通授权保持原流程。敏感授权同时要求角色管理、目标读取及重置密码资格。 */
    public boolean assign(long target, long role, String username, String password) {
        long actor = authorization.requireAdmin(USER_ROLES);
        if (target <= 0 || role <= 0) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        if (actor == target) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        var snapshot = policies.load();
        var codes = configured.permissionsOf(role).stream().map(PermissionDefinition::code).collect(Collectors.toUnmodifiableSet());
        if (!codes.stream().allMatch(code -> snapshot.require(code).delegable())) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        if (codes.stream().noneMatch(code -> snapshot.require(code).sensitive())) {
            if (password != null || username != null) {
                throw new PolicyConflict("角色配置已变化，请刷新后重新授予。");
            }
            return management.assignRole(GLOBAL, target, role);
        }
        authorization.requireUserAction(UserAction.READ, target);
        authorization.requireUserAction(UserAction.RESET_PASSWORD, target);
        if (username == null || password == null) {
            throw new PolicyConflict("此角色需要核对账户归属并设置新密码后授予。");
        }
        return handover.assign(new CredentialHandover.Grant(actor, target, role, codes), username, password,
                () -> management.assignRole(GLOBAL, target, role));
    }

    /** 仅向有用户授权资格的操作者提示是否需要交接，不暴露角色权限明细。 */
    public boolean needsHandover(long role) {
        authorization.requireAdmin(USER_ROLES);
        var snapshot = policies.load();
        return configured.permissionsOf(role).stream().anyMatch(p -> snapshot.require(p.code()).sensitive());
    }
}
