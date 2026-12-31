package com.platform.reference.iam.auth;

import java.io.IOException;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import javax.sql.DataSource;

import com.platform.capability.auth.api.dto.AuthenticatedSession;
import com.platform.capability.auth.api.service.AuthSessionService;
import com.platform.capability.user.api.service.UserAuthenticationService;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantSearchTimeout;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.web.context.support.StaticWebApplicationContext;
import org.springframework.web.servlet.mvc.method.annotation.RequestMappingHandlerMapping;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.SimpleTransactionStatus;
import org.springframework.security.oauth2.jwt.BadJwtException;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 不依赖数据库计时，验证同步资料请求的准确身份、受控时段与异常清理。 */
class CatalogRequestTest {
    private final AuthWebConfiguration config = new AuthWebConfiguration();
    private final AuthSessionService auth = mock(AuthSessionService.class);
    private final ManagementRequestFilter filter = new ManagementRequestFilter(
            new GrantSearchTimeout(mock(DataSource.class)), routes());

    private final PlatformTransactionManager manager = mock(PlatformTransactionManager.class);
    private final java.util.List<String> checked = new java.util.ArrayList<>();

    /** 从真实控制器类型生成 MVC 映射，测试不另维护请求分派表，也不启动依赖数据库的业务服务。 */
    static RequestMappingHandlerMapping routes() {
        var context = new StaticWebApplicationContext();
        var instances = new org.springframework.objenesis.SpringObjenesis();
        for (String path : List.of("product.ProductController", "warehouse.WarehouseController",
                "administration.GrantOperationController", "administration.UserAdministrationController")) {
            try {
                var type = Class.forName("com.platform.reference." + path);
                // 只解析方法元数据，控制器不接真实服务，也不执行构造期接线。
                context.getBeanFactory().registerSingleton(path, instances.newInstance(type));
            } catch (ClassNotFoundException missing) {
                throw new AssertionError(missing);
            }
        }
        context.refresh();
        var mapping = new RequestMappingHandlerMapping();
        mapping.setApplicationContext(context);
        mapping.afterPropertiesSet();
        return mapping;
    }

    @AfterEach
    void reset() {
        SecurityContextHolder.clearContext();
    }

    /** 会话样本只在测试内存中使用。 */
    private Jwt authenticate(Long tenant) {
        var now = Instant.now();
        var token = UUID.randomUUID().toString();
        when(auth.authenticate(token)).thenReturn(new AuthenticatedSession(UUID.randomUUID(), 17, tenant,
                UUID.randomUUID(), "issuer", "local", "test", now, now.plusSeconds(30)));
        var jwt = config.onlineDecoder(auth, new MockEnvironment()).decode(token);
        var identity = new JwtAuthenticationToken(jwt, List.of());
        when(manager.getTransaction(any())).thenReturn(new SimpleTransactionStatus());
        var result = CatalogRequest.authenticate(identity, v -> identity, manager, action -> {
            assertThat(CatalogRequest.verifiedActor(17)).isTrue();
            checked.add(action);
            return new ManagementAuthorization.CatalogAccess(17, null, java.util.Set.of(PRODUCT_READ));
        });
        assertThat(result).isSameAs(identity);
        SecurityContextHolder.getContext().setAuthentication(result);
        return jwt;
    }

    private MockHttpServletRequest endpoint(String method, String path) {
        var request = new MockHttpServletRequest(method, path);
        request.setServletPath(path);
        request.addHeader("Authorization", "Bearer " + UUID.randomUUID());
        return request;
    }

    /** 对象、主体、线程及有效期都不能交换。结束后必须重新读取目录，目录故障不放行。 */
    @Test
    void confinesEligibilityToOneProvenActorAndReleasesOnce() throws Exception {
        var users = mock(UserAuthenticationService.class);
        var directory = config.permissionSubjects(users);
        var grant = new ManagementAuthorization.CatalogAccess(17, null, java.util.Set.of(PRODUCT_READ));
        try (var ignored = new CatalogRequest(null, PRODUCT_READ, null)) {
            assertThat(CatalogRequest.verifiedActor(17)).isFalse();
            authenticate(null);
            verify(manager).commit(any());
            assertThat(CatalogRequest.access(17, PRODUCT_READ)).isEqualTo(grant);
            assertThat(directory.isEligible(17)).isTrue();
            verifyNoInteractions(users);
            when(users.findEligibility(18)).thenReturn(Optional.empty());
            assertThat(directory.isEligible(18)).isFalse();
            verify(users).findEligibility(18);
            assertThat(CompletableFuture.supplyAsync(() -> CatalogRequest.verifiedActor(17)).get()).isFalse();
            assertThatThrownBy(() -> CatalogRequest.access(18, PRODUCT_READ)).isInstanceOf(CoreException.class);
            assertThatThrownBy(() -> CatalogRequest.access(17, PRODUCT_UPDATE)).isInstanceOf(CoreException.class);
            var other = Jwt.withTokenValue(UUID.randomUUID().toString()).header("alg", "RS256").subject("17").build();
            SecurityContextHolder.getContext().setAuthentication(new JwtAuthenticationToken(other, List.of()));
            assertThat(CatalogRequest.verifiedActor(17)).isFalse();
            assertThatThrownBy(() -> CatalogRequest.access(17, PRODUCT_READ)).isInstanceOf(CoreException.class);
        }
        assertThat(CatalogRequest.access(17, PRODUCT_READ)).isNull();
        when(users.findEligibility(17)).thenThrow(new IllegalStateException("目录故障"));
        assertThatThrownBy(() -> directory.isEligible(17)).isInstanceOf(IllegalStateException.class);
    }

    @Test
    void failureAndNewRequestDoNotInheritPriorIdentity() throws Exception {
        var response = new MockHttpServletResponse();
        assertThatThrownBy(() -> filter.doFilter(endpoint("PUT", "/api/admin/products/1"), response, (req, res) -> {
            authenticate(null);
            assertThat(CatalogRequest.verifiedActor(17)).isTrue();
            throw new IOException("模拟请求中断");
        })).isInstanceOf(IOException.class);
        assertThat(CatalogRequest.verifiedActor(17)).isFalse();
        filter.doFilter(endpoint("GET", "/api/admin/warehouses"), response, (req, res) -> {
            assertThat(CatalogRequest.verifiedActor(17)).isFalse();
            assertThatThrownBy(() -> authenticate(3L)).isInstanceOf(BadJwtException.class);
            assertThat(CatalogRequest.verifiedActor(17)).isFalse();
        });
        assertThat(CatalogRequest.verifiedActor(17)).isFalse();
    }

    /** 权限返回前已过期的会话不得授予业务许可，以后一次 HTTP 请求也不能取得本次的对象。 */
    @Test
    void refusesExpiryBeforeAuthorizationAndCleansUp() {
        var jwt = Jwt.withTokenValue(UUID.randomUUID().toString()).header("alg", "RS256").subject("17")
                .expiresAt(Instant.now().minusSeconds(2)).build();
        var identity = new JwtAuthenticationToken(jwt, List.of());
        when(manager.getTransaction(any())).thenReturn(new SimpleTransactionStatus());
        try (var ignored = new CatalogRequest(null, PRODUCT_READ, null)) {
            assertThatThrownBy(() -> CatalogRequest.authenticate(identity, t -> identity, manager,
                    action -> new ManagementAuthorization.CatalogAccess(17, null, java.util.Set.of(action))))
                    .isInstanceOf(org.springframework.security.oauth2.server.resource.InvalidBearerTokenException.class);
            verify(manager).rollback(any());
        }
        assertThat(CatalogRequest.verifiedActor(17)).isFalse();
    }

    /** 只读本人和应用状态仍由 Bearer 认证。相似路径、其他人的资料、管理写不能跳过治理协调。 */
    @Test
    void excludesOnlyThePersonalAndStatusReadsFromManagementCoordination() {
        assertThat(filter.shouldNotFilter(endpoint("GET", "/api/auth/me"))).isTrue();
        assertThat(filter.shouldNotFilter(endpoint("HEAD", "/api/system/status"))).isTrue();
        for (var path : List.of("/api/auth/logout", "/api/admin/users/1", "/api/auth/me/permissions")) {
            assertThat(filter.shouldNotFilter(endpoint("GET", path))).isFalse();
        }
        assertThat(filter.shouldNotFilter(endpoint("PUT", "/api/auth/me"))).isFalse();
    }

    /** 只有确切的资料入口可以复用授权。治理、相似前缀和未声明的写动作保持原保护。 */
    @Test
    void neverOffersFastPathToGovernanceOrUnknownEndpoints() throws Exception {
        for (String path : List.of("/api/admin/grants/v1/operations", "/api/admin/warehouses/1/roles",
                "/api/admin/products/1/export", "/api/admin/users/1/status", "/api/admin/productsArchive")) {
            filter.doFilter(endpoint("PUT", path), new MockHttpServletResponse(), (req, res) -> {
                authenticate(null);
                if (path.equals("/api/admin/users/1/status")) {
                    assertThat(CatalogRequest.management(17)).isNotNull();
                    assertThatThrownBy(() -> CatalogRequest.access(17, WAREHOUSE_STATUS)).isInstanceOf(CoreException.class);
                } else {
                    assertThat(CatalogRequest.verifiedActor(17)).isFalse();
                    assertThat(CatalogRequest.management(17)).isNull();
                }
                assertThat(checked).isEmpty();
            });
        }
        filter.doFilter(endpoint("PUT", "/api/admin/warehouses/31/status"), new MockHttpServletResponse(), (req, res) -> {
            authenticate(null);
            assertThat(CatalogRequest.verifiedActor(17)).isTrue();
            assertThat(checked).containsExactly(WAREHOUSE_STATUS);
            assertThatCode(() -> CatalogRequest.requireTarget(31L)).doesNotThrowAnyException();
            assertThatThrownBy(() -> CatalogRequest.requireTarget(32L)).isInstanceOf(CoreException.class);
            assertThatThrownBy(() -> CatalogRequest.requireTarget(null)).isInstanceOf(CoreException.class);
        });
        assertThat(CatalogRequest.verifiedActor(17)).isFalse();
    }
}
