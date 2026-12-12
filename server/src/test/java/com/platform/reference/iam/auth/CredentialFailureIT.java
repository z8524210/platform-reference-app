package com.platform.reference.iam.auth;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.user.api.spi.UserPasswordEncoder;
import com.platform.reference.ReferenceApplication;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.boot.web.servlet.context.ServletWebServerApplicationContext;
import org.springframework.http.HttpHeaders;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** 仅在已开户的 T03 或 T04 隔离运行库显式执行。仅替换比较器，真实调用 HTTP、User、Auth 和 MySQL。 */
@ExtendWith(OutputCaptureExtension.class)
class CredentialFailureIT {

    /** 使用随机测试标记触发异常，确认 503 与普通 401 各自只返回稳定协议，且不交付凭据。 */
    @Test
    void distinguishesComparatorOutageFromRejectionWithoutLeakingSecrets(CapturedOutput output) throws Exception {
        var encoder = new FailingEncoder();
        var builder = new SpringApplicationBuilder(ReferenceApplication.class).initializers(context -> {
            // 在数据源装配前拒绝非夹具库，禁止借用部署或开户权限运行。
            var env = context.getEnvironment();
            if (!env.getRequiredProperty("spring.datasource.url").matches(
                    "jdbc:mysql://127\\.0\\.0\\.1:[0-9]+/t0[34]run\\?sslMode=DISABLED&allowPublicKeyRetrieval=true")
                    || !"runtime".equals(env.getProperty("spring.datasource.username"))) {
                throw new IllegalStateException("需要约定的 T03 或 T04 隔离运行库及运行账号");
            }
            context.getBeanFactory().registerSingleton("faultProbeEncoder", encoder);
        });
        try (var app = builder.run("--server.port=0", "--server.address=127.0.0.1")) {
            var web = (ServletWebServerApplicationContext) app;
            URI root = URI.create("http://127.0.0.1:" + web.getWebServer().getPort() + "/api/auth/");
            var client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
            var mapper = app.getBean(ObjectMapper.class);
            var csrf = client.send(HttpRequest.newBuilder(root.resolve("csrf")).timeout(Duration.ofSeconds(10)).build(),
                    HttpResponse.BodyHandlers.ofString());
            assertEquals(200, csrf.statusCode());
            String cookie = csrf.headers().allValues(HttpHeaders.SET_COOKIE).stream()
                    .filter(value -> value.startsWith(BrowserPolicy.CSRF_COOKIE + "=")
                            && List.of(value.split("; ")).contains("Path=/api") && !value.contains("Max-Age=0"))
                    .findFirst().orElseThrow().split(";", 2)[0];
            String token = mapper.readTree(csrf.body()).at("/data/token").textValue();
            var login = HttpRequest.newBuilder(root.resolve("login")).timeout(Duration.ofSeconds(10))
                    .header(HttpHeaders.ORIGIN, app.getEnvironment().getRequiredProperty("reference.auth.origin"))
                    .header(HttpHeaders.COOKIE, cookie).header("X-XSRF-TOKEN", token)
                    .header(HttpHeaders.CONTENT_TYPE, "application/json");
            for (String input : List.of(encoder.faultInput, encoder.mismatchInput)) {
                var json = mapper.writeValueAsBytes(Map.of("username", " QA.First ", "password", input));
                var response = client.send(login.POST(HttpRequest.BodyPublishers.ofByteArray(json)).build(),
                        HttpResponse.BodyHandlers.ofString());
                boolean outage = input.equals(encoder.faultInput);
                assertEquals(outage ? 503 : 401, response.statusCode());
                assertTrue(response.headers().allValues(HttpHeaders.SET_COOKIE).isEmpty());
                assertTrue(response.headers().firstValue(HttpHeaders.CACHE_CONTROL).orElseThrow().contains("no-store"));
                encoder.assertRedacted(response.body() + response.headers().map());
                String trace = response.headers().firstValue("X-Request-Id").orElseThrow();
                assertTrue(trace.matches("[0-9a-f]{32}"));
                var expected = mapper.createObjectNode().put("code", outage ? "AUTH_UNAVAILABLE" : "AUTH_LOGIN_REJECTED")
                        .put("message", outage ? "认证服务暂不可用" : "登录失败").putNull("data").put("traceId", trace);
                assertTrue(expected.equals(mapper.readTree(response.body())), "登录错误响应应只含公开字段");
            }
            assertEquals(2, encoder.comparisons.get(), "两次请求均须实际进入比较器");
        }
        encoder.assertRedacted(output.getAll());
    }

    /** 只模拟不匹配与执行故障。异常里的输入、散列和内部诊断均为本次随机标记。 */
    private static final class FailingEncoder implements UserPasswordEncoder {
        private final String faultInput = UUID.randomUUID().toString();
        private final String mismatchInput = UUID.randomUUID().toString();
        private final String hashMarker = UUID.randomUUID().toString();
        private final String diagnostic = UUID.randomUUID().toString();
        private final AtomicInteger comparisons = new AtomicInteger();
        private volatile String observedHash;

        @Override
        public String encode(String password) {
            throw new AssertionError("登录不能生成新凭据");
        }

        @Override
        public boolean matches(String password, String encoded) {
            observedHash = encoded;
            comparisons.incrementAndGet();
            if (faultInput.equals(password)) {
                throw new IllegalStateException(diagnostic + hashMarker + faultInput);
            }
            return false;
        }

        /** 只断言是否命中，不把响应、日志、夹具真实散列或随机标记写入断言报告。 */
        void assertRedacted(String text) {
            for (String secret : List.of(faultInput, mismatchInput, hashMarker, diagnostic, observedHash)) {
                assertFalse(text.contains(secret), "公开输出包含凭据或比较器内部诊断");
            }
        }
    }
}
