package com.platform.reference.iam.authorization;

import java.util.HashMap;
import java.util.Map;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.administration.BusinessEvents;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 读取本版本的完整策略。仅访问 L3 表；未知、缺项或非法标志均为权威数据故障。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public class PermissionPolicies {
    private final JdbcTemplate jdbc;
    private final TransactionTemplate committedRead;

    /** 保持主库读写连接模式。写回调只短暂借用独立连接，不在该连接上访问 Permission 锁定的关系。 */
    public PermissionPolicies(JdbcTemplate jdbc, PlatformTransactionManager manager) {
        this.jdbc = jdbc;
        this.committedRead = new TransactionTemplate(manager);
        this.committedRead.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        this.committedRead.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
    }

    /** 每次回调重取已提交策略，避免复用办理事务早先建立的可重复读快照。 */
    Snapshot loadForWrite() {
        PolicyUse.GRANT.claim();
        return committedRead.execute(status -> load());
    }

    /** 用同步标记区分同一事务的授权和策略编辑。标记随实际事务挂起、恢复和清理，不保存决策。 */
    private enum PolicyUse implements TransactionSynchronization {
        GRANT, EDIT;

        /** 编辑和授权混用时，独立查询会遗漏本事务的策略写入，必须在第二种用途生效前阻断。 */
        void claim() {
            if (!TransactionSynchronizationManager.isActualTransactionActive()
                    || !TransactionSynchronizationManager.isSynchronizationActive()) {
                throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
            }
            var synchronizations = TransactionSynchronizationManager.getSynchronizations();
            if (synchronizations.contains(this == GRANT ? EDIT : GRANT)) {
                throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
            }
            if (!synchronizations.contains(this)) {
                TransactionSynchronizationManager.registerSynchronization(this);
            }
        }
    }

    /** 每次判定重新加载完整目录，不跨请求或授权回调缓存。 */
    public Snapshot load() {
        var rows = new HashMap<String, Rule>();
        jdbc.query("SELECT permission_code, delegable, additional_sensitive FROM reference_permission_policy",
                result -> {
                    String code = result.getString(1);
                    var rule = new Rule(code, flag(result.getObject(2, Integer.class)),
                            flag(result.getObject(3, Integer.class)));
                    if (rows.put(code, rule) != null) {
                        throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
                    }
                });
        if (rows.size() != BUSINESS_WRITES.size() + QUERIES.size() + CORE.size()
                || !rows.keySet().containsAll(BUSINESS_WRITES) || !rows.keySet().containsAll(QUERIES)
                || !rows.keySet().containsAll(CORE)) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        return new Snapshot(Map.copyOf(rows));
    }

    /** 避免 JDBC 把损坏的非零值直接映射为 true。 */
    private static boolean flag(Integer value) {
        if (value == null || (value != 0 && value != 1)) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        return value == 1;
    }

    /** 单次判定使用的不可变策略集。 */
    public record Snapshot(Map<String, Rule> rules) {
        /** 未知配置不能按普通账户或可分配项处理。 */
        public Rule require(String code) {
            Rule rule = rules.get(code);
            if (rule == null) {
                throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
            }
            return rule;
        }
    }

    /** 原始配置与系统约束分别保留，审计使用真实存储值。 */
    public record Rule(String code, boolean configuredDelegable, boolean additionalSensitive) {
        /** 系统禁止优先。 */
        public boolean delegable() {
            return !CORE.contains(code) && configuredDelegable;
        }

        /** 强制保护不依赖策略中的附加标志。 */
        public boolean sensitive() {
            return !QUERIES.contains(code) || additionalSensitive;
        }
    }

    /** 调用方持有本次业务事务；按原值更新单一属性，审计失败必须中止同一事务。 */
    void change(long actor, Rule before, boolean delegation, boolean value) {
        String attribute = delegation ? "delegable" : "additional_sensitive";
        boolean old = delegation ? before.configuredDelegable() : before.additionalSensitive();
        if (old == value) {
            return;
        }
        PolicyUse.EDIT.claim();
        int changed = jdbc.update("""
                UPDATE reference_permission_policy
                   SET delegable=?, additional_sensitive=?, update_time=CURRENT_TIMESTAMP(6), update_by=?
                 WHERE permission_code=? AND delegable=? AND additional_sensitive=?
                """, delegation ? value : before.configuredDelegable(), delegation ? before.additionalSensitive() : value,
                actor, before.code(), before.configuredDelegable(), before.additionalSensitive());
        if (changed != 1) {
            throw new PolicyConflict("策略已变化，请刷新后重新核对。");
        }
        if (jdbc.update("""
                INSERT INTO reference_permission_policy_audit
                    (permission_code,attribute,old_value,new_value,operator_id,changed_at)
                SELECT permission_code,?,?,?,?,update_time FROM reference_permission_policy WHERE permission_code=?
                """, attribute, old, value, actor, before.code()) != 1) {
            throw new CoreException(PermissionErrorCode.STORAGE_FAILURE);
        }
        BusinessEvents.afterCommit("policy", delegation ? "delegable" : "sensitive", actor);
    }
}
