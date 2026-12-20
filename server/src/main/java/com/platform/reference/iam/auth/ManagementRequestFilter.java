package com.platform.reference.iam.auth;

import java.io.IOException;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.locks.ReentrantReadWriteLock;

import com.platform.reference.iam.authorization.GrantSearchTimeout;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * 单实例同步 Servlet 入口。必须先取得锁再做 Bearer 在线认证，否则旧请求等待账户变更提交后可能沿用旧身份。
 * 读请求共享，修改独占至业务事务完成。无 Bearer 的登录和刷新由 Auth 维护版本，每次使用仍需在线校验。
 */
final class ManagementRequestFilter extends OncePerRequestFilter {
    private static final Logger TIMING = LoggerFactory.getLogger(ManagementRequestFilter.class);
    private final AtomicLong sequence = new AtomicLong();
    private final ReentrantReadWriteLock requests = new ReentrantReadWriteLock(true);
    private final GrantSearchTimeout searchTimeout;

    /** 与主库事务管理器注册的监听器共用同一实例，确保借用连接时仍能取得本次请求的截止点。 */
    ManagementRequestFilter(GrantSearchTimeout searchTimeout) {
        this.searchTimeout = searchTimeout;
    }

    /** 当前资源服务只接受 Authorization 请求头；未携带身份的请求不能执行管理操作。 */
    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return request.getHeader("Authorization") == null;
    }

    /** 在异常和拒绝路径同样释放，不跨线程传递授权状态。 */
    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        var lock = switch (request.getMethod()) {
            case "GET", "HEAD", "OPTIONS" -> requests.readLock();
            default -> requests.writeLock();
        };
        // 所有列表续查都可能需要重核可见顺位。按号查证和写入口仍保持原约定。
        String path = request.getServletPath();
        boolean search = ("GET".equals(request.getMethod()) || "HEAD".equals(request.getMethod()))
                && ("/api/admin/grants/v1/operations/search".equals(path)
                    || "/api/admin/grants/v1/operations/history".equals(path));
        long id = TIMING.isDebugEnabled() ? sequence.incrementAndGet() : 0L;
        String mode = lock == requests.readLock() ? "R" : "W";
        trace(id, "enter", mode, System.nanoTime());
        lock.lock();
        try {
            trace(id, "acquired", mode, System.nanoTime());
            if (search) {
                searchTimeout.start();
            }
            chain.doFilter(request, response);
        } finally {
            if (search) {
                searchTimeout.clear();
            }
            long end = System.nanoTime();
            lock.unlock();
            trace(id, "released", mode, end);
        }
    }

    /** 诊断仅使用进程内序号和单调时钟。结束点取在解锁前，日志失败不得改变授权结果。 */
    private static void trace(long id, String event, String mode, long nanos) {
        if (id != 0) {
            try {
                TIMING.debug("grant-lock id={} event={} t={} mode={}", id, event, nanos, mode);
            } catch (RuntimeException ignored) {
                // 无法记录时让测量方判为缺证，不向异常的日志后端重复写入。
            }
        }
    }
}
