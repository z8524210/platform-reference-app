package com.platform.reference.iam.auth;

import java.time.Instant;
import java.util.function.Function;
import java.util.regex.Pattern;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.ManagementAuthorization.CatalogAccess;
import jakarta.servlet.DispatcherType;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.AuthenticationServiceException;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.server.resource.InvalidBearerTokenException;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;

import static com.platform.reference.iam.authorization.ManagementAuthorization.MENU;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/**
 * 只为明确的单企业同步资料入口计算一次授权。短事务在认证阶段结束，不能跨越读取请求正文、
 * 组织服务或资料写入。业务服务仍按真实动作取结果，资源归属和版本由业务 SQL 判定。
 */
public final class CatalogRequest implements AutoCloseable {
    private static final ThreadLocal<CatalogRequest> CURRENT = new ThreadLocal<>();
    private static final Pattern RESOURCE = Pattern.compile(
            "/api/admin/(products|warehouses|organizations)(?:/([1-9][0-9]*)(?:/(status|move))?)?");

    private final String action;
    private JwtAuthenticationToken identity;
    private CatalogAccess access;
    private CoreException rejected;

    /** 单次同步派发独占本线程的结果。 */
    CatalogRequest(String action) {
        if (CURRENT.get() != null) {
            throw new IllegalStateException("资料请求不可重入");
        }
        this.action = action;
        CURRENT.set(this);
    }

    /** 按服务器声明选择用途。未知路径、转发、额外动作及治理入口不享受复用。 */
    static String action(HttpServletRequest request) {
        String path = request.getServletPath();
        if (request.getDispatcherType() != DispatcherType.REQUEST
                || !request.getRequestURI().equals(request.getContextPath() + path)) {
            return null;
        }
        String method = request.getMethod();
        boolean read = "GET".equals(method) || "HEAD".equals(method);
        if (read && MENU.equals(path)) {
            return MENU;
        }
        if (read && "/api/admin/warehouses/organizations".equals(path)) {
            String id = request.getParameter("warehouseId");
            return id == null || id.isEmpty() ? WAREHOUSE_CREATE : WAREHOUSE_UPDATE;
        }
        var route = RESOURCE.matcher(path);
        if (!route.matches()) {
            return null;
        }
        boolean detail = route.group(2) != null;
        String operation = route.group(3);
        boolean organization = "organizations".equals(route.group(1));
        boolean product = "products".equals(route.group(1));
        if (read && operation == null && (!organization || !detail)) {
            return organization ? ORGANIZATION_READ : product ? PRODUCT_READ : WAREHOUSE_READ;
        }
        if ("POST".equals(method) && !detail) {
            return organization ? ORGANIZATION_MANAGE : product ? PRODUCT_CREATE : WAREHOUSE_CREATE;
        }
        if ("PUT".equals(method) && detail) {
            if (organization) {
                return ORGANIZATION_MANAGE;
            }
            if (operation == null) {
                return product ? PRODUCT_UPDATE : WAREHOUSE_UPDATE;
            }
            if ("status".equals(operation)) {
                return product ? PRODUCT_STATUS : WAREHOUSE_STATUS;
            }
        }
        return null;
    }

    /** 仅在同库资料入口组合在线认证及授权。治理和独立认证器沿原接线，不能预设其需要本地连接。 */
    static Authentication authenticate(Authentication token, AuthenticationManager provider,
                                       PlatformTransactionManager manager, Function<String, CatalogAccess> policy) {
        var request = CURRENT.get();
        if (request == null) {
            return provider.authenticate(token);
        }
        try {
            var read = new TransactionTemplate(manager);
            read.setReadOnly(true);
            read.setIsolationLevel(TransactionDefinition.ISOLATION_SERIALIZABLE);
            if (TransactionSynchronizationManager.isActualTransactionActive()) {
                read.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
            }
            return read.execute(status -> {
                var verified = (JwtAuthenticationToken) provider.authenticate(token);
                request.decide(verified, policy);
                // 等待权限或范围竞争期间可能跨过会话到期点。许可发出后不再中断本次办理。
                if (!verified.getToken().getExpiresAt().isAfter(Instant.now())) {
                    throw new InvalidBearerTokenException("核权时访问凭据已到期");
                }
                return verified;
            });
        } catch (AuthenticationException failure) {
            throw failure;
        } catch (RuntimeException failure) {
            throw new AuthenticationServiceException("资料授权读取失败", failure);
        }
    }

    /** L1 和服务只读取真实认证后的主体。恢复原上下文，再交回原生 Bearer 过滤器建立正式身份。 */
    private void decide(JwtAuthenticationToken verified, Function<String, CatalogAccess> policy) {
        if (identity != null || !verified.isAuthenticated() || verified.getToken().hasClaim("tenant_id")) {
            throw new AuthenticationServiceException("无法确认资料操作身份");
        }
        identity = verified;
        var previous = SecurityContextHolder.getContext();
        var context = SecurityContextHolder.createEmptyContext();
        context.setAuthentication(verified);
        try {
            SecurityContextHolder.setContext(context);
            access = policy.apply(action);
        } catch (CoreException denied) {
            // 保持原业务错误和状态码，校验失败后绝不重查或放行。
            rejected = denied;
        } finally {
            SecurityContextHolder.setContext(previous);
        }
    }

    /** 限一次在线认证确认的本人，其他主体、线程和请求继续查权威目录。 */
    static boolean verifiedActor(long subject) {
        var request = CURRENT.get();
        return request != null && request.identity != null && request.identity.isAuthenticated()
                && SecurityContextHolder.getContext().getAuthentication() == request.identity
                && subject > 0 && Long.toString(subject).equals(request.identity.getToken().getSubject());
    }

    /** 只在原主体办理原动作时取回该次授权。其他入口沿用原服务核权。 */
    public static CatalogAccess access(long actor, String action) {
        var request = CURRENT.get();
        if (request == null) {
            return null;
        }
        if (!verifiedActor(actor) || !request.action.equals(action)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        if (request.rejected != null) {
            throw request.rejected;
        }
        if (request.access == null) {
            throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
        }
        return request.access;
    }

    /** 异常、无权限和正常响应均不保留资格。 */
    @Override
    public void close() {
        CURRENT.remove();
    }
}
