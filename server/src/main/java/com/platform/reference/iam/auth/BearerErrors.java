package com.platform.reference.iam.auth;

import java.io.IOException;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.auth.api.error.AuthErrorCode;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.ErrorCode;
import com.platform.framework.log.RequestTrace;
import com.platform.framework.log.SafeExceptionLog;
import com.platform.framework.web.ApiResult;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.authentication.AuthenticationServiceException;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.oauth2.core.OAuth2AuthenticationException;
import org.springframework.security.oauth2.server.resource.BearerTokenError;
import org.springframework.security.oauth2.server.resource.web.BearerTokenAuthenticationEntryPoint;
import org.springframework.security.oauth2.server.resource.web.access.BearerTokenAccessDeniedHandler;
import org.springframework.security.web.csrf.CsrfException;

/** 用平台 ApiResult 表达传输错误，保留 Bearer 协议状态和公开 challenge。 */
record BearerErrors(ObjectMapper mapper) {

    /** 解码器报告依赖故障时停止认证并返回 503，其他失败由原生 Bearer 入口设置协议头。 */
    void unauthenticated(HttpServletRequest request, HttpServletResponse response, AuthenticationException failure)
            throws IOException {
        if (response.isCommitted()) return;
        if (failure instanceof AuthenticationServiceException) {
            SafeExceptionLog.error(LoggerFactory.getLogger(BearerErrors.class), "浏览器令牌验证依赖异常", failure);
            response.setStatus(HttpServletResponse.SC_SERVICE_UNAVAILABLE);
            write(response, AuthErrorCode.UNAVAILABLE);
            return;
        }
        if (failure instanceof OAuth2AuthenticationException oauth && oauth.getError() instanceof BearerTokenError error) {
            failure = new OAuth2AuthenticationException(new BearerTokenError(error.getErrorCode(),
                    error.getHttpStatus(), null, null));
        }
        new BearerTokenAuthenticationEntryPoint().commence(request, response, failure);
        write(response, response.getStatus() == 400 ? CoreErrorCode.INVALID_ARGUMENT : CoreErrorCode.UNAUTHENTICATED);
    }

    /** CSRF 拒绝只返回 403；真实的 Bearer 资源授权拒绝可附带原生 insufficient_scope。 */
    void forbidden(HttpServletRequest request, HttpServletResponse response, AccessDeniedException failure)
            throws IOException {
        if (response.isCommitted()) return;
        if (failure instanceof CsrfException) {
            response.setStatus(HttpServletResponse.SC_FORBIDDEN);
        } else {
            new BearerTokenAccessDeniedHandler().handle(request, response, failure);
        }
        write(response, CoreErrorCode.FORBIDDEN);
    }

    /** 仅序列化稳定错误码、公开消息与本次请求标识。 */
    private void write(HttpServletResponse response, ErrorCode code) throws IOException {
        response.setHeader(HttpHeaders.CACHE_CONTROL, "no-store");
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        mapper.writeValue(response.getOutputStream(), ApiResult.failure(code, RequestTrace.currentId()));
    }
}
