package com.platform.reference.iam.auth;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.user.api.enums.UserAction;
import com.platform.capability.user.api.query.UserSearchQuery;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.capability.user.api.spi.UserAuthorizationExtService;
import com.platform.core.model.PageRequest;
import com.platform.reference.ReferenceApplication;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.config.BeanPostProcessor;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.boot.web.servlet.context.ServletWebServerApplicationContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.security.oauth2.server.resource.authentication.BearerTokenAuthenticationToken;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationProvider;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

/** WP05 专用实库场景。仅在已有隔离运行库中使用夹具的在线身份和其他普通账户，禁止复用个人库。 */
@ExtendWith(OutputCaptureExtension.class)
class UserAuthorizationIT {
    /** 两种装配均只允许在相同的专用回环库和低权限账号下执行。 */
    private static SpringApplicationBuilder application() {
        return new SpringApplicationBuilder(ReferenceApplication.class).initializers(context -> {
            var env = context.getEnvironment();
            if (!env.getRequiredProperty("spring.datasource.url").matches(
                    "jdbc:mysql://127\\.0\\.0\\.1:[0-9]+/t04run\\?sslMode=DISABLED&allowPublicKeyRetrieval=true")
                    || !"runtime".equals(env.getProperty("spring.datasource.username"))) {
                throw new IllegalStateException("仅准许在 WP05 隔离运行库以运行账号核验授权");
            }
        });
    }

    /** 管理入口先通过真实资格校验。第二次核验失败时详情为 404，目录则应明确拒绝。 */
    @Test
    void protectedDetailAndDirectoryUseTheInstalledUserService(CapturedOutput output) throws Exception {
        long target = Long.parseLong(System.getenv("WP05_IT_TARGET"));
        String token = System.getenv("WP05_IT_BEARER");
        assertTrue(target > 0 && token != null && !token.isBlank());
        var probe = new ReadProbe(target);
        var builder = application().initializers(context -> context.getBeanFactory().addBeanPostProcessor(probe));
        try (var app = (ServletWebServerApplicationContext) builder.run("--server.port=0", "--server.address=127.0.0.1")) {
            var mapper = app.getBean(ObjectMapper.class);
            var client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
            var uri = URI.create("http://127.0.0.1:" + app.getWebServer().getPort() + "/api/admin/users/" + target);
            var request = HttpRequest.newBuilder(uri).timeout(Duration.ofSeconds(10))
                    .header("Authorization", "Bearer " + token).build();
            int calls = 0;
            for (var mode : new Mode[]{Mode.NORMAL, Mode.DENIED, Mode.FAULT, Mode.NORMAL}) {
                probe.mode = mode;
                var response = client.send(request, HttpResponse.BodyHandlers.ofString());
                assertEquals(++calls, probe.reads.get(), "每次请求须实际进入一次非本人授权回调");
                var body = mapper.readTree(response.body());
                if (mode == Mode.NORMAL) {
                    assertEquals(200, response.statusCode());
                    assertEquals(Long.toString(target), body.at("/data/id").textValue());
                } else {
                    assertEquals(404, response.statusCode());
                    assertEquals("USER_ACCOUNT_UNAVAILABLE", body.path("code").textValue());
                    assertTrue(body.path("data").isNull());
                    assertFalse(response.body().contains(probe.marker));
                }
            }
            assertTrue(output.getAll().contains("授权判定-READ"), "应保留回调异常发生阶段");
            assertFalse(output.getAll().contains(probe.marker));
            verifyDirectory(app, token, target);
            assertEquals(1, probe.directory.get());
            var search = HttpRequest.newBuilder(uri.resolve("/api/admin/user-directory?userId=" + target))
                    .timeout(Duration.ofSeconds(10)).header("Authorization", "Bearer " + token).build();
            for (var mode : new Mode[]{Mode.NORMAL, Mode.DENIED, Mode.FAULT, Mode.NORMAL}) {
                probe.mode = mode;
                var response = client.send(search, HttpResponse.BodyHandlers.ofString());
                var body = mapper.readTree(response.body());
                if (mode == Mode.NORMAL) {
                    assertEquals(200, response.statusCode());
                    assertEquals(Long.toString(target), body.at("/data/items/0/id").textValue());
                } else {
                    assertEquals(403, response.statusCode());
                    assertEquals("USER_ACCESS_DENIED", body.path("code").textValue());
                    assertTrue(body.path("data").isNull());
                    assertFalse(body.path("traceId").asText("").isBlank());
                    assertFalse(response.body().contains(probe.marker));
                }
            }
            assertEquals(5, probe.directory.get());
            assertTrue(output.getAll().contains("账户目录授权"));
            assertFalse(output.getAll().contains(probe.marker));
            assertEquals(calls, probe.reads.get(), "只读摘要时不能回退到 READ");
        }
        verifyUnsupported(token, output);
        assertFalse(output.getAll().contains(token));
    }

    /** 使用真实接口默认方法模拟未适配的管理替换服务。仅允许调用 searchUsers，不降级到完整列表。 */
    private static void verifyUnsupported(String token, CapturedOutput output) throws Exception {
        var legacy = mock(UserManagementService.class, CALLS_REAL_METHODS);
        var builder = application().initializers(context ->
                context.getBeanFactory().registerSingleton("legacyUserManagement", legacy));
        try (var app = (ServletWebServerApplicationContext) builder.run("--server.port=0", "--server.address=127.0.0.1")) {
            assertSame(legacy, app.getBean(UserManagementService.class));
            String marker = UUID.randomUUID().toString();
            var uri = URI.create("http://127.0.0.1:" + app.getWebServer().getPort() + "/api/admin/user-directory?keyword=" + marker);
            var request = HttpRequest.newBuilder(uri).timeout(Duration.ofSeconds(10))
                    .header("Authorization", "Bearer " + token).build();
            var response = HttpClient.newHttpClient().send(request, HttpResponse.BodyHandlers.ofString());
            var body = app.getBean(ObjectMapper.class).readTree(response.body());
            assertEquals(500, response.statusCode());
            assertEquals("CORE_INTERNAL_ERROR", body.path("code").textValue());
            assertTrue(body.path("data").isNull());
            assertFalse(body.path("traceId").asText("").isBlank());
            assertFalse(response.body().contains(marker));
            assertTrue(output.getAll().contains("action=search-unsupported"));
            assertFalse(output.getAll().contains(marker));
            verify(legacy).searchUsers(new UserSearchQuery(marker, null, null), new PageRequest(1, 20));
            verifyNoMoreInteractions(legacy);
        }
    }

    /** 用正式解码器重建在线身份后实调已安装的目录契约，不增设测试 HTTP 端点。 */
    private static void verifyDirectory(ServletWebServerApplicationContext app, String token, long target) {
        var provider = new JwtAuthenticationProvider(app.getBean(JwtDecoder.class));
        var context = SecurityContextHolder.createEmptyContext();
        context.setAuthentication(provider.authenticate(new BearerTokenAuthenticationToken(token)));
        try {
            SecurityContextHolder.setContext(context);
            var page = app.getBean(UserManagementService.class)
                    .searchUsers(new UserSearchQuery(null, target, null), new PageRequest(1, 1));
            assertEquals(1, page.totalItems());
            assertEquals(1, page.items().size());
            assertEquals(target, page.items().get(0).userId());
        } finally {
            SecurityContextHolder.clearContext();
        }
    }

    /** 仅控制已获准目标在第二次核对时的结果。 */
    private enum Mode { NORMAL, DENIED, FAULT }

    /** 装饰真实 Web 回调，不能让原本被拒的调用通过。共享计数用于确认注入确实生效。 */
    private static final class ReadProbe implements BeanPostProcessor {
        private final long target;
        private final String marker = UUID.randomUUID().toString();
        private final AtomicInteger reads = new AtomicInteger();
        private final AtomicInteger directory = new AtomicInteger();
        private volatile Mode mode = Mode.NORMAL;

        ReadProbe(long target) {
            this.target = target;
        }

        @Override
        public Object postProcessAfterInitialization(Object bean, String name) {
            if (!(bean instanceof UserAuthorizationExtService actual)) {
                return bean;
            }
            return new UserAuthorizationExtService() {
                @Override
                public boolean isAllowed(long actor, UserAction action, Long id) {
                    boolean allowed = actual.isAllowed(actor, action, id);
                    if (!allowed || action != UserAction.READ || id == null || id != target || actor == target) {
                        return allowed;
                    }
                    reads.incrementAndGet();
                    return switch (mode) {
                        case NORMAL -> true;
                        case DENIED -> false;
                        case FAULT -> throw new IllegalStateException(marker);
                    };
                }

                @Override
                public boolean isDirectoryReadAllowed(long actor) {
                    directory.incrementAndGet();
                    return actual.isDirectoryReadAllowed(actor) && switch (mode) {
                        case NORMAL -> true;
                        case DENIED -> false;
                        case FAULT -> throw new IllegalStateException(marker);
                    };
                }
            };
        }
    }
}
