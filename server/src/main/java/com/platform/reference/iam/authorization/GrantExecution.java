package com.platform.reference.iam.authorization;

import java.util.Objects;
import java.util.function.Supplier;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantOperationStore.Entry;
import com.platform.reference.iam.authorization.GrantService.Target;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.iam.authorization.GrantOperationStore.storage;

/** 只把已提交受理的胜者带入授权写事务。线程状态不续期、不跨请求延用。 */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class GrantExecution {
    private final ThreadLocal<Attempt> current = new ThreadLocal<>();
    private final TransactionTemplate transaction;
    private final GrantOperationStore store;

    /** 反向写及事务结束后的查证与正向确认共用同一主库事务管理器。 */
    GrantExecution(GrantOperationStore store, PlatformTransactionManager manager) {
        this.store = store;
        transaction = new TransactionTemplate(manager);
    }

    /** 生命周期只覆盖本次同步执行。仅观察事务完成事实，绝不在提交回调中写终态。 */
    private static final class Attempt implements TransactionSynchronization {
        final Entry winner;
        boolean entered;
        int completion = STATUS_UNKNOWN;
        Entry closed;

        /** 胜者由 T2 返回，不能用回执或客户端字段构造。 */
        Attempt(Entry winner) {
            this.winner = winner;
        }

        @Override
        public void afterCompletion(int status) {
            completion = status;
        }
    }

    /** 从办理入口拒绝嵌套，即使原执行尚未进入写事务也不能开始第二次受理。 */
    void requireIdle() {
        if (current.get() != null || TransactionSynchronizationManager.isActualTransactionActive()) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
    }

    /** T2 明确提交后才可进入。正向沿用原确认事务，反向由此处开启 T3。 */
    Entry execute(Entry winner, Supplier<Boolean> business) {
        requireIdle();
        var attempt = new Attempt(winner);
        current.set(attempt);
        try {
            if (GrantResource.expected(winner.target().action())) {
                business.get();
            } else {
                transaction.execute(status -> withinTransaction(winner.target(), business));
            }
            if (attempt.completion != TransactionSynchronization.STATUS_COMMITTED || attempt.closed == null) {
                throw storage();
            }
            return attempt.closed;
        } catch (RuntimeException failure) {
            // 业务事务已退出。提交回执异常时只信新连接查到的主库事实。
            Entry actual = reconcile(attempt);
            if (actual != null && "CLOSED".equals(actual.state())) {
                return actual;
            }
            throw failure;
        } finally {
            current.remove();
        }
    }

    /** 先锁本号和资源，再执行 Permission 写入、适用确认及本号成功终态。 */
    <T> T withinTransaction(Target target, Supplier<T> write) {
        Attempt attempt = current.get();
        if (attempt == null || attempt.entered || !target.equals(attempt.winner.target())
                || !TransactionSynchronizationManager.isActualTransactionActive()
                || !TransactionSynchronizationManager.isSynchronizationActive()) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        attempt.entered = true;
        TransactionSynchronizationManager.registerSynchronization(attempt);
        Entry locked = store.find(attempt.winner.actor(), attempt.winner.id(), true);
        if (!attempt.winner.equals(locked) || !"CLAIMED".equals(locked.state())) {
            throw GrantOperationConflict.changed();
        }
        store.requireCurrent(locked);
        T result = Objects.requireNonNull(write.get());
        attempt.closed = store.finish(locked, result(target, result), "COMMIT", null);
        return result;
    }

    /** 关系变化按原布尔值报告，状态动作只表示已保存，不推断是否发生真实变更。 */
    private static String result(Target target, Object value) {
        return switch (target.action()) {
            case BIND_PERMISSION, UNBIND_PERMISSION, ASSIGN_ROLE, REVOKE_ROLE -> {
                if (!(value instanceof Boolean changed)) {
                    throw storage();
                }
                yield changed ? "CHANGED" : "UNCHANGED";
            }
            case ENABLE_ROLE, ENABLE_PERMISSION, DISABLE_PERMISSION, DISABLE_ROLE -> {
                if (!Boolean.TRUE.equals(value)) {
                    throw storage();
                }
                yield "SAVED";
            }
            default -> throw storage();
        };
    }

    /** T4 与原事务隔离。明确未进写事务或已回滚才自动封存。连接或提交未明保留占用。 */
    private Entry reconcile(Attempt attempt) {
        if (TransactionSynchronizationManager.isActualTransactionActive()) {
            throw storage();
        }
        return transaction.execute(status -> {
            Entry row = store.find(attempt.winner.actor(), attempt.winner.id(), true);
            if (row == null || !row.target().equals(attempt.winner.target())) {
                throw storage();
            }
            if (row.closed() != null) {
                return row;
            }
            if (!row.equals(attempt.winner)) {
                throw storage();
            }
            store.requireCurrent(row);
            if (!attempt.entered) {
                store.finish(row, "NOT_EXECUTED", "REJECT", null);
            } else if (attempt.completion == TransactionSynchronization.STATUS_ROLLED_BACK) {
                store.finish(row, "ROLLED_BACK", "ROLLBACK", null);
            } else {
                throw storage();
            }
            return null;
        });
    }
}
