package com.platform.reference.administration;

import java.util.List;

import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import com.platform.core.model.PageResult;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 核对管理入口和平台之间的分工。实际授权、租户隔离和分页计数由独立实库场景验证。 */
class RoleSearchTest {
    private final PermissionManagementService permissions = mock(PermissionManagementService.class);
    private final RoleAdministrationController controller = new RoleAdministrationController(permissions, null, null, null);
    private final AdministrationWebAdvice advice = new AdministrationWebAdvice();
    private final PageRequest page = new PageRequest(2, 20);

    /** 旧角色分配抽屉不带条件。空白检索也必须能由只实现原列表方法的客户处理。 */
    @Test
    void emptyKeywordUsesOriginalList() {
        when(permissions.roles(GLOBAL, page)).thenReturn(new PageResult<>(page, 19, List.of()));
        for (String input : new String[] {null, "", " \t\u3000"}) {
            var result = controller.roles(page, input);
            assertThat(result.request()).isEqualTo(page);
            assertThat(result.totalItems()).isEqualTo(19);
            assertThat(result.items()).isEmpty();
        }
        verify(permissions, times(3)).roles(GLOBAL, page);
        verifyNoMoreInteractions(permissions);
    }

    /** 仅去首尾空白，通配符按原样传给平台。保留受保护角色、状态、长 ID 和跨页总数。 */
    @Test
    void delegatesToGlobalRoleSearchBeforeMappingTheRequestedPage() {
        var role = new PermissionRole(9007199254740993L, GLOBAL, "system-admin", "值班_%管理", null, false);
        when(permissions.searchRoles(GLOBAL, "_%", page)).thenReturn(new PageResult<>(page, 21, List.of(role)));
        var result = controller.roles(page, "\u3000_% ");
        assertThat(result.request()).isEqualTo(page);
        assertThat(result.totalItems()).isEqualTo(21);
        assertThat(result.items()).containsExactly(new AdministrationDtos.RoleView(
                "9007199254740993", "system-admin", "值班_%管理", null, false, true));
        verify(permissions).searchRoles(GLOBAL, "_%", page);
        verifyNoMoreInteractions(permissions);
    }

    /** 码点长度和非法编码在 L3 拒绝，不能把非法条件丢弃后查询所有角色。 */
    @Test
    void validatesTextAndNeverFallsBackOnFailure() {
        String limit = "📦".repeat(120);
        for (String invalid : List.of(limit + "字", "\ud800")) {
            assertInvalid(() -> controller.roles(page, invalid));
        }
        verifyNoInteractions(permissions);
        var denied = new CoreException(PermissionErrorCode.ACCESS_DENIED);
        var failed = new CoreException(PermissionErrorCode.STORAGE_FAILURE);
        when(permissions.searchRoles(GLOBAL, limit, page)).thenThrow(denied).thenThrow(failed);
        assertThatThrownBy(() -> controller.roles(page, limit)).isSameAs(denied);
        assertThatThrownBy(() -> controller.roles(page, limit)).isSameAs(failed);
        verify(permissions, times(2)).searchRoles(GLOBAL, limit, page);
        verifyNoMoreInteractions(permissions);
    }

    /** 角色检索只开放单值参数。写入、详情与未授权的用户检索均不能借用该入口。 */
    @Test
    void acceptsOnlyOneKeywordOnTheExactGetRoute() {
        var request = request("GET", "/roles");
        request.addParameter("pageNumber", "1");
        request.addParameter("pageSize", "20");
        advice.checkParameters(request);
        request.addParameter("keyword", "重复");
        assertInvalid(() -> advice.checkParameters(request));
        for (String path : List.of("/roles/1", "/roles/1/permissions", "/users", "/permissions", "/roles/")) {
            assertInvalid(() -> advice.checkParameters(request("GET", path)));
        }
        for (String method : List.of("POST", "HEAD", "PUT", "DELETE")) {
            assertInvalid(() -> advice.checkParameters(request(method, "/roles")));
        }
        for (String field : List.of("operatorId", "tenantId", "scope", "enabled", "unknown")) {
            var extra = request("GET", "/roles");
            extra.addParameter(field, "1");
            assertInvalid(() -> advice.checkParameters(extra));
        }
        for (String path : List.of("/products", "/warehouses")) {
            var catalog = request("GET", path);
            catalog.addParameter("enabled", "true");
            advice.checkParameters(catalog);
        }
    }

    /** 包含非空应用上下文，保证校验以应用内路径为准。 */
    private static MockHttpServletRequest request(String method, String path) {
        var request = new MockHttpServletRequest(method, "/example/api/admin" + path);
        request.setContextPath("/example");
        request.addParameter("keyword", "拣货");
        return request;
    }

    /** 管理端拒绝必须保留稳定的输入错误码和 400 响应。 */
    private void assertInvalid(Runnable operation) {
        assertThatThrownBy(operation::run).isInstanceOfSatisfying(CoreException.class, failure -> {
            assertThat(failure.errorCode()).isSameAs(CoreErrorCode.INVALID_ARGUMENT);
            assertThat(advice.failure(failure).getStatusCode().value()).isEqualTo(400);
        });
    }
}
