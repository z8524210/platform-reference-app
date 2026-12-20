package com.platform.reference.iam.authorization;

import java.util.Objects;
import java.util.concurrent.TimeUnit;
import javax.sql.DataSource;

import org.springframework.dao.QueryTimeoutException;
import org.springframework.jdbc.datasource.ConnectionHolder;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionExecution;
import org.springframework.transaction.TransactionExecutionListener;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/**
 * 对 history 和 search 查阅请求从获得读锁起计时。在线认证、核权和流水各自开启的 JDBC 事务仍独立。
 * 在绑定连接后限制本次语句等待，不改变事务归属、隔离级别或连接的会话参数。
 */
public final class GrantSearchTimeout implements TransactionExecutionListener {
    private static final long LIMIT = TimeUnit.MILLISECONDS.toNanos(3500);
    private final DataSource primary;
    private final ThreadLocal<Long> deadline = new ThreadLocal<>();

    /** @param primary 所有受控读取使用的同一主库，不能为空 */
    public GrantSearchTimeout(DataSource primary) {
        this.primary = Objects.requireNonNull(primary);
    }

    /** 必须由实际的主库事务管理器调用。装配错误时阻止 Web 启动。 */
    public void verify(PlatformTransactionManager manager) {
        if (!(manager instanceof DataSourceTransactionManager jdbc) || jdbc.getDataSource() != primary
                || !jdbc.getTransactionExecutionListeners().contains(this)) {
            throw new IllegalStateException("办理查询限时未接入当前主库事务管理器");
        }
    }

    /** 查阅入口获得读锁后、在线认证前调用，包含未协商视图的旧版续页。 */
    public void start() {
        deadline.set(System.nanoTime() + LIMIT);
    }

    /** 请求返回或失败时在同一线程释放，禁止下一个请求沿用本次限制。 */
    public void clear() {
        deadline.remove();
    }

    /** 每段工作和最终披露使用同一截止点，超时不返回部分计数。 */
    void check() {
        Long limit = deadline.get();
        if (Thread.currentThread().isInterrupted() || limit != null && limit - System.nanoTime() <= 0) {
            throw new QueryTimeoutException("办理记录查询未在限时内完成");
        }
    }

    /** 已无时间时不再申请连接。其他入口不受此监听器限制。 */
    @Override
    public void beforeBegin(TransactionExecution transaction) {
        if (deadline.get() != null) {
            check();
        }
    }

    /**
     * 申请连接后再次扣除借用时间。事务已经绑定，不在此处主动抛异常。
     * 预算用尽时将剩余时间设为零，由事务内的 JDBC 取用语句时中止并正常回滚。
     */
    @Override
    public void afterBegin(TransactionExecution transaction, Throwable failure) {
        Long limit = deadline.get();
        if (limit != null && failure == null
                && TransactionSynchronizationManager.getResource(primary) instanceof ConnectionHolder holder) {
            long remaining = TimeUnit.NANOSECONDS.toMillis(limit - System.nanoTime());
            long millis = Math.max(0, Math.min(1000, remaining));
            var existing = holder.getDeadline();
            if (existing == null || existing.getTime() - System.currentTimeMillis() > millis) {
                holder.setTimeoutInMillis(millis);
            }
        }
    }
}
