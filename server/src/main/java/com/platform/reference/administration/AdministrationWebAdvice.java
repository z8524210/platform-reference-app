package com.platform.reference.administration;

import java.util.Set;

import com.platform.capability.audit.api.error.AuditErrorCode;
import com.platform.capability.organization.api.error.OrganizationErrorCode;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.exception.ErrorCode;
import com.platform.framework.log.RequestTrace;
import com.platform.framework.log.SafeExceptionLog;
import com.platform.framework.web.ApiResult;
import com.platform.reference.iam.authorization.GrantOperationConflict;
import com.platform.reference.iam.authorization.PolicyConflict;
import jakarta.servlet.http.HttpServletRequest;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.annotation.Order;
import org.springframework.dao.DataAccessException;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.TransactionException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.HandlerMethod;

/** 为管理接口保留可区分的授权、输入、状态冲突和权威依赖故障语义。 */
@RestControllerAdvice(basePackages = {"com.platform.reference.administration", "com.platform.reference.product",
        "com.platform.reference.warehouse", "com.platform.reference.organization"})
@Order(0)
class AdministrationWebAdvice {
    private static final Logger LOG = LoggerFactory.getLogger(AdministrationWebAdvice.class);
    private static final Set<String> DIRECTORY_PARAMETERS = Set.of("keyword", "userId", "status", "pageNumber", "pageSize");

    /** 仅向相应列表开放筛选条件，拒绝 URL 附加的操作者、租户、权限等自报字段。 */
    @ModelAttribute
    void checkParameters(HttpServletRequest request) {
        String path = request.getRequestURI().substring(request.getContextPath().length());
        if (path.startsWith("/api/admin/grants/")) {
            GrantProtocol.checkParameters(path, request);
            return;
        }
        boolean catalog = path.equals("/api/admin/products") || path.equals("/api/admin/warehouses");
        boolean roleList = "GET".equals(request.getMethod()) && path.equals("/api/admin/roles");
        boolean directory = "GET".equals(request.getMethod()) && path.equals("/api/admin/user-directory");
        for (String name : request.getParameterMap().keySet()) {
            if (directory && DIRECTORY_PARAMETERS.contains(name)) {
                if (request.getParameterValues(name).length != 1) {
                    throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT, "用户检索参数只能指定一次");
                }
                continue;
            }
            // 在 Spring 将多个值转换为字符串前拒绝歧义，不让角色创建或详情接受检索条件。
            if (roleList && name.equals("keyword")) {
                if (request.getParameterValues(name).length != 1) {
                    throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT, "角色检索关键词只能指定一次");
                }
                continue;
            }
            boolean filter = catalog && (name.equals("keyword") || name.equals("enabled"));
            boolean selection = path.equals("/api/admin/warehouses/organizations") && name.equals("warehouseId");
            if (!name.equals("pageNumber") && !name.equals("pageSize") && !filter && !selection) {
                throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT, "请求包含不支持的查询参数");
            }
        }
    }

    /** 版本、查证与受理冲突具有独立错误码，不把查空或活动冲突映射成业务失败。 */
    @ExceptionHandler(GrantOperationConflict.class)
    ResponseEntity<ApiResult<Void>> operationConflict(GrantOperationConflict conflict) {
        return ResponseEntity.status(HttpStatus.CONFLICT).cacheControl(CacheControl.noStore())
                .body(new ApiResult<>(conflict.code(), conflict.getMessage(), null, RequestTrace.currentId()));
    }

    /** 保留已授权冲突的可操作说明，禁止把数据库异常原文当作业务提示。 */
    @ExceptionHandler(PolicyConflict.class)
    ResponseEntity<ApiResult<Void>> conflict(PolicyConflict conflict) {
        return ResponseEntity.status(HttpStatus.CONFLICT).cacheControl(CacheControl.noStore())
                .body(new ApiResult<>("REFERENCE_POLICY_CONFLICT", conflict.getMessage(), null, RequestTrace.currentId()));
    }

    /** L3 主库或提交失败时保留依赖故障语义。 */
    @ExceptionHandler({DataAccessException.class, TransactionException.class})
    ResponseEntity<ApiResult<Void>> storageFailure(RuntimeException failure, HandlerMethod handler) {
        // Spring 解析的处理方法来自应用本身，不采用请求路径及参数。
        String entry = handler.getBeanType().getSimpleName() + "." + handler.getMethod().getName();
        SafeExceptionLog.error(LOG, "业务存储处理异常 entry=" + entry + " result=unknown", failure);
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE).cacheControl(CacheControl.noStore())
                .body(new ApiResult<>("REFERENCE_STORAGE_FAILURE", "业务存储处理发生异常，请核对操作结果或联系技术人员",
                        null, RequestTrace.currentId()));
    }

    /** 仅已知公开错误可以写入响应，未知故障使用固定通用错误。 */
    @ExceptionHandler(CoreException.class)
    ResponseEntity<ApiResult<Void>> failure(CoreException failure) {
        ErrorCode code;
        try {
            code = failure.errorCode();
        } catch (RuntimeException | IncompatibleClassChangeError invalid) {
            SafeExceptionLog.error(LOG, "管理接口错误契约读取失败", invalid);
            code = CoreErrorCode.INTERNAL_ERROR;
        }
        HttpStatus status;
        if (code instanceof PermissionErrorCode permission) {
            status = switch (permission) {
                case INVALID_INPUT -> HttpStatus.BAD_REQUEST;
                case ACCESS_DENIED -> HttpStatus.FORBIDDEN;
                case NOT_FOUND -> HttpStatus.NOT_FOUND;
                case CONFLICT, INELIGIBLE -> HttpStatus.CONFLICT;
                case AUTHORITY_FAILURE, STORAGE_FAILURE -> HttpStatus.SERVICE_UNAVAILABLE;
            };
        } else if (code instanceof OrganizationErrorCode organization) {
            status = switch (organization) {
                case INVALID_INPUT -> HttpStatus.BAD_REQUEST;
                case ACCESS_DENIED -> HttpStatus.FORBIDDEN;
                case NOT_FOUND -> HttpStatus.NOT_FOUND;
                case STORAGE_FAILURE, AUTHORITY_FAILURE -> HttpStatus.SERVICE_UNAVAILABLE;
                default -> HttpStatus.CONFLICT;
            };
        } else if (code instanceof AuditErrorCode audit) {
            status = switch (audit) {
                case ACCESS_DENIED, INVALID_SCOPE, INELIGIBLE -> HttpStatus.FORBIDDEN;
                case STORAGE_FAILURE -> HttpStatus.SERVICE_UNAVAILABLE;
                default -> HttpStatus.INTERNAL_SERVER_ERROR;
            };
        } else if (code instanceof UserErrorCode user) {
            status = switch (user) {
                case ACCESS_DENIED, CREDENTIAL_REJECTED, BOOTSTRAP_CLOSED -> HttpStatus.FORBIDDEN;
                case ACCOUNT_UNAVAILABLE -> HttpStatus.NOT_FOUND;
                case CONCURRENT_CHANGE, USERNAME_TAKEN -> HttpStatus.CONFLICT;
                case STORAGE_FAILURE, CREDENTIAL_FAILURE, PASSWORD_POLICY_FAILURE -> HttpStatus.SERVICE_UNAVAILABLE;
                default -> HttpStatus.BAD_REQUEST;
            };
        } else if (code == CoreErrorCode.NOT_FOUND) {
            status = HttpStatus.NOT_FOUND;
        } else if (code == CoreErrorCode.INVALID_ARGUMENT) {
            status = HttpStatus.BAD_REQUEST;
        } else {
            code = CoreErrorCode.INTERNAL_ERROR;
            status = HttpStatus.INTERNAL_SERVER_ERROR;
        }
        boolean precise = failure.getClass() == CoreException.class && (code == CoreErrorCode.INVALID_ARGUMENT
                || code == PermissionErrorCode.INVALID_INPUT || code == OrganizationErrorCode.INVALID_INPUT
                || (code == PermissionErrorCode.CONFLICT
                    && "创建角色时发生数据冲突，请核对当前范围内的角色编码".equals(failure.publicMessage()))
                || code == UserErrorCode.INVALID_REQUEST || code == UserErrorCode.INVALID_SUBJECT
                || code == UserErrorCode.INVALID_USERNAME || code == UserErrorCode.INVALID_PROFILE);
        if (status.is5xxServerError()) {
            BusinessEvents.record("administration", code.code(), "failed");
        }
        return ResponseEntity.status(status).cacheControl(CacheControl.noStore())
                .body(precise ? ApiResult.fromException(failure, RequestTrace.currentId())
                        : ApiResult.failure(code, RequestTrace.currentId()));
    }
}
