package com.platform.reference.iam.auth;

import java.nio.file.Path;
import java.util.List;
import java.util.Optional;
import javax.sql.DataSource;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.auth.api.error.AuthErrorCode;
import com.platform.capability.auth.api.service.AuthSessionService;
import com.platform.capability.auth.api.spi.AuthAccountsAdapterService;
import com.platform.capability.auth.api.spi.AuthSigningKeys;
import com.platform.capability.permission.api.dto.PermissionAuthorizationRequest;
import com.platform.capability.permission.api.dto.PermissionBatchDecision;
import com.platform.capability.permission.api.dto.PermissionBatchRequest;
import com.platform.capability.permission.api.dto.PermissionCatalogRequest;
import com.platform.capability.permission.api.dto.PermissionRoleMembershipRequest;
import com.platform.capability.permission.api.dto.PermissionDecision;
import com.platform.capability.permission.api.spi.PermissionAuthorizationExtService;
import com.platform.capability.permission.api.spi.PermissionSubjectDirectoryAdapterService;
import com.platform.capability.permission.api.spi.PermissionRoleMembershipAuthorizationExtService;
import com.platform.capability.permission.api.spi.PermissionWriteAuthorizationExtService;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.service.UserAuthenticationService;
import com.platform.reference.administration.BusinessEvents;
import com.platform.reference.iam.authorization.GrantSearchTimeout;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.capability.user.api.spi.UserAuthorizationExtService;
import com.platform.core.exception.CoreException;
import jakarta.servlet.DispatcherType;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.SmartInitializingSingleton;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpMethod;
import org.springframework.security.authentication.AuthenticationManager;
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
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.web.method.HandlerMethod;
import org.springframework.web.servlet.HandlerInterceptor;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;
import org.springframework.web.servlet.mvc.method.annotation.RequestMappingHandlerMapping;

/** Servlet 模式下连接 User、Auth 和 L1 身份上下文。部署作业使用独立应用装配。 */
@Configuration(proxyBeanMethods = false)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class AuthWebConfiguration implements WebMvcConfigurer {
    /** 过滤器只选择办理方式。进入控制器前匹配实际方法，防止漏接、路由替换或忽略授权拒绝。 */
    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(new HandlerInterceptor() {
            @Override
            public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
                if (handler instanceof HandlerMethod method && request.getDispatcherType() != DispatcherType.ERROR
                        && ManagementRequestFilter.controlled(request)) {
                    CatalogRequest.requireHandler(method.getMethod());
                }
                return true;
            }
        });
    }


    /** Web 回调限定本次可信身份和用途。部署引导或租户模式与此入口互斥。 */
    @Bean
    UserAuthorizationExtService webUserAuthorization(Environment env, ManagementAuthorization policy) {
        if (env.getProperty("platform.user.bootstrap-enabled", Boolean.class, false)
                || env.getProperty("platform.auth.tenant-mode", Boolean.class, false)) {
            throw new IllegalStateException("Web 模式要求关闭首次账户引导和租户模式");
        }
        // 两类回调分别按用途取权。目录权不得派生完整列表、详情或编辑权限。
        return new UserAuthorizationExtService() {
            /** {@inheritDoc} */
            @Override
            public boolean isAllowed(long operatorId, UserAction action, Long targetUserId) {
                return policy.userAllowed(operatorId, action, targetUserId);
            }

            /** {@inheritDoc} */
            @Override
            public boolean isDirectoryReadAllowed(long operatorId) {
                return policy.directoryReadAllowed(operatorId);
            }
        };
    }

    /** 唯一 Web 管理策略同时支持写内角色核验和候选成员核对。 */
    interface WebPermissionPolicy extends PermissionWriteAuthorizationExtService,
            PermissionRoleMembershipAuthorizationExtService {}

    /** 每次管理回调都用 L2 当前提供的影响事实重判，不缓存前一阶段的决定。 */
    @Bean
    WebPermissionPolicy webPermissionAuthorization(ManagementAuthorization policy) {
        return new WebPermissionPolicy() {
            /** {@inheritDoc} */
            @Override
            public PermissionDecision authorize(PermissionAuthorizationRequest request) {
                return policy.authorize(request);
            }

            /** 未绑定应用内部批读用途时，普通授权和写内核验均不能代为批准。 */
            @Override
            public PermissionBatchDecision authorizeBatch(PermissionBatchRequest request) {
                return policy.authorizeBatch(request);
            }

            /** 仅允许已按当前动作筛选的本人记录读取本批目标。 */
            @Override
            public PermissionBatchDecision authorizeCatalog(PermissionCatalogRequest request) {
                return policy.authorizeCatalog(request);
            }

            /** {@inheritDoc} */
            @Override
            public PermissionBatchDecision authorizeMemberships(PermissionRoleMembershipRequest request) {
                return policy.authorizeMemberships(request);
            }

            /** {@inheritDoc} */
            @Override
            public Optional<String> affectedSubjectRoleCode(PermissionAuthorizationRequest request) {
                return policy.affectedSubjectRoleCode(request);
            }

            /** {@inheritDoc} */
            @Override
            public PermissionDecision authorizeWithRoleFact(PermissionAuthorizationRequest request, String roleCode,
                                                            boolean matched) {
                return policy.authorizeWithRoleFact(request, roleCode, matched);
            }
        };
    }

    /** 按 Permission 实际消费的父接口检查最终代理，防止旧方法引用或代理隐藏必要扩展。 */
    @Bean
    SmartInitializingSingleton permissionWritePolicyCheck(PermissionAuthorizationExtService authorization) {
        return () -> {
            if (!(authorization instanceof PermissionWriteAuthorizationExtService)) {
                throw new IllegalStateException("Web 管理策略必须支持锁内角色核验");
            }
            if (!(authorization instanceof PermissionRoleMembershipAuthorizationExtService)) {
                throw new IllegalStateException("Web 管理策略必须支持候选成员核对");
            }
        };
    }

    /** 仅复用受控请求已在线核验的本人资格，其他主体和窗口外调用仍查 User。 */
    @Bean
    PermissionSubjectDirectoryAdapterService permissionSubjects(UserAuthenticationService users) {
        return id -> CatalogRequest.verifiedActor(id) || users.findEligibility(id).map(account -> {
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

    /** Boot 将该监听器注册到本主库的 JDBC 事务管理器，仅在办理查阅请求内生效。 */
    @Bean
    GrantSearchTimeout grantSearchTimeout(DataSource source) {
        return new GrantSearchTimeout(source);
    }

    /** 安装原生 Resource Server Bearer 过滤器，所有修改请求（含 Bearer 注销）均先经 CSRF。 */
    @Bean
    SecurityFilterChain browserSecurity(HttpSecurity http, JwtDecoder decoder, BrowserPolicy policy,
                                         CookieCsrfTokenRepository csrfTokenRepository, ObjectMapper mapper,
                                         GrantSearchTimeout searchTimeout, PlatformTransactionManager manager,
                                         ManagementAuthorization authorization,
                                         @Qualifier("requestMappingHandlerMapping")
                                         RequestMappingHandlerMapping routes) throws Exception {
        searchTimeout.verify(manager);
        var errors = new BearerErrors(mapper);
        var provider = new ProviderManager(new JwtAuthenticationProvider(decoder));
        AuthenticationManager sessions =
                token -> CatalogRequest.authenticate(token, provider, manager, authorization::readCatalogAccess);
        var bearer = new BearerTokenAuthenticationFilter(sessions);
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
                .addFilterBefore(new ManagementRequestFilter(searchTimeout, routes), BearerTokenAuthenticationFilter.class)
                .addFilter(bearer).build();
        BusinessEvents.record("browser", "csrf-and-online-bearer", "configured");
        return chain;
    }
}
