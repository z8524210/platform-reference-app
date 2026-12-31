package com.platform.reference.iam.authorization;

import java.util.ArrayList;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 在单实例请求协调范围内执行策略修改，目录和关系始终由 Permission 维护。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class PermissionPolicyService {
    private final ManagementAuthorization authorization;
    private final ConfiguredPermissions configured;
    private final PermissionPolicies policies;
    private final TransactionTemplate transaction;

    /** 策略变更和追加审计共用主库事务。 */
    PermissionPolicyService(ManagementAuthorization authorization,
                            ConfiguredPermissions configured, PermissionPolicies policies,
                            PlatformTransactionManager manager) {
        this.authorization = authorization;
        this.configured = configured;
        this.policies = policies;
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
        var before = policies.load().require(code);
        if (expected != (delegation ? before.configuredDelegable() : before.additionalSensitive())) {
            throw new PolicyConflict("该配置已变化，请刷新后再试。");
        }
        // 同一治理写窗口内先查绑定，避免给独立批读套一层写事务。两项原值仍同时参与更新条件。
        if (Boolean.FALSE.equals(delegable)) {
            rejectBindings(code);
        }
        transaction.executeWithoutResult(status ->
                policies.change(actor, before, delegation, delegation ? delegable : additionalSensitive));
    }

    /** 扫描所有 GLOBAL 普通角色，包括停用角色。只向策略管理者展示冲突角色及状态。 */
    private void rejectBindings(String code) {
        var conflicts = new ArrayList<String>();
        long scanned = 0;
        for (int page = 1; ; page++) {
            var roles = configured.roles(new PageRequest(page, 20));
            var ordinary = roles.items().stream().filter(role -> !ManagementAuthorization.systemRole(role)).toList();
            var definitions = configured.permissionsOf(ordinary);
            for (var role : ordinary) {
                if (definitions.get(role.id()).stream().anyMatch(p -> code.equals(p.code()))) {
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
}
