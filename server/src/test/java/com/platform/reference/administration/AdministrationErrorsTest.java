package com.platform.reference.administration;

import com.platform.capability.organization.api.error.OrganizationErrorCode;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.user.api.error.UserErrorCode;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.exception.ErrorCode;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataRetrievalFailureException;
import org.springframework.web.method.HandlerMethod;

import static org.assertj.core.api.Assertions.assertThat;

/** 验证应用存储、上游故障、安全收敛与已确认业务错误的实际响应。 */
class AdministrationErrorsTest {
    private final AdministrationWebAdvice advice = new AdministrationWebAdvice();

    @Test
    void separatesStorageAndPermission() throws ReflectiveOperationException {
        var handler = new HandlerMethod(this, getClass().getDeclaredMethod("separatesStorageAndPermission"));
        var result = advice.storageFailure(new DataRetrievalFailureException("PRIVATE_MARKER"), handler);
        assertThat(result.getStatusCode().value()).isEqualTo(503);
        assertThat(result.getBody().code()).isEqualTo("REFERENCE_STORAGE_FAILURE");
        assertThat(result.getBody().message()).isEqualTo("业务存储处理发生异常，请核对操作结果或联系技术人员");
        assertThat(result.getHeaders().getCacheControl()).isEqualTo("no-store");
        assertThat(advice.failure(new CoreException(PermissionErrorCode.STORAGE_FAILURE)).getBody().code())
                .isEqualTo("PERMISSION_STORAGE_FAILURE");
        var missing = advice.failure(new CoreException(CoreErrorCode.NOT_FOUND));
        assertThat(missing.getStatusCode().value()).isEqualTo(404);
        assertThat(missing.getHeaders().getCacheControl()).isEqualTo("no-store");
    }

    @Test
    void organizationInputMatchesTheBrowserRejectionContract() {
        var message = "名称不能超过 120 个字符";
        var result = advice.failure(CoreException.withPublicMessage(OrganizationErrorCode.INVALID_INPUT, message));
        assertThat(result.getStatusCode().value()).isEqualTo(400);
        assertThat(result.getBody().code()).isEqualTo("ORGANIZATION_INVALID_INPUT");
        assertThat(result.getBody().message()).isEqualTo(message);
        assertThat(result.getBody().data()).isNull();

        // 应用只透传组织输入规则，组织树冲突仍使用约定的默认提示。
        var conflict = advice.failure(CoreException.withPublicMessage(
                OrganizationErrorCode.TREE_CONFLICT, "不能移动到本组织或自己的下级组织"));
        assertThat(conflict.getStatusCode().value()).isEqualTo(409);
        assertThat(conflict.getBody().message()).isEqualTo(OrganizationErrorCode.TREE_CONFLICT.message());
    }

    @Test
    void onlyTrustedRulesHavePublicOverrides() {
        var rule = CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT, "请填写必填项");
        assertThat(advice.failure(rule).getBody().message()).isEqualTo("请填写必填项");
        var conflict = "创建角色时发生数据冲突，请核对当前范围内的角色编码";
        var role = CoreException.withPublicMessage(PermissionErrorCode.CONFLICT, conflict);
        assertThat(advice.failure(role).getBody().message()).isEqualTo(conflict);
        var unknown = CoreException.withPublicMessage(PermissionErrorCode.CONFLICT, "PRIVATE_MARKER");
        assertThat(advice.failure(unknown).getBody().message()).isEqualTo(PermissionErrorCode.CONFLICT.message());
        var rejected = CoreException.withPublicMessage(UserErrorCode.PASSWORD_REJECTED, "PRIVATE_MARKER");
        assertThat(advice.failure(rejected).getBody().message()).isEqualTo(UserErrorCode.PASSWORD_REJECTED.message());
        var broken = new CoreException(CoreErrorCode.INVALID_ARGUMENT) {
            @Override public ErrorCode errorCode() { throw new IllegalStateException("PRIVATE_MARKER"); }
        };
        var internal = advice.failure(broken);
        assertThat(internal.getStatusCode().value()).isEqualTo(500);
        assertThat(internal.getBody().code()).isEqualTo("CORE_INTERNAL_ERROR");
        assertThat(internal.getBody().message()).doesNotContain("PRIVATE_MARKER");
    }
}
