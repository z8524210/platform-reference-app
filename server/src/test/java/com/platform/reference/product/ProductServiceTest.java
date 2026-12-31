package com.platform.reference.product;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.permission.api.dto.PermissionScope;
import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import com.platform.framework.mybatis.MybatisPages;
import com.platform.reference.administration.CatalogInput;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.iam.authorization.PolicyConflict;
import com.platform.reference.product.mapper.ReferenceProductMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;
import org.springframework.transaction.PlatformTransactionManager;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 业务输入边界与商品维护动作相互独立，真实数据库的唯一键和并发终态另由实库流程验证。 */
class ProductServiceTest {
    /** 编辑只依赖自身动作，版本条件失败时不得退回第二次不带条件的写入。 */
    @Test
    void rejectsMissingActionAndStaleVersion() {
        var operator = mock(OperatorContext.class);
        when(operator.getTenantId()).thenReturn(null);
        when(operator.requireUserId()).thenReturn(72L);
        var permissions = mock(PermissionEligibilityService.class);
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("eligibility", permissions);
        var authorization = new ManagementAuthorization(operator, beans.getBeanProvider(PermissionEligibilityService.class),
                null, null, null, null);
        var mapper = mock(ReferenceProductMapper.class);
        var products = new ProductService(authorization, mapper, new MybatisPages(50),
                mock(PlatformTransactionManager.class));
        var edit = new ProductDtos.Edit(3L, "中性笔", null);
        when(permissions.hasPermission(PermissionScope.GLOBAL, PRODUCT_READ)).thenReturn(true);
        assertThatThrownBy(() -> products.edit(6L, edit)).isInstanceOf(CoreException.class);
        verifyNoInteractions(mapper);
        when(permissions.hasPermission(PermissionScope.GLOBAL, PRODUCT_UPDATE)).thenReturn(true);
        assertThatThrownBy(() -> products.edit(6L, edit)).isInstanceOf(PolicyConflict.class);
        verify(mapper).edit(6L, 3L, "中性笔", null, 72L);
        verifyNoMoreInteractions(mapper);
        assertThatThrownBy(() -> products.detail(6L)).isInstanceOfSatisfying(CoreException.class,
                failure -> assertThat(failure.errorCode()).isSameAs(com.platform.core.exception.CoreErrorCode.NOT_FOUND));
    }

    /** UTF-8 多字节字符按码点计数，非法标识、空单位、过长文本和缺失状态均被拒绝。 */
    @Test
    void enforcesCatalogInputBoundaries() {
        String text = "📦".repeat(32);
        assertThat(CatalogInput.text(text, 32, "单位")).isEqualTo(text);
        assertThatThrownBy(() -> CatalogInput.text(text + "箱", 32, "单位")).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> CatalogInput.text(" ", 32, "单位")).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> CatalogInput.text("\ud800", 32, "单位")).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> CatalogInput.id("01")).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> CatalogInput.id("9223372036854775808")).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> CatalogInput.code("ABC 1")).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> new CatalogInput.Status(0L, false)).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> new CatalogInput.Status(1L, null)).isInstanceOf(CoreException.class);
    }

    /** 即使应用的 Jackson 默认忽略未知字段，也不能借资料编辑传入编码、计量单位或自报主体。 */
    @Test
    void rejectsStableAndIdentityFieldsOnEdit() {
        var json = new ObjectMapper().disable(com.fasterxml.jackson.databind.DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES);
        for (String field : java.util.List.of("code", "unit", "subjectId", "enabled")) {
            String body = "{\"version\":1,\"name\":\"笔\",\"" + field + "\":\"1\"}";
            assertThatThrownBy(() -> json.readValue(body, ProductDtos.Edit.class))
                    .hasRootCauseInstanceOf(CoreException.class);
        }
    }
}
