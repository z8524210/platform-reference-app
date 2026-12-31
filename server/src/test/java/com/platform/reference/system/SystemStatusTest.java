package com.platform.reference.system;

import java.time.Instant;
import java.util.Optional;
import java.util.UUID;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.audit.api.service.AuditRecorderService;
import com.platform.capability.organization.api.service.OrganizationManagementService;
import com.platform.capability.organization.api.service.OrganizationQueryService;
import com.platform.capability.auth.api.command.Login;
import com.platform.capability.auth.api.dto.AuthTokens;
import com.platform.capability.auth.api.dto.AuthenticatedSession;
import com.platform.capability.auth.api.error.AuthErrorCode;
import com.platform.capability.auth.api.service.AuthAuthenticationService;
import com.platform.capability.auth.api.service.AuthSessionService;
import com.platform.capability.permission.api.dto.PermissionScope;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.dto.UserProfile;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.service.UserAuthenticationService;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import jakarta.servlet.http.Cookie;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.autoconfigure.web.servlet.MockMvcPrint;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestComponent;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockCookie;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.json.JsonCompareMode;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

import static com.platform.reference.iam.authorization.ManagementPermissions.PRODUCT_READ;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.containsString;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/** 验证真实 Servlet 安全链及 HTTP 契约。平台公开服务替身只在此测试上下文中装配。 */
@SpringBootTest(properties = {"spring.datasource.url=jdbc:mysql://127.0.0.1:1/status_http_test",
        "platform.auth.enabled=false", "platform.user.enabled=false", "platform.permission.enabled=false",
        "platform.organization.enabled=false", "platform.capability.audit.enabled=false",
        "reference.auth.origin=https://reference.example", "reference.auth.keys-directory=/unused-test-keys"})
@Import(SystemStatusTest.CustomerSample.class)
@AutoConfigureMockMvc(print = MockMvcPrint.NONE)
class SystemStatusTest {
    private static final String ORIGIN = "https://reference.example";
    private static final String ACCESS = UUID.randomUUID().toString();

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper mapper;
    @MockitoBean javax.sql.DataSource dataSource;
    @MockitoBean AuthSessionService sessions;
    @MockitoBean AuthAuthenticationService authentication;
    @MockitoBean PermissionEligibilityService eligibility;
    @MockitoBean PermissionManagementService permissions;
    @MockitoBean UserManagementService users;
    @MockitoBean UserAuthenticationService credentials;
    @MockitoBean OrganizationManagementService organizations;
    @MockitoBean OrganizationQueryService organizationQueries;
    @MockitoBean AuditRecorderService auditRecorder;

    /** 隔离客户样例只复用现有动作。控制器只进测试上下文，不占用生产路由。 */
    @TestComponent
    @RestController
    static class CustomerSample {
        private final ManagementAuthorization authorization;

        CustomerSample(ManagementAuthorization authorization) {
            this.authorization = authorization;
        }

        /** 不改过滤器，沿用标准路由和服务端动作。 */
        @GetMapping(path = "/api/sample/{id}", name = PRODUCT_READ)
        long read(@PathVariable long id) {
            return authorization.catalog(PRODUCT_READ, id).actor();
        }

        /** 故意缺失授权接线，确认连已认证的请求也不能进入。 */
        @GetMapping("/api/sample/missing")
        void unmarked() {
            throw new AssertionError("没有取得授权仍进入客户接口");
        }
    }

    /** 单动作只取一次，换请求后不能沿用。未知入口不能因为登录成功而自动获得办理资格。 */
    @Test
    void requiresAnExplicitServerActionForNewCustomerRoutes() throws Exception {
        verifiedUser(42);
        when(eligibility.hasPermission(PermissionScope.GLOBAL, PRODUCT_READ)).thenReturn(true, false);
        var one = get("/api/sample/9").header("Authorization", "Bearer " + ACCESS);
        mvc.perform(one).andExpect(status().isOk()).andExpect(jsonPath("$.data").value(42));
        mvc.perform(one).andExpect(status().isForbidden());
        mvc.perform(get("/api/sample/missing").header("Authorization", "Bearer " + ACCESS))
                .andExpect(status().isForbidden());
        verify(eligibility, times(2)).hasPermission(PermissionScope.GLOBAL, PRODUCT_READ);
        verifyNoMoreInteractions(eligibility);
    }

    /** 仅有真实在线结果时公开原状态契约和同一跟踪标识，匿名请求在到达控制器前被拒绝。 */
    @Test
    void statusRequiresOnlineIdentityAndKeepsEnvelope() throws Exception {
        mvc.perform(get("/api/system/status")).andExpect(status().isUnauthorized())
                .andExpect(header().string(HttpHeaders.WWW_AUTHENTICATE, "Bearer"))
                .andExpect(jsonPath("$.code").value("CORE_UNAUTHENTICATED"));
        verifiedUser(42);
        var result = mvc.perform(get("/api/system/status").header("Authorization", "Bearer " + ACCESS))
                .andExpect(status().isOk()).andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON));
        String traceId = result.andReturn().getResponse().getHeader("X-Request-Id");
        assertThat(traceId).matches("[0-9a-f]{32}");
        result.andExpect(content().json("""
                {"code":"0","message":"success","data":{"application":"platform-reference-app","status":"UP"},"traceId":"%s"}
                """.formatted(traceId), JsonCompareMode.STRICT));
    }

    /** 管理动作由当次 Permission 快照决定，权威读取故障不能伪装为普通拒绝。 */
    @Test
    void userListDistinguishesPermissionOutageFromDenial() throws Exception {
        verifiedUser(42);
        when(eligibility.matchedPermissions(eq(PermissionScope.GLOBAL), argThat(codes -> codes.contains("user:read"))))
                .thenReturn(java.util.Set.of()).thenThrow(new CoreException(PermissionErrorCode.AUTHORITY_FAILURE));
        var query = get("/api/admin/users").header("Authorization", "Bearer " + ACCESS);
        mvc.perform(query).andExpect(status().isForbidden()).andExpect(jsonPath("$.code").value("PERMISSION_ACCESS_DENIED"));
        mvc.perform(query).andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.code").value("PERMISSION_AUTHORITY_FAILURE"));
        verifyNoInteractions(users);
    }

    /** 显式自报范围及操作者字段在合法认证和 CSRF 下同样不能进入管理服务。 */
    @Test
    void refusesSelfReportedScopeAndOperatorInManagementRequests() throws Exception {
        verifiedUser(42);
        mvc.perform(get("/api/auth/access-context").param("subjectId", "71").header("Authorization", "Bearer " + ACCESS))
                .andExpect(status().isBadRequest());
        mvc.perform(postWithCsrf("/api/admin/roles").header("Authorization", "Bearer " + ACCESS)
                .contentType(MediaType.APPLICATION_JSON).content("""
                    {"code":"reader","name":"查询","operatorId":71,"scope":"GLOBAL"}
                    """)).andExpect(status().isBadRequest());
        verifyNoInteractions(permissions, eligibility);
    }

    /** 认证及 CSRF 已通过的错误 HTTP 方法仍保留 MVC 的 405 协议。 */
    @Test
    void statusRejectsPostWithPlatformError() throws Exception {
        verifiedUser(42);
        var result = mvc.perform(postWithCsrf("/api/system/status").header("Authorization", "Bearer " + ACCESS))
                .andExpect(status().isMethodNotAllowed())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON));
        var traceId = result.andReturn().getResponse().getHeader("X-Request-Id");
        assertThat(traceId).matches("[0-9a-f]{32}");
        result.andExpect(content().json("""
                {"code":"HTTP_405","message":"Method Not Allowed","data":null,"traceId":"%s"}
                """.formatted(traceId), JsonCompareMode.STRICT));
    }

    /** 验证 JwtAuthenticationProvider 和 Bearer 过滤器真实映射可识别故障及明确凭据失效。 */
    @Test
    void distinguishesAuthorityOutageFromInvalidSession() throws Exception {
        when(sessions.authenticate(ACCESS)).thenThrow(new CoreException(AuthErrorCode.UNAVAILABLE))
                .thenThrow(new CoreException(AuthErrorCode.SESSION_REJECTED));
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + ACCESS))
                .andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.code").value("AUTH_UNAVAILABLE"))
                .andExpect(header().doesNotExist(HttpHeaders.WWW_AUTHENTICATE));
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + ACCESS))
                .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.code").value("CORE_UNAUTHENTICATED"))
                .andExpect(header().string(HttpHeaders.WWW_AUTHENTICATE, "Bearer error=\"invalid_token\""));
        verify(sessions, times(2)).authenticate(ACCESS);
        verifyNoInteractions(users);
    }

    /** 查本人只采用 L1 上下文并输出字符串 ID，不从参数、身份头或审计字段推导公开资料。 */
    @Test
    void readsOnlyTheVerifiedSubject() throws Exception {
        long id = 9007199254740993L;
        verifiedUser(id);
        when(users.findById(id)).thenReturn(Optional.of(new UserAccount(id, "buyer", new UserProfile("采购", null,
                null, null), AccountStatus.NORMAL, 1, Instant.EPOCH, id, Instant.EPOCH, id)));
        mvc.perform(get("/api/auth/me").param("userId", "1").header("X-User-Id", "1")
                        .header("Authorization", "Bearer " + ACCESS))
                .andExpect(status().isOk()).andExpect(jsonPath("$.data.userId").value(Long.toString(id)))
                .andExpect(jsonPath("$.data.nickname").value("采购")).andExpect(jsonPath("$.data.createdBy").doesNotExist());
        verify(users).findById(id);
    }

    /** 三项浏览器写入缺失、错误的 CSRF 或非同源均在认证生命周期调用前被拒绝。 */
    @Test
    void csrfAndOriginAreRequiredEvenOnBearerLogout() throws Exception {
        for (String path : new String[]{"/api/auth/login", "/api/auth/refresh", "/api/auth/logout"}) {
            mvc.perform(post(path).header(HttpHeaders.ORIGIN, ORIGIN).header("Authorization", "Bearer " + ACCESS))
                    .andExpect(status().isForbidden()).andExpect(jsonPath("$.code").value("CORE_FORBIDDEN"));
            var source = fetchCsrf();
            mvc.perform(post(path).cookie(source.cookie()).header(HttpHeaders.ORIGIN, "https://other.example")
                            .header("X-XSRF-TOKEN", source.token()))
                    .andExpect(status().isForbidden());
            mvc.perform(post(path).cookie(source.cookie()).header(HttpHeaders.ORIGIN, ORIGIN)
                            .header("X-XSRF-TOKEN", UUID.randomUUID().toString()))
                    .andExpect(status().isForbidden());
        }
        verifyNoInteractions(authentication, sessions);
    }

    /** 登录后只在响应体交付短期凭据。长期 Cookie 与 CSRF 删除均使用严格的提交属性。 */
    @Test
    void loginSeparatesCredentialsAndRotatesCsrf() throws Exception {
        String password = UUID.randomUUID().toString();
        String refresh = UUID.randomUUID().toString();
        var expiry = Instant.now().plusSeconds(1200);
        when(authentication.login(new Login("buyer", password, null)))
                .thenReturn(new AuthTokens(ACCESS, expiry, refresh, expiry));
        var result = mvc.perform(postWithCsrf("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content(mapper.writeValueAsBytes(java.util.Map.of("username", "buyer", "password", password))))
                .andExpect(status().isOk()).andExpect(header().string(HttpHeaders.CACHE_CONTROL, containsString("no-store")))
                .andExpect(jsonPath("$.data.accessToken").value(ACCESS))
                .andExpect(jsonPath("$.data.accessExpiresAt").isString()).andExpect(jsonPath("$.data.refreshToken").doesNotExist())
                .andReturn().getResponse();
        var refreshCookie = result.getHeaders(HttpHeaders.SET_COOKIE).stream().map(MockCookie::parse)
                .filter(cookie -> "reference_refresh".equals(cookie.getName())).findFirst().orElseThrow();
        assertThat(refreshCookie.getValue()).isEqualTo(refresh);
        assertThat(refreshCookie.isHttpOnly()).isTrue();
        assertThat(refreshCookie.getSecure()).isTrue();
        assertThat(refreshCookie.getSameSite()).isEqualTo("Strict");
        assertThat(refreshCookie.getPath()).isEqualTo("/api/auth");
        assertThat(refreshCookie.getDomain()).isNull();
        assertThat(refreshCookie.getMaxAge()).isBetween(1180, 1200);
        assertThat(result.getHeaders(HttpHeaders.SET_COOKIE)).anyMatch(h -> h.startsWith("reference_csrf=") && h.contains("Max-Age=0"));
    }

    /** 明确刷新失效返回 401 并清长期 Cookie；写库故障保留 503，不声称已刷新。 */
    @Test
    void refreshReadsOnlyCookieAndPreservesFailureSemantics() throws Exception {
        when(authentication.refresh(null)).thenThrow(new CoreException(AuthErrorCode.SESSION_REJECTED));
        mvc.perform(postWithCsrf("/api/auth/refresh").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"refreshToken\":\"ignored\"}").header("X-Refresh-Token", "ignored"))
                .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.code").value("AUTH_SESSION_REJECTED"))
                .andExpect(header().string(HttpHeaders.SET_COOKIE, containsString("Max-Age=0")));
        String refresh = UUID.randomUUID().toString();
        when(authentication.refresh(refresh)).thenThrow(new CoreException(AuthErrorCode.UNAVAILABLE));
        mvc.perform(postWithCsrf("/api/auth/refresh").cookie(new Cookie("reference_refresh", refresh)))
                .andExpect(status().isServiceUnavailable()).andExpect(jsonPath("$.code").value("AUTH_UNAVAILABLE"))
                .andExpect(header().doesNotExist(HttpHeaders.SET_COOKIE));
    }

    /** 注销先在线认证，再真实调用 Auth；持久化失败不输出已注销或清 Cookie 的成功证据。 */
    @Test
    void logoutRevokesAuthenticatedSessionBeforeClearingCookies() throws Exception {
        verifiedUser(42);
        when(authentication.logout(ACCESS)).thenThrow(new CoreException(AuthErrorCode.UNAVAILABLE)).thenReturn(true);
        mvc.perform(postWithCsrf("/api/auth/logout").header("Authorization", "Bearer " + ACCESS))
                .andExpect(status().isServiceUnavailable()).andExpect(header().doesNotExist(HttpHeaders.SET_COOKIE));
        var response = mvc.perform(postWithCsrf("/api/auth/logout").header("Authorization", "Bearer " + ACCESS))
                .andExpect(status().isNoContent()).andReturn().getResponse();
        assertThat(response.getHeaders(HttpHeaders.SET_COOKIE)).anyMatch(h -> h.startsWith("reference_refresh=") && h.contains("Max-Age=0"));
        verify(authentication, times(2)).logout(ACCESS);
    }

    /** 超大 JSON 即使包含普通凭据也不会进入密码鉴别。 */
    @Test
    void rejectsOversizedLoginBeforePasswordVerification() throws Exception {
        mvc.perform(postWithCsrf("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content(" ".repeat(16 * 1024 + 1)))
                .andExpect(status().isBadRequest()).andExpect(jsonPath("$.code").value("AUTH_INVALID_INPUT"));
        verify(authentication, never()).login(any());
    }

    /** 每次通过真实端点获取 cookie 与相应掩码值，不使用 Spring Security 测试放行。 */
    private Csrf fetchCsrf() throws Exception {
        var response = mvc.perform(get("/api/auth/csrf")).andExpect(status().isOk())
                .andExpect(header().string(HttpHeaders.CACHE_CONTROL, containsString("no-store")))
                .andReturn().getResponse();
        var cookie = MockCookie.parse(response.getHeader(HttpHeaders.SET_COOKIE));
        return new Csrf(cookie, mapper.readTree(response.getContentAsByteArray()).at("/data/token").textValue());
    }

    /** 提交同源浏览器的 CSRF 请求头与 HttpOnly Cookie。 */
    private MockHttpServletRequestBuilder postWithCsrf(String path) throws Exception {
        Csrf csrf = fetchCsrf();
        return post(path).cookie(csrf.cookie()).header(HttpHeaders.ORIGIN, ORIGIN).header("X-XSRF-TOKEN", csrf.token());
    }

    /** 安全链使用真实事务管理器，数据库连接与各平台服务均为本用例的隔离替身。 */
    @BeforeEach
    void localAuthenticationTransaction() throws java.sql.SQLException {
        when(dataSource.getConnection()).thenAnswer(call -> mock(java.sql.Connection.class));
    }

    /** 可信身份由 AuthSessionService 返回，客户端 Bearer 无须含可解析的声明。 */
    private void verifiedUser(long id) {
        when(sessions.authenticate(ACCESS)).thenReturn(new AuthenticatedSession(UUID.randomUUID(), id, null,
                UUID.randomUUID(), "reference", "web", "key", Instant.now(), Instant.now().plusSeconds(60)));
    }

    /** 当前模拟浏览器获取的 CSRF 凭据，不做持久化。 */
    private record Csrf(Cookie cookie, String token) {}
}
