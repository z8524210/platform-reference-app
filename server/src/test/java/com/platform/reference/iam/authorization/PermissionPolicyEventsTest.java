package com.platform.reference.iam.authorization;

import java.util.Map;

import com.platform.core.exception.CoreException;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.TransactionStatus;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.*;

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
        var policies = new PermissionPolicies(jdbc, mock(PlatformTransactionManager.class));
        var rule = new PermissionPolicies.Rule("PRODUCT_READ", true, false);
        TransactionSynchronizationManager.initSynchronization();
        TransactionSynchronizationManager.setActualTransactionActive(true);
        try {
            policies.change(1L, rule, true, true);
            assertThat(jdbc.updates).isZero();
            assertThat(TransactionSynchronizationManager.getSynchronizations()).isEmpty();
            policies.change(1L, rule, true, false);
            assertThat(jdbc.updates).isEqualTo(2);
            // 一个事务用途标记和一次提交后事件。只追加审计，不在同一事务继续办理授权。
            assertThat(TransactionSynchronizationManager.getSynchronizations()).hasSize(2);
            assertThatThrownBy(policies::loadForWrite).isInstanceOf(CoreException.class);
            assertThat(jdbc.updates).isEqualTo(2);
        } finally {
            TransactionSynchronizationManager.clear();
        }
    }

    /** 验证每次锁内策略读取都请求独立的已提交视图。反向混写也要在更新策略前拒绝。 */
    @Test
    void readsCommittedPolicyWithoutJoiningOrEditingTheOuterTransaction() {
        var jdbc = new JdbcTemplate() {
            @Override
            public int update(String sql, Object... args) {
                throw new AssertionError("混写必须在执行更新 SQL 前拒绝");
            }
        };
        var manager = mock(PlatformTransactionManager.class);
        var status = mock(TransactionStatus.class);
        when(manager.getTransaction(any())).thenAnswer(invocation -> {
            TransactionDefinition definition = invocation.getArgument(0);
            assertThat(definition.getPropagationBehavior()).isEqualTo(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
            assertThat(definition.getIsolationLevel()).isEqualTo(TransactionDefinition.ISOLATION_READ_COMMITTED);
            assertThat(definition.isReadOnly()).isFalse();
            return status;
        });
        var policies = new PermissionPolicies(jdbc, manager) {
            @Override public Snapshot load() {
                return new Snapshot(Map.of());
            }
        };
        assertThatThrownBy(policies::loadForWrite).isInstanceOf(CoreException.class);
        TransactionSynchronizationManager.initSynchronization();
        TransactionSynchronizationManager.setActualTransactionActive(true);
        try {
            for (int phase = 1; phase <= 3; phase++) {
                assertThat(policies.loadForWrite()).isNotNull();
            }
            verify(manager, times(3)).commit(status);
            assertThat(TransactionSynchronizationManager.getSynchronizations()).hasSize(1);
            var rule = new PermissionPolicies.Rule("PRODUCT_READ", true, false);
            assertThatThrownBy(() -> policies.change(1, rule, true, false)).isInstanceOf(CoreException.class);
        } finally {
            TransactionSynchronizationManager.clear();
        }
    }
}
