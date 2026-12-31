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
 * 普通资料由主库的一次短事务核权，业务写不占用治理锁。
 * 其他受保护入口保留原有公平协调，尤其是授权写、账号安全和治理查证。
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

    /** 状态和本人摘要只依赖本次在线身份，不参与治理排队。Bearer 认证和控制器的本人校验仍执行。 */
    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        if (request.getHeader("Authorization") == null) {
            return true;
        }
        String path = request.getServletPath();
        return ("GET".equals(request.getMethod()) || "HEAD".equals(request.getMethod()))
                && ("/api/system/status".equals(path) || "/api/auth/me".equals(path))
                && request.getRequestURI().equals(request.getContextPath() + path);
    }

    /** 在异常和拒绝路径同样释放，不跨线程传递授权状态。 */
    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String path = request.getServletPath();
        var action = CatalogRequest.action(request);
        if (action != null) {
            try (var ignored = new CatalogRequest(action)) {
                chain.doFilter(request, response);
            }
            return;
        }
        var lock = switch (request.getMethod()) {
            case "GET", "HEAD", "OPTIONS" -> requests.readLock();
            default -> requests.writeLock();
        };
        // 所有列表续查都可能需要重核可见顺位。按号查证和写入口仍保持原约定。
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
