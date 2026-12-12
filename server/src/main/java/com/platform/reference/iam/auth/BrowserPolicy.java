package com.platform.reference.iam.auth;

import java.net.URI;
import java.util.Arrays;
import java.util.Collections;
import java.util.Set;
import java.util.function.Supplier;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseCookie;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.security.web.csrf.CsrfTokenRequestHandler;
import org.springframework.security.web.csrf.XorCsrfTokenRequestAttributeHandler;

/** 来源与 Cookie 的传输边界由部署配置决定，任何请求头均不能放宽传输策略。 */
final class BrowserPolicy implements CsrfTokenRequestHandler {
    private static final String AUTH_PATH = "/api/auth";
    static final String CSRF_COOKIE = "reference_csrf";
    static final String REFRESH_COOKIE = "reference_refresh";
    private static final Set<String> LOOPBACK = Set.of("localhost", "127.0.0.1", "[::1]", "::1");
    private final XorCsrfTokenRequestAttributeHandler maskedTokens = new XorCsrfTokenRequestAttributeHandler();
    private final String origin;
    private final boolean secure;

    /** HTTPS 来源必须为完整 Origin。HTTP 仅供显式 local profile、回环绑定和回环来源组合使用。 */
    BrowserPolicy(Environment env) {
        origin = env.getRequiredProperty("reference.auth.origin");
        URI uri = URI.create(origin);
        if (uri.getHost() == null || uri.getRawUserInfo() != null || uri.getPort() > 65535
                || !origin.equals(uri.getScheme() + "://" + uri.getRawAuthority())) {
            throw new IllegalStateException("reference.auth.origin 必须是浏览器序列化的完整来源");
        }
        secure = "https".equals(uri.getScheme());
        if (!secure && !("http".equals(uri.getScheme()) && Arrays.asList(env.getActiveProfiles()).contains("local")
                && LOOPBACK.contains(uri.getHost()) && LOOPBACK.contains(env.getProperty("server.address", "")))) {
            throw new IllegalStateException("认证需要 HTTPS，显式 local 回环开发配置可使用 HTTP");
        }
    }

    /** 将同一套 Secure、Strict 和 host-only 规则施加到创建与删除的 Cookie。 */
    void customizeCsrf(ResponseCookie.ResponseCookieBuilder builder) {
        builder.path("/api").secure(secure).httpOnly(true).sameSite("Strict");
    }

    /** 生成或删除浏览器长期凭据。服务端决定寿命，0 表示立即清除。 */
    String refreshCookie(String value, long seconds) {
        var builder = ResponseCookie.from(REFRESH_COOKIE, value).maxAge(seconds);
        customizeCsrf(builder);
        builder.path(AUTH_PATH);
        return builder.build().toString();
    }

    /** 浏览器请求头不携带 Cookie 路径。清除旧路径时须保留原部署的传输属性。 */
    void clearLegacyCsrf(HttpServletResponse response) {
        var cookie = ResponseCookie.from(CSRF_COOKIE, "").maxAge(0);
        customizeCsrf(cookie);
        response.addHeader(HttpHeaders.SET_COOKIE, cookie.path(AUTH_PATH).build().toString());
    }

    /** 同名 Cookie 并存时无法从请求中选出权威值，写请求须先重新取得令牌。 */
    long csrfCookieCount(HttpServletRequest request) {
        var cookies = request.getCookies();
        return cookies == null ? 0 : Arrays.stream(cookies).filter(c -> CSRF_COOKIE.equals(c.getName())).count();
    }

    /** 由 Spring 延迟读取 Cookie；CSRF GET 实际输出随机掩码后的令牌。 */
    @Override
    public void handle(HttpServletRequest request, HttpServletResponse response, Supplier<CsrfToken> deferredToken) {
        maskedTokens.handle(request, response, deferredToken);
    }

    /** 修改请求必须提交唯一可信 Origin 与 CSRF Header。忽略客户端自报 Host 和转发头。 */
    @Override
    public String resolveCsrfTokenValue(HttpServletRequest request, CsrfToken token) {
        var origins = Collections.list(request.getHeaders(HttpHeaders.ORIGIN));
        if (origins.size() != 1 || !origin.equals(origins.get(0)) || Collections.list(request.getHeaders(token.getHeaderName())).size() != 1
                || csrfCookieCount(request) > 1) {
            return null;
        }
        return maskedTokens.resolveCsrfTokenValue(request, token);
    }
}
