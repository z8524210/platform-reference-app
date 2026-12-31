package com.platform.reference.iam.auth;

import java.io.IOException;
import java.time.Instant;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.ObjectReader;
import com.platform.capability.auth.api.command.Login;
import com.platform.capability.auth.api.dto.AuthTokens;
import com.platform.capability.auth.api.error.AuthErrorCode;
import com.platform.capability.auth.api.service.AuthAuthenticationService;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.exception.ErrorCode;
import com.platform.framework.log.RequestTrace;
import com.platform.framework.log.SafeExceptionLog;
import com.platform.framework.web.ApiResult;
import com.platform.reference.administration.BusinessEvents;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.web.csrf.CookieCsrfTokenRepository;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.web.bind.annotation.CookieValue;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/** 浏览器认证入口，长期凭据仅使用同源 HttpOnly Cookie 交付。 */
@RestController
@RequestMapping(name = CatalogRequest.MANAGEMENT, path = "/api/auth")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class AuthController {
    // 包括 JSON 转义、属性名与必要空白；流式传入或未声明 Content-Length 时也执行相同上限。
    private static final int MAX_LOGIN_BODY = 16 * 1024;
    private final AuthAuthenticationService authAuthenticationService;
    private final UserManagementService userManagementService;
    private final OperatorContext operatorContext;
    private final BrowserPolicy browserPolicy;
    private final CookieCsrfTokenRepository csrfTokenRepository;
    private final ObjectReader loginReader;

    /** 使用容器内的 JSON 配置和平台公开 API；事务、登录保护及令牌生命周期由 Auth 与 User 管理。 */
    AuthController(
            AuthAuthenticationService authAuthenticationService,
            UserManagementService userManagementService,
            OperatorContext operatorContext,
            BrowserPolicy browserPolicy,
            CookieCsrfTokenRepository csrfTokenRepository,
            ObjectMapper mapper) {
        this.authAuthenticationService = authAuthenticationService;
        this.userManagementService = userManagementService;
        this.operatorContext = operatorContext;
        this.browserPolicy = browserPolicy;
        this.csrfTokenRepository = csrfTokenRepository;
        this.loginReader = mapper.readerFor(LoginInput.class)
                .with(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    }

    /** 强制物化本次掩码令牌，前端将 token 原样写入 X-XSRF-TOKEN。 */
    @GetMapping("/csrf")
    CsrfResponse csrf(CsrfToken token, HttpServletRequest request, HttpServletResponse response) {
        long count = browserPolicy.csrfCookieCount(request);
        if (count == 0) {
            return new CsrfResponse(token.getToken());
        }
        browserPolicy.clearLegacyCsrf(response);
        if (count > 1) {
            // 无法判断浏览器中哪个值来自新路径。签发全新原值，再用同一原值生成本次掩码。
            var fresh = csrfTokenRepository.generateToken(request);
            csrfTokenRepository.saveToken(fresh, request, response);
            browserPolicy.handle(request, response, () -> fresh);
            token = (CsrfToken) request.getAttribute(CsrfToken.class.getName());
        } else {
            // 仅有旧路径 Cookie 时也能一次迁移完成。已升级浏览器保留原值，跨页并发 GET 仍可共用。
            var existing = csrfTokenRepository.loadToken(request);
            if (existing != null) {
                csrfTokenRepository.saveToken(existing, request, response);
            }
        }
        return new CsrfResponse(token.getToken());
    }

    /** 只接受有界 JSON 账户凭据；成功后切换 CSRF Cookie，并分别交付短期和长期凭据。 */
    @PostMapping(value = "/login", consumes = MediaType.APPLICATION_JSON_VALUE)
    AccessResponse login(HttpServletRequest request, HttpServletResponse response) throws IOException {
        byte[] body = request.getInputStream().readNBytes(MAX_LOGIN_BODY + 1);
        if (body.length > MAX_LOGIN_BODY) {
            throw CoreException.withPublicMessage(AuthErrorCode.INVALID_INPUT,
                    "登录请求体不能超过16 KiB");
        }
        LoginInput input;
        try {
            input = loginReader.readValue(body);
        } catch (JsonProcessingException malformed) {
            throw CoreException.withPublicMessage(AuthErrorCode.INVALID_INPUT,
                    "请以 JSON 提交用户名和密码，不要附加其他字段");
        } finally {
            java.util.Arrays.fill(body, (byte) 0);
        }
        if (input == null || input.username() == null || input.username().isBlank() || input.username().length() > 256
                || input.password() == null || input.password().isEmpty() || input.password().length() > 1024) {
            throw CoreException.withPublicMessage(AuthErrorCode.INVALID_INPUT,
                    "用户名须为1至256位且不能全为空白，密码须为1至1024位");
        }
        var tokens = authAuthenticationService.login(new Login(input.username(), input.password(), null));
        browserPolicy.clearLegacyCsrf(response);
        csrfTokenRepository.saveToken(null, request, response);
        return deliver(tokens, response);
    }

    /** 只消费 Cookie 中的一次性凭据。明确失效即删除，依赖故障保留原凭据与不确定语义。 */
    @PostMapping("/refresh")
    AccessResponse refresh(@CookieValue(name = BrowserPolicy.REFRESH_COOKIE, required = false) String refresh,
                           HttpServletResponse response) {
        try {
            var tokens = authAuthenticationService.refresh(refresh);
            browserPolicy.clearLegacyCsrf(response);
            return deliver(tokens, response);
        } catch (CoreException failure) {
            if (failure.errorCode() == AuthErrorCode.SESSION_REJECTED) {
                response.addHeader(HttpHeaders.SET_COOKIE, browserPolicy.refreshCookie("", 0));
            }
            throw failure;
        }
    }

    /** 撤销通过在线认证的 Bearer 自己的会话；持久化完成后清理同路径 Cookie 与 CSRF 状态。 */
    @PostMapping("/logout")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void logout(@AuthenticationPrincipal Jwt jwt, HttpServletRequest request, HttpServletResponse response) {
        authAuthenticationService.logout(jwt.getTokenValue());
        response.addHeader(HttpHeaders.SET_COOKIE, browserPolicy.refreshCookie("", 0));
        browserPolicy.clearLegacyCsrf(response);
        csrfTokenRepository.saveToken(null, request, response);
    }

    /** 可信 OperatorContext 决定本人身份；账户、资料及字符串 ID 均来自 User 的本人读取。 */
    @GetMapping("/me")
    CurrentUser me() {
        var user = userManagementService.findById(operatorContext.requireUserId())
                .orElseThrow(() -> new CoreException(AuthErrorCode.SESSION_REJECTED));
        return new CurrentUser(Long.toString(user.userId()), user.username(), user.profile().nickname());
    }

    /** 每次从当次已提交的凭据寿命计算 Cookie 秒数。绝对会话到期可能使它早于默认刷新期。 */
    private AccessResponse deliver(AuthTokens tokens, HttpServletResponse response) {
        long seconds = Math.max(0, tokens.refreshExpiresAt().getEpochSecond() - Instant.now().getEpochSecond());
        response.addHeader(HttpHeaders.SET_COOKIE, browserPolicy.refreshCookie(tokens.refreshToken(), seconds));
        return new AccessResponse(tokens.accessToken(), tokens.accessExpiresAt());
    }

    /** 只将已知契约映射到公开错误。未知内部错误安全地返回 500。 */
    @ExceptionHandler(CoreException.class)
    ResponseEntity<ApiResult<Void>> rejected(CoreException failure) {
        ErrorCode code;
        try {
            code = failure.errorCode();
        } catch (RuntimeException | IncompatibleClassChangeError invalid) {
            SafeExceptionLog.error(LoggerFactory.getLogger(AuthController.class), "认证接口错误契约读取失败", invalid);
            code = CoreErrorCode.INTERNAL_ERROR;
        }
        HttpStatus status;
        if (code instanceof AuthErrorCode authError) {
            status = switch (authError) {
                case LOGIN_REJECTED, SESSION_REJECTED -> HttpStatus.UNAUTHORIZED;
                case SESSION_FORBIDDEN, TENANT_REJECTED -> HttpStatus.FORBIDDEN;
                case INVALID_INPUT -> HttpStatus.BAD_REQUEST;
                case UNAVAILABLE -> HttpStatus.SERVICE_UNAVAILABLE;
            };
        } else if (code == UserErrorCode.STORAGE_FAILURE || code == UserErrorCode.CREDENTIAL_FAILURE) {
            status = HttpStatus.SERVICE_UNAVAILABLE;
        } else if (code == UserErrorCode.ACCESS_DENIED) {
            status = HttpStatus.FORBIDDEN;
        } else {
            code = CoreErrorCode.INTERNAL_ERROR;
            status = HttpStatus.INTERNAL_SERVER_ERROR;
        }
        var builder = ResponseEntity.status(status).cacheControl(CacheControl.noStore());
        if (code == AuthErrorCode.SESSION_REJECTED) {
            builder.header(HttpHeaders.WWW_AUTHENTICATE, "Bearer error=\"invalid_token\"");
        }
        if (status.is5xxServerError()) {
            BusinessEvents.record("browser", code.code(), "failed");
        }
        return builder.body(code == AuthErrorCode.INVALID_INPUT && failure.getClass() == CoreException.class
                ? ApiResult.fromException(failure, RequestTrace.currentId()) : ApiResult.failure(code, RequestTrace.currentId()));
    }

    /** 浏览器登录 DTO。避免凭据出现在默认 record 诊断字符串。 */
    record LoginInput(String username, String password) {
        /** 不输出凭据。 */
        @Override public String toString() { return "LoginInput[redacted]"; }
    }

    /** 随本次 GET 生成的 CSRF 掩码令牌。 */
    record CsrfResponse(String token) {
        /** 不输出令牌。 */
        @Override public String toString() { return "CsrfResponse[redacted]"; }
    }

    /** 前端内存使用的 Access Token 与实际 UTC 过期时间。 */
    record AccessResponse(String accessToken, Instant accessExpiresAt) {
        /** 不输出令牌。 */
        @Override public String toString() { return "AccessResponse[redacted]"; }
    }

    /** 受保护页面使用的最小账户视图，业务标识使用十进制字符串。 */
    record CurrentUser(String userId, String username, String nickname) {}
}
