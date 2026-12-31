package com.platform.reference.iam.auth;

import java.lang.reflect.Method;
import java.time.Instant;
import java.util.Objects;
import java.util.function.Function;

import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.ManagementAuthorization.ActorFacts;
import com.platform.reference.iam.authorization.ManagementAuthorization.CatalogAccess;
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

/**
 * 单企业同步请求使用同一份在线身份。普通资料的动作和范围在短事务内取得，
 * 受治理协调的请求按实际需要取得操作者事实。两种用途不能互换。
 */
public final class CatalogRequest implements AutoCloseable {
    private static final ThreadLocal<CatalogRequest> CURRENT = new ThreadLocal<>();
    /** 这些名称在 MVC 映射上标明应用已有的几种特殊办理方式，普通业务直接填写服务端动作码。 */
    public static final String MANAGEMENT = "management";
    public static final String SHARED = "management-shared";
    public static final String HISTORY = "grant-history";
    public static final String WAREHOUSE_CHOICES = "warehouse-choices";

    private final Method method;
    private final String target;
    private final String action;
    private final ActorFacts management;
    private JwtAuthenticationToken identity;
    private CatalogAccess access;
    private CoreException rejected;

    /** 单次同步派发独占本线程的结果。 */
    CatalogRequest(Method method, String action, String target) {
        if (CURRENT.get() != null) {
            throw new IllegalStateException("资料请求不可重入");
        }
        this.method = method;
        this.action = action;
        this.target = target;
        this.management = action == null ? new ActorFacts() : null;
        CURRENT.set(this);
    }

    /** 实际派发必须与核权时相同。未声明的客户入口不能只凭登录成功就办理。 */
    static void requireHandler(Method invoked) {
        var request = CURRENT.get();
        if (request == null || request.identity == null || !invoked.equals(request.method)
                || request.identity != SecurityContextHolder.getContext().getAuthentication()) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
        if (request.rejected != null) {
            throw request.rejected;
        }
    }

    /** 单目标办理不能拿同一份动作许可改办另一条，即便另一条也在个人范围里。 */
    public static void requireTarget(Long id) {
        var request = CURRENT.get();
        if (request != null && !Objects.equals(request.target, id == null ? null : id.toString())) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
    }

    /** 普通资料合并在线认证与动作授权，管理请求在受保护的办理窗口内按需查权。 */
    static Authentication authenticate(Authentication token, AuthenticationManager provider,
                                       PlatformTransactionManager manager, Function<String, CatalogAccess> policy) {
        var request = CURRENT.get();
        try {
            var read = new TransactionTemplate(manager);
            read.setReadOnly(true);
            read.setIsolationLevel(TransactionDefinition.ISOLATION_SERIALIZABLE);
            if (TransactionSynchronizationManager.isActualTransactionActive()) {
                read.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
            }
            return read.execute(status -> {
                var verified = (JwtAuthenticationToken) provider.authenticate(token);
                // 本人摘要、状态等只合并在线认证，不发动作许可，也不进入治理队列。
                if (request != null) {
                    request.bind(verified);
                    if (request.management == null) {
                        request.decide(verified, policy);
                    }
                }
                // 等待权限或范围竞争期间可能跨过会话到期点。许可发出后不再中断本次办理。
                if (!verified.getToken().getExpiresAt().isAfter(Instant.now())) {
                    throw new InvalidBearerTokenException("核权时访问凭据已到期");
                }
                return verified;
            });
        } catch (AuthenticationException failure) {
            throw failure;
        } catch (RuntimeException failure) {
            throw new AuthenticationServiceException("在线认证或授权读取失败", failure);
        }
    }

    /** 只接受线上解码器已经验证的单企业身份。 */
    private void bind(JwtAuthenticationToken verified) {
        if (identity != null || !verified.isAuthenticated() || verified.getToken().hasClaim("tenant_id")) {
            throw new AuthenticationServiceException("无法确认操作身份");
        }
        identity = verified;
    }

    /** 向 L1 暂时提供已认证身份，结束后交由原生 Bearer 过滤器建立正式上下文。 */
    private void decide(JwtAuthenticationToken verified, Function<String, CatalogAccess> policy) {
        var previous = SecurityContextHolder.getContext();
        var context = SecurityContextHolder.createEmptyContext();
        context.setAuthentication(verified);
        try {
            SecurityContextHolder.setContext(context);
            access = Objects.requireNonNull(policy.apply(action), "授权服务未返回判断");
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

    /** 仅原操作者在受协调的管理入口可复用管理事实，作业及其他身份不继承。 */
    public static ActorFacts management(long actor) {
        return verifiedActor(actor) ? CURRENT.get().management : null;
    }

    /** 只在原主体办理原动作时取回该次授权。其他入口沿用原服务核权。 */
    public static CatalogAccess access(long actor, String action) {
        var request = CURRENT.get();
        if (request == null) {
            return null;
        }
        if (!verifiedActor(actor) || request.management != null || !request.action.equals(action)) {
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
