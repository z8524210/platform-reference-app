package com.platform.reference.iam.auth;

import java.nio.file.Path;
import java.util.List;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.auth.api.error.AuthErrorCode;
import com.platform.capability.auth.api.service.AuthSessionService;
import com.platform.capability.auth.api.spi.AuthAccountsAdapterService;
import com.platform.capability.auth.api.spi.AuthSigningKeys;
import com.platform.capability.permission.api.spi.PermissionAuthorizationExtService;
import com.platform.capability.permission.api.spi.PermissionSubjectDirectoryAdapterService;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.service.UserAuthenticationService;
import com.platform.reference.administration.BusinessEvents;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.capability.user.api.spi.UserAuthorizationExtService;
import com.platform.core.exception.CoreException;
import jakarta.servlet.DispatcherType;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpMethod;
import org.springframework.security.authentication.ProviderManager;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.oauth2.jwt.BadJwtException;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.security.oauth2.jwt.JwtException;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationProvider;
import org.springframework.security.oauth2.server.resource.web.authentication.BearerTokenAuthenticationFilter;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.session.NullAuthenticatedSessionStrategy;
import org.springframework.security.web.csrf.CookieCsrfTokenRepository;

/** Servlet 模式下连接 User、Auth 和 L1 身份上下文。部署作业使用独立应用装配。 */
@Configuration(proxyBeanMethods = false)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class AuthWebConfiguration {

    /** Web 管理回调使用实时授权；部署引导或租户模式与此入口互斥。 */
    @Bean
    UserAuthorizationExtService webUserAuthorization(Environment env, ManagementAuthorization policy) {
        if (env.getProperty("platform.user.bootstrap-enabled", Boolean.class, false)
                || env.getProperty("platform.auth.tenant-mode", Boolean.class, false)) {
            throw new IllegalStateException("Web 模式要求关闭首次账户引导和租户模式");
        }
        return policy::userAllowed;
    }

    /** 每次管理回调都用 L2 当前提供的影响事实重判，不缓存前一阶段的决定。 */
    @Bean
    PermissionAuthorizationExtService webPermissionAuthorization(ManagementAuthorization policy) {
        return policy::authorize;
    }

    /** Permission 只读取 User 权威资格，不重入用户管理授权，也不吞掉依赖故障。 */
    @Bean
    PermissionSubjectDirectoryAdapterService permissionSubjects(UserAuthenticationService users) {
        return id -> users.findEligibility(id).map(account -> {
            if (account.userId() != id || account.status() == null || account.eligibilityVersion() <= 0) {
                throw new IllegalStateException("User 返回的主体资格快照无效");
            }
            return account.status() == AccountStatus.NORMAL;
        }).orElse(false);
    }

    /** 密码校验与账户资格均来自真实 User 服务。 */
    @Bean
    AuthAccountsAdapterService accountDirectory(UserAuthenticationService userAuthenticationService) {
        return new UserAuthAccountsAdapterServiceImpl(userAuthenticationService);
    }

    /** 密钥目录由部署提供，缺失时拒绝启动。运行时每次读取完整快照以支持退役。 */
    @Bean
    AuthSigningKeys deploymentKeys(Environment env) {
        String path = env.getRequiredProperty("reference.auth.keys-directory");
        if (path.isBlank()) {
            throw new IllegalStateException("必须配置签名密钥目录");
        }
        return new DeploymentKeys(Path.of(path));
    }

    /** 只根据 Auth 在线认证后的事实构造身份，不保留跨请求结果，也不解析原始声明。 */
    @Bean
    JwtDecoder onlineDecoder(AuthSessionService authSessionService, Environment env) {
        // 此应用的 L1 上下文必须消费 Auth 已核验的用户声明；其他数字型元数据不能成为主体。
        if (!"user_id".equals(env.getProperty("platform.security.user-id-claim", "user_id"))
                || !"tenant_id".equals(env.getProperty("platform.security.tenant-id-claim", "tenant_id"))) {
            throw new IllegalStateException("第一方身份上下文要求使用 user_id 与 tenant_id 声明");
        }
        return token -> {
            try {
                var identity = authSessionService.authenticate(token);
                if (identity.tenantId() != null) {
                    throw new BadJwtException("非全局会话");
                }
                String userId = Long.toString(identity.userId());
                return Jwt.withTokenValue(token).header("alg", "RS256").header("kid", identity.keyId())
                        .subject(userId).claim("user_id", userId).claim("sid", identity.sessionId().toString())
                        .jti(identity.tokenId().toString()).issuer(identity.issuer()).audience(List.of(identity.audience()))
                        .issuedAt(identity.issuedAt()).expiresAt(identity.expiresAt()).build();
            } catch (CoreException failure) {
                if (failure.errorCode() == AuthErrorCode.SESSION_REJECTED) {
                    throw new BadJwtException("认证会话无效");
                }
                // JwtAuthenticationProvider 将普通 JwtException 转成 AuthenticationServiceException。
                throw new JwtException("在线认证服务不可用");
            }
        };
    }

    /** 创建浏览器来源和 Cookie 策略，明文例外只依据部署配置。 */
    @Bean
    BrowserPolicy browserPolicy(Environment env) {
        return new BrowserPolicy(env);
    }

    /** CSRF 原值保存在覆盖业务 API 的 HttpOnly Cookie，前端经一次 GET 读取掩码令牌。 */
    @Bean
    CookieCsrfTokenRepository browserCsrf(BrowserPolicy policy) {
        var repository = new CookieCsrfTokenRepository();
        repository.setCookieName(BrowserPolicy.CSRF_COOKIE);
        repository.setCookieCustomizer(policy::customizeCsrf);
        return repository;
    }

    /** 安装原生 Resource Server Bearer 过滤器，所有修改请求（含 Bearer 注销）均先经 CSRF。 */
    @Bean
    SecurityFilterChain browserSecurity(HttpSecurity http, JwtDecoder decoder, BrowserPolicy policy,
                                         CookieCsrfTokenRepository csrfTokenRepository, ObjectMapper mapper) throws Exception {
        var errors = new BearerErrors(mapper);
        var provider = new JwtAuthenticationProvider(decoder);
        var bearer = new BearerTokenAuthenticationFilter(new ProviderManager(provider));
        bearer.setAuthenticationEntryPoint(errors::unauthenticated);
        // 原生默认 failure handler 会重新抛出 AuthenticationServiceException，显式保留 503 语义。
        bearer.setAuthenticationFailureHandler(errors::unauthenticated);
        // 每次 Bearer 在线校验都建立本次身份；只在控制器确认登录/退出成功时轮换 CSRF。
        var chain = http.csrf(config -> config.csrfTokenRepository(csrfTokenRepository).csrfTokenRequestHandler(policy)
                        .sessionAuthenticationStrategy(new NullAuthenticatedSessionStrategy()))
                .requestCache(AbstractHttpConfigurer::disable)
                .logout(AbstractHttpConfigurer::disable)
                .sessionManagement(config -> config.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .exceptionHandling(config -> config.authenticationEntryPoint(errors::unauthenticated)
                        .accessDeniedHandler(errors::forbidden))
                .authorizeHttpRequests(config -> config.dispatcherTypeMatchers(DispatcherType.ERROR).permitAll()
                        .requestMatchers(HttpMethod.GET, "/api/auth/csrf").permitAll()
                        .requestMatchers(HttpMethod.POST, "/api/auth/login", "/api/auth/refresh").permitAll()
                        .anyRequest().authenticated())
                .addFilterBefore(new ManagementRequestFilter(), BearerTokenAuthenticationFilter.class)
                .addFilter(bearer).build();
        BusinessEvents.record("browser", "csrf-and-online-bearer", "configured");
        return chain;
    }
}
