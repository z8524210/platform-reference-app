package com.platform.reference.iam.authorization;

import java.util.Objects;
import java.util.function.Supplier;

import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.administration.BusinessEvents;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.capability.permission.api.enums.PermissionAction.*;

/** 只在同步授权写事务内保留已核验的实际范围，直至 Permission 提交前复核完成。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class GrantConfirmation {
    private final ThreadLocal<GrantService.Scope> pending = new ThreadLocal<>();
    private final JdbcTemplate jdbc;
    private final TransactionTemplate transaction;
    private final GrantExecution execution;

    /** 与 Permission REQUIRED 写入共用主数据源及事务管理器。 */
    GrantConfirmation(JdbcTemplate jdbc, PlatformTransactionManager manager, GrantExecution execution) {
        this.jdbc = jdbc;
        this.transaction = new TransactionTemplate(manager);
        this.execution = execution;
    }

    /** 受理前与真实写入前共用的精确答案。 */
    static String answer(GrantService.Kind kind) {
        return switch (kind) {
            case NONE -> null;
            case CHECK -> "CHECK";
            case NOTICE -> "NOTICE";
            case TEXT -> "我已了解该风险";
        };
    }

    /** 普通操作不接受其他动作遗留的确认。勾选、普通提示及手输短语须逐字匹配。 */
    <T> T execute(GrantService.Scope scope, String fingerprint, String answer, Supplier<T> write) {
        var preview = scope.preview();
        String expected = answer(preview.kind());
        if (!Objects.equals(expected, answer) || !Objects.equals(preview.fingerprint(), fingerprint)) {
            BusinessEvents.record("grant", scope.target().action().name(), "confirmation-mismatch");
            throw new PolicyConflict("授权范围已变化或风险确认不匹配，请核对最新影响后重新确认。");
        }
        if (pending.get() != null || TransactionSynchronizationManager.isActualTransactionActive()) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        try {
            pending.set(scope);
            return transaction.execute(status -> execution.withinTransaction(scope.target(), () -> {
                // 关系写返回 false 代表无变化；恢复已启用状态的预览不要求确认。
                T result = Objects.requireNonNull(write.get());
                if (!Boolean.FALSE.equals(result) && expected != null) {
                    append(scope);
                    BusinessEvents.afterCommit("grant-confirmation", scope.target().action().name(), scope.actor());
                }
                return result;
            }));
        } finally {
            pending.remove();
        }
    }

    /** SPI 仅比较写锁下的事实，不在回调中写审计。恢复权限还会逐个回调包含该权限的角色。 */
    boolean matches(PermissionAuthorizationRequest request) {
        var scope = pending.get();
        if (scope == null || scope.actor() != request.operatorId()
                || !scope.codes().equals(request.affectedPermissions())) {
            return false;
        }
        var target = scope.target();
        PermissionAction action = request.action();
        boolean inRole = action == ENABLE_PERMISSION_IN_ROLE && target.action() == ENABLE_PERMISSION;
        if ((!inRole && (action != target.action() || !Objects.equals(target.role(), request.roleId())))
                || !Objects.equals(target.subject(), request.subjectId())
                || !Objects.equals(target.permission(), request.permissionId())) {
            return false;
        }
        if (action == ASSIGN_ROLE || action == ENABLE_PERMISSION) {
            return true; // 外层策略已校验单一主体或无主体的全局请求。
        }
        Long role = request.roleId();
        return role != null && scope.members().containsKey(role)
                && GrantFingerprint.members(role, request.affectedSubjects()).equals(scope.members().get(role));
    }

    /** 仅为实际变更追加一条确认事实。写入失败须连同授权关系和 Permission 审计一起回滚。 */
    private void append(GrantService.Scope scope) {
        var target = scope.target();
        var preview = scope.preview();
        int written = jdbc.update("""
                INSERT INTO reference_grant_confirmation
                    (operator_id,action,subject_id,role_id,permission_id,permission_codes,sensitive_codes,
                     account_count,effective_count,scope_hash,confirmation_type,confirmed_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP(6))
                """, scope.actor(), target.action().name(), target.subject(), target.role(), target.permission(),
                String.join(",", scope.codes().stream().sorted().toList()), String.join(",", preview.sensitive()),
                preview.accounts(), preview.effective(), preview.fingerprint(), preview.kind().name());
        if (written != 1) {
            throw new CoreException(PermissionErrorCode.STORAGE_FAILURE);
        }
    }
}
