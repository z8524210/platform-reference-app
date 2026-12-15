package com.platform.reference.iam.authorization;

import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import static org.assertj.core.api.Assertions.assertThat;

/** 同值请求不应产生变更回调。只有更新和审计均完成时才可等待事务提交。 */
class PermissionPolicyEventsTest {
    @Test
    void schedulesOnlyActualChanges() {
        var jdbc = new JdbcTemplate() {
            int updates;

            @Override
            public int update(String sql, Object... arguments) {
                updates++;
                return 1;
            }
        };
        var policies = new PermissionPolicies(jdbc);
        var rule = new PermissionPolicies.Rule("PRODUCT_READ", true, false);
        TransactionSynchronizationManager.initSynchronization();
        TransactionSynchronizationManager.setActualTransactionActive(true);
        try {
            policies.change(1L, rule, true, true);
            assertThat(jdbc.updates).isZero();
            assertThat(TransactionSynchronizationManager.getSynchronizations()).isEmpty();
            policies.change(1L, rule, true, false);
            assertThat(jdbc.updates).isEqualTo(2);
            assertThat(TransactionSynchronizationManager.getSynchronizations()).hasSize(1);
        } finally {
            TransactionSynchronizationManager.clear();
        }
    }
}
