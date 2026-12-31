package com.platform.reference.iam.auth;

import java.io.IOException;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.locks.ReentrantReadWriteLock;

import com.platform.reference.iam.authorization.GrantSearchTimeout;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.filter.OncePerRequestFilter;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.servlet.HandlerMapping;
import org.springframework.web.servlet.mvc.method.annotation.RequestMappingHandlerMapping;
import org.springframework.web.util.ServletRequestPathUtils;

import static com.platform.reference.iam.authorization.ManagementPermissions.WAREHOUSE_CREATE;
import static com.platform.reference.iam.authorization.ManagementPermissions.WAREHOUSE_UPDATE;

/**
 * 普通资料由主库的一次短事务核权，业务写不占用治理锁。
 * 其他受保护入口保留原有公平协调，尤其是授权写、账号安全和治理查证。
 */
final class ManagementRequestFilter extends OncePerRequestFilter {
    private static final Logger TIMING = LoggerFactory.getLogger(ManagementRequestFilter.class);
    private final AtomicLong sequence = new AtomicLong();
    private final ReentrantReadWriteLock requests = new ReentrantReadWriteLock(true);
    private final GrantSearchTimeout searchTimeout;
    private final RequestMappingHandlerMapping routes;

    /** 与主库事务管理器注册的监听器共用同一实例，确保借用连接时仍能取得本次请求的截止点。 */
    ManagementRequestFilter(GrantSearchTimeout searchTimeout, RequestMappingHandlerMapping routes) {
        this.searchTimeout = searchTimeout;
        this.routes = routes;
    }

    /** 状态和本人摘要只依赖本次在线身份，不参与治理排队。Bearer 认证和控制器的本人校验仍执行。 */
    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return !controlled(request);
    }

    /** 公开的无令牌入口、身份摘要与系统状态不使用动作许可。 */
    static boolean controlled(HttpServletRequest request) {
        if (request.getHeader("Authorization") == null) {
            return false;
        }
        String path = request.getRequestURI().substring(request.getContextPath().length());
        return !(("GET".equals(request.getMethod()) || "HEAD".equals(request.getMethod()))
                && ("/api/system/status".equals(path) || "/api/auth/me".equals(path)));
    }

    /** 在异常和拒绝路径同样释放，不跨线程传递授权状态。 */
    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        HandlerMethod handler = endpoint(request);
        if (handler == null) {
            // 交由 Security、MVC 处理未认证、未找到和方法不符，不对未知入口发资格或占写锁。
            chain.doFilter(request, response);
            return;
        }
        var mapping = handler.getMethodAnnotation(RequestMapping.class);
        var owner = handler.getBeanType().getAnnotation(RequestMapping.class);
        String action = mapping == null ? "" : mapping.name();
        if (owner == null || !CatalogRequest.MANAGEMENT.equals(owner.name())) {
            var variables = (Map<?, ?>) request.getAttribute(HandlerMapping.URI_TEMPLATE_VARIABLES_ATTRIBUTE);
            String id = variables == null ? null : (String) variables.get("id");
            if (CatalogRequest.WAREHOUSE_CHOICES.equals(action)) {
                id = request.getParameter("warehouseId");
                if (id != null && id.isEmpty()) {
                    id = null;
                }
                action = id == null ? WAREHOUSE_CREATE : WAREHOUSE_UPDATE;
            }
            if (action.isEmpty()) {
                chain.doFilter(request, response);
                return;
            }
            try (var ignored = new CatalogRequest(handler.getMethod(), action, id)) {
                chain.doFilter(request, response);
            }
            return;
        }
        boolean search = CatalogRequest.HISTORY.equals(action);
        var lock = switch (request.getMethod()) {
            case "GET", "HEAD", "OPTIONS" -> requests.readLock();
            default -> CatalogRequest.SHARED.equals(action) ? requests.readLock() : requests.writeLock();
        };
        long id = TIMING.isDebugEnabled() ? sequence.incrementAndGet() : 0L;
        String mode = lock == requests.readLock() ? "R" : "W";
        trace(id, "enter", mode, System.nanoTime());
        lock.lock();
        try (var ignored = new CatalogRequest(handler.getMethod(), null, null)) {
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

    /** 复用 MVC 的真实方法和路径条件。映射错误留给正式派发处理，已知控制器还须通过方法匹配。 */
    private HandlerMethod endpoint(HttpServletRequest request) throws ServletException {
        if (!ServletRequestPathUtils.hasParsedRequestPath(request)) {
            ServletRequestPathUtils.parseAndCache(request);
        }
        try {
            var chain = routes.getHandler(request);
            return chain != null && chain.getHandler() instanceof HandlerMethod method ? method : null;
        } catch (ServletException mismatch) {
            return null;
        } catch (Exception failure) {
            throw new ServletException("无法确定本次办理入口", failure);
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
