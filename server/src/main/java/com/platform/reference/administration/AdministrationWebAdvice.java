package com.platform.reference.administration;

import com.platform.capability.audit.api.error.AuditErrorCode;
import com.platform.capability.organization.api.error.OrganizationErrorCode;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.framework.log.RequestTrace;
import com.platform.framework.web.ApiResult;
import com.platform.reference.iam.authorization.PolicyConflict;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.core.annotation.Order;
import org.springframework.dao.DataAccessException;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.TransactionException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.RestControllerAdvice;

/** 为管理接口保留可区分的授权、输入、状态冲突和权威依赖故障语义。 */
@RestControllerAdvice(basePackages = {"com.platform.reference.administration", "com.platform.reference.product",
        "com.platform.reference.warehouse", "com.platform.reference.organization"})
@Order(0)
class AdministrationWebAdvice {
    /** 仅向相应列表开放筛选条件，拒绝 URL 附加的操作者、租户、权限等自报字段。 */
    @ModelAttribute
    void checkParameters(HttpServletRequest request) {
        String path = request.getRequestURI().substring(request.getContextPath().length());
        boolean catalog = path.equals("/api/admin/products") || path.equals("/api/admin/warehouses");
        for (String name : request.getParameterMap().keySet()) {
            boolean filter = catalog && (name.equals("keyword") || name.equals("enabled"));
            boolean selection = path.equals("/api/admin/warehouses/organizations") && name.equals("warehouseId");
            if (!name.equals("pageNumber") && !name.equals("pageSize") && !filter && !selection) {
                throw new CoreException(CoreErrorCode.INVALID_ARGUMENT);
            }
        }
    }

    /** 保留已授权冲突的可操作说明，禁止把数据库异常原文当作业务提示。 */
    @ExceptionHandler(PolicyConflict.class)
    ResponseEntity<ApiResult<Void>> conflict(PolicyConflict conflict) {
        return ResponseEntity.status(HttpStatus.CONFLICT).cacheControl(CacheControl.noStore())
                .body(new ApiResult<>("REFERENCE_POLICY_CONFLICT", conflict.getMessage(), null, RequestTrace.currentId()));
    }

    /** L3 主库或提交失败时保留依赖故障语义。 */
    @ExceptionHandler({DataAccessException.class, TransactionException.class})
    ResponseEntity<ApiResult<Void>> storageFailure() {
        return failure(new CoreException(PermissionErrorCode.STORAGE_FAILURE));
    }

    /** 仅已知公开错误可以写入响应，未知故障使用固定通用错误。 */
    @ExceptionHandler(CoreException.class)
    ResponseEntity<ApiResult<Void>> failure(CoreException failure) {
        var code = failure.errorCode();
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
        } else if (code == CoreErrorCode.INVALID_ARGUMENT) {
            status = HttpStatus.BAD_REQUEST;
        } else {
            code = CoreErrorCode.INTERNAL_ERROR;
            status = HttpStatus.INTERNAL_SERVER_ERROR;
        }
        return ResponseEntity.status(status).cacheControl(CacheControl.noStore())
                .body(ApiResult.failure(code, RequestTrace.currentId()));
    }
}
